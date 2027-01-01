"""Measure individual strokes in reviewed source lines, independent of OCR font guesses."""

from __future__ import annotations

import itertools
import re
import unicodedata
from statistics import median

import cv2
import numpy as np


def prepare_titles(page, change):
    """Only explicit artwork choices replace type. Maintain one visible copy per line."""
    from pro_common import box, safe_id

    original = {r["id"]: r for r in page["lines"]}
    corrected = change.get("correct", {})
    extra = change.get("extra", [])
    grouped = {key for g in change.get("paragraph_groups", []) for key in g["lines"]}
    grouped.update(
        k
        for g in page.get("object_plan", {}).get("paragraphs", [])
        if g["id"] in change.get("use_paragraphs", [])
        for k in g["lines"]
    )
    for key, entry in list(corrected.items()) + [(s["id"], s) for s in extra]:
        if not isinstance(entry, dict) or "brush" not in entry:
            continue
        if entry["brush"] == "font":
            row = {**original.get(key, {}), **entry}
            if (
                key in grouped
                or row.get("freeze")
                or set(row.get("style", {})) - {"color"}
            ):
                raise ValueError(
                    "按笔迹制字需单行独立核对，请去掉冲突的排版设置 " + key
                )
            if not re.fullmatch(r"[\u3400-\u9fff]{1,36}", row.get("text", "")):
                raise ValueError("按笔迹制字需单行汉字，请分开标点和字母 " + key)
            continue
        if entry["brush"] is True:
            continue
        if entry["brush"] is False:
            entry.pop("brush")
            continue
        if entry["brush"] != "original" or key in grouped:
            raise ValueError("题字需单独核对，brush 可选 font、true 或 original")
        if key in corrected and (
            key not in original
            or key in change.get("ignore", {})
            or key in change.get("remove", {})
        ):
            raise ValueError("题字与识字记录冲突 " + key)
        row = {**original.get(key, {}), **entry}
        text = row["text"].strip()
        if not text or len(text) > 36 or "\n" in text:
            raise ValueError("请只为单行题字保留原笔锋")
        x, y, w, h = box(row["ocr_box_px"], page["size"])
        if h < 12 or w * h > page["size"][0] * page["size"][1] * 0.35:
            raise ValueError("题字范围需要单独量取")
        item = {
            "id": safe_id("ink_" + key),
            "mode": "motif",
            "name": text,
            "lettering": text,
            "box": [x, y, w, h],
            "pad": 2,
            "threshold": 16,
        }
        if row.get("polarity") in ("light", "dark"):
            item["polarity"] = row["polarity"]
        change.setdefault("pictures", []).append(item)
        if key in corrected:
            corrected.pop(key)
            change.setdefault("ignore", {})[key] = "已按原笔迹拆为独立题字图件 " + text
        else:
            extra.remove(entry)


def clean_label(ink, line):
    """Ignore paper peeking through the corner of a dark brush label. Preserve inner dots."""
    h, w = ink.shape
    if (
        not line.get("tight")
        or line.get("ink")
        or line.get("freeze")
        or h < 36
        or not re.fullmatch(r"[\u3400-\u9fff]{3,16}", line["text"])
    ):
        return ink
    _, lab, stats, _ = cv2.connectedComponentsWithStats(ink.astype("uint8"))
    keep = np.ones(len(stats), bool)
    clipped = False
    for i, (x, y, width, height, area) in enumerate(stats[1:], 1):
        if y > h * 0.045 and y + height < h * 0.955:
            continue
        edge = x == 0 or x + width == w
        if edge and height < h * 0.13 and width < h * 0.35 and area >= h * 0.45:
            clipped = True
        if (height <= 2 and area < 0.18 * h) or (
            edge and height < h * 0.13 and width < h * 0.35 and area < 0.02 * h * h
        ):
            keep[i] = False
    trimmed = ink & keep[lab]
    return trimmed if clipped and trimmed.sum() >= 0.965 * ink.sum() else ink


def _width(ch):
    if ch.isspace():
        return 0.36
    if ch in ".:,;'!ilI":
        return 0.32
    if ch.isdecimal():
        return 0.66
    return 1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 0.60


def cells(text, mask):
    """Find a low-ink cut per grapheme. Penalize cuts inside radicals or narrow digits."""
    h, w = mask.shape
    if not 2 <= len(text) <= 140 or w < len(text) * 3 or h < 9 or w > 16000:
        return []
    widths = np.array([_width(ch) for ch in text])
    if text[-1] in "。，、；：":
        widths[-1] = 0.42
    em = w / sum(widths)
    if not 0.56 * h < em < 2.1 * h:
        return []
    ideal = np.cumsum(widths) * em
    v = mask.mean(0)
    penalties = (v[1:] + v[:-1]) * 4 + np.minimum(v[1:], v[:-1]) * 10
    penalties = np.r_[0, penalties, 0]
    # Allow an intentionally large phrase gap without displacing a whole character.
    previous = np.array([0])
    cost = np.array([0.0])
    path = []
    window = min(96, max(4, round(0.61 * em)))
    for i, target in enumerate(ideal):
        r = round(target)
        cuts = (
            np.arange(max(1, r - window), min(w, r + window + 1))
            if i + 1 < len(text)
            else np.array([w])
        )
        size = cuts[:, None] - previous[None, :]
        delta = size / em - widths[i]
        loss = cost[None, :] + delta**2 * 4
        loss[size < max(2, em * widths[i] * 0.30)] = np.inf
        idx = loss.argmin(1)
        path.append((previous, idx))
        cost = (
            loss[np.arange(len(cuts)), idx]
            + penalties[cuts]
            + 0.42 * ((cuts - target) / em) ** 2
        )
        previous = cuts
    if not np.isfinite(cost[0]):
        return []
    edges = [w]
    idx = 0
    for previous, parents in reversed(path):
        idx = int(parents[idx])
        edges.append(int(previous[idx]))
    edges.reverse()
    return list(itertools.pairwise(edges))


def _features(im, mask, light):
    pts = im[mask]
    if len(pts) < 5:
        return None
    strength = pts.mean(1)
    if light:
        strength = -strength
    core = pts[strength <= np.percentile(strength, 48)]
    tone = np.median(core, axis=0)
    if np.percentile(np.max(abs(core - tone), axis=1), 60) > 45:
        return None
    dt = cv2.distanceTransform(np.pad(mask.astype("uint8"), 1), cv2.DIST_L2, 5)[
        1:-1, 1:-1
    ]
    # Effective stroke thickness still distinguishes thin and bold at small sizes.
    mass = float((dt[mask] ** 2).mean() ** 0.5)
    box = cv2.boundingRect(mask.astype("uint8"))
    return tone, mass, box[2], box[3]


def _hex(rgb):
    return "#" + np.rint(rgb).clip(0, 255).astype("uint8").tobytes().hex().upper()


def accents(rgb, background, glyphs, row):
    """Measure runs by character. A unit joins a figure only if its own ink matches."""
    style = row.get("style", {})
    t = row["text"]
    if (
        row.get("freeze")
        or row.get("ink")
        or any(style.get(k) for k in ("spans", "text_gradient", "text_outline"))
        or (
            "text_gradient" in row.get("effects", {})
            and style.get("text_gradient") is not False
        )
    ):
        return []
    x, y, w, h = row["ink_box"]
    if h < 11 or len(t) < 3 or len(t) > 140 or row.get("brush"):
        return []
    area = np.s_[y : y + h, x : x + w]
    im = rgb[area].astype(np.float32)
    delta = np.max(np.abs(im - background[area].astype(np.float32)), axis=2)
    mask = (glyphs[area] > 0) & (delta > 40)
    boxes = cells(t, mask)
    if not boxes:
        return []
    info = [_features(im[:, a:b], mask[:, a:b], row.get("light")) for a, b in boxes]
    usable = [
        i for i, f in enumerate(info) if f and f[3] >= h * 0.48 and t[i].isalnum()
    ]
    if len(usable) < 3:
        return []
    # Read the body tone from ordinary words even when a short final line is mostly digits.
    plain = [i for i in usable if not t[i].isdecimal()]
    if not plain:
        return []
    colors = np.array([info[i][0] for i in plain])
    chroma = colors - colors.mean(1, keepdims=True)
    distances = np.abs(chroma[:, None, :] - chroma[None, :, :]).max(2)
    support = (distances < 21).sum(1)
    chosen = max(range(len(plain)), key=lambda j: (support[j], -np.ptp(colors[j])))
    normal = [plain[j] for j in range(len(plain)) if distances[chosen, j] < 21]
    base = np.median([info[i][0] for i in normal], axis=0)
    tone = base - base.mean()
    thickness = median(info[i][1] for i in normal)
    selected = {}
    for i in usable:
        color, _mass, _wide, _tall = info[i]
        chrom = color - color.mean()
        if max(abs(chrom - tone)) >= 29 and max(abs(color - base)) >= 38:
            selected[i] = color
    result = []
    for i in sorted(selected):
        if i and i - 1 in selected and max(abs(selected[i] - selected[i - 1])) < 39:
            continue
        j = i + 1
        while j in selected and max(abs(selected[j] - selected[j - 1])) < 39:
            j += 1
        phrase = t[i:j]
        if j - i == 1 and not phrase.isdecimal() and len(normal) < 3:
            continue
        swatch = np.median([selected[k] for k in range(i, j)], axis=0)
        if j - i == 1 and max(abs(swatch - base)) < 47:
            continue
        part = {"start": i, "end": j, "color": _hex(swatch)}
        ratio = median(info[k][1] for k in range(i, j)) / max(1.0, thickness)
        if "bold" not in style and ratio >= 1.115:
            part["bold"] = True
        result.append(part)
    if result:
        if len(selected) == len(usable):
            return []
        if "color" not in style:
            row["color"] = _hex(base)
    # Colour and weight are independent. Look for a sustained width change,
    # not an isolated dense radical or the dot in a decimal.
    if "bold" not in style and len(normal) >= 5 and not row.get("light") and h <= 70:
        heavy = {
            i for i in usable if i not in selected and info[i][1] > 1.24 * thickness
        }
        for i in sorted(heavy):
            if i - 1 in heavy:
                continue
            j = i + 1
            while j in heavy:
                j += 1
            if 2 <= j - i <= len(usable) * 0.55:
                result.append({"start": i, "end": j, "bold": True})
    return sorted(result, key=lambda run: run["start"])


def _title_fit(e, row, mask, unit, preferred=None):
    """Match glyphs independently so that phrase gaps don't bias selection of the face."""
    from pro_fit import font
    from pro_type import BASIC, DISPLAY, FONTS, supports

    t = e["text"]
    slots = cells(t, mask)
    if not slots:
        return
    samples = []
    centers = []
    for a, b in slots:
        fragment = mask[:, a:b].astype("uint8")
        x, y, w, h = cv2.boundingRect(fragment)
        if w < mask.shape[0] * 0.3 or h < mask.shape[0] * 0.46:
            return
        samples.append(fragment[y : y + h, x : x + w])
        centers.append(a + x + w * 0.5)
    pitch = np.diff(centers)
    opt = row.get("style", {})
    from pro_type import canonical, system_faces

    family = canonical(opt.get("font") or preferred or "")
    if row.get("font_match", {}).get("fallback"):
        family = e["font"]
        opt = {**opt, "bold": e.get("bold", False)}
    ranking = []

    def square(ink):
        small = cv2.resize(
            ink.astype(np.float32), (40, 40), interpolation=cv2.INTER_AREA
        )
        return cv2.GaussianBlur(small, (5, 5), 1.2)

    refs = [square(im) for im in samples]
    for name, fn, bold in system_faces(family) if family else DISPLAY + BASIC:
        if family and family != name:
            continue
        if "bold" in opt and opt["bold"] != bold:
            continue
        if not supports(fn, t):
            continue
        face = font(str(FONTS / fn), bold)
        parts = []
        for char, ref in zip(t, refs):
            raw = face.getmask(char, "L")
            box = raw.getbbox()
            if not box:
                break
            a, b, c, d = box
            pixels = np.asarray(raw, dtype=np.uint8).reshape(raw.size[::-1])[b:d, a:c]
            s = square(pixels) / 255
            score = float(cv2.matchTemplate(s, ref, cv2.TM_CCOEFF_NORMED)[0, 0])
            parts.append((score, d - b, c - a, s.mean()))
        if len(parts) != len(t):
            continue
        corr = float(np.mean([v[0] for v in parts]))
        size = 96 * mask.shape[0] / max(x[1] for x in parts)
        distance = abs(
            np.mean([s.mean() for s in refs]) - np.mean([v[3] for v in parts])
        )
        penalty = 0.13 * abs(1 - size / np.median(pitch))
        ranking.append((float(corr - 0.36 * distance - penalty), name, bold, size))
    if not ranking:
        if preferred:
            return _title_fit(e, row, mask, unit)
        return
    ranking.sort(reverse=True)
    score, name, bold, em = ranking[0]
    if not family and score < 0.22:
        return
    pt = opt.get("font_size", round(min(em, np.median(pitch) * 1.12) * unit, 2))
    row["letter_fit"] = {
        "font": name,
        "score": round(score, 4),
        "pitch_px": np.round(pitch, 2).tolist(),
    }
    e.update(font=name, bold=bold, font_size=float(pt))
    if "text_outline" not in opt:
        e.pop("text_outline", None)
        if not bold and name not in ("STXinwei", "SimHei", "STHupo"):
            e["text_outline"] = {
                "color": e["color"],
                "width_pt": round(min(pt * 0.025, 2.2), 2),
            }
    if "tracking_pt" in opt:
        return
    # Retain a wide divider between phrases. Ignore small, noisy differences in glyph bearings.
    avg = float(np.mean(pitch))
    base = round(avg * unit - pt, 2)
    if not -20 <= base <= 50:
        return
    diffs = (pitch - avg) * unit
    e["tracking_pt"] = base
    if np.ptp(pitch) > 0.16 * avg:
        wide = pitch > np.median(pitch) * 1.19
        if wide.any() and not wide.all():
            diffs = np.where(wide, pitch, np.mean(pitch[~wide])) * unit - avg * unit
        else:
            diffs *= 0.55
    else:
        diffs[:] = 0
    row["letter_fit"]["offsets_pt"] = np.round(diffs, 2).tolist()
    _spacing(e, row["letter_fit"]["offsets_pt"])
    line_start = row["ink_box"][0] + centers[0] - 0.5 * pt / unit
    e["align"] = "left"
    e["x"] = max(0, round(line_start, 3))
    e["w"] = min(960 / unit - e["x"], max(e["w"], mask.shape[1] + pt / unit * 0.65))


def _spacing(e, offsets):
    tracking = e.get("tracking_pt", 0)
    e["spans"] = [
        {
            "start": i,
            "end": i + 1,
            "tracking_pt": round(max(-40, min(100, tracking + v)), 2),
        }
        for i, v in enumerate(offsets)
        if abs(v) > 0.01
    ]
    if not e["spans"]:
        e.pop("spans")


def paper_grain(pixels, holes, target, patch, *, measured=False):
    """Replace missing fine paper texture with local clean samples, inside lettering only."""
    if target.size > 2500000 or target.sum() < 1500 or min(target.shape) < 52:
        return patch
    color = np.median(patch[target], axis=0)
    if not measured and (min(color) < 166 or max(color) - min(color) > 72):
        return patch
    side = 32
    clear = (holes == 0) & (
        abs(pixels.astype("int16") - color.astype("int16")).max(axis=2) < 43
    )
    # Keep the entire sample off glyphs, edges and art, including anti-aliased outlines.
    safe = cv2.erode(
        clear.astype("uint8"),
        np.ones((side + 4, side + 4), "uint8"),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    y, x = np.nonzero(safe[::16, ::16])
    if len(x) < 7:
        return patch
    rng = np.random.default_rng(1337)
    tiles = []
    for i in rng.permutation(len(x))[:64]:
        b, a = (int(y[i]) * 16 - 16, int(x[i]) * 16 - 16)
        block = pixels[b : b + side, a : a + side].astype("float32")
        noise = block - cv2.GaussianBlur(block, (15, 15), 3)
        if 1.1 <= noise.mean(axis=2).std() <= 9 and abs(noise).max() <= 39:
            tiles.append(noise)
    if len(tiles) < 5:
        return patch
    h, w = target.shape
    texture = np.zeros((h + side * 2, w + side * 2, 3), "float32")
    wave = np.sin(np.pi * (np.arange(side) + 0.5) / side)
    weight = np.outer(wave, wave).astype("float32")[:, :, None]
    for b in range(0, h + side, 16):
        for a in range(0, w + side, 16):
            texture[b : b + side, a : a + side] += (
                tiles[rng.integers(len(tiles))] * weight
            )
    patch[target] = np.clip(
        np.rint(patch[target] + texture[16 : h + 16, 16 : w + 16][target]), 0, 255
    ).astype("uint8")
    return patch


def latin_ink(rgb, ink, line, color):
    """Exclude isolated edge art from ordinary single-color Latin headlines."""
    if (
        line.get("tight")
        or line.get("ink")
        or line.get("brush")
        or line.get("style")
        or line["ocr_box_px"][3] < 50
        or not re.search("[A-Za-z]{3}", line["text"])
    ):
        return ink
    tone = np.array(tuple(bytes.fromhex(color[1:])), dtype="int16")
    near = np.max(abs(rgb.astype("int16") - tone), axis=2) < 46
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype("uint8"))
    hits = np.bincount(labels[near], minlength=n)
    colors = hits >= np.maximum(1, stats[:, 4] * 0.18)
    colors[0] = False
    if colors.sum() < 3:
        return ink
    selected = colors[labels]
    x, y, w, h = cv2.boundingRect(selected.astype("uint8"))
    for j, (a, b, u, v, count) in enumerate(stats[1:].tolist(), 1):
        if (
            not colors[j]
            and a + u * 0.5 >= x
            and a + u * 0.5 < x + w
            and b + v * 0.5 >= y
            and b + v * 0.5 < y + h
        ):
            colors[j] = True
    candidate = colors[labels]
    return candidate if candidate.sum() > 0.82 * ink.sum() else ink


def vertical_row(line):
    _x, _y, w, h = line["ocr_box_px"]
    text = line["text"]
    return (
        line.get("brush") != "font"
        and not line.get("removed")
        and re.fullmatch(r"[\u3400-\u9fff]{2,20}", text)
        and h > w * 1.45
        and 0.38 * w < h / len(text) < 1.9 * w
    )


def column_ink(rgb, roi, ink, line, protected):
    """Recover the ends of one upright column without taking neighboring side art."""
    if not vertical_row(line) or line.get("tight") or line.get("ink"):
        return roi, ink
    x, y, w, h = line["ocr_box_px"]
    extra = max(8, round(h / len(line["text"]) * 0.20))
    top = max(0, y - extra)
    bottom = min(rgb.shape[0], y + h + extra)
    area = np.s_[top:bottom, x : x + w]
    crop = rgb[area]
    side = np.concatenate(
        (crop[:, : max(1, w // 32)], crop[:, -max(1, w // 32) :]), axis=1
    )
    bg = np.median(side.reshape(-1, 3), axis=0)
    contrast = np.max(np.abs(crop.astype("int16") - bg), axis=2)
    level = np.percentile(contrast, 94)
    if level < 65 or np.median(contrast) > level * 0.43:
        return roi, ink
    candidate = (contrast > level * 0.38) & ~protected[area]
    n, labels, stats, centers = cv2.connectedComponentsWithStats(
        candidate.astype("uint8")
    )
    # Estimate the column axis from its darkest/brightest body, not the OCR edges.
    mid = np.median(np.nonzero(candidate)[1])
    if abs(mid - w / 2) > w * 0.18:
        return roi, ink
    keep = np.zeros(n, dtype=bool)
    for j, (a, b, u, v, count) in enumerate(stats[1:].tolist(), 1):
        cx, cy = centers[j]
        if (
            abs(cx - mid) > 0.43 * w
            or (min(a, w - a - u) <= 1 and abs(cx - mid) > 0.32 * w)
            or not y - top - 2 <= cy <= y + h - top + 2
            or count < 2
        ):
            continue
        keep[j] = True
    word = keep[labels]
    if not 0.65 * ink.sum() <= word.sum() <= ink.sum() * 1.65:
        return roi, ink
    return area, word


def column_text(e, row, glyphs, rgb, size):
    if (
        not vertical_row(row)
        or row.get("freeze")
        or row.get("style")
        or e.get("text_arc")
        or e.get("rotation")
        or e.get("text_warp")
    ):
        return False
    x, y, w, h = row["ink_box"]
    n = len(row["text"])
    if not 0.52 * w < h / n < 2.05 * w:
        return False
    mask = glyphs[y : y + h, x : x + w] > 0
    projected = mask.sum(axis=1)
    step = h / n
    cuts = [0]
    for i in range(1, n):
        start = max(1, int((i - 0.23) * step))
        stop = min(h, int((i + 0.23) * step))
        if stop <= start:
            return False
        possible = np.arange(start, stop)
        score = projected[possible] + abs(possible - step * i) / max(1, step)
        cut = int(possible[score.argmin()])
        if projected[cut] > 0.07 * w:
            return False
        cuts.append(cut)
    cuts.append(h)
    colors = []
    for a, b in itertools.pairwise(cuts):
        pixels = rgb[y + a : y + b, x : x + w][mask[a:b]]
        if len(pixels) < 6:
            return False
        colors.append(
            "#" + bytes(np.median(pixels, axis=0).astype("uint8")).hex().upper()
        )
    W, H = size
    em = min(1.2 * w, step * 0.88)
    bw = min(W, max(w * 1.18, em * 1.16))
    bh = min(H, max(h * 1.08, em * 1.18 * n))
    e.update(
        x=float(np.clip(x + (w - bw) / 2, 0, W - bw)),
        y=float(np.clip(y + (h - bh) / 2, 0, H - bh)),
        w=bw,
        h=bh,
        font_size=round(960 * em / W, 2),
        tracking_pt=0,
        line_spacing=round(step / em / 1.2, 3),
        align="center",
        valign="middle",
        soft_breaks=list(range(1, n)),
        color=colors[0],
    )
    e.pop("text_outline", None)
    e.pop("text_gradient", None)
    e.pop("text_shadow", None)
    e["spans"] = [{"start": i, "end": i + 1, "color": c} for i, c in enumerate(colors)]
    row["vertical_layout"] = {"cuts": cuts, "colors": colors}
    return True


def refine(texts, metrics, glyphs, size, rgb=None):
    rows = {m["id"]: m for m in metrics}
    headings = []
    for e in texts:
        row = rows.get(e["id"])
        if not row or row.get("freeze") or row.get("brush") == "font":
            continue
        t = row["text"]
        opts = row.get("style", {})
        if rgb is not None and column_text(e, row, glyphs, rgb, size):
            continue
        if e.get("spans") or any(
            e.get(k) for k in ("text_gradient", "text_shadow", "text_arc", "text_warp")
        ):
            continue
        x, y, w, h = row["ink_box"]
        if (
            row.get("light")
            and h >= 28
            and "font_size" not in opts
            and "tracking_pt" not in opts
            and re.fullmatch(r"[\u3400-\u9fff]{3,16}", t)
        ):
            # Bright specks on a ragged paint strip can reach well beyond the last character.
            patch = glyphs[y : y + h, x : x + w]
            _, labels, stats, _ = cv2.connectedComponentsWithStats(
                patch.astype("uint8")
            )
            keep = stats[:, cv2.CC_STAT_AREA] >= max(5, h * h * 0.003)
            keep[0] = False
            ax, ay, aw, ah = cv2.boundingRect(keep[labels].astype("uint8"))
            if (
                aw >= 0.82 * w
                and ah >= 0.70 * h
                and ah >= 25
                and 0.69 < aw / (len(t) * ah) < 1.4
            ):
                row["ink_box"] = [x + ax, y + ay, aw, ah]
                pitch = aw / (len(t) - 0.12) * 960 / size[0]
                pt = round(min(ah * 1.13 * 960 / size[0], pitch * 1.1), 2)
                e["font_size"] = pt
                e["tracking_pt"] = round(pitch - pt, 2)
                if "text_outline" not in opts:
                    e["text_outline"] = {
                        "width_pt": round(0.019 * pt, 2),
                        "color": e["color"],
                    }
                continue
        if (
            (h * 960 / size[0] >= 35 or row.get("brush"))
            and re.fullmatch(r"[\u3400-\u9fff]{2,18}", t)
            and "align" not in opts
        ):
            # OCR can split a headline at a large gap. Keep its two halves in one face.
            previous = next(
                (
                    name
                    for top, height, right, name in headings
                    if abs(top - y) < h * 0.12
                    and abs(height - h) < h * 0.12
                    and 0 <= x - right < 1.25 * h
                ),
                None,
            )
            _title_fit(e, row, glyphs[y : y + h, x : x + w], 960 / size[0], previous)
            if row.get("letter_fit"):
                headings.append((y, h, x + w, e["font"]))


def ink_weight(
    frame, background, source, glyph, bounds, expected, row, element, result
):
    """Compare total visible ink instead of judging weight by bounding-box height."""
    if (
        row.get("freeze")
        or "text_outline" in row.get("style", {})
        or element.get("source") != "pro-ocr-line"
        or element.get("spans")
        and not row.get("letter_fit")
    ):
        return
    if any(
        element.get(k)
        for k in ("text_gradient", "text_arc", "text_warp", "text_shadow")
    ):
        return
    x, y, w, h = expected
    if h < 17 or len(row["text"]) < 2 or not re.search("[\u3400-\u9fff]", row["text"]):
        return
    if (
        h < 33
        and row.get("ink_box", [0, 0, 0, 0])[3] < 0.017 * frame.shape[1]
        and not row.get("light")
    ):
        return
    roi = np.s_[y : y + h, x : x + w]
    want = cv2.absdiff(source[roi], background[roi]).max(2).astype(float)
    actual = cv2.absdiff(frame[bounds], background[bounds]).max(2).astype(float)
    ref = np.where(want >= 35, want, 0).sum()
    got = actual[glyph].sum()
    if min(ref, got) < 1200 or not 0.42 < got / ref < 1.7:
        return
    # Count the exposed edges of strokes, including internal counters.
    outline = cv2.morphologyEx(
        glyph.astype("uint8"), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)
    )
    length = max(1, outline.sum() / 2)
    full = max(70, np.percentile(actual[glyph], 90))
    diff = (ref - got) / (length * full)
    result["ink_ratio"] = round(float(got / ref), 3)
    result["stroke_px"] = round(float(diff), 3)


def tune(e, candidate, row, metric, scale, canvas):
    if "stroke_px" in metric and abs(1 - metric["ink_ratio"]) > 0.047:
        old = e.get("text_outline", {}).get("width_pt", 0)
        if not old or e["text_outline"]["color"] == e["color"]:
            width = old + metric["stroke_px"] * 1.85 * 960 / (scale[0] * canvas[0])
            width = round(min(max(width, 0), max(3, old), 0.055 * e["font_size"]), 2)
            if width >= 0.07:
                candidate["text_outline"] = {"width_pt": width, "color": e["color"]}
            else:
                candidate.pop("text_outline", None)
    fit = row.get("letter_fit", {})
    if fit.get("offsets_pt"):
        _spacing(candidate, fit["offsets_pt"])
        x = metric["expected"][0] - metric["actual"][0]
        if abs(x) < metric["expected"][3] * 0.4:
            candidate["x"] = round(
                max(0, min(canvas[0] - candidate["w"], e["x"] + x / scale[0])), 3
            )
    return candidate
