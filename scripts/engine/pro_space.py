"""Measure actual OCR rectangles. Content quality and physical legibility are independent."""

from __future__ import annotations

import itertools
from statistics import median

from pro_common import clean_word
from pro_words import BODY, CHINESE, units


def _union(rects):
    """Sweep rectangles without counting duplicate OCR boxes twice."""
    if not rects:
        return 0
    slices = sorted({x for l, t, r, b in rects for x in (l, r)})
    area = 0
    for start, end in itertools.pairwise(slices):
        segments = sorted((t, b) for l, t, r, b in rects if l < end and r > start)
        last = 0
        for top, bottom in segments:
            area += max(0, bottom - max(top, last)) * (end - start)
            last = max(bottom, last)
    return area


def _match(text, reference):
    if not text:
        return None
    exact = next((key for key, word in reference if text == word), None)
    if exact:
        return exact
    if len(text) < 2:
        return None
    contained = [(len(word), key) for key, word in reference if text in word]
    if contained:
        return min(contained)[1]
    if len(text) < 5:
        return None
    fragments = {text[i : i + 3] for i in range(len(text) - 2)}
    best = max(
        ((sum(x in word for x in fragments), key) for key, word in reference),
        default=(0, None),
    )
    return best[1] if best[0] >= 0.55 * len(fragments) else None


def _pairs(body):
    """Compare adjacent lines sharing a column. Side-by-side labels are not collisions."""
    pairs = []
    for i, (r, (l, t, right, b)) in enumerate(body):
        best = None
        h = b - t
        for s, (a, y, c, d) in body[i + 1 :]:
            if y > t + h * 2.20:
                break
            if y <= t + 0.3 * h or min(right, c) - max(l, a) < 0.45 * min(
                c - a, right - l
            ):
                continue
            gap = (y + d - t - b) / (h + d - y)
            if best is None or gap < best[0]:
                best = (gap, s["id"])
        if best:
            pairs.append((best[0], r["id"], best[1]))
    return pairs


def positions(assigned, layout, width, height):
    """Detect an illustration model that puts all sections in a single column again."""
    anchors = {}
    for text, box, origin in assigned:
        if origin and len(text) >= 2:
            anchors.setdefault(origin, []).append(box)
    checks = []
    for ref in layout.get("boxes", []):
        key = ref["id"]
        if key not in anchors or ref["role"] not in BODY:
            continue
        if ref["role"] == "claim" and not any(
            key in g["items"] for g in layout.get("panel", {}).get("groups", [])
        ):
            continue
        pts = anchors[key]
        x1 = min(s[0] for s in pts) / width
        x2 = max(s[2] for s in pts) / width
        y1 = min(s[1] for s in pts) / height
        y2 = max(s[3] for s in pts) / height
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        ax, ay = (ref["x"] + ref["w"] / 2) / 960, (ref["y"] + ref["h"] / 2) / 540
        checks.append(
            {
                "id": key,
                "center": [round(x, 3), round(y, 3)],
                "target": [round(ax, 3), round(ay, 3)],
                "shifted": abs(ax - x) > 0.23 or abs(ay - y) > 0.27,
            }
        )
    review = False
    if len(checks) >= 2 and layout.get("fits"):

        def span(key):
            values = [item[key][0] for item in checks]
            return max(values) - min(values)

        collapsed = span("target") > 0.38 and span("center") < 0.18
        review = collapsed or sum(r["shifted"] for r in checks) >= max(
            2, len(checks) * 0.6
        )
    return {
        "flow": layout.get("flow"),
        "measured": len(checks),
        "review": review,
        "groups": checks,
    }


def column_pattern(page):
    """Infer the distribution of visible paragraphs, never the aesthetic merit of a slide."""
    groups = page.get("space", {}).get("composition", {}).get("groups", [])
    if len(groups) >= 2:
        points = [g["center"] for g in groups]
    else:
        # A scanned original or reference has no approved paragraphs. Use longer ink runs.
        width, height = page.get("size", (0, 0))
        if min(width, height) <= 0:
            return "unknown"
        points = []
        for row in page.get("observed", page.get("lines", [])):
            rect = row.get("ocr_box_px")
            if (
                not rect
                or len(rect) != 4
                or row.get("confidence", 1) < 0.75
                or units(clean_word(row.get("text", ""))) < 8
            ):
                continue
            x, y, w, h = rect
            if (
                0.11 * height <= y <= height * 0.96
                and 0.01 * height < h < 0.085 * height
                and w > 0.10 * width
            ):
                points.append(((x + w / 2) / width, (y + h / 2) / height))
        if len(points) < 5:
            return "unknown"
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if max(xs) - min(xs) > 0.31:
        return "distributed"
    if max(ys) - min(ys) < 0.13:
        return "unknown"
    if max(xs) < 0.43 and median(xs) < 0.38:
        return "left"
    if min(xs) > 0.57 and median(xs) > 0.62:
        return "right"
    return "middle"


def observed_rhythm(pages):
    patterns = {p["id"]: column_pattern(p) for p in pages}
    sided = [key for key, v in patterns.items() if v in ("left", "right")]
    measured = sum(v != "unknown" for v in patterns.values())
    advice = []
    if len(sided) >= 3 and len(sided) * 2 >= measured and measured * 2 >= len(pages):
        advice.append(
            f"成图有 {measured} 页能判断正文分布，其中 {len(sided)} 页集中在一侧。"
            "左右互换仍属同一种排法。新稿可核查是否沿用了相同构图，照图还原则保持原样。"
        )
    return {
        "measured": measured,
        "side_pages": sided,
        "patterns": patterns,
        "advice": advice,
    }


def measure_page(observed, size, slide=None, image=None):
    """Use a normalized display width, not the PNG's resolution or a guessed point size."""
    width, height = size
    if min(width, height) <= 0:
        raise ValueError("页面宽高需要大于零")
    slide = slide or {}
    layout = slide.get("layout", {})
    planned = slide.get("items", [])
    references = [(s["id"], clean_word(s["text"])) for s in planned]
    roles = {s["id"]: s["role"] for s in planned}
    kind = slide.get("text_density", {}).get("mode")
    for_report = kind == "report"
    talk = layout.get("purpose") == "talk"
    limit = 17 if talk else 14
    rows = []
    seen = set()
    for row in observed:
        raw = row.get("ocr_box_px")
        text = clean_word(row.get("text", ""))
        if not raw or len(raw) != 4 or not text or row.get("confidence", 1) < 0.57:
            continue
        x, y, w, h = raw
        box = (max(0, x), max(0, y), min(width, x + w), min(height, y + h))
        if box[2] <= box[0] or box[3] <= box[1] or (box, text) in seen:
            continue
        seen.add((box, text))
        rows.append((row, box))
    rows.sort(key=lambda item: (item[1][1], item[1][0]))
    body = []
    header = []
    tags = []
    normalized = 960 / width
    typical = median([bb[3] - bb[1] for _, bb in rows]) if rows else 0
    predecessors = []
    for row, bb in rows:
        text = clean_word(row["text"])
        ident = _match(text, references)
        # A trailing value such as "55 分钟" may also occur in the title. Test
        # the preceding line of the same column before assigning a short tail.
        if references and len(text) <= 18:
            left, top, _, bottom = bb
            for prev, place, origin in reversed(predecessors):
                if top - place[3] > 1.6 * (bottom - top):
                    break
                if (
                    origin
                    and top > place[1] + 0.3 * (bottom - top)
                    and abs(left - place[0]) < 1.1 * (bottom - top)
                    and any(
                        key == origin and prev[-8:] + text in value
                        for key, value in references
                    )
                ):
                    ident = origin
                    break
        predecessors.append((text, bb, ident))
        role = roles.get(ident)
        h = bb[3] - bb[1]
        if role == "title" or (
            not planned and bb[1] < height * 0.28 and h > typical * 1.42
        ):
            header.append((row, bb))
        elif role in BODY or (not planned and units(text) >= 5 and h <= 1.40 * typical):
            body.append((row, bb))
        elif role in {"unit", "label", "source"}:
            tags.append((row, bb))
    lengths = [max(1, len(clean_word(r["text"]))) for r, _ in body]
    count = sum(lengths)
    small = []
    tiny = []
    low = []
    heights = []
    for (row, (l, t, r, b)), length in zip(body, lengths, strict=True):
        h = (b - t) * normalized
        heights.append(h)
        if h < limit and length >= 3:
            small.append(row["id"])
        if (
            h < (11.8 if talk else 10.0)
            and length >= 5
            and row.get("confidence", 1) >= 0.83
        ):
            tiny.append((row["id"], length))
        if image is not None and length >= 6 and min(b - t, r - l) >= 6:
            # A low spread is a reason to look, not a claim about exact text or background colour.
            hist = image.crop((int(l), int(t), int(r), int(b))).convert("L").histogram()
            total = sum(hist)
            span = []
            n = 0
            for level, num in enumerate(hist):
                n += num
                if not span and n >= total * 0.06:
                    span.append(level)
                if n >= total * 0.94:
                    span.append(level)
                    break
            if len(span) == 2 and span[1] - span[0] < 48:
                low.append(row["id"])
    pairs = _pairs(body)
    close = [(r, s) for gap, r, s in pairs if gap < 0.99]
    area = width * height
    share = _union([bb for row, bb in body]) / area
    all_share = _union([bb for row, bb in rows]) / area
    issues = []
    # Reject only repeated, high-confidence tiny body text on newly authored reports.
    # An unknown screenshot, a caption and a cover have different expectations.
    blocked = for_report and len(tiny) >= 3 and sum(k for _, k in tiny) >= count * 0.35
    if blocked:
        state = "too_small"
        issues.append(
            "大段正文在常用显示宽度下过小。放大正文字号、调整图文比例，仍放不下时按小节拆页。"
        )
    elif not rows or (for_report and not body):
        state = "uncertain"
        issues.append("没有定位到可信的正文框，需查看原图和文字识别结果。")
    elif kind in {"structure", "brief", "visual"}:
        state = "special"
    elif len(small) >= 2 and len(small) >= len(body) * 0.25:
        state = "small"
        issues.append("多行正文偏小，先对照投影或实际阅读大小试读。")
    elif (len(close) >= 2 and len(close) >= len(pairs) * 0.25) or share > 0.56:
        state = "crowded"
        issues.append(
            "正文行距紧或文字区域过满，优先增加行距、缩短单行或拆开相邻段落。"
        )
    elif for_report and share < 0.085 and len(body) >= 2:
        state = "sparse"
        issues.append(
            "正文所占区域较小。保留完整说明，优先放大正文，再看是否需要补充依据。"
        )
    elif not body:
        state = "uncertain"
        issues.append("无法可靠区分正文与标注，保留原图并人工核对。")
    else:
        state = "readable"
    from skill_density import audit

    budget = audit(slide, body) if for_report else None
    if budget and budget["over_by"]:
        issues.append(
            "按成图识别的正文超过建议篇幅约 "
            + str(budget["over_by"])
            + " 个计量单位，核实是否拥挤或有重复解释。不要缩字号或删改已批准原文。"
        )
    if budget and budget.get("under_by"):
        issues.append(
            "成图正文低于建议范围约 "
            + str(budget["under_by"])
            + " 个计量单位。先比对原图与正文复读结果，确认是文字漏排还是识别漏读。保留完整解释，不能用标题、数字或页脚两行代替。"
        )
    if low:
        issues.append("有正文区域明暗接近，需核对字色、底色和插图是否互相干扰。")
    composition = positions(predecessors, layout, width, height)
    if composition["review"]:
        issues.append(
            "正文分布和计划差异较大。对照各栏阅读顺序、配图位置，确认是否又变成单侧排文。"
        )
    if planned and not header and any(r.get("role") == "title" for r in planned):
        issues.append("未稳定识别标题。若用了艺术字，逐字复核笔画、数字和断行。")
    tiny_tags = [r["id"] for r, bb in tags if (bb[3] - bb[1]) * normalized < 11]
    if tiny_tags:
        issues.append("有图注或单位偏小，需单独放大确认。")
    status = {
        "too_small": "正文过小",
        "small": "部分字偏小",
        "crowded": "排版偏挤",
        "sparse": "正文区域偏小",
        "special": "按页型核对",
        "uncertain": "需目视判断",
        "readable": "行距与字号未见明显异常",
    }[state]
    output = {
        "state": state,
        "status": status,
        "blocked": blocked,
        "body_rows": len(body),
        "budget": budget,
        "body_han": sum(len(CHINESE.findall(row["text"])) for row, _ in body),
        "body_area": round(share, 4),
        "all_text_area": round(all_share, 4),
        "median_height_960": round(median(heights), 1) if heights else None,
        "median_step": round(median(p[0] for p in pairs), 2) if pairs else None,
        "small_ids": small,
        "tiny_ids": [v[0] for v in tiny],
        "tight_pairs": [list(pair) for pair in close],
        "low_contrast_ids": low,
        "small_label_ids": tiny_tags,
        "title_ids": [r["id"] for r, _ in header],
        "attention": issues,
        "planned": bool(planned),
        "composition": composition,
    }
    from skill_pilot import check_space

    check_space(output, body, size, slide)
    return output
