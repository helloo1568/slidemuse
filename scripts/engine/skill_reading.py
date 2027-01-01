"""Local artwork and text operations. See layout_selection for the readability checks."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise


def _compact(text):
    return "".join(
        c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum()
    )


def repeated_copy(items, rows):
    """Require substantial matching prose. Labels, dates and a title alone are not a page."""
    title = _compact(next((r["text"] for r in items if r["id"] == "_title"), ""))
    body = "".join(
        _compact(r["text"])
        for r in items
        if r["role"] not in {"title", "subheading", "label", "unit", "source"}
        and r["id"] != "_title"
    )
    if len(body) < 8:
        return False
    lines = [_compact(r["text"]) for r in rows if r["confidence"] >= 0.60]
    seen = "".join(lines)
    if len(seen) < 12:
        return False

    # Count distinct windows so duplicate labels cannot add up to an entire paragraph.
    # Match independently of OCR column traversal, line wraps, punctuation and spacing.
    def grams(text):
        return {text[i : i + 4] for i in range(len(text) - 3)}

    expected = grams(body)
    observed = grams(seen)
    common = expected & observed
    head = len(title) >= 4 and (
        title in seen
        or len(title) >= 10
        and len(grams(title) & observed) >= 0.60 * len(grams(title))
    )
    matching_rows = sum(bool(grams(line) & common) for line in lines)
    if head and len(common) >= max(5, 0.24 * len(expected)):
        return True
    return matching_rows >= 3 and len(common) >= max(28, 0.48 * len(expected))


def verify_art(paths, slide, cache):
    from PIL import Image, ImageOps
    from pro_ocr import cached, lines

    for path in paths:
        if cache is None:
            with Image.open(path) as img:
                rows = lines(ImageOps.exif_transpose(img), detail=False)
        else:
            rows = cached(path, cache, detail=False)
        if repeated_copy(slide["items"], rows):
            raise ValueError(
                f"{slide['id']} 的 {path.name} 已含本页成段原文，继续排版会重复。"
                "保留整页图做成图核对，需要可编辑时按原图还原。"
            )


PROSE = {"body", "evidence", "reason", "boundary", "action", "claim"}


def space_sections(layout, bottom):
    """Use spare height between sections while preserving the title and art anchors."""
    if layout["flow"] != "side" or not layout["fits"]:
        return
    boxes = layout["boxes"]
    heads = [i for i, b in enumerate(boxes) if b["role"] == "subheading"]
    if len(heads) < 2:
        return
    spare = bottom - max(b["y"] + b["h"] for b in boxes)
    increase = min(layout["body_pt"] * 0.85, spare / (len(heads) - 1))
    if increase <= 0:
        return
    shift = 0
    for i, b in enumerate(boxes):
        if i in heads[1:]:
            shift += increase
        b["y"] = round(b["y"] + shift, 2)


def emphasis(items, accent):
    """Mark at most two comparisons, keeping each quantity and its unit in a single run."""
    from skill_layout import unbroken

    candidates = []
    for row in items:
        if row["role"] not in PROSE:
            continue
        text = row["text"]
        matches = list(unbroken(text))
        if not matches:
            continue
        selected = matches[:1]

        def unit(m):
            return re.sub(r"[\d.,\s+−~～–—至-]", "", m[0]).casefold().replace("％", "%")

        for a, b in pairwise(matches):
            if (
                unit(a) == unit(b)
                and re.sub(r"\s", "", a[0]) != re.sub(r"\s", "", b[0])
                and b.start() - a.end() <= 36
            ):
                selected = [a, b]
                break
        candidates.append((len(selected), row["role"] == "claim", row["id"], selected))
    ranked = sorted(candidates, key=lambda c: c[:2], reverse=True)
    result = {}
    for count, _, ident, selected in ranked:
        if result and (count < 2 or len(result) >= 2):
            break
        result[ident] = [
            {"start": m.start(), "end": m.end(), "color": accent, "bold": True}
            for m in selected
        ]
    return result
