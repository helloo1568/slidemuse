"""Measured alternatives for reports, plus navigation derived from the whole draft."""

from __future__ import annotations

import re

from skill_reading import PROSE

# Keep the same sequencing family as the closest V2 composition.
TYPES = {
    "conclusion_side": (
        "分析与右侧结论",
        "detail_band",
        "crossing",
        "above",
        (
            "左栏上方按顺序并排展示观察点，下方依次排分析。最后一节含小标题独占右侧通高色栏，"
            "使用高反差正文色，其他文字和图件都不进入结论栏。"
        ),
    ),
    "topic_rows": (
        "三行图标、短标题与正文",
        "staggered",
        "aligned",
        "interleaved",
        (
            "从上到下三行。每行左端一处简明图示，旁边排小标题及已有短标签，右边紧接这一节的整段说明。"
            "每行按较高的一侧留足空间，三段正文左端对齐，用行距分隔。"
        ),
    ),
    "photo_bookends": (
        "通栏导语与两图夹文",
        "wings",
        "pair",
        "pair",
        (
            "标题与开头文字横跨全页，下方第一幅图靠左，第二幅图靠右，两图之间只排余下原文。"
            "中间段落从上往下连读，两张图不压字，不加图注。"
        ),
    ),
}
CONTENT = {
    "content",
    "正文",
    "body",
    "case",
    "case-study",
    "案例",
    "evidence",
    "证据",
    "intro",
    "preface",
    "前言",
}
ENDS = {
    "cover",
    "title",
    "封面",
    "agenda",
    "目录",
    "qa",
    "closing",
    "结尾",
    "结束",
    "封底",
    "end",
}
DIVIDERS = {"section-divider", "section", "过渡", "章节", "章节页"}
RESULT = re.compile(
    r"结论|判断|启示|建议|选择|应对|对策|下一步|改进|再验证|重新验证|复查|回测|解决|后续|决策|看结果|行动|落地"
)
TOPICS = re.compile(
    r"能力|课程|学习|职责|行动|任务|计划|技能|实践|岗位|分工|措施|练习|工作重点|交付物|改进|策略|培养|要求|清单"
)
OPENING = re.compile(
    r"前言|序言|引言|开篇|写在前面|导言|项目回顾|工作回顾|缘起|背景|序章|开场|引子"
)
JOINED = re.compile(
    r"同一(?:幅|张|处|个?画面|个?场景)|同框|整幅|连续长卷|连成一|不可拆|一体呈现|同一.{0,3}角度|共用.{0,4}基线"
)


def _chapter_name(text):
    return re.sub(
        r"^(?:第[一二三四五六七八九十百零〇\d]+[章节篇部分]+|(?:Part\s*)?\d{1,2}[.、． ]+)"
        r"\s*[：:·｜|—-]?\s*",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    ).strip()


def navigation(spec, slides):
    """Run after copy validation so chapter labels cannot satisfy evidence or word counts."""
    from pro_compose import position_hint
    from pro_plan import _body_face, options, wrap
    from skill_composition import repeated_draft_lock

    style = spec.get("style") or {}
    intent = "。".join(
        str(v or "")
        for v in (
            style.get("authorization") if isinstance(style, dict) else "",
            spec.get("content_authorization"),
            spec.get("purpose"),
        )
    )
    if (
        spec.get("chapter_navigation") is False
        or re.search(
            r"(?:不要|不用|去掉|避免|取消|隐藏|不加|不需要|无须|禁止).{0,6}(?:导航|页眉|章名)",
            intent,
        )
        or re.search(r"(?:原样还原|照搬模板|严格套用|固定版式|保持原版式)", intent)
        or position_hint(intent) != "auto"
    ):
        return
    chapters, assigned = [], []
    current = ""
    for raw, slide in zip(spec["slides"], slides, strict=True):
        role = slide["role"]
        if role in ENDS:
            current = ""
            continue
        divider = role in DIVIDERS
        explicit = raw.get("section")
        if divider or (
            role in CONTENT and isinstance(explicit, str) and explicit.strip()
        ):
            current = _chapter_name(str(raw.get("title", "")) if divider else explicit)
            if not current or "\n" in current or len(current) > 22:
                return
            if divider or not chapters or current != chapters[-1]:
                if current in chapters:
                    return  # Repeated chapter titles are ambiguous.
                chapters.append(current)
        if not divider and role in CONTENT and current:
            assigned.append((raw, slide, current))
    if not 2 <= len(chapters) <= 6 or len({k for _, _, k in assigned}) < 2:
        return
    maximum = (872 - 8 * (len(chapters) - 1)) // len(chapters)
    face = _body_face("".join(chapters), True)
    if not face[1]:
        return
    for width in sorted({min(152, maximum), min(204, maximum), maximum}):
        if all(
            len(lines) == 1 and not wide
            for lines, wide in (
                wrap(t, face[1], 15, width - 18, True) for t in chapters
            )
        ):
            break
    else:
        return
    for raw, slide, current in assigned:
        if (
            raw.get("chapter_navigation") is False
            or not slide["items"]
            or slide["brief"]
        ):
            continue
        try:
            cfg = options(spec, raw)
        except (TypeError, ValueError, AttributeError):
            continue  # plan_page reports malformed options
        if any(
            cfg.get(k, "auto") != "auto" for k in ("composition", "art_side")
        ) and not repeated_draft_lock(spec, raw, slide, cfg):
            continue
        items = slide["items"]
        existing = [r for r in items if r["role"] == "label" and r["text"] in chapters]
        if existing and [r["text"] for r in existing] != chapters:
            continue
        if not existing:
            existing = [
                {"id": f"_chapter{i + 1}", "text": t, "role": "label"}
                for i, t in enumerate(chapters)
            ]
            if {r["id"] for r in items}.intersection(r["id"] for r in existing):
                continue
            items[1:1] = existing
        slide["chapter_nav"] = {
            "ids": [r["id"] for r in existing],
            "labels": chapters,
            "active": chapters.index(current),
            "font": face[0],
            "width": width,
        }


def place_navigation(layout, nav):
    from skill_design import contrast, readable

    colors = layout["design"]["colors"]
    paper = colors["paper"]
    accent = readable(colors["accent"], paper, 4.5)
    reverse = max(("#FFFFFF", "#000000"), key=lambda c: contrast(c, accent))
    normal = readable(colors["ink"], paper, 4.5)
    width = nav["width"]
    left = 924 - len(nav["labels"]) * (width + 8) + 8
    labels = []
    for i, (key, text) in enumerate(zip(nav["ids"], nav["labels"], strict=True)):
        active = i == nav["active"]
        labels.append(
            {
                "id": key,
                "role": "label",
                "font": nav["font"],
                "pt": 15,
                "bold": active,
                "lines": [text],
                "wide": False,
                "align": "center",
                "x": left + i * (width + 8),
                "y": 7,
                "w": width,
                "h": 22,
                "navigation": True,
                "active": active,
                "fill": accent if active else paper,
                "color": reverse if active else normal,
            }
        )
    layout["boxes"][1:1] = labels
    layout["navigation"] = {
        **nav,
        "accent": accent,
        "reverse": reverse,
        "paper": paper,
        "normal": normal,
        "left": left,
    }


def nav_note(layout, preview=False):
    nav = layout.get("navigation")
    if not nav:
        return ""
    lit = nav["active"] + 1
    text = "「" + "、".join(nav["labels"]) + "」" if preview else "原文中的章名"
    return (
        f"顶部右侧预留横排章节导航，横向{nav['left'] / 9.6:.0f}%至96%，纵向1%至6%。"
        f"按原序等宽排{text}，每个章名只印一次，仅第{lit}项用"
        f"{nav['accent']}实色底与{nav['reverse']}粗体字，其余用{nav['paper']}底和{nav['normal']}字。"
        "整套位置不变，导航下方再排标题和图文。"
        + ("" if preview else "章名已在原文内，不在正文重排。")
    )


def check_navigation(nav, image, lines):
    """Look for the approved labels and compare their measured backgrounds with both tones."""
    import numpy as np
    from pro_common import clean_word
    from skill_design import rgb

    expected = nav["labels"][nav["active"]]
    topic = {"expected": expected, "highlighted": []}
    positions = []
    accent, paper = (
        np.array(rgb(nav[key]), dtype=float) for key in ("accent", "paper")
    )
    for label in nav["labels"]:
        boxes = [
            r["ocr_box_px"]
            for r in lines
            if r.get("ocr_box_px")
            and r["ocr_box_px"][1] < 0.14 * image.height
            and clean_word(r["text"]) == clean_word(label)
        ]
        if len(boxes) != 1:
            return topic, f"复看页眉，确认章名齐全并仅高亮「{expected}」。"
        x, y, w, h = boxes[0]
        positions.append(x + w / 2)
        area = image.crop(
            (
                max(0, round(x - h * 0.4)),
                max(0, round(y)),
                min(image.width, round(x + w + h * 0.4)),
                min(image.height, round(y + h)),
            )
        )
        if min(area.size) < 2:
            return topic, "章节导航过小，请放大核对。"
        tone = np.median(np.asarray(area.convert("RGB")), axis=(0, 1))
        if np.linalg.norm(tone - accent) < np.linalg.norm(tone - paper):
            topic["highlighted"].append(label)
    if positions != sorted(positions) or topic["highlighted"] != [expected]:
        return topic, f"章节顺序或强调底色与计划不同，本页应只高亮「{expected}」。"
    return topic, ""


def report_pattern(page, slide, title, rest, ratios, avoid_side):
    """Require independent visuals with real references. Ambiguous pages keep the normal pool."""
    plan = slide.get("visual_plan") or {}
    parts = plan.get("parts") or []
    relation = str(plan.get("relation") or "").strip()
    n = len(parts)
    if (
        slide["role"] not in CONTENT
        or slide.get("brief")
        or page.get("motif")
        or slide.get("visual_first")
        or plan.get("kind")
        not in {"evidence", "structure", "process", "overview", "timeline"}
        or not relation
        or JOINED.search(relation + str(page.get("visual_brief", "")))
        or n not in (2, 3)
        or "scene_sequence" in page
        or len({p.get("draw") for p in parts if p.get("draw")}) != n
        or len({p.get("id") for p in parts if p.get("id")}) != n
    ):
        return
    ids = {r["id"] for r in rest if r["role"] not in {"source", "unit"}}
    refs = [set(p.get("refs", [])) for p in parts]
    if not all(v and v <= ids for v in refs) or len({frozenset(v) for v in refs}) != n:
        return

    def pattern(kind, items):
        return {
            "kind": kind,
            "family": TYPES[kind][1],
            "automatic": True,
            "window": "",
            "groups": [
                {"part": p["id"], "refs": p["refs"], "zone": i, "items": keys}
                for i, (p, keys) in enumerate(zip(parts, items, strict=True))
            ],
        }

    if (
        n == 2
        and not avoid_side
        and (OPENING.search(title) or slide["role"] in {"intro", "preface", "前言"})
        and len(rest) >= 2
        and all(r["role"] in PROSE for r in rest)
        and (not ratios or len(ratios) == 2 and all(0.7 <= x <= 2.25 for x in ratios))
    ):
        if rest[-1]["id"] not in refs[1] or rest[-1]["id"] in refs[0]:
            return
        return pattern("photo_bookends", [p["refs"] for p in parts])
    if ratios or avoid_side or slide.get("visual_materials"):
        return
    # A short theme can precede a run of labels. Match those by their references,
    # without rewriting the approved items or relying on draft-specific ID names.
    starts = [i for i, r in enumerate(rest) if r["role"] == "subheading"]
    if len(starts) not in (3, 4):
        return
    starts = starts[-3:]
    prefix = rest[: starts[0]]
    if sum(r["role"] != "label" for r in prefix) > 1:
        return
    divider = next(
        (j + 1 for j, r in enumerate(prefix) if r["role"] in {"claim", "subheading"}), 0
    )
    badges = prefix[divider:]
    if any(r["role"] != "label" for r in badges):
        return
    sections = [
        rest[a:b] for a, b in zip(starts, starts[1:] + [len(rest)], strict=True)
    ]
    if not all(any(r["role"] in PROSE for r in g) for g in sections):
        return
    if badges:
        shared = len(badges) == n + 1 and re.search(
            r"每|共|合计|均|各", badges[-1]["text"]
        )
        if not (len(badges) == n or shared):
            return
        if not all(b["id"] in v for b, v in zip(badges[:n], refs, strict=True)):
            return
    keys = [[r["id"] for r in g] for g in sections]
    if badges:
        for i, badge in enumerate(badges[:n]):
            keys[i].insert(1, badge["id"])
    tied = all(v <= set(g) for v, g in zip(refs, keys))
    # An action can be one of three equal responsibilities. It only closes
    # the argument when the section's subject or the supporting roles say so.
    topic = TOPICS.search(title + "".join(r["text"] for r in prefix[:divider]))
    short_labels = all(len(g) > 2 and g[1]["role"] == "label" for g in sections)
    last = sections[-1]
    outcome = RESULT.search(last[0]["text"]) or (
        not (topic or short_labels)
        and plan["kind"] != "process"
        and any(r["role"] in {"claim", "action"} for r in last)
    )
    if not tied or (plan["kind"] == "timeline" and not (badges and topic)):
        return
    if outcome and not short_labels:
        selected = pattern("conclusion_side", keys[:n])
    elif (
        n == 3
        and len(badges) in (0, 3)
        and plan["kind"] != "process"
        and (
            topic
            or short_labels
            or (
                not badges
                and all(re.search(r"图标|符号|图示", p["draw"]) for p in parts)
            )
        )
        and all(
            len(g[0]["text"]) <= 12
            and len("".join(r["text"] for r in g if r["role"] in PROSE)) >= 18
            for g in sections
        )
    ):
        selected = pattern("topic_rows", keys)
    else:
        return
    return dict(selected, header_count=divider)


def _rows(pack, groups, m, top, full, room, em, ts):
    from skill_panels import shift

    gap = 14
    for label_width in (154, 193, 228):
        cells = []
        icon = min(94, int((room - gap * 2) / 3))
        if icon < 72:
            return
        x = m + icon + gap
        for g in groups:
            split = 2 if len(g) >= 3 and g[1]["role"] == "label" else 1
            left, lh = pack(g[:split], x, 0, label_width, em, ts)
            right, rh = pack(
                g[split:],
                x + label_width + gap,
                0,
                full - icon - label_width - 2 * gap,
                em,
                ts,
            )
            if any(len(b["lines"]) > 1 for b in left):
                break
            cells.append((left, lh, right, rh, max(lh, rh, icon)))
        spare = room - sum(c[-1] for c in cells) - 2 * gap
        if len(cells) != 3 or spare < 0:
            continue
        y = top + spare / 6
        boxes, zones = [], []
        for left, lh, right, rh, h in cells:
            boxes += shift(left, y + (h - lh) / 2) + shift(right, y + (h - rh) / 2)
            zones.append([m, y + (h - icon) / 2, icon, icon])
            y += h + gap + spare / 3
        return boxes, zones


def _side(pack, rest, count, m, top, full, room, em, ts):
    from skill_panels import shift

    split = next(i for i, r in enumerate(rest) if r["role"] == "subheading")
    badges, sections = rest[:split], rest[split:]
    end = max(i for i, r in enumerate(sections) if r["role"] == "subheading")
    for share in (0.32, 0.36, 0.40):
        width = round(full * share)
        left = full - width - 28
        summary, h = pack(sections[end:], m + left + 28, 0, width, em, ts)
        words, wh = pack(sections[:end], m, 0, left, em, ts)
        cw = (left - (count - 1) * 14) / count
        cells = [
            pack([r], m + i * (cw + 14), 0, cw, em, ts)
            for i, r in enumerate(badges[:count])
        ]
        caption, cap_h = pack(badges[count:], m, 0, left, em, ts)
        ch = max((v for _, v in cells), default=0)
        art = min(140, room - wh - ch - cap_h - 26)
        if h > room - 20 or art < 72 or ch > 32:
            continue
        zones = [[m + i * (cw + 14), top, cw, art] for i in range(count)]
        labels = [b for group, _ in cells for b in shift(group, top + art + 4, True)]
        labels += shift(caption, top + art + ch + 6, True)
        for b in summary:
            b["conclusion"] = True
        return labels + shift(words, top + art + ch + cap_h + 20) + shift(
            summary, top + 12
        ), zones


def _bookends(pack, rest, m, top, full, room, em, ts):
    from skill_panels import shift

    for share in (0.32, 0.36, 0.40, 0.44):
        width = round(full * share)
        span = (full - width - 36) / 2
        words, h = pack(rest, m + span + 18, 0, width, em, ts)
        if h > room or room < 150:
            continue
        return shift(words, top + (room - h) / 2), [
            [m, top, span, room],
            [m + full - span, top, span, room],
        ]


def offer_report(pattern, register, pack, titles, rest, em, ts, m):
    kind = pattern["kind"]
    name, _, flow, placement, _ = TYPES[kind]
    full, height = 960 - 2 * m, 540 - 2 * m
    heading = rest[:-1] if kind == "photo_bookends" else rest[: pattern["header_count"]]
    boxes, used = pack(titles + heading, m, m, full, em, ts)
    y = m + used + 16
    room = 540 - m - y
    if kind == "topic_rows":
        by_id = {r["id"]: r for r in rest}
        groups = [[by_id[k] for k in g["items"]] for g in pattern["groups"]]
        fitted = _rows(pack, groups, m, y, full, room, em, ts)
    elif kind == "conclusion_side":
        fitted = _side(
            pack, rest[len(heading) :], len(pattern["groups"]), m, y, full, room, em, ts
        )
    else:
        fitted = _bookends(pack, rest[-1:], m, y, full, room, em, ts)
    if not fitted:
        return
    words, zones = fitted
    boxes += words
    if any(
        b["wide"] or (b["role"] == "subheading" and len(b["lines"]) > 1) for b in boxes
    ) or len(boxes) != len(titles) + len(rest):
        return
    panel = dict(pattern, name=name)
    if kind == "conclusion_side":
        first = next(b for b in words if b.get("conclusion"))
        panel["background"] = [first["x"] - 14, y, first["w"] + 28, room]
    register(flow, placement, em, ts, boxes, zones[0], height, zones=zones, panel=panel)
