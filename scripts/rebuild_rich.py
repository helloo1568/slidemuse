"""Detect high-confidence local type accents and native title effects from image evidence."""
from __future__ import annotations

import re
import unicodedata

import numpy as np
from PIL import ImageColor


def hex_color(rgb):
    return "#" + bytes(np.rint(rgb).astype(np.uint8)).hex().upper()


def text_range(text, left, right):
    """Estimate a span from visible advances, ignoring outer whitespace."""
    widths = [1 if unicodedata.east_asian_width(c) in "WF" else
              .30 if c.isspace() else .58 for c in text]
    ends = np.cumsum(widths)
    centers = (ends - np.array(widths)/2) / ends[-1]
    indices = [i for i, x in enumerate(centers) if left <= x <= right and not text[i].isspace()]
    if not indices or len(indices) == len(text.strip()):
        return None
    return indices[0], indices[-1] + 1


def gradient(rgb, mask):
    # Interior pixels avoid antialiased blends with the surrounding background.
    core = mask.copy()
    core[1:-1, 1:-1] &= mask[:-2, 1:-1] & mask[2:, 1:-1] & mask[1:-1, :-2] & mask[1:-1, 2:]
    y, x = np.nonzero(core)
    if len(x) < 240:
        return
    colors = rgb[core]
    for axis, angle in ((x, 0), (y, 90)):
        span = np.ptp(axis)
        if span < 24:
            continue
        bins = np.minimum(11, (axis - axis.min()) * 12 // span)
        groups = [np.median(colors[bins == i], axis=0) for i in range(12) if (bins == i).sum() >= 8]
        if len(groups) < 9:
            continue
        change = np.diff(groups, axis=0)
        if (np.abs(groups[-1] - groups[0]).max() < 34 or np.max(np.abs(change)) > 32
                or (np.abs(change).max(axis=1) > 2).sum() < 6):
            continue
        start = np.median(colors[axis <= axis.min() + span*.018], axis=0)
        end = np.median(colors[axis >= axis.max() - span*.018], axis=0)
        for a, b in [(start, end), (end, start)]:
            yield {"text_gradient": {"start": hex_color(a), "end": hex_color(b), "angle": angle}}


def variants(e, rgb, current, bg, scale, families, latin):
    fill = np.array(ImageColor.getrgb(e.get("color", "#172B4D")))
    mask = np.max(np.abs(rgb - bg), axis=2) > 38
    old = np.max(np.abs(current - bg), axis=2) > 38
    y, x = np.nonzero(mask)
    oy, ox = np.nonzero(old)
    if min(len(x), len(ox)) < 90 or min(np.ptp(x), np.ptp(ox)) < 20:
        return
    width, prev = int(np.ptp(x)), int(np.ptp(ox))
    if (abs(width-prev) > max(8, prev*.04) and abs(int(np.ptp(y))-int(np.ptp(oy))) <= 2
            and abs(len(x)/len(ox)-1) < .14):
        estimate = (width-prev) / (scale * max(1, len(e["text"])-1))
        for spacing in dict.fromkeys([round(estimate*4)/4, round(estimate, 1)]):
            if .2 <= abs(spacing) <= 10:
                yield {"tracking_pt": spacing}
    # Ignore all colors explainable as ordinary blending of text with the background.
    pixels = rgb[mask]
    v = fill - bg
    factor = np.clip(((pixels-bg) @ v) / max(1, v @ v), 0, 1)
    other = np.abs(pixels-bg-factor[:, None]*v).max(axis=1) > 24
    if other.sum() < max(50, len(x)*.035):
        # Only trial changes to a Latin segment when the surrounding CJK glyphs
        # still agree. Never replace the approved string with recognized text.
        if not re.search(r"[\u3400-\u9fff]", e["text"]):
            return
        mismatch = np.abs(current-rgb).max(axis=2) > 45
        if mismatch.sum() < 80 or (mismatch & old).sum() > .7 * len(ox):
            return
        weights = np.array([1 if unicodedata.east_asian_width(c) in "WF" else
                            .30 if c.isspace() else .58 for c in e["text"]])
        positions = ox.min() + np.r_[0, weights.cumsum()] * prev / weights.sum()
        for token in re.finditer(r"[a-zA-Z0-9][a-zA-Z0-9.%+-]+", e["text"]):
            start, end = token.span()
            l, r = max(0, int(positions[start])-5), int(positions[end])+6
            # A wider word also displaces every following glyph. In that case
            # require an unchanged prefix and a clear mismatch starting in this token.
            fraction = mismatch[:, l:r].sum() / mismatch.sum()
            anchored = l > ox.min()+12 and mismatch[:, :l].sum() < .05 * mismatch.sum()
            if fraction < .55 and not (anchored and fraction >= .30):
                continue
            mark = {"start": start, "end": end}
            for family in [None, *latin[:2]]:
                if family == e.get("font", "Arial"):
                    continue
                part = dict(mark, font=family) if family else mark
                if family:
                    yield {"spans": [part]}
                yield {"spans": [dict(part, bold=not e.get("bold", False))]}
            break
        return
    values, counts = np.unique(pixels[other].astype(np.uint8).view("V3").ravel(), return_counts=True)
    peak = int(counts.argmax())
    if counts[peak] < max(40, other.sum()*.12):
        yield from gradient(rgb, mask)
        return
    accent = np.frombuffer(values[peak], dtype=np.uint8).astype(int)
    active = (np.abs(pixels-accent).max(axis=1) <= 8)
    ax, ay = x[active], y[active]
    if np.ptp(ax) >= width*.82:
        if (np.abs(pixels-fill).max(axis=1) < 10).mean() > .10:
            for size in (.5, 1, 1.5, 2, 3):
                yield {"text_outline": {"color": hex_color(accent), "width_pt": size}}
        return
    span = text_range(e["text"], (ax.min()-x.min())/width, (ax.max()-x.min())/width)
    if not span:
        return
    start, end = span
    mark = {"start": start, "end": end, "color": hex_color(accent)}
    bold = not e.get("bold", False)
    yield {"spans": [mark]}
    yield {"spans": [dict(mark, bold=bold)]}
    height_ratio = (np.ptp(ay)+1)/(np.ptp(oy)+1)
    if .75 <= height_ratio <= 1.5 and abs(height_ratio-1) > .08:
        size = round(e.get("font_size", 20)*height_ratio)
        if size:
            for weight in (bold, not bold):
                yield {"spans": [dict(mark, font_size=size, bold=weight)]}
    for font in families[:2]:
        if font != e.get("font", "Arial"):
            yield {"spans": [dict(mark, font=font)]}


def screen_rich(e, reference, rendered, scale, families, latin=()):
    if len(e["text"]) < 2 or "\n" in e["text"] or min(reference.size) < 12:
        return
    rgb = np.asarray(reference, dtype=np.int16)
    current = np.asarray(rendered, dtype=np.int16)
    diff = np.abs(rgb-current)
    if np.count_nonzero(diff.max(axis=2) > 36) < 60:
        return
    rim = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    bg = np.median(rim, axis=0).astype(int)
    if np.count_nonzero(np.abs(rim-bg).max(axis=1) > 12) > .04*len(rim):
        return
    patches = list(variants(e, rgb, current, bg, scale, families, latin))
    if patches:
        return {"ref": rgb, "background": hex_color(bg), "error": int(diff.sum()), "variants": patches}
