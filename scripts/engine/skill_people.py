"""Apply the user's people choice to illustration directions only, never to slide copy."""

from __future__ import annotations

import re

DEFAULT = (
    "默认不生成人物。只画与原文对应的实物、环境、图表或成果。"
    "前景、背景、屏幕、倒影和图标均不得新增人物、人脸、头像、剪影、背影、手或其他身体局部。"
    "正文中的姓名、职务和动作只作文字保留。团队页用工作成果代替肖像。"
    "参考图中的人不作仿画依据，指定保留的原照片仅原样使用。"
)
ALLOW = "仅按用户明确要求绘制本页指定的人物，不额外添加人物。"
# Only the host may record a direct user instruction here. Page choices take
# precedence over deck defaults. No inference from names, roles or reference art.
SUBJECT = re.compile(
    r"人(?:物|像|脸|形|群|员|体|影|头|手)|肖像|头像|人偶|真人|半身照|合影|合照|全身照|证件照|写真|"
    r"背影|侧脸|正脸|面孔|手部|双手|握手|手持(?!式)|手拿|手指|手臂|手掌|手套|半身|握着|穿着|佩戴|身穿|"
    r"戴安全帽|操作员|工程师|工作人员|负责人|维修工|工匠|小朋友|职员|讲师|教授|病人|运动员|家长|"
    r"观众|志愿者|游客|驾驶员|新娘|小孩|技术员|工人|检验员|装配员|库管|巡检员|乘客|行人|路人|"
    r"顾客|老师|教师|学生|孩子|儿童|医生|护士|男孩|女孩|男士|女士|男性|女性|青年|老人|选手|员工|同事|"
    r"同学|成员|团队照|工作照|模特|卡通人|小人|讲解员|主讲人|站在台上|走上台|同框合拍|"
    r"(?:画|加|放|有|出现|配)(?:一?个|几位|一群)?人(?!工|民|才|事|口|力)|"
    r"(?:服务商|供货商|客户|团队|代表|同伴).{0,12}(?:演示|讲解|签约|合拍|演讲|讨论|洽谈|交流)|"
    r"[一二两三四五六七八九十多几单双\d]+(?:名|个|位)?人(?!民|工智能)|"
    r"\b(?:humans?|people|person|men|man|woman|women|portraits?|faces?|hands?|engineers?|workers?|students?|children|avatars?)\b",
    re.IGNORECASE,
)

EXCLUDE = re.compile(
    r"[?？]|是否|能否|可以吗|吗[。！]?$|没|不(?!同)|别(?!致)|无[人需须]|禁止|避免|去掉|删除|移除|去除|取消|"
    r"原样|保留|写一|写出|文案|正文|名单|名册|简历|姓名|分工|职务|沿用|复用|还原|现有|提供的|参考图|模板|照片原件|"
    r"\b(?:no|not|never|without|remove|avoid|keep|preserve|original)\b",
    re.IGNORECASE,
)
ASK = re.compile(
    r"画(?!面|风)|绘制|绘出|插入|添加|加入|加上|配上|放[上入]|需要|要有|生成|呈现|出镜|入镜|出场|出现|展示|请用|可以有人|"
    r"(?:要|加|放|配|用)(?:[一二三两四五六七八九十\d]?[位个名张幅组])?(?:真人|人像|人形|人物|头像|合影|肖像|工程师|医生|教师|学生|老师|工人|小人)|"
    r"\b(?:show|draw|depict|include|add|generate|illustrate|create)\b",
    re.IGNORECASE,
)


def authorized(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if (
        not value
        or EXCLUDE.search(value)
        or not (SUBJECT.search(value) and ASK.search(value))
    ):
        return ""
    return value


def rule(request):
    return (
        ALLOW + "用户指定的画面要求（不印字）「" + request + "」"
        if request
        else DEFAULT
    )


def scenery(text, fallback=""):
    """Keep independent non-figure directions, including palette and proportions."""
    if not SUBJECT.search(text):
        return text
    retained = []
    for part in re.split(r"[，,。；;\n]+", text):
        part = part.strip()
        if not part:
            continue
        if not SUBJECT.search(part):
            retained.append(part)
            continue
        objects = re.findall(
            r"仪表|仪器|振动仪|测振仪|电机|传感器|测点|探头|显示器|屏幕|波形|曲线|电脑|终端|电路板|样机|"
            r"试验台|工作台|实验台|台架|控制台|机床|机柜|车间|生产线|站台|车厢|教室|黑板|讲台|量规|记录表|交接单|"
            r"设备清单|合同|投影幕|[A-Z]+[0-9]+",
            part,
        )
        if objects:
            retained.append("、".join(dict.fromkeys(objects)) + "的细节")
    return "，".join(retained) or fallback


_MAIN = re.compile(
    r"(?:女孩|男孩|少女|男生|女生|女性|男性|人物|人像|肖像|模特|真人|人脸|妇女|老师|学生|儿童|小孩|女士|男士|姑娘)"
    r"|\b(?:woman|man|person|portrait|girl|boy)\b",
    re.IGNORECASE,
)
_CENTRE = re.compile(
    r"主体|主视觉|主角|居中|中央|中心|正中|半身像|占.{0,3}(?:大半|一半)|视觉焦点|主景|头像为主|cent(?:er|re)|hero",
    re.IGNORECASE,
)
_NO = re.compile(
    r"不要(?:画|加|放|留|保留|出现|有|生成)?|不(?:用|留|画|加|要|保留|出现|需要|含|再|允许)|去掉|删除|去除|移除|拿掉|省略|取消|禁止|换成|改成|换掉|替换|避免|"
    r"无人物|无人像|不带人|别(?:加|画|留|放|保留|出现)|\b(?:omit|remove|replace|no|without|exclude|do not)\b",
    re.IGNORECASE,
)
_KEEP = re.compile(
    r"保留|留下|留着|照旧|沿用|维持|不要换掉|不要去掉|不要删|别动|不换|不变|照原图|依旧用|\b(?:preserve|keep|retain)\b",
    re.IGNORECASE,
)


def person_kind(frame):
    """Use the observed role of the reference, never the topic or slide copy."""
    if not frame:
        return "none"
    if "person" in frame:
        if frame["person"] not in ("none", "incidental", "subject", "photo"):
            raise ValueError(
                "person 仅标注实际参考画面中的 none、incidental、subject 或 photo"
            )
        return frame["person"]
    desc = frame.get("layout", "")
    for part in re.split(r"[，,。；;\n]", desc):
        if (
            _MAIN.search(part)
            and _CENTRE.search(part)
            and not _NO.search(part)
            and not re.search(
                "不是主体|非主体|不居中|人形图标|路人|点缀|背景人物|配角", part
            )
        ):
            return "photo" if re.search("照片|真人|写真|实拍", part) else "subject"
    return "none"


def _reply(value, *, direct=False):
    if value is False:
        return "replace"
    if not isinstance(value, str):
        return ""
    answer = re.sub(
        r"^(?:我)?还是(?=想|要|保留|换成)", "", value.strip().strip("。！! ")
    )
    if not answer or re.search(
        r"[?？]|是否|能否|可否|吗|要不要|还没决定|待定|先不定|不确定|还是|(?:保留|留着).{0,6}(?:或|／|/)(?:者)?(?:换|替|去|删)",
        answer,
    ):
        return ""
    if direct:
        if answer in ("保留", "保留原人物", "保留人物", "留着", "用原人物", "原样保留"):
            return "keep"
        if answer in (
            "不保留",
            "不要",
            "不用",
            "去掉",
            "换掉",
            "用其他主体",
            "换成非人物主体",
        ):
            return "replace"
    verdict = ""
    for part in re.split(r"[，,。；;！!\n]", answer):
        if not (
            _MAIN.search(part)
            or SUBJECT.search(part)
            or (direct and re.match(r"^(?:换成|改成|换为|用别的|不要人|不画人)", part))
        ):
            continue
        if re.search(
            r"(?:不(?:要|用|需要)|别)(?:去掉|删掉|删除|移除|换掉|替换|拿掉|动)(?:这|原|掉|那个|图中|参考图中的)*",
            part,
        ) and _MAIN.search(part):
            verdict = "keep"
        elif re.search(
            r"(?:换成|改成|换为|替换成)(?:原来|原有|插画里|原图中|参考图中|的|居中|那个|这个|一位|一个)*(?:女孩|少女|男孩|人物|人像)",
            part,
        ):
            verdict = "keep" if direct else ""
        elif _NO.search(part):
            verdict = "replace"
        elif (
            (keep := _KEEP.search(part))
            and (human := _MAIN.search(part))
            and not re.search(
                r"配色|画风|纸纹|布局|构图|版式|字体|标题|原文|花边|边框|相框|居中|留白|位置|背景|文案",
                part[min(keep.end(), human.end()) : max(keep.start(), human.start())],
            )
        ):
            verdict = "keep"
        elif authorized(part):
            verdict = "draw"
    return verdict


def _about_this_page(part, slide):
    from skill_reference import purpose

    role = purpose(slide)
    return not (
        ("封面" in part and role != "cover")
        or ("目录" in part and role != "agenda")
        or (re.search("章页|章节页", part) and role != "section-divider")
        or (re.search("序言|前言", part) and role != "preface")
        or re.search(r"第.{1,5}页|内页|仅此页|这一页", part)
    )


def stated_subject(style, slide):
    """A single image can carry its role in the user's explicit layout instruction."""
    for part in re.split(r"[，,。；;！!\n]", str(style.get("authorization", ""))):
        if _about_this_page(part, slide) and person_kind({"layout": part}) == "subject":
            return True
    return False


def page_choices(text, slide):
    for part in re.split(r"[，,。；;！!\n]", str(text)):
        if _about_this_page(part, slide) and (choice := _reply(part)):
            yield choice, part


def subject_choice(spec, page, slide, frame):
    """Resolve a page-local decision only for a dominant figure in a matched layout."""
    kind = person_kind(frame)
    if kind not in ("subject", "photo"):
        return ""
    style = spec.get("style") or {}
    # A per-page answer is stronger than a deck-wide setting. Only an explicit
    # instruction about the figure may override the normal no-people rule.
    for obj, key in (
        (page, "people_reply"),
        (page, "people_request"),
        (spec, "people_request"),
    ):
        if key in obj and obj[key] is not None and obj[key] != "":
            answer = _reply(obj[key], direct=key == "people_reply")
            if answer:
                return "original" if kind == "photo" and answer == "keep" else answer
            return "ask"
    answer = ""
    from skill_reference import updates

    for text in [style.get("authorization", ""), *updates(style)]:
        for choice, _ in page_choices(text, slide):
            answer = choice
    if answer == "draw":
        # A request for a new drawing still needs the full scoped people_request.
        return "ask"
    if answer == "keep" and kind == "photo":
        return "original"
    return answer or "ask"


def frame_words(text, decision):
    """Keep measured geometry around a figure even if the user replaces that figure."""
    if decision == "keep":
        return text
    text = re.sub(
        r"(?:金发|黑发|长发|短发|侧脸|身穿.{1,8}的|穿.{1,8}的)(?=女孩|男孩|人物|女性|男性|少女|姑娘)",
        "",
        text,
    )
    value = _MAIN.sub("指定照片" if decision == "original" else "主题物件", text)
    return scenery(value)


def subject_rule(request, decision=None):
    if decision == "keep":
        return (
            "仅保留用户指定的参考插画中原有人物的主体地位和人物类型，按这页内容另画。"
            "不能换成动物、器物或其他主角，不增加旁人。真实人物照片只用提供的原件。"
        )
    if decision == "original":
        return (
            "本页保留实拍人物，原照片仅用指定原件，保留其画幅与主体位置。禁止画出或改写人脸，"
            "不要新增人物。为原件留好原比例的干净照片区，合成后核对原件。"
        )
    if decision == "replace":
        return DEFAULT + "保留构图和视觉重心，以符合文意的非人物主体替代参考人物。"
    return rule(request)


def apply_to_slide(slide, spec, page):
    from skill_reference import frame_for

    style = spec.get("style")
    frame = frame_for(style, slide) if isinstance(style, dict) else {}
    decision = subject_choice(spec, page, slide, frame)
    if decision:
        slide["reference_person"] = decision
    request = authorized(page.get("people_request", spec.get("people_request")))
    if decision == "draw" and not request:
        request = authorized(page.get("people_reply"))
        if not request:
            slide["reference_person"] = decision = "ask"
    if request and decision in ("", "draw"):
        slide["people_request"] = request
        return
    plan = slide.get("visual_plan")
    if decision == "keep":
        # A prior illustrative substitute is not a user instruction. Replace only
        # an automatic lead illustration; never change printed text or an original.
        if plan and not slide.get("visual_materials") and plan["kind"] == "overview":
            single = len(plan["parts"]) == 1
            replaced = False
            parts = []
            for part in plan["parts"]:
                lead = (
                    single
                    or part["id"] in {"hero", "subject", "main"}
                    or "主角" in part["at"]
                )
                if lead and not _MAIN.search(part["draw"]):
                    part = dict(
                        part,
                        at="参考图主体位置",
                        draw="保留原参考插画人物，按本页内容设计动作和周围物件。",
                    )
                    replaced = True
                parts.append(part)
            if replaced:
                slide["visual_plan"] = dict(
                    plan,
                    parts=parts,
                    relation="参考人物与本页原文相呼应，以原画面重心串联本页。",
                )
        return
    if not plan:
        return
    # Work on the validated view. Preserve the user's draft, original assets,
    # text, references, order and geometry for checking and restoration.
    clean = dict(
        plan, relation=scenery(plan["relation"], "用对应的实物与场景呈现各段关系")
    )
    clean["parts"] = [
        dict(
            part,
            at=scenery(part["at"], "对应图位"),
            draw=scenery(part["draw"], "用本段所述器物、环境或工作成果的特写说明"),
        )
        for part in plan["parts"]
    ]
    slide["visual_plan"] = clean
    if slide.get("visual_materials"):
        slide["visual_materials"] = [
            dict(
                item,
                focus=scenery(item["focus"], "原件指定内容，仅原样使用，禁止仿画人物"),
            )
            for item in slide["visual_materials"]
        ]
