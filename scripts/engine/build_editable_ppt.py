#!/usr/bin/env python3
"""Compile an agent-authored scene JSON into named, editable PowerPoint objects."""

from __future__ import annotations

import io
import itertools
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageOps
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from scene import SHAPE_TYPES, asset_path, load_scene
from scene_drawing import (
    add_chart,
    add_table,
    create_presentation,
    east_asian_font,
    fill_and_line,
    rgb,
    word_art,
)
from speaker_notes import check_notes
from text_layout import inspect_deck, risk_warning

__all__ = [
    "add_element",
    "add_picture",
    "build_deck",
    "east_asian_font",
    "fill_and_line",
    "rgb",
    "styled_line",
    "text_frame",
    "word_art",
]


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
        shape = add_table(shapes, e, box, text_frame)
    elif kind == "chart":
        shape = add_chart(shapes, e, box)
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
    prs = create_presentation(scene, scene_path.parent, output.stem, add_element)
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
