"""Small, independent image measurements for manual review of new slide artwork."""

from __future__ import annotations

from collections import Counter
from itertools import combinations, pairwise


def aligned(rects):
    """Reject irregular spacing and staggered collages. All coordinates are on 480 x 270."""
    for n in (4, 3):
        for group in combinations(rects, n):
            dims = list(zip(*group))
            if any(min(d) < 0.78 * max(d) for d in dims[2:]):
                continue
            w, h = min(dims[2]), min(dims[3])
            row = sorted(group)
            gaps = [b[0] - a[0] - a[2] for a, b in pairwise(row)]
            if (
                max(dims[1]) - min(dims[1]) < 0.11 * h
                and min(gaps) >= -2
                and max(gaps) <= 0.28 * w
            ):
                return "gallery", row
            if n == 4:
                order = sorted(group, key=lambda r: r[1])
                a, b = sorted(order[:2])
                c, d = sorted(order[2:])
                if (
                    abs(a[1] - b[1]) < 0.1 * h
                    and abs(c[1] - d[1]) < 0.1 * h
                    and abs(a[0] - c[0]) < 0.1 * w
                    and abs(b[0] - d[0]) < 0.1 * w
                    and -2 <= b[0] - a[0] - a[2] < 0.25 * w
                    and -2 <= c[1] - a[1] - a[3] < 0.25 * h
                ):
                    return "grid", [a, b, c, d]
    return None, []


def circles(gray, rects):
    """A circle vote on its own often identifies a product or text, not a crop."""
    import cv2
    import numpy as np

    found = cv2.HoughCircles(
        cv2.GaussianBlur(gray, (5, 5), 1.25),
        cv2.HOUGH_GRADIENT,
        1,
        60,
        param1=85,
        param2=42,
        minRadius=27,
        maxRadius=124,
    )
    if found is None:
        return []
    edges = cv2.dilate(
        cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0.85), 55, 125),
        np.ones((3, 3), "uint8"),
    )
    t = np.linspace(0, 2 * np.pi, 180, endpoint=False)
    result = []
    for x, y, r in found[0]:
        if min(x, y, 480 - x, 270 - y) < r - 3:
            continue
        xs, ys = np.rint([x + np.cos(t) * r, y + np.sin(t) * r]).astype(int)
        hit = edges[ys.clip(0, 269), xs.clip(0, 479)] > 0
        bound = any(
            max(abs(x - w / 2 - a), abs(y - h / 2 - b), abs(w / 2 - r), abs(h / 2 - r))
            < 0.10 * r
            for a, b, w, h in rects
        )
        if (
            hit.mean() >= 0.82
            and hit.reshape(10, -1).mean(axis=1).min() >= 0.28
            or bound
            and hit.mean() >= 0.62
        ):
            result.append([round(x), round(y), round(r)])
    return sorted(result)


def curved(labels, stats):
    """Look for sustained bending of a long photo boundary, excluding a straight slant."""
    import numpy as np

    for i, (x, y, w, h, area) in enumerate(stats, 1):
        if (
            h < 180
            or not 125 <= w <= 350
            or (x > 20 and x + w < 460)
            or area < 0.55 * w * h
        ):
            continue
        part = labels[y : y + h] == i
        if x < 21:
            part = part[:, ::-1]
        line = part.argmax(1)
        # Discard running heads, footers, small speckles and local cutouts.
        samples = np.array([np.median(v) for v in np.array_split(line, 22)])[1:-1]
        t = np.arange(len(samples))
        residual = samples - np.polyval(np.polyfit(t, samples, 1), t)
        if (
            np.ptp(np.percentile(residual, [10, 90])) >= 16
            and np.percentile(abs(np.diff(samples)), 85) < 17
        ):
            return [int(x), int(y), int(w), int(h)]
    return []


def observe_frames(image, lines):
    import cv2
    import numpy as np

    if image.width < 400 or abs(image.width / image.height - 16 / 9) > 0.1:
        return {"shape": "unknown"}
    gray = cv2.cvtColor(
        np.asarray(image.convert("RGB").resize((480, 270))), cv2.COLOR_RGB2GRAY
    )
    # Treat dark paper like light paper. Detect the background from the outer margin.
    if (
        np.median(
            np.concatenate(
                [
                    gray[:12].ravel(),
                    gray[-12:].ravel(),
                    gray[:, :12].ravel(),
                    gray[:, -12:].ravel(),
                ]
            )
        )
        < 118
    ):
        gray = 255 - gray
    mask = (gray < np.percentile(gray, 80) - 38).astype("uint8")
    for item in lines:
        if not item.get("ocr_box_px"):
            continue
        x, y, w, h = item["ocr_box_px"]
        x, w = [round(v * 480 / image.width) for v in (x, w)]
        y, h = [round(v * 270 / image.height) for v in (y, h)]
        mask[max(0, y - 2) : y + h + 2, max(0, x - 1) : x + w + 1] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), "uint8"))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    stats = stats[1:]
    rects = [
        [int(x), int(y), int(w), int(h)]
        for x, y, w, h, val in stats
        if w >= 52 and h >= 47 and val >= 0.45 * w * h
    ]
    group, boxes = aligned(rects)
    if group:
        return {"shape": group, "count": len(boxes), "boxes_480": boxes}
    rings = circles(gray, rects)
    bend = curved(labels, stats)
    if len(rings) in (3, 4):
        xs, ys, rs = zip(*rings)
        if (
            max(ys) - min(ys) <= 0.35 * max(rs)
            and min(rs) >= 0.73 * max(rs)
            and min(np.diff(xs)) >= 1.65 * min(rs)
        ):
            return {"shape": "rings", "count": len(rings), "circles_480": rings}
    if bend:
        if len(rings) == 2:
            return {
                "shape": "insets",
                "count": 3,
                "circles_480": rings,
                "bounds_480": bend,
            }
        return {"shape": "curve", "bounds_480": bend}
    if len(rings) == 1 and rings[0][2] >= 50:
        return {"shape": "lens", "count": 1, "circles_480": rings}
    return {"shape": "unknown"}


def frame_review(rows, slides):
    """Unknown measurements are unverified, never a finding that the artwork is wrong."""
    from skill_framing import MOTIFS

    observed, requests, attention = {}, {}, {}
    manual = set()
    for row in rows:
        key = row["id"]
        slide = slides[key]
        layout = slide.get("layout", {})
        art = layout.get("art_direction", {})
        planned = art.get("shape")
        if (
            layout.get("fixed")
            or layout.get("structural")
            or layout.get("protected_art")
            or slide.get("visual_materials")
            or layout.get("figure_boxes")
            or slide.get("text_density", {}).get("mode") == "structure"
            or planned in {"locked", "document", "bleed", "index"}
        ):
            continue
        actual = row.get("visual", {}).get("appearance", {}).get("frames")
        if not actual:
            continue
        observed[key] = actual["shape"]
        if layout.get("panel", {}).get("relation_layout"):
            manual.add(key)
            requests[key] = {"shape": planned, "count": len(layout.get("zones", []))}
            if row.get("space", {}).get("composition", {}).get("review"):
                attention[key] = (
                    "检查实图中的图件、引线与对应小节是否在同一组，换行后是否仍按原顺序阅读。"
                )
            continue
        if planned in {
            "staggered",
            "feature_pair",
            "four_sections",
            "topic_rows",
            "conclusion_side",
            "photo_bookends",
        }:
            manual.add(key)
            requests[key] = {"shape": planned, "count": len(art.get("frames", []))}
            if row.get("space", {}).get("composition", {}).get("review"):
                attention[key] = (
                    "分节位置与计划不同，核对每幅图和对应段落有无错行、串栏。"
                )
            continue
        if planned in {"detail_band", "wings"}:
            manual.add(key)
            requests[key] = {"shape": planned, "count": 3}
            attention[key] = (
                "对照原图检查主景与两幅局部，确认两节原文各自对应，装饰不计作局部。"
            )
            continue
        if layout.get("panel", {}).get("window") and art.get("frames"):
            # The circular/rectangular detector cannot identify an irregular outline.
            manual.add(key)
            requests[key] = {"shape": planned, "count": len(art["frames"])}
            continue
        planned = {
            "caption_top": "gallery",
            "caption_bottom": "gallery",
            "node_labels": "rings",
        }.get(planned, planned)
        if planned not in MOTIFS:
            continue
        expected = "curve" if planned in {"arc", "wave"} else planned
        count = len(art.get("frames", []))
        requests[key] = {"shape": expected, "count": count or None}
        if actual["shape"] == "unknown":
            continue
        if actual["shape"] != expected or count and count != actual.get("count"):
            attention[key] = (
                "实图的取景边界或画面数量与计划不同，请对照原图复核分组、先后与对应文字。"
            )
    counts = Counter(v for v in observed.values() if v != "unknown")
    dominant = []
    if counts:
        shape, n = counts.most_common(1)[0]
        if n >= 4 and n >= 0.7 * len(observed):
            dominant = [k for k, v in observed.items() if v == shape]
            attention.setdefault(
                dominant[-1],
                "、".join(dominant)
                + " 多次使用相同的取景轮廓，通看整套，核对是否适合当前内容。",
            )
    unconfirmed = [k for k in requests if k in manual or observed[k] == "unknown"]
    if len(unconfirmed) >= 3 and len(unconfirmed) * 2 >= len(requests):
        attention.setdefault(
            unconfirmed[0],
            "、".join(unconfirmed)
            + " 的取景方式未能自动确认。请并排看实图，检查主图轮廓、场景数和对应段落。",
        )
    return {
        "observed": observed,
        "planned": requests,
        "counts": dict(counts),
        "unconfirmed": unconfirmed,
        "dominant": dominant,
        "attention": attention,
    }
