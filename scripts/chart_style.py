"""Shared, round-trip verifiable native chart appearance settings."""

from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XL_TICK_LABEL_POSITION,
    XL_TICK_MARK,
)
from pptx.enum.dml import MSO_FILL
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

NS = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
CHART_TYPES = {
    "bar": XL_CHART_TYPE.BAR_CLUSTERED,
    "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "line": XL_CHART_TYPE.LINE,
    "pie": XL_CHART_TYPE.PIE,
    "doughnut": XL_CHART_TYPE.DOUGHNUT,
}
LABEL_POSITIONS = {
    "outside_end": XL_LABEL_POSITION.OUTSIDE_END,
    "inside_end": XL_LABEL_POSITION.INSIDE_END,
    "center": XL_LABEL_POSITION.CENTER,
    "above": XL_LABEL_POSITION.ABOVE,
    "below": XL_LABEL_POSITION.BELOW,
    "best_fit": XL_LABEL_POSITION.BEST_FIT,
}


LEGEND_POSITIONS = {
    "top": XL_LEGEND_POSITION.TOP,
    "bottom": XL_LEGEND_POSITION.BOTTOM,
    "left": XL_LEGEND_POSITION.LEFT,
    "right": XL_LEGEND_POSITION.RIGHT,
}


def legend_color(spec):
    return spec.get("legend_color", spec.get("tick_label_color"))


def set_value(parent, tag, value):
    node = parent.find(NS + tag)
    if node is None:
        node = OxmlElement("c:" + tag)
        if tag == "invertIfNegative" and parent.tag == NS + "dPt":
            parent.insert(1, node)  # dPt order: idx, invertIfNegative, ..., spPr
        else:
            parent.append(node)
    node.set("val", str(value))


def xml_value(parent, tag):
    node = parent.find(NS + tag)
    return node.get("val") if node is not None else None


def apply_style(chart, spec):
    if chart.has_legend:
        if "legend_position" in spec:
            chart.legend.position = LEGEND_POSITIONS[spec["legend_position"]]
        if color := legend_color(spec):
            chart.legend.font.color.rgb = RGBColor.from_string(color[1:])
    plot = chart.plots[0]
    if spec.get("data_labels"):
        if "data_label_position" in spec:
            plot.data_labels.position = LABEL_POSITIONS[spec["data_label_position"]]
        if "data_label_font_size" in spec:
            plot.data_labels.font.size = Pt(spec["data_label_font_size"])
        if "data_label_bold" in spec:
            plot.data_labels.font.bold = spec["data_label_bold"]
    if spec["chart_type"] not in ("pie", "doughnut"):
        if "value_axis_major_unit" in spec:
            chart.value_axis.major_unit = spec["value_axis_major_unit"]
        for name, axis in (("category", chart.category_axis), ("value", chart.value_axis)):
            if name + "_axis_visible" in spec:
                visible = spec[name + "_axis_visible"]
                axis.visible = visible
                axis.tick_label_position = (
                    XL_TICK_LABEL_POSITION.NEXT_TO_AXIS if visible else XL_TICK_LABEL_POSITION.NONE
                )
        if "category_reverse_order" in spec:
            chart.category_axis.reverse_order = spec["category_reverse_order"]
        if spec.get("category_axis_labels_only"):
            axis = chart.category_axis
            axis.visible = True
            axis.format.line.fill.background()
            axis.major_tick_mark = axis.minor_tick_mark = XL_TICK_MARK.NONE
        if "category_label_offset" in spec:
            chart.category_axis.tick_labels.offset = spec["category_label_offset"]
    if "gap_width" in spec:
        plot.gap_width = spec["gap_width"]
    for series, item in zip(chart.series, spec["series"]):
        if "invert_if_negative" in item:
            series.invert_if_negative = item["invert_if_negative"]
        for index, point in enumerate(series.points):
            if "point_colors" in item:
                point.format.fill.solid()
                point.format.fill.fore_color.rgb = RGBColor.from_string(item["point_colors"][index][1:])
                point.format.line.fill.background()
            if "invert_if_negative" in item:
                # point._element is the series node; point.format._element is dPt.
                set_value(point.format._element, "invertIfNegative", int(item["invert_if_negative"]))
    for key, tag in (("hole_size", "holeSize"), ("first_slice_angle", "firstSliceAng")):
        if key in spec:
            set_value(plot._element, tag, spec[key])
    if "plot_layout" in spec:
        area = chart._chartSpace.find(".//" + NS + "plotArea")
        layout = area.find(NS + "layout")
        if layout is None:
            layout = OxmlElement("c:layout")
            area.insert(0, layout)
        old = layout.find(NS + "manualLayout")
        if old is not None:
            layout.remove(old)
        manual = OxmlElement("c:manualLayout")
        for tag, value in (
            ("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"),
            ("wMode", "factor"), ("hMode", "factor"),
            *((key, spec["plot_layout"][key]) for key in ("x", "y", "w", "h")),
        ):
            set_value(manual, tag, value)
        layout.append(manual)


def _check_font(errors, label, font, spec, *, check_size=False):
    expected = spec.get("font", "Arial")
    if font.name != expected or font._rPr.xpath("./a:ea/@typeface") != [expected]:
        errors.append(f"{label} font")
    # Office stores font sizes in hundredths of a point.
    if check_size and (font.size is None or font.size.centipoints != Pt(spec.get("font_size", 14)).centipoints):
        errors.append(f"{label} font size")


def style_errors(chart, spec):
    """Read exported objects independently; never reapply styles while auditing."""
    errors = []
    _check_font(errors, "chart", chart.font, spec, check_size=True)
    expects_legend = spec.get("legend", len(spec["series"]) > 1)
    if chart.has_legend != expects_legend:
        errors.append("legend visibility")
    if chart.has_legend and expects_legend:
        _check_font(errors, "legend", chart.legend.font, spec, check_size=True)
        if "legend_position" in spec and chart.legend.position != LEGEND_POSITIONS[spec["legend_position"]]:
            errors.append("legend position")
        if expected := legend_color(spec):
            try:
                actual = "#" + str(chart.legend.font.color.rgb)
            except (AttributeError, ValueError):
                actual = None
            if actual != expected.upper():
                errors.append("legend color")
    plot = chart.plots[0]
    if plot.has_data_labels != spec.get("data_labels", False):
        errors.append("data label visibility")
    elif plot.has_data_labels:
        _check_font(errors, "data label", plot.data_labels.font, spec)
        if (plot.data_labels.number_format != spec.get("number_format", "General")
                or plot.data_labels.number_format_is_linked):
            errors.append("data label number format")
        if "data_label_position" in spec and plot.data_labels.position != LABEL_POSITIONS[spec["data_label_position"]]:
            errors.append("data label position")
        if "data_label_font_size" in spec and (
            plot.data_labels.font.size is None
            or plot.data_labels.font.size.centipoints != Pt(spec["data_label_font_size"]).centipoints
        ):
            errors.append("data label font size")
        if "data_label_bold" in spec and plot.data_labels.font.bold != spec["data_label_bold"]:
            errors.append("data label bold")
    if spec["chart_type"] not in ("pie", "doughnut"):
        if "value_axis_major_unit" in spec and chart.value_axis.major_unit != spec["value_axis_major_unit"]:
            errors.append("value axis major unit")
        for name, axis in (("category", chart.category_axis), ("value", chart.value_axis)):
            _check_font(errors, f"{name} tick", axis.tick_labels.font, spec)
            key = name + "_axis_visible"
            if key in spec:
                position = XL_TICK_LABEL_POSITION.NEXT_TO_AXIS if spec[key] else XL_TICK_LABEL_POSITION.NONE
                if axis.visible != spec[key] or axis.tick_label_position != position:
                    errors.append(key)
        if "category_reverse_order" in spec and chart.category_axis.reverse_order != spec["category_reverse_order"]:
            errors.append("category reverse order")
        axis = chart.category_axis
        if spec.get("category_axis_labels_only") and (
            not axis.visible or axis.tick_label_position == XL_TICK_LABEL_POSITION.NONE
            or axis.format.line.fill.type != MSO_FILL.BACKGROUND
            or axis.major_tick_mark != XL_TICK_MARK.NONE or axis.minor_tick_mark != XL_TICK_MARK.NONE
        ):
            errors.append("category axis labels only")
        if "category_label_offset" in spec and axis.tick_labels.offset != spec["category_label_offset"]:
            errors.append("category label offset")
    if "gap_width" in spec and plot.gap_width != spec["gap_width"]:
        errors.append("gap width")
    for series, item in zip(chart.series, spec["series"]):
        if "invert_if_negative" in item and series.invert_if_negative != item["invert_if_negative"]:
            errors.append("series negative fill")
        if "point_colors" in item and len(series.points) != len(item["point_colors"]):
            errors.append("point color count")
            continue
        if "point_colors" not in item and "invert_if_negative" not in item:
            continue
        for index, point in enumerate(series.points):
            if "point_colors" in item:
                try:
                    color = "#" + str(point.format.fill.fore_color.rgb)
                except (AttributeError, ValueError):
                    color = None
                if color != item["point_colors"][index].upper():
                    errors.append(f"point {index} color")
            if "invert_if_negative" in item and xml_value(point.format._element, "invertIfNegative") != str(int(item["invert_if_negative"])):
                errors.append(f"point {index} negative fill")
    for key, tag in (("hole_size", "holeSize"), ("first_slice_angle", "firstSliceAng")):
        if key in spec and xml_value(plot._element, tag) != str(spec[key]):
            errors.append(key)
    if "plot_layout" in spec:
        manual = chart._chartSpace.find(".//" + NS + "manualLayout")
        expected = {"layoutTarget": "inner", "xMode": "edge", "yMode": "edge", "wMode": "factor", "hMode": "factor"}
        if manual is None or any(xml_value(manual, key) != value for key, value in expected.items()):
            errors.append("plot layout modes")
        elif any(xml_value(manual, key) is None or abs(float(xml_value(manual, key)) - value) > 1e-6
                 for key, value in spec["plot_layout"].items()):
            errors.append("plot layout coordinates")
    return errors
