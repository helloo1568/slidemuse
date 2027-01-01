"""Use painted type, not just the enclosing rectangle, to refine a native line."""

from __future__ import annotations

import io
from statistics import median

import cv2
import numpy as np
from PIL import Image


def registration(frame, base, ref, row, element, result):
    """Measure the displacement of actual strokes after subtracting the artwork."""
    if (
        element.get("source") not in {"pro-ocr-line", "pro-paragraph"}
        or row.get("freeze")
        or len(row["text"].strip()) < 2
        or any(
            element.get(k)
            for k in (
                "text_warp",
                "text_arc",
                "text_gradient",
                "text_depth",
                "text_shadow",
            )
        )
    ):
        return
    x, y, w, h = result["expected"]
    radius = max(2, min(7, round(h * 0.18)))
    if (
        h < 14
        or h > 110
        or w < 1.4 * h
        or min(x, y, frame.shape[1] - x - w, frame.shape[0] - y - h) < radius
    ):
        return
    ref_box = np.s_[y : y + h, x : x + w]
    search = np.s_[y - radius : y + h + radius, x - radius : x + w + radius]
    target = cv2.absdiff(ref[ref_box], base[ref_box]).max(2)
    actual = cv2.absdiff(frame[search], base[search]).max(2)
    if min(target.std(), actual.std()) < 18:
        return
    corr = cv2.matchTemplate(actual, target, cv2.TM_CCOEFF_NORMED)
    _, score, _, (a, b) = cv2.minMaxLoc(corr)
    if score < 0.32 or min(a, b) == 0 or max(a, b) == 2 * radius:
        return
    offset = [radius - a, radius - b]
    for axis, (p, values) in enumerate(((a, corr[b]), (b, corr[:, a]))):
        left, center, right = map(float, values[p - 1 : p + 2])
        if 2 * center - left - right > 0.002:
            offset[axis] += (left - right) / (2 * (2 * center - left - right))
    patch = actual[b : b + h, a : a + w]
    ref_weight = float(target[target > 24].sum())
    ratio = float(patch[patch > 24].sum()) / max(1, ref_weight)
    if not 0.58 < ratio < 1.45:
        return
    result["stroke_fit"] = {
        "shift": [round(v, 3) for v in offset],
        "score": round(score, 4),
        "gain": round(score - float(corr[radius, radius]), 4),
        "ink": round(ratio, 3),
    }


def refine(element, records, metric, scale, canvas):
    """After coarse fitting, propose a *single* move for one native paragraph."""
    rows = metric.get("members", [metric])
    if metric.get("status") != "measured" or metric.get("office_overflow"):
        return
    traces = []
    for row, record in zip(rows, records, strict=True):
        fit = row.get("stroke_fit")
        if not fit or record.get("freeze"):
            return
        _, _, w, h = row["expected"]
        dw, dh = row["size_error"]
        if abs(dw) > max(9, 0.06 * w) or abs(dh) > max(6, 0.13 * h):
            return
        traces.append(fit)
    shifts = [median(t["shift"][i] for t in traces) for i in (0, 1)]
    if any(abs(t["shift"][i] - shifts[i]) > 1.6 for t in traces for i in (0, 1)):
        return
    proposed = dict(element)
    if max(t["gain"] for t in traces) >= 0.017:
        for i, delta in enumerate(shifts):
            if abs(delta) < 0.35:
                continue
            axis = "xy"[i]
            move = round(element[axis] + delta / scale[i], 4)
            if 0 <= move <= canvas[i] - element["wh"[i]]:
                proposed[axis] = move
    # A same-color native outline follows each run's color, including numeric
    # accents. Never change an explicitly selected outline, size or weight.
    if (
        not element.get("text_outline")
        and not any(
            set(r.get("style", {})) & {"text_outline", "bold", "spans"} for r in records
        )
        and min(t["score"] for t in traces) >= 0.55
        and max(t["ink"] for t in traces) < 0.91
        and element.get("color")
    ):
        deficit = 1 - median(t["ink"] for t in traces)
        width = min(0.38, element["font_size"] * min(0.022, deficit * 0.085))
        if width >= 0.09:
            proposed["text_outline"] = {
                "width_pt": round(width, 2),
                "color": element["color"],
            }
    if proposed != element:
        return proposed


def picture_ink(photos, deck, plate, source, ink, delta):
    """Check the actual PNG layers below the text in the saved presentation."""
    height, width = ink.shape
    visible = None
    tiles = set()
    tile = 384
    for photo in photos:
        x, y, w, h = (
            round(value * pixels / size)
            for value, pixels, size in (
                (photo.left, width, deck.slide_width),
                (photo.top, height, deck.slide_height),
                (photo.width, width, deck.slide_width),
                (photo.height, height, deck.slide_height),
            )
        )
        if min(x, y) < 0 or min(w, h) < 1 or x + w > width or y + h > height:
            continue
        area = np.s_[y : y + h, x : x + w]
        if (
            not ink[area].any()
            or photo.rotation
            or any(
                (
                    photo.crop_left,
                    photo.crop_top,
                    photo.crop_right,
                    photo.crop_bottom,
                )
            )
        ):
            continue
        # A small label can sit on a multi-megapixel cut-out. Only composite
        # pixels under its strokes, in original z order, with no resampling.
        dx, dy, cw, ch = cv2.boundingRect(ink[area].view(np.uint8))
        x, y = x + dx, y + dy
        area = np.s_[y : y + ch, x : x + cw]
        with Image.open(io.BytesIO(photo.image.blob)) as im:
            if im.size != (w, h):
                continue
            rgba = np.asarray(im.crop((dx, dy, dx + cw, dy + ch)).convert("RGBA"))
        mask = (rgba[:, :, 3] > 0) & ink[area]
        if not mask.any():
            continue
        if visible is None:
            visible = plate.copy()
            affected = np.zeros_like(ink)
        tiles.update(
            (i, j)
            for i in range(y // tile, (y + ch - 1) // tile + 1)
            for j in range(x // tile, (x + cw - 1) // tile + 1)
        )
        layer = rgba[mask].astype(np.uint16)
        a = layer[:, 3:]
        parts = visible[area]
        parts[mask] = (layer[:, :3] * a + parts[mask] * (255 - a) + 127) // 255
        affected[area] |= mask
    if visible is None:
        return None
    # Also retain a real stroke left on the underlying plate when the picture
    # moves. A white paper patch alone can match white lettering by accident.
    retained = ink & (delta < 15)
    for i, j in tiles:
        x, y = j * tile, i * tile
        core = np.s_[y : y + tile, x : x + tile]
        mask = affected[core]
        if not mask.any():
            continue
        # Keep an exact five-pixel halo for the 11x11 mean at tile seams.
        x0, y0 = max(0, x - 5), max(0, y - 5)
        area = np.s_[y0 : y + tile + 5, x0 : x + tile + 5]
        center = np.s_[y - y0 : y - y0 + tile, x - x0 : x - x0 + tile]
        gray = cv2.cvtColor(plate[area], cv2.COLOR_RGB2GRAY)
        clear = (~ink[area]).astype(np.float32)
        count = cv2.boxFilter(clear, -1, (11, 11), normalize=False)[center]
        nearby = cv2.boxFilter(gray * clear, -1, (11, 11), normalize=False)[center]
        contrast = (count < 6) | (
            np.abs(gray[center] - nearby / np.maximum(1, count)) >= 18
        )
        covered = cv2.absdiff(visible[core], source[core]).max(2) < 15
        retained[core][mask] = ((retained[core] & contrast) | covered)[mask]
    return retained, affected
