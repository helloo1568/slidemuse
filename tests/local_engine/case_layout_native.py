"""Verify layout constraints, real text geometry and native paragraph editing without new artwork."""

from copy import deepcopy
from itertools import combinations

import numpy as np
import pytest
from build_editable_ppt import text_frame
from case_layout_plan import layout, sectioned
from case_report_distribution import sample
from PIL import Image
from pptx import Presentation
from pptx.util import Pt
from pro_artwork import _assets, emphasis, fit_artwork, palette
from pro_cli import parser
from pro_compose import frames, position_hint, reject_sides, utilization
from pro_content import validate
from pro_fit import match_font
from pro_gallery import inspect_options
from pro_plan import instructions
from pro_space import measure_page, observed_rhythm
from pro_type import face, heading_effects, option, title_look, type_choice


@pytest.mark.parametrize(
    "words",
    [
        "不要左文右图",
        "别再用右文左图",
        "取消左图右文",
        "避免使用左右分栏",
        "不要分成左右两块",
        "左文右图不要",
        "别搞成左右这种形式",
        "不要把插图放右边",
        "本次全部避免左右图文分区",
        "不要再都是这种左右形式",
        "不做左右两栏",
        "avoid side-by-side layout",
        "no left-right columns",
    ],
)
def test_negative_hint_is_an_exclusion_not_a_positive_position(words):
    assert position_hint(words) == "auto"
    assert reject_sides(words)
    spec = sectioned()
    spec["slides"][0]["visual_brief"] = words
    found = validate(spec)["slides"][0]
    assert found["layout"]["family"] != "side"
    assert "避开左右图文分栏" in instructions(found)


def test_middle_figure_with_copy_on_both_sides_is_not_a_side_layout():
    brief = "第一组正文位于圆盘左侧，第二组正文位于圆盘右侧，末段横跨页底。不要分成左文右图。"
    assert position_hint(brief) == "auto"
    spec = sectioned()
    spec["slides"][0]["visual_brief"] = brief
    spec["layout"] = {"composition": "focus"}
    found = layout(spec)
    assert found["flow"] == "focus" and found["fits"]


def test_replacement_is_not_a_ban_on_both_directions():
    brief = "不要左文右图，改为左图右文。"
    assert not reject_sides(brief)
    assert position_hint(brief) == "left"
    assert not reject_sides("图中不要把插画放右边")


def test_scope_title_instructions_and_page_background_separately():
    style = "全套标题黑体，封面题字用行楷，章节页标题用宋体，内页保持黑体。封面深蓝色背景，内页白底。"
    cover, chapter, body = [
        type_choice("春雨", role, style, {})
        for role in ("cover", "section-divider", "content")
    ]
    assert [c["kind"] for c in (cover, chapter, body)] == [
        "brush",
        "editorial",
        "plain",
    ]
    assert palette(cover, style)["paper"] == "#041536"
    assert palette(body, style)["paper"] == "#FFFFFF"
    assert palette(cover, "封面题字用书法，内页标题用黑体") == palette(
        body, "封面题字用书法，内页标题用黑体"
    )


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        ("封面用艺术字，正文页不用艺术字", ("poster", "plain")),
        ("封面标题用行楷，内页标题用黑体", ("brush", "plain")),
        ("插画是儿童拍海报", ("plain", "plain")),
        ("照片里有书法和行书", ("plain", "plain")),
        ("封面用书法，正文和图注不用艺术字", ("brush", "plain")),
        ("封面用宋体，内页标题用几何黑体", ("editorial", "tech")),
    ],
)
def test_title_rules_do_not_leak_across_roles(style, expected):
    assert (
        tuple(
            type_choice("春雨", role, style, {})["kind"]
            for role in ("cover", "content")
        )
        == expected
    )


def test_hints_inside_art_and_rejections_do_not_lock_the_slide():
    spec = sectioned()
    for i, part in enumerate(spec["slides"][0]["visual_plan"]["parts"]):
        part["at"] = "车辆左门与左岸候车区" + str(i)
    assert not layout(spec)["fixed"]
    assert not layout(sample())["fixed"]


def test_forced_left_and_forced_right_are_one_family():
    spec = sectioned()
    spec["slides"] = [
        dict(deepcopy(spec["slides"][0]), id=f"s{i}", layout={"art_side": v})
        for i, v in enumerate(("right", "left", "right", "left"), 1)
    ]
    unconfirmed = validate(spec)["layout_plan"]["composition"]
    assert unconfirmed["families"] > 1 and not unconfirmed["fixed_sides"]
    for page in spec["slides"]:
        page["layout"]["authorization"] = "我指定每页按给出的左右位置排。"
    result = validate(spec)
    plan = result["layout_plan"]["composition"]
    assert plan["counts"] == {"side": 4}
    assert plan["side_pages"] == plan["fixed_sides"] == ["s1", "s2", "s3", "s4"]
    assert plan["advice"] and plan["advice"][0] in result["warnings"]
    assert len(plan["adjacent"]) == 3


@pytest.mark.parametrize(
    "extra",
    [
        {"avoid_side": 1},
        {"avoid_side": "false"},
        {"avoid_side": True, "art_side": "left"},
        {"avoid_side": True, "composition": "portrait"},
    ],
)
def test_disallow_conflicting_author_settings(extra):
    spec = sectioned()
    spec["layout"] = extra
    report = validate(spec)
    assert not report["ok"] and not report["ready_for_images"]


def test_range_of_paragraph_counts_without_forcing_two_columns():
    spec = sectioned()
    spec["layout"] = {"avoid_side": True}
    pg = spec["slides"][0]
    pg["copy"] = [
        {"id": "whole", "role": "body", "text": "".join(t["text"] for t in pg["copy"])}
    ]
    assert layout(spec)["family"] != "side"
    pg["visual_brief"] = "左文右图"
    # A generated art brief cannot override the author's explicit layout.
    assert layout(spec)["family"] != "side"


@pytest.mark.parametrize(
    "ratios", [[3.3, 4.8, 3.6, 4.3], [2.0, 1.5], [1.7], [0.6, 0.65, 0.58], [2.1] * 6]
)
def test_cropped_area_is_never_counted_as_artwork(ratios):
    region = [[20, 155, 900, 199]]
    boxes = frames(region, ratios)
    assert len(boxes) == len(ratios)
    for (x, y, w, h), r in zip(boxes, ratios, strict=True):
        assert x >= 19.999 and y >= 154.999 and x + w <= 920.01 and y + h <= 354.01
        assert w / h == pytest.approx(r, rel=0.0001)
    for (x, y, w, h), (l, t, u, v) in combinations(boxes, 2):
        assert min(min(x + w, l + u) - max(l, x), min(y + h, t + v) - max(t, y)) < 0.01
    used = sum(w * h for x, y, w, h in boxes)
    assert utilization(region, ratios, "above") == pytest.approx(used / (900 * 199))
    if len(ratios) == 4:
        assert used / (900 * 199) > 0.65
        assert boxes[0][1] == boxes[1][1] < boxes[2][1] == boxes[3][1]


@pytest.mark.parametrize(
    ("title", "role", "brief", "kind", "effect"),
    [
        ("云上来信", "cover", "国风山水，封面标题用行楷书法", "brush", "none"),
        ("云上来信", "content", "国风山水", "editorial", "none"),
        ("工艺流程", "content", "丝网版画海报", "plain", "none"),
        ("春风来", "cover", "标题用书法，正文用黑体", "brush", "none"),
        ("12.3% 的变化", "cover", "标题用毛笔书法渐变", "plain", "none"),
        ("56 km", "cover", "标题用书法描边", "plain", "none"),
        ("深空来信", "cover", "深蓝科技，背景渐变", "tech", "none"),
        ("深空来信", "cover", "科技感，标题用几何黑体渐变", "tech", "gradient"),
        ("春风来", "cover", "封面艺术字，但不要书法", "plain", "none"),
        ("风向", "content", "标题用书刊宋体，插画用水墨", "editorial", "none"),
    ],
)
def test_title_scope_and_legibility(title, role, brief, kind, effect):
    choice = type_choice(title, role, brief, {})
    if title == "56 km":
        assert choice["kind"] in {"plain", "editorial"} and choice["effect"] == "none"
    elif "背景渐变" in brief:
        assert choice["kind"] == kind and choice["effect"] != "gradient"
    else:
        assert choice["kind"] == kind
        assert choice["effect"] == effect


def test_picture_does_not_switch_font_and_paper():
    base = "浅色背景，书刊宋体标题，常规正文"
    story = "插画为儿童节海报，图中照片用深蓝色背景。"
    assert title_look(base, story) == base
    assert palette({"kind": "plain"}, base, story) == palette(
        {"kind": "brush"}, base, ""
    )
    white = palette({"kind": "brush"}, "纯白背景，不要深蓝色背景。")
    assert white["paper"] == "#FFFFFF"
    assert palette({"kind": "plain"}, "深蓝色背景")["paper"] != white["paper"]


def test_named_font_unavailable_or_missing_character_never_claims_success():
    v = type_choice("寿山", "cover", "", {"title_font": "SlideMuseAbsentFontTest012"})
    assert not v["custom"] and "缺字" in "".join(v["reason"])
    with pytest.raises(ValueError, match="0378"):
        type_choice("寿山\u0378", "cover", "", {})


def test_in_memory_font_match_keeps_display_faces_out_of_body():
    found = option(["STXingkai"], "云上来信", False)
    if not found:
        pytest.skip("No local Xingkai font")
    mask = face(found[1], 96).getmask("云上来信", "L")
    x, y, r, b = mask.getbbox()
    ink = np.asarray(mask, dtype=np.uint8).reshape(mask.size[::-1])[y:b, x:r] > 115
    note = {}
    assert match_font("云上来信", ink, {}, True, note)[1] == "STXingkai"
    assert note["display"] and not note["specified"]
    assert match_font("云上来信", ink, {})[1] != "STXingkai"


def test_only_one_measured_pair_is_emphasized_with_complete_units():
    rows = [
        {"id": "claim", "role": "claim", "text": "每天有 2 万人次出行。"},
        {
            "id": "compare",
            "role": "evidence",
            "text": "从 110 分钟减到 55 分钟，接驳要 20 分钟，实际节省 35 分钟。",
        },
        {"id": "cost", "role": "evidence", "text": "花费从 15 元增加到 19 元。"},
    ]
    marks = emphasis(rows, "#234567")
    assert list(marks) == ["compare"]
    assert [rows[1]["text"][s["start"] : s["end"]] for s in marks["compare"]] == [
        "110 分钟",
        "55 分钟",
    ]


@pytest.mark.parametrize(
    ("effect", "tag"),
    [
        ("wave", "textWave1"),
        ("gradient", "a:gradFill"),
        ("shadow", "a:outerShdw"),
        ("outline", "a:ln"),
    ],
)
def test_native_effects_remain_in_the_text_frame(effect, tag):
    deck = Presentation()
    frame = (
        deck.slides.add_slide(deck.slide_layouts[6])
        .shapes.add_textbox(0, 0, Pt(760), Pt(180))
        .text_frame
    )
    style = heading_effects({"effect": effect}, "#102030", "#207060", 52)
    text_frame(frame, "山水来信", {"font_size": 52, **style})
    assert frame.text == "山水来信"
    assert tag in frame._txBody.xml


def test_native_soft_breaks_do_not_change_paragraphs_or_emphasis_offsets():
    doc = sectioned()
    slide = validate(doc)["slides"][0]
    marks = emphasis(slide["items"], "#234567")
    cells = [
        {
            **box,
            "font_size": box["pt"],
            "spans": marks.get(item["id"], []),
            "text": item["text"],
        }
        for box, item in zip(slide["layout"]["boxes"], slide["items"], strict=True)
    ]
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    assert any(e.get("soft_breaks") for e in cells)
    for row, cell in zip(slide["items"], cells, strict=True):
        frame = page.shapes.add_textbox(0, 0, Pt(cell["w"]), Pt(cell["h"])).text_frame
        text_frame(frame, cell["text"], cell)
        assert len(frame.paragraphs) == 1 + row["text"].count("\n")
        assert frame.text.replace("\v", "") == row["text"]
        assert frame._txBody.xml.count("<a:br") == len(cell.get("soft_breaks", []))
        if cell.get("spans"):
            assert any(r.font.bold for p in frame.paragraphs for r in p.runs)
        if row["role"] != "title":
            assert not set(cell) & {
                "text_warp",
                "text_shadow",
                "text_outline",
                "text_gradient",
            }


def ocr(rows=5, scale=1, h=20, dy=32, side="left"):
    return [
        {
            "id": f"l{i}",
            "text": f"第{i}段材料说明了过程发生变化的原因",
            "confidence": 0.99,
            "ocr_box_px": [
                scale * (60 if side == "left" else 580),
                (125 + i * dy) * scale,
                320 * scale,
                h * scale,
            ],
        }
        for i in range(rows)
    ]


def measured(rows, context="reading", kind="report"):
    return measure_page(
        rows,
        (960, 540),
        {
            "layout": {"purpose": context},
            "items": [{"id": r["id"], "text": r["text"], "role": "body"} for r in rows],
            "text_density": {"mode": kind},
        },
    )


def test_legibility_measures_are_normalized_and_unapproved_originals_are_never_blocked():
    test = ocr()
    assert measure_page(test, (960, 540)) == measure_page(ocr(scale=2), (1920, 1080))
    assert measure_page(test * 2, (960, 540))["body_rows"] == len(test)
    assert measured(ocr(h=9))["blocked"]
    assert not measured(ocr(h=9), kind="structure")["blocked"]
    assert not measure_page(ocr(h=9), (960, 540))["blocked"]
    assert measured(ocr(h=15), "talk")["state"] == "small"
    assert measured(ocr(h=20, dy=19))["state"] == "crowded"
    assert measured(ocr(h=16))["state"] != "small"
    assert measured(ocr(h=21))["state"] != "crowded"
    assert measured(ocr(h=9, rows=2))["state"] != "too_small"


def test_compare_positions_after_image_generation_not_only_plan():
    rows = ocr()
    ref = [{"id": r["id"], "role": "body", "text": r["text"]} for r in rows]
    planned = [
        {"id": r["id"], "role": "body", "x": 40 + 165 * i, "y": 90, "w": 135, "h": 220}
        for i, r in enumerate(rows)
    ]
    stats = measure_page(
        rows, (960, 540), {"layout": {"fits": True, "boxes": planned}, "items": ref}
    )
    assert stats["composition"]["review"] and any(
        "正文分布" in v for v in stats["attention"]
    )
    pages = [
        {"id": str(i), "lines": ocr(side=side), "size": [960, 540]}
        for i, side in enumerate(["left", "right", "right", "left"])
    ]
    assert observed_rhythm(pages)["advice"]
    assert not observed_rhythm(pages[:2])["advice"]
    assert observed_rhythm([{"id": "x"}])["measured"] == 0


def test_gallery_checks_unlabelled_images_with_local_ocr(tmp_path, monkeypatch):
    args = parser().parse_args(
        [
            "gallery",
            "out",
            "--images",
            "a",
            "b",
            "c",
            "d",
            "--names",
            "A",
            "B",
            "C",
            "D",
            "--check-layout",
        ]
    )
    assert args.check_layout
    monkeypatch.setattr("pro_ocr.cached", lambda path, cache: ocr(side="left"))
    pic = tmp_path / "a.png"
    Image.new("RGB", (960, 540), "white").save(pic)
    assert len(inspect_options([pic] * 4, tmp_path)["side_pages"]) == 4
    monkeypatch.setattr("pro_ocr.cached", lambda path, cache: [])
    assert inspect_options([pic] * 4, tmp_path)["measured"] == 0


def test_figure_folder_order_and_measured_boxes(tmp_path, monkeypatch):
    monkeypatch.setattr("pro_ocr.lines", lambda image, **kwargs: [])
    doc = sectioned()
    spec = validate(doc)
    key = spec["slides"][0]["id"]
    store = tmp_path / key
    store.mkdir()
    with pytest.raises(ValueError, match="配图"):
        fit_artwork(spec, doc, tmp_path)
    for i, w in [(10, 1100), (2, 1200)]:
        Image.new("RGB", (w, 540), "white").save(store / f"{i}.png")
    fit_artwork(spec, doc, tmp_path)
    used = spec["slides"][0]["layout"]
    files = _assets(tmp_path, key)
    assert [f.stem for f in files] == ["2", "10"]
    for box, file in zip(used["figure_boxes"], files, strict=True):
        with Image.open(file) as art:
            assert box[2] / box[3] == pytest.approx(art.width / art.height, abs=0.001)
    assert not list(tmp_path.rglob("*.pptx"))
    (tmp_path / (key + ".png")).write_bytes(files[0].read_bytes())
    with pytest.raises(ValueError, match="同名配图目录"):
        _assets(tmp_path, key)
