"""Locate flat slide panels. Only measured and reviewed crops become page references."""

from __future__ import annotations

from pathlib import Path

from pro_common import fresh, sha, write


def open_page(path):
    from PIL import Image, ImageOps

    with Image.open(path) as raw:
        if (
            raw.format not in {"PNG", "JPEG", "WEBP"}
            or getattr(raw, "n_frames", 1) != 1
        ):
            raise ValueError("参考图须为单张 PNG、JPEG 或 WEBP")
        return ImageOps.exif_transpose(raw).convert("RGB")


def panels(image):
    """Strong, nearly rectangular outer contours. Refine each side past soft shadows."""
    import cv2
    import numpy as np

    im = image.copy()
    im.thumbnail((2160, 3800))
    rgb = np.asarray(im)
    h, w = rgb.shape[:2]
    grid = rgb.astype(np.int16)
    candidates = []
    for low, high in ((40, 95), (12, 30), (65, 150)):
        edge = cv2.Canny(rgb, low, high)
        edge = cv2.morphologyEx(edge, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        for c in cv2.findContours(edge, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, dx, dy = cv2.boundingRect(c)
            fill = cv2.contourArea(c) / (dx * dy)
            if (
                dx >= max(104, w * 0.16)
                and dy >= 60
                and fill >= 0.87
                and 1.53 <= dx / dy <= 1.99
            ):
                candidates.append((fill, x, y, x + dx, y + dy))

    def border(data, first, last, near, radius, direction):
        lo, hi = max(1, near - radius), min(len(data), near + radius + 1)
        if direction > 0:
            lo = max(lo, near - 3)
        else:
            hi = min(hi, near + 4)
        if lo >= hi:
            return near
        trim = (last - first) // 9
        points = data[lo - 1 : hi, first + trim : last - trim]
        delta = np.abs(np.diff(points, axis=0)).max(axis=2)
        strength = np.median(delta, axis=1) + np.minimum(delta, 52).mean(axis=1)
        peaks = np.nonzero(strength >= max(18, min(60, 0.45 * strength.max())))[0]
        if not len(peaks):
            return near
        idx = min(peaks, key=lambda i: abs(lo + i - near))
        first = max(0, idx - 2)
        return lo + first + int(np.argmax(strength[first : idx + 3]))

    found = []
    for _, l, t, r, b in sorted(candidates, reverse=True):
        if any(
            max(0, min(r, x2) - max(l, x1)) * max(0, min(b, y2) - max(t, y1))
            > 0.45 * min((r - l) * (b - t), (x2 - x1) * (y2 - y1))
            for x1, y1, x2, y2 in found
        ):
            continue
        reach = max(4, min(38, round((b - t) * 0.10)))
        left, right = (
            border(grid.transpose(1, 0, 2), t, b, x, reach, d)
            for x, d in ((l, 1), (r, -1))
        )
        top, bottom = (border(grid, l, r, y, reach, d) for y, d in ((t, 1), (b, -1)))
        if not 1.54 <= (right - left) / (bottom - top) <= 1.97:
            continue
        if direction_height := next(
            (
                q[3] - q[1]
                for q in found
                if abs((q[2] - q[0]) - (right - left)) <= 3
                and abs(q[1] - bottom) < 3
                and 4 < bottom - top - (q[3] - q[1]) < 0.04 * (bottom - top)
            ),
            0,
        ):
            bottom = top + direction_height
        found.append((left, top, right, bottom))
    if len(found) < 2 and 1.45 <= w / h <= 2.15:
        return [(0, 0, image.width, image.height)]
    # Order by rows, allowing a few pixels of scan skew within a row.
    ordered = []
    while found:
        first = min(p[1] for p in found)
        row = sorted(p for p in found if p[1] - first <= 0.11 * (p[3] - p[1]))
        for x1, y1, x2, y2 in row:
            found.remove((x1, y1, x2, y2))
            ordered.append(
                (
                    round(x1 * image.width / w),
                    round(y1 * image.height / h),
                    round(x2 * image.width / w),
                    round(y2 * image.height / h),
                )
            )
    return ordered


def map_image(a):
    source = Path(a.source).resolve()
    out = fresh(a.out)
    stamp = sha(source)
    im = open_page(source)
    boxes = panels(im)
    if not boxes:
        raise ValueError(
            "没找到完整的横版小页。看原图按实际边界填写 crop，不能把整张海报当单页。"
        )
    if sha(source) != stamp:
        raise ValueError("参考原图已改变，请重新量取。")
    out.mkdir()
    items = []
    for i, (l, t, r, b) in enumerate(boxes, 1):
        crop = [
            round(v, 8)
            for v in (
                l / im.width,
                t / im.height,
                (r - l) / im.width,
                (b - t) / im.height,
            )
        ]
        filename = f"{i:02}.png"
        panel = im.crop((l, t, r, b))
        panel.info.clear()
        panel.save(out / filename)
        items.append(
            {
                "index": i,
                "file": filename,
                "bounds": [l, t, r, b],
                "frame": {"crop": crop, "source_sha256": stamp},
            }
        )
    info = {
        "size": list(im.size),
        "panels": items,
        "image_calls": 0,
        "can_deliver": False,
        "next": "看各张原图裁片，按用途把 frame 填到 style.reference_pages 对应页。"
        "补 layout 描述标题方向、主图、留白和图文分区，人物主体标 person 为 subject，真实人物照片标 photo。"
        "检测到的是候选范围，核对边缘与页型后再用。",
    }
    write(out / "map.json", info)
    return dict(info, ok=True, folder=str(out))
