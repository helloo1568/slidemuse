"""Local readability of recognized body copy in the approved bitmap."""

from __future__ import annotations

import re
from statistics import median


def _spans(approved):
    """Match against one approved line at a time. Explicit newlines are intentional."""
    from pro_common import clean_word
    from skill_layout import unbroken

    for key, text in approved:
        for line in text.splitlines():
            plain = clean_word(line)
            if len(plain) < 5:
                continue
            quantities = []
            for match in unbroken(line):
                start = len(clean_word(line[: match.start()]))
                quantities.append((start, start + len(clean_word(match[0]))))
            yield key, plain, quantities


def _breaks(lines, approved):
    """Use a neighbouring line in the same column and the original sentence."""
    from pro_common import clean_word

    sources = list(_spans(approved))
    seen = []
    issues = []
    for row in sorted(lines, key=lambda r: r["ocr_box_px"][1]):
        x, y, w, h = row["ocr_box_px"]
        plain = clean_word(row["text"])
        if not plain:
            continue
        for prev, word in reversed(seen):
            u, v, a, b = prev["ocr_box_px"]
            if (
                not 0.62 <= b / h <= 1.64
                or abs(x - u) > max(h, b) * 1.3
                or not 0.65 <= (y - v) / b <= 1.94
                or len(word) < 4
            ):
                continue
            # A short title or an independent numbered item has no joined match.
            context = word[-9:] + plain[:8]
            hit = False
            for key, original, quantities in sources:
                start = original.find(context)
                if start < 0:
                    continue
                index = start + len(word[-9:])
                hit = True
                orphan = (
                    index + len(plain) == len(original)
                    and re.fullmatch(r"[\u3400-\u9fff]{1,2}", plain)
                    and w < 0.37 * a
                )
                cut = next(((i, j) for i, j in quantities if i < index < j), None)
                if orphan or cut:
                    issues.append(
                        {
                            "item": key,
                            "rows": [prev["id"], row["id"]],
                            "kind": "quantity" if cut else "orphan",
                            "fragment": original[cut[0] : cut[1]]
                            if cut
                            else row["text"],
                            "box_px": list(row["ocr_box_px"]),
                        }
                    )
                break
            if hit:
                break
        seen.append((row, plain))
    return issues


def _line(patch, count):
    """Look for local weak strokes and estimate ink height without the OCR padding."""
    import numpy as np

    h, w = patch.shape
    if h < 10 or w < 4 * h or count < 7:
        return None, []
    lo, mid, hi = np.percentile(patch, [4, 50, 96])
    light = hi - mid > mid - lo
    separation = max(hi - mid, mid - lo)
    if separation < 62:
        return None, []
    # The sign is taken from the line, but each region has its own substrate.
    n = min(18, count // 3, int(w / (1.7 * h)))
    weak = []
    if n >= 3:
        cuts = np.linspace(0, w, n + 1, dtype=int)
        for i in range(n):
            x, end = int(cuts[i]), int(cuts[i + 1])
            part = patch[:, x:end]
            l, m, r = np.percentile(part, [4, 50, 96])
            delta = r - m if light else m - l
            if (
                delta < min(65, separation * 0.46)
                and r - l < 84
                and 6 <= r - l
                and np.mean(np.abs(part.astype(float) - m) >= 6) > 0.06
            ):
                weak.append((x, end, round(float(delta), 1)))
    if light:
        mask = patch >= mid + separation * 0.45
    else:
        mask = patch <= mid - separation * 0.45
    # A highlight behind faded light text can occupy the whole OCR rectangle.
    # Estimate height from the remaining visible strokes, never the highlight.
    for left, right, _ in weak:
        mask[:, left:right] = False
    if not 0.035 <= mask.mean() <= 0.44:
        return None, weak
    rows = np.flatnonzero(mask.sum(1) >= max(2, min(12, round(w * 0.012))))
    if rows.size < 5:
        return None, weak
    top, bottom = int(rows[0]), int(rows[-1])
    if bottom - top + 1 < h * 0.42 or rows.size < 0.72 * (bottom - top + 1):
        return None, weak
    return bottom - top + 1, weak


def inspect(slide, grayscale, lines):
    import numpy as np
    from pro_common import clean_word
    from pro_words import BODY

    approved = [
        (row["id"], row["text"])
        for row in slide.get("items", [])
        if row.get("role") in BODY and row.get("id")
    ]
    ready = []
    heights, weak = {}, []
    words = [clean_word(value) for _, value in approved]
    width, height = grayscale.size
    for row in lines:
        box = row.get("ocr_box_px")
        if (
            not row.get("id")
            or not box
            or len(box) != 4
            or min(box[2:]) < 1
            or row.get("confidence", 0) < 0.8
        ):
            continue
        ready.append(row)
        token = clean_word(row["text"])
        if len(token) < 7 or not any(token in value for value in words):
            continue
        x, y, w, h = map(round, box)
        if x < 0 or y < 0 or x + w > width or y + h > height:
            continue
        patch = np.asarray(grayscale.crop((x, y, x + w, y + h)))
        ink, fades = _line(patch, len(token))
        if ink is not None and len(re.findall(r"[\u3400-\u9fff]", token)) >= 4:
            heights[row["id"]] = round(ink * 960 / width, 1)
        for u, v, delta in fades:
            weak.append(
                {
                    "row": row["id"],
                    "box_px": [x + u, y, v - u, h],
                    "local_separation": delta,
                }
            )
    splits = _breaks(ready, approved) if approved else []
    notes = []
    if splits:
        for problem in splits[:4]:
            suffix = (
                "数字与单位或区间分到了两行，整体移到同一行。"
                if problem["kind"] == "quantity"
                else "段末只剩一两个字，调整上行断句或放宽本段。"
            )
            notes.append("、".join(problem["rows"]) + " " + suffix)
    if weak:
        keys = list(dict.fromkeys(hit["row"] for hit in weak))
        notes.append(
            "、".join(keys[:5])
            + " 局部笔画偏淡，移开这段文字下的亮斑或纹理，保留整段原文。"
        )
    purpose = (slide.get("layout") or {}).get("purpose")
    limit = 15 if purpose == "talk" else 12.5
    small = [key for key, v in heights.items() if v < limit]
    if (
        (slide.get("text_density") or {}).get("mode") == "report"
        and len(small) >= 3
        and len(small) >= 0.3 * len(heights)
    ):
        notes.append(
            "、".join(small[:5])
            + " 实际笔画偏小。放宽文字区，用原生文字排足字号，复读完整正文。"
        )
    return {
        "median_ink_height_960": round(median(heights.values()), 1)
        if heights
        else None,
        "ink_heights_960": heights,
        "small_ink_ids": small,
        "weak_regions": weak,
        "line_breaks": splits,
    }, notes
