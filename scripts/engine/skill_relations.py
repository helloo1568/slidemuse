"""Bind approved sections to measured views. Text, subjects and relations stay local."""

import re

# Wire categories group related silhouettes. The detailed meaning stays on device.
KINDS = {
    "path": ("center_sequence", "顺序图文分组"),
    "steps": ("staggered", "阶段阶梯"),
    "exchange": ("node_labels", "交付关系链"),
    "cause": ("node_labels", "因果链"),
    "hub": ("wings", "中心结构与四处引线"),
    "duties": ("index_grid", "职责与成果对照"),
    "columns": ("caption_top", "同条件对照列"),
    "handoff": ("detail_band", "并列分工与共同复核"),
    "plot": ("feature_pair", "主图表与分项说明"),
    "ledger": ("four_sections", "明细表与逐项解释"),
    "finish": ("window", "居中收尾与下沿远景"),
}
FOCUS = {
    "path": "按原顺序读每一阶段的名称、局部图和动作，先读完一组再进入下一组。",
    "steps": "每阶的时间、动作与条件排在一起，轻微抬高表示先后，不表示数量增长。",
    "exchange": "顺着试用、决策或交付条件读清各方做什么。箭头只连接原文有依据的流向，不添加交易或已成交暗示。",
    "cause": "沿原文已说明的原因、机制和结果阅读，箭头只表示明确的因果，保留限定条件。",
    "hub": "整页只有一个结构主图。四处局部在图内定位，用短引线分别指向两侧对应的说明，引线不交叉。",
    "duties": "先读姓名或职责，再读对应工作和成果。器材和场景只作小型识别图。",
    "columns": "同一比较条件横向对齐。每列只出现一次原文，表内已有的内容不再抄到表下。",
    "handoff": "先读并列的两项职责，再看下方如何衔接。用汇合线说明协作，不用对抗标记。",
    "plot": "先读主图表，再看相关明细。注明原文中的对象、单位、时间、分组与图例，同期数据对齐，保留模拟和假设条件。不得补造数值。",
    "ledger": "明细与合计放在同一表内，数量、单价、单位和金额按列对齐。右侧逐项说明，物件只在表旁作小图，不另画大图。",
    "finish": "题字与结束语居中，沿用封面字形和颜色，物象退至下沿并降低亮度，留出完整静区。",
}
CONTENT = {"content", "正文", "body"}
CLOSING = {"closing", "结束", "结尾", "尾页"}
DATA = re.compile(
    r"柱状图|柱形图|饼图|折线图|预算表|堆叠图|条形图|环形图|散点图|统计图|[根条].{0,10}(?:柱子|色柱|等宽柱)"
)
STEP = re.compile("台阶|阶梯|逐级|分级推进")
TEAM = re.compile("分工|职责|负责人|人员组成|团队介绍|团队成员|岗位")
CHAIN = re.compile("商业模式|交付流程|供应链|产业链|采购流程|交易流程|业务模式")
CAUSAL = re.compile("原因.{0,12}(?:影响|后果|结果)|因果|导致.{0,10}(?:引发|造成)")
LOCK = re.compile(
    "逐页照搬|原样还原|严格复刻|不改版式|固定版式|保持原排版|不得调整布局"
)


def relation_pattern(spec, page, slide, groups, lead, rest, structural):
    from skill_report import JOINED

    style = spec.get("style")
    style = style if isinstance(style, dict) else {}
    auth = str(style.get("authorization") or "")
    from skill_framing import preferences

    if (
        style.get("decision") == "locked-reference"
        or LOCK.search(auth)
        or preferences({"authorization": auth})[0]
        or slide.get("visual_first")
        or page.get("scene_sequence") == []
    ):
        return
    plan = slide.get("visual_plan") or {}
    mode = plan.get("kind")
    parts = plan.get("parts") or []
    n = len(parts)
    rel = str(plan.get("relation") or "").strip()
    role = slide["role"]
    if role in CLOSING:
        if (
            n == 1
            and mode == "closing"
            and len(rest) <= 3
            and not re.search(r"左|右|斜排|竖排|同封面", auth)
            and all(r["role"] in {"claim", "label", "unit"} for r in rest)
        ):
            return descriptor("finish", [])
        return
    if (
        role not in CONTENT
        or structural
        or slide.get("brief")
        or not 3 <= n <= 6
        or n != len(groups)
        or not rel
        or mode == "typography"
        or JOINED.search(rel + str(page.get("visual_brief", "")))
        or any(not g for g in groups)
        or (lead and [b["role"] for b in lead] != ["claim"])
    ):
        return
    ids = [p.get("id") for p in parts]
    shots = [str(p.get("draw") or "").strip() for p in parts]
    if (
        not all(ids)
        or len(set(ids)) != n
        or not all(shots)
        or len(set(shots)) != n
        or page.get("scene_sequence", ids) != ids
    ):
        return
    from skill_panels import bindings

    match = bindings(groups, parts, 0)
    if not match:
        return
    title = next((b["text"] for b in slide["items"] if b["id"] == "_title"), "")
    body = "".join(b["text"] for b in rest)
    plots = [i for i, shot in enumerate(shots) if DATA.search(shot)]
    if (
        n == 3
        and "预算表" in rel
        and all("表" in shot for shot in shots)
        and "scene_sequence" not in page
    ):
        return descriptor("ledger", [dict(g, zone=0) for g in match])
    if DATA.search(rel) or plots:
        if n == 3 and plots:
            return descriptor("plot", match, primary=plots[0])
        return
    if mode == "comparison":
        if n == 3 and re.search(r"分工|衔接|配合|协作", title + rel):
            return descriptor("handoff", match)
        if n == 3 and re.search(r"对照表|对比表|同一条件|各列|按列|比较表", rel):
            return descriptor("columns", match)
        return
    if mode == "structure" and TEAM.search(title):
        return descriptor("duties", match)
    if (
        n == 4
        and mode in {"structure", "mechanism"}
        and re.search("架构|部位|主图|中心|核心部件|拆解|剖面", title + rel)
        and "scene_sequence" not in page
    ):
        return descriptor("hub", [dict(g, zone=0) for g in match])
    if mode in {"process", "timeline"}:
        key = (
            "exchange"
            if CHAIN.search(title)
            else "steps"
            if STEP.search(rel)
            else "cause"
            if CAUSAL.search(rel + body)
            else "path"
        )
        return descriptor(key, match)
    if n == 3 and mode in {"mechanism", "evidence"} and CAUSAL.search(rel):
        return descriptor("cause", match)
    if (
        n >= 4
        and mode == "structure"
        and re.search("各栏|逐一|一一对应|各自|依次", rel)
    ):
        return descriptor("path", match, parallel=True)


def descriptor(kind, groups, **extra):
    family, name = KINDS[kind]
    return dict(
        kind=kind,
        family=family,
        name=name,
        groups=groups,
        relation_layout=True,
        window="",
        automatic=False,
        **extra,
    )


def art_plan(panel, items):
    groups = panel["groups"]
    order = {r["id"]: i for i, r in enumerate(items, 1)}
    note = panel["reading"]
    if groups:
        if panel["kind"] == "ledger":
            note += "各项按原顺序对应左侧表内的行，明细多行可合用一段说明。"
        elif panel["kind"] == "hub":
            note += "四个观察点依次对应左上、左下、右上、右下的文字，全在同一主图内，不另画四张大图。"
        else:
            note += "各观察点与小节按原序一一对应。"
        note += "各节标题与完整说明紧邻图件，禁止把正文抽离另排或重复标题。"
    return {
        "shape": panel["kind"],
        "accent": "quiet",
        "frames": groups,
        "paragraphs": [order[g["items"][0]] for g in groups],
        "instruction": note,
    }


def offer(pattern, register, pack, titles, lead, groups, rest, em, ts, m):
    from skill_panels import shift

    kind = pattern["kind"]
    full, height = 960 - m * 2, 540 - m * 2
    gap = 16

    def send(boxes, zones, note, flow="aligned", placement="interleaved", family=None):
        if not zones or any(min(z[2:]) < 72 for z in zones):
            return
        if any(
            b["wide"] or b["y"] < m - 0.1 or b["y"] + b["h"] > 540 - m + 0.1
            for b in boxes
        ):
            return
        register(
            flow,
            placement,
            em,
            ts,
            boxes,
            zones[0],
            height,
            zones=zones,
            panel=dict(pattern, reading=note, family=family or pattern["family"]),
        )

    if kind == "finish":
        boxes, h = pack(titles + rest, m + 60, 0, full - 120, em, ts)
        ah = min(height * 0.4, height - h - 48)
        send(
            shift(boxes, (540 - ah - h) / 2, True),
            [[m, 540 - m - ah, full, ah]],
            "上方题字和结束语居中，远景仅在底部。",
            "frieze",
            "bottom",
        )
        return
    # Fit the judgement beside the title or reserve it for the final takeaway.
    footer = (
        kind in {"steps", "columns", "hub", "cause", "handoff"}
        or (kind == "path" and len(groups) == 4)
        or (kind == "duties" and len(groups) == 3)
    )
    title_width = round(full * 0.34)
    head, h = pack(titles, m, 0, title_width if lead and not footer else full, em, ts)
    if len(head[0]["lines"]) > 1:
        footer = True
        head, h = pack(titles, m, 0, full, em, ts)
    start, end = m + h + 12, 540 - m
    note = ""
    if lead and not footer:
        w = full - title_width - gap
        claim, ch = pack(lead, m + title_width + gap, 0, w, em, ts)
        start = m + max(h, ch) + 12
        shift(head, max(0, ch - h) / 2)
        head += shift(claim, max(0, h - ch) / 2)
        note = "判断句在标题右侧，按正文大小排印。"
    elif lead:
        claim, ch = pack(lead, m, 0, full, em, ts)
        head += shift(claim, end - ch - m, True)
        end -= ch + 12
        note = "判断句只在页底收束，字号接近正文。"
    shift(head, m)
    room = end - start
    if room < 100:
        return
    if kind == "hub":
        for share in (0.30, 0.33, 0.35):
            w = round(full * share)
            boxes = head.copy()
            for i, group in enumerate(groups):
                col, row = divmod(i, 2)
                x = m if not col else 960 - m - w
                rows, rh = pack(group, x, 0, w, em, ts)
                cell = (room - gap) / 2
                if rh > cell:
                    break
                boxes.extend(shift(rows, start + row * (cell + gap) + (cell - rh) / 2))
            else:
                send(
                    boxes,
                    [[m + w + gap, start, full - 2 * (w + gap), room]],
                    note,
                    "focus",
                    "center",
                )
                return
        return
    if kind == "ledger":
        for share in (0.50, 0.46, 0.42):
            width = round(full * share)
            rows = [
                pack(g, m + width + gap, 0, full - width - gap, em, ts) for g in groups
            ]
            space = (room - sum(rh for _, rh in rows)) / (len(rows) - 1)
            if space < 10:
                continue
            boxes, y = head.copy(), start
            for b, rh in rows:
                boxes.extend(shift(b, y))
                y += rh + space
            send(boxes, [[m, start, width, room]], note, "crossing", "above")
            return
        return
    if kind == "plot":
        main = pattern["primary"]
        for share in (0.50, 0.46, 0.54, 0.42):
            w = round(full * share)
            side = full - w - gap
            boxes, zones = head.copy(), []
            others = {
                i: pack(g, m + w + gap, 0, side, em, ts)
                for i, g in enumerate(groups)
                if i != main
            }
            ah = (room - gap - sum(rh + 8 for _, rh in others.values())) / len(others)
            y = start
            for i, group in enumerate(groups):
                if i == main:
                    rows, rh = pack(group, m, 0, w, em, ts)
                    zones.append([m, start, w, room - rh - 10])
                    boxes.extend(shift(rows, end - rh))
                else:
                    rows, rh = others[i]
                    zones.append([m + w + gap, y, side, ah])
                    boxes.extend(shift(rows, y + ah + 8))
                    y += ah + 8 + rh + gap
            if min(z[3] for z in zones) >= 72:
                send(
                    boxes,
                    zones,
                    note
                    + f"第{main + 1}组为左侧主图表，另两组按原序在右侧上下排列。装置只作局部说明。",
                )
                return
        return

    n = len(groups)
    choices = {3: [(3,)], 4: [(2, 2)], 5: [(3, 2), (2, 3)], 6: [(3, 3)]}[n]
    if kind == "handoff":
        choices = [(2, 1)]
    for counts in choices:
        bands = []
        index = 0
        for count in counts:
            w = (full - gap * (count - 1)) / count
            cells = []
            for col in range(count):
                x = m + (w + gap) * col
                group = groups[index]
                index += 1
                # Short, wide rows put a detail beside the text. Compact rows
                # put the thumbnail beside the label to keep all prose full-width.
                if count <= 2:
                    aw = round(w * (0.26 if count == 2 else 0.23))
                    b, bh = pack(group, x + aw + 12, 0, w - aw - 12, em, ts)
                    zone = [x, 0, aw, max(76, bh)]
                    used = zone[3]
                elif len(counts) == 2 or kind == "duties":
                    aw = 108 if len(counts) == 1 else 78
                    cap, ch = pack(group[:1], x + aw + 10, 0, w - aw - 10, em, ts)
                    prose, ph = pack(group[1:], x, 0, w, em, ts)
                    ah = max(aw, ch)
                    b = shift(cap, (ah - ch) / 2) + shift(prose, ah + 6)
                    zone, used = [x, 0, aw, ah], ah + 6 + ph
                else:
                    b, bh = pack(group, x, 0, w, em, ts)
                    zone, used = [x, 0, w, 0], bh + 12
                cells.append((b, zone, used))
            lift = 10 if kind == "steps" else 0
            bands.append((cells, max(c[2] for c in cells) + lift * (count - 1)))
        spare = room - sum(bh for _, bh in bands) - gap * (len(bands) - 1)
        if spare < 0:
            continue
        boxes, zones = head.copy(), []
        top = start
        for cells, bh in bands:
            extra = spare / len(bands)
            for col, (b, zone, used) in enumerate(cells):
                y = top + (len(cells) - col - 1) * lift
                if not zone[3]:
                    zone[3] = extra
                    dy = extra + 12
                else:
                    y += extra * 0.5
                    dy = 0
                zone[1] = y
                zones.append(zone)
                boxes.extend(shift(b, y + dy))
            top += bh + extra + gap
        reading = note + (
            "从左到右读完一行。"
            if len(counts) == 1
            else f"上行{counts[0]}组、下行{counts[1]}组，逐行从左到右读。"
        )
        if kind in {"path", "steps"}:
            reading += (
                "并列各项共用基线，不加流程箭头。"
                if pattern.get("parallel")
                else "按实际先后衔接，换行处用留白分开，连线不得穿过文字。"
            )
        send(
            boxes, zones, reading, family="caption_bottom" if counts == (2, 3) else None
        )


def scene_notes(text, layout):
    """Discard conflicting draft layout terms, never edit visible copy or values."""
    p = layout.get("panel") or {}
    if not p.get("relation_layout") and not layout.get("planned_items"):
        return text
    if layout.get("planned_items"):
        text = re.sub(
            r"(?:金色)?(?:麦穗|桂冠|奖章|奖杯)(?:环绕|包围|围绕)?的?", "", text
        )
        if p.get("kind") == "topic_rows":
            text = re.sub(r"(?:上方|下方)(?:是|为)", "", text)
    if not p.get("relation_layout"):
        return text
    kind = p["kind"]
    if kind == "handoff":
        text = re.sub(
            r"(?:中央|中间)?(?:用|以)?(?:金色)?\s*[Vv][Ss]\s*(?:分隔|分开|隔开)?",
            "用汇合线衔接",
            text,
        )
    if kind == "steps":
        text = re.sub(r"从左下的(.{1,25}?)走向右上的", r"从\1走向", text)
    if kind in {"plot", "ledger", "columns"}:
        text = re.sub(
            r"(^|[。；，])(?:全页)?(?:下方左侧|右侧上下排列|左侧|右侧|中间|右下|右上|左下|左上|下方)(?:为|放|用|是)?",
            r"\1",
            text,
        )
    if kind == "path":
        text = re.sub(
            r"(?:横向排|横排|等宽节点|沿水平方向等距展开|横幅导语下|下方为|图下用|两三行|放在共用的.{0,10}展示台上)",
            "",
            text,
        )
        text = re.sub(r"([一二三四五六\d]个)([，。])", r"\1节点\2", text)
    return re.sub(r"[，。]{2,}", "。", text.strip("，"))


def hierarchy(slide, layout, style):
    """Use the same emphasis in previews and final jobs, with no added captions."""
    if (
        slide.get("role") not in CONTENT
        or layout.get("fixed")
        or layout.get("protected_art")
        or layout.get("figure_boxes")
        or slide.get("visual_materials")
        or style.get("decision") == "locked-reference"
        or LOCK.search(str(style.get("authorization", "")))
    ):
        return ""
    title = next((r["text"] for r in slide["items"] if r["role"] == "title"), "")
    copy = "".join(r["text"] for r in slide["items"])
    plan = slide.get("visual_plan") or {}
    notes = []
    if re.search("拟交付|计划交付|预期成果|成果规划|拟提交", copy) and not re.search(
        "荣誉|奖|颁发|表彰|麦穗|桂冠", copy + str(style.get("authorization", ""))
    ):
        layout["planned_items"] = True
        notes.append("计划交付只展示待验收的成果，不使用获奖符号。")
    if DATA.search(str(plan.get("relation", ""))):
        notes.append(
            "图表分组直接对应原文对象与单位，颜色有明确所指，数字和单位一起强调，最多突出两组。"
        )
    if TEAM.search(title) and plan.get("kind") == "structure":
        notes.append("在原处突出已有姓名和分工，不重复列名单。")
    if len(plan.get("parts", [])) >= 3 and not re.search(
        "等亮|等大|每.{1,5}(?:光效|装饰|底座|金框)", str(style.get("authorization", ""))
    ):
        notes.append(
            "比较对象保持同尺度，其余细节降低反差。装饰只点一次，避免每组都加亮框和发光底座。"
        )
    if any(r["role"] == "claim" for r in slide["items"]):
        notes.append("判断句低于主标题一层，不另加大号横幅。")
    return "".join(notes)


def review_reading(rows, slides, add):
    """Look at actual OCR positions, not planning rectangles. Never force a redraw."""
    from pro_common import clean_word

    run = []
    last = -2
    indices = {key: i for i, key in enumerate(slides)}
    for row in rows:
        key = row["id"]
        s = slides[key]
        width, height = row.get("size") or (0, 0)
        layout = s.get("layout", {})
        if (
            not width
            or not height
            or s.get("role") not in CONTENT
            or layout.get("fixed")
            or layout.get("protected_art")
            or s.get("visual_materials")
        ):
            run = []
            continue
        words = {}
        for line in row.get("observed") or []:
            box = line.get("ocr_box_px")
            if not box or len(box) != 4 or line.get("confidence", 1) < 0.80:
                continue
            text = clean_word(line.get("text", ""))
            x, y, w, h = box
            if text and min(w, h) > 0:
                words.setdefault(text, []).append(
                    ((x + w / 2) / width, (y + h / 2) / height, w / width)
                )
        items = s.get("items", [])
        claim = next((clean_word(v["text"]) for v in items if v["role"] == "claim"), "")
        wide = any(y < 0.29 and w >= 0.74 for x, y, w in words.get(claim, []))
        if indices[key] != last + 1:
            run = []
        last = indices[key]
        run = run + [key] if wide else []
        if len(run) >= 3:
            add(
                key,
                "连续多页的判断句横跨页首。保留原句，检查能否并入题区、图表说明或页底结论。",
            )
        heads = [clean_word(v["text"]) for v in items if v["role"] == "subheading"]
        duplicated = []
        for text in dict.fromkeys(heads):
            hits = words.get(text, [])
            if (
                len(text) >= 2
                and heads.count(text) == 1
                and len(hits) >= 2
                and any(
                    abs(x - hits[0][0]) > 0.08 or abs(y - hits[0][1]) > 0.065
                    for x, y, w in hits[1:]
                )
            ):
                duplicated.append(text)
        if duplicated:
            add(
                key,
                "图中多处出现同一小标题，核对是否重复排印「"
                + "、".join(duplicated[:5])
                + "」。",
            )
        plan = s.get("visual_plan") or {}
        if (
            plan.get("kind") not in {"process", "timeline"}
            or len(heads) < 4
            or len(plan.get("parts", [])) != len(heads)
            or len(set(heads)) != len(heads)
            or not all(len(words.get(t, [])) == 1 for t in heads)
        ):
            continue
        centers = [words[t][0] for t in heads]
        if (
            max(y for x, y, w in centers) < 0.53
            and max(y for x, y, w in centers) - min(y for x, y, w in centers) > 0.12
        ):
            add(
                key,
                "阶段标题集中在上半页多行。逐组核对阶段、图件和说明，避免上方分栏读文、下方另读一排图。",
            )
