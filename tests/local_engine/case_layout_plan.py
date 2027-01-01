"""Regression coverage for planning real copy across a whole deck."""

from __future__ import annotations

import json
from copy import deepcopy
from itertools import combinations

import pytest
from case_content import example
from case_report_distribution import sample
from case_report_words import page_with_sparse_copy
from pro_cli import parser
from pro_common import get, sha, write
from pro_compose import FLOWS, position_hint
from pro_content import prepare, validate
from pro_images import check_jobs
from pro_plan import compose, preview, tokens
from pro_visual import prompt_for


def sectioned():
    doc = sample()
    page = doc["slides"][0]
    page["visual_brief"] = "同一站台的乘客和进站列车。"
    page["title"] = "候车时间账"
    page["copy"].insert(3, {"id": "second", "role": "subheading", "text": "变化的条件"})
    doc["style"] = example()["style"]
    doc.update(content_approved=True, content_authorization="逐页文案已确认。")
    return doc


def layout(doc):
    result = validate(doc)
    return result["slides"][0]["layout"]


@pytest.mark.parametrize("purpose", ["reading", "talk"])
@pytest.mark.parametrize("kind", sorted(set(FLOWS) - {"text", "hero"}))
def test_fit_or_split_retains_every_visible_item(kind, purpose):
    spec = sectioned()
    spec["layout"] = {"purpose": purpose, "composition": kind}
    slide = validate(spec)["slides"][0]
    measured = slide["layout"]
    assert measured["flow"] == kind
    assert measured["body_pt"] >= (20 if purpose == "talk" else 17)
    assert [cell["id"] for cell in measured["boxes"]] == [
        r["id"] for r in slide["items"]
    ]
    if measured["fits"]:
        boxes = [
            tuple(d[k] for k in ("x", "y", "w", "h")) for d in measured["boxes"]
        ] + measured["zones"]
        for x, y, w, h in boxes:
            assert x >= 0 and y >= 0 and x + w <= 960.1 and y + h <= 540.1
        for (x, y, w, h), (a, b, u, v) in combinations(boxes, 2):
            assert (
                min(min(x + w, a + u) - max(x, a), min(y + h, b + v) - max(y, b)) < 0.1
            )
    else:
        assert measured["state"] == "split"
    prompt = prompt_for(slide, "清楚的中文排印", spec["slides"][0]["visual_brief"])
    assert "\n\n".join(r["text"] for r in slide["items"]) in prompt
    assert "艺术字只用于主标题" in prompt


def test_same_input_is_deterministic_and_varied():
    s = sectioned()
    template = s["slides"][0]
    s["slides"] = [dict(deepcopy(template), id=f"s{i:02}") for i in range(1, 10)]
    original = deepcopy(s)
    a, b = validate(s), validate(s)
    assert s == original and a == b
    profile = a["layout_plan"]["composition"]
    assert profile["families"] >= 4 and profile["counts"].get("side", 0) < 5
    assert not profile["adjacent"]
    assert a["layout_plan"]["pilot"]


@pytest.mark.parametrize("side", ["left", "right", "bottom"])
def test_explicit_art_side_survives_rhythm(side):
    s = sectioned()
    s["layout"] = {"art_side": side}
    s["slides"] = [dict(deepcopy(s["slides"][0]), id=f"p{i}") for i in range(5)]
    report = validate(s)
    assert all(
        p["layout"]["art_side"] == side and p["layout"]["fixed"]
        for p in report["slides"]
    )


@pytest.mark.parametrize(
    ("brief", "location"),
    [
        ("三组正文在左栏，图画放到另一侧", "right"),
        ("左图右文", "left"),
        ("右侧约四成是插画", "right"),
        ("正文在右侧约59%宽，插图在左侧约40%宽。", "left"),
        ("左侧约59%宽分三组正文。右侧配写实的竖向水彩插画。", "right"),
        ("主体左侧60%宽文字，右侧是一幅上下两景的写实水彩。", "right"),
        ("下方约六成宽排三组段落。右侧四个场景从上到下衔接。", "right"),
        ("其余左侧约57%宽为三个段落和小标题。", "right"),
        ("插画单独位于右侧。", "right"),
        ("图中左侧画出闸机，图内右侧画出候车室。", "auto"),
        ("画出桥梁两端的实景", "auto"),
        ("比较左边的火车与右边的汽车", "auto"),
    ],
)
def test_outer_position_differs_from_inner_scene(brief, location):
    assert position_hint(brief) == location


@pytest.mark.parametrize(
    ("purpose", "expected"),
    [
        ("现场答辩", "talk"),
        ("发给同事独立阅读", "reading"),
        ("大屏演讲", "talk"),
        ("给评审留档", "reading"),
    ],
)
def test_detects_viewing_context_without_dropping_copy(purpose, expected):
    s = sectioned()
    s["purpose"] = purpose
    assert layout(s)["purpose"] == expected
    s["slides"][0]["layout"] = {"purpose": "reading"}
    assert layout(s)["purpose"] == "reading"


def test_prose_and_labels_are_measured_separately():
    d = {"slides": [page_with_sparse_copy()]}
    assert layout(d)["state"] == "thin"
    d["slides"][0].update(
        speaker_notes="单位和数字的完整解释。" * 35, source_refs=["参考材料"]
    )
    d["slides"][0]["title"] = "99 万人和 888 公里"
    r = validate(d)
    assert not r["ok"] and r["layout_plan"]["thin"] == ["s01"]
    assert r["slides"][0]["layout"]["body_han"] < 35


def test_cover_uses_banner_and_blank_space():
    spec = {
        "slides": [{"id": "a", "role": "cover", "title": "风从江上来", "copy": []}],
        "layout": {"composition": "hero", "title_style": "brush"},
    }
    p = layout(spec)
    assert p["flow"] == "hero" and p["state"] == "structure" and p["target"] is None
    assert p["title_pt"] >= 48 and p["headline"]["kind"] == "brush"


@pytest.mark.parametrize("number", [2, 3, 6, 10])
def test_splitting_keeps_source_spans_complete_and_ordered(number):
    spec = sample()
    pg = spec["slides"][0]
    pg["layout"] = {"purpose": "talk", "art_side": "right"}
    for e in pg["copy"]:
        if e["role"] in ("reason", "evidence"):
            e["text"] *= number
    result = validate(spec)
    p = result["slides"][0]["layout"]
    assert p["state"] == "split" and result["layout_plan"]["suggested_pages"] >= 2
    src = {r["id"]: r for r in pg["copy"]}
    assert len(p["split"][0]) > 1
    recovered = ""
    for part in p["split"]:
        assert src[part[-1]["id"]]["role"] != "subheading"
        for span in part:
            recovered += src[span["id"]]["text"][span["start"] : span["end"]]
    assert recovered == "".join(r["text"] for r in pg["copy"])
    if number >= 3:
        assert not result["ready_for_images"]


@pytest.mark.parametrize(
    "chunk",
    [
        "2024 年 12 月 26 日",
        "20 分钟",
        "35 分钟",
        "1,200 公里",
        "万公里",
        "每小时",
        "每公里",
        "1.56 小时",
        "12.3%",
        "千瓦时",
    ],
)
def test_keep_quantities_together(chunk):
    text = f"原来乘客要等很久，按最新数据测算需要 {chunk}。新的班次更方便。"
    lines, cuts = compose(text, None, 18, 235)
    assert any(chunk in x for x in lines)
    assert all(0 < point < len(text) for point in cuts)
    assert not any(s.startswith(("。", "、", "，", "；")) for s in lines)
    assert "".join(tokens(text)) == text


def test_approved_job_cannot_silently_reassign_illustration(tmp_path):
    s = sectioned()
    draft = tmp_path / "case.json"
    write(draft, s)
    jobs = tmp_path / "jobs"
    prepare(draft, jobs)
    state = get(jobs / "job.json")
    f = jobs / "s01.json"
    job = get(f)
    job["layout"]["zones"][0][0] += 52
    write(f, job)
    state["files"][f.name] = sha(f)
    write(jobs / "job.json", state)
    with pytest.raises(ValueError, match="画面计划"):
        check_jobs(draft, jobs)


@pytest.mark.parametrize(
    "settings",
    [
        {"composition": "side", "art_side": "bottom"},
        {"purpose": "sparse"},
        {"composition": "side-ish"},
        {"art_side": "up"},
        {"title_style": "weird"},
        {"effect": []},
        {"figure_ratios": [0]},
        {"figure_ratios": [True]},
        {"figure_ratios": [1] * 25},
        {"figure_ratio": [1]},
        {"title_font": r"C:\Fonts\fake.ttf"},
        {"title_font": "/tmp/x"},
    ],
)
def test_invalid_layout_is_actionable(settings):
    s = sectioned()
    s["layout"] = settings
    result = validate(s)
    assert not result["ok"] and not result["ready_for_images"]


def test_preview_safe_and_source_unchanged(tmp_path):
    s = sectioned()
    s["title"] = "主页</script><img src=x onerror=alert(1)>"
    f = tmp_path / "s.json"
    write(f, s)
    before = sha(f)
    result = preview(f, tmp_path / "test")
    html = (tmp_path / "test/版面规划.html").read_text(encoding="utf-8")
    assert s["title"] not in html and r"\u003c/script>" in html
    assert set(result["views"]) == {"talk", "reading"} and sha(f) == before
    assert (
        json.loads(
            html.split('id="payload" type="application/json">')[1].split(
                "</script>", 1
            )[0]
        )["title"]
        == s["title"]
    )
    with pytest.raises(FileExistsError):
        preview(f, tmp_path / "test")


def test_cli_options():
    assert parser().parse_args(["fonts"]).cmd == "fonts"
    assert (
        str(parser().parse_args(["plan", "s", "out", "--artwork", "pics"]).artwork)
        == "pics"
    )
    with pytest.raises(SystemExit):
        parser().parse_args(["typeset", "s", "jobs", "pics", "out"])
