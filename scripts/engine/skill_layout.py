"""Evaluate alternate text widths using measured wraps, without changing any copy."""

from __future__ import annotations

import re
from itertools import accumulate
from math import ceil


def long_lines(words, advance, limit):
    """Bound the work on long paragraphs without losing source-space offsets."""
    parts, run = [], []
    width = 0
    for token in words:
        length = advance(token)
        if not token.isspace() and width and width + length > limit:
            parts.append("".join(run))
            run, width = [], 0
        if width or not token.isspace():
            width += length
        run.append(token)
    if run:
        parts.append("".join(run))
    return parts


def heading_terms(rows):
    """Protect repeated phrases such as terms shared by a subheading and its explanation."""
    seen, terms = set(), set()
    for row in rows:
        phrases = re.findall(r"[\u3400-\u9fff]{3,}", row["text"])
        if row["role"] in {"title", "subheading"}:
            terms.update(p[i : i + 3] for p in phrases for i in range(len(p) - 2))
        names = {p[i : i + 4] for p in phrases for i in range(len(p) - 3)}
        for common in names & seen:
            terms.update((common[:3], common[1:]))
        seen.update(names)
    return terms


def polish_columns(layout, source, terms):
    """Move one gutter by at most one em when both sections still fit in full."""
    from pro_plan import compose, option, wrap
    from skill_reading import PROSE

    kind = layout.get("panel", {}).get("kind")
    side = (
        not kind
        and layout["flow"] in {"side", "portrait"}
        and layout["art_side"] in {"left", "right"}
        and len(layout["zones"]) == 1
        and not any(b.get("rail") for b in layout["boxes"])
    )
    if (
        layout.get("fixed")
        or layout.get("structural")
        or layout.get("protected_art")
        or (not side and kind not in {"evidence_lead", "caption_top", "caption_bottom"})
    ):
        return
    if side:
        columns = sorted({(b["x"], b["w"]) for b in layout["boxes"] if b["w"] < 860})
        if len(columns) != 1:
            return
    elif kind == "evidence_lead":
        edge = layout["art"][1] + layout["art"][3]
        columns = sorted(
            {(b["x"], b["w"]) for b in layout["boxes"] if b["y"] >= edge - 0.01}
        )
        if len(columns) != 2:
            return
    else:
        if layout.get("figure_boxes"):
            return
        columns = [(z[0], z[2]) for z in layout["zones"]]
    cells = [[b for b in layout["boxes"] if (b["x"], b["w"]) == col] for col in columns]

    def fragments(b):
        if b["role"] not in PROSE or "\n" in source[b["id"]]:
            return 0
        return sum(
            bool(re.match(r"^[\u3400-\u9fff][，。、！？；：]", s))
            for s in b["lines"][1:]
        )

    def typeset(cell, x, width):
        packed = []
        for b in cell:
            text = source[b["id"]]
            face = option([b["font"]], text, b["bold"])
            args = (text, face[1] if face else None, b["pt"], width, b["bold"])
            if wrap(*args)[1]:
                return
            lines, cuts = compose(*args, terms=terms)
            if len(lines) != len(b["lines"]):
                return
            candidate = dict(b, x=x, w=width, lines=lines, soft_breaks=cuts)
            if fragments(candidate):
                return
            packed.append(candidate)
        return packed

    if side:
        x, w = columns[0]
        if not any(map(fragments, cells[0])):
            return
        at_left = layout["art_side"] == "left"
        u, _, span, _ = layout["art"]
        spare = x - u - span if at_left else u - x - w
        for extra in range(2, min(int(spare - 14), int(layout["body_pt"])) + 1, 2):
            fitted = typeset(cells[0], x - extra if at_left else x, w + extra)
            if fitted:
                for b, updated in zip(cells[0], fitted, strict=True):
                    b.update(updated)
                    if not b["soft_breaks"]:
                        b.pop("soft_breaks")
                break
        return
    for i in range(len(cells) - 1):
        left, right = cells[i : i + 2]
        if not left or not right:
            continue
        tails = [sum(map(fragments, cell)) for cell in (left, right)]
        if bool(tails[0]) == bool(tails[1]):
            continue
        x, w = left[0]["x"], left[0]["w"]
        u, a = right[0]["x"], right[0]["w"]
        if u - x - w < 14 or abs(w - a) > 0.08 * max(w, a):
            continue
        em = layout["body_pt"]
        for amount in sorted({round(em * f) for f in (0.18, 0.34, 0.5, 0.67, 0.85, 1)}):
            delta = amount if tails[0] else -amount
            sizes = [
                (x, round(w + delta, 2)),
                (round(u + delta, 2), round(a - delta, 2)),
            ]
            if min(width for _, width in sizes) < 12 * em:
                continue
            pair = [typeset(c, *dims) for c, dims in zip((left, right), sizes)]
            if not all(pair):
                continue
            for j, (cell, fitted) in enumerate(zip((left, right), pair)):
                for b, updated in zip(cell, fitted, strict=True):
                    b.update(updated)
                    if not b["soft_breaks"]:
                        b.pop("soft_breaks")
                if kind != "evidence_lead":
                    zone = layout["zones"][i + j]
                    zone[0], zone[2] = sizes[j]
            layout["art"] = layout["zones"][0]
            break


def offer_evidence(register, pack, heading, groups, ratio, em, ts, margin):
    """Fit a full photograph beside the opening section and keep the next two below it."""
    if (
        not 0.65 <= ratio <= 1.6
        or len(groups) != 3
        or any(not group or group[0]["role"] != "subheading" for group in groups)
    ):
        return
    gap, width, height = 22, 960 - margin * 2, 540 - margin * 2
    cw = (width - gap) / 2
    lower = [
        pack(group, margin + i * (cw + gap), 0, cw, em, ts)
        for i, group in enumerate(groups[1:])
    ]
    bottom = max(h for _, h in lower)
    room = height - bottom - gap
    if room < 218 or abs(lower[0][1] - lower[1][1]) > 4.2 * em:
        return
    foot = [
        dict(b, y=round(b["y"] + 540 - margin - bottom, 2))
        for words, _ in lower
        for b in words
    ]
    # Set the width from the photograph's actual aspect, including portrait images.
    ideal = min(round(room * ratio), round(width * 0.435))
    for aw in (ideal, round(ideal * 0.9), round(ideal * 0.8)):
        frame_h = min(room, aw / ratio)
        if aw < 220 or aw * frame_h < 960 * 540 * 0.13:
            break
        text_width = width - gap - aw
        items, used = pack(heading + groups[0], margin, 0, text_width, em, ts)
        if (
            used > room
            or used < 0.54 * room
            or any(
                b["wide"] or (b["role"] == "subheading" and len(b["lines"]) > 1)
                for b in items + foot
            )
        ):
            continue
        top = [
            dict(b, y=round(b["y"] + margin + (room - used) * 0.38, 2)) for b in items
        ]
        picture = [960 - margin - aw, margin + (room - frame_h) / 2, aw, frame_h]
        panel = {
            "kind": "evidence_lead",
            "name": "首节配完整原图，下方两节并列",
            "window": "",
            "groups": [],
            "automatic": True,
        }
        register(
            "crossing",
            "above",
            em,
            ts,
            top + foot,
            picture,
            height,
            balance=abs(lower[0][1] - lower[1][1]),
            panel=panel,
        )
        return


def offer_sequence(register, pack, heading, groups, ratios, em, ts, margin, wraps):
    """Read wide scenes in order down the centre. Keep prose in two complete stacks."""
    if (
        len(groups) != 3
        or len(ratios) not in (3, 4)
        or min(ratios) < 2.15
        or any(not g or g[0]["role"] != "subheading" for g in groups)
    ):
        return
    from pro_plan import compose, option

    rows = heading + [r for group in groups for r in group]
    text = {r["id"]: r["text"] for r in rows}
    terms = heading_terms(rows)

    def fragments(box):
        # A greedy wrap is only a height estimate. Evaluate the final native breaks
        # before ceding any of the photograph's width to a column.
        if len(box["lines"]) < 2:
            return 0
        key = (box["id"], box["font"], box["bold"], box["pt"], box["w"])
        if key in wraps:
            return wraps[key]
        copy = text[box["id"]]
        face = option([box["font"]], copy, box["bold"])
        lines, _ = compose(
            copy,
            face[1] if face else None,
            box["pt"],
            box["w"],
            box["bold"],
            terms=terms,
        )
        wraps[key] = sum(
            bool(re.match(r"^[\u3400-\u9fff][，。、！？；：]", row))
            for row in lines[1:]
        )
        return wraps[key]

    width, height, gap = 960 - 2 * margin, 540 - 2 * margin, 18
    title, used = pack(heading[:1], margin, margin, width, em, ts)
    if not title or len(title[0]["lines"]) > 1 or title[0]["wide"]:
        return
    start = margin + used + 16
    room = 540 - margin - start
    unit = sum(1 / r for r in ratios)
    for share in (0.34, 0.32, 0.30, 0.28):
        aw = min(round(width * share), int((room - 8 * (len(ratios) - 1)) / unit))
        ah = aw * unit + 8 * (len(ratios) - 1)
        if ah < room * 0.68 or min(aw / r for r in ratios) < 56:
            continue
        available = width - aw - gap * 2
        # Test the next whole character width on each side of the strip.
        step = em * 1.028
        wider = ceil(ceil(available / (2 * step)) * step)
        choices = []
        for lw in dict.fromkeys([round(available / 2), available - wider, wider]):
            rw = available - lw
            if min(lw, rw) < 14 * em:
                continue
            x = margin + lw + gap
            left, a = pack(heading[1:] + groups[0], margin, 0, lw, em, ts)
            right, b = pack(groups[1] + groups[2], x + aw + gap, 0, rw, em, ts)
            if (
                max(a, b) > room
                or min(a, b) < 0.54 * room
                or abs(a - b) > room * 0.28
                or any(
                    box["wide"]
                    or len(box["lines"])
                    > {"title": 2, "subheading": 1}.get(box["role"], 7)
                    for box in left + right
                )
            ):
                continue
            top = start + (room - max(a, b)) * 0.42
            for cell, h in ((left, a), (right, b)):
                for box in cell:
                    box["y"] = round(box["y"] + top + (max(a, b) - h) * 0.35, 2)
            tails = sum(map(fragments, left + right))
            choices.append(((tails, abs(a - b)), x, left + right))
        if choices:
            (tails, balance), x, columns = min(choices, key=lambda c: c[0])
            if tails and share > 0.28:
                continue
            panel = {
                "kind": "center_sequence",
                "name": "左栏导读与首节，中间按原序由上往下看图，右栏接排后两节",
                "window": "",
                "groups": [],
                "automatic": True,
            }
            register(
                "frieze",
                "center",
                em,
                ts,
                title + columns,
                [x, start + (room - ah) / 2, aw, ah],
                height,
                balance=balance,
                panel=panel,
            )
            return


def column_variants(
    place,
    pack,
    groups,
    header,
    top,
    available,
    margin,
    width,
    height,
    gap,
    art_gap,
    em,
    ts,
    equal,
    ratios,
):
    """Fit uneven sections to one shared image band. Long evidence gets more width."""
    count = len(groups)
    if count not in (2, 3, 4) or available < 175:
        return
    heights = [h for _, h in equal]
    baseline = max(heights)
    imbalance = baseline - min(heights)
    if imbalance < em * 1.25:
        return
    inner = width - gap * (count - 1)
    ideal = inner / count
    seen = set()
    # Re-measure after every change. The line count changes discontinuously with width.
    for power in (0.5, 0.84):
        weights = [max(em * 2, h) ** power for h in heights]
        fractions = [max(0.65, min(1.6, count * w / sum(weights))) for w in weights]
        widths = [round(inner * f / sum(fractions), 2) for f in fractions]
        if min(widths) < max(158, ideal * 0.57):
            continue
        offsets = list(accumulate([0] + [w + gap for w in widths[:-1]]))
        if tuple(widths) in seen:
            continue
        seen.add(tuple(widths))
        cols = [
            pack(group, margin + x, top, w, em, ts)
            for group, x, w in zip(groups, offsets, widths, strict=True)
        ]
        actual = [h for _, h in cols]
        high = max(actual)
        spread = high - min(actual)
        if high > baseline or (high == baseline and spread >= imbalance - em * 0.5):
            continue
        room = available - high - art_gap
        if room < 95:
            continue
        text = [r for boxes, _ in cols for r in boxes]
        if any(b["wide"] for b in text):
            continue
        shift = room + art_gap
        place(
            "frieze",
            "above",
            header + [dict(b, y=round(b["y"] + shift, 2)) for b in text],
            [[margin, top, width, room]],
            height,
            spread,
        )
        place(
            "panorama",
            "bottom",
            [dict(b, align="center") for b in header] + text,
            [[margin, top + high + art_gap, width, room]],
            height,
            spread,
        )
        if ratios and len(ratios) == count:
            zones = [
                [margin + x, top, w, room] for x, w in zip(offsets, widths, strict=True)
            ]
            place(
                "aligned",
                "above",
                header + [dict(b, y=round(b["y"] + shift, 2)) for b in text],
                zones,
                height,
                spread,
            )


def balance_summary(layout):
    groups = [
        b
        for b in layout["boxes"]
        if b["role"]
        in {"subheading", "body", "reason", "evidence", "action", "boundary"}
    ]
    columns = {}
    for b in groups:
        columns.setdefault((round(b["x"], 2), round(b["w"], 2)), []).append(b)
    spans = []
    for (x, w), rows in sorted(columns.items()):
        spans.append(
            {
                "x": x,
                "width": w,
                "ids": [r["id"] for r in rows],
                "lines": sum(len(r["lines"]) for r in rows),
                "height": round(
                    max(r["y"] + r["h"] for r in rows) - min(r["y"] for r in rows), 2
                ),
            }
        )
    return {
        "columns": spans,
        "unequal_widths": len({s["width"] for s in spans}) > 1,
        "art_fit": layout["art_fit"],
        "fixed": layout["fixed"],
    }


def unbroken(text):
    """Groups that cannot be split without separating a quantity, a unit or a condition."""
    return re.compile(
        r"(?:[+−-]?\d+(?:[.,]\d+)*[ \t]*(?:%|％|万|亿)?[ \t]*(?:至|~|～|–|—|-)[ \t]*)?"
        r"[+−-]?\d+(?:[.,]\d+)*[ \t]*(?:(?:万亿|亿|万|千|百)[ \t]*)?(?:个百分点|百分点|千瓦时|平方公里|平方米|立方米|"
        r"千米|厘米|毫米|微米|米|公里|公斤|小时|分钟|毫秒|秒|摄氏度|人民币|美元|标准箱|人次|人|吨|元|倍|台|件|天|℃|%|％|‰|km/h|m/s|kWh|km²|m²|km|kg|cm|mm|[KMG]B)(?![a-zA-Z])",
        re.IGNORECASE,
    ).finditer(text)


def keep_units(text, tokens):
    ranges = list(unbroken(text))
    if not ranges:
        return tokens
    offset = 0
    parts = []
    k = 0
    for token in tokens:
        while k < len(ranges) and offset >= ranges[k].end():
            k += 1
        if k < len(ranges) and ranges[k].start() < offset < ranges[k].end() and parts:
            parts[-1] += token
        else:
            parts.append(token)
        offset += len(token)
    return parts
