"""Fit a 960 × 540 point page to visible copy, artwork and reading context."""

from __future__ import annotations

import math
import re
from functools import lru_cache

from pro_compose import (
    FLOWS,
    LOCATION,
    SIDES,
    check_settings,
    frames,
    offer,
    position_hint,
    reject_sides,
    rhythm,
    utilization,
)
from pro_type import CJK, SHAPE, face, option, title_look, type_choice
from pro_words import BODY, CHINESE, MIN_BODY_UNITS, units

PAGE = (960, 540)
SPECIAL = {"cover", "section-divider", "封面", "过渡", "qa"}
SPLITTER = re.compile(
    r"\n|[^\S\n]+|(?:\d{4}[ \t]*年[ \t]*)?\d{1,2}[ \t]*月[ \t]*\d{1,2}[ \t]*日"
    r"|[+-]?\d+(?:[.:,/–—-]\d+)*(?:[ \t]*(?:万亿|亿|万|千(?![米瓦])|百))?"
    r"(?:[ \t]*(?:标准箱|千瓦时|平方米|公里|分钟|小时|毫秒|千米|元|吨|件|天|人次|年|月|日|公斤|%|％|倍|km|kg|GB|MB|ms))?"
    r"|(?:每|按)?(?:平方米|千瓦时|公里|千米|分钟|小时|毫秒|公斤|标准箱|自然箱|人次)"
    r"|[a-zA-ZÀ-ɏ]+(?:[’'-][a-zA-ZÀ-ɏ]+)*|."
)
STOP_FIRST = set("，。、；：！？）》」』】”’％,.!?;:%)]")
STOP_LAST = set("（《「『【“‘([")
FLOW = {key: row[0] for key, row in FLOWS.items()}
DENSITY = {
    "thin": "正文偏少",
    "fit": "疏密合适",
    "tight": "较紧凑",
    "room": "留白较多",
    "split": "需要重排或拆页",
    "structure": "按页型安排",
    "brief": "按要求精简",
}
VIEWS = {"reading": "独立阅读", "talk": "现场投影"}


def options(spec, page):
    merged = {}
    for item in (spec, page):
        raw = item.get("layout", {})
        if not isinstance(raw, dict):
            raise ValueError("layout 应填写排版选项")  # noqa: TRY004 - collect all draft errors as validation results
        keys = set(raw) - {
            "purpose",
            "title_style",
            "title_font",
            "subtitle_font",
            "body_font",
            "number_font",
            "latin_font",
            "effect",
            "art_side",
            "composition",
            "figure_ratios",
            "authorization",
            "avoid_side",
        }
        if keys:
            raise ValueError("未识别的 layout 设置 " + "、".join(sorted(keys)))
        merged.update(raw)
    if merged.get("purpose", "auto") not in ("auto", "reading", "talk"):
        raise ValueError("layout.purpose 可选 auto、reading 或 talk")
    if merged.get("art_side", "auto") not in ("auto", "left", "right", "bottom"):
        raise ValueError("layout.art_side 可选 auto、left、right 或 bottom")
    purpose = merged.get("purpose", "auto")
    if purpose == "auto":
        use = str(spec.get("purpose", "")) + " " + str(page.get("purpose", ""))
        live = re.search(
            r"现场|投影|大屏|演讲|口头|口播|on[ -]?stage|live talk|projector",
            use,
            re.IGNORECASE,
        )
        read = re.search(r"自读|阅读|发给|精读|留档|handout|read", use, re.IGNORECASE)
        purpose = "talk" if live and not read else "reading"
    merged["purpose"] = purpose
    if "avoid_side" not in merged:
        style = spec.get("style", {})
        brief = str(page.get("visual_brief", page.get("brief", "")))
        look = str(style.get("visual_spec", "")) if isinstance(style, dict) else ""
        merged["avoid_side"] = any(
            reject_sides(s) for s in (str(spec.get("purpose", "")), look, brief)
        )
    if "authorization" in merged and not isinstance(merged["authorization"], str):
        raise ValueError("layout.authorization 请填写用户指定版式的原话")
    check_settings(merged)
    return merged


@lru_cache(maxsize=16384)
def advance(file, token, heavy=False):
    if file:
        return float(face(file, 96, heavy).getlength(token)) / 96
    return sum(1 if ord(c) >= 0x2E80 else 0.32 if c.isspace() else 0.57 for c in token)


def tokens(text):
    """Keep a number and its unit together including during a proposed page split."""
    parts = []
    for match in SPLITTER.finditer(text):
        word = match.group()
        if (
            parts
            and parts[-1] != "\n"
            and word != "\n"
            and (word[0] in STOP_FIRST or parts[-1][-1] in STOP_LAST)
        ):
            parts[-1] += word
        else:
            parts.append(word)
    from skill_layout import keep_units

    return keep_units(text, parts)


def wrap(text, fontfile, size, width, heavy=False):
    """Word advances in installed fonts, plus room for PowerPoint's punctuation handling."""
    limit = width / (size * 1.028)
    lines = []
    line = ""
    used = 0.0
    wide = False
    for token in tokens(text):
        if token == "\n":
            lines.append(line.rstrip())
            line, used = "", 0.0
            continue
        if not line and token.isspace():
            continue
        length = advance(fontfile, token, heavy)
        if used + length > limit and line and not token.isspace():
            lines.append(line.rstrip())
            line, used = "", 0.0
        if length > limit and not token.isspace():
            wide = True
        line += token
        used += length
    if line:
        lines.append(line.rstrip())
    return lines or [""], wide


def compose(text, fontfile, size, width, heavy=False, *, terms=()):
    """Choose breaks inside a native paragraph. Preserve every source character and rich run."""
    lines = []
    cuts = []
    offset = 0
    for paragraph in text.split("\n"):
        words = tokens(paragraph)
        n = len(words)
        if n > 1024:
            from skill_layout import long_lines

            pieces = long_lines(
                words,
                lambda token: advance(fontfile, token, heavy),
                width / (size * 1.028),
            )
            for i, piece in enumerate(pieces):
                if i:
                    cuts.append(offset)
                lines.append(piece.rstrip())
                offset += len(piece)
            offset += 1
            continue
        if n == 0:
            lines.append(paragraph)
            offset += len(paragraph) + 1
            continue
        limit = width / (size * 1.028)
        lengths = [advance(fontfile, word, heavy) for word in words]
        # Fewest lines first. Minimize ragged edges, favour natural pauses and avoid orphan tails.
        score = [(0, 0.0)] + [(n + 1, math.inf)] * n
        start = [0] * (n + 1)
        for left in range(n):
            if left and words[left].isspace():
                continue
            # A lone ideograph before a pause often splits a word (换 / 装。).
            # Compare breaks only among solutions with the same number of lines.
            token = words[left]
            fragment = (
                left > 0
                and len(token) > 1
                and 0x3400 <= ord(token[0]) <= 0x9FFF
                and token[1] in "，。、！？；："
            )
            term = False
            if left and terms:
                before = "".join(words[max(0, left - 2) : left])[-2:]
                after = "".join(words[left : left + 2])[:2]
                term = before + after[:1] in terms or before[-1:] + after in terms
            used = 0.0
            for stop in range(left + 1, n + 1):
                word = words[stop - 1]
                used += lengths[stop - 1]
                visible = used - (lengths[stop - 1] if word.isspace() else 0)
                if visible > limit and stop > left + 1:
                    break
                if stop < n and words[stop].isspace():
                    continue
                end = word.strip() or words[max(left, stop - 2)]
                punctuation = end[-1:] in STOP_FIRST
                gap = 1 - visible / limit
                cost = gap * gap * (0.7 if stop == n else 1.0)
                if stop == n and left and visible < min(7, limit * 0.45):
                    cost += 0.52
                if stop < n and not punctuation:
                    cost += 0.035
                if fragment:
                    cost += 0.24
                if term:
                    cost += 0.12
                value = (score[left][0] + 1, score[left][1] + cost)
                if value < score[stop]:
                    score[stop] = value
                    start[stop] = left
        if score[n][0] > n:
            from skill_layout import long_lines

            chunks = long_lines(
                words, lambda token: advance(fontfile, token, heavy), limit
            )[::-1]
            right = 0
        else:
            chunks = []
            right = n
        while right:
            left = start[right]
            chunks.append("".join(words[left:right]))
            right = left
        run = 0
        for pos, segment in enumerate(reversed(chunks)):
            if pos:
                cuts.append(offset + run)
            run += len(segment)
            lines.append(segment.rstrip())
        offset += len(paragraph) + 1
    return lines, cuts


def _side(settings, plan, page):
    if settings.get("avoid_side"):
        return "bottom" if settings.get("art_side") == "bottom" else "auto"
    side = settings.get("art_side", "auto")
    if side != "auto":
        return side
    if settings.get("composition", "auto") != "auto":
        return "auto"
    # A draft description does not lock a page to a side.
    return "auto"


def _body_face(text, bold=False):
    choices = (
        ["Microsoft YaHei", "DengXian", "SimSun", "Noto Sans SC"]
        if CJK.search(text)
        else ["Arial", "Calibri"]
    )
    from skill_fonts import local_families

    found = option(local_families(choices, cjk=bool(CJK.search(text))), text, bold)
    if found:
        return found
    from skill_font_catalog import backups, missing

    item = next(backups(text, choices[0]), None)
    if not item:
        raise ValueError(missing(text))
    return item.row()


def _section_breaks(items):
    for pos in range(1, len(items)):
        if items[pos - 1]["role"] == "subheading":
            continue
        if items[pos]["role"] == "subheading" or not any(
            e["role"] == "subheading" for e in items
        ):
            yield pos


def _blocks(items):
    groups = []
    pending = []
    for item in items:
        role = item["role"]
        if pending and (role == "subheading" or pending[0]["role"] != "subheading"):
            groups.append(pending)
            pending = []
        pending.append(item)
    if pending:
        groups.append(pending)
    return groups


def _split(items, n, available, measure):
    """Keep headed sections together. Only split a long paragraph at sentence ends."""
    parts = []
    sections = _blocks(items)
    if (
        len(sections) > 1
        and sections[0][0]["role"] == "claim"
        and measure(sections[0]) < available * 0.35
    ):
        # Attach a short lead to the first evidence. If the pair is too tall, split that evidence
        # at its own sentence ends before considering a page containing only the introduction.
        sections[:2] = [sections[0] + sections[1]]
    for block in sections:
        full = measure(block)
        if full <= available:
            parts.append(
                (
                    full,
                    [{"id": i["id"], "start": 0, "end": len(i["text"])} for i in block],
                )
            )
            continue
        # Break very long sections without splitting measurements or losing source spans.
        spans = []
        current = []

        def flush(current, spans):
            if current:
                parts.append((measure(current), list(spans)))
                current.clear()
                spans.clear()

        for row in block:
            if row["role"] == "subheading":
                current.append(row)
                spans.append({"id": row["id"], "start": 0, "end": len(row["text"])})
                continue
            txt = row["text"]
            stops = [
                m.end() for m in re.finditer(r"[。？！!?；;]\s*|\.(?:\s+|$)|\n+", txt)
            ]
            if not stops or stops[-1] != len(txt):
                stops.append(len(txt))
            start = 0
            for end in stops:
                if current and current[-1]["id"] == row["id"]:
                    test = [
                        *current[:-1],
                        dict(row, text=txt[spans[-1]["start"] : end]),
                    ]
                else:
                    test = [*current, dict(row, text=txt[start:end])]
                if (
                    measure(test) > available
                    and current
                    and current[-1]["role"] != "subheading"
                ):
                    flush(current, spans)
                if current and current[-1]["id"] == row["id"]:
                    current[-1]["text"] = txt[spans[-1]["start"] : end]
                    spans[-1]["end"] = end
                else:
                    current.append(dict(row, text=txt[start:end]))
                    spans.append({"id": row["id"], "start": start, "end": end})
                start = end
        flush(current, spans)
    if not parts:
        return []
    # For a long set of headed topics, balance pages without separating headings and evidence.
    count = 1
    used = 0
    for height, _ in parts:
        if used and used + height > available:
            count += 1
            used = 0
        used += height + 12
    count = max(min(len(parts), n), count)
    packed = []
    remain = sum(h + 12 for h, _ in parts)
    batch = []
    used = 0
    for idx, (height, spans) in enumerate(parts):
        left = max(1, count - len(packed))
        goal = remain / left
        if batch and (
            used + height > available
            or (
                left > 1
                and (
                    len(parts) - idx < left
                    or abs(used - goal) < abs(used + height + 12 - goal)
                )
            )
        ):
            packed.append(batch)
            batch = []
            remain -= used
            used = 0
        batch.extend(spans)
        used += height + 12
    if batch:
        packed.append(batch)
    return packed


def plan_page(spec, page, slide, recent=(), *, avoid=()):
    recent = recent[-5:]
    config = options(spec, page)
    from skill_composition import repeated_draft_lock

    released = repeated_draft_lock(spec, page, slide, config)
    if released:
        config.update(art_side="auto", composition="auto")
    from skill_reference import apply as apply_reference

    reference_notes, reference_auth = apply_reference(spec, page, slide, config)
    talk = config["purpose"] == "talk"
    role = slide["role"]
    cover = role in SPECIAL
    is_structural = slide["text_density"]["mode"] == "structure"
    detailed = slide["text_density"]["mode"] == "report"
    plan = slide.get("visual_plan", {})
    kind = plan.get("kind", "")
    look = (
        spec.get("style", {}).get("visual_spec", "")
        if isinstance(spec.get("style"), dict)
        else ""
    )
    brief = str(page.get("visual_brief", page.get("brief", "")))
    from skill_pairing import compose_faces, theme

    config["_theme"] = theme(spec, page, role, config)
    from skill_reference import confirmed_look

    look = confirmed_look(str(look), reference_notes)
    style = title_look(str(look), brief)
    if (
        config.get("art_side", "auto") == "auto"
        and config.get("composition", "auto") == "auto"
    ):
        user = reference_auth
        side_request = position_hint(user)
        if reject_sides(user):
            config["avoid_side"] = True
        elif (
            not config["avoid_side"]
            and side_request != "auto"
            and not re.search(r"第.{1,4}页|封面|内页|章节|结尾", user)
        ):
            config["art_side"] = side_request
    nav = slide.get("chapter_nav")
    rows = [r for r in slide["items"] if not nav or r["id"] not in nav["ids"]]
    title = next((r for r in rows if r["id"] == "_title"), None)
    headline = type_choice(title["text"] if title else "标题", role, style, config)
    from skill_reference import title_override

    title_override(headline, reference_notes)
    rest = [r for r in rows if r is not title]
    from skill_composition import header_rows, section_pairs

    lead = header_rows(rest, cover)
    body = rest[len(lead) :]
    groups = _blocks(body)
    stacks = section_pairs(groups)
    from skill_direction import footer_cells, offer_rail

    suffix = footer_cells(rows)
    sections = len(groups)
    main = "".join(i["text"] for i in rest if i["role"] in BODY)
    regular, row_fonts, typography = compose_faces(
        rest, headline, config, str(look), brief, role
    )
    tit = (
        option([headline["font"]], title["text"] if title else "", headline["bold"])
        or regular
    )
    side = _side(config, plan, page)
    requested = config.get("composition", "auto")
    if kind == "typography":
        requested = "text"
    fixed = (
        side != "auto"
        or requested != "auto"
        or reference_notes.get("reference_mode") == "layout"
    )
    ratios = config.get("figure_ratios", [])
    chart = any(
        i.get("kind") in ("chart", "table")
        for i in page.get("elements", [])
        if isinstance(i, dict)
    )
    picture = bool(
        chart
        or slide.get("visual_materials")
        or kind in {"evidence", "mechanism", "spatial", "structure"}
    )
    from skill_density import advice, decide

    budget = (
        advice(slide["text_density"], decide(spec, page, config["purpose"]), rows)
        if detailed
        else None
    )
    target = budget["target"] if budget else None
    picture = picture or bool(budget and budget["graphic"])
    heading_compact = len(title["text"]) < 13 if title else False
    margin = 36 if cover or nav else 30
    content_width = 960 - 2 * margin
    height = 540 - 2 * margin
    title_options = (
        ([64, 55, 48] if heading_compact else [46, 40, 35])
        if cover
        else (
            ([55, 47, 40, 34] if talk else [49, 43, 37, 32])
            if heading_compact
            else ([42, 38, 34] if talk else [37, 34, 31])
        )
    )
    body_sizes = ([23, 21, 20] if talk else [19, 18, 17]) if not cover else [22, 20, 18]
    title_rows = [title] if title else []
    sizes = {}

    @lru_cache(maxsize=256)
    def subordinate(width, em):
        # Fit a family of sibling headings together. Preserve a common size and a clear hierarchy.
        recommended = em + (5 if cover else 4)
        heads = [r for r in rest if r["role"] == "subheading"]
        if not heads:
            return recommended
        for candidate in range(recommended, em - 1, -1):
            if all(
                len(
                    wrap(
                        item["text"],
                        row_fonts[item["id"]][1],
                        candidate,
                        width,
                        row_fonts[item["id"]][2],
                    )[0]
                )
                == 1
                for item in heads
            ):
                return candidate
        return recommended

    def line(row, width, size, headsize):
        field = row["role"]
        token = (row["id"], row["text"], width, size, headsize if row is title else 0)
        if token in sizes:
            return sizes[token]
        f = row_fonts.get(row["id"], regular)
        em = size
        if row is title:
            f = tit
            em = headsize
        elif field == "subheading":
            em = subordinate(width, size)
        elif field == "claim":
            em = size + (1 if not cover else 3)
        elif field in ("unit", "label", "source"):
            em = size - 1
        lines, wide = wrap(row["text"], f[1], em, width, f[2])
        leading = 1.36 if row is title or field == "subheading" else 1.39
        if row is title and headline["effect"] == "wave":
            leading = 1.6
        box = {
            "id": row["id"],
            "role": field,
            "w": width,
            "h": round(len(lines) * em * leading + 1.5, 2),
            "font": f[0],
            "bold": f[2],
            "pt": em,
            "lines": lines,
            "wide": wide,
        }
        sizes[token] = box
        return box

    def pack(group, x, y, width, em, headsize):
        top = y
        boxes = []
        for i, row in enumerate(group):
            current = line(row, width, em, headsize)
            if i:
                previous = group[i - 1]["role"]
                y += (
                    (8 if cover else 10)
                    if previous == "title"
                    else 3
                    if previous == "subheading"
                    else 10
                    if row["role"] == "subheading"
                    else 7
                )
            boxes.append(dict(current, x=round(x, 2), y=round(y, 2)))
            y += current["h"]
        return boxes, round(y - top, 2)

    from layout_selection import reading_limits, score_layout, select
    from skill_framing import profile
    from skill_panels import offer_panels, pattern_for
    from skill_reading import space_sections

    pattern = (
        None
        if (fixed or chart or ratios or not title or slide.get("visual_materials"))
        else pattern_for(spec, page, slide, rest, groups, config["avoid_side"])
    )
    if (
        title
        and not (fixed or chart or cover or is_structural)
        and (not pattern or pattern.get("automatic"))
    ):
        from skill_framing import preferences
        from skill_report import report_pattern

        style = spec.get("style")
        auth = style.get("authorization") if isinstance(style, dict) else ""
        if not preferences({"authorization": auth})[0]:
            pattern = (
                report_pattern(
                    page, slide, title["text"], rest, ratios, config["avoid_side"]
                )
                or pattern
            )
    if (
        title
        and not (
            fixed
            or chart
            or ratios
            or slide.get("visual_materials")
            or page.get("motif")
        )
        and (not pattern or pattern.get("automatic"))
    ):
        from skill_relations import relation_pattern

        pattern = (
            relation_pattern(spec, page, slide, groups, lead, rest, is_structural)
            or pattern
        )
    framing = (
        {}
        if (fixed or is_structural or chart or ratios or slide.get("visual_materials"))
        else profile(spec, page, slide)
    )
    sequence_wraps = {}
    candidates = []

    def register(
        layout, placement, em, ts, boxes, art, used, balance=0, zones=None, panel=None
    ):
        if not boxes or requested not in {"auto", layout}:
            return
        if layout in SIDES and config["avoid_side"]:
            return
        zones = zones or [art]
        ratio = used / height
        frac = sum(max(0, reg[2]) * max(0, reg[3]) for reg in zones) / (960 * 540)
        fill = utilization(zones, ratios, placement)
        painted = frac * fill
        edge = (
            min((min(v[2:]) for v in frames(zones, ratios)), default=None)
            if ratios
            else None
        )
        main_lines = len(boxes[0]["lines"]) if title else 1
        fail = any(r["wide"] for r in boxes) or main_lines > (3 if cover else 2)
        if any(
            r["x"] + r["w"] > 961 or r["y"] + r["h"] > 540 - margin + 0.1 for r in boxes
        ):
            fail = True
        if layout != "text" and (
            frac
            < (
                0.045
                if panel and panel.get("relation_layout")
                else 0.028
                if panel and panel["kind"] == "topic_rows"
                else 0.055
                if panel and panel["kind"] == "conclusion_side"
                else 0.085
                if layout == "focus"
                else 0.12
            )
            or any(min(z[2:]) < 72 for z in zones)
        ):
            fail = True
        if ratios and (edge is None or edge < 24):
            fail = True
        # In the interleaved layouts the art fills the remaining height.
        # Report occupied text space, not the size of a deliberately filled figure region.
        load = ratio
        if layout not in SIDES and layout != "text" and ratio <= 1.0001:
            load = (
                max(0.35, min(0.99, 1.16 - frac))
                if layout != "focus"
                else max(0.58, min(0.98, 1.07 - frac))
            )
        rank = score_layout(
            kind=kind,
            groups=groups,
            cover=cover,
            picture=picture,
            heading_compact=heading_compact,
            height=height,
            min_body=body_sizes[-1],
            min_title=title_options[-1],
            ratios=ratios,
            layout=layout,
            placement=placement,
            em=em,
            ts=ts,
            load=load,
            frac=frac,
            fill=fill,
            edge=edge,
            main_lines=main_lines,
            fail=fail,
            ratio=ratio,
            balance=balance,
            zones=zones,
            boxes=boxes,
            recent=recent,
        )
        fits = ratio <= 1.0001 and not fail
        zones = [[round(max(0, v), 2) for v in z] for z in zones]
        candidates.append(
            {
                "_rank": rank,
                "_area": frac,
                "_fill": fill,
                "_edge": edge,
                "_limits": reading_limits(boxes, layout, ratios, fill, painted, cover),
                "flow": layout,
                "section_stacks": sections,
                "name": panel["name"] if panel else FLOW[layout],
                **({"panel": panel} if panel else {}),
                "art_side": placement,
                "body_pt": em,
                "title_pt": ts,
                "boxes": boxes,
                "art": zones[0],
                "zones": [] if layout == "text" else zones,
                "load": round(load, 3),
                "fixed": fixed,
                "family": FLOWS[layout][1],
                "art_fit": round(fill, 3),
                "art_share": round(frac, 3),
                "visible_art_share": round(painted, 3),
                "fits": fits,
            }
        )

    for em in body_sizes:
        for ts in title_options:
            if kind == "typography":
                cells, used = pack(rows, margin, margin, content_width, em, ts)
                cells = [
                    dict(
                        c,
                        align="center",
                        y=round(c["y"] + max(0, (height - used) / 2), 2),
                    )
                    for c in cells
                ]
                register("text", "none", em, ts, cells, [0, 0, 0, 0], used)
                continue
            if pattern:
                offer_panels(
                    pattern,
                    register,
                    pack,
                    title_rows,
                    lead,
                    groups,
                    rest,
                    em,
                    ts,
                    margin,
                    recent,
                )
            if (
                len(ratios) == 1
                and title
                and not (
                    fixed or cover or is_structural or chart or config["avoid_side"]
                )
            ):
                from skill_layout import offer_evidence

                offer_evidence(
                    register, pack, title_rows + lead, groups, ratios[0], em, ts, margin
                )
            if (
                len(ratios) in (3, 4)
                and kind in ("process", "timeline")
                and title
                and not (
                    fixed or cover or is_structural or chart or config["avoid_side"]
                )
                and not any(
                    r.get("panel", {}).get("kind") == "center_sequence"
                    for r in recent[-2:]
                )
                and page.get("scene_sequence") != []
            ):
                from skill_layout import offer_sequence

                offer_sequence(
                    register,
                    pack,
                    title_rows + lead,
                    groups,
                    ratios,
                    em,
                    ts,
                    margin,
                    sequence_wraps,
                )
            offer(
                register,
                pack,
                rows,
                title_rows,
                lead,
                groups,
                em,
                ts,
                margin,
                cover,
                side,
                config,
            )
            if stacks and not fixed and not cover and len(ratios) <= 2:
                sections = len(stacks)
                offer(
                    register,
                    pack,
                    rows,
                    title_rows,
                    lead,
                    stacks,
                    em,
                    ts,
                    margin,
                    cover,
                    side,
                    config,
                )
                sections = len(groups)
            widths = [0.52, 0.59, 0.67] if cover else [0.53, 0.59, 0.65, 0.70]
            for ratio in widths:
                tw = round(content_width * ratio)
                aw = content_width - tw - 24
                previous = next(
                    (
                        l.get("art_side")
                        for l in reversed(recent)
                        if l.get("family") == "side"
                    ),
                    "left",
                )
                placement = (
                    "left"
                    if side == "left" or side == "auto" and previous == "right"
                    else "right"
                )
                tx = margin if placement == "right" else 960 - margin - tw
                ax = margin if placement == "left" else 960 - margin - aw
                if side != "bottom":
                    if suffix and not (
                        fixed
                        or cover
                        or ratios
                        or chart
                        or config["avoid_side"]
                        or slide.get("visual_materials")
                    ):
                        offer_rail(
                            register, pack, suffix, em, ts, margin, placement, tw
                        )
                    boxes, used = pack(rows, tx, margin, tw, em, ts)
                    register(
                        "portrait",
                        placement,
                        em,
                        ts,
                        boxes,
                        [ax, margin, aw, height],
                        used,
                    )
                    if not cover:
                        head, first = pack(
                            title_rows + lead, margin, margin, content_width, em, ts
                        )
                        first += 15
                        col, below = pack(body, tx, margin + first, tw, em, ts)
                        if body:
                            register(
                                "side",
                                placement,
                                em,
                                ts,
                                head + col,
                                [ax, margin + first, aw, height - first],
                                first + below,
                            )
            if side in ("bottom", "auto") and not cover:
                head, first = pack(
                    title_rows + lead, margin, margin, content_width, em, ts
                )
                first += 15
                breaks = list(_section_breaks(body))
                if not breaks:
                    breaks = [len(body)]
                for cut in breaks:
                    cw = (content_width - 28) // 2 if cut < len(body) else content_width
                    left, lh = pack(body[:cut], margin, margin + first, cw, em, ts)
                    right, rh = pack(
                        body[cut:], margin + cw + 28, margin + first, cw, em, ts
                    )
                    top = first + max(lh, rh) + 16
                    remain = height - top
                    if remain < 90 and side != "bottom":
                        continue
                    register(
                        "columns",
                        "bottom",
                        em,
                        ts,
                        head + left + right,
                        [margin, margin + top, content_width, remain],
                        top + min(105, max(remain, 90)),
                        abs(lh - rh),
                    )
    illustrated = (
        ratios
        and not (fixed or cover or is_structural or chart)
        and slide.get("text_density", {}).get("mode") == "report"
        and slide["role"] in ("content", "正文", "body")
    )
    if not candidates:
        raise ValueError(
            "当前构图需要相符的段落或插图数量，请检查小标题分组或把构图改为 auto"
        )
    result, framing = select(
        candidates,
        recent,
        avoid,
        fixed=fixed,
        structural=is_structural,
        pattern=pattern,
        illustrated=illustrated,
        framing=framing,
        ratios=ratios,
    )
    result["structural"] = is_structural
    if framing:
        result["framing"] = framing
    result["protected_art"] = chart
    if any(b.get("rail") for b in result["boxes"]):
        result["name"] = "侧景与底部通栏"
    result["released_draft_lock"] = released
    result["body_groups"] = len(groups)
    result["header_count"] = len(title_rows) + len(lead)
    result["selection_share"] = result["art_share"]
    if not result["fits"] and any(c["fits"] for c in candidates):
        raise ValueError("选版结果与本机测量不一致，请保留稿件重试。")
    result["alternatives"] = [FLOW[f] for f in result["alternatives"]]
    if (
        result["fits"]
        and result["flow"] in SIDES
        and not any(b.get("rail") for b in result["boxes"])
    ):
        center = (1 - result["load"]) * height * (0.5 if cover else 0.34)
        for pos in result["boxes"]:
            pos["y"] = round(pos["y"] + center, 2)
        if result["flow"] == "side":
            result["art"][1] = round(result["art"][1] + center, 2)
            result["art"][3] = round(result["art"][3] - center, 2)
            result["art_share"] = round(
                result["art"][2] * result["art"][3] / (960 * 540), 3
            )
    space_sections(result, 540 - margin)
    result.update(reference_notes)
    result["avoid_side"] = config["avoid_side"]
    result["figure_boxes"] = frames(result["zones"], ratios)
    result["art_fit"] = round(
        utilization(result["zones"], ratios, result["art_side"]), 3
    )
    result["visible_art_share"] = (
        round(sum(v[2] * v[3] for v in result["figure_boxes"]) / (960 * 540), 3)
        if ratios
        else None
    )
    if (
        result["fits"]
        and ratios
        and (
            len(result["figure_boxes"]) != len(ratios)
            or any(min(slot[2:]) < 24 for slot in result["figure_boxes"])
        )
    ):
        result["fits"] = False
    if result["fits"]:
        from skill_layout import heading_terms

        terms = heading_terms(rows)
        source = {r["id"]: r["text"] for r in rows}
        for box in result["boxes"]:
            text = source[box["id"]]
            selected = option([box["font"]], text, box["bold"])
            pretty, breaks = compose(
                text,
                selected[1] if selected else None,
                box["pt"],
                box["w"],
                box["bold"],
                terms=terms,
            )
            if len(pretty) <= len(box["lines"]):
                box["lines"] = pretty
                if breaks:
                    box["soft_breaks"] = breaks
        from skill_layout import polish_columns

        polish_columns(result, source, terms)
    effective = slide["text_density"]["body_units"]
    note = []
    splits = []
    if not result["fits"]:
        state = "split"
        note.append(
            "当前画幅放不下完整文字和插图。按小标题或完整句子分开，保留比较条件、数字与单位。"
        )
        if any(box["wide"] for box in result["boxes"]):
            note.append("有无法断行的长词或数值，先调整栏宽或改写标题。")
        low = body_sizes[-1]

        def measure(group):
            return pack(group, 0, 0, int(content_width * 0.70), low, title_options[-1])[
                1
            ]

        room = (
            height
            - pack(title_rows, 0, 0, content_width, low, title_options[-1])[1]
            - 24
        )
        if room > 0:
            splits = _split(rest, max(2, math.ceil(result["load"])), room, measure)
        if len(splits) < 2:
            note.append(
                "先复查长标题、单段长度和图文方向，当前没有可以安全分开的段落。"
            )
    elif is_structural:
        state = "structure"
        note.append("保留标题、导向或收束作用，无需用长文填满留白。")
    elif not detailed:
        state = "brief"
        from skill_density import GENRE_NOTE

        note.append(
            GENRE_NOTE.get(
                slide["text_density"]["mode"],
                "沿用明确的短文要求，比较条件和单位仍要清楚。",
            )
        )
    elif (
        effective < (budget["minimum"] if budget else MIN_BODY_UNITS)
        or slide["text_density"]["statements"] < 3
    ):
        state = "thin"
        note.append(
            "从材料补入比较基准、原因与结果，或与相邻的同主题页合并。不能只放大数字。"
        )
    elif result["load"] > 0.955 or (budget and budget["over_by"]):
        state = "tight"
        note.append(
            "先检查重述和过长的引入，保留事实与解释。核对字号和段间距，仍过挤时按论点拆开。"
        )
    elif result["load"] < 0.62:
        state = "room"
        note.append("尚有空间，可留白或放大正文及关键图件，无需为填满页面而多写。")
    else:
        state = "fit"
        note.append("按阅读顺序排入原文，图示紧邻对应段落。")
    if budget and budget["advice"] and state != "thin":
        note.insert(0, budget["advice"])
    if not headline["available"] or regular[1] is None:
        note.append("本机有缺字或字体不可用，需看实际渲染并换用覆盖原文的字体。")
    if lead and len(lead[-1]["text"]) > 135:
        note.append("导读较长，建议把支撑细节放在相应小标题后。")
    if ratios and result["visible_art_share"] < (0.21 if cover else 0.105):
        note.append(
            f"原图按比例放入后只占整页约 {result['visible_art_share']:.0%}。优先调整图幅或分组，避免主图悬在大片留白里。"
        )
    elif result["art_fit"] < 0.4:
        note.append("插图比例与预留位置差别较大，优先换构图，保持原图完整。")
    result.update(
        purpose=config["purpose"],
        use=VIEWS[config["purpose"]],
        state=state,
        status=DENSITY[state],
        guidance=note,
        split=splits,
        headline=headline,
        body_font=regular[0],
        typography=typography,
        body_available=bool(regular[1]),
        body_han=len(CHINESE.findall(main)),
        body_units=effective,
        visible_units=units(main),
        target=target,
        budget=budget,
        graphic_priority=picture,
    )
    from skill_design import design_for
    from skill_layout import balance_summary

    result["design"] = design_for(spec, page, slide, result)
    from skill_reading import emphasis

    marks = emphasis(rows, result["design"]["colors"]["accent"])
    if any(len(v) > 1 for v in marks.values()):
        result["design"]["comparisons"] = True
    result["balance"] = balance_summary(result)
    if nav:
        from skill_report import place_navigation

        place_navigation(result, nav)
    if released:
        result["guidance"].append(
            "相邻页重复套用同类布局，已按各页内容重新选版。用户明确指定的模板可按原话标记。"
        )
    result["guidance"].extend(result["design"]["attention"])
    return result


def balance_neighbors(spec, pages, slides):
    """Keep a page that needs its particular art geometry. Vary its more flexible neighbour."""
    for i in range(1, len(slides)):
        prev = slides[i - 1].get("layout", {})
        current = slides[i].get("layout", {})
        if (
            not prev.get("fits")
            or not current.get("fits")
            or prev["fixed"]
            or prev.get("panel")
            or prev["family"] != current["family"]
        ):
            continue
        prior = [s.get("layout", {}) for s in slides[max(0, i - 6) : i - 1]]
        avoid = {current["family"]}
        if prior:
            avoid.add(prior[-1].get("family"))
        other = plan_page(spec, pages[i - 1], slides[i - 1], prior, avoid=avoid)
        if other.get("fits") and other["family"] not in avoid:
            if "figures" in prev:
                other["figures"] = prev["figures"]
            slides[i - 1]["layout"] = other
    from skill_direction import storyboard

    storyboard(slides, [s.get("layout", {}) for s in slides])


def outline(slides):
    pages = []
    for slide in slides:
        layout = slide.get("layout")
        if not layout:
            continue
        pages.append(
            {
                "id": slide["id"],
                **{
                    k: layout[k]
                    for k in (
                        "use",
                        "state",
                        "status",
                        "body_han",
                        "body_units",
                        "target",
                        "body_pt",
                        "flow",
                        "family",
                        "fixed",
                        "name",
                        "art_side",
                        "guidance",
                    )
                },
                "art_direction": layout.get("art_direction", {}),
                "title_font": layout["headline"]["local_name"],
                "typography": layout.get("typography", {}),
                "suggested_pages": max(1, len(layout["split"])),
            }
        )
    pilots = [
        s
        for s in slides
        if s.get("layout", {}).get("fits")
        and s["text_density"]["mode"] == "report"
        and s["layout"]["state"] != "thin"
    ]
    pilot = max(
        pilots,
        key=lambda s: (s["layout"]["load"], s["layout"]["body_han"]),
        default=None,
    )
    return {
        "pages": pages,
        "composition": rhythm(pages),
        "pilot": pilot["id"] if pilot else None,
        "thin": [s["id"] for s in pages if s["state"] == "thin"],
        "split": [s["id"] for s in pages if s["state"] == "split"],
        "check": [s["id"] for s in pages if s["state"] == "tight"],
        "suggested_pages": sum(s["suggested_pages"] for s in pages),
    }


def instructions(slide):
    layout = slide.get("layout")
    if not layout:
        return ""
    from skill_art import instruction
    from skill_design import instruction as design_instruction

    if layout.get("reference_mode") == "layout":
        from skill_reference import template_instructions

        return template_instructions(layout)
    if layout.get("reference_mode") == "recompose":
        from skill_reference import new_composition

        if instruction_text := new_composition(layout):
            return instruction_text
    title = layout["headline"]
    literal = next(
        (x["text"] for x in slide.get("items", ()) if x["id"] == "_title"), ""
    )
    place = LOCATION[layout["art_side"]]
    shape = FLOWS[layout["flow"]][2]
    exclusion = (
        "避开左右图文分栏，不能把整幅插图挤在正文一侧。" if layout["avoid_side"] else ""
    )
    if layout.get("section_stacks") == 2 and layout["flow"] == "pair":
        shape = "标题与导读下方并列两幅同尺度的图，两组文字各自在对应图下方连续排完"
    if layout.get("section_stacks") == 2 and layout["flow"] == "focus":
        shape = "中央一幅主图，两组文字分别在图左和图右，正文不进入主图"
    if layout.get("section_stacks", 0) < layout.get("body_groups", 0):
        shape = shape.replace("每个小节一栏", "两栏依次排入完整小节")
    if layout["flow"] == "frieze" and len({b["x"] for b in layout["boxes"]}) == 1:
        shape = "标题与导读下方是横贯页面的图序，完整说明置于图序下方"
    if layout["flow"] == "columns" and not any(b["x"] > 480 for b in layout["boxes"]):
        shape = "文字按阅读顺序在上，宽幅插图置底"
    axis = layout["art_share"]
    note = (
        (
            f"插图在{place}，预留总面积约占整页的{axis:.0%}，"
            "按下文的相对位置安排图内细节。若已有指定的内容图位置，以原位置为准。"
        )
        if layout["zones"]
        else "不要增加插画或背景文字。"
    )
    art_direction = ""
    if layout["zones"]:
        if slide.get("role") in SPECIAL:
            art_direction = (
                "用一个鲜明主体交代主题。画面自然延伸到页边，标题靠近主体，在明暗平稳处清晰露出轮廓。"
                "避免把小幅插图悬在空白底部。保留原始证据图的完整边缘。"
            )
        else:
            art_direction = (
                "整套沿用一致的题头、正文和强调色。让插图与对应说明共享对齐线，"
                "每组解释紧跟相应证据，避免所有小节都套进等大的卡片。只强调最关键的一处变化，数字要连着单位。"
            )
        if layout["flow"] in {"frieze", "panorama", "crossing"}:
            art_direction += "让横向场景沿阅读顺序展开，在有信息的地方放大细节，不能把多幅图缩成细碎图标。"
        if layout["flow"] in {"focus", "pair", "essay"}:
            art_direction += "优先保证被解释的部位足够大，图和解读按同一个顺序对应。"
    from skill_composition import directions

    geometry = directions(
        layout,
        slide.get("items", []),
        slide.get("text_density", {}).get("mode") != "report",
    )
    art_direction = (
        layout.get("art_direction", {}).get("instruction", "") + art_direction
    )
    if layout.get("art_direction", {}).get("frames"):
        shape = "保持给定的图文分区，图区内部按主视觉要求分幅，文字按原有小节连续排完"
    if any(b.get("rail") for b in layout["boxes"]):
        shape = "上部标题和正文与主景并置，末尾完整各节沿底部通栏从左至右横排"
    if layout.get("panel"):
        shape, note = layout["name"], ""
        art_direction = layout.get("art_direction", {}).get("instruction", "")
    return (
        geometry + f"按{layout['use']}设计。{exclusion}{shape}。{note}{art_direction}"
        f"标题参考{title['local_name']}的字形，{title.get('form') or SHAPE[title['kind']]}，{title['effect_name']}。"
        f"{instruction(title, literal)}"
        f"{design_instruction(layout)}"
        f"用正常清晰的正文，标题与正文的字号比例约为 {layout['title_pt'] / layout['body_pt']:.1f} 比一。"
        "艺术字只用于主标题。保持字形可辨，正文、数字、单位用清晰常规字体。"
        "这些比例、字体名和说明不印在画面上。"
    )


def preview(draft, out, artwork=None):
    """Portable planning proof. The two reading contexts never rewrite a source file."""
    import base64
    import copy
    import json
    import tempfile
    from pathlib import Path

    from pro_artwork import _assets, fit_artwork
    from pro_common import fresh, get, write
    from pro_content import validate

    spec = get(draft)
    target = fresh(out)
    original = validate(spec)
    uses = {s.get("layout", {}).get("purpose", "reading") for s in original["slides"]}
    default = next(iter(uses)) if len(uses) == 1 else "original"
    views = {}
    modes = ["reading", "talk"]
    if default == "original":
        modes.insert(0, default)
    for name in modes:
        case = copy.deepcopy(spec)
        if name != default:
            for page in case["slides"]:
                if isinstance(page.get("layout", {}), dict):
                    page["layout"] = {**page.get("layout", {}), "purpose": name}
        data = validate(case)
        if artwork and all(row.get("layout") for row in data["slides"]):
            fit_artwork(data, case, artwork)
        slides = data["slides"]
        for raw, item in zip(case["slides"], slides, strict=True):
            if "layout" in item:
                item["paper"] = item["layout"]["design"]["colors"]
        views[name] = {
            "summary": outline(slides),
            "errors": data["errors"],
            "pages": [
                {
                    k: row[k]
                    for k in ("id", "role", "items", "layout", "paper")
                    if k in row
                }
                for row in slides
            ],
        }
    report = {
        "title": str(spec.get("title") or Path(draft).stem),
        "draft_id": original["draft_id"],
        "default": default,
        "views": views,
        "has_artwork": bool(artwork),
    }
    images = {}
    if artwork:
        for item in original["slides"]:
            sources = _assets(artwork, item["id"])
            images[item["id"]] = []
            for path in sources:
                mime = "png" if path.suffix.lower() == ".png" else "jpeg"
                images[item["id"]].append(
                    "data:image/"
                    + mime
                    + ";base64,"
                    + base64.b64encode(path.read_bytes()).decode("ascii")
                )
    html = (Path(__file__).resolve().parents[1] / "data" / "pro_plan.html").read_text(
        encoding="utf-8"
    )
    from skill_pairing import preview_html

    html = preview_html(html, views)
    payload = json.dumps(
        {**report, "images": images}, ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "show"
        stage.mkdir()
        write(stage / "layout.json", report)
        (stage / "版面规划.html").write_text(
            html.replace("__LAYOUT_DATA__", payload), encoding="utf-8"
        )
        stage.rename(target)
    return {
        "file": str(target / "版面规划.html"),
        "report": str(target / "layout.json"),
        "draft_id": original["draft_id"],
        "default": default,
        "errors": original["errors"],
        "views": {
            name: {
                k: summary["summary"][k]
                for k in (
                    "pilot",
                    "thin",
                    "split",
                    "check",
                    "suggested_pages",
                    "composition",
                )
            }
            for name, summary in views.items()
        },
        "note": "按本机字体试排。拆页建议保留原文，不会改动文稿或直接决定页数。",
    }
