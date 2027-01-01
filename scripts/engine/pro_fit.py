"""Fit editable text using measured source ink, then calibrate it using actual Office pixels."""

from __future__ import annotations

import copy
import re
from functools import lru_cache

import cv2
import numpy as np
from pro_common import region
from pro_type import BASIC as CJK
from pro_type import (
    DISPLAY,
    FONTS,
    LATIN,
    LATIN_DISPLAY,
    canonical,
)


@lru_cache(maxsize=24)
def font(path, heavy=False):
    from skill_fonts import measured_font

    return measured_font(path, 96, heavy)


def rendering_score(sample, goal):
    h, w = goal.shape
    if goal.dtype == np.bool_:
        goal = goal.astype(np.uint8)
    of = cv2.resize(sample, (min(960, w), min(h, 72)), interpolation=cv2.INTER_AREA)
    ref = cv2.resize(goal, of.shape[::-1], interpolation=cv2.INTER_AREA)
    kernel = (3, 3)
    a = cv2.GaussianBlur(of.astype("float32") / 255, kernel, 0.8)
    b = cv2.GaussianBlur(ref.astype("float32"), kernel, 0.8)
    return float(np.mean(np.abs(a - b)) + abs(float(a.mean() - b.mean())) * 0.5)


def stroke_profile(ink):
    """Relative horizontal and vertical stroke mass at two scales, independent of color."""
    mask = (ink > 0).astype("uint8")
    density = float(mask.mean())
    values = [density]
    for fraction in (0.26, 0.38):
        reach = max(3, round(mask.shape[0] * fraction))
        hx, vy = [
            float(
                cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones(shape, np.uint8)).mean()
            )
            / max(0.001, density)
            for shape in ((1, reach), (reach, 1))
        ]
        values.extend((hx, vy, hx / max(0.06, hx + vy)))
    return np.array(values)


def match_font(raw, goal, opts, display=False, record=None):
    from pro_type import CJK as pattern

    is_cjk = bool(pattern.search(raw))
    regular = CJK if is_cjk else LATIN + CJK[:2]
    extra = DISPLAY if is_cjk else LATIN_DISPLAY
    requested = canonical(opts.get("font", ""))
    from skill_font_catalog import measuring_options

    choices, fallback = measuring_options(raw, opts, display, requested, regular, extra)
    ranking = []
    goal_h, goal_w = goal.shape
    target = stroke_profile(goal) if display and is_cjk and not requested else None
    thickness = {}
    original = {}
    shape_error = {}
    for family, filename, bold in choices:
        path = FONTS / filename
        face = font(str(path), bold)
        mask = face.getmask(raw, "L")
        bounds = mask.getbbox()
        if not bounds:
            continue
        x, y, r, b = bounds
        pix = np.asarray(mask, dtype=np.uint8).reshape(mask.size[::-1])[y:b, x:r]
        em = 96 * goal_h / (b - y)
        nominal = goal_h * (r - x) / (b - y)
        track = (goal_w - nominal) / max(1, len(raw) - 1) if len(raw) > 1 else 0.0
        cost = rendering_score(pix, goal) + min(0.3, abs(track / em) * 0.63)
        original[family, bold] = cost
        if target is not None:
            # Thick Song headlines can look like plain bold sans at thumbnail size.
            # Compare the relative weight of long horizontal and vertical strokes too.
            profile = stroke_profile(pix > 115)
            shape_error[family, bold] = float(
                np.dot(
                    np.abs(target - profile), [0.32, 0.14, 0.12, 0.4, 0.14, 0.11, 0.47]
                )
            )
            cost += shape_error[family, bold]
            thickness[family, bold] = float(profile[0])
        ranking.append((cost, family, bold, em, track))
    if not ranking:
        raise ValueError("这段文字没有可测量的笔画，请检查原文和字体")
    ranking.sort(key=lambda candidate: candidate[0])
    chosen = ranking[0]
    basic = [i for i in ranking if any(i[1] == f[0] for f in regular)]
    baseline = basic[0] if basic else None
    # Preserve ordinary type if an artistic alternative only wins by noise.
    if not requested and baseline:
        improvement = shape_error.get(baseline[1:3], 0) - shape_error.get(
            chosen[1:3], 0
        )
        if (
            chosen is baseline
            or baseline[0] - chosen[0] < 0.034
            or (chosen[0] > 0.91 * baseline[0] and improvement < 0.12)
        ):
            chosen = min(basic, key=lambda item: original[item[1:3]])
    if record is not None:
        record.update(
            {
                "font": chosen[1],
                "bold": chosen[2],
                "specified": bool(requested),
                "display": any(chosen[1] == e[0] for e in extra),
                "difference": round(float(chosen[0]), 4),
                "candidates": [
                    {"font": s[1], "bold": s[2], "difference": round(float(s[0]), 4)}
                    for s in ranking[:3]
                ],
                "scope": "按可用字体比较字形，差值越小越接近。不能由位图确认原字体名称。",
            }
        )
        if fallback:
            record.update(
                requested_font=opts.get("font", ""),
                fallback=fallback,
                requested_bold=opts.get("bold"),
                replacement=chosen[1],
            )
        if target is not None:
            record["ink_share"] = round(float(target[0]), 3)
            record["font_share"] = round(thickness[chosen[1], chosen[2]], 3)
    return chosen


def is_heavy(ink, content):
    return bool(ink.mean() > 0.31 and re.search("[\u3400-\u9fff]", content))


def space_headline(element, overrides):
    """Avoid fused CJK strokes while retaining the measured line width."""
    text = element["text"]
    if (
        overrides.keys() & {"font_size", "tracking_pt", "text_outline", "spans"}
        or len(re.findall(r"[\u3400-\u9fff]", text)) < 3
    ):
        return element
    track = element.get("tracking_pt", 0)
    headline = (
        element.get("bold")
        and element.get("text_outline")
        and element["font_size"] >= 42
    )
    if track >= (-0.025 if headline else -0.070) * element["font_size"]:
        return element
    span = sum(0.30 if c.isspace() else 0.55 if c.isascii() else 1.0 for c in text)
    size = max(
        element["font_size"] * 0.72,
        element["font_size"] + track * (len(text) - 1) / span,
    )
    element["font_size"] = round(size, 2)
    element["tracking_pt"] = 0.0
    if headline:
        element["text_outline"]["width_pt"] = min(
            element["text_outline"]["width_pt"], round(size * 0.013, 2)
        )
    return element


def quantity_tail(text, opts):
    """A wrapped measurement ends a sentence. Its full stop has a wide empty advance."""
    return not (opts.keys() & {"font_size", "tracking_pt", "align"}) and bool(
        re.fullmatch(
            r"[+\-−]?\d{1,6}(?:[.,]\d{1,3})?\s*(?:分钟|小时|秒|天|个月|年|公斤|公里|千米|千瓦时|米|元|万元|亿元|万吨|吨|万|亿|人|人次|亿人次|倍|%|％)[。，；、]",
            text.strip(),
        )
    )


def make_text(row, glyphs, canvas):
    width, height = canvas
    unit = 960 / width
    x, y, w, h = row["ink_box"]
    ink = glyphs[y : y + h, x : x + w]
    content = row["text"]
    opts = row.get("style", {})
    if not content or not content.strip() or len(content) > 400 or "\n" in content:
        raise ValueError(f"{row['id']} 每个测量框应只含一行文字")
    # Estimate title status from measured ink, never from the headline wording alone.
    display = h * unit >= 27 and len(content) <= 56 and not content.isdecimal()
    evidence = {}
    _score, family, bold, em, track = match_font(content, ink, opts, display, evidence)
    if display or evidence.get("display") or evidence.get("fallback"):
        row["font_match"] = evidence
    if "font_size" in opts and "tracking_pt" not in opts and len(content) > 1:
        # A manual size overrides the estimate used to measure the font's advance.
        # Recompute spacing at that size before trying it in Office.
        advance = w - track * (len(content) - 1)
        chosen_em = float(opts["font_size"]) / unit
        track = (w - advance * chosen_em / em) / (len(content) - 1)
        em = chosen_em
    # Letter spacing is bounded for ordinary words. Explicitly spaced two-character titles are common.
    track = np.clip(
        track, -em * 0.19, min(48 / unit, em * (0.85 if len(content) <= 3 else 0.34))
    )
    font_pt = round(em * unit, 2)
    tail = em * 1.38 if content[-1] in "，、。：！：；」｜|" else 0
    if x + w + tail / 2 > width:
        tail = max(em * 0.70, 2 * (width - x - w))
    boxw = min(width, w + max(em * 0.62, tail, 12))
    boxh = min(height, max(h * 1.26, em * 1.4))
    left = np.clip(x + w / 2 - boxw / 2, 0, width - boxw)
    tail_line = quantity_tail(content, opts)
    edge_limit = 0.97 if opts.get("align") == "left" or bold else 0.8
    edge_mark = (
        content[-1] in "。，、：；"
        and width - x - w < em * edge_limit
        and "tracking_pt" not in opts
        and opts.get("align", "left") == "left"
    )
    if tail_line:
        track = np.clip(track, -em * 0.045, em * 0.055)
    if opts.get("align") == "left" or tail_line or edge_mark:
        # A measured left edge belongs to the visible glyphs. Leave the extra
        # advance of a trailing full-width mark on the right of the paragraph.
        left = max(0, x - max(1.0, em * 0.035))
        boxw = min(width - left, boxw)
    top = np.clip(y + h / 2 - boxh / 2, 0, height - boxh)
    e = {
        "type": "text",
        "id": row["id"],
        "source": "pro-ocr-line",
        "name": content[:36],
        "x": round(float(left), 3),
        "y": round(float(top), 3),
        "w": round(float(boxw), 3),
        "h": round(float(boxh), 3),
        "text": content,
        "font": family,
        "font_size": font_pt,
        "bold": bold,
        "color": row["color"],
        "margin": 0,
        "line_spacing": 1.0,
        "align": "left" if tail_line or edge_mark else "center",
        "valign": "middle",
        "tracking_pt": round(float(track * unit), 2),
    }
    if bold and h >= 65 and is_heavy(ink, content):
        e["text_outline"] = {
            "color": row["color"],
            "width_pt": round(min(2.4, font_pt * 0.023), 2),
        }
    if (
        display
        and family in {"STZhongsong", "SimSun", "STSong"}
        and evidence.get("ink_share", 0) - evidence.get("font_share", 1) > 0.095
        and "text_outline" not in opts
    ):
        e["text_outline"] = {
            "color": row["color"],
            "width_pt": round(min(2.4, font_pt * 0.032), 2),
        }
    if "name" in row:
        e["name"] = row["name"]
    for k in ("text_gradient", "text_shadow"):
        if k in row.get("effects", {}) and not (
            "color" in opts and k == "text_gradient"
        ):
            e[k] = row["effects"][k]
    permitted = {
        "font_size",
        "align",
        "text_outline",
        "text_shadow",
        "text_gradient",
        "color",
        "bold",
        "font",
        "tracking_pt",
        "italic",
        "spans",
        "text_warp",
        "text_arc",
        "wave_adjust",
        "text_depth",
    }
    if set(opts) - permitted:
        raise ValueError(f"不支持的文字样式 {set(opts) - permitted}")
    if opts.get("align", "center") not in ("left", "center", "right"):
        raise ValueError("align 请使用 left、center 或 right")
    e.update(opts)
    e["font"] = family
    e["bold"] = bold
    from skill_font_catalog import cursive_number

    if evidence.get("fallback") and cursive_number(content, opts, opts.get("font")):
        e["italic"] = True
    if edge_mark and all(s["end"] < len(content) for s in e.get("spans", [])):
        # The trailing blank advance of a full-width mark may force Office to shift the entire line.
        # Only condense that blank, never change the agreed punctuation or the preceding words.
        e["spans"] = [
            *e.get("spans", []),
            {
                "start": len(content) - 1,
                "end": len(content),
                "tracking_pt": round(-min(39, 0.56 * e["font_size"]), 2),
            },
        ]
    if "text_warp" in e and "text_arc" in e:
        raise ValueError("同一行只指定一种文字变形")
    if "wave_adjust" in e and e.get("text_warp") not in {
        "wave1",
        "wave2",
        "doubleWave1",
    }:
        raise ValueError("波形幅度需要与波形标题一起使用")
    if "font_size" in opts and "tracking_pt" not in opts and is_heavy(ink, content):
        e["tracking_pt"] = max(e["tracking_pt"], -0.055 * e["font_size"])
    for k in ("text_gradient", "text_shadow", "text_outline"):
        if k in e and e[k] is False:
            e.pop(k)
    if e["x"] + e["w"] > width:
        e["w"] = width - e["x"]
    if e["y"] + e["h"] > height:
        e["h"] = height - e["y"]
    from skill_edit import script_spacing
    from skill_ink import anchor_line

    return script_spacing(
        anchor_line(space_headline(e, opts), row, canvas),
        opts,
        row["ink_box"][2] * 960 / canvas[0],
    )


def measure(frame, base, ref, element, row, scale):
    """Measure the native paint against its own clean underlay, not against the source text."""
    width, height = frame.shape[1], frame.shape[0]
    sx, sy = scale
    x, y, w, h = row["ink_box"]
    a, b, c, d = (
        round(x * sx),
        round(y * sy),
        max(1, round(w * sx)),
        max(1, round(h * sy)),
    )
    c = min(width - a, c)
    d = min(height - b, d)
    extra = (
        round(d * 0.52)
        if quantity_tail(element.get("text", ""), row.get("style", {}))
        else 0
    )
    bounds = region([a, b, c, d], (width, height), max(5, extra, round(d * 0.26)))
    from skill_ink import phrase_line

    phrases = phrase_line(element, row)
    if row.get("anchor_left") or phrases:
        # A shifted first character may sit outside the usual measurement crop.
        extra = max(extra, round(d * 0.75))
        bounds = (bounds[0], slice(max(0, a - extra), min(width, a + c + extra)))
    target = ref[bounds]
    tile = frame[bounds]
    delta = cv2.absdiff(tile, base[bounds]).max(axis=2)
    # Native shapes or a touching neighbour can also differ. Restrict components to the expected baseline.
    mask = (delta > 48).astype("uint8")
    n, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
    valid = np.zeros(n, bool)
    for i in range(1, n):
        if stats[i, 4] < max(2, d * d * 0.00008):
            continue
        cx, cy = centers[i]
        if (
            a - 2 - extra <= cx + bounds[1].start <= a + c + 2 + extra
            and b - d * 0.08 <= cy + bounds[0].start <= b + d + d * 0.08
        ):
            valid[i] = True
    glyph = valid[labels]
    result = {
        "id": element["id"],
        "expected": [a, b, c, d],
        "ink_error": round(
            float(
                cv2.absdiff(
                    frame[b : b + d, a : a + c], ref[b : b + d, a : a + c]
                ).mean()
            ),
            4,
        ),
        "visual_error": round(float(cv2.absdiff(tile, target).mean()), 3),
    }
    if not glyph.any():
        return {**result, "status": "unmeasured"}
    l, t, ww, hh = cv2.boundingRect(glyph.astype("uint8"))
    l += bounds[1].start
    t += bounds[0].start
    dx = a + c / 2 - l - ww / 2
    dy = b + d / 2 - t - hh / 2
    result.update(
        actual=[l, t, ww, hh],
        offset=[round(dx, 2), round(dy, 2)],
        status="measured",
        size_error=[int(ww - c), int(hh - d)],
    )
    if "brush_glyphs" in element:
        from skill_brush import register

        register(frame, ref, result, labels, bounds, valid)
        from skill_hairline import measure as measure_hairlines

        measure_hairlines(frame, base, ref, row, scale, result)
        return result
    from skill_letterfit import ink_weight

    ink_weight(
        frame, base, ref, glyph, bounds, result["expected"], row, element, result
    )
    from skill_optical import registration

    registration(frame, base, ref, row, element, result)
    if phrases:
        from skill_ink import measure_phrases

        measure_phrases(frame, ref, result, row["text"])
    return result


def propose(e, row, metric, scale, canvas):
    if metric["status"] != "measured" or row.get("freeze"):
        return e
    unit = 960 / canvas[0]
    sx, sy = scale
    _, _, w, h = metric["expected"]
    _, _, wa, ha = metric["actual"]
    if "brush_glyphs" in e:
        dx, dy = metric.get("glyph_offset", [0, 0])
        return {
            **e,
            "x": max(0, min(round(e["x"] + dx / sx, 4), canvas[0] - e["w"])),
            "y": max(0, min(round(e["y"] + dy / sy, 4), canvas[1] - e["h"])),
        }
    dx, dy = metric["offset"]
    candidate = copy.deepcopy(e)
    if (
        abs(dx) > max(12, h * 0.4)
        or abs(dy) > max(12, h * 0.5)
        or not 0.6 < ha / h < 1.45
        or not 0.62 < wa / w < 1.5
    ):
        return e
    if metric.get("phrase_offsets_px"):
        from skill_ink import fit_phrases

        adjusted = fit_phrases(e, metric, scale, canvas)
        if adjusted is not None:
            return adjusted
    if abs(dx) >= 0.5:
        candidate["x"] = max(0, min(round(e["x"] + dx / sx, 4), canvas[0] - e["w"]))
    if abs(dy) >= 0.5:
        candidate["y"] = max(0, min(round(e["y"] + dy / sy, 4), canvas[1] - e["h"]))
        if (
            row.get("font_match", {}).get("display")
            and e.get("valign") == "middle"
            and e["y"] + dy / sy < -0.04 * h / sy
        ):
            # A large Chinese title near the slide edge cannot move its frame above the slide.
            candidate["valign"] = "top"
    zoom = 1.0
    if abs(h - ha) > max(1, h * 0.015) and "font_size" not in row.get("style", {}):
        zoom = max(0.9, min(1.12, h / ha))
        candidate["font_size"] = round(e["font_size"] * zoom, 2)
    if len(e["text"]) > 1 and "tracking_pt" not in row.get("style", {}):
        diff = w - wa * zoom
        if abs(diff) > 1:
            step = diff / max(1, len(e["text"]) - 1) * unit / sx
            value = e.get("tracking_pt", 0) + max(
                -e["font_size"] * 0.10, min(e["font_size"] * 0.10, step)
            )
            candidate["tracking_pt"] = round(max(-20, min(50, value)), 2)
    style = row.get("style", {})
    if quantity_tail(e["text"], style):
        size = candidate["font_size"]
        candidate["tracking_pt"] = round(
            min(size * 0.055, max(-size * 0.045, candidate.get("tracking_pt", 0))), 2
        )
    if (
        "font_size" in style
        and "tracking_pt" not in style
        and re.search("[一-龥]", e["text"])
    ):
        candidate["tracking_pt"] = max(
            candidate.get("tracking_pt", 0), -0.055 * e["font_size"]
        )
    if row.get("anchor_left"):
        from skill_ink import shift_anchor

        candidate = shift_anchor(candidate, e, metric, scale, canvas)
    from skill_edit import script_spacing
    from skill_letterfit import tune

    return script_spacing(
        tune(e, space_headline(candidate, style), row, metric, scale, canvas),
        style,
        w * 960 / (sx * canvas[0]),
    )
