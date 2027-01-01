"""One set of real pages, four independent 3 × 2 image requests."""

from __future__ import annotations

import json
import re
from pathlib import Path

from filelock import FileLock
from pro_common import child, digest, get

FORMAT = "slidemuse-grid-v1"
GRID = [3, 2]
COVER = {"cover", "封面", "title"}
END = {"closing", "结束", "结尾", "结论", "conclusion", "summary"}
DIVIDERS = {"agenda", "目录", "section-divider", "过渡", "qa"}
LOCATIONS = ("左上", "中上", "右上", "左下", "中下", "右下")


def expected_rects(size):
    """Equal 16:9 slides in a centered 3 × 2 sheet. Never squeeze to W/3 by H/2."""
    w, h = size
    return [
        [
            round(w * (1 + col * 21) / 64),
            round(h * (11 + row * 22) / 64),
            round(w * 20 / 64),
            round(h * 20 / 64),
        ]
        for row in range(2)
        for col in range(3)
    ]


def content_key(draft):
    # The user selects a style AFTER comparing. Changing only that choice is expected.
    from skill_reference import design_key

    constraints = design_key(draft)
    return digest(
        {
            **({"_reference_requirements": constraints} if constraints else {}),
            **{
                k: value
                for k, value in draft.items()
                if k not in {"style", "content_authorization", "content_approved"}
            },
        }
    )


def title_of(slide):
    return next(t["text"] for t in slide["items"] if t["role"] == "title")


def subject(slide):
    role, kind = slide["role"], slide["visual_plan"]["kind"]
    if role in COVER | END | DIVIDERS:
        return role
    if role in {"case", "case-study", "案例"} or re.search(
        r"案例|实例|个案|实测", title_of(slide)
    ):
        return "case"
    if role in {"data", "evidence", "数据", "证据"} or kind == "evidence":
        return "evidence"
    return kind


def representatives(slides, anchor=None, pages=None, pilot=None):
    ids = [p["id"] for p in slides]
    count = min(len(ids), 6)
    if not count or len(ids) != len(set(ids)):
        raise ValueError("需要实际稿件，页 ID 不可重复。")
    if anchor is not None and anchor not in ids:
        raise ValueError("优先页不在本稿中。")
    if pages is not None:
        if (
            len(pages) != count
            or len(set(pages)) != count
            or not set(pages) <= set(ids)
        ):
            raise ValueError(f"请指定 {count} 个不同的真实页 ID。")
        if anchor and anchor not in pages:
            raise ValueError("--page 必须在 --pages 指定的代表页中。")
        selected = {ids.index(key) for key in pages}
    else:
        selected = {ids.index(anchor)} if anchor else set()
        if len(ids) <= 6:
            selected.update(range(len(ids)))
        else:
            for order, roles in [
                (range(len(ids)), COVER),
                (reversed(range(len(ids))), END),
            ]:
                pos = next((i for i in order if slides[i]["role"] in roles), None)
                if pos is not None:
                    selected.add(pos)
    ready = {i for i, slide in enumerate(slides) if slide.get("visual_plan")}
    if selected - ready or len(ready) < count:
        pending = "、".join(s["id"] for s in slides if not s.get("visual_plan"))
        raise ValueError("请先为代表页补齐画面计划。缺少 visual_plan 的页有 " + pending)
    while len(selected) < count:
        seen = {subject(slides[i]) for i in selected}
        types = {slides[i]["layout"]["family"] for i in selected}
        has_numbers = any(
            any(re.search(r"\d", t["text"]) for t in slides[i]["items"])
            for i in selected
        )

        def score(i, seen=seen, has_numbers=has_numbers, types=types):
            slide = slides[i]
            kind = subject(slide)
            spread = min((abs(i - j) for j in selected), default=0) / len(ids)
            numeric = any(re.search(r"\d", item["text"]) for item in slide["items"])
            return (
                slide["role"] not in DIVIDERS | COVER | END,
                kind not in seen,
                (not has_numbers and numeric) * 3
                + (kind in {"case", "evidence"}) * 2
                + (slide["layout"]["family"] not in types)
                + (slide["id"] == pilot) * 0.8
                + spread * 2,
                -i,
            )

        selected.add(max(ready - selected, key=score))
    indices = sorted(selected)
    focus = anchor or (pilot if pilot in {ids[i] for i in indices} else None)
    if not focus:
        focus = ids[
            max(
                indices,
                key=lambda i: (
                    slides[i]["role"] not in COVER | END | DIVIDERS,
                    slides[i]["layout"].get("body_han", 0),
                ),
            )
        ]
    return indices, indices.index(ids.index(focus)) + 1


def read_styles(path, show_sources):
    from pro_content import draw_sources

    data = json.loads(path.read_text(encoding="utf-8-sig"))
    error = "请在 JSON 数组中给出四种不同的画风，也可逐项写 name 和 look。"
    if not isinstance(data, list) or len(data) != 4:
        raise ValueError(error)
    styles = []
    for value in data:
        if isinstance(value, str):
            value = {"look": value}
        if not isinstance(value, dict) or not isinstance(value.get("look"), str):
            raise TypeError(error)
        look = value["look"].strip()
        name = value.get("name", "")
        if (
            not look
            or not isinstance(name, str)
            or len(name.strip()) > 32
            or len(name.splitlines()) > 1
        ):
            raise ValueError(error)
        if not show_sources and draw_sources(look):
            raise ValueError("用户没有要求在预览页印出来源。")
        styles.append((name.strip(), look))
    names = [name.casefold() for name, _ in styles if name]
    if len({re.sub(r"\s+", "", look).casefold() for _, look in styles}) != 4 or (
        names and (len(names) != 4 or len(set(names)) != 4)
    ):
        raise ValueError(error)
    return styles


def gather_materials(pages, root):
    from pro_visual import bind_materials

    refs, routes, identities = [], [], []
    for slide in pages:
        slot = []
        for item in bind_materials(slide, root):
            block = next(
                p for p in slide["visual_plan"]["parts"] if p["id"] == item["part"]
            )
            if item["sha256"] not in identities:
                refs.append(item)
                identities.append(item["sha256"])
            slot.append(
                f"附件图 {identities.index(item['sha256']) + 1} 用在{block['at']}，只取{item['focus']}"
            )
        routes.append(slot)
    return refs, routes


def directions(styles):
    """Vary the reading path and graphic treatment without overriding the brief."""
    choices = [
        (
            r"纪实|实拍|摄影|电影|写实",
            "以景深和环境光区分前后景，主体有明确比例，题头与主景共享水平线，使用干净的连续色面",
        ),
        (
            r"图解|数据|科技|技术|工程|蓝图|理性",
            "以精细线图和局部放大解释结构，用一致的线宽和对齐网格，标题转角与图线呼应",
        ),
        (
            r"手绘|水墨|国风|纸|版画|水彩",
            "用插画笔触和纸面层次串联场景，保留呼吸空间，题字轻重与笔触相配",
        ),
        (
            r"杂志|编辑|排印|极简|瑞士|海报",
            "由标题与正文的尺度差引导阅读，借裁切与留白组织图形，利用明暗块面区分主次",
        ),
    ]
    used = set()
    result = []
    for _, look in styles:
        from skill_reference import positive_style

        look = positive_style(look)
        match = next(
            (n for n, (p, _) in enumerate(choices) if re.search(p, look)), None
        )
        if match is None:
            match = next((n for n in range(4) if n not in used), 0)
        if match in used:
            other = next(n for n in range(4) if n not in used)
            hint = (
                "在已定画风内，"
                + [
                    "拉开主次图的尺度和远近，沿景深阅读，题头与前景对齐",
                    "用同尺度局部细节和一致的图线对应正文，题头用清晰的网格对齐",
                    "用有机轮廓贯穿场景，沿动作方向阅读，题头与材质的明暗呼应",
                    "优先呈现醒目的题头和大面积留白，用严谨的段落间距控制阅读节奏",
                ][other]
            )
            match = other
        else:
            hint = choices[match][1]
        used.add(match)
        result.append(hint)
    return result


def sheet_instructions(size, look, slides, slots, layouts, routes, direction=""):
    from skill_art import instruction
    from skill_composition import directions as areas
    from skill_composition import page_art, reference_art, style_words
    from skill_people import scenery, subject_rule
    from skill_reference import clean_look

    look = scenery(look, "沿用指定的色彩、字体和材质")
    if layouts:
        look = clean_look(look, layouts[0])
        if layouts[0].get("reference_mode") == "layout":
            look = reference_art(look, style=True)
    w, h = (int(n) for n in size.split("x"))
    boxes = expected_rects((w, h))
    lines = [
        f"一次生成一张横版 16:9 六宫格风格总览。画幅 {w}×{h}，3 列 × 2 行，从左到右，先上后下。",
        (
            "每个有内容的格子是一页独立、完整、正视的 16:9 幻灯片。所有格子等宽等高，居中排列。"
            "用浅灰纯色作外底，页间有连续间隔，四边清晰。页与页之间不能跨图、拼接或共用一个标题。"
            "四周留白，不画外框总标题、风格名、套号、坐标、图例或装饰物。"
        ),
        (
            "严格三列两行，共六个相同大小的横版画面。每格的主视觉、留白、文字重心和取景距离服从本格要求。"
            "相邻格子不能复刻一张构图，不共用同一个侧边栏、居中大图或底栏。仅绘制标题原文和给定的少量原文，严禁乱码、额外编号和占位小字。"
        ),
        "本套视觉方向",
        look if all(p.get("fixed") for p in layouts) else style_words(look),
        "在不冲突于指定字体、素材、构图与画风时，"
        + direction
        + "。禁止把构图提示印到页面上。",
        (
            "统一配色、艺术字笔形、正文层级、图形语言与质感。根据每页内容安排不同的构图，避免连续左右分栏。"
            "每格只印标题、现有小标题和指定的章节导航，封面可保留副标题。正文与数据只作理解画面之用，不能缩成小字。"
            "没有提供的实验刻度、尺子、比例、页码、金额和参数一律不画。比较条件、事实与假设不能混淆。"
            "按原稿的主次顺序排放小标题和图示，为正式页正文留足空间。"
            "不得改写数字、补充事实或印出制图说明。无需把所有细节缩成挤在一起的小字。"
        ),
    ]
    if any(routes):
        lines.append(
            "附件按编号对应各格，只参考规定的内容。不要印出图号、水印或附件内其他文字。"
        )
    for pos, (where, bounds) in enumerate(zip(LOCATIONS, boxes, strict=True)):
        place = f"第{pos + 1}格（{where}，左上角 {bounds[0]},{bounds[1]}，宽高 {bounds[2]}×{bounds[3]}）"
        if pos >= len(slides):
            lines.append(
                place + "　留空，只保留相同底色。不要页码、文字、图画或占位符。"
            )
            continue
        s, slot, layout = slides[pos], slots[pos], layouts[pos]
        from skill_design import instruction as design_instruction

        plan = page_art(s["visual_plan"], layout)
        lines.append(f"{place}　原第{slot['page']}页。标题原文「{slot['title']}」")
        lines.append(
            "只限本格，不影响其他格。"
            + subject_rule(s.get("people_request", ""), s.get("reference_person"))
        )
        from skill_reference import wording

        if constraint := wording(layout):
            lines.append(constraint)
        if layout.get("reference_mode") == "recompose" and not layout.get("fixed"):
            from skill_reference import fresh_axis

            if change := fresh_axis(layout):
                lines.append(change)
        if layout.get("reference_mode") == "layout":
            from skill_reference import template_instructions

            lines.append(
                template_instructions(layout) + "图示关系　" + plan["relation"]
            )
        else:
            headline = layout["headline"]
            lines.append(design_instruction(layout, concise=True))
            lines.append(
                "本格题字　"
                + headline["local_name"]
                + "，"
                + (headline["form"] + "，" if headline.get("form") else "")
                + headline["effect_name"]
                + "。"
                + instruction(headline, slot["title"])
                + "正文、数字和单位清晰易读。"
            )
            lines.append(
                "主视觉　" + layout.get("art_direction", {}).get("instruction", "")
            )
            lines.append(
                "排版方向　"
                + layout["name"]
                + "。"
                + areas(layout, s["items"], concise=True)
                + "图示关系　"
                + plan["relation"]
            )
        lines.append(
            "画面细节　" + "　".join(p["at"] + "，" + p["draw"] for p in plan["parts"])
        )
        lines.extend(routes[pos])
        nav_ids = layout.get("navigation", {}).get("ids", [])
        copy = [
            t["text"]
            for t in s["items"]
            if t["id"] != "_title" and t["id"] not in nav_ids
        ]
        if copy:
            captions = [t["text"] for t in s["items"] if t["role"] == "subheading"]
            if s["role"] in COVER:
                captions = copy[:1]
            if layout.get("panel", {}).get("kind") in {
                "chapter_badge",
                "index_grid",
                "window",
            }:
                captions = [
                    t["text"]
                    for t in s["items"]
                    if t["role"] in {"label", "subheading"}
                ]
            lines.append(
                "允许印出的副题与小标题　" + json.dumps(captions, ensure_ascii=False)
            )
            lines.append(
                "以下仅供理解图意，不印到缩略页　"
                + json.dumps(copy, ensure_ascii=False)
            )
    return "\n".join(lines)


def plan(a):
    from pro_content import validate
    from pro_plan import plan_page
    from skill_image import prompt_text, snapshot
    from skill_workflow import require_approval

    draft = get(a.draft)
    require_approval(draft)
    checked = validate(draft)
    if not checked["ok"]:
        raise ValueError(
            "请先解决内容稿中的问题。"
            + json.dumps(checked["errors"], ensure_ascii=False)
        )
    from skill_reference import require_ready

    require_ready(draft, checked, a.draft)
    styles = read_styles(a.styles, checked["show_sources"])
    variants = directions(styles)
    indices, focus = representatives(
        checked["slides"], a.page, a.pages, checked["layout_plan"]["pilot"]
    )
    pages = [checked["slides"][i] for i in indices]
    slots = [
        {
            "slot": n,
            "page": index + 1,
            "id": slide["id"],
            "title": title_of(slide),
            "role": slide["role"],
            "subheadings": [
                r["text"] for r in slide["items"] if r["role"] == "subheading"
            ],
            "kind": slide["visual_plan"]["kind"],
        }
        for n, (index, slide) in enumerate(zip(indices, pages, strict=True), 1)
    ]
    materials, routes = gather_materials(pages, a.draft.resolve().parent)
    from skill_reference import design_key, preview_refs

    preview_refs(draft.get("style"), pages, a.draft.resolve().parent, materials, routes)
    refs = [snapshot(r["image"], r["sha256"]) for r in materials]
    jobs, options = [], []
    from skill_composition import preview_sides
    from skill_direction import storyboard

    peer_designs, previous_sides = [], []
    used = [set() for _ in pages]
    for number, (name, look) in enumerate(styles, 1):
        style = dict(draft.get("style") or {})
        style.pop("sampled_colors", None)
        variant = {**draft, "style": {**style, "visual_spec": look}}
        layouts = []
        for pos, (i, slide) in enumerate(zip(indices, pages, strict=True)):
            layout = plan_page(
                variant, draft["slides"][i], slide, layouts, avoid=used[pos]
            )
            if not layout["fits"]:
                raise ValueError(
                    f"第 {number} 套的第 {i + 1} 页图文排不下。先核对段落、图幅与字号。"
                )
            used[pos].add(layout["family"])
            layouts.append(layout)
        preview_sides(layouts, previous_sides)
        peer_designs.append(storyboard(pages, layouts, previous=peer_designs))
        prompt = prompt_text(
            sheet_instructions(
                a.size, look, pages, slots, layouts, routes, variants[number - 1]
            )
        )
        key = f"{number:02}"
        options.append(
            {
                "id": key,
                "name": name,
                "look": look,
                "direction": variants[number - 1],
                "title_faces": [item["headline"]["local_name"] for item in layouts],
                "typography": [item["typography"] for item in layouts],
                "families": [item["family"] for item in layouts],
                "art_sides": previous_sides[-1],
                "fixed": [bool(item.get("fixed")) for item in layouts],
                "art_directions": peer_designs[-1],
                "colors": [item["design"]["colors"] for item in layouts],
                "prompt_id": digest(prompt),
                "flows": [item["flow"] for item in layouts],
            }
        )
        jobs.append((key, prompt, refs, None))
    info = {
        "format": FORMAT,
        "grid": GRID,
        "total_pages": len(checked["slides"]),
        "content_id": content_key(draft),
        **(
            {"reference_requirements": constraints}
            if (constraints := design_key(draft))
            else {}
        ),
        "focus_slot": focus,
        "slots": slots + [None] * (6 - len(slots)),
        "size": a.size,
        "references": [x["sha256"] for x in refs],
        "options": options,
    }
    return {**info, "plan_id": digest(info)}, jobs


def summary(info):
    return {
        k: info[k] for k in ("plan_id", "grid", "total_pages", "slots", "focus_slot")
    }


def store_plan(folder, info, jobs, *, export=False):
    from skill_image import journal

    folder = Path(folder).resolve()
    folder.mkdir(exist_ok=True, parents=True)
    path = child(folder, "grid.json")
    exported, existing = [], []
    with FileLock(str(path) + ".lock", timeout=10):
        if path.exists():
            if get(path) != info:
                raise ValueError(
                    "此目录已有不同的一组六宫格。请换新目录，避免混用材料或画风。"
                )
        else:
            if any((folder / (x["id"] + ".png")).exists() for x in info["options"]):
                raise ValueError("此目录已有未登记的成图。请换一个新目录。")
            journal(path, info)
        if export:
            for key, prompt, refs, _ in jobs:
                if child(folder, key + ".png").is_file():
                    existing.append(key)
                    continue
                name = child(folder, f"{key}.request.json")
                request = {
                    "id": key,
                    "plan_id": info["plan_id"],
                    "output": str(folder / (key + ".png")),
                    "prompt": prompt,
                    "size": info["size"],
                    "n": 1,
                    "references": [
                        {"image": str(x["path"]), "sha256": x["sha256"]} for x in refs
                    ],
                }
                if name.exists() and get(name) != request:
                    raise ValueError("已有的预览请求发生变化，请换一个新目录。")
                if not name.exists():
                    journal(name, request)
                exported.append(str(name))
    return {
        "grid_file": str(path),
        **({"request_files": exported, "retained": existing} if export else {}),
    }
