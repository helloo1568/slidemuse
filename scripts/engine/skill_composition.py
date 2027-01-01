"""New pages only. Keep the visual vocabulary separate from page geometry."""

from __future__ import annotations

import re


def repeated_draft_lock(spec, page, slide, settings):
    """A repeated local preset in a styled draft may have come from the example.

    Keep a global layout contract, individual overrides, explicit template requests
    and authored per-page instructions. Never infer intent from visual_spec itself.
    """
    from pro_compose import FLOWS

    style = spec.get("style")
    if not isinstance(style, dict) or not style.get("decision"):
        return False
    if slide.get("text_density", {}).get("mode") == "structure":
        return False
    global_settings = spec.get("layout") or {}
    if any(
        global_settings.get(k, "auto") != "auto" for k in ("composition", "art_side")
    ):
        return False
    if str(settings.get("authorization", "")).strip():
        return False
    if (
        settings.get("composition", "auto")
        == settings.get("art_side", "auto")
        == "auto"
    ):
        return False

    # Use the recorded request, not the model's text about what the sample looks like.
    intent = "。".join(
        str(s or "")
        for s in (
            style.get("authorization"),
            spec.get("content_authorization"),
            spec.get("purpose"),
        )
    )
    for clause in re.split(r"[。；，,;\n]", intent):
        if re.search(
            r"不要|不必|不照|避免|别用|打破|不固定|各不相同|自由|变化|多样|different|vary|avoid",
            clause,
            re.IGNORECASE,
        ):
            continue
        if re.search(
            r"(?:固定|沿用|照搬|相同|一样|统一|保持|指定|套用|按照?|照着|严格).{0,14}(?:构图|布局|版式|排版|模板|位置)|"
            r"(?:构图|布局|版式|排版|模板|位置).{0,10}(?:固定|照搬|相同|一致|一样|不变)|"
            r"左文右图|左图右文|右图左文|右文左图|(?:主图|插图|文字|正文).{0,6}(?:居中|左侧|右侧|中间)|"
            r"(?:每页|全套|各页|全部|都用|统一|采用).{0,12}(?:双栏|分栏|对称|并列|侧图|环绕|图序|通栏|居中)|"
            r"(?:same|fixed|repeat|exact|keep|match|copy).{0,18}(?:layout|template|composition)",
            clause,
            re.IGNORECASE,
        ):
            return False

    def preset(p):
        raw = p.get("layout")
        if not isinstance(raw, dict) or raw.get("authorization"):
            return None
        flow = raw.get("composition", "auto")
        if flow in FLOWS:
            return FLOWS[flow][1]
        pos = raw.get("art_side", "auto")
        return (
            "side" if pos in ("left", "right") else "band" if pos == "bottom" else None
        )

    wanted = preset(page)
    pages = spec.get("slides", [])
    if not wanted:
        return False
    pos = next(
        (
            i
            for i, p in enumerate(pages)
            if isinstance(p, dict) and p.get("id", f"s{i + 1:02}") == slide["id"]
        ),
        None,
    )
    if pos is None:
        return False

    def same(p):
        return (
            isinstance(p, dict)
            and p.get("role")
            not in {
                "cover",
                "section-divider",
                "agenda",
                "qa",
                "closing",
                "封面",
                "目录",
                "过渡",
                "结束",
            }
            and preset(p) == wanted
        )

    return any(
        all(same(p) for p in pages[i : i + 3])
        for i in range(max(pos - 2, 0), min(pos + 1, len(pages) - 2))
    )


def header_rows(rows, cover):
    """Read the roles, never IDs or a particular language/project name."""
    if cover or not rows:
        return []
    n = 0
    while n < len(rows) and rows[n]["role"] == "label":
        n += 1
    if n < len(rows) and rows[n]["role"] == "claim":
        return rows[: n + 1]
    if n == 1 and len(rows) > 1 and rows[1]["role"] == "subheading":
        return rows[:1]
    return []


def section_pairs(groups):
    """For long lists, also measure two contiguous stacks without splitting a section."""
    if len(groups) < 4:
        return None
    mass = [sum(len(r["text"]) + 6 for r in g) for g in groups]
    total = sum(mass)
    choices = [
        i
        for i in range(1, len(groups))
        if groups[i - 1][-1]["role"] not in {"subheading", "label", "unit"}
        and groups[i][0]["role"] != "source"
    ]
    if not choices:
        return None
    cut = min(choices, key=lambda i: abs(total - 2 * sum(mass[:i])))
    return [
        [r for group in part for r in group] for part in (groups[:cut], groups[cut:])
    ]


def preview_sides(layouts, previous):
    """Balance only genuinely interchangeable side placements after choosing a family."""
    from skill_layout import balance_summary

    for i, page in enumerate(layouts):
        side = page.get("art_side")
        if (
            side not in {"left", "right"}
            or page.get("fixed")
            or page.get("structural")
            or page.get("panel")
            or page.get("protected_art")
            or not page.get("fits")
            or len(page.get("zones", [])) != 1
            or any(b.get("rail") for b in page["boxes"])
        ):
            continue
        opposite = "right" if side == "left" else "left"
        peers = [row[i] for row in previous]
        if peers.count(side) <= peers.count(opposite):
            continue
        # Keep the full-width heading fixed. Move the complete art region;
        # image pixels and the order of pictures in it are never reversed.
        art = page["zones"][0]
        x, _, w, _ = art
        columns = [
            b
            for b in page["boxes"]
            if not b.get("navigation")
            and b["w"] < (888 if page.get("navigation") else 890)
        ]
        if not columns or len({(b["x"], b["w"]) for b in columns}) != 1:
            continue
        text = columns[0]
        if not (x + w <= text["x"] or text["x"] + text["w"] <= x):
            continue
        dx = 960 - 2 * x - w
        for b in columns:
            b["x"] = round(960 - b["w"] - b["x"], 2)
        art[0] = round(x + dx, 2)
        page["art"] = art
        for rect in page.get("figure_boxes", []):
            rect[0] = round(rect[0] + dx, 3)
        page["art_side"] = opposite
        page["balance"] = balance_summary(page)
        page["design"]["copy_columns"] = [
            [round(text["x"] / 9.6), cw] if cw == round(text["w"] / 9.6) else [cx, cw]
            for cx, cw in page["design"]["copy_columns"]
        ]
    previous.append([p["art_side"] for p in layouts])


# Match page directions in art notes, never in approved strings, file names or labels.
_PAGE = re.compile(
    r"侧栏|[左右]侧[深浅]?[蓝绿红黄黑白]色?栏|承接.{0,6}段文字|横排.{0,6}小节|底下.{0,5}节.{0,8}说明|"
    r"(?:高亮|章名|章节|页眉|顶部).{0,8}导航|当前章.{0,8}(?:反白|高亮)|其他章.{0,6}底|"
    r"(?:四图横排|四联图排版|一行四图|四套格子|四格排列|横排组图|[圆弧环]形(?:排版|构图|切图|图框)|曲线分割)|"
    r"(?:通栏|跨栏|满栏).{0,7}(?:标题|题字|文案|导读|导语|文字|图文)|"
    r"(?:[左右][边侧栏半]|[上下][部方面]).{0,7}(?:[一二三四五六七八九十\d]+[%％成]宽?|(?:文字|正文|标题|配图|图文))|"
    r"(?:每个小标题.{0,5}行|[一二三四五六七八九十\d]+分之[一二三四五六七八九十\d]+页[宽高])|"
    r"(?:[左右][边侧]是?[一两\d]?[张幅]?.{0,16}(?:水彩|插画|插图|图解|示意图|全景|图表))|"
    r"(?:左右|上下)(?:各|对称|等距|平分|分割)|[左右](?:边|侧)(?:配|放|列|排)[一二三四五六\d]+[张幅行列组]|"
    r"左文右图|右图左文|左图右文|右文左图|上图下文|上文下图|图文分[栏区]|"
    r"(?:左右|两侧|[双两二三四五六\d])(?:对称|等宽|并排|分成|分)?(?:栏|列|分栏|分屏|布局|排版|图文)|"
    r"每(?:行|栏|列|格|页).{0,9}(?:图|文|标题|排|放|占|配|卡片)|"
    r"(?:各有|各配|各放|各排|各列|各[一二三四五六\d]|分成|排成).{0,6}(?:行|列|图文|小图|卡片)|"
    r"(?:[一二三四五六九\d]行[一二三四五六\d]列|[一二三四五六九\d]宫格|[一二三四五六\d]张卡片)|"
    r"(?:栏题|栏目下|该栏|图文之间|左右各|两边各|左右对称排|分行以|版式|版面|布局|构图照搬)|"
    r"(?:照搬|参照|相同|沿用|复制|固定|统一|照着|按|沿袭).{0,17}(?:构图|分区|模板)|"
    r"(?:[上下左右]图[上下左右]文|一图[两二三四]文|每页.{0,14}(?:主图|插图|图标|大图)|"
    r"(?:顶部|页眉|上方).{0,11}(?:里填|题写|写入|写上)|(?:中央|中间|居中|中心).{0,8}(?:一幅图|一张图|插画|图片))|"
    r"(?:全页|页面|全套|整页|幻灯片|正文|标题|导语|插图|主图|大图|图文|文案|配图|文字|图像|卡片)"
    r".{0,10}(?:位于|居中|两侧|中间|居左|居右|放置|放在|置[顶底左中右]|排[在成两]|[左右][边侧栏半]|[上下]方|占.{0,7}[宽高%％])|"
    r"(?:居中|中间|正中|中央|两侧|[左右][边侧栏半]|[上下]方|底部|顶部).{0,12}"
    r"(?:主图|插图|配图|大图|文字|正文|导语|标题|题签|栏题|图文|小图|文案|卡片)|"
    r"\b(?:layout|(?:two|three|four|\d)[ -]columns?|split[ -]screen|sidebar|"
    r"cent(?:er|re)(?:ed|al)? (?:hero|image)|(?:image|text|illustration) (?:on (?:the )?)?(?:left|right)|"
    r"(?:left|right)[ -](?:image|text|panel)|\d+\s*[x×]\s*\d+ grid|"
    r"(?:image|text|illustration|cards?|panels?) (?:in|at|on) (?:the )?(?:center|sides?|top|bottom)|"
    r"(?:two|three|four|\d+)[ -](?:rows|cards|panels))\b",
    re.IGNORECASE,
)
_IN_SCENE = re.compile(
    r"图中|图内|画中|插画内部|照片中|示意图内|(?:设备|人物|物体|零件|车辆|仪表|镜头)的?[左右]侧|"
    r"within (?:the )?(?:image|illustration)|inside (?:the )?(?:photo|drawing)",
    re.IGNORECASE,
)
_STYLE = re.compile(
    r"(?:深|浅|靛|冰|墨|藏|灰|亮|暖|冷|暗|米|纯|朱|橘|湖|天|粉)?[红橙黄绿青蓝紫黑白金银灰]+色?(?!族)|"
    r"(?:行楷|宋体|黑体|楷体|宋楷体|篆书|隶书)|题签|花边|花钿|笔刷|飞白|水墨|水彩|油画|工笔|"
    r"摄影|写实|手绘|扁平|线稿|科技|极简|杂志|国风|宣纸|纸纹|金属|丝绸|渐变|无衬线|衬线|"
    r"#[a-f0-9]{6}\b|\b(?:navy|ivory|blue|red|gold|black|white|serif|sans.serif|"
    r"watercolor|photographic|minimalist|editorial|monochrome|brutalist)\b",
    re.IGNORECASE,
)


def _traits(clause):
    """Keep negation attached when geometry and appearance share a clause."""
    from skill_reference import _NEGATE

    parts = []
    for phrase in re.split(r"但(?:是)?|而是|改用|改为|换成|换为", clause):
        found = list(dict.fromkeys(_STYLE.findall(phrase)))
        if not found:
            continue
        neg = _NEGATE.search(phrase)
        if neg:
            # A veto on layout following a positive palette must not invert that palette.
            before = list(dict.fromkeys(_STYLE.findall(phrase[: neg.start()])))
            after = list(dict.fromkeys(_STYLE.findall(phrase[neg.end() :])))
            if before:
                parts.append("、".join(before))
            if after:
                parts.append(
                    neg[0] + (" " if neg[0].isascii() else "") + "、".join(after)
                )
        else:
            parts.append("、".join(found))
    return "，".join(parts)


def art_words(text, *, style=False):
    """Strip page templates clause by clause, keeping local scene relations and materials."""
    from pro_compose import position_hint

    if (
        not _PAGE.search(text.replace("左、右", "左右"))
        and position_hint(text) == "auto"
    ):
        return text.strip()
    out = []
    for segment in re.split(r"[。；;\n]|(?<!\d)\.\s+", text.strip()):
        parts = []
        for clause in re.split(r"[，,]", segment.replace("左、右", "左右")):
            clause = clause.strip()
            if not clause:
                continue
            if not style and _IN_SCENE.search(clause):
                parts.append(clause)
                continue
            if _PAGE.search(clause) or position_hint(clause) != "auto":
                if style:
                    traits = _traits(clause)
                    if traits:
                        parts.append(traits)
                else:
                    # Preserve e.g. the subject in “页面左侧插图是一台显微镜”.
                    detail = re.match(
                        r"^.{0,12}(?:插图|配图|主图|照片|画面|大图)(?:中是|是|为|展示|描绘|画出)(.+)",
                        clause,
                    )
                    if detail and not _PAGE.search(detail[1]):
                        parts.append(detail[1])
                    elif not detail:
                        # A side assignment can share a sentence with a unique subject.
                        rest = re.sub(
                            r"^(?:主体|下面|下方|上面|页面|全页)?[左右](?:侧|边|栏)"
                            r"(?:约?(?:\d+[%％]|[一二三四五六七八九]成)宽?)?(?:是|配|放|画|用|展示|描绘)?",
                            "",
                            clause,
                        )
                        if (
                            rest != clause
                            and len(rest) >= 4
                            and not _PAGE.search(rest)
                            and not re.search(
                                "标题|正文|文字|文案|段落|小图|阅读区|分栏", rest
                            )
                        ):
                            parts.append(rest)
                continue
            parts.append(clause)
        if parts:
            out.append("，".join(parts))
    return "。".join(out).rstrip("。") + ("。" if out else "")


def style_words(look):
    # A reference may specify distinct framing for covers and body pages.
    # Send those instructions only through the selected page's art plan.
    from skill_panels import PATTERNS, SCOPE

    def traits(match):
        clause = match.group()
        if SCOPE.search(clause) and any(
            re.search(p, clause) for p in PATTERNS.values()
        ):
            return _traits(clause)
        return clause

    if SCOPE.search(look):
        look = re.sub(r"[^，,。；;\n]+", traits, look)
        look = re.sub(r"[，,。；;]{2,}", "。", look).strip("，,。；;")
    return (
        "沿用配色、材质、笔触、字体和装饰语言。取景轮廓与组图方式听从本页主视觉安排，"
        "忽略样图的分栏、图文位置、行数和插图数量。按本页实测区域构图。"
        + art_words(look, style=True)
    )


def directions(layout, items, concise=False):
    """One geometric source of truth shared by the preview and the final page."""
    from skill_report import nav_note

    nav = nav_note(layout, preview=concise)
    zones = layout.get("zones", [])
    if not zones or layout.get("fixed"):
        return nav

    def extent(rect):
        x, y, w, h = rect
        return f"横向{x / 9.6:.0f}–{(x + w) / 9.6:.0f}%，纵向{y / 5.4:.0f}–{(y + h) / 5.4:.0f}%"

    geometry = nav + "图区按左上角为原点，" + "、".join(map(extent, zones)) + "。"
    if concise:
        return geometry
    order = {r["id"]: i for i, r in enumerate(items, 1)}
    groups = []
    for b in layout["boxes"]:
        n = order[b["id"]]
        if (
            groups
            and groups[-1][1] + 1 == n
            and groups[-1][2:4] == [b["x"], b["w"]]
            and 0 <= b["y"] - groups[-1][-1] < 32
        ):
            groups[-1][1] = n
            groups[-1][-1] = b["y"] + b["h"]
        else:
            groups.append([n, n, b["x"], b["w"], b["y"], b["y"] + b["h"]])
    blocks = []
    for first, last, x, w, top, bottom in groups:
        label = str(first) if first == last else f"{first}–{last}"
        blocks.append(f"第{label}段" + extent((x, top, w, bottom - top)))
    wraps = [
        f"第{order[b['id']]}段约{len(b['lines'])}行"
        for b in layout["boxes"]
        if b.get("role")
        in {"body", "claim", "reason", "action", "evidence", "boundary"}
        and len(b.get("lines", [])) > 1
    ]
    reading = ""
    if wraps:
        reading = (
            "按实测栏宽安排正文，"
            + "、".join(wraps)
            + "。行尾优先在语意停顿处换行，段尾勿单留一两个汉字或标点。"
            "数字和单位同排，正文下方保持底色平整，把高反差纹理留在图区。"
        )
    return (
        geometry
        + "按下方原文的空行计段，"
        + "、".join(blocks)
        + "。段号、行数和坐标仅供定位，不印在画面中。图内方位仅约束图中物体。"
        + reading
    )


_PAGE_POSE = re.compile(
    r"(?:标题|题字|题签|正文|文本|文字|文案|主图|竖图|横图|插画|图文).{0,7}(?:横排|竖排|横写|竖写|纵排|居[左右中]|靠[左右]|[左右上下][侧角方边栏])|"
    r"(?:横排|竖排|横写|竖写|纵排|[左右上下][侧角方边栏]).{0,8}(?:标题|题字|题签|正文|主画面|文字|竖图|横图|插画|主视觉|栏[目题])|"
    r"沿细线排|左右分列|居中排文|靠[左右]对齐|(?:正中|上下|左右)排版|[左右][上下]角.{0,8}(?:排|放|标|画)|"
    r"^(?:[上下左右][方侧边栏半]|[左右][上下]角?|页面[上下左右]|居中|图左|图右)$"
)


def reference_art(text, *, style=False):
    """Discard draft placements. Retain local object details and color vetoes."""
    kept = []
    for part in re.split(r"[，,。；;\n]", text.strip()):
        if not part:
            continue
        if _IN_SCENE.search(part) and not style:
            kept.append(part)
        elif _PAGE_POSE.search(part):
            if style and (traits := _traits(part)):
                kept.append(traits)
        elif (value := art_words(part, style=style).rstrip("。")) and not re.fullmatch(
            r"(?:大幅|小幅|单幅|整幅|一幅|横版|竖版)?(?:插图|画面|主图|配图|插画|大图|竖图|横图)",
            value,
        ):
            kept.append(value)
    return "，".join(kept)


def free_art(text, layout):
    """For style transfer keep the local subject and discard copied page framing."""
    if not layout.get("reference_purpose") or layout.get("fixed"):
        return text
    rules = layout.get("art_requests", {}).get("keep", [])
    keep = "、".join(rules)
    pieces = []
    changed = False
    for part in re.split(r"[，,。；;\n]", text):
        original = part
        if _IN_SCENE.search(part) or any(v in part for v in rules):
            pieces.append(part)
            continue
        if re.search(
            r"(?:仿|模仿|套用|沿用|仿照|参照|同|照着)?(?:原图|来图|样图|模板|参考图|参考页).{0,12}(?:布局|构图|题字|分区|字位|留白|画窗|分栏|式目录|序言式|章页式)|"
            r"^(?:仿照?|套用|沿用).{0,9}(?:封面|目录页?|章(?:节)?页|图文页)$|"
            r"(?:隔开|分隔|隔出|划分).{0,8}(?:章名|标题|文字|图文|题名)栏|"
            r"(?:竖题|横题|标[题注]竖排|居中题字).{0,12}(?:题签|标题框|章名栏|文字栏)",
            part,
        ):
            changed = True
            continue
        if not re.search(r"画窗|框|画幅|珍珠椭圆|圆形|形状", keep):
            part = re.sub(
                r"^(?:正中|画面中央|居中|页面中央|中间|[左右][侧半边]|[左右][上下]角|[上下]方)?"
                r"(?:竖向|横向|直立|细长|狭长)?(?:[一只个枚]+)?(?:珍珠|金边|花边|细线)?"
                r"(?:椭圆|圆形|长方形|方形|拱形|菱形|半圆)形?(?:珍珠|串珠|金边|花边|细线)?"
                r"(?:画框|相框|画窗|图框|边框|框|窗口)(?:中|内|里)(?:的|是|放|画|有)?",
                "",
                part,
            )
        changed |= original != part
        if part:
            pieces.append(part)
    return "，".join(pieces) if changed else text


def page_art(plan, layout):
    """Layout is page-level. Parts still describe objects and local relationships."""
    if layout and layout.get("reference_mode") == "layout":
        return {
            **plan,
            "relation": reference_art(plan["relation"]) or "按参考分区对应本页信息",
            "parts": [
                dict(
                    p,
                    at=reference_art(p["at"]) or "对应图位",
                    draw=reference_art(p["draw"]) or "按本页内容设计对应图示",
                )
                for p in plan["parts"]
            ],
        }
    if not layout or layout.get("fixed"):
        return plan
    from skill_relations import scene_notes

    parts = []
    for part in plan["parts"]:
        draw = free_art(part.get("draw", ""), layout)
        kind = layout.get("panel", {}).get("kind")
        # The second/third columns of a comparison are content. The generic
        # layout filter would also discard the subjects and numeric values.
        if kind == "columns":
            detail = draw
        elif kind in {"plot", "ledger"}:
            detail = re.sub(
                r"^(?:左侧|右侧|下方|右上|右下|左上|左下)(?=为|画|绘制|用|按|并列展示)",
                "",
                draw,
            )
        else:
            detail = art_words(draw)
        parts.append(
            {
                **part,
                "at": art_words(part.get("at", "")).rstrip("。") or "图中",
                "draw": detail
                if kind in {"columns", "plot", "ledger"}
                else scene_notes(detail, layout),
            }
        )
    return {
        **plan,
        "relation": scene_notes(
            art_words(free_art(plan.get("relation", ""), layout)), layout
        ),
        "parts": parts,
    }


def _centers(row):
    # Paragraph measurements are preferred. On shorter pages fall back to
    # high-confidence visible lines, without treating a title as the whole slide.
    groups = row.get("space", {}).get("composition", {}).get("groups", [])
    if len(groups) >= 2:
        return [g["center"] for g in groups]
    w, h = row.get("size", (0, 0))
    if not w or not h:
        return []
    points = []
    for line in row.get("observed", []):
        box = line.get("ocr_box_px")
        if not box or len(box) != 4 or line.get("confidence", 1) < 0.75:
            continue
        x, y, bw, bh = box
        if 0.16 * h < y < 0.95 * h and 0.012 * h < bh < 0.08 * h and bw > 0.1 * w:
            points.append(((x + bw / 2) / w, (y + bh / 2) / h))
    return points if len(points) >= 3 else []


def _similar(a, b):
    if not a or not b or min(len(a), len(b)) < 0.66 * max(len(a), len(b)):
        return False

    def covered(left, right):
        nearby = sum(
            any(abs(x - u) <= 0.085 and abs(y - v) <= 0.095 for u, v in right)
            for x, y in left
        )
        return nearby >= 0.80 * len(left)

    # Independent of OCR traversal, reading direction, color, and horizontal flips.
    return any(
        covered(a, other) and covered(other, a)
        for other in (b, [(1 - x, y) for x, y in b])
    )


def repeated_regions(rows, slides):
    """Compare actual paragraph positions, not planned flow names or a coarse OCR bucket."""
    order = {key: i for i, key in enumerate(slides)}
    runs, streak = [], []
    for row in rows:
        key = row["id"]
        page = slides[key]
        layout = page.get("layout", {})
        locked = (
            layout.get("fixed")
            or page.get("text_density", {}).get("mode") == "structure"
        )
        points = [] if locked else _centers(row)
        if streak and (
            order[key] != order[streak[-1][0]] + 1
            or not _similar(streak[-1][1], points)
        ):
            if len(streak) >= 3:
                runs.append([item[0] for item in streak])
            streak = []
        if points:
            streak.append((key, points))
    if len(streak) >= 3:
        runs.append([item[0] for item in streak])
    return runs


def repair_pages(runs):
    # Break every triple with the minimum number of changes, preserving both
    # ends where possible. Recompute after each revision instead of charging a retry.
    result = []
    for run in runs:
        start = 1 if len(run) % 3 == 0 else 2
        result.extend(run[start::3])
    return result


def require_variety(design):
    repairs = design.get("reflow_pages", [])
    if repairs:
        raise ValueError(
            "成图连续重复，请重排 "
            + "、".join(repairs)
            + " 的图文区域，再核对整套成图。换色和左右镜像仍算同版。"
        )
