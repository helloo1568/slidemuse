"""Line alignment for long CJK paragraphs and full-width punctuation in native slides."""

import numpy as np
from build_editable_ppt import styled_line
from pptx import Presentation
from pptx.util import Inches
from pro_common import write
from pro_fit import make_text
from pro_rebuild import expand_frames


def test_left_aligned_copy_keeps_the_first_ink_edge(monkeypatch):
    monkeypatch.setattr(
        "pro_fit.match_font", lambda *_: (0.1, "Microsoft YaHei", False, 30, 0)
    )
    rect = [52, 48, 610, 30]
    m = {
        "id": "R04",
        "ink_box": rect,
        "text": "一趟通勤能节省多久？",
        "style": {"align": "left"},
        "color": "#101010",
    }
    element = make_text(m, np.ones((540, 960), dtype=np.uint8), (960, 540))
    assert 50 < element["x"] <= 52
    assert element["x"] + element["w"] <= 960
    m["style"] = {"align": "center"}
    other = make_text(m, np.ones((540, 960), dtype=np.uint8), (960, 540))
    assert other["x"] < element["x"]


def test_office_expansion_does_not_pull_the_margin_left(tmp_path):
    row = {
        "id": "R01",
        "type": "text",
        "source": "pro-ocr-line",
        "align": "left",
        "font_size": 18,
        "x": 40,
        "w": 200,
    }
    scene = {"canvas": {"width": 960}, "slides": [{"elements": [row]}]}
    write(
        tmp_path / "test-render/001.layout.json",
        {
            "slide_width_pt": 960,
            "items": [
                {
                    "element_id": "R01",
                    "status": "measured",
                    "content_width_pt": 260,
                    "available_width_pt": 200,
                }
            ],
        },
    )
    expand_frames(scene, tmp_path, "test")
    assert row["w"] > 260 and np.isclose(row["x"], 40, atol=0.0001)


def test_punctuation_has_separate_advance_and_unchanged_unicode(tmp_path):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    shape = slide.shapes.add_textbox(0, 0, Inches(10), Inches(1))
    paragraph = shape.text_frame.paragraphs[0]
    line = "能用上多少？"
    styled_line(
        paragraph,
        line,
        0,
        {
            "tracking_pt": 0.2,
            "spans": [{"start": len(line) - 1, "end": len(line), "tracking_pt": -9.25}],
        },
    )
    dest = tmp_path / "test.pptx"
    doc.save(dest)
    restored = Presentation(dest).slides[0].shapes[0].text_frame.paragraphs[0]
    assert restored.text == line
    assert [run.font._rPr.get("spc") for run in restored.runs] == ["20", "-925"]
