"""Select measured local and bundled fonts by family and purpose."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
BASIC = [
    ("Microsoft YaHei", "msyh.ttc", False),
    ("Microsoft YaHei", "msyhbd.ttc", True),
    ("DengXian", "Deng.ttf", False),
    ("DengXian", "Dengb.ttf", True),
    ("SimHei", "simhei.ttf", False),
    ("SimSun", "simsun.ttc", False),
    ("Noto Sans SC", "Noto Sans SC (TrueType).otf", False),
    ("Noto Sans SC", "Noto Sans SC Bold (TrueType).otf", True),
]
DISPLAY = [
    ("STXingkai", "STXINGKA.TTF", False),
    ("FZShuTi", "FZSTK.TTF", False),
    ("STXinwei", "STXINWEI.TTF", False),
    ("KaiTi", "simkai.ttf", False),
    ("STKaiti", "STKAITI.TTF", False),
    ("STZhongsong", "STZHONGS.TTF", False),
    ("STSong", "STSONG.TTF", False),
    ("FangSong", "simfang.ttf", False),
    ("STFangsong", "STFANGSO.TTF", False),
    ("LiSu", "SIMLI.TTF", False),
    ("STLiti", "STLITI.TTF", False),
    ("YouYuan", "SIMYOU.TTF", False),
    ("STHupo", "STHUPO.TTF", False),
    ("STCaiyun", "STCAIYUN.TTF", False),
    ("FZYaoTi", "FZYTK.TTF", False),
    ("STXihei", "STXIHEI.TTF", False),
]
LATIN = [
    ("Arial", "arial.ttf", False),
    ("Arial", "arialbd.ttf", True),
    ("Calibri", "calibrib.ttf", True),
    ("Calibri", "calibri.ttf", False),
    ("Segoe UI", "segoeuib.ttf", True),
    ("Arial Black", "ariblk.ttf", False),
    ("Bahnschrift", "bahnschrift.ttf", False),
]
LATIN_DISPLAY = [
    ("Georgia", "georgiab.ttf", True),
    ("Impact", "impact.ttf", False),
    ("Times New Roman", "timesbd.ttf", True),
    ("Segoe Print", "segoeprb.ttf", True),
    ("Trebuchet MS", "trebucbd.ttf", True),
]

import skill_font_catalog as fc
from skill_fonts import extend_catalog

extend_catalog(BASIC, DISPLAY, LATIN, LATIN_DISPLAY)
CATALOG = BASIC + DISPLAY + LATIN + LATIN_DISPLAY
NAMES = {
    "Microsoft YaHei": "微软雅黑",
    "DengXian": "等线",
    "SimHei": "黑体",
    "SimSun": "宋体",
    "STXingkai": "华文行楷",
    "FZShuTi": "方正舒体",
    "STXinwei": "华文新魏",
    "KaiTi": "楷体",
    "STKaiti": "华文楷体",
    "STZhongsong": "华文中宋",
    "STSong": "华文宋体",
    "FangSong": "仿宋",
    "STFangsong": "华文仿宋",
    "LiSu": "隶书",
    "STLiti": "华文隶书",
    "YouYuan": "幼圆",
    "STHupo": "华文琥珀",
    "STCaiyun": "华文彩云",
    "FZYaoTi": "方正姚体",
    "STXihei": "华文细黑",
    "Noto Sans SC": "思源黑体",
}
PROFILES = {
    "plain": (
        "清晰黑体",
        ["Microsoft YaHei", "DengXian", "SimHei"],
        ["Arial", "Calibri"],
    ),
    "editorial": (
        "书刊宋体",
        ["STZhongsong", "STSong", "SimSun"],
        ["Georgia", "Times New Roman"],
    ),
    "brush": (
        "行楷书法",
        ["STXingkai", "FZShuTi", "KaiTi"],
        ["Segoe Print", "Georgia"],
    ),
    "poster": (
        "海报粗体",
        ["DengXian", "SimHei", "Microsoft YaHei"],
        ["Arial Black", "Impact"],
    ),
    "rounded": (
        "圆体",
        ["YouYuan", "DengXian", "Microsoft YaHei"],
        ["Trebuchet MS", "Segoe UI"],
    ),
    "tech": (
        "几何黑体",
        ["DengXian", "Noto Sans SC", "Microsoft YaHei"],
        ["Bahnschrift", "Segoe UI"],
    ),
}
from skill_fonts import extend_profiles, measured_font

extend_profiles(PROFILES, NAMES)
EFFECTS = {
    "none": "实色无特效",
    "gradient": "从上到下的同色系渐变",
    "outline": "细描边",
    "shadow": "轻微投影",
    "wave": "轻微波形",
}
CJK = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003134f]")
PATTERNS = [
    ("brush", r"水墨|书法|行楷|行书|毛笔|国画|国风|山水画|calligraph|ink wash"),
    ("editorial", r"中宋|宋体|杂志|书刊|典雅|人文|纪实|serif|literary|editorial"),
    ("rounded", r"亲子|少儿|儿童|童趣|幼圆|圆体|playful|round(ed)? type"),
    ("tech", r"科技|赛博|科幻|未来感|工程图|霓虹|蓝图|cyber|futuristic|blueprint"),
    ("poster", r"海报|版画|运动会|庆典|节庆|琥珀|招贴|poster|festival"),
]
ART = {"brush", "poster", "rounded"}
# Family names (no font files). Use a named typeface only when requested and installed.
NAMED_STYLES = {
    "演示镇魂行楷": "brush",
    "汉仪心海行楷": "brush",
    "方正舒体": "brush",
    "华文行楷": "brush",
    "优设标题黑": "poster",
    "华文琥珀": "poster",
    "华文新魏": "poster",
    "华文彩云": "poster",
    "思源宋体 CN Heavy": "editorial",
    "思源宋体": "editorial",
    "华文中宋": "editorial",
    "阿里巴巴普惠体": "plain",
    "思源黑体 CN": "plain",
    "微软雅黑": "plain",
    "OPPOSans R": "plain",
}
SHAPE = {
    "plain": "横竖清晰，笔画均匀，字腔开阔",
    "brush": "起笔有力，收笔带锋，笔画有浓淡轻重，字与字不要粘连",
    "editorial": "横画细、竖画厚，笔画末端有利落的小三角，字面方正",
    "tech": "转角规整，直线干净，数字清楚，笔画宽度均匀",
    "poster": "笔画有稳定的粗细对比，转折利落，字腔和字间保留清晰空隙",
    "rounded": "圆润的端点，笔画匀称，内白清楚",
}


@lru_cache(maxsize=64)
def face(file, size=60, heavy=False):
    return measured_font(FONTS / file, size, heavy)


@lru_cache(maxsize=65536)
def covers(file, char):
    """Pillow rasterizes absent glyphs as an empty mask or as the .notdef box."""
    if char.isspace():
        return True
    f = face(file, 38)
    draw = f.getmask(char)
    if not draw.getbbox():
        return False
    missing = f.getmask("\u0378")
    return draw.size != missing.size or bytes(draw) != bytes(missing)


def supports(file, text):
    if not fc.split_file(FONTS / file)[0].is_file():
        return False
    try:
        return all(covers(file, ch) for ch in dict.fromkeys(text))
    except (ValueError, OSError):
        return False


def canonical(name):
    if (
        not isinstance(name, str)
        or len(name) > 96
        or re.search(r"[\\/:<>\x00-\x1f]", name)
    ):
        raise ValueError("请填写字体名称，不支持文件路径")
    if actual := fc.resolve(name):
        return actual
    value = name.strip().casefold()
    for family, _, _ in CATALOG:
        if value in {family.casefold(), NAMES.get(family, family).casefold()}:
            return family
    return name.strip()


def system_faces(name, text=None, *, fetch=True):
    return fc.regular_faces(canonical(name), text, fetch=fetch)


def option(names, title, heavy):
    for i, name in enumerate(names):
        faces = sorted(
            system_faces(name, title, fetch=(i == 0 and bool(title.strip()))),
            key=lambda row: row[2] != heavy,
        )
        for family, file, bold in faces:
            if supports(file, title):
                return family, file, bold
    return None


def title_look(style, brief):
    """Do not let the subjects in an illustration change the typography of each page."""
    cues = [
        c
        for c in re.split(r"[，。；,;\n]", brief)
        if re.search(
            r"(?<!小)(?:主标题|标题|题字)|headline|(?:no |不用|避免|不要|不加)(?:艺术字|装饰字|特效字|书法|word ?art)",
            c,
            re.IGNORECASE,
        )
    ]
    return "。".join([style, *cues])


def scoped_style(look, role):
    """Yield general and local art direction without borrowing rules intended for another role."""
    scopes = {
        "cover": r"封面|扉页|首页|cover(?: page| slide)?\b",
        "closing": r"封底|收尾页|结尾页|结束页|尾页|closing (?:page|slide)",
        "section": r"章(?:节)?页|章节|分节页|过渡页|section (?:page|divider)",
        "content": r"内页|正文页|内容页|分析页|其余页|其他页|content slide|body slide",
    }
    target = (
        "cover"
        if role in {"cover", "封面"}
        else "section"
        if role in {"section-divider", "过渡"}
        else "closing"
        if role in {"closing", "结尾", "结束", "封底"}
        else "content"
    )
    for clause in re.split(r"[，。；,.;\n]+", look):
        clause = clause.strip()
        if not clause:
            continue
        matches = {
            name
            for name, pattern in scopes.items()
            if re.search(pattern, clause, re.IGNORECASE)
        }
        if matches and target not in matches:
            continue
        yield clause, bool(matches)


def _title_context(look, role):
    """A rule for the cover cannot change every section."""
    common, local = [], []
    from skill_pairing import FOCUS, role_groups

    for clause, matches in scoped_style(look, role):
        heading = re.search(
            r"(?<![小副])(?:标题|题字)|headline|\btitle\b", clause, re.IGNORECASE
        )
        if FOCUS.search(clause):
            if not heading:
                continue
            clause = "。".join(
                part for fields, part in role_groups(clause) if "title" in fields
            )
            if not clause:
                continue
        if (
            not heading
            and not matches
            and re.search(
                r"正文|小标题|副标题|图注|(?:插图|插画|照片|画中|图片|配图|画面中|图中)|body text|(?:illustration|photo) of",
                clause,
                re.IGNORECASE,
            )
        ):
            continue
        if matches and (
            heading
            or re.search(
                r"(?:字体|用|题写|题名|题头|艺术字|行楷|行书|草书|楷体|宋体|黑体|书法|typeface|font|word ?art)",
                clause,
                re.IGNORECASE,
            )
        ):
            local.append(clause if heading else "标题" + clause)
        else:
            common.append(clause)
    # A role-specific face wins over the general one. A general ban on effects still applies.
    if local and any(
        re.search(
            r"行书|书法|黑体|艺术字|毛笔|宋体|字体|typeface|font", c, re.IGNORECASE
        )
        or any(re.search(p, c, re.IGNORECASE) for _, p in PATTERNS)
        for c in local
    ):
        common = [
            cl
            for cl in common
            if not re.search(r"标题|题字|headline|\btitle\b", cl, re.IGNORECASE)
            or re.search(r"不要|不加|不用|禁止|避免|不使用|no ", cl, re.IGNORECASE)
        ]
    return common + local


def type_choice(title, role, look, settings):
    """Choose a title only. Paragraphs and numeric annotations are always independently set."""
    requested = settings.get("title_style", "auto")
    effect = settings.get("effect", "auto")
    font_name = canonical(settings.get("title_font", ""))
    if not isinstance(requested, str) or requested not in {*PROFILES, "auto"}:
        raise ValueError(
            "title_style 可选 auto、plain、editorial、brush、poster、rounded 或 tech"
        )
    if not isinstance(effect, str) or effect not in {*EFFECTS, "auto"}:
        raise ValueError("effect 可选 auto、none、gradient、outline、shadow 或 wave")
    from skill_pairing import scoped_letters

    clauses = _title_context(scoped_letters(look), role)
    look = "。".join(clauses)
    titles = [
        cl
        for cl in clauses
        if re.search(r"(?<!小)(?:标题|题字)|headline|title", cl, re.IGNORECASE)
    ]
    # A placement instruction ("标题横排") alone says nothing about the face.
    directive = any(
        re.search(
            r"字体|艺术字|标题用|标题为|题字用|字形|黑体|宋体|书法|圆体|描边|投影|渐变|typeface|word ?art|font",
            c,
            re.IGNORECASE,
        )
        or any(re.search(p, c, re.IGNORECASE) for _, p in PATTERNS)
        for c in titles
    )
    phrase = " ".join(titles)
    forbid = re.search(
        r"(?:不需要|不想用|不要|不用|避免|不使用|禁用|勿用|拒绝)(?:任何|花哨的?|复杂的?)?(?:艺术字|装饰字|特效字|书法)|不加特效|no (?:decorative|word ?art)",
        look,
        re.IGNORECASE,
    )
    from skill_art import design, named_face

    named = (
        named_face(phrase, title, {**fc.phrases(), **NAMED_STYLES})
        if not font_name and not forbid and requested == "auto"
        else ""
    )
    if (
        named
        and not font_name
        and not forbid
        and requested == "auto"
        and not re.search(r"不用|不要|避免|勿用|不使用|不得", phrase)
    ):
        font_name = canonical(named)
    named_style = NAMED_STYLES.get(NAMES.get(font_name, font_name))
    if font_name and not named_style:
        named_style = fc.classify(font_name)
    cjk = bool(CJK.search(title))
    display = role in {"cover", "section-divider", "封面", "过渡"}
    length = sum(0.55 if ch.isascii() else 1 for ch in title if not ch.isspace())
    numeric = bool(
        re.search(
            r"(?:^\s*\d+\s*$|\d[\d.,]*\s*(?:%|％|[亿万年元倍吨]|分钟|小时|公里|千米|千瓦时|万元|[KMG]B|km|kg|ms|mph|min\b|hours?\b)|\d+[.:/-]\d+|[=<>±≤≥])",
            title,
            re.IGNORECASE,
        )
    )
    compact = length <= (14 if display else 10) and "\n" not in title
    reason = []
    if requested == "auto":
        # A literal heading instruction takes precedence over an illustration style.
        if not re.search(
            r"无衬线|黑体|sans[\s-]*serif|不用|不要|不加|字体|艺术字",
            phrase,
            re.IGNORECASE,
        ) and not any(re.search(p, phrase, re.IGNORECASE) for _, p in PATTERNS):
            phrase = " ".join(
                c
                for c in clauses
                if not re.search(
                    r"正文|小标题|body text|(?:插图|配图|插画)(?:为|画|中|里|用|展示)|(?:illustration|photo) of",
                    c,
                    re.IGNORECASE,
                )
            )
        if forbid:
            kind = "plain"
        elif named_style:
            kind = named_style
        elif re.search(
            r"科技|几何黑体|工程图|蓝图|未来感|blueprint", phrase, re.IGNORECASE
        ):
            kind = "tech"
        elif re.search(r"无衬线|黑体|sans[\s-]*serif", phrase, re.IGNORECASE):
            kind = "plain"
        elif re.search(r"艺术字|海报标题|word ?art", phrase, re.IGNORECASE) and not any(
            re.search(p, phrase, re.IGNORECASE) for _, p in PATTERNS
        ):
            kind = next(
                (k for k, p in PATTERNS if re.search(p, look, re.IGNORECASE)),
                "poster" if compact else "plain",
            )
        else:
            kind = next(
                (k for k, p in PATTERNS if re.search(p, phrase, re.IGNORECASE)), "plain"
            )
        if not display and kind in ART and not directive and not font_name:
            kind = "editorial" if kind == "brush" else "plain"
            reason.append("内页沿用常规题头，装饰题字留给封面与章节")
        if not display and not compact and kind in ART:
            reason.append("长标题用清晰字形，保留画风和配色")
            kind = "editorial" if kind == "brush" else "plain"
        if not display and kind in ART and length > 8:
            kind = "plain"
    else:
        kind = requested
    if forbid:
        kind = "plain"
        effect = "none"
        if named_style in ART or font_name in {
            "FZShuTi",
            "KaiTi",
            "LiSu",
            "STLiti",
            "YouYuan",
            "Segoe Print",
        }:
            font_name = ""
        reason.append("按要求使用常规标题，不加艺术效果")
    if effect == "auto" and not re.search(
        r"禁用|不用|不要|取消|不加|避免", " ".join(titles)
    ):
        for label, pattern in [
            ("gradient", "渐变|gradient"),
            ("outline", "描边|outline"),
            ("shadow", "阴影|shadow"),
            ("wave", "波形|波浪|wave"),
        ]:
            if re.search(pattern, " ".join(titles), re.IGNORECASE):
                effect = label
                break
    if numeric or not compact:
        if kind in ART:
            reason.append("标题含数值或较长，优先辨认文字和单位")
            kind = "plain"
        if effect not in {"none", "auto"}:
            reason.append("取消标题变形与复杂特效，便于读数")
        effect = "none"
    if (
        font_name
        and (not compact or numeric)
        and (
            named_style in ART
            or fc.short_title(font_name)
            or font_name
            in {
                "STXingkai",
                "STXinwei",
                "STCaiyun",
                "FZShuTi",
                "STHupo",
                "LiSu",
                "STLiti",
                "KaiTi",
                "YouYuan",
                "Segoe Print",
            }
        )
    ):
        reason.append("指定的装饰字体不适合长标题，采用常规替代")
        font_name = ""
    if effect == "auto":
        effect = "none"
    if effect == "wave" and (not display or length > 8):
        reason.append("波形仅适合短封面或章节题字")
        effect = "none"
    from skill_pairing import automatic_title, finish_title

    preferred = ""
    if requested == "auto" and not font_name and not forbid:
        preferred = automatic_title(
            look, "。".join(titles), role, settings.get("_theme"), compact, numeric, cjk
        )
        if preferred:
            kind = fc.classify(preferred)
    names = PROFILES[kind][1 if cjk else 2]
    if preferred:
        names = list(dict.fromkeys([preferred, *names]))
    if numeric or not compact:
        names = [n for n in names if not fc.short_title(n)]
    custom = option([font_name], title, True) if font_name else None
    if font_name and not custom:
        reason.append(
            f"{font_name} " + fc.cloud.reason(font_name, title) + "，已重新选字并测量"
        )
    chosen = custom or option(names, title, True)
    if not chosen:
        kind = "plain"
        chosen = option(PROFILES[kind][1 if cjk else 2], title, True)
    if not chosen:
        other = next(fc.backups(title, font_name), None)
        if other is None:
            raise ValueError(fc.missing(title))
        chosen = other.row()
        reason.append("已按全部字符重新核对字体")
        effect = "none"
    family, _, bold = chosen
    if preferred and family != preferred:
        reason.append(
            f"{preferred} "
            + fc.cloud.reason(preferred, title, "缺字")
            + "，已选用能完整显示标题的字体"
        )
        kind = fc.classify(family)
    if not reason:
        reason.append(
            "短题字可表达主题，正文另用常规字体"
            if kind in ART
            else "优先读清长标题、数字和单位"
            if not compact or numeric
            else "标题与报告的视觉风格一致"
        )
    choice = {
        "kind": kind,
        "name": PROFILES[kind][0],
        "font": family,
        "local_name": NAMES.get(family, family),
        "bold": bold,
        "available": bool(chosen),
        "effect": effect,
        "effect_name": EFFECTS[effect],
        "reason": reason,
        "custom": bool(custom),
        "requested_font": font_name,
        "role": role,
    }
    return finish_title(
        design(choice, title, look, settings, compact, numeric, forbid), settings
    )


def heading_effects(choice, ink, accent, size):
    """Editable native DrawingML run style. Nothing is flattened into a picture."""
    kind = choice["effect"]
    if kind == "outline":
        return {
            "text_outline": {
                "width_pt": round(min(1.25, size * 0.018), 2),
                "color": accent,
            }
        }
    if kind == "shadow":
        return {
            "text_shadow": {
                "color": ink,
                "blur_pt": 3.5,
                "distance_pt": 1.6,
                "opacity": 0.21,
            }
        }
    if kind == "gradient":
        if choice.get("gold_stops"):
            ink, accent = choice["gold_stops"]
        return {"text_gradient": {"start": ink, "end": accent, "angle": 270}}
    if kind == "wave":
        return {"text_warp": "wave1", "wave_adjust": 4800}
    return {}


def issued_faces():
    return [
        {**f.info(), "name": NAMES.get(f.family, f.family)} for f in fc.faces()
    ] + fc.cloud.listing()
