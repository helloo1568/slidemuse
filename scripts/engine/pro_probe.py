"""Edit real native objects in a copy. Check the saved deck, workbook and changed pixels."""

from __future__ import annotations

import copy
import hashlib
import io
from pathlib import Path

import numpy as np
from PIL import Image
from pptx.chart.data import CategoryChartData
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pptx.oxml.ns import qn


def key(shape):
    return shape.name.split(" | ", 1)[0]


def shapes(container):
    for shape in container:
        yield shape
        if shape.shape_type == Shape.GROUP:
            yield from shapes(shape.shapes)


def identity(shape):
    return [shape.shape_id, key(shape)]


def member(slide, ident):
    candidates = [s for s in shapes(slide.shapes) if identity(s) == ident]
    if len(candidates) != 1:
        raise ValueError(f"无法唯一找到对象 {ident}")
    return candidates[0]


def rectangle(shape, prs):
    return [
        shape.left / prs.slide_width,
        shape.top / prs.slide_height,
        shape.width / prs.slide_width,
        shape.height / prs.slide_height,
    ]


def preserve_chart(shape):
    """Keep a 3-D bar/column chart intact, including its linked workbook.

    python-pptx cannot expose this plot's categories or safely replace its
    series. Check the original XML and all direct parts without following
    external links. Do not treat this preservation check as an edit.
    """
    chart = shape.chart
    if not chart._chartSpace.xpath(".//c:plotArea/c:bar3DChart"):
        return None
    part = chart.part
    related = {}
    for rel in part.rels.values():
        related[rel.rId] = (
            rel.reltype,
            rel.target_ref,
            None
            if rel.is_external
            else hashlib.sha256(rel.target_part.blob).hexdigest(),
        )
    return {
        "preserved_plot": "bar3DChart",
        "xml": hashlib.sha256(part.blob).hexdigest(),
        "related": related,
    }


def signature(shape):
    from skill_native import details

    if shape.has_text_frame and (formula := details(shape)):
        return {"math": formula}
    if shape.shape_type == Shape.LINE:
        ends = [
            next(
                (
                    node.get("type", "none")
                    for node in shape._element.xpath("./p:spPr/a:ln/a:" + tag)
                ),
                "none",
            )
            for tag in ("headEnd", "tailEnd")
        ]
        return {"line_ends": ends, "width_emu": int(shape.line.width or 0)}
    if shape.shape_type == Shape.PICTURE:
        return {"image": hashlib.sha256(shape.image.blob).hexdigest()}
    if shape.has_chart:
        if preserved := preserve_chart(shape):
            return preserved
        ch = shape.chart
        return {
            "categories": [v.label for v in ch.plots[0].categories],
            "series": [{"name": s.name, "values": list(s.values)} for s in ch.series],
        }
    if shape.has_table:
        return {"cells": [[c.text for c in row.cells] for row in shape.table.rows]}
    return {"text": shape.text if shape.has_text_frame else ""}


def replace_picture(shape, data):
    _, rid = shape.part.get_or_add_image_part(io.BytesIO(data))
    blip = shape._element.xpath("./p:blipFill/a:blip")[0]
    old = blip.get(qn("r:embed"))
    blip.set(qn("r:embed"), rid)
    # A shared picture relationship may still serve another view.
    if old != rid and not any(
        s.get(qn("r:embed")) == old for s in shape.part._element.iter()
    ):
        shape.part.drop_rel(old)


def chart_change(shape):
    before = signature(shape)
    target = copy.deepcopy(before)
    data = CategoryChartData()
    data.categories = target["categories"]
    first = target["series"][0]["values"]
    index = next((i for i, v in enumerate(first) if isinstance(v, (int, float))), None)
    if index is None:
        raise ValueError("图表首系列没有可试改的数值")
    first[index] = round(first[index] * 0.75 if first[index] else 1, 6)
    for s in target["series"]:
        data.add_series(s["name"], s["values"])
    shape.chart.replace_data(data)
    return target


def update_first_text(frame):
    runs = [r for p in frame.paragraphs for r in p.runs if r.text]
    if not runs:
        raise ValueError("文本框无文字")
    run = max(runs, key=lambda r: len(r.text))
    before = run.text
    # Keep the run formatting and shorten the line to expose baked-in letters.
    run.text = (
        before[: max(1, len(before) // 2)]
        if len(before) > 1
        else ("2" if before == "1" else "1")
    )
    if run.text == before:
        raise ValueError("试改没有改变文字")


def perform(prs, replacement=None, *, only=None):
    from skill_objects import edited_shape, shape_movers

    receipts = []
    from skill_picture_checks import choose, classify, large, options, readability

    config = options(prs, replacement)
    pool = {}
    for n, page in enumerate(prs.slides, 1):
        for pic in shapes(page.shapes):
            if pic.shape_type != Shape.PICTURE or large(pic, prs):
                continue
            if (
                classify(pic, prs, True, config["overrides"].get((n, pic.shape_id)))[0]
                == "replace"
            ):
                data = pic.image.blob
                pool.setdefault(hashlib.sha256(data).hexdigest(), data)
                if len(pool) == 2:
                    break
        if len(pool) == 2:
            break
    for i, slide in enumerate(prs.slides, 1):
        rows = []
        flat = list(shapes(slide.shapes))
        texts = [s for s in flat if s.has_text_frame and s.text.strip()]
        photos, coverage = [], {}
        for pic in flat:
            if pic.shape_type != Shape.PICTURE:
                continue
            role, reason = classify(
                pic, prs, bool(texts), config["overrides"].get((i, pic.shape_id))
            )
            info = {"object": identity(pic), "role": role, "full": large(pic, prs)}
            coverage[pic.shape_id] = info
            if role == "replace":
                photos.append(pic)
            else:
                info["reason"] = reason
        tables = [s for s in flat if s.has_table]
        charts, untested = [], []
        for obj in flat:
            if not obj.has_chart:
                continue
            if preserve_chart(obj):
                untested.append(
                    {
                        "object": identity(obj),
                        "plot": "bar3DChart",
                        "verified": False,
                        "reason": "三维柱形图仅核对保留情况，未试改图表数据。",
                    }
                )
            else:
                charts.append(obj)
        todo = []
        native_copy = bool(texts) and {key(s) for s in texts} == {
            f"copy{n + 1}" for n in range(len(texts))
        }
        for_paragraph = [s for s in texts if key(s).startswith("para_")]
        if for_paragraph and not native_copy:
            todo.extend((s, "text") for s in for_paragraph)
            others_text = [s for s in texts if s not in for_paragraph]
            if others_text:
                todo.append(
                    (max(others_text, key=lambda s: s.width * s.height), "text")
                )
        elif native_copy:
            # Native generated pages have separate paragraphs rather than one box per OCR line.
            # Change a run in each, retaining the paragraph breaks, numeric runs and WordArt.
            todo.extend((s, "text") for s in texts)
        elif texts:
            todo.append((max(texts, key=lambda s: s.width * s.height), "text"))
        from skill_native import details, edit_equation

        selected = {s.shape_id for s, kind in todo if kind == "text"}
        todo.extend(
            (s, "text")
            for s in texts
            if s.shape_id not in selected
            and s._element.xpath(
                './/a:defRPr/a:latin[starts-with(@typeface,"SMBrush ")]'
            )
        )
        todo.extend((s, "formula") for s in flat if s.has_text_frame and details(s))
        todo.extend((s, "picture") for s in photos)
        todo.extend((s, "table") for s in tables)
        todo.extend((s, "chart") for s in charts)
        todo.extend((s, "move_shape") for s in shape_movers(slide.shapes, prs))
        for obj, kind in todo:
            if only is not None and (i, *identity(obj)) not in only:
                continue
            before = signature(obj)
            bounds = rectangle(obj, prs)
            target = None
            if kind == "text":
                update_first_text(obj.text_frame)
            elif kind == "formula":
                edit_equation(obj)
            elif kind == "picture":
                full = large(obj, prs)
                alternate = choose(obj, before["image"], i, config, pool, full)
                info = coverage[obj.shape_id]
                if full:
                    info["original_readability"] = readability(slide, prs, obj)
                    info["test_image"] = (
                        "provided"
                        if (i, key(obj)) in config["pictures"] or config["default"]
                        else "neutral"
                    )
                else:
                    shift = max(1, min(obj.width // 3, prs.slide_width // 10))
                    if native_copy:
                        shift = max(1, min(shift, prs.slide_width // 135))
                    if obj.left + obj.width + shift <= prs.slide_width:
                        obj.left += shift
                    elif obj.left >= shift:
                        obj.left -= shift
                replace_picture(obj, alternate)
                kind = (
                    "replace"
                    if full or bounds == rectangle(obj, prs)
                    else "replace_move"
                )
                if full:
                    info["readability"] = readability(slide, prs, obj)
            elif kind == "move_shape":
                edited_shape(obj, prs)
            elif kind == "table":
                numeric = [
                    c
                    for r in obj.table.rows
                    for c in r.cells
                    if c.text.strip() and not c.is_spanned
                ]
                if not numeric:
                    raise ValueError("表格无文字")
                cell = next((c for c in numeric if c.text.isdecimal()), numeric[-1])
                if cell.text.isdecimal():
                    cell.text = str(int(cell.text) + 1)
                else:
                    update_first_text(cell.text_frame)
            elif kind == "chart":
                target = chart_change(obj)
            expected = target or signature(obj)
            end = rectangle(obj, prs)
            if before == expected and end == bounds:
                raise ValueError("试改无变化")
            rows.append(
                {
                    "object": identity(obj),
                    "action": kind,
                    "before": before,
                    "after": expected,
                    "from": bounds,
                    "to": end,
                    **line_marks(obj, prs),
                }
            )
        receipts.append(
            {
                "page": i,
                "edits": rows,
                "pictures": list(coverage.values()),
                **({"untested_charts": untested} if untested else {}),
            }
        )
    return receipts


def line_marks(shape, prs):
    """Connector boxes omit the two arrowheads. Keep the extra footprint local to each tip."""
    if shape.shape_type != Shape.LINE:
        return {}
    marks = []
    for tag, x, y in (
        ("headEnd", shape.begin_x, shape.begin_y),
        ("tailEnd", shape.end_x, shape.end_y),
    ):
        nodes = shape._element.xpath("./p:spPr/a:ln/a:" + tag)
        if not nodes or nodes[0].get("type", "none") == "none":
            continue
        sizes = {"sm": 2, "med": 3, "lg": 5}
        width = max(sizes.get(nodes[0].get(k), 3) for k in ("w", "len"))
        # WPS draws large arrowheads at least 10 pt long even on fine shafts.
        stroke = max(int(shape.line.width or 12700), 2 * 12700)
        marks.append(
            [
                (x - shape.left) / prs.slide_width,
                (y - shape.top) / prs.slide_height,
                width * stroke / prs.slide_width,
            ]
        )
    return {"line_marks": marks} if marks else {}


def read_frame(directory, index):
    with Image.open(Path(directory) / f"{index:03}.png") as im:
        return np.asarray(im.convert("RGB"))
