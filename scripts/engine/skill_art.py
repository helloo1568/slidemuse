"""Coordinate the selected design across the six-up preview, full-page prompts and native text."""

from __future__ import annotations

import re

GOLD = re.compile(
    r"红金|金红|黑金|鎏金|香槟金|烫金|金箔|金属金|金色题字|gold foil", re.IGNORECASE
)
DARK_RED = re.compile(
    r"(?:深红|暗红|酒红|绛红|中国红|正红|枣红|朱红|红色)[^，。；]{0,13}(?:底色|底纹|背景|底)|红金[^，。；]{0,7}(?:红底|深色底)|红底金字"
)
DISPLAY = {
    "cover",
    "封面",
    "section-divider",
    "过渡",
    "section",
    "closing",
    "结束",
    "结尾",
    "封底",
}
ART_REQUEST = re.compile(
    r"艺术字|艺术标题|字标|定制(?:题字|字形)|题签|字效|美术字|word\s*art|lettering",
    re.IGNORECASE,
)
STOP = re.compile(
    r"(?:实色无特效|无特效|无装饰|朴素标题|极简纯文字|原样保留标题|常规标题|标题(?:只用|用|保持)?(?:常规|简洁|普通|纯色|实色|素字)|"
    r"(?:避免|禁止|不用|不想要|不做|不要|不加|无需|不需要|去掉|取消|不使用|不允许|禁用|杜绝|不带|不采用|不要用|别用|不得|拒绝)"
    r"(?:任何|全部|所有|花哨的?|复杂的?)?(?:标题)?(?:渐变|阴影|描边|投影|装饰|艺术字|艺术标题|题字|字效|立体字|金属字|特效|书法)|"
    r"no (?:effects?|word\s*art|decorative)|plain (?:text|heading|title))",
    re.IGNORECASE,
)
# Keep a numeric emphasis attached to a complete number, range and unit.
MEASURE = re.compile(
    r"(?<![\d.])[+−-]?\d+(?:[.,]\d+)*(?:\s*[~～–—\-至]\s*[+−-]?\d+(?:\.\d+)?)?\s*(?:亿|万)?"
    r"(?:摄氏度|平方米|千瓦时|个百分点|小时|分钟|公里|千米|个月|万元|亿元|公斤|年|月|天|秒|元|倍|%|％|℃|(?:km|kg|ms|min)\b)",
    re.IGNORECASE,
)


def named_face(phrase, title, names):
    """Use the first installed alternative in the author's order, including longer family aliases."""
    from pro_type import canonical, option

    matches = sorted(
        (phrase.casefold().find(n.casefold()), -len(n), n)
        for n in names
        if n.casefold() in phrase.casefold()
    )
    if len(matches) < 2:
        return matches[0][-1] if matches else ""
    end = -1
    candidates = []
    for start, _, name in matches:
        if start < end:
            continue
        end = start + len(name)
        candidates.append(name)
    return next(
        (n for n in candidates if option([canonical(n)], title, True)), candidates[0]
    )


MOTIFS = (
    (
        r"轨道|铁路|交通|航运|出行|物流|通勤|车站|高铁",
        "横画末端沿路线方向舒展，笔画间的空隙呼应路径的转折",
    ),
    (
        r"生态|植物|绿色|农业|自然|森林|生物|环保",
        "撇捺收尖，笔画弧度呼应叶脉，字腔保留自然的开合",
    ),
    (
        r"海洋|江河|水利|河流|湖泊|航道|港口",
        "以宽缓起伏处理笔画收势，主横延展，保留水平方向的节奏",
    ),
    (
        r"医学|医疗|护理|健康|医院|患者|康复",
        "使用开阔字腔和圆滑内角，笔端克制，不在字形内插入图标",
    ),
    (
        r"智能|数据|网络|机器人|芯片|航天|算法|计算|工程",
        "横竖对齐隐形网格，统一内角半径和切面，保留细小笔画的间隙",
    ),
    (
        r"历史|文化|非遗|诗词|古建|书法|博物",
        "参考刻印的轻重变化，起笔与收锋呼应，避免做旧损伤笔画",
    ),
)


def motif(title):
    return next((s for p, s in MOTIFS if re.search(p, title)), "")


def emphasis(text):
    # Never create a slogan or paraphrase the title. Return offsets in the approved string.
    parts = list(re.finditer(r"[^，,、：:。？?！!；;\n]+", text))
    measures = list(MEASURE.finditer(text))
    if measures:
        match = next(
            (m for m in reversed(measures) if not m[0].endswith(("年", "月"))),
            measures[-1],
        )
        return [match.start(), match.end()]
    if len(parts) > 1:
        for part in parts:
            phrase = part[0].strip()
            if 2 <= len(phrase) <= 8 and not re.search(r"[\d%％]", phrase):
                start = part.start() + len(part[0]) - len(part[0].lstrip())
                return [start, start + len(phrase)]
    for pattern, _ in MOTIFS:
        match = re.search(pattern, text)
        if match and len(text) > 8:
            return [match.start(), match.end()]
    return None


def design(choice, title, look, settings, compact, numeric, forbidden):
    """Add one selective treatment. Never use the image subject as a request for ornate text."""
    from pro_type import EFFECTS

    role = choice["role"]
    kind = choice["kind"]
    display = role in DISPLAY
    if (
        forbidden
        or not choice["available"]
        or STOP.search(look)
        or settings.get("effect", "auto") == "none"
        or settings.get("title_style", "auto") == "plain"
    ):
        if forbidden or STOP.search(look):
            choice.update(effect="none", effect_name=EFFECTS["none"])
        return choice
    gold = bool(GOLD.search(look))
    custom = bool(ART_REQUEST.search(look))
    competition = bool(re.search(r"国赛|大赛答辩|赛事路演|竞赛路演|大赛路演", look))
    artistic = kind in {"brush", "poster", "rounded", "tech"}
    from skill_layout import unbroken

    values = list(unbroken(title))
    if (
        len(values) == 1
        and len(title) > 8
        and role not in DISPLAY
        and title.strip() != values[0][0]
        and choice.get("effect") in ("none", None)
        and not re.search(
            r"单色|黑白|同色|不(?:用|要|做)强调|不突出|不变色|不分色", look
        )
    ):
        choice["accent_range"] = list(values[0].span())
        choice["lettering"] = (
            "只在标题原位用主题强调色突出这一组数值和单位，保留原字形与句序，不重复题字"
        )
        return choice
    if not (gold or custom or competition or artistic):
        return choice
    # Do not override a chosen title effect. Apply an accent only to existing text.
    headline = display and compact and not numeric
    short = compact and not numeric and (custom or artistic)
    long_closing = (
        role in {"closing", "结尾", "结束", "封底"}
        and not numeric
        and len(title) <= 22
        and "\n" not in title
    )
    if not (headline or short or (long_closing and (gold or custom))):
        span = emphasis(title)
        if (
            span
            and (gold or custom or competition)
            and len(title) > 8
            and title.strip() != title[span[0] : span[1]]
        ):
            treatment = "题头沿用主标题的字骨和端点。只在原位给一个完整短语或数值连单位换成主题强调色，保持平直可辨；不添加、替换或重复标题文字"
            choice["accent_range"] = span
            choice["lettering"] = treatment
            choice["reason"].append("只突出原文中的一组关键词或量值，保持整句易读")
        return choice
    if kind == "brush":
        detail = "用行笔的轻重、提按与飞白做题字，起笔厚实、收笔露锋，字间有呼应，连笔不跨字、不破坏偏旁"
        effect = "none"
    elif kind == "rounded":
        detail = "把圆润笔端和宽字腔做成统一的手绘字标，转角圆而饱满，保留字间空隙"
        effect = "outline"
    elif kind == "tech":
        detail = "设计几何标题字，统一转角切面与笔画端点，水平笔画微向外延伸，字腔敞开，不切断笔画"
        effect = "outline"
    elif kind == "poster":
        detail = "用紧凑的粗笔画形成海报字标，重心略高，起收笔用同一斜切角，字面有张力且不挤连"
        effect = "shadow"
    elif kind == "editorial":
        detail = "按宋体骨架定制题字，横画两端收成锋角，厚竖与撇捺形成轻重对照，主笔舒展，留出明亮字腔"
        effect = "gradient" if gold else "shadow"
    else:
        detail = (
            "用有辨识度的标题字，主笔加厚，统一末端斜切角，按字形微调间距，保持轮廓清楚"
        )
        effect = "shadow"
    if display:
        detail += "。首尾字呼应，用字形本身建立视觉重心，和主视觉共用构图轴线"
        theme = motif(title)
        if theme and not choice.get("custom"):
            detail += "。保持既定字体，仅在笔形允许时" + theme + "，不添加字外符号"
    else:
        detail = "只在短题头延续封面笔形，收敛装饰，不重新设计一套字体"
        effect = "none"
    if gold and display and kind != "brush":
        effect = "gradient"
    if (
        choice["effect"] == "none"
        and settings.get("effect", "auto") == "auto"
        and effect != "none"
    ):
        choice.update(effect=effect, effect_name=EFFECTS[effect])
    if gold and display and choice["effect"] == "gradient":
        if DARK_RED.search(look) or re.search(r"黑底金字|黑色背景|深色底|深蓝底", look):
            detail += "。字面上缘亮象牙金，下缘沉香槟金，沿笔锋呈细腻烫金质感，不堆厚立体边或过曝光晕"
            choice["gold_stops"] = ["#FFF2CA", "#E3AE59"]
        else:
            detail += "。用明暗两层金色表现烫金质感，与衬底拉开明度差，不遮挡字口"
    if long_closing and not compact:
        detail = (
            "呼应封面笔锋与字面质感，舒展排成一句，保持字距均衡，不弯曲长句。" + detail
        )
    choice["lettering"] = detail
    choice["reason"].append(
        "短题字突出字形和笔势" if compact else "结尾呼应封面字形，保留原句"
    )
    return choice


def instruction(choice, title):
    text = choice.get("lettering", "")
    if not text:
        return ""
    span = choice.get("accent_range")
    if span and span[1] <= len(title):
        # Refer to offsets, not repeated copy that the generator might print twice.
        text += f"（按标题原文第 {span[0] + 1} 至 {span[1]} 个字符，含空格计数）"
    return text + "。"


def red_palette(look, brief):
    if not GOLD.search(look) or not DARK_RED.search(look + "。" + brief):
        return None
    if re.search(
        r"(?:白色|暖白|米白|纯白|浅色)(?:底|背景)|(?:避免|不要|不用|不采用)(?:使用)?(?:红|深红|红金)",
        look + "。" + brief,
    ):
        return None
    return {
        "paper": "#620E16",
        "ink": "#FFF3DA",
        "title": "#FFEDC1",
        "sub": "#F7D394",
        "accent": "#FFD279",
    }
