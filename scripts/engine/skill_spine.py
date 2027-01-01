"""Recover spaced, upright letters at the edge of a page. Never amend an OCR record here."""

import re

import numpy as np
from PIL import Image


def _segments(grey, seeds):
    h, w = grey.shape
    axis = float(np.median([x + u / 2 for x, y, u, v in seeds]))
    size = float(np.median([max(u, v) for x, y, u, v in seeds]))
    if (
        size < 7
        or size > 0.09 * h
        or max(abs(x + u / 2 - axis) for x, y, u, v in seeds) > 0.58 * size
    ):
        return
    left = max(0, round(axis - 1.18 * size))
    right = min(w, round(axis + 1.18 * size))
    strip = grey[:, left:right]
    values = np.concatenate(
        [grey[y : y + v, x : x + u].ravel() for x, y, u, v in seeds]
    )
    if not values.size or not strip.size:
        return
    low, high = np.percentile(values, [2, 98])
    paper = np.median(strip)
    if max(high - paper, paper - low) < 58:
        return
    light = high - paper > paper - low
    threshold = paper + 0.66 * ((high if light else low) - paper)
    pixels = strip > threshold if light else strip < threshold
    edges = np.flatnonzero(np.diff(np.r_[False, pixels.any(axis=1), False]))
    boxes = []
    for top, base in zip(edges[::2], edges[1::2]):
        if not 0.28 * size <= base - top <= 1.38 * size:
            continue
        a, b = np.where(pixels[top:base].any(axis=0))[0][[0, -1]]
        if (
            not 0.1 * size <= b + 1 - a <= 1.45 * size
            or abs((a + b + 1) / 2 + left - axis) > 0.43 * size
        ):
            continue
        boxes.append([int(a + left), int(top), int(b + 1 - a), int(base - top)])
    if not len(seeds) <= len(boxes) <= min(72, len(seeds) * 5) or len(boxes) < 5:
        return
    mapping = []
    for x, y, u, v in seeds:
        hits = [
            i
            for i, (a, b, j, k) in enumerate(boxes)
            if x <= a + j / 2 <= x + u and y <= b + k / 2 <= y + v
        ]
        if len(hits) != 1 or hits[0] in mapping:
            return
        mapping.extend(hits)
    distances = np.diff([y + v / 2 for x, y, u, v in boxes])
    step = np.median(distances)
    if (
        min(distances) < step * 0.72
        or max(distances) > 2.5 * step
        or step <= 0.75 * size
    ):
        return
    groups = [
        a.tolist()
        for a in np.split(
            np.arange(len(boxes)), np.flatnonzero(distances > 1.37 * step) + 1
        )
    ]
    if any(len(a) > 22 for a in groups) or len(groups) > 12:
        return
    return boxes, groups, mapping, light


def _horizontal(grey, boxes, light, space):
    h = max(b[3] for b in boxes)
    j = max(1, round(h / 12 * space))
    margin = max(3, h // 2)
    row = np.full(
        (h + 2 * margin, sum(b[2] + j for b in boxes) + 2 * margin), 255, np.uint8
    )
    pos = margin
    for x, y, w, v in boxes:
        piece = grey[max(0, y - 1) : y + v + 1, max(0, x - 1) : x + w + 1].astype(
            np.float32
        )
        if light:
            piece = 255 - piece
        top = margin + (h - v) // 2 - 1
        row[top : top + piece.shape[0], pos - 1 : pos - 1 + piece.shape[1]] = np.clip(
            (piece - 24) * 1.9, 0, 255
        )
        pos += w + j
    im = Image.fromarray(row)
    return im.resize(
        (max(1, round(im.width * 76 / im.height)), 76), Image.Resampling.LANCZOS
    ).convert("RGB")


def upright(grey, lines):
    sample = _segments(grey, [r["ocr_box_px"] for r in lines])
    if sample is None:
        return {}
    boxes, groups, mapping, light = sample
    result = {"letter_boxes": boxes, "word_lengths": list(map(len, groups))}
    try:
        from pro_ocr import engine

        recognize = engine(True)
    except (OSError, ImportError, RuntimeError, ValueError):
        return result
    words = []
    for group in groups:
        readings = []
        for space in (2, 3):
            row = _horizontal(grey, [boxes[i] for i in group], light, space)
            try:
                out = recognize(row, use_det=False, use_cls=False)
            except (OSError, RuntimeError, TypeError, ValueError):
                return result
            if (
                not out.txts
                or not out.scores
                or len(out.txts) != 1
                or not (0.9 <= out.scores[0] <= 1)
            ):
                return result
            word = out.txts[0].strip()
            if len(word) != len(group) or not re.fullmatch("[a-zA-Z]+", word):
                return result
            readings.append(word)
        if readings[0] != readings[1]:
            return result
        words.append(readings[0])
    text = "".join(words)
    if all(text[i] == r["text"].strip() for i, r in zip(mapping, lines, strict=True)):
        result.update(
            suggested=" ".join(words),
            glyphs=[{"text": c, "box": b} for c, b in zip(text, boxes, strict=True)],
            note="逐个核对首尾字母和单词间距，确认后再按原位置竖排。",
        )
    return result


def describe(hint, image):
    if not hint.get("glyphs"):
        return
    hint["column_id"] = (hint.get("lines") or [hint["id"]])[0]
    if hint["kind"] == "check_rules":
        for glyph in hint["glyphs"]:
            x, y, w, h = glyph["box"]
            sample = image.crop((x, y, x + w, y + h)).convert("RGB")
            pixels = np.asarray(sample)
            light = np.asarray(sample.convert("L"))
            dark = pixels[light <= np.percentile(light, 8)]
            glyph["ink"] = "#" + bytes(np.median(dark, axis=0).astype("uint8")).hex()
    guides = []
    for x, y, w, h in hint.get("rule_boxes", []):
        data = np.asarray(image.crop((x, y, x + w, y + h)).convert("RGB"))
        color = np.median(data.reshape(-1, 3), axis=0).astype("uint8")
        guides.append(
            {
                "kind": "line",
                "points": [x, y + h // 2, x + w - 1, y + h // 2],
                "width_px": h,
                "color": "#" + bytes(color).hex(),
            }
        )
    if guides:
        hint["rules"] = guides


def materialize(page, change):
    """Only confirmed literal words can replace a measured column, never a guess or wildcard."""
    use = change.pop("use_columns", {})
    if not isinstance(use, dict):
        raise ValueError("use_columns 需要竖栏编号及逐字核对过的原文")  # noqa: TRY004 - invalid JSON field, reported as a validation error
    if not use:
        return
    available = {
        r["column_id"]: r
        for r in page["object_plan"].get("reading_hints", [])
        if "column_id" in r
    }
    used = {n["id"] for n in page["lines"] + change.get("extra", [])}
    width, height = page["size"]
    for name, value in use.items():
        hint = available.get(name)
        if (
            not hint
            or value != hint.get("suggested")
            or not isinstance(value, str)
            or not value
        ):
            raise ValueError(
                f"{name} 请按本页竖栏逐字核对，不一致时用 correct 或 extra 明确修正。"
            )
        members = hint.get("lines") or [hint["id"]]
        if any(
            i in change.get(action, {})
            for i in members
            for action in ("ignore", "remove", "correct")
        ) or any(
            link[end] in members
            for link in change.get("links", [])
            for end in ("from", "to")
        ):
            raise ValueError(f"{name} 与单行校正或关联冲突")
        glyphs = hint["glyphs"]
        if "".join(g["text"] for g in glyphs) != value.replace(" ", ""):
            raise ValueError(name + " 竖栏识字记录与内容不一致")
        for key in members:
            change.setdefault("ignore", {})[key] = (
                f"已逐字核对竖栏 {name}，按实测位置分别排字。"
            )
        prefix = f"column_{name}_"
        for i, rule in enumerate(hint.get("rules", []), 1):
            change.setdefault("guides", []).append(
                dict(rule, id=prefix + f"rule{i:02}")
            )
        for i, g in enumerate(glyphs, 1):
            key = prefix + f"{i:02}"
            if key in used:
                raise ValueError("竖栏与已有文字编号重复 " + key)
            used.add(key)
            x, y, w, h = g["box"]
            pad = max(2, round(0.05 * h))
            a, b = max(0, x - pad), max(0, y - pad)
            box = [a, b, min(x + w + pad, width) - a, min(y + h + pad, height) - b]
            row = {
                "id": key,
                "text": g["text"],
                "name": value + f" · {i}",
                "ocr_box_px": box,
                "tight": True,
            }
            row["column_group"] = prefix
            if "ink" in g:
                row.update(ink=g["ink"], pad=3)
            change.setdefault("extra", []).append(row)


def match_column(metrics, glyph):
    # Choose one face for a verified column, using the actual glyphs in reading order.
    import cv2
    from pro_fit import match_font

    batches = {}
    for row in metrics:
        if row.get("column_group") and "removed" not in row and not row.get("style"):
            batches.setdefault(row["column_group"], []).append(row)
    for members in batches.values():
        blocks = []
        for row in members:
            x, y, w, h = row["ink_box"]
            a = glyph[y : y + h, x : x + w]
            blocks.append(
                cv2.resize(
                    a, (max(1, round(w * 64 / h)), 64), interpolation=cv2.INTER_NEAREST
                )
            )
        gap = np.zeros((64, 5), np.uint8)
        combined = np.hstack([np.hstack((a, gap)) for a in blocks])[:, :-5]
        word = "".join(row["text"] for row in members)
        _, face, weight, *_ = match_font(word, combined, {}, False)
        for row in members:
            row["style"] = {"font": face, "bold": weight}


def number_pairs(rows):
    """Only a run of consecutive, aligned numbers with one same-line label each."""
    candidates = sorted(
        (
            r
            for r in rows
            if not r.get("removed") and re.fullmatch(r"[0-9]{1,2}", r["text"])
        ),
        key=lambda r: r["ink_box"][1],
    )
    result = []
    for first in candidates:
        if int(first["text"]) != 1:
            continue
        numbers = [first]
        x, _top, _w, h = first["ink_box"]
        if h <= 9:
            continue
        for r in candidates:
            a, b, u, v = r["ink_box"]
            if (
                int(r["text"]) != len(numbers) + 1
                or abs(x - a) > 0.28 * h
                or abs(v - h) > 0.21 * h
            ):
                continue
            if not 1.4 * h < b - numbers[-1]["ink_box"][1] < 4.4 * h:
                continue
            numbers.append(r)
        if len(numbers) < 3:
            continue
        labels = []
        for row in numbers:
            a, b, u, v = row["ink_box"]
            near = []
            for other in rows:
                if other.get("removed"):
                    continue
                x1, y1, w1, h1 = other["ink_box"]
                if (
                    0.15 * v < x1 - a - u < 2.45 * v
                    and abs(y1 + h1 / 2 - b - v / 2) < 0.35 * v
                    and 0.48 * h1 < v < 1.82 * h1
                    and len(other["text"]) >= 3
                    and w1 > h1 * 2
                ):
                    near.append(other)
            if len(near) != 1:
                break
            labels.append(near[0])
        if len(numbers) != len(labels):
            continue
        if np.ptp([r["ink_box"][0] for r in labels]) > 0.36 * h:
            continue
        for group in (numbers, labels):
            colors = np.asarray(
                [list(bytes.fromhex(i["color"].strip("#"))) for i in group], np.int16
            )
            sizes = [r["ink_box"][3] for r in group]
            if (
                np.ptp(colors, axis=0).max() <= 16
                and max(sizes) < 1.3 * min(sizes)
                and not any(
                    r.get("style")
                    or r.get("freeze")
                    or r.get("brush")
                    or r.get("accent_runs")
                    or r.get("column_group")
                    for r in group
                )
            ):
                result.append(group)
    return result


def align_directory(metrics, glyphs, width):
    from collections import Counter

    from pro_fit import match_font
    from pro_type import supports, system_faces

    def patch(row):
        x, y, w, h = row["ink_box"]
        return glyphs[y : y + h, x : x + w]

    for group in number_pairs(metrics):
        if len(group) > 24 or max(len(i["text"]) for i in group) > 64:
            continue
        readings = [
            match_font(
                i["text"],
                patch(i),
                {},
                i["ink_box"][3] * 960 / width >= 27
                and len(i["text"]) <= 56
                and not i["text"].isdecimal(),
            )
            for i in group
        ]
        votes = Counter(r[1:3] for r in readings)
        (family, bold), hits = votes.most_common(1)[0]
        if hits * 2 <= len(group) or len(votes) == 1:
            continue
        content = "".join(i["text"] for i in group)
        if not any(
            weight == bold and supports(file, content)
            for name, file, weight in system_faces(family, content, fetch=False)
        ):
            continue
        size = round(
            float(np.median([r[3] for r in readings if r[1:3] == (family, bold)]))
            * 960
            / width,
            2,
        )
        for row in group:
            row["style"] = {"font": family, "bold": bold, "font_size": size}
