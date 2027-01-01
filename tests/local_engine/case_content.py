import pytest
from pro_common import child, digest, get, safe_id, write
from pro_content import ASK, prepare, source_line, validate
from pro_gallery import explicit, valid_display
from pro_images import check_jobs, compare_copy, fragments, verify_answers


def example():
    return {
        "slides": [
            {
                "id": "s01",
                "title": "早高峰进站平均少等三分钟",
                "role": "content",
                "copy": [
                    {
                        "role": "evidence",
                        "text": "同一站点的平均等待从十分钟降至七分钟。",
                    },
                    {
                        "role": "reason",
                        "text": "变化只覆盖早高峰，还需要核实平峰是否受益。早班乘客在开门前集中到达，增开一条通道可以让队尾更快移动。平峰时多数通道本来就有空余，增加通道未必能继续缩短时间。运营人员应选取相同星期和时段，对照客流接近的日期，分别记录从排到队尾到通过闸机的时长。",
                    },
                ],
                "visual_brief": "两个相同起点的横条",
                "visual_plan": {
                    "kind": "comparison",
                    "relation": "两条并排的候车时间带从同一个零点出发，标出短条节省的部分。",
                    "parts": [
                        {
                            "id": "base",
                            "at": "上排",
                            "draw": "一段长条从零点伸到原来候车时间的终点。",
                            "refs": ["t1"],
                        },
                        {
                            "id": "after",
                            "at": "下排",
                            "draw": "短条展示新用时，右侧用括号标出早高峰省下的时间。",
                            "refs": ["t1", "t2"],
                        },
                    ],
                },
                "source_refs": ["内部表格XYZ-22", "https://example.invalid/"],
            }
        ],
        "content_approved": True,
        "content_authorization": "内部回归测试，明确委托内容。",
        "style": {
            "decision": "specified",
            "authorization": "指定蓝白极简风格。",
            "visual_spec": "蓝色正文与白底，标题留白。",
        },
    }


def test_materials():
    assert "发给我即可" in ASK and all(
        t not in ASK for t in ["路径", "本机", "保存", "上传后"]
    )


@pytest.mark.parametrize(
    "s",
    [
        "数据来源：年鉴",
        "来源: XYZ",
        "图片来源　样本",
        "Source: appendix",
        "资料出处：部门",
        "2024 · 来源：机关",
        "图源｜底图",
        "图 源 ： A",
        "SOURCES: A",
        "数据来源国家统计局",
        "数据来源",
        "出处 《内部表格》",
        "参考资料：乙",
        "取自：测试",
    ],
)
def test_source_hidden(s):
    data = example()
    data["slides"][0]["copy"].append({"text": s})
    assert source_line(s)
    assert not validate(data)["ok"]


@pytest.mark.parametrize(
    "s",
    [
        "2024 年底",
        "人民币，单位为万元",
        "年末数与累计数不能相加",
        "客流来源分布",
        "资金来源与用途",
        "平台来源构成",
        "范围截至 2025 年底",
    ],
)
def test_visible_unit_valid(s):
    assert not source_line(s)


def test_attribution_policy_has_no_implicit_opt_in():
    s = example()
    s["slides"][0]["copy"].append({"text": "来源：资料A", "role": "source"})
    for req in ("", "不写数据来源", None, True):
        s["attribution"] = {"show": True, "request": req}
        with pytest.raises(ValueError):
            validate(s)
    s["attribution"] = {"show": True, "request": "请在右下角标注来源"}
    assert validate(s)["ok"]


@pytest.mark.parametrize("field", ["visual_brief", "generation_prompt", "brief"])
def test_no_side_channel(field):
    data = example()
    data["slides"][0][field] = "页脚写上数据来源"
    assert not validate(data)["ok"]


def test_no_hidden_table_attribution():
    data = example()
    data["slides"][0]["elements"] = [{"kind": "table", "rows": [["来源：X"]]}]
    assert not validate(data)["ok"]


def test_no_data_dump_or_hidden_notes():
    page = example()["slides"][0]
    page.update(
        copy=[
            {"role": "evidence", "text": "19.1 万公里"},
            {"role": "reason", "text": "1750 亿件"},
            {"role": "reason", "text": "16.2 万公里"},
        ],
        speaker_notes="基于这些变化还要结合线路构成。",
    )
    assert not validate({"slides": [page]})["ok"]
    page["copy"] += [
        "本页说明我们已经取得的各方面成就",
        "数据口径统一，均为官方公开统计",
    ]
    assert not validate({"slides": [page]})["ok"]
    page["role"] = "cover"
    assert validate({"slides": [page]})["ok"]


def test_reason_needs_to_add_something():
    p = example()["slides"][0]
    p["copy"][1]["text"] = p["title"]
    assert not validate({"slides": [p]})["ok"]


def test_brief_authorization():
    p = {
        "title": "少等三分钟",
        "copy": ["10 分钟", "7 分钟"],
        "density": {"mode": "brief"},
    }
    assert not validate({"slides": [p]})["ok"]
    p["density"]["user_request"] = "只放重点数字，极简"
    assert validate({"slides": [p]})["ok"]


def test_claim_and_boundaries():
    d = example()
    assert validate(d)["ok"]
    d["slides"][0]["title"] = "通行效率指标汇总"
    assert not validate(d)["ok"]
    d["slides"][0]["copy"].append({"role": "claim", "text": "早高峰明显缩短等待时间"})
    assert validate(d)["ok"]
    d["slides"][0]["boundary"] = "仅限已观测车站"
    assert not validate(d)["ok"]


def test_separate_private_material_and_freeze_jobs(tmp_path):
    draft = example()
    spec = tmp_path / "任务.json"
    jobs = tmp_path / "jobs"
    write(spec, draft)
    prepare(spec, jobs)
    assert check_jobs(spec, jobs)["ok"]
    text = get(jobs / "s01.json")["prompt"]
    assert all(
        token not in text for token in ("XYZ", "example.invalid", "来源", "授权")
    )
    assert all(row["text"] in text for row in draft["slides"][0]["copy"])
    page = get(jobs / "s01.json")
    page["prompt"] += "改变指令"
    write(jobs / "s01.json", page)
    with pytest.raises(ValueError):
        check_jobs(spec, jobs)


def test_selection_cannot_skip_display(tmp_path):
    data = example()
    data["style"]["decision"] = "selected"
    write(tmp_path / "a.json", data)
    with pytest.raises(ValueError, match="真图"):
        prepare(tmp_path / "a.json", tmp_path / "out")


def test_reject_unconfirmed(tmp_path):
    data = example()
    del data["content_approved"]
    write(tmp_path / "a.json", data)
    with pytest.raises(ValueError, match="确认"):
        prepare(tmp_path / "a.json", tmp_path / "out")


@pytest.mark.parametrize(
    "value",
    [
        "已生成",
        "成功",
        "pass",
        "123.png",
        "D:\\文件夹\\成品.html",
        "没有显示",
        "没收到",
        "打开失败",
        "生成成功",
        "",
    ],
)
def test_no_fake_receipt(value):
    assert not valid_display("attached_png", value)


@pytest.mark.parametrize(
    "reply,n,truth",
    [
        ("没看到图，选2吗", 2, False),
        ("选第2套", 2, True),
        ("我选二", 1, False),
        ("看到了，第二个", 2, True),
        ("2或3", 2, False),
        ("再看看2", 2, False),
        ("我喜欢晨雾", 2, True),
        ("第四套", 4, True),
        ("02", 2, True),
        ("这四套里选第二套", 2, True),
        ("001", 1, False),
        ("我想看一下第一张", 1, False),
        ("没有收到图", 2, False),
        ("四个都不要", 4, False),
        ("换一个", 1, False),
        ("就它", 1, False),
    ],
)
def test_choice_reply(reply, n, truth):
    cards = [
        {"number": i + 1, "name": name}
        for i, name in enumerate(["黑金", "晨雾", "海风", "晴天"])
    ]
    assert explicit(reply, n, cards) == truth


def test_detect_extra_source_and_numeric_change():
    expected = [{"text": "营业里程 16.2 万公里"}]
    reads = [[{"text": s} for s in ["营业里程 16.7 万公里", "数据来", "源：某处"]]]
    result = compare_copy(expected, reads)
    assert result["numbers_missing"] == ["16.2"]
    assert result["unexpected_numbers"] == ["16.7"]
    assert result["unexpected_attribution"]
    reads = [[{"text": "来源：某处"}]]
    assert not compare_copy([{"text": "来源：某处"}], reads, True)[
        "unexpected_attribution"
    ]
    assert compare_copy([{"text": "来源：另一处"}], reads, True)[
        "unexpected_attribution"
    ]


def test_fragments_multi_column():
    assert fragments(
        "一套方案先对比再解释", ["一套方案", "其他列", "先对比", "其他列", "再解释"]
    )
    assert not fragments("5", ["25", "10.5"])
    assert not fragments("高速公路跨省联网", ["省内联网", "高速公路"])


def test_only_real_page_observations_work():
    item = {
        "id": "s01",
        "difference": {"unexpected_attribution": [], "missing": ["错误"]},
        "observed": [{"text": "原图实测"}],
    }
    data = {"pages": [item]}
    r = {
        "observation_id": digest(data),
        "pages": [
            {
                "id": "s01",
                "checked_words": True,
                "checked_meaning": True,
                "checked_style": True,
                "no_extra_attribution": True,
                "notes": "ok",
                "discrepancies": "",
            }
        ],
    }
    with pytest.raises(ValueError):
        verify_answers(data, r)
    r["pages"][0]["notes"] = "检查了真实图上的字和图标"
    with pytest.raises(ValueError):
        verify_answers(data, r)
    r["pages"][0]["discrepancies"] = "对照真实图片，机器误读了左边的单位"
    verify_answers(data, r)
    item["observed"] = [{"text": "新图片"}]
    with pytest.raises(ValueError):
        verify_answers(data, r)


@pytest.mark.parametrize(
    "name", ["x/../../a", "..", "CON", "NUL.txt", "a.", "LPT1", "COM2", "bad:name"]
)
def test_bad_identifiers(name):
    with pytest.raises(ValueError):
        safe_id(name)


def test_no_escape(tmp_path):
    with pytest.raises(ValueError):
        child(tmp_path, "../next.png")
