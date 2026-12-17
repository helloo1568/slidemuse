"""Bridge positioned rebuild charts to SlideMuse's native chart writer."""

import sys
from decimal import Decimal, InvalidOperation
from io import BytesIO
from math import isclose, isfinite
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_TICK_LABEL_POSITION
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

ROOT = next(parent for parent in Path(__file__).resolve().parents if (parent / "slidemuse.py").is_file())
sys.path.insert(0, str(ROOT / "scripts"))
from build_editable_ppt import add_element
from chart_style import CHART_TYPES, style_errors

SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
# SpreadsheetML §18.8.30. Built-in numeric formats need no custom numFmt entry.
BUILTIN_NUMERIC_FORMATS = {
    "0": "General", "1": "0", "2": "0.00", "3": "#,##0", "4": "#,##0.00",
    "9": "0%", "10": "0.00%", "11": "0.00E+00", "12": "# ?/?", "13": "# ??/??",
}


def cell_text(cell):
    return str(cell.get("text", "") if isinstance(cell, dict) else cell)


def numeric(text, unit):
    text = cell_text(text).strip().replace(",", "").replace("，", "").replace("−", "-").replace("％", "%")
    if text.endswith("%"):
        if unit != "%":
            raise ValueError("percentage cell does not match the chart's unit")
        return Decimal(text[:-1]) / 100
    if unit == "%":
        raise ValueError("percentage charts require explicit percent signs in bound source cells")
    return Decimal(text)


def same_values(left, right):
    return len(left) == len(right) and all(isclose(a, b, rel_tol=1e-12, abs_tol=1e-12) for a, b in zip(left, right))


def normalize_charts(manifest, normalize_position):
    charts = manifest.get("charts", [])
    if not isinstance(charts, list):
        raise TypeError("charts must be an array")
    result = []
    ids = set()
    for chart in charts:
        ident = chart.get("id") if isinstance(chart, dict) else None
        if not isinstance(ident, str) or not ident.strip() or " | " in ident or ident in ids:
            raise ValueError("native charts require a unique non-empty id")
        ids.add(ident)
        for key in ("metric", "unit", "source_evidence"):
            if not isinstance(chart.get(key), str) or not chart[key].strip():
                raise ValueError(f"chart {ident} requires {key} from the visible source")
        if chart.get("chart_type") not in CHART_TYPES:
            raise ValueError(f"chart {ident} has an unsupported chart type")
        box = chart.get("box_px")
        if (not isinstance(box, list) or len(box) != 4
                or any(isinstance(n, bool) or not isinstance(n, (int, float)) or not isfinite(n) for n in box)
                or min(box[:2]) < 0 or min(box[2:]) <= 0
                or box[0] + box[2] > manifest["source"]["width_px"] + 0.01
                or box[1] + box[3] > manifest["source"]["height_px"] + 0.01):
            raise ValueError(f"chart {ident} requires a positive source-pixel box inside the page")
        categories, series = chart.get("categories"), chart.get("series")
        if not isinstance(categories, list) or not categories or any(not isinstance(v, str) or not v.strip() for v in categories):
            raise ValueError(f"chart {ident} requires visible category labels")
        if not isinstance(series, list) or not series:
            raise ValueError(f"chart {ident} requires a non-empty data series")
        for item in series:
            values = item.get("values") if isinstance(item, dict) else None
            if (not isinstance(values, list) or len(values) != len(categories)
                    or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) for v in values)
                    or not isinstance(item.get("name"), str) or not item["name"].strip()):
                raise ValueError(f"chart {ident} requires one finite number per category and a series name")
        if chart["chart_type"] in ("pie", "doughnut") and (len(series) != 1 or any(v < 0 for v in series[0]["values"])):
            raise ValueError(f"chart {ident} cannot plot negative values or multiple series as a pie")
        if chart["unit"] == "%" and "%" not in chart.get("number_format", ""):
            raise ValueError(f"chart {ident} requires a percentage number_format (store 15.4% as 0.154)")
        if "source_table" in chart:
            check_source_table(chart, manifest.get("tables", []))
        result.append(normalize_position(manifest, chart))
    return result


def check_source_table(chart, tables):
    binding = chart["source_table"]
    table = next((table for table in tables if table.get("id") == binding.get("id")), None) if isinstance(binding, dict) else None
    if table is None:
        raise ValueError(f"chart {chart['id']} references a missing source table")
    def index(value):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("table indices are zero-based nonnegative integers")
        return value
    try:
        label_column = index(binding["category_column"])
        columns = [index(column) for column in binding["value_columns"]]
        rows = table["cells"][index(binding.get("first_data_row", 1)):]
        if [cell_text(row[label_column]).strip() for row in rows] != chart["categories"] or len(columns) != len(chart["series"]):
            raise ValueError("source table labels/order or series count does not match")
        for column, series in zip(columns, chart["series"]):
            values = [float(numeric(row[column], chart["unit"])) for row in rows]
            if not same_values(values, series["values"]):
                raise ValueError("chart values differ from the selected metric column")
    except (IndexError, KeyError, TypeError, InvalidOperation, ValueError) as exc:
        raise ValueError(f"chart {chart['id']}: {exc}") from exc


def add_charts(filename, manifests):
    if not any(manifest.get("charts") for manifest in manifests):
        return
    deck = Presentation(filename)
    for slide, manifest in zip(deck.slides, manifests):
        order = sorted(float(item.get("z_index", default)) for key, default in (
            ("shapes", 100), ("images", 200), ("tables", 250), ("text_boxes", 300)
        ) for item in manifest.get(key, []))
        for chart in sorted(manifest.get("charts", []), key=lambda item: item.get("z_index", 275)):
            target = {**chart, "type": "chart", "name": chart["metric"],
                      **dict(zip(("x", "y", "w", "h"), (chart[key] for key in ("left", "top", "width", "height"))))}
            shape = add_element(slide.shapes, target, Path(filename).parent, 914400, 914400)
            if chart["chart_type"] not in ("pie", "doughnut"):
                axis = shape.chart.value_axis
                axis.tick_labels.number_format = chart.get("axis_number_format", chart.get("number_format", "General"))
                axis.tick_labels.number_format_is_linked = False
                if chart.get("category_axis_labels_low"):
                    shape.chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
                if "category_label_font_size" in chart:
                    shape.chart.category_axis.tick_labels.font.size = Pt(chart["category_label_font_size"])
            if chart.get("data_labels_by_point_color") and chart.get("data_labels"):
                for series, spec in zip(shape.chart.series, chart["series"]):
                    for point, color in zip(series.points, spec.get("point_colors", [])):
                        label = point.data_label
                        label.font.color.rgb = RGBColor.from_string(color.lstrip("#"))
                        if "data_label_font_size" in chart:
                            label.font.size = Pt(chart["data_label_font_size"])
                        number_format = OxmlElement("c:numFmt")
                        number_format.set("formatCode", chart.get("number_format", "General"))
                        number_format.set("sourceLinked", "0")
                        label._get_or_add_dLbl().insert_element_before(number_format, "c:spPr", "c:txPr")
            z_index = float(chart.get("z_index", 275))
            tree = slide.shapes._spTree
            tree.remove(shape._element)
            before = sum(other <= z_index for other in order)
            tree.insert(before + 2, shape._element)
            order.append(z_index)
    deck.save(filename)


def check_workbook(blob, spec):
    with ZipFile(BytesIO(blob)) as z:
        strings = ET.fromstring(z.read("xl/sharedStrings.xml")) if "xl/sharedStrings.xml" in z.namelist() else []
        shared = ["".join(t.text or "" for t in item.iter(SHEET + "t")) for item in strings]
        table = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        styles = ET.fromstring(z.read("xl/styles.xml"))
    formats = BUILTIN_NUMERIC_FORMATS.copy()
    formats.update({fmt.get("numFmtId"): fmt.get("formatCode")
                    for fmt in styles.findall(f"{SHEET}numFmts/{SHEET}numFmt")})
    cell_formats = [formats.get(style.get("numFmtId")) for style in styles.findall(f"{SHEET}cellXfs/{SHEET}xf")]
    rows = []
    for row in table.findall(f"{SHEET}sheetData/{SHEET}row"):
        values = []
        for cell in row.findall(SHEET + "c"):
            value = cell.findtext(SHEET + "v")
            if value is None:
                continue
            if cell.get("t") == "s":
                values.append(shared[int(value)])
            elif cell_formats[int(cell.get("s", 0))] == spec.get("number_format", "General"):
                values.append(float(value))
            else:
                return False
        rows.append(values)
    labels = [series["name"] for series in spec["series"]]
    if not rows or rows[0] != labels or len(rows) != len(spec["categories"]) + 1:
        return False
    for index, (row, label) in enumerate(zip(rows[1:], spec["categories"])):
        if not row or row[0] != label or not same_values(row[1:], [series["values"][index] for series in spec["series"]]):
            return False
    return True


def chart_errors(slide, manifest):
    actual = [shape for shape in slide.shapes if shape.has_chart]
    wanted = sorted(manifest.get("charts", []), key=lambda item: item.get("z_index", 275))
    if len(actual) != len(wanted):
        return ["the native chart count differs from the manifest"]
    errors = []
    for shape, spec in zip(actual, wanted):
        chart = shape.chart
        expected_position = [round(spec[key] * 914400) for key in ("left", "top", "width", "height")]
        position = [shape.left, shape.top, shape.width, shape.height]
        if (shape.name != f"{spec['id']} | {spec['metric']}" or max(abs(a - b) for a, b in zip(position, expected_position)) > 2
                or chart.chart_type != CHART_TYPES[spec["chart_type"]]):
            errors.append(f"chart {spec['id']}: metric, native type or position differs")
        categories = [item.label for item in chart.plots[0].categories]
        series = [(item.name, list(item.values)) for item in chart.series]
        if categories != spec["categories"] or len(series) != len(spec["series"]) or any(
                name != expected["name"] or not same_values(values, expected["values"])
                for (name, values), expected in zip(series, spec["series"])):
            errors.append(f"chart {spec['id']}: visible categories or series data differs")
        if spec["chart_type"] not in ("pie", "doughnut") and chart.value_axis.tick_labels.number_format != spec.get("axis_number_format", spec.get("number_format", "General")):
            errors.append(f"chart {spec['id']}: axis number format differs")
        if spec.get("data_labels"):
            plot = chart.plots[0]
            expected_format = spec.get("number_format", "General")
            formats = plot._element.xpath("./c:ser/c:dLbls/c:dLbl/c:numFmt/@formatCode")
            point_formats = sum(len(item.get("point_colors", [])) for item in spec["series"])
            if (not plot.has_data_labels or plot.data_labels.number_format != expected_format
                    or (spec.get("data_labels_by_point_color") and formats != [expected_format] * point_formats)):
                errors.append(f"chart {spec['id']}: data label number format differs")
        errors.extend(f"chart {spec['id']}: {error}" for error in style_errors(chart, spec))
        try:
            workbook = chart.part.chart_workbook.xlsx_part
            if workbook is None or not check_workbook(workbook.blob, spec):
                raise ValueError("missing or mismatched workbook rows")
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, ET.ParseError, OSError) as exc:
            errors.append(f"chart {spec['id']}: embedded workbook invalid: {exc}")
    return errors
