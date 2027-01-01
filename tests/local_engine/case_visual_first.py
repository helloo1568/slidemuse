import pytest
from case_content import example
from pro_common import get, write
from pro_content import prepare, validate
from pro_images import check_jobs


def short_copy():
    data = example()
    pg = data["slides"][0]
    pg["density"] = {
        "mode": "visual",
        "user_request": "这次只保留短标签和读数，给我极简版。",
    }
    pg["copy"] = [
        {"role": "evidence", "text": "加车前 10 分钟"},
        {"role": "evidence", "text": "加车后 7 分钟"},
    ]
    pg["visual_plan"]["parts"][1]["refs"] = ["t2"]
    return data


def test_short_visual_copy(tmp_path):
    data = short_copy()
    write(tmp_path / "draft.json", data)
    prepare(tmp_path / "draft.json", tmp_path / "jobs")
    check_jobs(tmp_path / "draft.json", tmp_path / "jobs")
    call = get(tmp_path / "jobs/s01.json")
    assert "图示承担解释" in call["prompt"] and len(call["visible"]) == 3
    del data["slides"][0]["density"]
    assert not validate(data)["ok"]


@pytest.mark.parametrize(
    "bad",
    [
        "no_subject",
        "no_evidence",
        "only_one",
        "no_plan",
        "no_claim",
        "uncounted_boundary",
    ],
)
def test_short_visual_copy_requires_concrete_contrast(bad):
    data = short_copy()
    pg = data["slides"][0]
    if bad == "no_subject":
        pg["copy"] = [
            {"role": "evidence", "text": "10万公里"},
            {"role": "evidence", "text": "7万公里"},
        ]
    if bad == "no_evidence":
        pg["copy"] = [
            {"role": "label", "text": "车站外面"},
            {"role": "label", "text": "车站里面"},
        ]
    if bad == "only_one":
        pg["visual_plan"]["parts"][1]["refs"] = ["t1"]
    if bad == "no_plan":
        del pg["visual_plan"]
    if bad == "no_claim":
        pg["title"] = "数据汇总"
    if bad == "uncounted_boundary":
        pg["boundary"] = "只能比较工作日"
    assert not validate(data)["ok"]


def test_visual_labels_can_be_separate_from_measures():
    s = short_copy()
    pg = s["slides"][0]
    pg["copy"] = [
        {"role": "label", "text": "加车前"},
        {"role": "evidence", "text": "10 分钟"},
        {"role": "label", "text": "加车后"},
        {"role": "evidence", "text": "7 分钟"},
    ]
    for part, refs in zip(
        pg["visual_plan"]["parts"], [["t1", "t2"], ["t3", "t4"]], strict=True
    ):
        part["refs"] = refs
    assert validate(s)["ready_for_images"]
