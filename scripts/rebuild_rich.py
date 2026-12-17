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


def warp_variants(e, x, y, ox, oy, shape):
    # Envelope warps stretch the title to the box. Sample seven vertical
    # sections to distinguish changes in baseline from changes in thickness.
    h, w = shape
    if (not 3 <= len(e["text"]) <= 48 or np.ptp(x) < .87*w or np.ptp(y) < .78*h
            or np.ptp(y) < max(40, 1.25*np.ptp(oy)) or np.ptp(x) < .8*np.ptp(ox)):
        return
    bins = np.minimum(6, x*7//w)
    bands = [y[bins == i] for i in range(7)]
    if min(map(len, bands)) < 30:
        return
    edges = np.array([np.percentile(b, [2, 98]) for b in bands])
    center = edges.mean(axis=1)
    thickness = edges[:, 1]-edges[:, 0]
    if np.ptp(center) > h*.10:
        for preset in ("wave1", "wave2", "doubleWave1"):
            yield {"text_warp": preset}
            # Nonstandard wave height. Limit extra probes to visibly oscillating
            # titles, leaving simple slants and plain text alone.
            if np.ptp(center - np.linspace(center[0], center[-1], 7)) > .14*h:
                for amplitude in (6250, 20000):
                    yield {"text_warp": preset, "wave_adjust": amplitude}
        for preset in ("curveUp", "curveDown", "slantUp", "slantDown"):
            yield {"text_warp": preset}
    if np.ptp(thickness) > h*.12:
        for preset in ("inflate", "deflate", "deflateInflate", "fadeLeft", "fadeRight"):
            yield {"text_warp": preset}


def brush_variant(rgb, mask, old, ox, oy):
    # Only trace a single continuous stroke separated from unchanged lettering.
    top = oy.max()+3
    if top >= len(mask) or np.count_nonzero(mask[:top] ^ old[:top]) > .03*len(ox):
        return
    ink = mask[top:]
    cols = np.flatnonzero(ink.any(axis=0))
    if (len(cols) < max(60, np.ptp(ox)*.45) or np.ptp(cols)+1 != len(cols)
            or cols[0] < ox.min()-.2*np.ptp(ox) or cols[-1] > ox.max()+.2*np.ptp(ox)):
        return
    strand = ink[:, cols]
    upper = strand.argmax(axis=0)
    lower = len(ink)-strand[::-1].argmax(axis=0)
    thickness = lower-upper
    if (not np.array_equal(thickness, strand.sum(axis=0)) or np.median(thickness) < 2
            or thickness.max() > .28*np.ptp(oy) or np.ptp(upper+lower) < 7
            or np.max(np.abs(np.diff(upper+lower))) > 8):
        return
    colors = rgb[top:][ink]
    color = np.median(colors, axis=0)
    if np.mean(np.max(np.abs(colors-color), axis=1) < 16) < .60:
        return
    h, w = mask.shape
    steps = np.linspace(0, len(cols)-1, min(125, len(cols)//4), dtype=int)
    points = [[round(float(cols[i]+edge)/w, 6), round(float(top+row[i])/h, 6)]
              for row, indices, edge in ((upper, steps, 0), (lower, steps[::-1], 1)) for i in indices]
    return {"brush_stroke": {"color": hex_color(color), "points": points}}


def arc_variant(e, x, y, ox, oy):
    # Compare both wings with the centre. A tilted line has opposite signs.
    if not (3 <= len(e["text"]) <= 48 and np.ptp(y) >= max(32, np.ptp(oy)*1.3)):
        return
    def bend(xs, ys):
        pos = (xs - xs.min()) / np.ptp(xs)
        groups = [ys[pos < .22], ys[(pos > .38) & (pos < .62)], ys[pos > .78]]
        if min(map(len, groups)) < 24:
            return np.zeros(2)
        left, middle, right = [np.mean(g) for g in groups]
        return np.array([left-middle, right-middle])

    delta = bend(x, y) - bend(ox, oy)
    if delta.prod() > 0 and min(abs(delta)) > max(8, .14*np.ptp(y)):
        yield {"text_arc": "up" if delta[0] > 0 else "down"}


def depth_variants(x, y, ox, oy, accent, scale, shaded):
    # A solid extrusion grows on two adjacent edges, unlike a centred stroke.
    left, right = int(ox.min()-x.min()), int(x.max()-ox.max())
    top, bottom = int(oy.min()-y.min()), int(y.max()-oy.max())
    dx, dy = right-left, bottom-top
    if (min(abs(dx), abs(dy)) < 2 or max(abs(dx), abs(dy)) > min(abs(dx), abs(dy))*2
            or max(abs(min(left, right)), abs(min(top, bottom))) > (3 if shaded else 1)):
        return
    direction = ("Bottom" if dy > 0 else "Top") + ("Right" if dx > 0 else "Left")
    # PowerPoint oblique camera projects about .21 of the depth on each axis.
    estimate = round((abs(dx)+abs(dy))/(.42*scale))
    # The flat material is still shaded by the light rig. Try inverse shading
    # and retain the sampled colour as a fallback for different renderers.
    corrected = hex_color(np.minimum(255, accent / .60))
    if shaded:
        # Bevels also shift the near edge inward. Bound the search to nearby
        # combinations of front/back bevel width and extrusion thickness.
        inset = max(0, -min(left, right), -min(top, bottom))
        for width in ((1.5, 3) if not inset else (3, 5) if inset == 1 else (5, 7)):
            depth = max(1, min(40, estimate-round(2*width)))
            for style in ("circle", "angle", "softRound", "artDeco"):
                yield {"text_depth": {"color": corrected, "depth_pt": max(1, depth-1), "direction": direction,
                                      "bevel": style, "bevel_pt": width}}
        if inset:
            return
    for depth in (estimate, estimate-1, estimate+1):
        if 1 <= depth <= 40:
            for color in dict.fromkeys((corrected, hex_color(accent))):
                yield {"text_depth": {"color": color, "depth_pt": depth, "direction": direction}}


def multiline(e, rgb, current, bg, scale, families, latin):
    lines = e["text"].split("\n")
    if not 2 <= len(lines) <= 12 or not all(s.strip() for s in lines):
        return
    bands = []
    for pixels in (rgb, current):
        rows = (np.abs(pixels-bg).max(axis=2) > 38).any(axis=1)
        runs = np.flatnonzero(np.diff(np.r_[False, rows, False])).reshape(-1, 2)
        if len(runs) != len(lines) or min(runs[:, 1]-runs[:, 0]) < 8:
            return
        bands.append(runs)
    start, stop = np.minimum(*bands)[:, 0], np.maximum(*bands)[:, 1]
    if (start[1:] <= stop[:-1]).any():
        return
    offset = 0
    choices = []
    for line, a, b in zip(lines, start, stop):
        candidates = []
        if np.count_nonzero(np.abs(rgb[a:b]-current[a:b]).max(axis=2) > 36) >= 60:
            for patch in variants(dict(e, text=line), rgb[a:b], current[a:b], bg, scale, families, latin, title=False):
                if "spans" in patch:
                    span = patch["spans"][0]
                    candidates.append(dict(span, start=offset+span["start"], end=offset+span["end"]))
        if candidates:
            choices.append((int(a), int(b), candidates))
        offset += len(line)+1
    if choices:
        # Compare rows independently in the same sample deck, avoiding a Cartesian product.
        patches = [{"spans": [options[i % len(options)] for _, _, options in choices]}
                   for i in range(max(len(options) for _, _, options in choices))]
        cuts = [0, *map(int, (stop[:-1]+start[1:])//2), len(rgb)]
        return patches, [(a, b) for a, b, _ in choices], cuts


def variants(e, rgb, current, bg, scale, families, latin, *, title=True):
    fill = np.array(ImageColor.getrgb(e.get("color", "#172B4D")))
    mask = np.max(np.abs(rgb - bg), axis=2) > 38
    old = np.max(np.abs(current - bg), axis=2) > 38
    y, x = np.nonzero(mask)
    oy, ox = np.nonzero(old)
    if min(len(x), len(ox)) < 90 or min(np.ptp(x), np.ptp(ox)) < 20:
        return
    if title:
        if y.max() > oy.max()+5 and (stroke := brush_variant(rgb, mask, old, ox, oy)):
            yield stroke
            return
        yield from warp_variants(e, x, y, ox, oy, mask.shape)
        yield from arc_variant(e, x, y, ox, oy)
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
            if title:
                # Interior highlights and midtones beyond flat fill/side colours.
                inset = old[1:-1, 1:-1] & old[1:-1, :-2] & old[1:-1, 2:] & old[:-2, 1:-1] & old[2:, 1:-1]
                core = rgb[1:-1, 1:-1][inset]
                shaded = ((np.abs(core-fill).max(axis=1) > 9) & (np.abs(core-accent).max(axis=1) > 20)
                          & (np.abs(core-bg).max(axis=1) > 30)).sum() > .08*len(core)
                depth = list(depth_variants(x, y, ox, oy, accent, scale, shaded))
                yield from depth
                if depth and shaded:
                    return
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
    if len(e["text"]) < 2 or min(reference.size) < 12:
        return
    rgb = np.asarray(reference, dtype=np.int16)
    current = np.asarray(rendered, dtype=np.int16)
    diff = np.abs(rgb-current)
    if np.count_nonzero(diff.max(axis=2) > 36) < 60:
        return
    rim = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    bg = np.median(rim, axis=0).astype(int)
    if np.count_nonzero(np.abs(rim-bg).max(axis=1) > 12) > .04*len(rim):
        # A full-box warp touches the edges. Permit only antialiased blends
        # of the expected ink and a stable background, never textured borders.
        vector = np.array(ImageColor.getrgb(e.get("color", "#172B4D"))) - bg
        amount = np.clip((rim-bg) @ vector / max(1, vector @ vector), 0, 1)
        if ("\n" in e["text"] or np.max(np.abs(rim-bg-amount[:, None]*vector)) > 12
                or np.mean(amount < .05) < .55):
            return
        mask = np.max(np.abs(rgb-bg), axis=2) > 38
        old = np.max(np.abs(current-bg), axis=2) > 38
        y, x = np.nonzero(mask)
        oy, ox = np.nonzero(old)
        if min(len(x), len(ox)) < 90:
            return
        patches = list(warp_variants(e, x, y, ox, oy, mask.shape))
        if patches:
            return {"ref": rgb, "background": hex_color(bg), "error": int(diff.sum()), "variants": patches}
        return
    if "\n" in e["text"]:
        result = multiline(e, rgb, current, bg, scale, families, latin)
        if not result:
            return
        patches, bands, cuts = result
        return {"ref": rgb, "background": hex_color(bg), "error": int(diff.sum()), "variants": patches,
                "bands": bands, "cuts": cuts, "row_errors": [int(diff[a:b].sum()) for a, b in bands]}
    patches = list(variants(e, rgb, current, bg, scale, families, latin))
    if patches:
        return {"ref": rgb, "background": hex_color(bg), "error": int(diff.sum()), "variants": patches}
