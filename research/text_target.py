"""Read-only 1280 x 720 text-target diagnostics from the screenshot editing trial."""

from __future__ import annotations

import argparse
import json
import unicodedata
from difflib import SequenceMatcher

from pptx import Presentation


def norm(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def rect(p, s):
    return [
        round(1280 * s.left / p.slide_width),
        round(720 * s.top / p.slide_height),
        round(1280 * (s.left + s.width) / p.slide_width),
        round(720 * (s.top + s.height) / p.slide_height),
    ]


def spans(target, sequence):
    # Diagnostic only. Find contiguous strings spanning two or more objects.
    text = ""
    ranges = []
    for sid, sub in sequence:
        if sub:
            ranges.append((sid, len(text), len(text) + len(sub)))
            text += sub
    at = text.find(target)
    while at != -1:
        hits = [sid for sid, i, j in ranges if j > at and i < at + len(target)]
        if len(hits) >= 2:
            return hits
        at = text.find(target, at + 1)
    return []


def inspect_shapes(p, target, box, slide_number=1):
    target = norm(target)
    if not target or slide_number < 1 or slide_number > len(p.slides):
        raise ValueError("Specify non-empty text and an existing page number")
    if not (0 <= box[0] < box[2] <= 1280 and 0 <= box[1] < box[3] <= 720):
        raise ValueError("The box must be within 1280 by 720")
    l, t, r, b = box
    boxes = []
    for s in p.slides[slide_number - 1].shapes:
        if not s.has_text_frame or not norm(s.text):
            continue
        x, y, w, h = rect(p, s)
        ok = 2 * l <= x + w < 2 * r and 2 * t <= y + h < 2 * b
        boxes.append((s, norm(s.text), ok, x, y))
    ids = [(s.shape_id, v) for s, v, *_ in boxes]
    by_y = [(s.shape_id, v) for s, v, *_ in sorted(boxes, key=lambda q: (q[4], q[3]))]
    hits = [s for s, v, ok, *_ in boxes if ok and v == target]
    local = [(s, v) for s, v, ok, *_ in boxes if ok]
    joined = spans(target, ids) or spans(target, by_y)
    diag = {
        "boxes": len(boxes),
        "local": len(local),
        "exact_text": sum(v == target for _, v, *_ in boxes),
        "eligible": len(hits),
        "split": joined,
        "nearest": round(
            max(
                (
                    SequenceMatcher(None, target, v, autojunk=False).ratio()
                    for s, v in local
                ),
                default=0.0,
            ),
            4,
        ),
    }
    if not hits:
        reason = (
            "elsewhere"
            if diag["exact_text"]
            else "split"
            if joined
            else "text_mismatch"
            if local
            else "absent"
        )
        return diag, None, reason
    if len(hits) > 1:
        return diag, None, "ambiguous"
    (s,) = hits
    ps = s.text_frame.paragraphs
    if len(ps) != 1 or not ps[0].runs or s._element.xpath(".//a:br|.//a:fld"):
        return diag, None, "unsupported"
    return diag, s, "matched"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck")
    parser.add_argument("text")
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument(
        "--box",
        nargs=4,
        type=int,
        default=[0, 0, 1280, 720],
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
    )
    args = parser.parse_args()
    try:
        info, shape, reason = inspect_shapes(
            Presentation(args.deck), args.text, args.box, args.page
        )
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(
        json.dumps(
            dict(
                info,
                reason=reason,
                shape_id=shape.shape_id if shape is not None else None,
            ),
            indent=2,
        )
    )
