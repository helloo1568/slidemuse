"""The short option requires an actual instruction about the amount of visible copy."""

import pytest
from case_content import example
from pro_content import validate
from pro_words import explicit_short, policy


@pytest.mark.parametrize(
    "message",
    [
        "你难道没有吸收其他开源项目吗，这些项目是这样让你写短文字的吗",
        "我说的数据密度低，是每一页生图的图片信息密度低",
        "信息密度低是指你每页只有寥寥几个数字，文字信息密度低",
        "我是让你写短文字的吗",
        "谁叫你只写数字",
        "为什么每页只放几个数字",
        "短文案太空了",
        "短文字有必要吗",
        "你用了短标签，读者怎么知道发生了什么",
        "没有要求写短文字",
        "我没让你只写数字",
        "并没有说要少字",
        "为什么你非得写短句呢",
        "这是一份简洁版的错误样例",
        "不要再这样做了，短标签和几个数字不够",
        "不是让你只写数字，为什么又用了短标签",
        "不是让你用极简版，文字要完整",
        "原本的要求是“只放数字”。现在要把比较和前因后果讲明白",
        "以前只写数字，我希望现在补充前后对比",
        "现在每页只有标题和几个数字",
        "别只写几个数字，补充案例",
        "这么少字怎么看明白",
        "请把短句改成完整的段落",
        "能不能别再少写字",
        "段落里多用短句，所有内容都得保留",
        "句子写短些，正文量保持不变",
        "每页都要有充分的说明，短句更好读",
        "正文需要保留完整，图片改成极简版",
        "只保留标题的颜色，正文内容不动",
        "风格选极简版，下面是我给的完整文案",
        "画面要干净，极简版",
        "请使用极简版式",
        "请做极简版的封面",
        "封面只留标题，正文详写",
        "只要你核实这组数据",
        "请不要更改图中标题的字形",
        "希望关键词多些，别只留关键词",
        "图里的装饰要减少",
        "讲稿只留关键词",
        "说话时用短句",
        "画面要精简，不要动正文",
        "为什么给我的是这种 PPT，短文字",
        "每页 180 至 240 字，不超过 240 字",
        "少字，正文详细说明",
        "只想知道是怎么做成极简版的",
        "Why just short labels",
        "I never asked for a brief version",
        "Did I ask for short labels only",
        "The layout should be minimal. Keep every paragraph.",
        "Use a brief version of the logo.",
        "Not this. Short labels only?",
        "Don't use short labels.",
        "The old 'short copy' option loses the analysis.",
    ],
)
def test_comment_or_look_is_not_consent(message):
    assert not explicit_short(message)
    for mode in ("visual", "brief"):
        selected, issues = policy({"mode": mode, "user_request": message}, False)
        assert selected == "report" and issues


@pytest.mark.parametrize(
    "message",
    [
        "只用短标签和数字",
        "只写关键词",
        "仅保留三个要点",
        "本次做极简版。",
        "帮我做一个精简版",
        "请把正文精简一点",
        "文字少一点",
        "正文少写一点字",
        "要图多字少",
        "我只要重点数字",
        "这页只保留标题",
        "只放重点数字，极简",
        "每页不超过 50 字",
        "每页最多三句话",
        "请帮我把每一页内容精简一下",
        "请只保留三个小标题",
        "讲稿要详细，页面只留关键词",
        "正文要简短一点",
        "文字尽量少",
        "减少文字",
        "原文照排",
        "照原文保留",
        "请保留原文，不要扩写。",
        "不改动原文",
        "这次只保留短标签和读数，给我极简版。",
        "请只保留关键词，其他内容放在讲稿里",
        "请采用极简风格，正文只放关键数字",
        "请把这页写成短文案",
        "Use a concise version",
        "Short labels only.",
        "Please use short labels.",
        "Keep it short.",
        "Please keep the original text verbatim.",
    ],
)
def test_explicit_request_for_less_copy(message):
    assert explicit_short(message)


@pytest.mark.parametrize("mode", ["visual", "brief"])
def test_question_with_no_punctuation_cannot_skip_a_real_slide(mode):
    page = example()["slides"][0]
    page["copy"] = [{"role": "evidence", "text": "2024 年 55 分钟"}]
    page["density"] = {
        "mode": mode,
        "user_request": "这些项目是这样让你写短文字的吗",
    }
    result = validate({"slides": [page]})
    assert not result["ready_for_images"]
    assert result["text_density"][0]["mode"] == "report"
    assert "正文不足" in str(result["errors"])
