"""Image direction must be specific per page. Visual QA must refer to the actual image."""

import copy
from pathlib import Path

import pro_images
import pro_visual
import pytest
from case_content import example
from PIL import Image, ImageDraw
from pptx import Presentation
from pro_common import digest, get, sha, write
from pro_content import prepare, validate


def plan(sample):
    return sample["slides"][0]["visual_plan"]


def test_no_unplanned_image_jobs(tmp_path):
    data = example()
    data["slides"][0].pop("visual_plan")
    result = validate(data)
    assert (
        result["ok"]
        and not result["ready_for_images"]
        and result["missing_visual_plans"] == ["s01"]
    )
    write(tmp_path / "draft.json", data)
    with pytest.raises(ValueError, match="visual_plan"):
        prepare(tmp_path / "draft.json", tmp_path / "jobs")
    assert not (tmp_path / "jobs").exists()


@pytest.mark.parametrize("kind", sorted(pro_visual.SCHEMATIC))
def test_approved_words_linked_to_figure(tmp_path, kind):
    sample = example()
    v = plan(sample)
    v["kind"] = kind
    p = tmp_path / "draft.json"
    write(p, sample)
    prepare(p, tmp_path / "jobs")
    job = get(tmp_path / "jobs/s01.json")
    assert v == job["visual_plan"]
    assert pro_visual.GRAMMAR[kind] in job["prompt"]
    assert v["relation"] in job["prompt"]
    assert all(part["draw"] in job["prompt"] for part in v["parts"])
    assert "XYZ-22" not in job["prompt"] and "https://" not in job["prompt"]
    assert "source_ref" not in job["prompt"]
    assert job["prompt"].count("平均等待") == 1
    assert "t1" not in job["prompt"]


@pytest.mark.parametrize(
    "bad",
    [
        "装饰图标",
        "保持原来的主视觉",
        "高清海报",
        "大数字",
        "参考原图",
        "沿用上一页的风格",
        "增加信息密度",
        "来源：内部资料",
        "画面文件 file:///c:/资料",
        "https://example.invalid",
        "页尾标注数据来源",
    ],
)
def test_reject_filler(bad):
    sample = example()
    plan(sample)["parts"][0]["draw"] = bad
    assert not validate(sample)["ok"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("kind", "overview"),
        ("kind", "closing"),
        ("kind", "typography"),
        ("kind", "text"),
        ("relation", "保持风格不变"),
        ("parts", []),
        ("relation", "早高峰进站平均少等三分钟"),
    ],
)
def test_no_shortcut(key, value):
    sample = example()
    plan(sample)[key] = value
    assert not validate(sample)["ok"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "base"),
        ("id", "../photo"),
        ("refs", ["t1"]),
        ("refs", ["speaker_notes"]),
        ("refs", ["_title"]),
        ("refs", ["t1", "t1"]),
        ("refs", "t1"),
        ("at", ""),
        ("source_refs", "手稿"),
        ("draw", "同一站点的平均等待从十分钟降至七分钟。"),
    ],
)
def test_visual_points_are_not_repeat_labels(field, value):
    sample = example()
    plan(sample)["parts"][1][field] = value
    assert not validate(sample)["ok"]


def test_duplicate_drawing_per_slide_and_cross_slide_notice():
    sample = example()
    sample["slides"].append(copy.deepcopy(sample["slides"][0]))
    sample["slides"][-1]["id"] = "s02"
    assert any("同一组对象" in note for note in validate(sample)["warnings"])
    plan(sample)["parts"][1]["draw"] = plan(sample)["parts"][0]["draw"]
    assert not validate(sample)["ready_for_images"]


def test_user_explicit_text_only():
    data = example()
    slide = data["slides"][0]
    slide["density"] = {"mode": "brief", "user_request": "只要这个标题，纯文字，不配图"}
    slide["copy"] = []
    slide["visual_plan"] = {
        "kind": "typography",
        "relation": "两行标题通过字号轻重形成主次",
        "parts": [
            {
                "id": "title",
                "at": "左中",
                "draw": "标题在中间断行并保持靠左对齐",
                "refs": ["_title"],
            }
        ],
    }
    assert validate(data)["ready_for_images"]
    slide["density"]["user_request"] = "重点看具体细节"
    assert not validate(data)["ok"]


def test_excess_words_and_missing_units():
    items = [
        {"text": word}
        for word in ["其中的高速铁路", "铁路", "万公里", "年末", "万公里"]
    ]
    out = pro_images.compare_copy(
        items,
        [
            [
                {"text": w}
                for w in [
                    "普通铁路",
                    "高速铁路",
                    "其中的高速铁路",
                    "铁路",
                    "万公里",
                    "年末",
                ]
            ]
        ],
    )
    assert set(out["check_extra_labels"]) == {"高速铁路", "普通铁路"}
    assert out["check_repeated_labels"] == ["万公里"]


def qa_data(tmp_path, monkeypatch, double=False):
    data = example()
    if double:
        extra = copy.deepcopy(data["slides"][0])
        extra["id"] = "s02"
        data["slides"].append(extra)
    draft = tmp_path / "draft.json"
    write(draft, data)
    jobs = tmp_path / "jobs"
    prepare(draft, jobs)
    art = tmp_path / "art"
    art.mkdir()
    im = Image.new("RGB", (960, 540), "white")
    canvas = ImageDraw.Draw(im)
    canvas.rectangle((130, 158, 830, 219), fill="#134b9a")
    canvas.rectangle((130, 295, 620, 356), fill="#116f9a")
    im.save(art / "s01.png")
    reads = [
        {
            "text": r["text"],
            "confidence": 0.97,
            "id": f"R{n + 1:02}",
            "ocr_box_px": [50, 40 + n * 32, 530, 23],
        }
        for n, r in enumerate(validate(data)["slides"][0]["items"])
    ]
    monkeypatch.setattr("skill_review.read_pair", lambda *args: [reads, reads])
    out = tmp_path / "review"
    result = pro_images.image_check(draft, jobs, art, out, only=["s01"])
    assert Path(result["visual_review"]).exists()
    assert result["pending"] == (["s02"] if double else [])
    rev = get(out / "review.json")
    row = rev["pages"][0]
    assert not row["visual"]["legible"] and not any(
        r["seen"] or r["box_pct"] for r in row["visual"]["points"]
    )
    row.update(
        checked_words=True,
        checked_meaning=True,
        checked_style=True,
        no_extra_attribution=True,
        notes="仅单元测试。上排深蓝长条，下排青色短条，左端对齐。",
    )
    row["visual"].update(
        legible=True,
        attention_notes="仅供单元测试。此样张的白底文字框是模拟识别结果，图形只有两条色带。",
        relationship="上排与下排的起点相同，右侧空出的部分代表缩短的等待时间。",
        points=[
            {
                "id": "base",
                "box_pct": [10, 25, 82, 21],
                "seen": "深蓝长条一直延伸到右侧边缘附近",
            },
            {
                "id": "after",
                "box_pct": [10, 50, 61, 21],
                "seen": "青蓝短条终点落在横向约三分之二处",
            },
        ],
    )
    return draft, jobs, art, out, rev


def test_simulated_empty_text_boxes_require_contrast_review(tmp_path, monkeypatch):
    _, _, _, out, rev = qa_data(tmp_path, monkeypatch)
    actual = get(out / "actual.json")
    assert actual["pages"][0]["space"]["low_contrast_ids"]
    rev["pages"][0]["visual"]["attention_notes"] = ""
    with pytest.raises(ValueError, match="提示"):
        pro_images.verify_answers(actual, rev)


@pytest.mark.parametrize(
    "bad",
    [
        "blank",
        "onlywords",
        "duplicated",
        "missed",
        "short",
        "relation",
        "regurgitate",
        "out",
        "nan",
        "unknown",
        "unchecked",
        "copy",
        "tamper",
        "missing_plan",
        "removed_graphics",
        "stale",
        "pending",
        "wrong_order",
    ],
)
def test_must_observe_different_actual_regions(tmp_path, monkeypatch, bad):
    draft, jobs, art, out, rev = qa_data(
        tmp_path, monkeypatch, double=(bad == "pending")
    )
    ans = rev["pages"][0]["visual"]
    a, b = ans["points"]
    if bad == "blank":
        b["box_pct"] = [50, 83, 26, 9]
    if bad == "onlywords":
        b["box_pct"] = [10, 7, 25, 10]
    if bad == "duplicated":
        b["box_pct"] = a["box_pct"]
    if bad == "missed":
        ans["points"].pop()
    if bad == "short":
        b["seen"] = "好"
    if bad == "relation":
        ans["relationship"] = ""
    if bad == "regurgitate":
        ans["relationship"] = plan(example())["relation"]
    if bad == "out":
        b["box_pct"] = [30, 10, 90, 30]
    if bad == "nan":
        b["box_pct"] = [False, 10, 70, 30]
    if bad == "unknown":
        b["id"] = "not_here"
    if bad == "unchecked":
        ans["legible"] = False
    if bad == "copy":
        b["seen"] = a["seen"]
    if bad == "tamper":
        record = get(out / "actual.json")
        record["pages"][0]["visual"]["edge_grid"][0][0] += 5
        rev["observation_id"] = digest(record)
        write(out / "actual.json", record)
    if bad == "missing_plan":
        record = get(out / "actual.json")
        del record["visual_version"]
        rev["observation_id"] = digest(record)
        write(out / "actual.json", record)
    if bad == "removed_graphics":
        im = Image.new("RGB", (960, 540), "white")
        im.save(art / "s01.png")
        record = get(out / "actual.json")
        record["pages"][0]["sha256"] = sha(art / "s01.png")
        rev["observation_id"] = digest(record)
        write(out / "actual.json", record)
    if bad == "stale":
        Image.new("RGB", (960, 540), "red").save(art / "s01.png")
    if bad == "wrong_order":
        ans["points"].reverse()
    write(out / "review.json", rev)
    monkeypatch.setattr(
        pro_images,
        "render_selected",
        lambda *args: pytest.fail("Rejected pages must not render"),
    )
    with pytest.raises(ValueError):
        pro_images.assemble(draft, jobs, art, out, tmp_path / "release")
    assert not (tmp_path / "release").exists()


def test_prompt_cannot_be_replaced_by_generic_wallpaper(tmp_path, monkeypatch):
    draft, jobs, *_ = qa_data(tmp_path, monkeypatch)
    p = jobs / "s01.json"
    job = get(p)
    job["prompt"] = "风景和大标题"
    write(p, job)
    manifest = get(jobs / "job.json")
    manifest["files"]["s01.json"] = sha(p)
    write(jobs / "job.json", manifest)
    with pytest.raises(ValueError, match="画面计划"):
        pro_images.check_jobs(draft, jobs)


def test_whole_slide_embedded_when_checked(tmp_path, monkeypatch):
    draft, jobs, art, out, rev = qa_data(tmp_path, monkeypatch)
    write(out / "review.json", rev)

    def fake_render(f, path, *_):
        path.mkdir()
        (path / "001.png").write_bytes(Presentation(f).slides[0].shapes[0].image.blob)
        return "local_test"

    monkeypatch.setattr(pro_images, "render_selected", fake_render)
    res = pro_images.assemble(draft, jobs, art, out, tmp_path / "approved")
    assert res["pages"] == 1 and Path(res["file"]).is_file()


def test_warning_on_text_or_blank(tmp_path):
    data = validate(example())["slides"][0]
    im = Image.new("RGB", (960, 540), "white")
    canvas = ImageDraw.Draw(im)
    canvas.rectangle((100, 80, 400, 100), fill="black")
    read = [
        {
            "id": "R01",
            "text": "大标题没有其他图",
            "confidence": 0.99,
            "ocr_box_px": [99, 79, 302, 22],
        }
    ]
    result = pro_visual.image_signals(data, im, read)
    assert any("少数区域" in note for note in result["attention"])
    assert all(sum(row) == 0 for row in result["edge_grid"])
