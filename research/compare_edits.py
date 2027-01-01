"""Measure rendered PNG pairs. No slide export, OCR or network access required."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np


def image(path):
    raw = path.read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected a PNG file")
    rgb = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    if rgb is None:
        raise ValueError("Cannot read PNG")
    # OpenCV returns BGR. All metrics use the maximum over the three channels.
    if rgb.ndim == 3 and rgb.shape[2] == 4:
        if not np.all(rgb[:, :, 3] == 255):
            raise ValueError("Flatten transparent pages before comparing")
        rgb = rgb[:, :, :3]
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("Expected an 8-bit RGB or opaque RGBA PNG")
    return rgb, hashlib.sha256(raw).hexdigest()


def rectangles(shape, boxes):
    h, w = shape[:2]
    result = []
    for l, t, x, y in boxes:
        if (
            not all(math.isfinite(n) for n in (l, t, x, y))
            or min(l, t) < 0
            or min(x, y) <= 0
            or l + x > 100
            or t + y > 100
        ):
            raise ValueError("Use percentages within the slide")
        l, t, x, y = (
            round(l * w / 100),
            round(t * h / 100),
            round(x * w / 100),
            round(y * h / 100),
        )
        if not (0 <= l < l + x <= w and 0 <= t < t + y <= h):
            raise ValueError("Invalid box after rounding")
        result.append((l, t, l + x, t + y))
    return result


def signal(a, b, rects):
    if a.shape != b.shape or a.dtype != np.uint8 or b.dtype != np.uint8:
        raise ValueError("PNG pairs must have the same size and colour depth")
    if not rects:
        return {"area": 0, "pixels": None, "largest": None, "cells": 0, "half": None}
    l = min(v[0] for v in rects) // 2 * 2
    t = min(v[1] for v in rects) // 2 * 2
    r = min(a.shape[1], (max(v[2] for v in rects) + 1) // 2 * 2)
    d = min(a.shape[0], (max(v[3] for v in rects) + 1) // 2 * 2)
    roi = np.zeros((d - t, r - l), bool)
    for x1, y1, x2, y2 in rects:
        roi[y1 - t : y2 - t, x1 - l : x2 - l] = True
    delta = a[t:d, l:r].astype(np.int16) - b[t:d, l:r]
    active = (np.abs(delta).max(axis=2) > 16) & roi
    count = int(active.sum())
    largest = 0
    if count:
        stats = cv2.connectedComponentsWithStats(
            active.astype(np.uint8), connectivity=8
        )[2]
        largest = int(stats[1:, cv2.CC_STAT_AREA].max())
    h, w = (v // 2 * 2 for v in roi.shape)
    cells = hits = 0
    if h and w:

        def pick(x, i, j):
            return x[i:h:2, j:w:2]

        complete = pick(roi, 0, 0) & pick(roi, 1, 0) & pick(roi, 0, 1) & pick(roi, 1, 1)
        total = (
            pick(delta, 0, 0)
            + pick(delta, 1, 0)
            + pick(delta, 0, 1)
            + pick(delta, 1, 1)
        )
        cells = int(complete.sum())
        hits = int(((np.abs(total).max(axis=2) > 16 * 4) & complete).sum())
    assert (
        0 <= largest <= count <= int(roi.sum()) and 0 <= hits <= cells <= roi.sum() / 4
    )
    return {
        "area": int(roi.sum()),
        "pixels": count,
        "largest": largest,
        "cells": cells,
        "half": hits,
    }


def grade(ref, current, box):
    l, t, r, b = box
    if ref.shape != current.shape:
        raise ValueError("Masks must have the same size")
    height, width = ref.shape
    if not (0 <= l < r <= width and 0 <= t < b <= height):
        raise ValueError("Box out of bounds")
    area = int(current.sum())
    joint = ref & current
    union = int((ref | current).sum())
    overlap = int(joint[t:b, l:r].sum())
    inside = int(current[t:b, l:r].sum())
    return {
        "inside": inside,
        "outside": area - inside,
        "common_inside": overlap,
        "intersection": int(joint.sum()),
        "union": union,
        "iou": round(int(joint.sum()) / union, 6) if union else 0.0,
        "visible": inside >= 3 and overlap >= 3,
    }


def compare(before, after, boxes, reference=None):
    a, ha = image(Path(before))
    b, hb = image(Path(after))
    regions = rectangles(a.shape, boxes)
    result = dict(input=[ha, hb], **signal(a, b, regions))
    if reference is not None:
        c, hc = image(Path(reference[0]))
        d, hd = image(Path(reference[1]))
        if c.shape != a.shape or d.shape != a.shape:
            raise ValueError("Use identical canvas sizes for all four files")
        ref = np.abs(c.astype(np.int16) - d).max(axis=2) > 16
        current = np.abs(a.astype(np.int16) - b).max(axis=2) > 16
        result.update(
            reference=[hc, hd],
            against_single_edit=[grade(ref, current, box) for box in regions],
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument(
        "--box",
        action="append",
        nargs=4,
        type=float,
        metavar=("LEFT", "TOP", "WIDTH", "HEIGHT"),
        help="Percentages of the page. May be repeated.",
    )
    parser.add_argument(
        "--reference",
        nargs=2,
        type=Path,
        metavar=("BEFORE", "AFTER"),
        help="A separately rendered single-edit pair",
    )
    args = parser.parse_args()
    try:
        result = compare(
            args.before, args.after, args.box or [[0, 0, 100, 100]], args.reference
        )
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
