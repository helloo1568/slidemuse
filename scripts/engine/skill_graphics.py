"""Recover plain shapes from flat originals. Build tables/charts only from reviewed source data."""

from __future__ import annotations

import math
import re

import cv2
import numpy as np
from pro_common import box


def label_ink(image, rect, shape, pixel, *, textured=False):
    """Use the measured node fill, since OCR rectangles can cross the shape edge."""
    a, b, w, h = rect
    x, y, u, v = shape
    left, top = max(x + 2, a), max(y + 2, b)
    right, bottom = min(x + u - 2, a + w), min(y + v - 2, b + h)
    if (
        min(right - left, bottom - top) < 6
        or (right - left) * (bottom - top) < 0.72 * w * h
    ):
        return None
    area = np.asarray(image.crop((left, top, right, bottom)).convert("RGB"))
    delta = np.max(np.abs(area.astype("int16") - np.array(pixel)), axis=2)
    dark = area[delta > 62]
    if not 0.016 <= len(dark) / delta.size <= (0.50 if textured else 0.40):
        return None
    if textured:
        # Antialiasing and compression disperse even the darkest ink across RGB values.
        core = area[delta >= max(80, np.percentile(delta, 86))]
        if len(core) < 12:
            return None
        word = np.median(core, axis=0).astype("uint8")
        close = np.abs(dark.astype("int16") - word).max(axis=1) < 40
        if close.mean() < 0.52:
            return None
    else:
        colors, weights = np.unique(dark, axis=0, return_counts=True)
        best = int(weights.argmax())
        if weights[best] < max(6, len(dark) * 0.10):
            return None
        word = colors[best]
    light = np.dot(word, (0.299, 0.587, 0.114)) > np.dot(pixel, (0.299, 0.587, 0.114))
    return {
        "ink": "#" + bytes(word).hex().upper(),
        "polarity": "light" if light else "dark",
        "tight": True,
        "ocr_box_px": [left, top, right - left, bottom - top],
    }


def framed_labels(im, lines, proposals):
    """Find small, lightly textured badges missed by the exact-colour page pass."""
    from skill_regions import overlap

    width, height = im.size
    for row in lines:
        x, y, w, h = rect = row["ocr_box_px"]
        if (
            h < 12
            or not 1.4 <= w / h <= 13
            or len(row["text"].strip()) < 2
            or any(overlap(rect, p["box"]) > 0.5 for p in proposals)
        ):
            continue
        # Work at source resolution. The inner border of the OCR box usually
        # samples the badge, even when bold type fills half of the whole crop.
        a, b = max(0, x - h), max(0, y - h)
        crop = np.asarray(
            im.crop((a, b, min(width, x + w + h), min(height, y + 2 * h))).convert(
                "RGB"
            )
        )
        inner = crop[y - b : y - b + h, x - a : x - a + w]
        rim = np.concatenate(
            [
                s.reshape(-1, 3)
                for s in (inner[:2], inner[-2:], inner[:, :2], inner[:, -2:])
            ]
        )
        color = np.median(rim, axis=0).astype(int)
        mask = cv2.inRange(
            crop, tuple((color - 38).tolist()), tuple((color + 38).tolist())
        )
        _, components, stats, _ = cv2.connectedComponentsWithStats(mask)
        for index, (l, t, dx, dy, area) in enumerate(stats[1:].tolist(), 1):
            if not (
                0.90 * w <= dx <= w + 1.8 * h
                and 0.90 * h <= dy <= 1.9 * h
                and 0.52 <= area / (dx * dy) <= 0.97
                and min(l, t, crop.shape[1] - l - dx, crop.shape[0] - t - dy) >= 3
            ):
                continue
            box_px = [a + l, b + t, dx, dy]
            if overlap(rect, box_px) < 0.90 or any(
                overlap(box_px, p["box"]) > 0.10 for p in proposals
            ):
                continue
            if any(
                other is not row and overlap(box_px, other["ocr_box_px"]) > 0.1
                for other in lines
            ):
                continue
            block = components[t : t + dy, l : l + dx] == index
            if (
                min(s.mean() for s in (block[2], block[-3], block[:, 2], block[:, -3]))
                < 0.76
            ):
                continue
            outside = (
                mask[t - 3, l : l + dx],
                mask[t + dy + 2, l : l + dx],
                mask[t : t + dy, l - 3],
                mask[t : t + dy, l + dx + 2],
            )
            if any(np.count_nonzero(s) > s.size * 0.10 for s in outside):
                continue
            gap = max(2, round(min(dx, dy) * 0.08))
            corners = [
                s.mean()
                for s in (
                    block[:gap, :gap],
                    block[:gap, -gap:],
                    block[-gap:, :gap],
                    block[-gap:, -gap:],
                )
            ]
            if max(corners) < 0.65:
                kind = "roundRect"
            elif min(corners) >= 0.75:
                kind = "rect"
            else:
                continue
            hint = label_ink(im, rect, box_px, color, textured=True)
            if not hint:
                continue
            proposals.append(
                {
                    "box": box_px,
                    "shape": kind,
                    "fill": "#" + bytes(color.astype("uint8")).hex().upper(),
                    "labels": [row["id"]],
                    "label_ink": {row["id"]: hint},
                    "possible_false_text": [],
                    "clear": [a + l - 3, b + t - 3, dx + 6, dy + 6],
                }
            )
            break


def repeated_labels(im, lines, proposals):
    """Find a family of matching badges using the ink and surround of each actual OCR line."""
    from skill_regions import overlap

    rgb = np.asarray(im.convert("RGB"))
    _W, _H = im.size
    rows = []
    for line in lines:
        x, y, w, h = rect = line["ocr_box_px"]
        if (
            not 1.0 <= w / max(1, h) <= 11
            or h < 14
            or not 1 <= len(line["text"].strip()) <= 14
        ):
            continue
        left, top = max(0, x - 5 * h), max(0, y - h)
        crop = rgb[top : y + 2 * h, left : x + w + 5 * h]
        sample = rgb[y : y + h, x : x + w]
        if not sample.size:
            continue
        color = np.median(sample.reshape(-1, 3), axis=0).astype(int)
        if color.mean() > 205:
            continue
        mask = cv2.inRange(
            crop, tuple((color - 32).tolist()), tuple((color + 32).tolist())
        )
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        for idx, (l, t, u, v, count) in enumerate(stats[1:].tolist(), 1):
            if (
                not 0.9 * w <= u <= w + 5 * h
                or not 0.88 * h <= v <= 1.85 * h
                or not 0.54 <= count / (u * v) <= 0.96
                or min(l, t, crop.shape[1] - l - u, crop.shape[0] - t - v) < 3
            ):
                continue
            box_px = [left + l, top + t, u, v]
            if overlap(rect, box_px) < 0.89 or any(
                other is not line and overlap(box_px, other["ocr_box_px"]) > 0.13
                for other in lines
            ):
                continue
            block = labels[t : t + v, l : l + u] == idx
            side = max(2, round(min(u, v) * 0.09))
            if (
                min(
                    z.mean()
                    for z in (
                        block[side],
                        block[-1 - side],
                        block[:, side],
                        block[:, -1 - side],
                    )
                )
                < 0.65
            ):
                continue
            if (
                min(
                    block[:2].mean(),
                    block[-2:].mean(),
                    block[:, :2].mean(),
                    block[:, -2:].mean(),
                )
                < 0.36
            ):
                continue
            hint = label_ink(im, rect, box_px, color, textured=True)
            if not hint or hint["polarity"] != "light":
                continue
            edge = [
                z.mean()
                for z in (
                    block[:side, :side],
                    block[-side:, :side],
                    block[:side, -side:],
                    block[-side:, -side:],
                )
            ]
            kind = "roundRect" if np.median(edge) < 0.68 else "rect"
            rows.append((box_px, kind, line["id"], hint, color))
            break
    for rect, kind, label, hint, color in rows:
        x, y, w, h = rect
        if any(overlap(rect, s["box"]) > 0.25 for s in proposals):
            continue
        if not any(
            0.78 < w / q[2] < 1.28
            and 0.80 < h / q[3] < 1.24
            and np.max(abs(color - c)) < 28
            and (abs(x - q[0]) < 0.4 * w or abs(y - q[1]) < 0.35 * h)
            for q, _, other, _, c in rows
            if other != label
        ):
            continue
        proposals.append(
            {
                "box": rect,
                "shape": kind,
                "fill": "#" + bytes(color.astype("uint8")).hex().upper(),
                "labels": [label],
                "label_ink": {label: hint},
                "possible_false_text": [],
                "clear": [x - 3, y - 3, w + 6, h + 6],
            }
        )


def split_band_labels(rgb, labels):
    # OCR can assign the same strokes to adjacent pieces of one title. Look
    # for a complete gap between them and restrict each fit to its own ink.
    from itertools import pairwise

    ordered = sorted(labels.values(), key=lambda r: r["ocr_box_px"][0])
    for first, second in pairwise(ordered):
        x, y, w, h = first["ocr_box_px"]
        a, b, u, v = second["ocr_box_px"]
        if (
            not x < a < x + w < a + u
            or x + w - a > 0.55 * min(h, v)
            or abs(y - b) > 0.3 * min(h, v)
        ):
            continue
        area = rgb[min(y, b) : max(y + h, b + v), a : x + w]
        ink = np.array(tuple(bytes.fromhex(first["ink"][1:])), dtype="int16")
        occupied = np.any(np.max(abs(area.astype("int16") - ink), axis=2) < 90, axis=0)
        edges = np.flatnonzero(np.diff(np.r_[0, ~occupied, 0]))
        gaps = [
            (r - l, l, r)
            for l, r in edges.reshape(-1, 2).tolist()
            if r - l > 0.045 * min(h, v)
        ]
        if not gaps:
            continue
        _, l, r = max(gaps)
        boundary = a + (l + r) // 2
        first["ocr_box_px"] = [x, y, boundary - x, h]
        second["ocr_box_px"] = [boundary, b, a + u - boundary, v]


def chapter_bands(im, lines, proposals):
    """A full-width interior band with more than one independent, readable label."""
    from skill_regions import overlap

    W, H = im.size
    if not 2 <= len(lines) <= 7 or W < 360 or H < 200:
        return
    rgb = np.asarray(im.convert("RGB"))
    # Seek a single continuous run of robust row colors. Disregard text, border
    # art and narrow gaps when locating its edges; keep the native pixel limits.
    sample = rgb[:, :: max(1, W // 190)]
    colors = np.median(sample, axis=1).astype("int16")
    delta = np.max(abs(sample - colors[:, None, :]), axis=2)
    rows = (delta < 34).mean(axis=1) > 0.52
    rows &= colors.mean(axis=1) < 196
    rows = cv2.morphologyEx(
        rows.astype("uint8")[:, None],
        cv2.MORPH_CLOSE,
        np.ones((max(3, H // 85) | 1, 1), "uint8"),
    ).ravel()
    edges = np.flatnonzero(np.diff(np.r_[0, rows, 0]))
    for top, bottom in edges.reshape(-1, 2).tolist():
        if not (
            0.16 * H <= bottom - top <= 0.55 * H
            and top > 0.12 * H
            and bottom < 0.85 * H
        ):
            continue
        color = np.median(colors[top:bottom], axis=0).astype(int)
        if (
            np.percentile(abs(colors[top:bottom] - color).max(axis=1), 90) > 30
            or min(abs(colors[i] - color).max() for i in (top - 4, bottom + 3)) < 65
        ):
            continue
        board = [0, top, W, bottom - top]
        if any(overlap(board, r["box"]) > 0.15 for r in proposals):
            continue
        block = rgb[top:bottom]
        active = (
            cv2.inRange(
                block, tuple((color - 36).tolist()), tuple((color + 36).tolist())
            )
            > 0
        )
        if (
            active.mean() < 0.62
            or min(active[:, : W // 8].mean(), active[:, -W // 8 :].mean()) < 0.45
        ):
            continue
        labels = {}
        for r in lines:
            if overlap(board, r["ocr_box_px"]) < 0.92:
                continue
            hint = label_ink(im, r["ocr_box_px"], board, color, textured=True)
            if hint and hint["polarity"] == "light":
                labels[r["id"]] = hint
        if (
            len(labels) != len(lines)
            or max(r["ocr_box_px"][2] for r in lines) < 0.35 * W
        ):
            continue
        split_band_labels(rgb, labels)
        proposals.append(
            {
                "box": board,
                "shape": "rect",
                "fill": "#" + bytes(color.astype("uint8")).hex().upper(),
                "labels": list(labels),
                "label_ink": labels,
                "possible_false_text": [],
                "band": True,
            }
        )
        return


def shape_candidates(im, lines):
    """Find solid rectangular or rounded nodes. Ignore busy artwork and narrow rules."""
    w, h = im.size
    scale = min(1.0, 1440 / max(w, h))
    W, H = max(1, round(w * scale)), max(1, round(h * scale))
    rgb = np.asarray(im.convert("RGB").resize((W, H)))
    # Frequent exact colours preserve flat fills and avoid interpreting textured parts as shapes.
    sample = rgb[::3, ::3]
    packed = (
        sample[:, :, 0].astype(np.int32) * 65536
        + sample[:, :, 1].astype(np.int32) * 256
        + sample[:, :, 2]
    )
    values, counts = np.unique(packed, return_counts=True)
    proposals = []
    for pos in np.argsort(-counts)[:18]:
        if counts[pos] < packed.size * 0.0015:
            break
        if counts[pos] > packed.size * 0.65:
            continue
        color = int(values[pos])
        pixel = ((color >> 16) & 255, (color >> 8) & 255, color & 255)
        mask = cv2.inRange(rgb, pixel, pixel)
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        for x, y, dx, dy, area in stats[1:count].tolist():
            if (
                min(dx, dy) < 12
                or not 0.002 <= area / (W * H) < 0.48
                or area / (dx * dy) < 0.79
            ):
                continue
            if dx > 0.94 * W or dy > 0.94 * H or max(dx / dy, dy / dx) > 14:
                continue
            block = mask[y : y + dy, x : x + dx]
            if any(
                np.count_nonzero(row) / row.size < 0.36
                for row in (block[2], block[-3], block[:, 2], block[:, -3])
            ):
                continue
            gap = min(16, max(2, round(min(dx, dy) * 0.07)))
            corners = [
                block[:gap, :gap],
                block[-gap:, :gap],
                block[-gap:, -gap:],
                block[:gap, -gap:],
            ]
            rounded = sum(int(np.count_nonzero(r) < r.size * 0.65) for r in corners)
            if rounded not in {0, 4}:
                continue
            l, t = round(x * w / W), round(y * h / H)
            width, height = round((x + dx) * w / W) - l, round((y + dy) * h / H) - t
            labels = []
            conflicts = []
            hints = {}
            for line in lines:
                a, b, j, k = line["ocr_box_px"]
                if l <= a + j / 2 <= l + width and t <= b + k / 2 <= t + height:
                    labels.append(line["id"])
                    if (
                        not re.search(
                            r"[\w\u3400-\u9fff]", line["text"].replace("_", "")
                        )
                        and j * k >= 0.5 * width * height
                    ):
                        conflicts.append(line["id"])
                    elif hint := label_ink(
                        im, (a, b, j, k), (l, t, width, height), pixel
                    ):
                        hints[line["id"]] = hint
            proposals.append(
                {
                    "box": [l, t, width, height],
                    "shape": "roundRect" if rounded else "rect",
                    "fill": f"#{color:06X}",
                    "labels": labels,
                    "label_ink": hints,
                    "possible_false_text": conflicts,
                }
            )
    framed_labels(im, lines, proposals)
    repeated_labels(im, lines, proposals)
    chapter_bands(im, lines, proposals)
    proposals = sorted(proposals, key=lambda p: (p["box"][1], p["box"][0]))[:24]
    for j, p in enumerate(proposals, 1):
        p["id"] = f"shape{j:02}"
    return proposals


def bar_hints(candidates):
    """Mark aligned, unequal bars for review. Never derive values from pixel lengths."""
    found = []
    for ix, first in enumerate(candidates):
        x, y, w, h = first["box"]
        for other in candidates[ix + 1 :]:
            u, v, a, b = other["box"]
            if first["shape"] != "rect" or other["shape"] != "rect":
                continue
            if (
                abs(x - u) <= 3
                and abs(h - b) <= 3
                and abs(w - a) > 0.12 * max(w, a)
                and abs(y - v) >= min(h, b)
            ):
                direction = "bar"
            elif (
                abs(y + h - v - b) <= 3
                and abs(w - a) <= 3
                and abs(h - b) > 0.12 * max(h, b)
                and abs(x - u) >= min(w, a)
            ):
                direction = "column"
            else:
                continue
            pair = {first["id"], other["id"]}
            group = next(
                (
                    g
                    for g in found
                    if g["kind"] == direction and pair.intersection(g["shapes"])
                ),
                None,
            )
            if group:
                group["shapes"] = sorted(set(group["shapes"]) | pair)
            else:
                found.append({"kind": direction, "shapes": sorted(pair)})
    return found


CHART_KEYS = [
    "chart_type",
    "categories",
    "series",
    "legend",
    "data_labels",
    "number_format",
    "font_size",
    "font",
    "value_axis_min",
    "value_axis_max",
    "value_axis_major_unit",
    "legend_color",
    "legend_position",
    "major_gridlines",
    "major_gridline_color",
    "tick_label_color",
    "data_label_color",
    "data_label_position",
    "data_label_font_size",
    "data_label_bold",
    "category_axis_labels_only",
    "category_label_offset",
    "category_axis_visible",
    "value_axis_visible",
    "category_reverse_order",
    "gap_width",
    "hole_size",
    "first_slice_angle",
    "plot_layout",
]
TABLE_KEYS = [
    "font_size",
    "font",
    "bold",
    "color",
    "italic",
    "align",
    "valign",
    "margin",
    "line_spacing",
    "rows",
    "column_widths",
    "header",
    "header_fill",
    "header_color",
    "fill",
    "row_heights",
    "merges",
]


def has_values(item):
    if item.get("kind") == "table":
        rows = item.get("rows", [])
        return bool(
            isinstance(rows, list)
            and rows
            and all(
                isinstance(r, list)
                and r
                and len(r) == len(rows[0])
                and all(
                    isinstance(c, (str, int, float))
                    and (not isinstance(c, float) or math.isfinite(c))
                    for c in r
                )
                for r in rows
            )
        )
    if item.get("kind") != "chart":
        return False
    categories = item.get("categories")
    series = item.get("series")
    return bool(
        item.get("chart_type") in ("bar", "column", "line", "pie", "doughnut")
        and isinstance(categories, list)
        and categories
        and isinstance(series, list)
        and series
        and all(
            isinstance(s, dict)
            and s.get("name")
            and isinstance(s.get("values"), list)
            and len(s["values"]) == len(categories)
            and all(type(n) in (int, float) and math.isfinite(n) for n in s["values"])
            for s in series
        )
    )


def materialize(page, change):
    from pro_common import safe_id

    selected = change.pop("use_shapes", [])
    tables = change.pop("use_data", {})
    pool = {r["id"]: r for r in page.get("object_plan", {}).get("shape_candidates", [])}
    known = {e["id"]: e for e in page.get("data_objects", ())}
    if (
        not isinstance(selected, list)
        or not all(isinstance(k, str) and k in pool for k in selected)
        or len(set(selected)) != len(selected)
    ):
        raise ValueError(
            page["id"] + " 的 use_shapes 应为本页核过的形状编号，不能重复。"
        )
    if not isinstance(tables, dict) or set(tables) - set(known):
        raise ValueError(
            page["id"] + " 的 use_data 只接受原稿里有依据的表图编号及区域。"
        )
    if not selected and not tables:
        return
    positions = {r["id"]: r for r in page["lines"]}
    native = change.setdefault("native", [])
    for name in [*selected, *tables]:
        if any(n["element"]["id"] == name for n in native):
            raise ValueError(name + " 与已填写的 native 重复")
        if name in pool and name in selected:
            if name in tables:
                raise ValueError(name + " 表图编号与形状冲突，请直接填写 native")
            source = pool[name]
            rect = source["box"]
            element = {
                "id": name,
                "type": "shape",
                "shape": source["shape"],
                "fill": source["fill"],
            }
            for line_id, hint in source.get("label_ink", {}).items():
                if line_id in change.get("ignore", {}) or line_id in change.get(
                    "remove", {}
                ):
                    continue
                edits = change.setdefault("correct", {})
                user = edits.get(line_id, {})
                if isinstance(user, str):
                    user = {"text": user}
                if isinstance(user, dict) and not set(hint).intersection(user):
                    edits[line_id] = {**hint, **user}
            if any(
                k not in change.get("ignore", {}) and k not in change.get("correct", {})
                for k in source["possible_false_text"]
            ):
                raise ValueError(
                    name
                    + " 区域内出现疑似误识别的标点。核对原图后在 correct 或 ignore 逐项说明。"
                )
        else:
            source = known[name]
            if not has_values(source):
                raise ValueError(
                    name + " 缺少可核对的类别、数值或完整单元格，请保留证据，不猜数值。"
                )
            details = tables[name]
            if not isinstance(details, dict) or set(details) - {"box", "labels"}:
                raise ValueError(name + " 的 use_data 只接受 box 和 labels")
            rect = details.get("box")
            kind = source["kind"]
            element = {
                k: source[k]
                for k in (TABLE_KEYS if kind == "table" else CHART_KEYS)
                if k in source
            }
            element.update(id=safe_id(name), type=kind)
            if kind == "table":
                element["rows"] = [[str(x) for x in row] for row in element["rows"]]
            else:
                element["categories"] = [str(x) for x in element["categories"]]
            left, top, width, height = box(rect, page["size"])
            labels = details.get("labels", [])
            if (
                not isinstance(labels, list)
                or not all(isinstance(k, str) and k in positions for k in labels)
                or len(set(labels)) != len(labels)
            ):
                raise ValueError(name + " 的 labels 应列出由原生表图承接的 OCR 行号")
            for k in labels:
                x, y, w, h = positions[k]["ocr_box_px"]
                if not (
                    left <= x + w / 2 <= left + width
                    and top <= y + h / 2 <= top + height
                ):
                    raise ValueError(k + " 不在 " + name + " 的重建范围内，请检查关联")
                if any(
                    k in change.get(group, {})
                    for group in ("correct", "ignore", "remove")
                ):
                    raise ValueError(k + " 已有其他决定，不能重复交给表图")
                change.setdefault("ignore", {})[k] = (
                    "已按确认数据重建到原生表图 " + name
                )
        x, y, w, h = box(rect, page["size"])
        element.update(x=x, y=y, w=w, h=h)
        clear = source.get("clear", rect) if name in selected else rect
        native.append({"element": element, "clear": list(box(clear, page["size"]))})


def node_metadata(page, change):
    """Only selected solid nodes with independently located text can be linked."""
    nodes = {
        n["element"]["id"]: n["element"]
        for n in change.get("native", [])
        if n["element"].get("type") == "shape"
    }
    result = []
    for candidate in page.get("object_plan", {}).get("shape_candidates", []):
        item = nodes.get(candidate["id"])
        if (
            not item
            or not candidate.get("label_ink")
            or candidate["fill"] != item.get("fill")
            or item.get("shape") != candidate["shape"]
        ):
            continue
        if [item[k] for k in ("x", "y", "w", "h")] != candidate["box"]:
            continue
        result.append(candidate)
    return result


def photo_surface(background, changes, nodes, protected, fallback):
    """Lift reviewed labels from a whole photograph before saving its replaceable pixels."""
    from skill_edit import repair_background

    size = background.shape[1::-1]
    photos = [
        box(p["box"], size)
        for p in changes.get("pictures", [])
        if p.get("mode", "photo") == "photo"
    ]
    if not nodes or not photos:
        return background, set()
    native = {n["element"]["id"]: n for n in changes["native"]}
    lifted = set()
    holes = np.zeros(background.shape[:2], dtype="uint8")
    for node in nodes:
        key = node["id"]
        clear = node.get("clear", node["box"])
        if native[key].get("clear") != clear:
            continue
        x, y, w, h = box(clear, size)
        if not any(
            a <= x and b <= y and x + w <= a + u and y + h <= b + v
            for a, b, u, v in photos
        ):
            continue  # A partial intersection must still trigger the normal overlap check.
        region = np.s_[y : y + h, x : x + w]
        if protected[region].any() or holes[region].any():
            raise ValueError(key + " 和保护区或其他标签相交，请核对区域")
        holes[region] = 1
        lifted.add(key)
    if not lifted:
        return background, lifted
    surface, _ = repair_background(background, holes, fallback)
    return surface, lifted


def band_overlays(background, nodes, changes, pics, mask, protected, total, folder):
    """Retain illustrations crossing a reviewed band as a separate transparent layer."""
    from PIL import Image

    handled = set()
    for node in nodes:
        if not node.get("band"):
            continue
        x, y, w, h = node["box"]
        area = np.s_[y : y + h, x : x + w]
        if mask[area].any() or protected[area].any() or changes.get("object_plate"):
            raise ValueError("整幅色条与已指定底图、图件或保护区相交，请核对图层")
        block = background[area].copy()
        fill = np.array(tuple(bytes.fromhex(node["fill"][1:])), dtype="int16")
        distance = np.max(np.abs(block.astype("int16") - fill), axis=2)
        # The text has already been removed. Keep non-paper strokes that touch
        # the edge, including the dark outline and the translucent transition.
        strong = (distance >= 32).astype("uint8")
        close = cv2.morphologyEx(strong, cv2.MORPH_CLOSE, np.ones((5, 5), "uint8"))
        _, ids, stats, _ = cv2.connectedComponentsWithStats(close)
        keep = np.zeros(len(stats), dtype=bool)
        for n, (a, b, u, v, count) in enumerate(stats[1:].tolist(), 1):
            if (count > 8 and min(a, b, w - a - u, h - b - v) < 4) or count > max(
                50, 0.0006 * w * h
            ):
                keep[n] = True
        ink = keep[ids].astype("uint8")
        # Preserve holes with the same paper color as the band. Feather only the outside.
        ink = cv2.dilate(ink, np.ones((3, 3), "uint8"))
        alpha = (
            np.clip((distance.astype("float32") - 12) / 22, 0, 1) * ink * 255
        ).astype("uint8")
        if np.count_nonzero(alpha) > 0.36 * w * h:
            raise ValueError("色条中有大面积图案，需核对前后景边界")
        if np.any(alpha):
            a, b, u, v = cv2.boundingRect(alpha)
            key = "ornament-" + node["id"]
            path = folder / ("asset-" + key + ".png")
            if path.exists():
                raise ValueError("色条图饰编号冲突")
            data = np.dstack([block, alpha])[b : b + v, a : a + u]
            Image.fromarray(data).save(path, compress_level=3)
            pics.append(
                {
                    "id": key,
                    "type": "image",
                    "role": "asset",
                    "name": "跨色条图饰",
                    "x": x + a,
                    "y": y + b,
                    "w": u,
                    "h": v,
                    "path": path.name,
                    "fit": "stretch",
                }
            )
        above = background[max(0, y - 18) : y, :w]
        below = background[y + h : y + h + 18, :w]
        if not above.size or not below.size:
            raise ValueError("色条上下缺少可测量的纸底")
        # Fill the area underneath with nearby paper, leaving other pixels intact.
        paper = np.median(np.concatenate((above, below)).reshape(-1, 3), axis=0)
        background[area] = np.rint(paper).astype("uint8")
        total[area] = 1
        handled.add(node["id"])
    return handled


def node_surface(plate, meta):
    """Measure letters relative to the visible fill, not the cleared plate behind the object."""
    if meta.get("label_nodes"):
        plate = plate.copy()
    for item in meta.get("label_nodes", []):
        x, y, w, h = item["box"]
        fill = tuple(bytes.fromhex(item["fill"][1:]))
        plate[y : y + h, x : x + w] = fill
    return plate


def elements(rows):
    for entry in rows:
        if entry.get("type") == "group":
            yield from elements(entry["children"])
        else:
            yield entry


def attach_labels(scene, metadata):
    """Fit separately, then link the node to its editable label at the original coordinates."""
    for slide, meta in zip(scene["slides"], metadata, strict=True):
        used = {entry["id"] for entry in slide["elements"]}
        for node in meta.get("label_nodes", []):
            if node.get("band"):
                continue
            by_id = {entry["id"]: entry for entry in slide["elements"]}
            item = by_id.get(node["id"])
            labels = [
                by_id[k]
                for k in node["label_ink"]
                if k in by_id and by_id[k].get("source") == "pro-ocr-line"
            ]
            group_id = "linked-" + node["id"]
            if not item or not labels or group_id in used:
                continue
            # Preserve exact existing positions; the group transform stays at 1:1.
            group = {"id": group_id, "type": "group", "children": [item, *labels]}
            slide["elements"] = [
                group if e is item else e for e in slide["elements"] if e not in labels
            ]
            used.add(group_id)
