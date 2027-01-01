"""Composition candidates for new slides. Keep source regions fixed for restoration."""

from __future__ import annotations

import itertools
import math
import re
from collections import Counter
from functools import lru_cache

# Name, family used for sequencing, and instructions for the actual image generator.
FLOWS = {
    "aligned": (
        "多图与分节对齐",
        "aligned",
        "每幅图在所属小节上方，图件共享基线，小标题对齐，正文在各自图下连续排完。保持图件先后与原始比例",
    ),
    "text": ("纯文字题页", "text", "只排指定文字，标题和正文分层对齐，保留自然留白"),
    "portrait": ("整高侧图", "side", "文图分区，整幅竖图贯通一侧，文字在另一侧"),
    "side": ("通栏标题与侧图", "side", "标题和导读通栏，下面分开文字与插图"),
    "columns": (
        "双栏对读与横图",
        "band",
        "标题在上，正文按自然小节从左栏读到右栏，宽幅插图置底",
    ),
    "hero": (
        "通栏题字与全景",
        "hero",
        "大标题、导语或副题居中，整幅横向全景铺在下方，标题区域干净可读",
    ),
    "panorama": (
        "分栏正文与底部长卷",
        "band",
        "标题和导读居中，每个小节一栏，按从左到右的顺序连续排完，下方是一幅横贯整页的长卷",
    ),
    "frieze": (
        "横向图序与分栏解读",
        "sequence",
        "标题和导读下方是一条从左到右展示连续阶段的横向宽图带，下方将各节分别成栏",
    ),
    "focus": (
        "中心主图与环绕解读",
        "focus",
        "以中央的单幅图为焦点。第一组文字在图左，第二组在图右，余下说明横跨下沿，文字不进入主图",
    ),
    "essay": (
        "图文错落分栏",
        "essay",
        "标题下每个小节一栏。奇数栏上图下文，偶数栏上文下图。照片或插画紧邻相关正文，避免边框和卡片",
    ),
    "crossing": (
        "中段横贯全景",
        "crossing",
        "上方左边为标题和导读，右边为第一小节。横贯中部的全景图把上下分开，其余小节在下方并列",
    ),
    "pair": (
        "并列对照与通栏结论",
        "pair",
        "标题与导读下方并列两幅图。第一、二组文字分别紧跟各自的图，最后一组结论横跨页底。两图保持相同尺度",
    ),
}
SIDES = {"side", "portrait"}
BANDS = {"panorama", "frieze", "columns", "hero", "crossing"}
LOCATION = {
    "none": "无插图",
    "left": "左侧",
    "right": "右侧",
    "bottom": "下方",
    "middle": "中部",
    "center": "中央",
    "interleaved": "分栏内",
    "pair": "横向两列",
    "above": "导读下方",
}


def check_settings(settings):
    chosen = settings.get("composition", "auto")
    public = [k for k in FLOWS if k != "text"]
    if not isinstance(chosen, str) or chosen not in ("auto", *public):
        raise ValueError("layout.composition 可选 auto、" + "、".join(public))
    side = settings.get("art_side", "auto")
    if type(settings.get("avoid_side", False)) is not bool:
        raise ValueError("layout.avoid_side 只能使用 true 或 false")
    if settings.get("avoid_side") and (chosen in SIDES or side in {"left", "right"}):
        raise ValueError("已排除左右图文分栏，请取消冲突的左右位置或改用自动构图")
    if (
        chosen != "auto"
        and side != "auto"
        and (
            (side == "bottom" and chosen not in {"columns", "panorama", "hero"})
            or (side in {"left", "right"} and chosen not in SIDES)
        )
    ):
        raise ValueError("指定的图文构图和插图方向有冲突，请保留一项或改为 auto")
    ratios = settings.get("figure_ratios", [])
    if (
        not isinstance(ratios, list)
        or len(ratios) > 24
        or any(
            type(v) not in (int, float) or not math.isfinite(v) or not 0.035 <= v <= 30
            for v in ratios
        )
    ):
        raise ValueError("layout.figure_ratios 请按顺序填写最多 24 幅插图的宽高比")


@lru_cache(maxsize=1024)
def _frames(w, h, ratios):
    """Fit ordered figures as one sequence or balanced strips. Never zoom or crop a source."""
    if min(w, h) <= 0 or not ratios:
        return ()
    best = ()
    quality = -1
    gap = 8
    n = len(ratios)
    # Keep a pair together. A second row can recover space lost to a long thin filmstrip.
    for rows in range(1, n + 1):
        if n % rows and rows > 1:
            continue
        cols = n // rows
        if w <= gap * (cols - 1) or h <= gap * (rows - 1):
            continue
        bands = [ratios[i : i + cols] for i in range(0, n, cols)]
        heights = [(w - gap * (cols - 1)) / sum(band) for band in bands]
        scale = min(1, (h - gap * (rows - 1)) / sum(heights))
        y = (h - sum(heights) * scale - gap * (rows - 1)) / 2
        boxes = []
        for band, full in zip(bands, heights, strict=True):
            high = full * scale
            x = (w - sum(band) * high - gap * (cols - 1)) / 2
            for r in band:
                boxes.append((x, y, r * high, high))
                x += r * high + gap
            y += high + gap
        edge = min(min(box[2:]) for box in boxes)
        score = sum(box[2] * box[3] for box in boxes) * min(1, edge / 52)
        if score > quality:
            best, quality = tuple(boxes), score
    return best


def frames(zones, ratios):
    if not ratios or not zones or len(zones) not in (1, len(ratios)):
        return []
    actual = []
    for index, (x, y, w, h) in enumerate(zones):
        group = tuple(ratios) if len(zones) == 1 else (ratios[index],)
        for l, t, width, height in _frames(round(w, 3), round(h, 3), group):
            actual.append(
                [round(x + l, 3), round(y + t, 3), round(width, 3), round(height, 3)]
            )
    return actual


def utilization(zones, ratios, placement):
    """Measure visible image area, excluding the blank margins of a reserved region."""
    if not ratios:
        return 1.0
    visible = frames(zones, ratios)
    if len(visible) != len(ratios):
        return 0.0
    return min(
        1.0, sum(r[2] * r[3] for r in visible) / max(1, sum(r[2] * r[3] for r in zones))
    )


def rhythm(pages):
    counts = Counter(s["family"] for s in pages)
    repeats = []
    for first, second in itertools.pairwise(pages):
        if first["family"] == second["family"]:
            repeats.append(
                {
                    "pages": [first["id"], second["id"]],
                    "fixed": first["fixed"] or second["fixed"],
                    "reason": "有位置要求，保留原安排"
                    if first["fixed"] or second["fixed"]
                    else "构图相近，核对是否需要连续比较，或换成适合本页证据的其他构图",
                }
            )
    same_side = [p["id"] for p in pages if p["family"] == "side"]
    forced = [p["id"] for p in pages if p["family"] == "side" and p["fixed"]]
    notes = []
    if len(same_side) >= 3 and len(same_side) * 2 >= len(pages):
        cause = (
            "其中 " + str(len(forced)) + " 页写了固定位置。请核实是否为用户指定的构图。"
            "自动起草时保留图内场景，删去套用的左右方位后重新规划。"
            if forced
            else "请检查原图比例和小节分组，比较页可让两组证据同尺度并列，过程页可按时间横向展开。"
        )
        notes.append(
            f"{len(pages)} 页中有 {len(same_side)} 页采用左右图文分栏。左右互换仍是同一版式。"
            + cause
        )
    return {
        "families": len(counts),
        "counts": dict(counts),
        "adjacent": repeats,
        "side_pages": same_side,
        "fixed_sides": forced,
        "advice": notes,
    }


def _align(boxes, alignment):
    return [dict(r, align=alignment) for r in boxes]


def _move(boxes, dy):
    return [dict(r, y=round(r["y"] + dy, 2)) for r in boxes]


def offer(emit, pack, rows, title, lead, groups, em, ts, margin, cover, side, config):
    """Lay out entire sections in source order. No reordering or shortening of their copy."""
    width, height = 960 - 2 * margin, 540 - 2 * margin
    requested = config.get("composition", "auto")
    if side in {"left", "right"}:
        return
    count = len(groups)
    ratios = config.get("figure_ratios", [])
    gap = 24
    art_gap = 14

    def place(flow, placement, boxes, zones, required, balance=0):
        if requested not in {"auto", flow}:
            return
        if side == "bottom" and placement != "bottom":
            return
        if not zones or any(min(z[2:]) <= 0 for z in zones):
            return
        if len(zones) > 1 and ratios and len(zones) != len(ratios):
            return
        emit(flow, placement, em, ts, boxes, zones[0], required, balance, zones)

    if cover:
        text, h = pack(rows, margin, margin, width, em, ts)
        rest = height - h - art_gap
        place(
            "hero",
            "bottom",
            _align(text, "center"),
            [[margin, margin + h + art_gap, width, rest]],
            h + art_gap + max(136, rest),
        )
        return
    if count < 1 or count > 4:
        return
    header, hh = pack(title + lead, margin, margin, width, em, ts)
    top = margin + hh + art_gap
    available = height - hh - art_gap
    if available < 100:
        return
    cw = (width - (count - 1) * gap) / count
    cols = [
        pack(section, margin + i * (cw + gap), top, cw, em, ts)
        for i, section in enumerate(groups)
    ]
    from skill_layout import column_variants

    column_variants(
        place,
        pack,
        groups,
        header,
        top,
        available,
        margin,
        width,
        height,
        gap,
        art_gap,
        em,
        ts,
        cols,
        ratios,
    )
    tallest = max(h for _, h in cols)
    spread = tallest - min(h for _, h in cols)
    room = available - tallest - art_gap
    column_copy = [r for boxes, _ in cols for r in boxes]
    use = height - room + max(room, 95)
    if room > 0:
        if count > 1 and (requested == "aligned" or len(ratios) == count):
            place(
                "aligned",
                "above",
                header + _move(column_copy, room + art_gap),
                [[margin + i * (cw + gap), top, cw, room] for i in range(count)],
                use,
                spread,
            )
        if count > 1:
            place(
                "panorama",
                "bottom",
                _align(header, "center") + column_copy,
                [[margin, top + tallest + art_gap, width, room]],
                use,
                spread,
            )
        place(
            "frieze",
            "above",
            header + _move(column_copy, room + art_gap),
            [[margin, top, width, room]],
            use,
            spread,
        )
        if count < 2:
            return
        essay = list(header)
        zones = []
        for i, (boxes, h) in enumerate(cols):
            edge = available - h - art_gap
            below = i % 2 == 1
            zones.append(
                [margin + i * (cw + gap), top + h + art_gap if below else top, cw, edge]
            )
            essay += boxes if below else _move(boxes, edge + art_gap)
        place("essay", "interleaved", essay, zones, use, spread * 0.4)
    if count not in (2, 3):
        return
    bottom, bh = pack(groups[2] if count == 3 else [], margin, 0, width, em, ts)
    lower = _move(bottom, 540 - margin - bh)
    mid = available - bh - (art_gap if bh else 0)
    if mid > 80:
        for share in (0.315, 0.346, 0.37):
            col = round(width * share)
            anchor = width - 2 * (col + gap)
            left, lh = pack(groups[0], margin, top, col, em, ts)
            right, rh = pack(groups[1], 960 - margin - col, top, col, em, ts)
            centered = (
                _align(header, "center")
                + _move(left, max(0, (mid - lh) * 0.42))
                + _move(right, max(0, (mid - rh) * 0.42))
                + lower
            )
            place(
                "focus",
                "center",
                centered,
                [[margin + col + gap, top, anchor, mid]],
                height + max(0, lh - mid, rh - mid),
                abs(lh - rh),
            )
        col = (width - gap) / 2
        first, h1 = pack(groups[0], margin, top, col, em, ts)
        second, h2 = pack(groups[1], margin + col + gap, top, col, em, ts)
        room = mid - max(h1, h2) - art_gap
        if room > 0:
            zones = [[margin, top, col, room], [margin + col + gap, top, col, room]]
            place(
                "pair",
                "pair",
                header + _move(first + second, room + art_gap) + lower,
                zones,
                height - room + max(90, room),
                abs(h1 - h2),
            )
    if count == 3:
        for fraction in (0.49, 0.56, 0.605):
            tw = round((width - gap) * fraction)
            cap, ch = pack(title + lead, margin, margin, tw, em, ts)
            first, h1 = pack(
                groups[0], margin + tw + gap, margin, width - gap - tw, em, ts
            )
            col = (width - gap) / 2
            left, lh = pack(groups[1], margin, 0, col, em, ts)
            right, rh = pack(groups[2], margin + col + gap, 0, col, em, ts)
            top_h = max(ch, h1)
            bottom_h = max(lh, rh)
            spare = height - top_h - bottom_h - art_gap * 2
            blocks = (
                _move(cap, (top_h - ch) * 0.35)
                + _move(first, (top_h - h1) * 0.35)
                + _move(left + right, 540 - margin - bottom_h)
            )
            place(
                "crossing",
                "middle",
                blocks,
                [[margin, margin + top_h + art_gap, width, spare]],
                height - spare + max(spare, 90),
                abs(lh - rh) + abs(ch - h1) * 0.7,
            )


_REJECT = r"(?:不要|不想|不再|避免|别|禁止|不能|不许|不做|不在|不采用|拒绝|打破|跳出|舍弃|不使用|取消|去掉|摆脱|无需|不用|勿用|莫用|不必)"
_SIDE = (
    r"(?:左文右图|右图左文|左图右文|右文左图|左右(?:两|双|这种)?"
    r"(?:形式|结构|式|分栏|栏|分区|构图|布局|排版|版式|对分|平分|分屏|图文|块|半|分开|排|分(?:了|$))"
    r"|[左右](?:侧|边|栏|半幅|半部|半页)[^，。；,;\n]{0,8}(?:文字|配图|插画|插图|正文)"
    r"|(?:插图|配图|插画|文字|正文)(?:放|放到|放在|挤在|置于|布置在|放置于)[左右](?:侧|边|栏))"
)


def reject_sides(text):
    """A negative direction is never an instruction to put the artwork on that side."""
    if re.search(
        r"(?:改为|换成|改成|改用|换为|改回)(?:左文右图|左图右文|右文左图|右图左文)",
        text,
    ):
        return False
    clauses = re.split(r"[，。；,;\n]", text)
    text = "。".join(
        c
        for c in clauses
        if not re.search(r"图中|图里|图内|画内|照片中|插画内部|图示内部", c)
    )
    return bool(
        re.search(
            _REJECT
            + r"[^，。；,;\n]{0,12}"
            + _SIDE
            + r"|"
            + _SIDE
            + r"(?:这种|这样的?)?(?:布局|排法|形式|版式)?(?:不要|不用|别用|去掉|取消)"
            + r"|(?:avoid|no|without)\s+(?:a\s+)?(?:side[- ]by[- ]side|left[- /]right)\s*(?:split|layout|columns)?",
            text,
            re.IGNORECASE,
        )
    )


def position_hint(text):
    """Parse explicit overall text/figure geometry, leaving locations inside an illustration alone."""
    positions = {"左": "left", "右": "right"}
    copy = r"(?:阅读区|文字区|文字|正文|文案|段落|导读)"
    picture = r"(?:插图|插画|图区|图示|配图|照片|一[幅张]图|[两三四五六\d]个场景|放图|绘制图|画出|水彩画)"
    clauses = re.split(r"[，。；,;：:\n]", text)
    proposed = set()
    for clause in clauses:
        if re.search(
            r"(?:图里|图中|画中|画内|图内|图上的|图示内部|插画内部)|" + _REJECT, clause
        ):
            continue
        if re.search(r"左文右图|右图左文", clause):
            proposed.add("right")
            continue
        if re.search(r"左图右文|右文左图", clause):
            proposed.add("left")
            continue
        hit = re.search(r"([左右])(?:侧|边|栏|半幅|半部|半页|方)", clause)
        if not hit:
            continue
        key = hit[1]
        before, after = clause[: hit.start()][-14:], clause[hit.end() :][:18]
        if re.search(
            r"(?:圆盘|表盘|主图|物体|中心|照片|人物|钟面|设备|车辆|屏幕|插图)的?$",
            before,
        ):
            continue
        if re.search(copy, before) or re.search(copy, after):
            proposed.add("left" if key == "右" else "right")
        elif re.search(picture, before) or re.search(picture, after):
            proposed.add(positions[key])
    return next(iter(proposed)) if len(proposed) == 1 else "auto"
