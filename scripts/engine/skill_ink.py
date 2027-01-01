"""Source measurements for mixed-color numbers and page-wide native text."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise

import numpy as np


def advances(text):
    """Estimate token centers only. All decisions about color come from the ink."""
    weights = [
        0.32
        if ch.isspace()
        else 1.0
        if unicodedata.east_asian_width(ch) in ("F", "W")
        else 0.59
        for ch in text
    ]
    if text[-1] in "，。；！：、？":
        weights[-1] = 0.47
    return np.cumsum([0.0, *weights])


def accent_runs(rgb, background, glyphs, row):
    from skill_letterfit import accents

    measured = accents(rgb, background, glyphs, row)
    if measured:
        return measured
    text = row["text"]
    style = row.get("style", {})
    groups = list(re.finditer(r"\d+(?:,\d{3})*(?:[.．]\d+)?", text))
    if (
        not groups
        or row.get("freeze")
        or row.get("ink")
        or "text_gradient" in row.get("effects", {})
        or set(style) & {"spans", "color", "text_gradient", "text_outline"}
    ):
        return []
    x, y, w, h = row["ink_box"]
    if h < 10 or w < 12 or len(text) > 400:
        return []
    area = np.s_[y : y + h, x : x + w]
    mask = glyphs[area] > 0
    iy, ix = np.where(mask)
    if len(ix) < 12:
        return []
    paint = rgb[area][iy, ix].astype("float32")
    paper = background[area][iy, ix].astype("float32")
    plain = np.array(list(bytes.fromhex(row["color"][1:])), dtype="float32")
    # Reject antialias pixels and shadow shades explainable by the local paper and ordinary ink.
    basis = plain - paper
    shift = paint - paper
    alpha = np.clip(
        (basis * shift).sum(1) / np.maximum(1, (basis * basis).sum(1)), 0, 1
    )
    deviation = np.abs(shift - alpha[:, None] * basis).max(1)
    distinct = (
        (deviation >= 44) & (np.ptp(paint, axis=1) >= 48) & (np.abs(shift).max(1) >= 54)
    )
    if distinct.sum() < 10 or distinct.mean() > 0.8:
        return []
    counts = np.bincount(ix[distinct], minlength=w)
    columns = np.flatnonzero(counts >= max(1, round(h * 0.055)))
    if not len(columns):
        return []
    islands = np.split(
        columns, np.where(np.diff(columns) > max(3, round(h * 0.34)))[0] + 1
    )
    pos = advances(text)
    pos *= w / pos[-1]
    found = {}
    for island in islands:
        a, b = int(island[0]), int(island[-1]) + 1
        cx = (a + b) / 2
        token = min(
            groups, key=lambda g: abs((pos[g.start()] + pos[g.end()]) * 0.5 - cx)
        )
        start, end = token.span()
        expected = pos[end] - pos[start]
        if abs((pos[start] + pos[end]) * 0.5 - cx) > min(
            h * 0.88, expected * 0.36 + h * 0.36
        ):
            continue
        if not 0.42 * expected <= b - a <= 1.65 * expected or b - a < 0.18 * h:
            continue
        subset = (ix >= a) & (ix < b)
        colored = subset & distinct
        if (
            colored.sum() < max(10, 0.65 * subset.sum())
            or np.ptp(iy[colored]) < 0.43 * h
        ):
            continue
        samples = paint[colored]
        ink = np.median(samples, axis=0)
        core = np.abs(samples - ink).max(1) < 28
        if core.mean() < 0.68:
            continue
        # A CJK word next to a number must not cause the digits to be painted.
        digits = sum(ch.isdecimal() for ch in token.group())
        if not 0.26 * h * digits <= b - a <= 0.94 * h * digits + 0.12 * h:
            continue
        tone = (
            "#"
            + np.rint(np.median(samples[core], axis=0))
            .astype("uint8")
            .tobytes()
            .hex()
            .upper()
        )
        part = {"start": start, "end": end, "color": tone}
        if "bold" not in style and colored.sum() / ((b - a) * h) > 0.355:
            part["bold"] = True
        found.setdefault(start, []).append(part)
    return [runs[0] for _, runs in sorted(found.items()) if len(runs) == 1]


def apply_runs(texts, metrics, groups):
    """Intersect highlights with measured line runs without altering text or break indices."""
    rows = {m["id"]: m for m in metrics}
    joined = {g["id"]: g["lines"] for g in groups}
    joins = {g["id"]: g.get("joins", []) for g in groups}
    for e in texts:
        if "brush_glyphs" in e:
            continue
        offset = 0
        accents = []
        spaces = joins.get(e["id"], [])
        for i, key in enumerate(joined.get(e["id"], [e["id"]])):
            row = rows[key]
            for run in row.get("accent_runs", []):
                accents.append(
                    {**run, "start": offset + run["start"], "end": offset + run["end"]}
                )
            offset += len(row["text"]) + (len(spaces[i]) if i < len(spaces) else 0)
        if not accents:
            continue
        base = e.get("spans", [])
        points = sorted({p[k] for p in base + accents for k in ("start", "end")})
        parts = []
        for a, b in pairwise(points):
            active = [p for p in base + accents if p["start"] <= a < p["end"]]
            if active:
                parts.append(
                    {
                        **{k: v for p in active for k, v in p.items()},
                        "start": a,
                        "end": b,
                    }
                )
        e["spans"] = parts


def anchor_line(e, row, canvas):
    """Keep the source's first glyph as anchor when centering would consume the margin."""
    width = canvas[0]
    x, _, w, h = row["ink_box"]
    leading_number = any(s["start"] == 0 for s in row.get("accent_runs", ()))
    title = w >= width * 0.70 and h * 960 / width >= 23
    if (
        row.get("freeze")
        or not (title or leading_number)
        or len(e["text"]) < 4
        or set(row.get("style", {}))
        & {"align", "spans", "tracking_pt", "text_arc", "text_warp"}
    ):
        return e
    em = e["font_size"] * width / 960
    e["align"] = "left"
    # A digit usually has a narrow left side bearing even in a heavy face.
    e["x"] = max(0, round(x - (em * 0.05 if leading_number else 0), 3))
    e["w"] = min(width - e["x"], round(w + max(12, em * 0.68), 3))
    row["anchor_left"] = True
    if e["text"][-1] in "？！，。；：、" and not e.get("spans"):
        # Office counts the entire ending punctuation advance even when its right part is blank.
        end = len(e["text"])
        e["spans"] = [
            {
                "start": end - 1,
                "end": end,
                "tracking_pt": round(-min(39, e["font_size"] * 0.43), 2),
            }
        ]
    return e


def shift_anchor(candidate, original, metric, scale, canvas):
    if metric.get("status") != "measured":
        return candidate
    left, _, width, height = metric["expected"]
    actual, _, painted, _ = metric["actual"]
    if abs(left - actual) > height * 0.65 or not 0.8 < painted / width < 1.2:
        return candidate
    x = round(
        max(
            0,
            min(
                canvas[0] - width / scale[0], original["x"] + (left - actual) / scale[0]
            ),
        ),
        4,
    )
    candidate["x"] = x
    candidate["w"] = min(original["w"], canvas[0] - x)
    return candidate


def phrase_line(element, row):
    """Only ordinary, centered CJK lines have predictable advances between marks."""
    return (
        element.get("source") == "pro-ocr-line"
        and element.get("align") == "center"
        and not row.get("freeze")
        and not (set(row.get("style", {})) & {"spans", "tracking_pt", "align"})
        and not (set(element) & {"text_warp", "text_arc", "text_gradient"})
        and re.fullmatch(
            r"[\u3400-\u9fff]{3,}(?:[，、；：][\u3400-\u9fff]{3,})+[。！？]?",
            row["text"],
        )
        is not None
    )


def measure_phrases(frame, source, result, text):
    """Locate each phrase independently, away from punctuation and adjacent graphics."""
    import cv2

    x, y, w, h = result["expected"]
    pad = round(h * 0.60)
    pitch = w / len(text)
    if h < 14 or not 0.72 * h <= pitch <= 1.45 * h:
        return
    shifts = []
    for phrase in re.finditer(r"[\u3400-\u9fff]+", text):
        left = round(x + (phrase.start() + 0.45) * pitch)
        right = round(x + (phrase.end() - 0.45) * pitch)
        start = max(0, left - pad)
        patch = source[y : y + h, left:right]
        area = frame[y : y + h, start : right + pad]
        if np.std(patch, axis=(0, 1)).max() < 15:
            return
        scores = cv2.matchTemplate(area, patch, cv2.TM_CCOEFF_NORMED)[0]
        offset = int(scores.argmax())
        dx = left - start - offset
        if scores[offset] < 0.52 or abs(dx) >= pad:
            return
        shifts.append([phrase.start(), dx])
    if len(shifts) >= 2:
        result["phrase_offsets_px"] = shifts


def fit_phrases(element, metric, scale, canvas):
    """Change the space after a mark, keeping all characters in one editable line."""
    shifts = metric.get("phrase_offsets_px", [])
    if not shifts or element.get("spans") or abs(metric["size_error"][1]) > 2:
        return None
    factor = 960 / (scale[0] * canvas[0])
    spans = []
    for (_, before), (start, after) in pairwise(shifts):
        delta = (after - before) * factor
        if abs(delta) > 0.32 * element["font_size"]:
            return None
        tracking = round(element.get("tracking_pt", 0) + delta, 2)
        if not -40 <= tracking <= 100:
            return None
        spans.append({"start": start - 1, "end": start, "tracking_pt": tracking})
    if max(abs(b[1] - a[1]) for a, b in pairwise(shifts)) < 3:
        return None
    # Center alignment redistributes half the change to each end of the line.
    dx = (shifts[0][1] + shifts[-1][1]) / 2
    x = element["x"] + dx / scale[0]
    y = element["y"] + metric["offset"][1] / scale[1]
    if 0 <= x <= canvas[0] - element["w"] and 0 <= y <= canvas[1] - element["h"]:
        return {**element, "x": round(x, 4), "y": round(y, 4), "spans": spans}
    return None
