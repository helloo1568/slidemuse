"""Carry visual intent through OCR; offer measured, optional crops without guessing chart data."""

from __future__ import annotations

import copy
import re

import cv2
import numpy as np
from pro_common import digest, write

CHART = re.compile(
    r"条形图|柱(?:状|形)图|条状图|折线图|饼图|圆环图|环形图|堆叠图|散点图|雷达图|面积图|瀑布图|数据图表|(?:横向|纵向|水平|对比|成本|时间|进度|数值|占比|金额|比例|数据|时长|统计)(?:对比)?(?:柱|条)(?!件)|(?:时长|时间)带|(?:合格率|环形|占比|百分比)仪表|bar chart|line chart|pie chart|histogram",
    re.IGNORECASE,
)
TABLE = re.compile(
    r"数据表格|(?:对照|对比|统计|费用|明细|收支)表|表格|单元格|行列标题|data table",
    re.IGNORECASE,
)
DIAGRAM = re.compile(
    r"流程图|结构图|组织图|连线|箭头|步骤图|节点图|树状图|flowchart|connector",
    re.IGNORECASE,
)
DECOR = re.compile(
    r"纯背景|底纹|留白|纯装饰|装饰纹|背景光|空白处|天空|晨曦|朝霞|日出|云纹|暗纹"
)
SUBJECT = re.compile(
    r"无人机|汽车|飞机|人像|人物|航线|建筑|车辆|照片|截图|产品|设备|图标|实物|标志|图例|路线|起降坪"
)


def requested(task):
    """Do not lose parts when a page uses visual_plan rather than elements."""
    visual = task.get("visual_plan") or {}
    result = []
    for i, p in enumerate(visual.get("parts") or [], 1):
        where = str(p.get("at", ""))
        draw = str(p.get("draw", ""))
        desc = where + " " + draw
        target = "picture"
        if TABLE.search(desc):
            target = "table"
        elif CHART.search(desc):
            target = "chart"
        elif DIAGRAM.search(desc):
            target = "diagram"
        elif DECOR.search(where) and not SUBJECT.search(where):
            target = "background"
        result.append(
            {
                "id": str(p.get("id") or f"part{i}"),
                "at": where,
                "draw": draw,
                "refs": p.get("refs", []),
                "target": target,
            }
        )
    for e in task.get("elements", []):
        kind = e.get("kind")
        if kind in ("chart", "table") or (
            kind == "image"
            and e.get("separate_asset")
            and e.get("role") not in ("background", "整页视觉底", "背景")
        ):
            identifier = str(e["id"])
            row = {
                "id": identifier,
                "target": kind if kind != "image" else "picture",
                "required": True,
                "at": str(e.get("name", "")),
            }
            result = [x for x in result if x["id"] != identifier]
            result.append(row)
    return result


def measured(image, lines):
    """Detect visible non-letter detail. Outputs are hypotheses in ORIGINAL pixels, never automatic edits."""
    w, h = image.size
    scale = min(1.0, 960 / max(w, h))
    W, H = max(1, round(w * scale)), max(1, round(h * scale))
    rgb = np.asarray(image.convert("RGB").resize((W, H)))
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(grey, (3, 3), 0), 110, 225)
    eligible = np.ones_like(edges)
    border = max(2, round(min(W, H) * 0.006))
    eligible[:border] = eligible[-border:] = eligible[:, :border] = eligible[
        :, -border:
    ] = 0
    for line in lines:
        x, y, dx, dy = line["ocr_box_px"]
        pad = max(2, min(10, round(dy * scale * 0.14)))
        left, top = max(0, int(x * scale) - pad), max(0, int(y * scale) - pad)
        eligible[
            top : round((y + dy) * scale) + pad + 1,
            left : round((x + dx) * scale) + pad + 1,
        ] = 0
    edges[eligible == 0] = 0
    total = W * H
    radius = max(2, round(min(W, H) * 0.0038))
    ink = cv2.dilate(
        edges,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1)),
    )
    ink[eligible == 0] = 0
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    rects = []
    for x, y, dx, dy, pixels in sorted(stats[1:].tolist(), key=lambda r: -r[4]):
        area = dx * dy / total
        if (
            area < 0.0025
            or area >= 0.78
            or pixels < total * 0.0011
            or min(dx, dy) < max(9, min(W, H) * 0.029)
            or max(dx / dy, dy / dx) > 12
        ):
            continue
        samples = edges[y : y + dy, x : x + dx]
        density = float(np.count_nonzero(samples)) / samples.size
        if density < 0.011 or pixels / (dx * dy) < 0.08:
            continue
        left = round(x * w / W)
        top = round(y * h / H)
        box = [left, top, round((x + dx) * w / W) - left, round((y + dy) * h / H) - top]
        if any(overlap(box, item["box"]) > 0.36 for item in rects):
            continue
        rects.append(
            {
                "id": f"crop{len(rects) + 1:02}",
                "box": box,
                "mode": "photo",
                "area": round(area, 4),
                "ocr_overlap": round(
                    1 - float(eligible[y : y + dy, x : x + dx].mean()), 3
                ),
            }
        )
        if len(rects) >= 12:
            break
    from skill_fineart import faint_regions

    rects.extend(faint_regions(image, lines, grey, eligible, rects))
    from skill_painted import candidates as artworks

    paintings = artworks(image, lines)
    if paintings:
        rects = paintings + [
            r
            for r in rects
            if r.get("kind") == "seal"
            or all(overlap(r["box"], p["box"]) < 0.70 for p in paintings)
        ]
    from skill_painted import contour

    if not paintings and rects:
        pixels = np.asarray(image.convert("RGB"))
        for item in rects:
            if not any(overlap(item["box"], line["ocr_box_px"]) for line in lines):
                contour(pixels, item, lines)
    edge_ratio = round(float(np.count_nonzero(edges)) / total, 5)
    return {
        "regions": rects,
        "detail_ratio": edge_ratio,
        "visual_evidence": bool(rects or edge_ratio >= 0.006),
    }


def overlap(a, b):
    x, y, w, h = a
    u, v, d, e = b
    common = max(0, min(x + w, u + d) - max(x, u)) * max(
        0, min(y + h, v + e) - max(y, v)
    )
    return common / max(1, min(w * h, d * e))


def line_markers(image, lines):
    """Flag a solid dot traversed by a thin rule. Preserve the OCR text for review."""
    result = []
    for row in lines:
        x, y, w, h = row["ocr_box_px"]
        if (
            len(row["text"].strip()) != 1
            or row.get("confidence", 1) >= 0.9
            or min(w, h) < 8
            or not 0.7 <= w / h <= 1.4
            or x < w
            or x + 2 * w > image.width
        ):
            continue
        strip = np.asarray(
            image.crop((x - w, y, x + 2 * w, y + h)).convert("RGB"), dtype="int16"
        )
        center = strip[h // 4 : h - h // 4, w + w // 4 : 2 * w - w // 4]
        tone = np.median(center, axis=(0, 1))
        same = np.abs(strip - tone).max(axis=2) < 38
        if same[:, w : 2 * w].mean() < 0.60:
            continue
        left, right = same[:, :w].mean(axis=1), same[:, 2 * w :].mean(axis=1)
        through = (left > 0.8) & (right > 0.8)
        if (
            0 < through.sum() <= 0.32 * h
            and through[h // 3 : 2 * h // 3].any()
            and max(left[~through].mean(), right[~through].mean()) < 0.18
        ):
            result.append(row["id"])
    return result


def scan_plan(task, image, lines):
    from skill_graphics import bar_hints, has_values, shape_candidates
    from skill_guides import detect

    candidates = shape_candidates(image, lines)
    measures = measured(image, lines)
    if candidates:
        measures["visual_evidence"] = True
        measures["regions"] = [
            r
            for r in measures["regions"]
            if not any(
                s.get("labels")
                and overlap(r["box"], s["box"]) > 0.66
                and r["box"][2] * r["box"][3] <= 1.6 * s["box"][2] * s["box"][3]
                for s in candidates
            )
        ]
    return {
        "kind": (task.get("visual_plan") or {}).get("kind", ""),
        "parts": requested(task),
        "shape_candidates": candidates,
        "guides": detect(image, lines),
        "possible_line_markers": line_markers(image, lines),
        "possible_charts": bar_hints(candidates),
        "data_ready": [x["id"] for x in task.get("elements", []) if has_values(x)],
        **measures,
    }


def save_plan(stage, inventory):
    rows = [
        {"id": p["id"], "size": p["size"], "source": p["source"], **p["object_plan"]}
        for p in inventory["pages"]
    ]
    write(
        stage / "object-plan.json",
        {
            "inventory_id": digest(inventory),
            "scope": inventory["scope"],
            "pages": rows,
            "guidance": "先看原图。reading_hints 中有 column_id 的竖栏须核对首尾字母、横线和间距，确认后在 use_columns 填编号与原文。guides 中的图框、圆点、引线和箭头逐个核实方向和端点，确认后用 use_guides。特殊纹样在 pictures 用 motif，原生竖排或公式在 native 标明。possible_line_markers 是疑似线上的圆点，确认是图案后再填 ignore。逐项对照 parts，核准的独立图框编号填 use_regions，核准的形状编号填 use_shapes。轮廓不准时改填 pictures 或 native。data_ready 可用 use_data 按实测范围重建。所有坐标按原图像素。表图需要原数据，保留项逐件写明原因。",
        },
    )
    return {
        "parts": sum(len(r["parts"]) for r in rows),
        "paragraph_candidates": sum(len(r.get("paragraphs", [])) for r in rows),
        "region_candidates": sum(len(r["regions"]) for r in rows),
        "guide_candidates": sum(len(r.get("guides", [])) for r in rows),
        "shape_candidates": sum(len(r["shape_candidates"]) for r in rows),
        "data_ready": sum(len(r["data_ready"]) for r in rows),
        "check_symbols": {
            r["id"]: r.get("possible_line_markers", [])
            + [
                k
                for shape in r["shape_candidates"]
                for k in shape["possible_false_text"]
            ]
            for r in rows
            if r.get("possible_line_markers")
            or any(shape["possible_false_text"] for shape in r["shape_candidates"])
        },
        "data_review": [
            r["id"]
            for r in rows
            if r["possible_charts"]
            or any(p["target"] in {"chart", "table"} for p in r["parts"])
        ],
        "visual_review": [r["id"] for r in rows if r["visual_evidence"] or r["parts"]],
    }


def expand(inventory, edits):
    """Expand only reviewed regions. Keep the source decisions and their hash untouched."""
    from skill_board import normalize
    from skill_edit import materialize as join_paragraphs
    from skill_graphics import materialize
    from skill_guides import materialize as add_guides
    from skill_letterfit import prepare_titles

    changes = copy.deepcopy(edits)
    for page in inventory["pages"]:
        change = changes["pages"][page["id"]]
        from skill_spine import materialize as add_columns

        add_columns(page, change)
        prepare_titles(page, change)
        materialize(page, change)
        add_guides(page, change)
        normalize(page, change)
        join_paragraphs(page, change)
        selected = change.pop("use_regions", [])
        if not selected:
            continue
        pool = {r["id"]: r for r in page.get("object_plan", {}).get("regions", [])}
        if (
            not isinstance(selected, list)
            or not all(isinstance(n, str) and n in pool for n in selected)
            or len(set(selected)) != len(selected)
        ):
            raise ValueError(
                page["id"] + " 的 use_regions 只能使用本页核过的候选编号，不能重复。"
            )
        pictures = change.setdefault("pictures", [])
        for identifier in selected:
            r = pool[identifier]
            if r["ocr_overlap"] > 0.12 and not (
                r["mode"] == "motif" and r.get("exclude_text")
            ):
                raise ValueError(
                    f"{page['id']} {identifier} 与文字区域相交较多，请按原图改用 pictures 精确圈选。"
                )
            if any(
                item["id"] == identifier
                or (
                    overlap(item["box"], r["box"]) > 0
                    and not (item.get("mode") == r["mode"] == "wash")
                )
                for item in pictures
            ):
                raise ValueError(
                    f"{page['id']} {identifier} 重名或与其他图件重叠，请核对实际边界。"
                )
            pictures.append(
                {
                    k: r[k]
                    for k in (
                        "id",
                        "box",
                        "mode",
                        "paper",
                        "threshold",
                        "polarity",
                        "exclude_text",
                        "ink",
                        "points",
                        "pad",
                        "flush_edges",
                    )
                    if k in r
                }
            )
    return changes
