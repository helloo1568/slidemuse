"""Regression cases for per-page materials, duplicate art and selective review."""

from pathlib import Path

import pro_images
import pytest
from case_content import example
from case_visual import qa_data
from PIL import Image, ImageDraw
from pro_common import digest, get, sha, write
from pro_content import prepare, validate
from pro_visual import compare_art


def with_material():
    data = example()
    data["slides"][0]["visual_materials"] = [
        {
            "part": "after",
            "image": "私有截图.png",
            "focus": "右边蓝条的短端和左边对齐的起点",
        }
    ]
    return data


def test_evidence_is_local_tied_to_one_point_and_validated(tmp_path):
    draft = tmp_path / "case.json"
    data = with_material()
    write(draft, data)
    image = tmp_path / "私有截图.png"
    Image.new("RGB", (80, 60), "#19496a").save(image)
    jobs = tmp_path / "jobs"
    prepare(draft, jobs)
    info = get(jobs / "s01.json")
    assert info["visual_materials"][0]["sha256"] == sha(image)
    assert "参考图 1 用在下排" in info["prompt"]
    assert "私有截图" not in info["prompt"] and str(tmp_path) not in info["prompt"]
    assert "右边蓝条的短端" in info["prompt"]
    pro_images.check_jobs(draft, jobs)
    Image.new("RGB", (80, 60), "red").save(image)
    with pytest.raises(ValueError, match="参考图"):
        pro_images.check_jobs(draft, jobs)


@pytest.mark.parametrize(
    "value",
    [
        "x",
        None,
        [None],
        [{"part": "aa"}],
        [],
        "dup",
        "empty",
        "leak",
        "badpart",
        "noimage",
    ],
)
def test_references_must_be_real_and_specific(value):
    data = with_material()
    material = data["slides"][0]["visual_materials"]
    if value == "dup":
        material.append(material[0].copy())
    elif value == "empty":
        material[0]["focus"] = "参考原图"
    elif value == "leak":
        material[0]["focus"] = "source_refs 私人材料"
    elif value == "badpart":
        material[0]["part"] = "nowhere"
    elif value == "noimage":
        del material[0]["image"]
    else:
        data["slides"][0]["visual_materials"] = value
    assert validate(data)["ok"] == (value == [])


@pytest.mark.parametrize(
    "ref", ["../outside.png", "absent.png", "program.exe", "fake.png"]
)
def test_no_partial_jobs_on_missing_or_wrong_file(tmp_path, ref):
    data = with_material()
    data["slides"][0]["visual_materials"][0]["image"] = ref
    d = tmp_path / "inside"
    d.mkdir()
    Image.new("RGB", (40, 60)).save(tmp_path / "outside.png")
    (d / "program.exe").write_text("x")
    (d / "fake.png").write_text("bad")
    write(d / "case.json", data)
    with pytest.raises((ValueError, OSError)):
        prepare(d / "case.json", d / "jobs")
    assert not (d / "jobs").exists()


@pytest.mark.parametrize(
    "kind",
    [
        "full",
        "incomplete",
        "changed_art",
        "changed_prompt",
        "tampered",
        "copied_draw",
        "different_job",
        "partial",
    ],
)
def test_only_unchanged_fully_reviewed_pages_carry_forward(tmp_path, monkeypatch, kind):
    draft, jobs, art, old, answers = qa_data(
        tmp_path, monkeypatch, double=kind in ("partial", "different_job")
    )
    if kind == "incomplete":
        answers["pages"][0]["visual"]["legible"] = False
    if kind == "copied_draw":
        answers["pages"][0]["visual"]["points"][0]["seen"] = get(jobs / "s01.json")[
            "visual_plan"
        ]["parts"][0]["draw"]
    if kind == "tampered":
        answers["observation_id"] = "abc"
    if kind == "changed_art":
        with Image.open(art / "s01.png") as im:
            im.putpixel((0, 0), (0, 0, 0))
            im.save(art / "s01.png")
    if kind in ("partial", "different_job"):
        im = Image.new("RGB", (960, 540), "#100f12")
        ImageDraw.Draw(im).ellipse((140, 210, 610, 460), fill="gold")
        im.save(art / "s02.png")
    if kind in ("changed_prompt", "different_job"):
        data = get(draft)
        data["slides"][-1]["visual_brief"] = (
            "使用一条金色的括线标记两条末端之间的时间差"
        )
        write(draft, data)
        jobs = tmp_path / "jobs2"
        prepare(draft, jobs)
    write(old / "review.json", answers)
    saved = sha(old / "review.json")
    out = tmp_path / "checked"
    if kind == "tampered":
        with pytest.raises(ValueError, match="旧核对"):
            pro_images.image_check(draft, jobs, art, out, reuse=[old])
        assert not out.exists()
        return
    res = pro_images.image_check(draft, jobs, art, out, reuse=[old])
    valid = kind in ("full", "partial", "different_job")
    assert res["reused"] == (["s01"] if valid else [])
    assert res["needs_review"] == (
        ["s02"] if kind in ("partial", "different_job") else ([] if valid else ["s01"])
    )
    assert sha(old / "review.json") == saved
    assert get(out / "review.json")["pages"][0]["checked_words"] is valid


def test_background_reuse_is_question_not_automatic_rejection(tmp_path, monkeypatch):
    draft, jobs, art, old, answers = qa_data(tmp_path, monkeypatch, double=True)
    write(old / "review.json", answers)
    (art / "s02.png").write_bytes((art / "s01.png").read_bytes())
    out = tmp_path / "new"
    res = pro_images.image_check(draft, jobs, art, out, reuse=[old])
    assert res["similar_art"] == {"s01": ["s02"], "s02": ["s01"]}
    assert not res["reused"]
    assert "遮字后的画面相似" in Path(res["visual_review"]).read_text(encoding="utf8")
    page = get(out / "actual.json")["pages"][0]
    data = {"pages": [page], "visual_version": 1}
    answers["observation_id"] = digest(data)
    answers["pages"][0]["visual"]["attention_notes"] = ""
    with pytest.raises(ValueError, match="重复"):
        pro_images.verify_answers(data, answers)
    answers["pages"][0]["visual"]["attention_notes"] = (
        "两行是有意回顾上一页的对照基准。"
    )
    pro_images.verify_answers(data, answers)


def test_comparison_excludes_words_and_plain_colour():
    history = []
    for n in range(5):
        img = Image.new("RGB", (960, 540), "white")
        if n < 3:
            d = ImageDraw.Draw(img)
            for x in range(20, 900, 65):
                d.ellipse((x, 140, x + 35, 410), fill="#015663" if n < 2 else "#ac6546")
            d.rectangle((90, 25, 100 + 100 * n, 65), fill="black")
        row = {
            "id": str(n),
            "sha256": str(n),
            "observed": [{"ocr_box_px": [40, 10, 470, 100]}],
        }
        compare_art(row, img, history)
    assert [t[0].get("similar_pages") for t in history] == [
        ["1"],
        ["0"],
        None,
        None,
        None,
    ]
