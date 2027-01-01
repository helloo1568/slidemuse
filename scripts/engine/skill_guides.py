"""Propose geometry in source pixels, then lift only explicitly approved marks."""

import math

import cv2
import numpy as np
from pro_common import box, safe_id

ENDS = {"none", "oval", "triangle", "stealth", "diamond"}


def _tone(rgb, x, y):
    return "#" + bytes(rgb[y, x]).hex().upper()


def _triangle_size(rgb, tip, toward, tone, width):
    """Measure a symmetric taper in the original, including its return to a thin shaft."""
    length = math.dist(tip, toward)
    unit = max(width, rgb.shape[1] / 480)
    reach = min(round(6 * unit) + 3, int(length * 0.42), 128)
    if reach < 9 or unit < 1.5:
        return
    ux, uy = np.subtract(toward, tip) / length
    radius = round(3 * unit)
    d, t = np.mgrid[0:reach, -radius : radius + 1]
    x = np.rint(tip[0] + d * ux - t * uy).astype(int)
    y = np.rint(tip[1] + d * uy + t * ux).astype(int)
    if min(x.min(), y.min()) < 0 or x.max() >= rgb.shape[1] or y.max() >= rgb.shape[0]:
        return
    matches = np.abs(rgb[y, x].astype(np.int16) - tone).max(2) < 78
    # Only consider runs joined to the centre line. Ignore nearby labels.
    left = np.cumprod(matches[:, : radius + 1][:, ::-1], axis=1).sum(1)
    right = np.cumprod(matches[:, radius:], axis=1).sum(1)
    widths = left + right - matches[:, radius]
    shaft = max(width, np.median(widths[-3:]))
    start = max(1, round(unit * 0.55))
    thick = np.flatnonzero(widths[start:] >= max(4, shaft * 1.8)) + start
    if len(thick) < 3 or thick[-1] >= reach - 2:
        return
    end = int(thick[-1]) + 1
    profile = widths[start:end]
    span = float(max(profile))
    if (
        len(profile) < 4
        or not 1.5 * unit <= span <= 5.6 * unit
        or not 1.45 * unit <= end <= 5.6 * unit
        or min(profile) < 1
        or profile[0] > 0.6 * span
        or max(profile[-2:]) < 0.78 * span
        or shaft > width * 1.7
        or np.mean(abs(left[start:end] - right[start:end])) > max(2, 0.5 * unit)
        or np.corrcoef(profile, np.arange(len(profile)))[0, 1] < 0.84
    ):
        return

    # PowerPoint renders small / medium / large at about 2 / 3 / 5 times
    # the shaft with a two-point minimum. Width and depth are independent.
    def size(px):
        return min(
            ((2, "sm"), (3, "med"), (5, "lg")), key=lambda p: abs(px - unit * p[0])
        )[1]

    # An OCR coordinate indexes the pixel's upper left corner. Convert the
    # final shoulder pixel to an edge along the shaft before quantizing depth.
    depth = end - 0.5 + (ux + uy) / 2
    return [size(span), size(depth)]


def fit_ends(element, trace, rgb):
    """Only a traced triangle may change size. Preserve explicit native geometry."""
    ends = element.get("ends", ())
    if (
        not trace
        or trace.get("kind") != "line"
        or "triangle" not in ends
        or "end_sizes" in element
    ):
        return element
    color = trace.get("color", "").lstrip("#")
    if len(color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in color):
        return element
    tone = np.array(list(bytes.fromhex(color)), dtype=np.int16)
    points = trace["points"]
    width = float(trace.get("width_px", 2))
    sizes = [["lg", "lg"], ["lg", "lg"]]
    for i, (end, tip, toward) in enumerate(
        zip(ends, (points[:2], points[2:]), (points[2:], points[:2]), strict=True)
    ):
        if end == "triangle":
            sizes[i] = _triangle_size(rgb, tip, toward, tone, width) or sizes[i]
    if any(v != ["lg", "lg"] for v in sizes):
        return dict(element, end_sizes=sizes)
    return element


def _endpoint(rgb, gray, x, y, ux, uy, width, tone, light):
    # A line detector usually stops at the base of an arrowhead. Follow the
    # matching colour outwards and look for a symmetric taper before extending it.
    r = min(44, max(12, width * 11))
    d, t = np.mgrid[-r:5, -r // 2 : r // 2 + 1]
    xx = np.rint(x + d * ux - t * uy).astype(int)
    yy = np.rint(y + d * uy + t * ux).astype(int)
    if (
        xx.min() >= 0
        and yy.min() >= 0
        and xx.max() < rgb.shape[1]
        and yy.max() < rgb.shape[0]
    ):
        hits = np.max(abs(rgb[yy, xx].astype(float) - tone), axis=2) < 70
        spans = hits.sum(axis=1)
        for base in range(r - 6, r + 4):
            if not max(5, width * 2.4) <= spans[base] < r * 0.85:
                continue
            for tip in range(max(0, base - r), base - 6):
                f = spans[tip : base + 1]
                if (
                    1 <= f[0] <= width + 1
                    and np.min(f) > 0
                    and f[-1] > f[0]
                    and f[-1] >= max(f) * 0.82
                    and np.corrcoef(f, np.arange(len(f)))[0, 1] > 0.9
                    and abs(np.mean(t[tip : base + 1][hits[tip : base + 1]])) <= 1.8
                ):
                    return x + (tip - r) * ux, y + (tip - r) * uy, "triangle"
    return x, y, _tip(gray, x, y, ux, uy, width, light)


def _tip(gray, x, y, ux, uy, width, light):
    """Sample perpendicular profiles just inside/outside a shaft endpoint."""
    r = max(4, min(22, round(width * 4)))
    d, t = np.mgrid[-r : r + 1, -r : r + 1]
    xx = np.rint(x + d * ux - t * uy).astype(int)
    yy = np.rint(y + d * uy + t * ux).astype(int)
    if (
        xx.min() < 0
        or yy.min() < 0
        or xx.max() >= gray.shape[1]
        or yy.max() >= gray.shape[0]
    ):
        return "none"
    patch = gray[yy, xx].astype(float)
    bg = np.median(patch[:, [0, -1]])
    hits = (patch - bg) * (1 if light else -1) > 26
    spans = hits.sum(axis=1)
    if not width * 1.8 < spans.max() < 2 * r or hits.mean() > 0.6:
        return "none"
    sides = np.minimum(hits[:, :r].sum(axis=1), hits[:, r + 1 :].sum(axis=1))
    if sides.max() < max(2, width * 0.86):
        return "none"
    thick = np.where(spans > width * 1.65)[0]
    if len(thick) < 2:
        return "none"
    peaks = spans[thick]
    return "triangle" if peaks[-1] >= peaks[0] * 1.32 or len(thick) <= 3 else "oval"


def detect(image, lines):
    """Use the two sides of a stroke to reject steps in photographs and long glyphs."""
    rgb = np.asarray(image.convert("RGB"))
    h, w = rgb.shape[:2]
    scale = min(1, 1800 / max(w, h))
    if scale < 1:
        rgb = cv2.resize(
            rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA
        )
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    H, W = gray.shape
    blocked = np.zeros_like(gray)
    for row in lines:
        x, y, a, b = row["ocr_box_px"]
        if len(row["text"].strip()) == 1 and min(a, b) < min(H, W) * 0.035 / scale:
            continue
        cv2.rectangle(
            blocked,
            (round(x * scale), round(y * scale)),
            (round((x + a) * scale), round((y + b) * scale)),
            255,
            -1,
        )
    raw = cv2.createLineSegmentDetector().detect(gray)[0]
    found = []

    def xy(a, b):
        return [
            min(w - 1, max(0, round(float(a) / scale))),
            min(h - 1, max(0, round(float(b) / scale))),
        ]

    for seg in (
        []
        if raw is None
        else sorted(
            raw.reshape(-1, 4).tolist(),
            key=lambda s: -math.hypot(s[0] - s[2], s[1] - s[3]),
        )
    ):
        x, y, a, b = seg
        length = math.hypot(a - x, b - y)
        if length < max(32, min(W, H) * 0.065) or len(found) >= 36:
            break
        ux, uy = (a - x) / length, (b - y) / length
        along = np.linspace(length * 0.08, length * 0.92, 26)[:, None]
        across = np.arange(-10, 11)[None, :]
        xx = np.rint(x + along * ux - across * uy).astype(int)
        yy = np.rint(y + along * uy + across * ux).astype(int)
        if xx.min() < 0 or yy.min() < 0 or xx.max() >= W or yy.max() >= H:
            continue
        prof = gray[yy, xx].astype(float)
        bg = (prof[:, 0] + prof[:, -1]) * 0.5
        delta = prof - bg[:, None]
        mid = np.median(delta, axis=0)
        j = int(np.argmax(np.abs(mid[6:15]))) + 6
        sign = 1 if mid[j] > 0 else -1
        if abs(mid[j]) < 34 or np.mean(sign * delta[:, j] > 23) < 0.76:
            continue
        if np.mean(np.abs(prof[:, 0] - prof[:, -1]) < 44) < 0.62:
            continue
        band = mid * sign > abs(mid[j]) * 0.48
        lo = hi = j
        while lo > 0 and band[lo - 1]:
            lo -= 1
        while hi < 20 and band[hi + 1]:
            hi += 1
        width = hi - lo + 1
        if (
            width > 8
            or abs(lo - 10) > 2
            and abs(hi - 10) > 2
            or blocked[yy[:, j], xx[:, j]].mean() > 20
        ):
            continue
        off = (lo + hi) / 2 - 10
        x, y, a, b = x - off * uy, y + off * ux, a - off * uy, b + off * ux
        if abs(a - x) < 1.6:
            x = a = (x + a) / 2
        if abs(b - y) < 1.6:
            y = b = (y + b) / 2
        color = np.median(rgb[yy[:, j], xx[:, j]], axis=0).astype("uint8")
        x, y, start = _endpoint(rgb, gray, x, y, ux, uy, width, color, sign > 0)
        a, b, end = _endpoint(rgb, gray, a, b, -ux, -uy, width, color, sign > 0)
        p, q = xy(x, y), xy(a, b)
        if any(
            min(
                math.dist(p, g["points"][:2]) + math.dist(q, g["points"][2:]),
                math.dist(q, g["points"][:2]) + math.dist(p, g["points"][2:]),
            )
            < 18 / scale
            for g in found
        ):
            continue
        ends = [start, end]
        found.append(
            {
                "kind": "line",
                "points": p + q,
                "color": "#" + bytes(color).hex().upper(),
                "width_px": max(1, round(width / scale, 2)),
                "ends": ends,
            }
        )
    # Closed outlines and small discs have different evidence from long strokes.
    for contour in sorted(
        cv2.findContours(
            cv2.Canny(gray, 55, 146), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE
        )[0],
        key=cv2.contourArea,
        reverse=True,
    ):
        if len(found) >= 65:
            break
        x, y, a, b = cv2.boundingRect(contour)
        if min(a, b) < 7 or x < 2 or y < 2 or x + a + 2 >= W or y + b + 2 >= H:
            continue
        area = cv2.contourArea(contour)
        fill = area / (a * b)
        if a * b > 0.65 * W * H:
            continue
        outer = gray[y - 2 : y + b + 2, x - 2 : x + a + 2]
        rim = np.concatenate((outer[0], outer[-1], outer[:, 0], outer[:, -1]))
        if np.std(rim) > 27:
            continue
        center = (x + a // 2, y + b // 2)
        if 0.68 < fill < 0.87 and 0.78 < a / b < 1.28 and max(a, b) < min(W, H) * 0.05:
            if abs(float(gray[center[1], center[0]]) - float(np.median(rim))) < 42:
                continue
            if (
                blocked[center[1], center[0]]
                or np.std(
                    gray[y + b // 3 : y + 2 * b // 3, x + a // 3 : x + 2 * a // 3]
                )
                > 19
            ):
                continue
            kind = "dot"
            color = _tone(rgb, *center)
        elif fill > 0.94 and min(a, b) > min(W, H) * 0.065:
            border = gray[y : y + 4, x + a // 5 : x + 4 * a // 5]
            idx = int(np.argmax(abs(np.median(border, axis=1) - np.median(rim))))
            if abs(float(np.median(border[idx])) - float(np.median(rim))) < 35:
                continue
            if (
                abs(
                    float(np.median(gray[y + 6 : y + 9, x + a // 5 : x + 4 * a // 5]))
                    - float(np.median(rim))
                )
                > 24
            ):
                continue
            color = _tone(rgb, center[0], y + idx)
            kind = "frame"
        else:
            continue
        rect = xy(x, y) + [round(a / scale), round(b / scale)]
        if any(
            g.get("box") and max(abs(i - j) for i, j in zip(rect, g["box"])) < 6 / scale
            for g in found
        ):
            continue
        found.append(
            {
                "kind": kind,
                "box": rect,
                "color": color,
                "width_px": max(1, round(2 / scale)),
            }
        )
    # A rectangular frame also yields four long strokes. Offer it only once.
    edges = []
    for item in found:
        if item["kind"] == "frame":
            x, y, w, h = item["box"]
            corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            for a, b in zip(corners, corners[1:] + corners[:1]):
                edges.extend(((a, b), (b, a)))
    unique = []
    for g in found:
        if edges and g.get("ends") == ["none", "none"]:
            p = g["points"]
            if any(
                max(math.dist(a, p[:2]), math.dist(b, p[2:])) <= 6 / scale
                for a, b in edges
            ):
                continue
        unique.append(g)
    return [dict(g, id=f"guide{i:02d}") for i, g in enumerate(unique, 1)]


def materialize(page, change):
    pool = {g["id"]: g for g in page.get("object_plan", {}).get("guides", [])}
    selected = change.pop("use_guides", [])
    custom = change.pop("guides", [])
    if (
        not isinstance(selected, list)
        or not isinstance(custom, list)
        or any(not isinstance(k, str) or k not in pool for k in selected)
    ):
        raise ValueError("请按本页 guides 的编号核对引线与边框")
    used = {v["element"]["id"] for v in change.get("native", [])}
    width, height = page["size"]
    for g in [pool[k] for k in selected] + custom:
        name = safe_id(g["id"])
        if name in used:
            raise ValueError("图形编号重复 " + name)
        used.add(name)
        c = g["color"]
        px = float(g.get("width_px", 2))
        if not 0.25 <= px <= 40:
            raise ValueError("线宽超出范围")
        pt = px * 960 / width
        if g["kind"] == "line":
            x, y, u, v = g["points"]
            ends = g.get("ends", ["none", "none"])
            if (
                len(ends) != 2
                or not all(k in ENDS for k in ends)
                or any(
                    type(i) is not int or not 0 <= i < n
                    for i, n in zip((x, y, u, v), (width, height, width, height))
                )
                or (x, y) == (u, v)
            ):
                raise ValueError("请复核线端及坐标 " + name)
            e = {
                "type": "line",
                "id": name,
                "x1": x,
                "y1": y,
                "x2": u,
                "y2": v,
                "color": c,
                "line_width": pt,
                "ends": ends,
            }
        elif g["kind"] in ("dot", "frame"):
            x, y, w, h = box(g["box"], page["size"])
            g = dict(g, box=[x, y, w, h])
            e = {"type": "shape", "id": name, "x": x, "y": y, "w": w, "h": h}
            if g["kind"] == "dot":
                e.update(shape="ellipse", fill=c)
            else:
                e.update(shape="rect", line=c, line_width=pt)
        else:
            raise ValueError("未知线条或标记类型")
        change.setdefault("native", []).append({"element": e, "trace": g})


def lift(rgb, changes, protected):
    mask = np.zeros(rgb.shape[:2], np.uint8)
    for item in changes.get("native", []):
        g = item.get("trace")
        if not g:
            continue
        width = max(1, round(float(g.get("width_px", 2))))
        if g["kind"] == "line":
            x, y, u, v = g["points"]
            cv2.line(mask, (x, y), (u, v), 1, width + 2)
            for end, pt, other in zip(
                g.get("ends", []), [(x, y), (u, v)], [(u, v), (x, y)]
            ):
                if end == "oval":
                    cv2.circle(mask, pt, 2 * width + 2, 1, -1)
                elif end != "none":
                    d = np.subtract(other, pt) / math.dist(pt, other)
                    normal = np.array([-d[1], d[0]])
                    length = min(8 * width + 2, math.dist(pt, other) * 0.45)
                    base = pt + d * length
                    reach = min(length / 2, 4 * width + 1)
                    cv2.fillConvexPoly(
                        mask,
                        np.rint(
                            [pt - 3 * d, base + normal * reach, base - normal * reach]
                        ).astype(np.int32),
                        1,
                    )
        else:
            x, y, w, h = g["box"]
            if g["kind"] == "dot":
                cv2.ellipse(
                    mask,
                    (x + w // 2, y + h // 2),
                    (w // 2 + 1, h // 2 + 1),
                    0,
                    0,
                    360,
                    1,
                    -1,
                )
            else:
                cv2.rectangle(mask, (x, y), (x + w - 1, y + h - 1), 1, width + 2)
    if np.any((mask > 0) & protected):
        raise ValueError("引线或图框与保护区相交")
    return (cv2.inpaint(rgb, mask, 3, cv2.INPAINT_TELEA) if mask.any() else rgb), mask
