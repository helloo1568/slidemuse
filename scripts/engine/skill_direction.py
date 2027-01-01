"""Compose an entire new deck using local geometry, visual evidence and reading order."""

from __future__ import annotations

import re
from collections import Counter

from skill_framing import FAMILY, MULTI, compatible


def footer_cells(rows):
    """Take only an existing, intact suffix. No new metrics or detached units."""
    cells = []
    end = len(rows)
    while end and len(cells) < 4:
        last = rows[end - 1]
        if last["role"] in {"source", "unit", "title", "claim", "subheading"}:
            break
        start = end - 1
        if (
            start
            and rows[start - 1]["role"] in {"subheading", "label"}
            and last["role"] != "label"
        ):
            start -= 1
        if rows[start]["role"] not in {"subheading", "label"}:
            break
        if sum(len(r["text"]) for r in rows[start:end]) > 34:
            break
        if cells and (
            end - start != len(cells[0]) or rows[start]["role"] != cells[0][0]["role"]
        ):
            break
        cells.insert(0, rows[start:end])
        end = start
    if (
        len(cells) < 2
        or not end
        or rows[end - 1]["role"] in {"subheading", "label", "unit"}
    ):
        return None
    if cells[0][0]["role"] == "label" and any(
        r["role"] == "subheading" for r in rows[:end]
    ):
        # Do not peel a list of evidence from its heading.
        return None
    return rows[:end], cells


def offer_rail(register, pack, suffix, em, ts, margin, placement, width):
    """Measure a full-width caption rail underneath a copy/hero split."""
    top, cells = suffix
    gap, full = 20, 960 - 2 * margin
    cell = (full - (len(cells) - 1) * gap) / len(cells)
    rail = [
        pack(group, margin + i * (cell + gap), 0, cell, em, ts)
        for i, group in enumerate(cells)
    ]
    h = max(height for _, height in rail)
    if h > 105 or any(len(b["lines"]) > 2 for boxes, _ in rail for b in boxes):
        return
    floor = 540 - margin - h
    high = floor - margin - 28
    if high < 220:
        return
    ax = margin if placement == "left" else margin + width + 24
    tx = 960 - margin - width if placement == "left" else margin
    boxes, used = pack(top, tx, margin, width, em, ts)
    if used > high:
        return
    header = [dict(b, y=round(b["y"] + (high - used) * 0.38, 2)) for b in boxes]
    foot = [
        dict(b, y=round(b["y"] + floor, 2), align="center", rail=i + 1)
        for i, (bs, _) in enumerate(rail)
        for b in bs
    ]
    register(
        "portrait",
        placement,
        em,
        ts,
        header + foot,
        [ax, margin, full - width - 24, high],
        540 - 2 * margin,
    )


SHAPES = {
    "bleed": "主景满版延伸到出血边缘，文字一侧借景深和明暗自然留空，题字与主体错位呼应。",
    "index": "目录沿同一根细线排出章节，主物从边缘入画，空白区域保持明净。",
    "arc": "让大幅实景靠文字的一侧沿一条偏心大圆弧裁切，弧顶向留白伸展。弧线是照片边界，全程留在图区内。",
    "lens": "主景裁成一个完整的大圆窗，主体与关键细节收在圆内，窗外留白。圆周细线和旁文保持间距。",
    "wave": "主景与留白共用一道舒展的起伏曲线，实景沿线收边，文字留在曲线外。",
    "cut": "主体精细抠边，背景与纸面连成一体。用轻投影交代体积，保留独特外轮廓。",
    "slice": "斜切照片边界顺着物体的运动方向收束，大色面在切口内结束。",
    "macro": "截取一处有解释力的局部特写，纹理铺满整个图区，关键细节保持完整。",
    "gallery": "同一行横排等宽等高的独立画面，窄缝隔开，每幅取景不同，保持上下边缘对齐。",
    "grid": "在给定的一个图区内排两行两列共四幅独立画面，等大、窄十字留缝，左上、右上、左下、右下依次读图。正文保持整段。",
    "rings": "横向排一列等大的圆形实景节点，沿圆周裁切，各圆之间用细线串联。按从左到右的顺序表现阶段。",
    "insets": "第一处为宽幅主景，后两处各裁成一个完整的圆形近景，沿主景边缘依次嵌入。两圆错开主体，均留在图区内。",
    "sequence": "用同一地平线串起不同动作，主体形态逐步改变，前后阶段的视觉方向一致。",
    "timeline": "用带实景节点的横向时间轴展示阶段，从起点到终点有明确方向，节点只用已有时间。",
    "compare": "两块同尺度画面在一条细分界线上对照，拍摄角度一致，只强调同一部位的差异。",
    "offset": "两组图文沿对角线错落，第一组先图后文，第二组先文后图，图像边缘共用一条基准线。",
    "panorama": "主场景铺成一幅宽银幕全景，远近景贯通，用水平线连接不同信息区。",
    "diagram": "一幅精细剖面或装配关系图，整体与局部用短引线连接，真实位置和结构关系优先。",
    "locator": "以实物俯视图为底，用两条细定位线标出关键部位，旁边嵌一个无字细节放大窗。",
    "spread": "主画面占大幅，另一幅只展示局部证据，利用留白和不同取景尺度分出主次。",
    "document": "保持传入证据、图表、坐标轴、单位和边界完整。图外用细线与文字对齐。",
    "locked": "",
}


def _base(slide, layout):
    """All styles share the same choices. Data and measured space override decoration."""
    plan = slide.get("visual_plan") or {}
    role, kind = slide.get("role"), plan.get("kind")
    flow = layout.get("flow")
    zones = layout.get("zones") or []
    if not layout.get("fits") or not zones or layout.get("fixed"):
        return ["locked"]
    if layout.get("panel", {}).get("kind") == "photo_bookends":
        return ["photo_bookends"]
    if (
        slide.get("visual_materials")
        or layout.get("figure_boxes")
        or layout.get("protected_art")
    ):
        return ["document"]
    if layout.get("panel"):
        panel = layout["panel"]
        return [panel.get("contour", panel["kind"])]
    if role in {"cover", "封面", "title"}:
        return ["bleed"]
    if role in {"agenda", "目录"}:
        return ["index"]
    if role in {"closing", "结束", "结尾", "conclusion", "summary"}:
        return ["wave", "cut", "bleed"]
    _, _, w, h = max(zones, key=lambda r: r[2] * r[3])
    count = len(plan.get("parts", []))
    if flow == "essay":
        return ["offset"]
    if flow == "aligned":
        return ["gallery"]
    if flow == "pair":
        if kind == "comparison":
            return ["compare"]
        if kind in {"structure", "mechanism", "spatial"}:
            return ["spread", "compare"]
        return ["compare", "spread"] if count == 2 else ["spread"]
    if flow in {"frieze", "crossing", "columns", "panorama"}:
        if kind == "timeline":
            return ["timeline", "sequence"]
        if kind == "process":
            return ["sequence", "panorama"]
        if kind == "comparison":
            return ["compare"]
        if kind in {"structure", "mechanism"}:
            return ["diagram", "panorama"]
        return ["panorama", "macro"]
    if kind in {"timeline", "process"}:
        return ["sequence", "slice", "wave"]
    if kind == "comparison":
        return ["compare", "macro"]
    if kind == "spatial":
        return ["locator", "diagram"]
    if kind in {"structure", "mechanism"}:
        return ["diagram", "cut", "arc"]
    if flow == "focus":
        return ["lens", "cut", "macro"] if min(w, h) >= 150 else ["cut", "macro"]
    return ["arc", "cut", "wave", "slice", "macro"]


def choices(slide, layout):
    base = _base(slide, layout)
    p = layout.get("framing")
    if (
        not p
        or base[0] in {"locked", "document", "bleed", "index"}
        or layout.get("structural")
    ):
        return base
    extra = compatible(p, layout)
    active = [k for k in extra if k in p["preferred"] or k in MULTI]
    active.sort(key=lambda k: (k != p.get("target"), k not in p["preferred"]))
    if active and p["shots"]:
        return active
    safe = [
        k
        for k in base
        if k not in p["exclude"]
        and (
            k not in {"arc", "lens", "wave"}
            or k in extra
            or p["kind"] in {"timeline", "process"}
        )
    ]
    return list(dict.fromkeys(active + safe)) or ["cut"]


def accent(layout, slide):
    """Point only at approved paragraphs. Positions are measured in the original frame."""
    boxes = layout["boxes"]
    text = {r["id"]: r["text"] for r in slide["items"]}
    rail = [b for b in boxes if b.get("rail")]
    if rail:
        metric = (
            sum(
                bool(re.search(r"\d", text[b["id"]]))
                for b in rail
                if b["role"] != "subheading"
            )
            >= 2
        )
        return ("metrics" if metric else "icons"), rail
    groups = [b for b in boxes if b["role"] == "subheading"]
    if len(groups) >= 3 and len({b["x"] for b in groups}) == len(groups):
        return "captions", groups
    keys = [
        b
        for b in boxes
        if b["role"] in {"evidence", "claim", "reason", "body"}
        and re.search(
            r"\d+(?:[.，,]\d+)?\s*(?:%|万|元|次|月|天|年|台|分钟|米|倍)", text[b["id"]]
        )
    ]
    if len(keys) >= 2:
        return "figures", keys[:2]
    if len(groups) >= 2:
        return "markers", groups
    return "quiet", []


ACCENTS = {
    "metrics": "底部通栏用强调色铺底，每格仅突出原有数值和单位，保留条件和对象。文字用反差足够的颜色。",
    "icons": "底部留一条连续底带，每项原文配一个同线宽、不同含义的小图标，文字基线对齐。",
    "captions": "每节小标题与对应图景沿同一竖线对齐，用留白隔开。",
    "figures": "两处数字在原句中同色加重，保留单位与比较条件，不重复摘录。",
    "markers": "仅在小标题旁配与段意相关的单色小图形，正文连贯。",
    "quiet": "保留宽松的文字留白，让主物轮廓清晰。",
}


def storyboard(slides, layouts, *, previous=()):
    """Look ahead over the whole sequence. Keep a small set of distinct recent contours."""
    domains = [choices(s, l) for s, l in zip(slides, layouts, strict=True)]
    # State = cumulative cost, short shape history, usage, decisions.
    states = [(0, (), Counter(), ())]
    for i, options in enumerate(domains):
        frontier = {}
        for cost, hist, seen, path in states:
            for rank, shape in enumerate(options):
                break_run = shape in {"locked", "bleed", "document", "index"}
                family = FAMILY.get(shape, shape)
                recency = sum(
                    weight
                    for old, weight in zip(reversed(hist), (10, 4, 1))
                    if old == family
                )
                peers = sum(
                    p[i].get("family", p[i]["shape"]) == family for p in previous
                )
                framing = layouts[i].get("framing", {})
                wanted = framing.get("preferred", [])
                penalty = (
                    4
                    if shape not in wanted and any(k in wanted for k in options)
                    else 0
                )
                same = seen[("shape", shape)]
                score = cost + (
                    0
                    if break_run
                    else rank
                    + penalty
                    + recency
                    + 2 * seen[family]
                    + 2 * same
                    + 4 * peers
                )
                memory = () if break_run else (*hist[-2:], family)
                if memory in frontier and score >= frontier[memory][0]:
                    continue
                counts = seen.copy()
                counts[family] += 1
                counts[("shape", shape)] += 1
                frontier[memory] = (score, memory, counts, (*path, shape))
        states = sorted(frontier.values(), key=lambda v: v[0])[:24]
    result = []
    for s, l, shape in zip(slides, layouts, states[0][3], strict=True):
        if shape == "locked":
            item = {
                "shape": shape,
                "accent": "none",
                "paragraphs": [],
                "instruction": "",
            }
        elif l.get("panel") and shape != "document":
            from skill_panels import art_plan

            item = art_plan(l["panel"], s["items"])
        else:
            mode, marks = accent(l, s)
            order = {r["id"]: i for i, r in enumerate(s["items"], 1)}
            parts = (s.get("visual_plan") or {}).get("parts", [])
            shots = l.get("framing", {}).get("shots", []) if shape in MULTI else []
            detail = ""
            if shots:
                detail = f"共{len(shots)}幅，依次对应下文各观察点，每幅只出现一次。保留原有分节，不新增图注或编号。"
                if mode == "captions" and (
                    shape in {"grid", "insets"} or len(marks) != len(shots)
                ):
                    mode, marks = "quiet", []
            if shape == "lens" and l.get("flow") == "focus":
                detail = "圆窗居中，原有各节分列圆周两侧，沿圆弧留白。正文横排，行首对齐，不绕弯排字。"
                if mode == "captions":
                    mode, marks = "quiet", []
            if shape == "index" and mode == "icons":
                detail = "按章节顺序并排，保留原编号。"
            if shape == "compare" and len(l["zones"]) == 1:
                detail += "两幅对照放在同一预留图区内。"
            item = {
                "shape": shape,
                "accent": mode,
                "paragraphs": [order[b["id"]] for b in marks],
                "instruction": SHAPES[shape] + detail + ACCENTS[mode],
            }
            if shots:
                item["frames"] = [{"part": p["id"], "refs": p["refs"]} for p in parts]
        if shape == "photo_bookends" and (
            s.get("visual_materials") or l.get("figure_boxes")
        ):
            item["instruction"] += SHAPES["document"]
        item["family"] = FAMILY.get(shape, shape)
        if l:
            l["art_direction"] = item
        result.append(item)
    return result


def visual_runs(rows, slides):
    """Compare the observed, text-masked foreground. Ignore margins and title decoration."""
    import cv2
    import numpy as np

    vectors, order = {}, {key: i for i, key in enumerate(slides)}
    for row in rows:
        key = row["id"]
        grid = row.get("visual", {}).get("edge_grid")
        layout = slides[key].get("layout", {})
        mode = slides[key].get("text_density", {}).get("mode")
        if (
            not grid
            or mode == "structure"
            or layout.get("fixed")
            or layout.get("art_direction", {}).get("shape") in ("locked", "document")
        ):
            continue
        v = np.asarray(grid, dtype=float)
        if v.shape != (9, 16):
            continue
        v = v[2:, 1:-1]
        if np.count_nonzero(v > 20) < 7:
            continue
        blurred = cv2.GaussianBlur(np.sqrt(v), (3, 3), 0.62)
        if blurred.std() < 1.2:
            continue
        a = blurred - blurred.mean()
        vectors[key] = a / np.linalg.norm(a)

    def similar(a, b):
        return max(float((a * b).sum()), float((a * b[:, ::-1]).sum()))

    runs, group = [], []
    for key, v in vectors.items():
        if group and (
            order[key] != order[group[-1]] + 1
            or min(similar(v, vectors[k]) for k in group[-2:]) < 0.88
        ):
            if len(group) >= 3:
                runs.append(group)
            group = []
        group.append(key)
    if len(group) >= 3:
        runs.append(group)
    return runs


def sheet_runs(features, cards, plan):
    """Spot a repeated or mirrored template within a single real overview."""
    result = []
    for card in cards:
        n = card["number"]
        series = []
        for i, slot in enumerate(plan["slots"]):
            pos = slot.get("slot", i + 1) if slot else i + 1
            v = features.get((n, pos))
            if (
                not slot
                or v is None
                or slot.get("role")
                in {
                    "cover",
                    "agenda",
                    "closing",
                    "section-divider",
                    "目录",
                    "封面",
                    "结束",
                    "过渡",
                }
            ):
                series = []
                continue
            if series and any(
                max(float((a * v).sum()), float((a * v[:, ::-1]).sum())) < 0.82
                for _, a in series[-2:]
            ):
                series = []
            series.append((pos, v))
            if len(series) == 3:
                result.append({"option": n, "slots": [k for k, _ in series]})
            elif len(series) > 3:
                result[-1]["slots"].append(i + 1)
    return result
