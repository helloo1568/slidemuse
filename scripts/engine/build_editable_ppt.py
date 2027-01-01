#!/usr/bin/env python3
"""Compile an agent-authored scene JSON into named, editable PowerPoint objects."""

from __future__ import annotations

import io
import itertools
import os
import tempfile
from pathlib import Path

from chart_style import CHART_TYPES, apply_style
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt
from scene import SHAPE_TYPES, asset_path, load_scene
from speaker_notes import check_notes, scene_notes
from table_layout import grid_lengths, merge_owners
from text_layout import inspect_deck, risk_warning


def rgb(value):
    return RGBColor.from_string(value.lstrip("#"))


def east_asian_font(font, name):
    font.name = name
    for child in list(font._rPr):
        if child.tag.endswith("}ea"):
            font._rPr.remove(child)
    ea = OxmlElement("a:ea")
    ea.set("typeface", name)
    font._rPr.append(ea)


def styled_line(paragraph, line, offset, e):
    """Split at source character boundaries while retaining one native editable paragraph."""
    cuts = {0, len(line)}
    spans = [
        span
        for span in e.get("spans", ())
        if span["start"] < offset + len(line) and span["end"] > offset
    ]
    for span in spans:
        cuts.update(
            (max(0, span["start"] - offset), min(len(line), span["end"] - offset))
        )
    points = sorted(cuts)
    for a, b in itertools.pairwise(points):
        span = next((s for s in spans if s["start"] <= offset + a < s["end"]), {})
        run = paragraph.add_run()
        run.text = line[a:b]
        font = run.font
        if "font" in span:
            east_asian_font(font, span["font"])
        if "font_size" in span:
            font.size = Pt(span["font_size"])
        for key in ("bold", "italic"):
            if key in span:
                setattr(font, key, span[key])
        if "color" in span:
            font.color.rgb = rgb(span["color"])
        elif gradient := e.get("text_gradient"):
            font.fill.gradient()
            font.fill.gradient_angle = gradient.get("angle", 0)
            for stop, key in zip(font.fill.gradient_stops, ("start", "end")):
                stop.color.rgb = rgb(gradient[key])
        if "tracking_pt" in span or "tracking_pt" in e:
            spacing = span.get("tracking_pt", e.get("tracking_pt", 0))
            font._rPr.set("spc", str(round(spacing * 100)))
        if outline := e.get("text_outline"):
            stroke = OxmlElement("a:ln")
            stroke.set("w", str(Pt(outline["width_pt"])))
            fill = OxmlElement("a:solidFill")
            color = OxmlElement("a:srgbClr")
            stroke_color = outline["color"]
            if e.get("source") in (
                "pro-ocr-line",
                "pro-paragraph",
            ) and stroke_color == e.get("color"):
                stroke_color = span.get("color", stroke_color)
            color.set("val", stroke_color[1:])
            fill.append(color)
            stroke.append(fill)
            font._rPr.insert(0, stroke)
        if shadow := e.get("text_shadow"):
            effects = OxmlElement("a:effectLst")
            outer = OxmlElement("a:outerShdw")
            outer.set("blurRad", str(Pt(shadow["blur_pt"])))
            outer.set("dist", str(Pt(shadow["distance_pt"])))
            outer.set("dir", "5400000")
            outer.set("rotWithShape", "0")
            ink = OxmlElement("a:srgbClr")
            ink.set("val", shadow.get("color", "#000000")[1:])
            opacity = OxmlElement("a:alpha")
            opacity.set("val", str(round(shadow["opacity"] * 100000)))
            ink.append(opacity)
            outer.append(ink)
            effects.append(outer)
            font._rPr.insert_element_before(
                effects,
                "a:highlight",
                "a:uLnTx",
                "a:latin",
                "a:ea",
                "a:cs",
                "a:sym",
                "a:hlinkClick",
                "a:extLst",
            )


def word_art(frame, e):
    body = frame._txBody.bodyPr
    if "text_arc" in e or "text_warp" in e:
        preset = e.get("text_warp") or ("arch" + e["text_arc"].title() + "Pour")
        warp = OxmlElement("a:prstTxWarp")
        warp.set("prst", "text" + preset[0].upper() + preset[1:])
        guides = OxmlElement("a:avLst")
        if "wave_adjust" in e:
            guide = OxmlElement("a:gd")
            guide.set("name", "adj1")
            guide.set("fmla", f"val {e['wave_adjust']}")
            guides.append(guide)
            phase = OxmlElement("a:gd")
            phase.set("name", "adj2")
            phase.set("fmla", "val 0")
            guides.append(phase)
        warp.append(guides)
        body.insert(0, warp)
    if depth := e.get("text_depth"):
        scene = OxmlElement("a:scene3d")
        camera = OxmlElement("a:camera")
        camera.set("prst", "oblique" + depth["direction"])
        scene.append(camera)
        light = OxmlElement("a:lightRig")
        light.set("rig", "threePt")
        light.set("dir", "t")
        scene.append(light)
        body.append(scene)
        solid = OxmlElement("a:sp3d")
        solid.set("extrusionH", str(Pt(depth["depth_pt"])))
        solid.set("prstMaterial", "flat")
        if style := depth.get("bevel"):
            size = str(Pt(depth.get("bevel_pt", 3)))
            for tag in ("a:bevelT", "a:bevelB"):
                bevel = OxmlElement(tag)
                bevel.set("prst", style)
                bevel.set("w", size)
                bevel.set("h", size)
                solid.append(bevel)
        side = OxmlElement("a:extrusionClr")
        color = OxmlElement("a:srgbClr")
        color.set("val", depth["color"][1:])
        side.append(color)
        solid.append(side)
        body.append(solid)


def text_frame(frame, text, e):
    frame.clear()
    frame.word_wrap = e.get("source") != "pro-ocr-line"
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = {
        "top": MSO_ANCHOR.TOP,
        "middle": MSO_ANCHOR.MIDDLE,
        "bottom": MSO_ANCHOR.BOTTOM,
    }[e.get("valign", "top")]
    for attr in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, attr, Pt(e.get("margin", 0)))
    if "text_arc" in e or "text_depth" in e or "text_warp" in e:
        word_art(frame, e)
    rich = any(
        k in e
        for k in (
            "spans",
            "text_outline",
            "text_gradient",
            "text_shadow",
            "tracking_pt",
        )
    )
    offset = 0
    for i, line in enumerate(text.split("\n")):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        if rich or e.get("soft_breaks"):
            left = 0
            for point in e.get("soft_breaks", ()):
                if offset < point < offset + len(line):
                    right = point - offset
                    styled_line(p, line[left:right], offset + left, e)
                    p.add_line_break()
                    left = right
            styled_line(p, line[left:], offset + left, e)
        else:
            p.text = line
        offset += len(line) + 1
        p.alignment = {
            "left": PP_ALIGN.LEFT,
            "center": PP_ALIGN.CENTER,
            "right": PP_ALIGN.RIGHT,
        }[e.get("align", "left")]
        p.space_before = p.space_after = Pt(0)
        p.line_spacing = e.get("line_spacing", 1.1)
        font = p.font
        east_asian_font(font, e.get("font", "Arial"))
        font.size = Pt(e.get("font_size", 20))
        font.bold, font.italic = e.get("bold", False), e.get("italic", False)
        font.color.rgb = rgb(e.get("color", "#172B4D"))


def fill_and_line(shape, e):
    fill = e.get("fill")
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb(fill)
    else:
        shape.fill.background()
    if e.get("line"):
        shape.line.color.rgb = rgb(e["line"])
        shape.line.width = Pt(e.get("line_width", 1))
    else:
        shape.line.fill.background()


def add_picture(shapes, e, base, box):
    path = asset_path(base, e["path"])
    with Image.open(path) as original:
        if (
            e.get("fit") == "stretch"
            and original.format == "PNG"
            and original.mode in {"RGB", "RGBA"}
            and not original.info
            and not getattr(original, "is_animated", False)
        ):
            iw, ih = original.size
            data = io.BytesIO(path.read_bytes())
        else:
            im = ImageOps.exif_transpose(original).convert("RGBA")
            iw, ih = im.size
            data = io.BytesIO()
            im.save(data, format="PNG")
    data.seek(0)
    x, y, w, h = box
    image_ratio, box_ratio = iw / ih, w / h
    fit = e.get("fit", "contain")
    if fit == "contain":
        scale = min(w / iw, h / ih)
        nw, nh = round(iw * scale), round(ih * scale)
        x, y = x + (w - nw) // 2, y + (h - nh) // 2
        w, h = nw, nh
    picture = shapes.add_picture(data, x, y, w, h)
    if fit == "cover":
        if image_ratio > box_ratio:
            picture.crop_left = picture.crop_right = (1 - box_ratio / image_ratio) / 2
        else:
            picture.crop_top = picture.crop_bottom = (1 - image_ratio / box_ratio) / 2
    return picture


def add_element(shapes, e, base, sx, sy):
    kind = e["type"]
    box = (
        tuple(
            round(e[k] * scale)
            for k, scale in zip(("x", "y", "w", "h"), (sx, sy, sx, sy))
        )
        if kind not in ("group", "line")
        else None
    )
    if kind == "group":
        shape = shapes.add_group_shape()
        for child in e["children"]:
            add_element(shape.shapes, child, base, sx, sy)
    elif kind == "text":
        shape = shapes.add_textbox(*box)
        text_frame(shape.text_frame, e["text"], e)
        if e.get("vertical") or e.get("formula"):
            from skill_native import apply_text

            apply_text(shape, e)
        if stroke := e.get("brush_stroke"):
            x, y, w, h = box
            points = [(round(u * w), round(v * h)) for u, v in stroke["points"]]
            path = shapes.build_freeform(*points[0])
            path.add_line_segments(points[1:], close=True)
            ink = path.convert_to_shape(x, y)
            ink.name = e["id"] + " | brush stroke"
            fill_and_line(ink, {"fill": stroke["color"]})
            ink._element.spPr.append(OxmlElement("a:effectLst"))
    elif kind == "shape":
        shape = shapes.add_shape(SHAPE_TYPES[e["shape"]], *box)
        fill_and_line(shape, e)
        if "corner_radius" in e:
            shape.adjustments[0] = e["corner_radius"]
    elif kind == "image":
        shape = add_picture(shapes, e, base, box)
    elif kind == "line":
        shape = shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT,
            round(e["x1"] * sx),
            round(e["y1"] * sy),
            round(e["x2"] * sx),
            round(e["y2"] * sy),
        )
        shape.line.color.rgb = rgb(e.get("color", "#172B4D"))
        shape.line.width = Pt(e.get("line_width", 1.5))
        arrow = e.get("arrow", "none")
        for tag in (
            ["a:tailEnd"]
            if arrow == "end"
            else ["a:headEnd", "a:tailEnd"]
            if arrow == "both"
            else []
        ):
            node = OxmlElement(tag)
            node.set("type", "triangle")
            shape._element.spPr.get_or_add_ln().append(node)
        if "ends" in e:
            from skill_native import apply_ends

            apply_ends(shape, e["ends"], e.get("end_sizes"))
    elif kind == "table":
        rows = e["rows"]
        shape = shapes.add_table(len(rows), len(rows[0]), *box)
        table = shape.table
        table.first_row = e.get("header", True)
        table.horz_banding = False
        widths, heights = grid_lengths(e, box[2], box[3])
        for col, width in zip(table.columns, widths):
            col.width = width
        for row, height in zip(table.rows, heights):
            row.height = height
        covered = merge_owners(e)
        spans = {
            (span["row"], span["col"]): span["row_span"] for span in e.get("merges", [])
        }
        for span in e.get("merges", []):
            r, c = span["row"], span["col"]
            table.cell(r, c).merge(
                table.cell(r + span["row_span"] - 1, c + span["col_span"] - 1)
            )
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if (r, c) in covered:
                    continue
                cell = table.cell(r, c)
                header = r == 0 and e.get("header", True)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(
                    e.get("header_fill", "#172B4D")
                    if header
                    else e.get("fill", "#FFFFFF")
                )
                style = {
                    **e,
                    "color": e.get("header_color", "#FFFFFF")
                    if header
                    else e.get("color", "#172B4D"),
                    "bold": header or e.get("bold", False),
                    "margin": e.get("margin", 5),
                }
                # Table text uses tcPr cell properties in Office; bodyPr alone
                # does not apply the text-box margins/vertical anchor to a cell.
                cell.vertical_anchor = {
                    "top": MSO_ANCHOR.TOP,
                    "middle": MSO_ANCHOR.MIDDLE,
                    "bottom": MSO_ANCHOR.BOTTOM,
                }[style.get("valign", "top")]
                # Vertical padding is a preference, not a reason for Office to
                # silently enlarge a constrained row and overlap adjacent objects.
                # Reserve breathing room for the font without changing horizontal padding.
                span_height = sum(heights[r : r + spans.get((r, c), 1)])
                line_floor = Pt(
                    style.get("font_size", 20)
                    * max(1.30, style.get("line_spacing", 1.1) + 0.20)
                    * (value.count("\n") + 1)
                )
                pad_y = min(
                    Pt(style["margin"]), max(0, (span_height - line_floor) // 2)
                )
                cell.margin_left = cell.margin_right = Pt(style["margin"])
                cell.margin_top = cell.margin_bottom = pad_y
                text_frame(cell.text_frame, value, style)
                cell.text_frame.margin_top = cell.text_frame.margin_bottom = pad_y
    elif kind == "chart":
        number_format = e.get("number_format", "General")
        data = CategoryChartData()
        data.categories = e["categories"]
        for series in e["series"]:
            data.add_series(
                series["name"], series["values"], number_format=number_format
            )
        shape = shapes.add_chart(CHART_TYPES[e["chart_type"]], *box, data)
        chart = shape.chart
        chart.has_title = False
        chart.has_legend = e.get("legend", len(e["series"]) > 1)
        east_asian_font(chart.font, e.get("font", "Arial"))
        chart.font.size = Pt(e.get("font_size", 14))
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
            east_asian_font(chart.legend.font, e.get("font", "Arial"))
            chart.legend.font.size = Pt(e.get("font_size", 14))
        plot = chart.plots[0]
        plot.has_data_labels = e.get("data_labels", False)
        if plot.has_data_labels:
            plot.data_labels.position = (
                XL_LABEL_POSITION.BEST_FIT
                if e["chart_type"] in ("pie", "doughnut")
                else XL_LABEL_POSITION.OUTSIDE_END
                if e["chart_type"] in ("bar", "column")
                else XL_LABEL_POSITION.ABOVE
            )
            plot.data_labels.number_format = number_format
            plot.data_labels.number_format_is_linked = False
            east_asian_font(plot.data_labels.font, e.get("font", "Arial"))
            if "data_label_color" in e:
                plot.data_labels.font.color.rgb = rgb(e["data_label_color"])
        if e["chart_type"] not in ("pie", "doughnut"):
            for axis in (chart.category_axis, chart.value_axis):
                east_asian_font(axis.tick_labels.font, e.get("font", "Arial"))
                if "tick_label_color" in e:
                    axis.tick_labels.font.color.rgb = rgb(e["tick_label_color"])
            if "value_axis_min" in e:
                chart.value_axis.minimum_scale = e["value_axis_min"]
            if "value_axis_max" in e:
                chart.value_axis.maximum_scale = e["value_axis_max"]
            if "major_gridlines" in e or "major_gridline_color" in e:
                chart.value_axis.has_major_gridlines = e.get("major_gridlines", True)
            if "major_gridline_color" in e:
                chart.value_axis.major_gridlines.format.line.color.rgb = rgb(
                    e["major_gridline_color"]
                )
        for series, spec in zip(chart.series, e["series"]):
            if spec.get("color"):
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = rgb(spec["color"])
                series.format.line.color.rgb = rgb(spec["color"])
        apply_style(chart, e)
    else:
        raise ValueError(f"Unsupported element type: {kind}")
    shape.name = f"{e['id']} | {e.get('name', kind)}"
    if kind in ("shape", "line"):
        # Override the default Office theme's effectRef (otherwise shapes gain shadows).
        shape._element.spPr.append(OxmlElement("a:effectLst"))
    if "rotation" in e:
        shape.rotation = e["rotation"]
    return shape


def build_deck(
    scene_path: Path,
    output: Path,
    page_spec_path: Path | None = None,
    *,
    temporary=False,
) -> dict:
    scene_path, output = scene_path.resolve(), output.resolve()
    if output.suffix.lower() != ".pptx":
        raise ValueError("Output must have .pptx extension")
    scene, warnings = load_scene(scene_path)
    import skill_font_embed

    font_plan = skill_font_embed.prepare(scene)
    if page_spec_path:
        raise ValueError("使用本技能的 build 命令。")
    canvas = scene["canvas"]
    prs = Presentation()
    prs.slide_width = Inches(canvas.get("width_inches", 13.333333))
    prs.slide_height = round(prs.slide_width * canvas["height"] / canvas["width"])
    prs.core_properties.title = scene.get("title", output.stem)
    sx, sy = prs.slide_width / canvas["width"], prs.slide_height / canvas["height"]
    for spec in scene["slides"]:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = rgb(spec.get("background", "#FFFFFF"))
        for e in spec["elements"]:
            add_element(slide.shapes, e, scene_path.parent, sx, sy)
        if notes := scene_notes(spec):
            slide.notes_slide.notes_text_frame.text = notes
    output.parent.mkdir(parents=True, exist_ok=True)
    # Save/reopen before replacing an existing deck; failed builds leave it intact.
    fd, tmp = tempfile.mkstemp(suffix=".pptx", dir=output.parent)
    os.close(fd)
    try:
        from skill_brush import embed

        embed(prs, scene)
        skill_font_embed.embed(prs, font_plan)
        if temporary:
            from skill_export import save_trial

            save_trial(prs, tmp)
        else:
            prs.save(tmp)
        verified = Presentation(tmp)
        font_report = skill_font_embed.audit(verified, font_plan)
        from skill_brush import audit as brush_audit

        brush_audit(verified, scene)
        if len(verified.slides) != len(scene["slides"]):
            raise RuntimeError("Slide count changed during export")
        if errors := check_notes(verified, scene["slides"], scene=True):
            raise ValueError("; ".join(errors))
        os.replace(tmp, output)
    finally:
        Path(tmp).unlink(missing_ok=True)
    text_layout = inspect_deck(verified, [s["id"] for s in scene["slides"]])
    warnings.extend(
        risk_warning(item) for item in text_layout if item["status"] == "risk"
    )
    return {
        "output": str(output),
        "fonts": font_report,
        "slides": len(prs.slides),
        "warnings": warnings,
        "text_layout": text_layout,
        "visual_review": "required: render and inspect in a presentation renderer",
    }
