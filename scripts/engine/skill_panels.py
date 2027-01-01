"""Measured text, pictures and section bindings for the optional reference layouts."""

from __future__ import annotations

import re

from skill_framing import NEGATION, preferences

WINDOWS = {"quatrefoil": "海棠窗", "ruyi": "如意窗", "fan": "扇形窗", "arch": "大弧窗"}
NAMES = {
    "window": "异形开窗题页",
    "index_grid": "四项目录与侧图",
    "chapter_badge": "章牌与题字",
    "node_labels": "时间节点与分栏解读",
    "caption_top": "上图下文",
    "caption_bottom": "上文下图",
    "detail_band": "上方通景与下方双图解读",
    "wings": "中央主景与两翼图文",
    "staggered": "上下两组图文交错",
    "feature_pair": "一幅主图与两组细节",
    "four_sections": "四组图文分两行对读",
}
BRIEF = {
    "window": "主景从页边入画，题字在窗外留白处，沿用全套的题字、颜色和边饰。",
    "index_grid": "目录四项按左上、右上、左下、右下排列，仅保留原有序号，侧图为一幅完整场景。",
    "chapter_badge": "仅将原有章号放入章牌，章名、副题在它下方居中。各章沿用同款章牌与字形，换成本章主体。",
    "node_labels": "横排实景节点，用细线连接，每个节点正下方是自己的小标题和整节说明，时间沿用原文。",
    "caption_top": "各栏独立取景，图在上，小标题和整节说明在对应图下，图底共线。",
    "caption_bottom": "各栏从小标题和整节说明开始，对应画面在本栏下方，同排图顶共线。",
    "detail_band": "第一个图区是横贯上方的完整场景，下面左右两组各有一幅独立近景和紧邻的原文。",
    "wings": "第一个图区居中展示共同主体，左、右各有一幅局部图，各节说明放在对应局部下方。",
    "staggered": "先读上行左图和右侧说明，再读下行左侧说明和右图。两图同尺度，图文隔出空隙，段落左对齐。",
    "feature_pair": "第一幅主景占左栏上方，第一节在图下。右栏从上到下两处细节各自左图右文，标清主次，保持相同光向。",
    "four_sections": "按左上、右上、左下、右下的顺序，各节小图紧邻本节文字左侧。图幅一致，用留白分组，不画四个外框。",
}
FLOWS = {
    "window": ("portrait", "auto"),
    "chapter_badge": ("portrait", "auto"),
    "index_grid": ("portrait", "auto"),
    "node_labels": ("frieze", "above"),
    "caption_top": ("aligned", "above"),
    "caption_bottom": ("aligned", "bottom"),
    "detail_band": ("pair", "pair"),
    "wings": ("focus", "center"),
    "staggered": ("essay", "interleaved"),
    "feature_pair": ("essay", "interleaved"),
    "four_sections": ("aligned", "interleaved"),
}
PATTERNS = {
    "quatrefoil": r"海棠(?:形)?(?:锦窗|花窗|窗|图框)",
    "ruyi": r"如意(?:形)?(?:锦窗|花窗|窗|图框)",
    "fan": r"扇形(?:锦窗|花窗|窗|图框|开窗)",
    "arch": r"大弧窗|弧形(?:锦窗|开窗|图框)",
    "chapter_badge": r"章牌|章节号徽章|章次花牌",
    "index_grid": r"四宫格目录|(?:目录|四章|四项).{0,16}(?:两行两列|四宫格)",
    "wings": r"(?:中央|居中|中间).{0,6}(?:主景|主图|大图).{0,8}(?:两翼|左右各|两侧各)",
    "detail_band": r"(?:上方|顶部|上部).{0,6}(?:通景|全景|横图).{0,10}(?:双图|两组|两幅)",
    "caption_top": r"上图下文|图在(?:文字|正文)上方",
    "caption_bottom": r"上文下图|图在(?:文字|正文)下方",
    "node_labels": r"时间节点.{0,6}分栏|时间轴.{0,6}分栏",
    "staggered": r"上下.{0,5}图文交错|图文.{0,4}上下交错|上左图.{0,6}下右图",
    "feature_pair": r"(?:一幅|一张|左侧)?主图.{0,8}(?:两组|两幅|两处|两张)细节",
    "four_sections": r"四组图文.{0,6}(?:两行|四格|田字格)|两行两列.{0,6}(?:四组)?图文",
}
SCOPES = {
    "封面": {"cover", "封面", "title"},
    "目录": {"agenda", "目录"},
    "章节": {"section-divider", "过渡"},
    "尾页": {"closing", "结尾", "结束", "conclusion"},
    "内页": {"content", "正文", "body"},
}
SCOPE = re.compile(r"封面|目录|章节(?:页)?|过渡页|尾页|封底|结尾页|内页|正文页")
ALIASES = {
    "章节页": "章节",
    "过渡页": "章节",
    "封底": "尾页",
    "结尾页": "尾页",
    "正文页": "内页",
}
TWO = {"wings", "detail_band"}
SECTION_LAYOUTS = {2: "staggered", 3: "feature_pair", 4: "four_sections"}
CAPTIONS = {"caption_top", "caption_bottom", "node_labels"}
NUMBER = re.compile(r"第?[一二三四五六七八九十百零〇\d]{1,3}[章篇节]?")


def motifs(style, page, role):
    """Specific page hints take priority. A scoped instruction never leaks to other pages."""
    style = style if isinstance(style, dict) else {}
    tags = style.get("motifs")
    chosen = [str(page.get("motif", ""))]
    general = (
        [name for name in tags if isinstance(name, str)]
        if isinstance(tags, list)
        else []
    )
    blocked = set()
    for source, local in (
        (style.get("authorization"), False),
        (page.get("visual_brief"), True),
        (style.get("visual_spec"), False),
    ):
        for text in re.split(r"[，,。；;\n]|但是|改用", str(source or "")):
            scopes = [ALIASES.get(t, t) for t in SCOPE.findall(text)]
            if scopes and not any(role in SCOPES[t] for t in scopes):
                continue
            for key, pattern in PATTERNS.items():
                m = re.search(pattern, text)
                if m:
                    if NEGATION.search(text[: m.start()]):
                        blocked.add(key)
                    else:
                        (chosen if scopes or local else general).append(key)
    return [name for name in chosen + general if name and name not in blocked], blocked


def agenda(rest, parts):
    """Keep four complete entries. Never manufacture a number or discard a lead."""
    if len(rest) not in (4, 8, 12):
        return []
    stride = len(rest) // 4
    entries = [rest[i : i + stride] for i in range(0, len(rest), stride)]
    if len(parts) == 4 and any(
        not set(p.get("refs", [])).issubset(r["id"] for r in group)
        for p, group in zip(parts, entries, strict=True)
    ):
        return []
    roles = [r["role"] for r in entries[0]]
    if roles.count("subheading") != 1 or set(roles) - {"subheading", "label"}:
        return []
    if any([r["role"] for r in group] != roles for group in entries):
        return []
    return entries


def bindings(groups, parts, offset):
    """Only bind a view to the particular prose it explains, in reading order."""
    matched = []
    for i, (g, part) in enumerate(zip(groups, parts, strict=True)):
        ids = [row["id"] for row in g]
        refs = part.get("refs", [])
        prose = {r["id"] for r in g[1:] if r["role"] not in {"source", "unit", "label"}}
        if (
            g[0]["role"] != "subheading"
            or not prose.intersection(refs)
            or not set(refs).issubset(ids)
        ):
            return []
        matched.append(
            {"part": part["id"], "refs": refs, "zone": i + offset, "items": ids}
        )
    return matched


def section_layout(spec, page, slide, groups, parts, tags, blocked, avoid_side):
    """Opt in only if each distinct scene explains one whole, adjacent section."""
    n = len(parts)
    key = SECTION_LAYOUTS[n]
    mode = slide.get("visual_plan", {}).get("kind")
    relation = str(slide["visual_plan"].get("relation", "")).strip()
    if (
        key in blocked
        or not relation
        or slide["role"] not in SCOPES["内页"]
        or avoid_side
        or mode in {"mechanism", "typography", "timeline"}
        or re.search(
            r"同一(?:幅|张|处|个?画面|个?场景)|紧挨|同框|整幅|连续长卷|连成一|不可拆|一体呈现",
            relation + "。" + str(page.get("visual_brief", "")),
        )
    ):
        return
    explicit = key in tags
    wanted, excluded = preferences(spec.get("style"))
    if key == "four_sections" and "grid" in excluded:
        return
    if not explicit:
        # A pair of parallel views intended for direct inspection keeps a shared baseline.
        if (
            set(tags) & (TWO | CAPTIONS | set(WINDOWS) | set(SECTION_LAYOUTS.values()))
            or page.get("motif")
            or mode == "process"
            or (n >= 3 and set(wanted) & {"gallery", "rings", "grid", "insets"})
        ):
            return
        if n == 2:
            if mode != "comparison" or re.search(
                r"同一.{0,3}角度|并排|共用.{0,4}基线|并列对照", relation
            ):
                return
        elif n == 3:
            if mode not in {"evidence", "spatial", "structure"}:
                return
        elif mode not in {"evidence", "structure", "spatial", "comparison"}:
            return
    matched = bindings(groups, parts, 0)
    if matched:
        return {
            "kind": key,
            "window": next((t for t in tags if t in WINDOWS), ""),
            "groups": matched,
            "automatic": not explicit,
        }


def pattern_for(spec, page, slide, rest, groups, avoid_side):
    plan = slide.get("visual_plan") or {}
    parts = plan.get("parts") or []
    role = slide["role"]
    tags, blocked = motifs(spec.get("style"), page, role)
    window = next((k for k in tags if k in WINDOWS), "")
    descriptor = {"window": window, "groups": []}
    if role in SCOPES["封面"] | SCOPES["尾页"]:
        if window and not avoid_side and all(r["role"] == "label" for r in rest):
            return dict(descriptor, kind="window")
        return
    if role in SCOPES["目录"]:
        if not avoid_side and "index_grid" in tags:
            entries = agenda(rest, parts)
            if entries:
                return dict(descriptor, kind="index_grid", entries=entries)
        return
    if role in SCOPES["章节"]:
        if (
            not avoid_side
            and "chapter_badge" in tags
            and 1 <= len(rest) <= 2
            and all(r["role"] == "label" for r in rest)
            and NUMBER.fullmatch(rest[0]["text"].strip())
        ):
            return dict(descriptor, kind="chapter_badge")
        return
    n = len(parts)
    if n not in (2, 3, 4) or n != len(groups):
        return
    ids = [p.get("id") for p in parts]
    shots = {str(p.get("draw", "")).strip() for p in parts}
    if (
        not all(ids)
        or len(set(ids)) != n
        or len(shots) != n
        or "" in shots
        or page.get("scene_sequence", ids) != ids
    ):
        return
    kind = plan.get("kind")
    local = section_layout(spec, page, slide, groups, parts, tags, blocked, avoid_side)
    if local and (not local["automatic"] or n == 2 or "scene_sequence" not in page):
        return local
    allowed = (
        TWO
        if n == 2
        else CAPTIONS
        if kind == "timeline"
        else CAPTIONS - {"node_labels"}
    )
    chosen = next((t for t in tags if t in allowed), None)
    if n == 2:
        if (
            not chosen
            or not str(plan.get("relation", "")).strip()
            or (avoid_side and chosen == "wings")
        ):
            return
    else:
        if not chosen and (
            "scene_sequence" not in page
            or (kind == "process" and n == 3 and "insets" in tags)
        ):
            return
        if not chosen:
            chosen = {"timeline": "node_labels", "process": "caption_bottom"}.get(
                kind, "caption_top"
            )
        if chosen in blocked:
            return
        _, excluded = preferences(spec.get("style"))
        if ("rings" if chosen == "node_labels" else "gallery") in excluded:
            return
        if chosen == "node_labels" and not window and "rings" in tags:
            descriptor["contour"] = "rings"
    matches = bindings(groups, parts, int(n == 2))
    if matches:
        return dict(descriptor, kind=chosen, groups=matches)


def art_plan(panel, items):
    if panel.get("relation_layout"):
        from skill_relations import art_plan as relational_art

        return relational_art(panel, items)
    from skill_report import TYPES

    kind, groups = panel["kind"], panel["groups"]
    brief = TYPES[kind][4] if kind in TYPES else BRIEF[kind]
    if panel.get("contour") == "rings":
        brief += "每个节点各用一个圆形实景，圆边等大。"
    if panel["window"]:
        window = WINDOWS[panel["window"]]
        target = "各局部" if kind in TWO else "各图" if groups else "主景"
        brief += f"{target}用{window}取景，窗形只作图像边界，文字留在窗外。"
    if groups:
        targets = "、".join(str(g["zone"] + 1) for g in groups)
        brief += f"下文{len(groups)}处观察点依次放入第{targets}个图区"
        if kind == "conclusion_side":
            brief += "。已有短标签放在对应图下，若有共同说明则跨整排居中。最后一节的正文只放右栏。"
        elif kind == "photo_bookends":
            brief += "。两图分别呼应上方和中间的文字，不复写原文。"
        else:
            brief += "，整节文字留在本组，只排一次，不添编号或图注。"
    order = {r["id"]: i for i, r in enumerate(items, 1)}
    result = {
        "shape": panel.get("contour", kind),
        "accent": "captions" if groups else "quiet",
        "paragraphs": [order[g["items"][0]] for g in groups],
        "instruction": brief,
    }
    if groups:
        result["frames"] = groups
    return result


def shift(boxes, dy, center=False):
    for box in boxes:
        box["y"] = round(box["y"] + dy, 2)
        if center:
            box["align"] = "center"
    return boxes


def section_boxes(kind, pack, groups, left, y, width, room, em, ts):
    """Pack real lines first. Give back image width when a paragraph gains a line."""
    gap, gutter = 22, 16
    height = (room - gap) / 2
    if height < 128:
        return
    if kind == "staggered":
        sizes = (0.425, 0.385, 0.345, 0.31)
    elif kind == "feature_pair":
        sizes = (0.425, 0.39, 0.36)
    else:
        sizes = (0.36, 0.32, 0.29)
    for ratio in sizes:
        boxes, zones = [], []
        if kind == "feature_pair":
            lead_width = round(width * ratio)
            words, text_height = pack(groups[0], left, 0, lead_width, em, ts)
            hero = room - text_height - gutter
            if hero < max(156, room * 0.48):
                continue
            zones.append([left, y, lead_width, hero])
            boxes.extend(shift(words, y + hero + gutter))
        for i, group in enumerate(groups[len(zones) :], len(zones)):
            if kind == "staggered":
                block, span, row = left, width, i
                art = round(span * ratio)
            elif kind == "feature_pair":
                block, span, row = (
                    left + lead_width + gap,
                    width - lead_width - gap,
                    i - 1,
                )
                art = min(round(span * 0.34), height)
            else:
                span = (width - gap) / 2
                block, row = left + (span + gap) * (i % 2), i // 2
                art = round(span * ratio)
            top = y + row * (height + gap)
            reverse = kind == "staggered" and i == 1
            x = block if reverse else block + art + gutter
            text_width = span - art - gutter
            words, h = pack(group, x, 0, text_width, em, ts)
            if (
                h > height - 2
                or text_width < 11 * em
                or art < 116
                or any(
                    b["wide"] or (b["role"] == "subheading" and len(b["lines"]) > 1)
                    for b in words
                )
            ):
                break
            boxes.extend(shift(words, top + (height - h) / 2))
            zones.append([block + span - art if reverse else block, top, art, height])
        if len(zones) == len(groups):
            return boxes, zones


def offer_panels(
    pattern, register, pack, titles, lead, groups, rest, em, ts, m, recent
):
    """Use the normal font packer for every item, including numerals."""
    if pattern.get("relation_layout"):
        from skill_relations import offer

        return offer(pattern, register, pack, titles, lead, groups, rest, em, ts, m)
    full, height, gap = 960 - 2 * m, 540 - 2 * m, 18
    k = pattern["kind"]
    from skill_report import TYPES, offer_report

    if k in TYPES:
        return offer_report(pattern, register, pack, titles, rest, em, ts, m)
    layout, place = FLOWS[k]
    panel = {key: val for key, val in pattern.items() if key != "entries"}
    panel["name"] = NAMES[k]
    if layout == "portrait":
        prev = next(
            (x.get("art_side") for x in reversed(recent) if x.get("family") == "side"),
            "left",
        )
        place = "right" if prev == "left" else "left"
        w = round(full * {"window": 0.54, "chapter_badge": 0.63, "index_grid": 0.72}[k])
        x = m if place == "right" else 960 - m - w
        zones = [[m if place == "left" else x + w + gap, m, full - w - gap, height]]
        if k == "chapter_badge":
            boxes, used = pack(titles + rest[1:], x, 0, w, em, ts)
            badge, bh = pack(rest[:1], x + (w - 100) / 2, 0, 100, em + 7, ts)
            if len(badge[0]["lines"]) != 1:
                return
            top = m + (height - used - bh - 28) / 2
            shift(boxes, top + bh + 28, True)
            boxes += shift(badge, top, True)
        elif k == "index_grid":
            boxes, used = pack(titles, x, 0, w, em, ts)
            cw = (w - gap) / 2
            rows = []
            for i, group in enumerate(pattern["entries"]):
                left = x + (cw + gap) * (i % 2)
                if group[0]["role"] == "label" and NUMBER.fullmatch(group[0]["text"]):
                    num, nh = pack(group[:1], left, 0, 62, em + 4, ts)
                    if len(num[0]["lines"]) != 1:
                        return
                    words, wh = pack(group[1:], left + 72, 0, cw - 72, em, ts)
                    rows.append(
                        (shift(num, max(0, wh - nh) / 2, True) + words, max(nh, wh))
                    )
                else:
                    rows.append(pack(group, left, 0, cw, em, ts))
            rh = max(h for _, h in rows)
            top = m + (height - used - 2 * rh - 86) / 2
            shift(boxes, top)
            for i, (words, _) in enumerate(rows):
                boxes += shift(words, top + used + 44 + (i // 2) * (rh + 42))
        else:
            boxes, used = pack(titles + rest, x, 0, w, em, ts)
            shift(boxes, m + (height - used) / 2, True)
    else:
        boxes, used = pack(titles + lead, m, m, full, em, ts)
        y = m + used + gap
        room = 540 - m - y
        if k in SECTION_LAYOUTS.values():
            sections = section_boxes(k, pack, groups, m, y, full, room, em, ts)
            if not sections:
                return
            words, zones = sections
            boxes.extend(words)
        elif k == "detail_band":
            cw = (full - gap) / 2
            thumb = 118
            cells = [
                pack(g, m + i * (cw + gap) + thumb + 14, 0, cw - thumb - 14, em, ts)
                for i, g in enumerate(groups)
            ]
            row = max(thumb, *(h for _, h in cells))
            hero = room - row - gap
            if hero < 118:
                return
            zones = [[m, y, full, hero]]
            for i, (words, _) in enumerate(cells):
                zones.append(
                    [
                        m + i * (cw + gap),
                        540 - m - row + (row - thumb) / 2,
                        thumb,
                        thumb,
                    ]
                )
                boxes += shift(words, 540 - m - row)
        else:
            wings = k == "wings"
            n = len(groups)
            cw = (full - 2 * gap) / 3 if wings else (full - (n - 1) * gap) / n
            xs = [m, 960 - m - cw] if wings else [m + i * (cw + gap) for i in range(n)]
            cells = [pack(g, x, 0, cw, em, ts) for g, x in zip(groups, xs, strict=True)]
            row = max(h for _, h in cells)
            art = room - row - 14
            if art < 94:
                return
            zones = [[m + cw + gap, y, cw, room]] if wings else []
            below = k == "caption_bottom"
            for x, (words, _) in zip(xs, cells):
                size = min(art, cw, 169) if k == "node_labels" else cw
                h = size if k == "node_labels" else art
                zones.append(
                    [x + (cw - size) / 2, y + (row + 14 if below else art - h), size, h]
                )
                boxes += shift(words, y if below else y + art + 14)
    if any(
        b["y"] < m - 0.01 or len(b["lines"]) > (1 if b["role"] == "subheading" else 6)
        for b in boxes
    ):
        return
    register(layout, place, em, ts, boxes, zones[0], height, zones=zones, panel=panel)
