"""Choose faces for new slides. Measured source ink governs restoration."""

from __future__ import annotations

import base64
import html
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import skill_font_catalog as fc

HEI, SONG, KAI, ROUND = ("Slidemuse " + n for n in ("Hei", "Song", "Kai", "Round"))
TECH, SERIF = "Slidemuse Tech", "Slidemuse Serif"
MA = "Ma Shan Zheng"
DISPLAY = {
    "cover",
    "封面",
    "section",
    "section-divider",
    "过渡",
    "章节",
    "closing",
    "end",
    "结尾",
    "结束",
    "封底",
}
ROLES = ("subtitle", "body", "number", "latin")


class FamilySet(NamedTuple):
    name: str
    cover: str
    inner: str = HEI
    subtitle: str = HEI
    body: str = HEI
    number: str = TECH
    latin: str = TECH


# Distinguish large display lettering from the faces that must carry running text.
STYLES = {
    "plain": FamilySet("简洁汇报", HEI),
    "tech": FamilySet("科技工程", "Slidemuse Sprint"),
    "poster": FamilySet("海报", "Slidemuse Banner"),
    "marker": FamilySet("手绘", "Slidemuse Marker", ROUND, ROUND),
    "playful": FamilySet("童趣", "Slidemuse Pop", ROUND, ROUND, ROUND),
    "rounded": FamilySet("圆润", ROUND, ROUND, ROUND, ROUND),
    "editorial": FamilySet("书刊", SONG, SONG, HEI, SONG, SERIF, SERIF),
    "classic": FamilySet("古典印刷", "Slidemuse Print", SONG, KAI, SONG, SERIF, SERIF),
    "brush": FamilySet("水墨", MA, SONG, KAI, SONG, SERIF, SERIF),
    "kai": FamilySet("楷书", KAI, KAI, KAI, SONG, SERIF, SERIF),
    "slab": FamilySet("方笔题字", "Slidemuse Slab", KAI, KAI, SONG, SERIF, SERIF),
    "running": FamilySet("行书", "Slidemuse Running", KAI, KAI, SONG, SERIF, SERIF),
    "pen": FamilySet("硬笔", "Slidemuse Pen", KAI, KAI, HEI, TECH, SERIF),
    "cursive": FamilySet("草书", "Slidemuse Cursive", SONG, KAI, SONG, SERIF, SERIF),
    "dot": FamilySet("精细点阵", "Slidemuse Dot"),
    "pixel": FamilySet("复古像素", "Slidemuse Pixel"),
    "machinery": FamilySet("机械制图", "Slidemuse Mach"),
    "industrial": FamilySet("工业铭牌", "Slidemuse Tall"),
    "motorsport": FamilySet("赛车运动", "Slidemuse Horizon"),
    "urban": FamilySet("城市交通", "Slidemuse Fluid"),
    "martial": FamilySet("武侠题字", "Slidemuse Sign", SONG, KAI, HEI),
    "tea": FamilySet("茶文化", "Slidemuse Script", SONG, KAI, SONG, SERIF, SERIF),
    "poetry": FamilySet("古诗词", "Slidemuse Autumn", SONG, KAI, SONG, SERIF, SERIF),
    "exhibit": FamilySet("文博展陈", "Slidemuse Grace", SONG, KAI, SONG, SERIF, SERIF),
    "print": FamilySet("铅印报刊", "Slidemuse Book", SONG, SONG, SONG, SERIF, SERIF),
    "diary": FamilySet("手写日记", "Slidemuse Nib", KAI, KAI),
    "spring": FamilySet("春日书信", "Slidemuse Breeze", KAI, KAI),
    "bubble": FamilySet("气泡插画", "Slidemuse Bubble", ROUND, ROUND),
    "candy": FamilySet("糖果包装", "Slidemuse Candy", HEI, HEI),
    "collage": FamilySet("剪纸拼贴", "Slidemuse Mix"),
    "shop": FamilySet("复古店招", "Slidemuse Shop"),
    "pixelprint": FamilySet("点阵印刷", "Slidemuse Tile"),
}

# Only style text and deck-level subject hints take part in this decision.
# A word in a body paragraph, photo or data point cannot retheme the deck.
LOOKS = (
    ("machinery", r"机械制图|机床图纸|机械图纸|工业制图"),
    ("industrial", r"工业铭牌|工业标牌|工业铭刻|仪表铭牌"),
    ("motorsport", r"赛车(?:风|运动|海报|主题)|竞速海报|赛车竞速"),
    ("urban", r"轨道交通图|交通导视|城市导视|地铁导视"),
    ("martial", r"武侠|江湖水墨|武林题字"),
    ("tea", r"茶文化|茶艺|茶道|茶席"),
    ("poetry", r"古诗词|唐诗|宋词|诗词鉴赏|诗词水墨"),
    ("exhibit", r"文物展陈|文博|博物馆展|文物图录"),
    ("print", r"老报纸|复古报刊|铅印|老报刊"),
    ("diary", r"手写日记|日记本风|钢笔日记"),
    ("spring", r"春日书信|春日手札"),
    ("bubble", r"气泡插画|泡泡字|气泡字"),
    ("candy", r"糖果(?:色|风|包装|海报)|甜品包装"),
    ("collage", r"剪纸拼贴|趣味拼贴|拼贴海报"),
    ("shop", r"复古店招|店招海报|怀旧招牌"),
    ("pixelprint", r"像素宋体|点阵宋|点阵印刷"),
    ("dot", r"精细点阵|点阵[体字风]|点阵像素|dot[- ]?matrix"),
    (
        "pixel",
        r"像素(?:画|体|风|游戏|字体|艺术)|复古像素|街机|8[- ]?bit|pixel (?:art|type|font)",
    ),
    ("cursive", r"草书|狂草|草体|行草"),
    ("running", r"奔放行书|行书|挥毫"),
    ("pen", r"硬笔|钢笔字|手写行楷|手写笔记|信笺|手写体"),
    ("slab", r"方笔|碑刻|魏碑|碑帖|方正楷书"),
    ("kai", r"楷体|楷书|小楷|正楷"),
    ("marker", r"手绘|马克笔|涂鸦|手账|粉笔字|doodle|hand[- ]?drawn"),
    ("classic", r"古典(?:标题|印刷|书刊|宋)|刻本|古籍|木刻|雕版|古典文学"),
    ("brush", r"毛笔|水墨|国风|书法|国画|行楷|山水画|ink wash|calligraph"),
    ("playful", r"卡通|绘本|童话|儿童节|幼儿园|玩具|趣味插画|cartoon"),
    (
        "rounded",
        r"少儿|幼教|学前|亲子|儿童|童趣|圆润|圆体|幼圆|playful|round(?:ed)? type",
    ),
    (
        "editorial",
        r"杂志|报告文学|出版物|典雅|书刊|宋体|人文|纪实|(?<!sans )\bserif\b|editorial|literary",
    ),
    ("poster", r"海报|招贴|运动会|版画|节庆|庆典|潮流|poster|festival"),
    (
        "tech",
        r"科技|科幻|赛博|几何黑体|未来感|蓝图|硬核工业|工程图|tech(?:nology)?\b|blueprint|cyber|futuristic",
    ),
    ("plain", r"商务|简洁|极简|严谨|简约|政务|无衬线|黑体|sans[- ]?serif|minimal"),
)
SUBJECTS = (
    (
        "tech",
        r"芯片|半导体|集成电路|工科|精密制造|电子工程|人工智能|机器人|工程技术|智能硬件|智能制造|工业自动化|传感器|物联网|航空航天|semiconductor|engineering|robotics",
    ),
    ("rounded", r"小学低年级|启蒙教育|幼儿教育|儿童教育"),
    ("editorial", r"文学史|文史|文学鉴赏|阅读分享|艺术史|出版行业"),
)
FOCUS = re.compile(
    r"副标题|小标题|正文(?!页)|图注|数字(?!化|经济|孪生|货币|技术|时代|中国|转型)|数值|英文|(?<!随包)西文|body text|subheading|subtitle|\bnumbers?\b|\benglish\b",
    re.IGNORECASE,
)
NOT = re.compile(
    r"不要|不用|不采用|拒绝|不使用|不加|禁用|避免|勿用|禁止|不画|不做|无需|\b(?:no|avoid|without)\b",
    re.IGNORECASE,
)
FIGURE = re.compile(
    r"插图|配图|照片|主图|(?<!气泡)(?<!趣味)插画|图中|画中|背景中|图片|illustration|photo of",
    re.IGNORECASE,
)
TITLE = re.compile(r"(?<![小副])标题|题字|headline|\btitle\b", re.IGNORECASE)
PAGE = re.compile(
    r"封面|首页|扉页|章(?:节)?页|章节|过渡页|正文页|内容页|内页|封底|尾页|结尾页|结束页|收尾页"
)
SIGN = re.compile(
    r"(?:大字|四字|题字|字形|字标|书法|笔锋|楷体|行楷|行书|草书|毛笔|宋体|黑体|字体|手写|题头)"
)
NUMBER = re.compile(
    r"^(?:[≈<>≤≥±+\-−]?\s*\d[\d.,:/+\-–—~×年月日时分秒\s]*(?:%|％|‰|倍|万|亿|元|万元|亿元|美元|人|人次|次|台|套|项|个|件|页|天|周|小时|分钟|毫秒|米|千米|公里|公斤|吨|摄氏度|°[CF]|℃|[a-zA-ZμµΩ]+(?:/[a-zA-Z]+)?[²³]?)?)$",
    re.IGNORECASE,
)


def clean(text):
    return "。".join(
        v
        for v in re.split(r"[，,；;。\n]", str(text))
        if v.strip() and not NOT.search(v) and (not FIGURE.search(v) or TITLE.search(v))
    )


def identify(text, rules):
    return next(
        (k for k, pattern in rules if re.search(pattern, text, re.IGNORECASE)), ""
    )


def scoped_letters(look):
    """Carry an explicit page scope over its lettering detail, up to a sentence boundary."""
    output = []
    active = ""
    for part in re.split(r"([，。；,;!\n])", look):
        if part in ("。", "；", ";", "!", "\n"):
            active = ""
        elif names := PAGE.findall(part):
            active = "和".join(names)
        elif (
            active
            and SIGN.search(part)
            and not (FOCUS.search(part) or FIGURE.search(part))
            and not re.search(r"全部|整套|通用|全篇|全稿|全局|其余", part)
        ):
            part = active + part
        output.append(part)
    return "".join(output)


def theme(spec, page, role, settings):
    from pro_type import scoped_style

    style = spec.get("style")
    style = style if isinstance(style, dict) else {}
    forced = settings.get("title_style", "auto")
    if forced in STYLES:
        return forced
    # A deck-level design direction takes priority over subsequent layout details.
    general = "。".join(
        v
        for v, scoped in scoped_style(
            scoped_letters(str(style.get("visual_spec", ""))), role
        )
        if not scoped and not FOCUS.search(v) and not TITLE.search(v)
    )
    selected = clean(general)
    first = selected.split("。", 1)[0]
    if (
        first
        and not identify(first, LOOKS)
        and (subject_style := identify(first, SUBJECTS))
    ):
        return subject_style
    found = identify(selected, LOOKS)
    if found:
        if found == "plain" and not re.search(
            "商务|简约|极简|简洁|政务|严谨", selected
        ):
            return identify(selected, SUBJECTS) or found
        return found
    subject = "。".join(
        str(spec.get(k, "")) for k in ("title", "industry", "topic", "purpose")
    )
    slides = spec.get("slides")
    if isinstance(slides, list) and slides and isinstance(slides[0], dict):
        subject += "。" + str(slides[0].get("title", ""))
    return identify(selected + "。" + clean(subject), SUBJECTS) or "plain"


def automatic_title(look, phrase, role, setting, compact, numeric, cjk):
    """Named faces, explicit headline requests and bans are handled by pro_type."""
    named = clean(phrase)
    if re.search(
        r"无衬线|普通黑体|粗黑体|正黑体|随包黑体|简洁黑体|sans[- ]?serif",
        named,
        re.IGNORECASE,
    ):
        return HEI if cjk else TECH
    direct = identify(named, LOOKS)
    style = clean(look)
    key = direct or setting or identify(style, LOOKS) or identify(style, SUBJECTS)
    if not key:
        return HEI if cjk and NOT.search(look) else ""
    group = STYLES[key]
    if not cjk:
        return group.number if numeric else group.latin
    if numeric or not compact:
        return HEI if numeric or group.body == ROUND else group.body
    result = group.cover if role in DISPLAY or direct else group.inner
    for clause in re.split(r"[，。；,;\n]", look):
        denied = NOT.search(clause)
        if not denied:
            continue
        tail = clause[denied.end() :]
        if (
            label(result) in tail
            or result.casefold() in tail.casefold()
            or requested_name(tail) == result
            or (
                result == group.cover
                and key not in ("plain", "tech")
                and identify(tail, LOOKS) == key
            )
        ):
            return SONG if result == HEI else HEI
    return result


def label(family):
    from pro_type import NAMES

    return NAMES.get(family, family)


def role_groups(clause):
    """Keep joined roles together, e.g. 数字和英文用衬线体、正文用黑体."""
    matches = sorted(
        [*FOCUS.finditer(clause), *TITLE.finditer(clause)], key=lambda m: m.start()
    )
    if not matches:
        return
    start, fields = 0, []
    for i, m in enumerate(matches):
        if i and not re.fullmatch(
            r"\s*(?:和|与|及|以及|、|/|跟|还有|&|and)\s*",
            clause[matches[i - 1].end() : m.start()],
            re.IGNORECASE,
        ):
            yield fields, clause[start : m.start()]
            start, fields = m.start(), []
        key = m.group().lower()
        fields.append(
            "title"
            if m.re is TITLE
            else "subtitle"
            if re.search("小标题|副标题|subtitle|subheading", key)
            else "number"
            if re.search("数字|数值|number", key)
            else "latin"
            if re.search("英文|西文|english", key)
            else "body"
        )
    yield fields, clause[start:]


def requested_faces(look, brief, role, config):
    from pro_type import canonical, scoped_style

    wants, denied = {}, {}
    for source in (look, brief):
        for clause, scoped in sorted(scoped_style(source, role), key=lambda v: v[1]):
            if FIGURE.search(clause) or not FOCUS.search(clause):
                continue
            # A "subtitle" must never count as a title. Exclude color-only directives.
            for fields, part in role_groups(clause):
                fields = [k for k in fields if k in ROLES]
                if not fields:
                    continue
                ban = NOT.search(part)
                name = requested_name(part[ban.end() :] if ban else part)
                if not name:
                    continue
                for field in fields:
                    if ban:
                        denied.setdefault(field, set()).add(name)
                        if wants.get(field) == name:
                            wants.pop(field)
                    else:
                        denied.get(field, set()).discard(name)
                        wants[field] = name
    for field in ROLES:
        key = field + "_font"
        if key in config:
            raw = config[key]
            if not isinstance(raw, str) or not raw.strip():
                raise ValueError("请填写字体家族名称 layout." + key)
            wants[field] = canonical(raw)
    return wants, denied


@lru_cache(maxsize=512)
def requested_name(text):
    from pro_type import canonical

    names = [n for n in fc.phrases() if n.casefold() in text.casefold()]
    if names:
        return canonical(max(names, key=len))
    for token, family in (
        ("黑体", HEI),
        ("圆体", ROUND),
        ("宋体", SONG),
        ("楷体", KAI),
        ("无衬线", TECH),
        ("衬线", SERIF),
    ):
        if token in text:
            return family
    return ""


def field_for(row):
    from pro_type import CJK

    value = row["text"].strip()
    if NUMBER.fullmatch(value):
        return "number"
    if not CJK.search(value) and re.search("[A-Za-zÀ-ɏ]", value):
        return "latin"
    return "subtitle" if row["role"] == "subheading" else "body"


def compose_faces(rows, headline, config, look, brief, role):
    from pro_plan import _body_face
    from pro_type import option

    kit = STYLES[config["_theme"]]
    requested, denied = requested_faces(look, brief, role, config)
    groups = {k: [] for k in ROLES}
    for row in rows:
        groups[field_for(row)].append(row)
    choices, per_row, changes = {}, {}, []
    for field, items in groups.items():
        sample = {
            "body": "正文",
            "subtitle": "小标题",
            "number": "12.5%",
            "latin": "ABC",
        }[field]
        text = "".join(row["text"] for row in items) or sample
        heavy = field == "subtitle"
        default = getattr(kit, field)
        # Keep the reading face plain for a projected, dense page even in a book-like theme.
        if field == "body" and config["purpose"] == "talk" and default == SONG:
            default = HEI
        if default in denied.get(field, ()):
            swap = (
                (HEI, SONG, ROUND)
                if field in ("body", "subtitle")
                else (TECH, SERIF, HEI)
            )
            default = next((f for f in swap if f not in denied[field]), default)
        name = requested.get(field, default)
        if not items and name in fc.cloud.catalog():
            # An unused style slot must not trigger an on-demand download.
            name = HEI if field in ("body", "subtitle") else TECH
        actual = option([name], text, heavy)
        if not actual:
            fallback = HEI if field in ("body", "subtitle") else TECH
            if default in fc.cloud.catalog():
                default = fallback
            actual = option(
                [default, HEI]
                if field in ("body", "subtitle")
                else [default, TECH, HEI],
                text,
                heavy,
            ) or _body_face(text, heavy)
            if items:
                changes.append(
                    {
                        "role": field,
                        "requested": name,
                        "font": actual[0],
                        "reason": fc.cloud.reason(
                            name,
                            text,
                            "未安装"
                            if not fc.family_faces(name, fetch=False)
                            else "未覆盖整组文字",
                        ),
                    }
                )
        choices[field] = actual
        for row in items:
            if not heavy and row["role"] == "subheading":
                per_row[row["id"]] = option([actual[0]], row["text"], True) or actual
            else:
                per_row[row["id"]] = actual
    families = {k: v[0] for k, v in choices.items()}
    families["title"] = headline["font"]
    info = {
        "style": kit.name,
        "families": families,
        "names": {k: label(v) for k, v in families.items()},
        "used": [k for k in ROLES if groups[k]],
        "replacements": changes,
    }
    return choices["body"], per_row, info


# These descriptions are passed to the image generator even when a local family
# name is unfamiliar. They are never part of the approved on-slide text.
FORMS = {
    "Slidemuse Sprint": "字面略窄，笔画向右倾斜，横竖切口利落",
    "Slidemuse Banner": "粗直方折，字面紧凑，保留明亮的内白",
    "Slidemuse Print": "横细竖粗，撇捺舒展，呈古典印刷字形",
    "Slidemuse Marker": "马克笔手绘，粗细适中，笔端略圆，字面自然错落",
    "Slidemuse Pop": "字形活泼，重心略有变化，粗笔画内留足空隙",
    "Slidemuse Slab": "方笔入纸，横画厚实，保留楷书结构",
    "Slidemuse Running": "行书有提按，收笔流畅，字与字分明",
    "Slidemuse Pen": "硬笔行楷，笔画偏细，连笔克制",
    "Slidemuse Cursive": "草书有笔势，不跨字连笔，逐字可辨",
    "Slidemuse Dot": "细密点阵，转角呈清楚的细小阶梯，横竖对齐",
    "Slidemuse Pixel": "复古方块像素，粗细均匀，转角保留阶梯",
    KAI: "楷书清楚端正，起笔与收笔自然",
    SONG: "宋体横细竖粗，笔端有小三角",
    ROUND: "笔端圆润，字腔开阔",
    HEI: "端正黑体，笔画清晰均匀",
    TECH: "简洁无衬线，数字开口分明",
    SERIF: "西文有衬线，笔画轻重清晰",
}


FORMS.update({n: r["form"] for n, r in fc.cloud.catalog().items() if r.get("form")})


def finish_title(choice, settings):
    family = choice["font"]
    if family in FORMS:
        choice["form"] = FORMS[family]
    if family in (HEI, SONG, ROUND, MA, SERIF, TECH) or family not in FORMS:
        return choice
    if choice.get("lettering") and not choice.get("accent_range"):
        choice["lettering"] = "保留题字原来的笔画结构和字间空隙"
    if (
        family in ("Slidemuse Dot", "Slidemuse Pixel")
        or fc.cloud.catalog().get(family, {}).get("pixel")
    ) and settings.get("effect", "auto") == "auto":
        choice.update(effect="none", effect_name="实色无特效")
        choice.pop("gold_stops", None)
    return choice


LABELS = {
    "subtitle": "副标题和小标题",
    "body": "正文",
    "number": "独立数字与单位",
    "latin": "独立英文",
}


def instructions(layout, concise=False):
    plan = layout.get("typography")
    if not plan:
        return ""
    families = plan["families"]
    groups = {}
    for field in plan["used"]:
        name = families[field]
        groups.setdefault(name, []).append(LABELS[field])
    notes = []
    for name, roles in groups.items():
        desc = FORMS.get(name) if not concise else None
        notes.append(
            "、".join(roles)
            + "参考"
            + label(name)
            + ("（" + desc + "）" if desc else "")
        )
    return ("。".join(notes) + "。字体名不印在页面上。") if notes else ""


def preview_html(template, views):
    """Embed only used managed assets and their original notices, never a system face."""
    from skill_runtime import ROOT

    used = {
        (b["font"], bool(b.get("bold")))
        for view in views.values()
        for page in view["pages"]
        for b in page.get("layout", {}).get("boxes", ())
        if b.get("font")
    }
    css, notices, embedded = [], {}, set()
    for family, bold in sorted(used):
        # A highlighted chapter may request a synthetic weight. Include the regular
        # face once, keeping its true weight so the browser can render the emphasis.
        faces = [
            f
            for f in fc.family_faces(family)
            if f.source in ("bundled", "cloud") and not f.skip and not f.italic
        ]
        face = min(faces, key=lambda f: f.bold != bold, default=None)
        if (
            not face
            or face.file in embedded
            or not re.fullmatch("[A-Za-z ]+", face.family)
        ):
            continue
        embedded.add(face.file)
        stem = face.family.replace(" ", "")
        if stem not in notices:
            sources = [
                ROOT / "data" / (stem + suffix)
                for suffix in ("-OFL.txt", "-License.txt")
            ]
            notice = next((p for p in sources if p.is_file()), None)
            if not notice:
                raise ValueError("预览字体缺少许可 " + face.family)
            notices[stem] = (
                "<h3>"
                + face.family
                + "</h3><pre style='white-space:pre-wrap'>"
                + html.escape(notice.read_text("utf-8-sig"))
                + "</pre>"
            )
        content = Path(face.file).read_bytes()
        if face.source == "cloud":
            from hashlib import sha256

            if sha256(content).hexdigest() != fc.cloud.catalog()[family]["raw_sha256"]:
                raise ValueError("扩展字体内容发生变化，请重新排版 " + family)
        raw = base64.b64encode(content).decode("ascii")
        css.append(
            "@font-face{font-family:'"
            + face.family
            + "';font-weight:"
            + ("700" if face.bold else "400")
            + ";src:url(data:font/ttf;base64,"
            + raw
            + ") format('truetype')}"
        )
    if css:
        template = template.replace("</style>", "\n".join(css) + "</style>", 1)
        template = template.replace(
            "</main>",
            "<details><summary>预览所用字体许可</summary>"
            + "".join(notices.values())
            + "</details></main>",
            1,
        )
    return template
