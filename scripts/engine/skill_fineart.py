"""Second, lower contrast pass. Offer independent candidates, never silently delete OCR."""

from __future__ import annotations

import re

import cv2
import numpy as np


def _components(mask, minimum):
    stats = cv2.connectedComponentsWithStats(
        np.ascontiguousarray(mask, dtype=np.uint8)
    )[2]
    return sorted(
        (v for v in stats[1:].tolist() if v[4] >= minimum), key=lambda a: -a[4]
    )


def _expand(rect, w, h, step):
    x, y, dx, dy = rect
    a, b = max(0, x - step), max(0, y - step)
    return [a, b, min(w, x + dx + step) - a, min(h, y + dy + step) - b]


def _paper(arr, rect):
    x, y, w, h = rect
    patch = arr[y : y + h, x : x + w, :3]
    color = np.percentile(patch[::3, ::3].reshape(-1, 3), 65, axis=0).astype(np.uint8)
    return "#" + bytes(color).hex().upper()


def seals(arr):
    h, w = arr.shape[:2]
    r, g, b = arr[:, :, :3].transpose(2, 0, 1).astype(np.int16)
    red = (r - g > 50) & (r - b > 42) & (g < 145) & (r > 110)
    size = max(1, round(min(w, h) * 0.0022))
    joined = cv2.morphologyEx(
        red.astype(np.uint8),
        cv2.MORPH_CLOSE,
        np.ones((3 * size + 1, 2 * size + 1), np.uint8),
    )
    result = []
    for x, y, dx, dy, n in _components(joined, max(40, w * h * 0.00016)):
        if not (
            0.26 <= dx / dy <= 1.20
            and 0.0003 < dx * dy / (w * h) < 0.012
            and n / (dx * dy) > 0.44
        ):
            continue
        patch = red[y : y + dy, x : x + dx]
        if (
            min(
                float(patch[:3].mean() + patch[-3:].mean()),
                float(patch[:, :3].mean() + patch[:, -3:].mean()),
            )
            < 0.31
        ):
            continue
        edges = [
            float(t.mean(axis=1).max())
            for t in (patch[:5], patch[-5:], patch.T[:5], patch.T[-5:])
        ]
        margin = int(max(6, 0.5 * min(dx, dy)))
        nearby = int(
            red[
                max(0, y - margin) : y + dy + margin,
                max(0, x - margin) : x + dx + margin,
            ].sum()
        ) - int(patch.sum())
        if (
            min(edges[2:]) < 0.62
            or min(edges[:2]) < 0.33
            or nearby > 0.012 * dx * dy
            or not 0.16 < patch.mean() < 0.67
        ):
            continue
        box = _expand([x, y, dx, dy], w, h, size * 2)
        result.append(
            {
                "id": f"seal{len(result) + 1:02}",
                "box": box,
                "mode": "motif",
                "kind": "seal",
                "area": round(dx * dy / (w * h), 5),
                "ocr_overlap": 0.0,
                "polarity": "dark",
                "threshold": 20,
                "paper": _paper(arr, box),
                "ink": "vermilion",
            }
        )
    return result[:10]


def faint_regions(image, lines, grey, eligible, previous):
    from skill_regions import overlap

    arr = np.asarray(image.convert("RGB"))
    w, h = image.size
    H, W = grey.shape
    result = [
        mark
        for mark in seals(arr)
        if not any(
            overlap(mark["box"], r["ocr_box_px"]) > 0.82
            and len(r["text"]) > 1
            and 1.8
            < (r["ocr_box_px"][2] * r["ocr_box_px"][3])
            / (mark["box"][2] * mark["box"][3])
            < 10
            for r in lines
        )
    ]
    if min(w, h) < 200:
        return result
    edge = cv2.Canny(cv2.GaussianBlur(grey, (3, 3), 0), 24, 48)
    edge[eligible == 0] = 0
    radius = max(2, round(0.009 * min(W, H)))
    mask = cv2.dilate(edge, np.ones((2 * radius, 2 * radius), np.uint8))
    mask[eligible == 0] = 0
    parts = []
    for x, y, dx, dy, n in _components(mask, W * H * 0.012):
        area = dx * dy / (W * H)
        if not (
            0.03 < area < 0.63 and min(dx, dy) > min(W, H) * 0.1 and n > dx * dy * 0.15
        ):
            continue
        if area < 0.08 and max(dx / dy, dy / dx) > 3.5:
            continue
        l, t, r, b = (
            round(x * w / W),
            round(y * h / H),
            round((x + dx) * w / W),
            round((y + dy) * h / H),
        )
        if l < 0.02 * w:
            l = 0
        if t < 0.025 * h:
            t = 0
        if r > 0.98 * w:
            r = w
        if b > 0.975 * h:
            b = h
        rect = [l, t, r - l, b - t]
        if any(
            overlap(rect, item["box"]) > 0.7 and item["area"] >= area * 0.73
            for item in previous
        ):
            continue
        patch = grey[y : y + dy, x : x + dx]
        flat = np.percentile(patch[eligible[y : y + dy, x : x + dx] > 0], 8) > 175
        parts.append((rect, flat, area))
    for rect, flat, area in parts:
        # Do not break a lone wash or mountain backdrop into arbitrary rectangles.
        if not flat and len(parts) < 2:
            continue
        x, y, dx, dy = rect
        exclude = []
        for row in lines:
            bounds = row["ocr_box_px"]
            pad = round(0.28 * min(bounds[2:])) if len(row["text"]) <= 3 else 2
            expanded = _expand(bounds, w, h, pad)
            if overlap(expanded, rect) > 0:
                exclude.append(expanded)
        covered = 1.0 - float(
            eligible[
                round(y * H / h) : round((y + dy) * H / h),
                round(x * W / w) : round((x + dx) * W / w),
            ].mean()
        )
        kind = "pencil" if flat and area < 0.24 else "art"
        if (kind == "art" and covered > 0.12) or (
            kind == "pencil"
            and (
                covered > 0.32
                or not ((x == 0 or x + dx == w) and (y == 0 or y + dy == h))
            )
        ):
            continue
        if kind == "pencil" and any(
            overlap(rect, stamp["box"]) > 0.25
            for stamp in result
            if stamp["kind"] == "seal"
        ):
            continue
        entry = {
            "id": f"fine{len(result) + 1:02}",
            "kind": kind,
            "box": rect,
            "area": round(area, 4),
            "mode": "motif" if kind == "pencil" else "photo",
            "ocr_overlap": round(min(1, max(0, covered)), 3),
        }
        if kind == "pencil":
            entry.update(
                paper=_paper(arr, rect),
                threshold=10,
                polarity="dark",
                exclude_text=exclude,
            )
        result.append(entry)
        if len(result) >= 12:
            break
    return result


def _column(pixels, row):
    x, y, w, h = row["ocr_box_px"]
    if not (h > w * 1.5 and w >= 12 and re.search(r"[\u3400-\u9fff]", row["text"])):
        return None
    sample = pixels[y : y + h, x : x + w]
    if sample.size == 0:
        return None
    fg = sample < min(150, float(np.median(sample)) - 45)
    components = _components(fg, max(8, int(w * 0.45)))
    rules, mask = [], np.zeros_like(fg, dtype="uint8")
    for a, b, u, v, n in components:
        if u > 9 * v and u > 0.28 * w and v <= max(4, 0.04 * w):
            rules.append([x + a, y + b, u, v])
        elif u * v > w * w * 0.004 and n > w * 0.45 and a + u > 0.26 * w:
            mask[b : b + v, a : a + u] = 1
    if not rules:
        return None
    groups = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, np.ones((max(3, round(w * 0.13)), 1), np.uint8)
    )
    active = np.any(groups, axis=1)
    a = np.flatnonzero(np.diff(np.r_[False, active, False]))
    boxes = []
    for t, b in zip(a[::2], a[1::2]):
        if b - t < 0.3 * w:
            continue
        cols = np.where(np.any(groups[t:b], axis=0))[0]
        if len(cols):
            boxes.append(
                [
                    int(x + cols.min()),
                    int(y + t),
                    int(cols.max() - cols.min() + 1),
                    int(b - t),
                ]
            )
    hint = {
        "id": row["id"],
        "kind": "check_rules",
        "rule_boxes": rules,
        "original": row["text"],
    }
    clean = re.sub(r"[一\-—_]+", "", row["text"])
    if (
        len(boxes) == len(clean)
        and len(clean) >= 2
        and len(clean) < len(row["text"])
        and len(rules) >= len(row["text"]) - len(clean)
    ):
        hint.update(
            suggested=clean,
            glyphs=[{"text": c, "box": b} for c, b in zip(clean, boxes)],
        )
    return hint


def hints(page, image):
    from skill_regions import overlap

    lines = page["lines"]
    approved = [p["text"].strip() for p in page.get("approved", [])]
    grey = np.asarray(image.convert("L"))
    w, h = image.size
    stamps = [
        r for r in page["object_plan"].get("regions", []) if r.get("kind") == "seal"
    ]
    letters = []
    reviews = []
    for row in lines:
        x, y, dx, dy = box = row["ocr_box_px"]
        value = row["text"].strip()
        if len(value) <= 4 and any(
            overlap(box, stamp["box"]) > 0.6 for stamp in stamps
        ):
            reviews.append(
                {"id": row["id"], "kind": "possible_seal", "original": value}
            )
        elif len(value) == 1 and max(dx, dy) < min(w, h) * 0.10:
            patch = np.asarray(
                image.crop((x, y, x + dx, y + dy)).convert("RGB"), dtype=np.int16
            )
            if (
                float(
                    (
                        (patch[:, :, 0] - patch[:, :, 1] > 50)
                        & (patch[:, :, 0] - patch[:, :, 2] > 40)
                    ).mean()
                )
                > 0.21
            ):
                reviews.append(
                    {"id": row["id"], "kind": "possible_ornament", "original": value}
                )
        if re.fullmatch(r"[A-Za-z]", value) and min(x, w - x - dx) < w * 0.1:
            letters.append(row)
        if dy > dx * 1.5 and re.fullmatch("[A-Za-z]{3,}", value):
            hits = [
                t
                for t in approved
                if len(t) - len(value) in (1, 2)
                and re.fullmatch("[A-Za-z]+", t)
                and value.lower() in t.lower()
            ]
            if len(hits) == 1:
                reviews.append(
                    {
                        "id": row["id"],
                        "kind": "missing_end",
                        "original": value,
                        "suggested": hits[0],
                    }
                )
        suggestion = _column(grey, row)
        if suggestion:
            reviews.append(suggestion)
        if value in ("1", "一", "-", "—", "/", "丨") and value not in approved:
            reviews.append({"id": row["id"], "kind": "check_stroke", "original": value})
    for side in (0, 1):
        band = sorted(
            (r for r in letters if int(r["ocr_box_px"][0] >= w / 2) == side),
            key=lambda t: t["ocr_box_px"][1],
        )
        if len(band) >= 3:
            xs = [r["ocr_box_px"][0] for r in band]
            if max(xs) - min(xs) < 0.03 * w:
                reviews.append(
                    {
                        "kind": "letter_column",
                        "lines": [r["id"] for r in band],
                        "fragments": "".join(r["text"] for r in band),
                        "note": "逐字对照上下端及大空隙，只按核实原文补字。",
                    }
                )
                from skill_spine import upright

                reviews[-1].update(upright(grey, band))
    if approved:
        from skill_transfer import suggestions

        reviews.extend(dict(kind="check_phrase", **s) for s in suggestions(page, {}))
    from skill_spine import describe

    for advice in reviews:
        describe(advice, image)
    return reviews
