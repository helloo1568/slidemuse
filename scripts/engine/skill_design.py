"""Shared per-page art direction, palette and measured visual checks for new slides."""

from __future__ import annotations

import re
from statistics import median

ROLES = {
    "paper": "背景",
    "ink": "正文",
    "title": "标题",
    "sub": "小标题",
    "accent": "强调",
}
PAINT = re.compile(
    r"(?P<name>纸色|底色|背景|正文|主标题|小标题|标题|强调色|重点色)(?:色|文字|用|为|采用|[:：]|\s){0,6}(?P<color>#[a-fA-F0-9]{6})(?![a-fA-F0-9])"
)
SEMANTICS = {
    "comparison": "两组证据使用同一比例和视角，比较基准标在对应对象旁，只突出差异所在。",
    "timeline": "统一时间方向，关键转折处用强调色，图示与年份逐项对齐，事件间距不能暗示不存在的时间比例。",
    "process": "读者沿一个方向追踪同一对象，每个动作在前后状态之间清楚发生，转折处才强调。",
    "mechanism": "主图展示整体，关键部位用相同材质的局部放大呈现，说明紧贴该部位，避免重复引线。",
    "structure": "先看整体轮廓，再沿层级看局部。相同层级用相同色阶和笔触，保持部件边界可辨。",
    "spatial": "空间位置和相对方向保持一致，让路线、遮挡和远近体现关系，文字避开关键地标。",
    "evidence": "保留证据图边界、刻度和单位，说明与证据就近对齐，背景纹理避开数字。",
    "overview": "主次依次展开，共性用统一笔触表现，各节通过真实对象或动作加以区分。",
    "typography": "以字重、留白和字距建立层级，保持题字完整，不加无关图件。",
}


def rgb(hexcode):
    return tuple(bytes.fromhex(hexcode[1:]))


def color(channels):
    return "#" + "".join(
        f"{max(0, min(255, round(channel))):02X}" for channel in channels
    )


def luminance(channels):
    def linear(n):
        v = n / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(w * linear(x) for w, x in zip((0.2126, 0.7152, 0.0722), channels))


def contrast(a, b):
    first, second = sorted((luminance(rgb(a)), luminance(rgb(b))))
    return (second + 0.05) / (first + 0.05)


def readable(tone, paper, minimum):
    if contrast(tone, paper) >= minimum:
        return tone
    end = max(("#000000", "#FFFFFF"), key=lambda c: contrast(c, paper))
    # Move only automatic foreground colors the shortest distance toward readable ink.
    for step in range(1, 51):
        candidate = color(a + (b - a) * step / 50 for a, b in zip(rgb(tone), rgb(end)))
        if contrast(candidate, paper) >= minimum:
            return candidate
    return end


def color_roles(look, explicit, fallback):
    colors = dict(fallback)
    locked = set()
    if re.search(
        r"(?:靛蓝|藏青|午夜蓝|深海蓝|墨蓝|黛蓝|海军蓝)(?:色)?(?:底|背景)", look
    ) and not re.search(r"(?:不要|禁用|避免|不用).{0,8}(?:底|背景)", look):
        colors.update(
            paper="#10284B",
            ink="#F0F6FF",
            title="#FFFFFF",
            sub="#B0E6F4",
            accent="#FFD581",
        )
    labels = {
        "纸色": "paper",
        "底色": "paper",
        "主标题": "title",
        "强调色": "accent",
        "重点色": "accent",
        **{v: k for k, v in ROLES.items()},
    }
    for sentence in re.split(r"[，,；;。\n]", look):
        if re.search(r"不用|不选|不要|避免|禁止|不采用|插图中|图片里|图中", sentence):
            continue
        for m in PAINT.finditer(sentence):
            key = labels[m["name"]]
            colors[key] = m["color"].upper()
            locked.add(key)
    if not isinstance(explicit, dict) or any(
        k not in ROLES
        or not isinstance(v, str)
        or not re.fullmatch("#[0-9A-Fa-f]{6}", v)
        for k, v in explicit.items()
    ):
        raise ValueError(
            "style.colors 只接受 paper、ink、title、sub、accent，颜色用 #RRGGBB。"
        )
    for key, v in explicit.items():
        colors[key] = v.upper()
        locked.add(key)
    ratios = {}
    notices = []
    for key, limit in (("ink", 4.5), ("title", 3), ("sub", 4), ("accent", 4.5)):
        if key not in locked:
            colors[key] = readable(colors[key], colors["paper"], limit)
        ratio = contrast(colors[key], colors["paper"])
        ratios[key] = round(ratio, 2)
        if ratio < limit:
            notices.append(
                ROLES[key]
                + "与指定底色接近，保留指定色，核对投影效果并考虑调整文字衬底。"
            )
    return colors, ratios, notices


def design_for(spec, page, slide, layout):
    from pro_artwork import palette
    from pro_type import scoped_style

    style = spec.get("style") or {}
    if not isinstance(style, dict):
        style = {}
    from skill_reference import confirmed_look, positive_style

    look = positive_style(confirmed_look(str(style.get("visual_spec", "")), layout))
    brief = str(page.get("visual_brief", page.get("brief", "")))
    head = layout["headline"]
    base = palette(head, look, brief)
    if style.get("decision") == "selected" and isinstance(
        style.get("sampled_colors"), dict
    ):
        for k, v in style["sampled_colors"].items():
            if (
                k in {"paper", "accent"}
                and isinstance(v, str)
                and re.fullmatch("#[0-9A-Fa-f]{6}", v)
            ):
                if k == "paper" and (luminance(rgb(v)) > 0.33) != (
                    luminance(rgb(base["paper"])) > 0.33
                ):
                    continue
                base[k] = v
    clauses = sorted(
        scoped_style(look, head.get("role", slide.get("role"))), key=lambda v: v[1]
    )
    colors, ratios, notes = color_roles(
        "。".join(s for s, _ in clauses), style.get("colors", {}), base
    )
    kind = slide.get("visual_plan", {}).get("kind", "")
    role = slide.get("role")
    if role in {"cover", "封面"}:
        focus = (
            "先读题字再看核心主体。让主体轮廓与题字的起笔或收势呼应，边缘景物降低对比。"
        )
    elif role in {"section", "section-divider", "过渡"}:
        focus = "沿用封面字形与色彩，只截取本章关键物象的一个细节，留出明显停顿。"
    elif role in {"closing", "end", "结尾", "封底"}:
        focus = "呼应封面主物象与题字的轮廓，用结论收束视线，不加新口号。"
    else:
        focus = SEMANTICS.get(
            kind, "沿小标题到证据再到结论阅读，用留白分节，保持正文区域平整。"
        )
    title = next((b for b in layout["boxes"] if b["role"] == "title"), None)
    if not layout["zones"] and kind != "typography":
        focus = SEMANTICS["typography"]
    grid = []
    for b in layout["boxes"]:
        if b["role"] in {
            "subheading",
            "body",
            "claim",
            "evidence",
            "action",
            "reason",
            "boundary",
        }:
            interval = (round(100 * b["x"] / 960), round(100 * b["w"] / 960))
            if interval not in grid:
                grid.append(interval)
    design = {
        "colors": colors,
        "contrast": ratios,
        "attention": notes,
        "focus": focus,
        "copy_columns": [list(x) for x in grid],
        "kind": kind,
        "title_lines": len(title["lines"]) if title else 0,
    }
    if layout.get("panel", {}).get("relation_layout"):
        from skill_relations import FOCUS

        design["focus"] = FOCUS[layout["panel"]["kind"]]
    elif layout.get("panel", {}).get("kind") == "conclusion_side":
        tone = readable(colors["accent"], colors["paper"], 4.5)
        ink = max(("#000000", "#FFFFFF"), key=lambda c: contrast(c, tone))
        layout["panel"].update(fill=tone, ink=ink)
        for b in layout["boxes"]:
            if b.get("conclusion"):
                b["color"] = ink
        design["focus"] = f"右侧结论栏用{tone}底和{ink}字，左侧分析保留正文色。"
    elif layout.get("panel", {}).get("kind") == "topic_rows":
        design["focus"] = (
            "沿同一行从短标题读到对应的正文，再向下读下一项。图标仅说明本行。"
        )
    elif layout.get("panel", {}).get("kind") == "photo_bookends":
        design["focus"] = "先读通栏开头，再结合左右两幅独立图景读中间的说明。"
    from skill_relations import hierarchy

    design["focus"] += hierarchy(slide, layout, style)
    if (
        title
        and len(title["lines"]) == 1
        and len(title["lines"][0]) <= 8
        and not head.get("custom")
        and head.get("lettering")
        and head["kind"] in {"editorial", "brush"}
    ):
        length = len(title["lines"][0])
        if length > 1 and title["w"] > 1.16 * title["pt"] * length:
            design["title_tracking_pt"] = round(min(2.6, title["pt"] * 0.036), 2)
    return design


def selected_style(path, card, plan):
    """Color hints only from the verified single tile, with conservative support thresholds."""
    import numpy as np
    from PIL import Image

    option = plan["options"][card["number"] - 1]
    with Image.open(path) as im:
        tile = im.convert("RGB")
        tile.thumbnail((320, 180))
        raw = np.asarray(tile, dtype=np.int16)
    h, w = raw.shape[:2]
    crop = raw[h // 18 : h - h // 18, w // 24 : w - w // 24]

    def rank(pixels):
        values = pixels.reshape(-1, 3)
        bins = values // 16
        key = bins[:, 0] * 256 + bins[:, 1] * 16 + bins[:, 2]
        counts = np.bincount(key, minlength=4096)
        for k in np.argsort(-counts, kind="stable")[:16]:
            if counts[k] < len(key) * 0.006:
                break
            yield np.median(values[key == k], axis=0), counts[k] / len(key)

    sampled = {}
    for channels, weight in rank(crop):
        if weight < 0.23:
            break
        good = np.abs(crop - channels).max(axis=2) <= 13
        faces = (good[:6], good[-6:], good[:, :6], good[:, -6:])
        if sum(side.mean() >= 0.36 for side in faces) >= 3:
            sampled["paper"] = color(channels)
            break
    if "paper" in sampled:
        for channels, weight in rank(crop):
            if (
                0.006 <= weight <= 0.16
                and max(channels) - min(channels) > 60
                and contrast(color(channels), sampled["paper"]) >= 3.5
            ):
                sampled["accent"] = color(channels)
                break
    return dict(
        **plan.get("reference_requirements", {}),
        decision="selected",
        option=card["number"],
        choice=card["name"],
        visual_spec=option["look"],
        sampled_colors=sampled,
    )


def instruction(layout, concise=False):
    design = layout.get("design")
    if not design:
        return ""
    from skill_pairing import instructions as font_instructions

    parts = [design["focus"], font_instructions(layout, concise)]
    if not concise:
        parts.append(
            "每段原文只出现一次。画面中不要嵌入整页缩略图或重复标题。长正文留足栏宽，避免在窄栏间来回跳读。"
        )
        if design.get("comparisons"):
            parts.append(
                "按原文顺序在对应句中用强调色标出前后对比的数值和单位，最多两组，日期与其他数字保持正文色。"
            )
    if layout.get("art_requests"):
        parts.append("配色按本页已经确认的保留项和禁用项，保证背景与文字的对比。")
    else:
        parts.append(
            "参考配色（用户原定颜色与选中实图优先，色号不上屏）"
            + "、".join(ROLES[k] + v for k, v in design["colors"].items())
            + "。"
        )
    if not concise:
        if len(design["copy_columns"]) > 1 and not layout.get("panel", {}).get(
            "relation_layout"
        ):
            parts.append(
                "文字区按阅读顺序共享对齐线，左边起点和宽度占页面的比例依次为"
                + "、".join(f"{x}%起宽{w}%" for x, w in design["copy_columns"][:5])
                + "。"
            )
        if design.get("title_tracking_pt"):
            parts.append("短题字略放宽字距，保留字腔和起收笔。")
    return "".join(parts)


def observe(slide, image, lines):
    """Report only measurable risks. Ignore captions and uncertain short OCR results."""
    import numpy as np
    from pro_common import clean_word
    from pro_words import BODY

    items = slide.get("items", [])
    body = [clean_word(r["text"]) for r in items if r["role"] in BODY]
    title = next((clean_word(r["text"]) for r in items if r["role"] == "title"), "")
    size = image.size
    grayscale = image.convert("L")
    low = []
    close = []
    heights = []
    title_heights = []
    for row in lines:
        word = clean_word(row["text"])
        if row.get("confidence", 0) < 0.8 or not word or not row.get("ocr_box_px"):
            continue
        x, y, w, h = map(round, row["ocr_box_px"])
        if w <= 0 or h <= 0:
            continue
        if title and len(word) >= 3 and word in title and y < size[1] * 0.36:
            title_heights.append(h)
            continue
        if len(word) < 7 or not any(word in s for s in body):
            continue
        heights.append(h)
        key = row.get("id", "")
        if (
            min(x, size[0] - x - w) < 0.018 * size[0]
            or min(y, size[1] - y - h) < 0.025 * size[1]
        ):
            close.append(key)
        box = np.asarray(grayscale.crop((x, y, x + w, y + h)))
        a, b = np.percentile(box, (6, 94))
        if b - a < 55:
            low.append(key)
    notes = []
    ratio = (
        round(median(title_heights) / median(heights), 2)
        if heights and title_heights
        else None
    )
    if ratio and ratio < 1.17 and len(heights) >= 3:
        notes.append("实图题头和正文的字高接近，复看能否一眼分出层级。")
    if close:
        notes.append("正文靠近裁切边，核对原图行首和行尾：" + "、".join(close[:6]))
    if low:
        notes.append("正文笔画和背景的明暗差较小，复看纹理遮挡：" + "、".join(low[:6]))
    from skill_contours import observe_frames
    from skill_typeset import inspect

    reading, details = inspect(slide, grayscale, lines)
    notes.extend(details)
    nav = slide.get("layout", {}).get("navigation")
    if nav:
        from skill_report import check_navigation

        checked, warning = check_navigation(nav, image, lines)
        if warning:
            notes.append(warning)
    return {
        **({"navigation": checked} if nav else {}),
        "reading": reading,
        "frames": observe_frames(image, lines),
        "title_to_body_height": ratio,
        "edge_lines": close,
        "low_separation": low,
        "measured_body_lines": len(heights),
        "attention": notes,
    }
