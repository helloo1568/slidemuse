"""Check complete on-slide text, independently of the amount of artwork."""

import copy

import pytest
from case_content import example
from pro_common import digest, get, write
from pro_content import prepare, validate
from pro_images import check_jobs, verify_answers
from pro_words import explicit_short, profile, readback, statements, units


def metric(page):
    return validate({"slides": [page]})["text_density"][0]


def page_with_sparse_copy():
    page = example()["slides"][0]
    page["copy"] = [
        {"role": "evidence", "text": "高铁营业里程达到 4.8 万公里。"},
        {"role": "reason", "text": "车上时间只是通勤的一段。"},
    ]
    return page


def test_four_point_one_short_traffic_page_is_rejected():
    pg = page_with_sparse_copy()
    pg["copy"] += [
        {"role": "evidence", "text": "从家到车站，要花多长时间？"},
        {"role": "evidence", "text": "进站、安检和等车都要计时。"},
        {"role": "evidence", "text": "下车后，还要多久才能到单位？"},
        {"role": "reason", "text": "三段用时加上车程，才是实际通勤时间。"},
    ]
    result = validate({"slides": [pg]})
    assert not result["ok"] and not result["ready_for_images"]
    assert result["text_density"][0]["body_units"] < 50
    assert "120" in str(result["errors"])


@pytest.mark.parametrize(
    "key",
    [
        "source_refs",
        "speaker_notes",
        "visual_brief",
        "explanation",
        "core_message",
        "notes",
        "generation_prompt",
    ],
)
def test_hidden_words_cannot_replace_painted_copy(key):
    pg = page_with_sparse_copy()
    pg[key] = example()["slides"][0]["copy"][1]["text"]
    assert not validate({"slides": [pg]})["ok"]


@pytest.mark.parametrize("role", ["label", "unit", "title", "subheading", "小标题"])
def test_labels_cannot_replace_body(role):
    pg = page_with_sparse_copy()
    pg["copy"].append({"role": role, "text": example()["slides"][0]["copy"][1]["text"]})
    assert metric(pg)["body_units"] < 20
    assert not validate({"slides": [pg]})["ok"]


@pytest.mark.parametrize(
    "value",
    [
        "重复同一句话不能当作三条不同的事实。" * 15,
        "2024年123456789公里；2025年6543210件；" * 10,
        "第二天哪个时段的人流量更多？改用新的接驳方式究竟节省多少时间？" * 12,
        "下一步还需要关注很多方面的实际情况，意义重大。" * 12,
        "一" * 172,
        "2040年全国里程达到3200万公里。2041年全国里程达到3500万公里。" * 10,
    ],
)
def test_repetition_questions_or_numbers_do_not_unlock_generation(value):
    pg = page_with_sparse_copy()
    pg["copy"].append({"text": value, "role": "body"})
    assert not validate({"slides": [pg]})["ready_for_images"]


@pytest.mark.parametrize(
    "value",
    [
        None,
        False,
        1,
        "",
        "请做得更详细",
        "不要再只留数字",
        "只用插画体现内容",
        "字太少，别写短句",
        "不要极简",
        "视觉丰富",
        "keep the data precise",
        "不要写成只要标题的极简版",
        "只需要文字，不要插画",
        "不要把我的文字改成短句",
        "只要你核实这组数据，多写文字",
        "你在极简版里只有几个数字，信息密度低",
        "只留数字？",
        "极简风格",
        "以图为主",
        "精简装饰和边框",
        "图形原样保留",
        "minimal design",
        "a brief introduction with detailed text",
    ],
)
def test_no_silent_opt_out(value):
    assert not explicit_short(value)
    for name in ["brief", "visual"]:
        pg = page_with_sparse_copy()
        pg["density"] = {"mode": name, "user_request": value}
        assert not validate({"slides": [pg]})["ok"]


@pytest.mark.parametrize(
    "value",
    [
        "只放重点数字，极简",
        "只需要短标签",
        "只要这个标题，纯文字，不配图",
        "保留原文，不要扩写",
        "每页不超过50字",
        "Short labels only",
        "Use a concise version",
        "保留原文",
        "本次做极简版",
        "只留关键词",
    ],
)
def test_explicit_short_versions_stay_available(value):
    assert explicit_short(value)


def test_chinese_and_english_do_not_count_numbers_and_punctuation():
    assert units("雨季 3,200 次，12.5%") == 3
    assert units("Passenger service in 2024, 130.7%") == 6
    english = [
        {
            "id": "fact",
            "role": "evidence",
            "text": "Passengers waited beside the station entrance while the morning buses unloaded large groups together. A second entrance opened just before the busiest period and shortened the average queue for people arriving on those buses.",
        },
        {
            "id": "why",
            "role": "reason",
            "text": "The change reduced the time passengers spent outside without changing the timetable of the trains. A fair evaluation would compare mornings with similar numbers of passengers using the same entrance.",
        },
    ]
    item, errors = profile(english, "report", ["fact"], ["why"])
    assert not errors and item["body_units"] >= 120 and item["han_characters"] == 0


def test_approval_requires_real_body_not_just_one_long_claim():
    pg = example()["slides"][0]
    pg["copy"] = [{"role": "reason", "text": pg["copy"][1]["text"]}]
    assert not validate({"slides": [pg]})["ok"]


def test_monotone_boilerplate_does_not_pass_as_an_explanation():
    pg = page_with_sparse_copy()
    pg["copy"].extend(
        {
            "role": "reason",
            "text": f"本页将详细展开第{n}部分的业务增长情况，图中以明亮配色展示实际优化成效。",
        }
        for n in range(30)
    )
    assert not validate({"slides": [pg]})["ok"]


def test_readback_honors_wraps_but_not_omitted_analysis():
    slide = validate(example())["slides"][0]
    full = [{"text": item["text"]} for item in slide["items"]]
    readable = [
        [{"text": s} for item in full for s in (item["text"][:8], item["text"][8:])]
    ]
    assert readback(slide, readable)["coverage"] == 1.0
    assert not readback(slide, readable)["blocked"]
    for short in (full[:2], full[:2] * 20, [{"text": "10分钟 7分钟 " * 99}]):
        lost = readback(slide, [short])
        assert lost["blocked"] and lost["missing"]
        assert any(r["id"] == "t2" for r in lost["missing"])


def test_dropping_a_single_statement_is_reported():
    slide = validate(example())["slides"][0]
    data = copy.deepcopy(slide["items"])
    last = list(statements(data))[-1][1]
    data[-1]["text"] = data[-1]["text"].replace(last, "")
    result = readback(slide, [data])
    assert result["blocked"]
    assert result["missing"][0]["sentence"] == last


def test_manual_flags_cannot_release_a_page_without_body():
    page = {
        "id": "s03",
        "observed": [{"text": "7分钟"}],
        "difference": {"unexpected_attribution": []},
        "text_audit": {"blocked": True},
    }
    actual = {"pages": [page]}
    review = {
        "observation_id": digest(actual),
        "pages": [
            {
                "id": "s03",
                "checked_words": True,
                "checked_meaning": True,
                "no_extra_attribution": True,
                "checked_style": True,
                "notes": "仍然缺少整段上屏解释，测试人工勾选不能放行。",
            }
        ],
    }
    with pytest.raises(ValueError, match="完整正文"):
        verify_answers(actual, review)


def test_compiler_keeps_reading_order_even_if_diagram_is_reversed(tmp_path):
    doc = example()
    doc["slides"][0]["visual_plan"]["parts"].reverse()
    draft = tmp_path / "draft.json"
    jobs = tmp_path / "jobs"
    write(draft, doc)
    prepare(draft, jobs)
    job = get(jobs / "s01.json")
    prompt = job["prompt"]
    text = job["visible"]
    assert (
        "给正文保留整齐的段落空间" in prompt
        and "不能省略文字" in prompt
        and "图示承担解释" not in prompt
    )
    assert job["text_density"]["mode"] == "report"
    assert all(prompt.count(t) == 1 for t in text)
    assert [prompt.index(t) for t in text] == sorted(prompt.index(t) for t in text)
    job["text_density"]["mode"] = "brief"
    write(jobs / "s01.json", job)
    with pytest.raises(ValueError):
        check_jobs(draft, jobs)


@pytest.mark.parametrize("role", ["cover", "agenda", "closing", "section-divider"])
def test_structure_is_not_padded_with_filler(role):
    pg = page_with_sparse_copy()
    pg["role"] = role
    assert validate({"slides": [pg]})["ok"]
    assert metric(pg)["mode"] == "structure"
