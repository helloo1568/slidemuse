"""Scene drawing primitives shared by the Page Spec and local builders."""

from __future__ import annotations

from chart_style import CHART_TYPES, apply_style
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.text import MSO_ANCHOR
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt
from speaker_notes import scene_notes
from table_layout import grid_lengths, merge_owners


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


def add_table(shapes, e, box, text_frame):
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
    spans = {(span["row"], span["col"]): span["row_span"] for span in e.get("merges", [])}
    for span in e.get("merges", []):
        r, c = span["row"], span["col"]
        table.cell(r, c).merge(table.cell(r + span["row_span"] - 1, c + span["col_span"] - 1))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if (r, c) in covered:
                continue
            cell = table.cell(r, c)
            header = r == 0 and e.get("header", True)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(
                e.get("header_fill", "#172B4D") if header else e.get("fill", "#FFFFFF")
            )
            style = {
                **e,
                "color": e.get("header_color", "#FFFFFF") if header else e.get("color", "#172B4D"),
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
            pad_y = min(Pt(style["margin"]), max(0, (span_height - line_floor) // 2))
            cell.margin_left = cell.margin_right = Pt(style["margin"])
            cell.margin_top = cell.margin_bottom = pad_y
            text_frame(cell.text_frame, value, style)
            cell.text_frame.margin_top = cell.text_frame.margin_bottom = pad_y
    return shape


def add_chart(shapes, e, box):
    number_format = e.get("number_format", "General")
    data = CategoryChartData()
    data.categories = e["categories"]
    for series in e["series"]:
        data.add_series(series["name"], series["values"], number_format=number_format)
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
            chart.value_axis.major_gridlines.format.line.color.rgb = rgb(e["major_gridline_color"])
    for series, spec in zip(chart.series, e["series"]):
        if spec.get("color"):
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = rgb(spec["color"])
            series.format.line.color.rgb = rgb(spec["color"])
    apply_style(chart, e)
    return shape


def create_presentation(scene, base, title, add_element):
    canvas = scene["canvas"]
    prs = Presentation()
    prs.slide_width = Inches(canvas.get("width_inches", 13.333333))
    prs.slide_height = round(prs.slide_width * canvas["height"] / canvas["width"])
    prs.core_properties.title = scene.get("title", title)
    sx, sy = prs.slide_width / canvas["width"], prs.slide_height / canvas["height"]
    for spec in scene["slides"]:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = rgb(spec.get("background", "#FFFFFF"))
        for e in spec["elements"]:
            add_element(slide.shapes, e, base, sx, sy)
        if notes := scene_notes(spec):
            slide.notes_slide.notes_text_frame.text = notes
    return prs
