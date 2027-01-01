"""Checks on the distributed instructions and the dense report example."""

import json
from pathlib import Path

import pytest
from pro_content import validate
from pro_visual import prompt_for
from pro_words import readback

SKILL = Path(__file__).resolve().parents[2]


def sample():
    text = (SKILL / "references/local/example.md").read_text(encoding="utf-8")
    return json.loads(text.split("```json", 1)[1].split("```", 1)[0])


def test_distributed_report_is_an_actual_working_example():
    result = validate(sample())
    assert result["ok"], result["errors"]
    assert result["ready_for_images"]
    assert result["text_density"][0]["han_characters"] >= 150
    assert result["text_density"][0]["statements"] >= 5


@pytest.mark.parametrize("look", ["极简风格", "纪实摄影", "水彩", "工程剖面"])
def test_all_styles_retain_full_sentences_in_actual_job(look):
    slide = validate(sample())["slides"][0]
    description = prompt_for(slide, look, "上排与下排对齐")
    assert "不能省略文字" in description
    assert "\n\n".join(row["text"] for row in slide["items"]) in description
    assert "导读　" not in description
    assert "正文　" not in description
    for row in slide["items"]:
        assert row["text"] in description
    assert "内部练习数据" not in description
    assert readback(slide, [slide["items"]])["coverage"] == 1.0


@pytest.mark.parametrize("part", ["lead", "before", "after", "why", "next"])
def test_missed_painted_paragraph_stops_the_real_example(part):
    slide = validate(sample())["slides"][0]
    observed = [row for row in slide["items"] if row["id"] != part]
    audit = readback(slide, [observed])
    assert audit["blocked"]
    assert part in {m["id"] for m in audit["missing"]}


def test_shipping_instructions_must_keep_detailed_content_default():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf8")
    assert "能通过图示讲清楚时用短标签" not in skill
    assert "不要靠多写几句" not in skill
    assert "信息密度低或数据密度低" in skill
    assert "讲稿" in skill and "备注" in skill


def test_newspaper_columns_read_in_order_without_resurrecting_missing_sentences():
    slide = validate(sample())["slides"][0]
    parts = [row["text"] for row in slide["items"] if row["role"] != "subheading"]
    left, right = "".join(parts[:4]), "".join(parts[4:])
    rows = []
    for i in range(0, max(len(left), len(right)), 9):
        for x, part in [(20, left), (460, right)]:
            if part[i : i + 9]:
                rows.append(
                    {"text": part[i : i + 9], "ocr_box_px": [x + i % 4, i * 5, 350, 32]}
                )
    assert readback(slide, [rows])["coverage"] == 1
    assert readback(slide, [[r for r in rows if r["ocr_box_px"][0] < 300]])["blocked"]
