"""Map small raster rounding differences without changing the measured source."""

from __future__ import annotations


def aspect(size, reference):
    w, h = size
    W, H = reference
    if min(w, h, W, H) <= 0:
        return False
    if abs(w / h - W / H) <= 0.003:
        return True
    # Compare the short edge in pixels, not an absolute difference of ratios.
    # An actual 4:3 slide never qualifies as a rounded 16:9 slide.
    for a, b in ((16, 9), (9, 16), (4, 3), (3, 4), (16, 10), (10, 16), (1, 1), (W, H)):

        def error(x, y, a=a, b=b):
            return abs(y * a - x * b) / max(a, b)

        if error(w, h) <= min(2, 0.004 * min(w, h)) and error(W, H) <= min(
            2, 0.004 * min(W, H)
        ):
            return True
    return False


def place(size, canvas):
    w, h = size
    W, H = canvas
    k = min(W / w, H / h)
    # Fractions within the original presentation canvas. Keep all four edges.
    left = max(0, (W - k * w) / 2)
    top = max(0, (H - k * h) / 2)
    return (k, k), [left / W, top / H, min(1, k * w / W), min(1, k * h / H)]


def shift(elements, frame, canvas):
    x, y, _w, _h = frame
    if not x and not y:
        return
    for obj in elements:
        if obj.get("children"):
            shift(obj["children"], frame, canvas)
        for key in ("x", "x1", "x2", "y", "y1", "y2"):
            if key in obj:
                obj[key] += x * canvas[0] if key[0] == "x" else y * canvas[1]


def fit(image, size, meta):
    import numpy as np
    from pro_rebuild import resize

    rect = meta.get("placed_frame")
    if not rect or rect == [0, 0, 1, 1]:
        return resize(image, size)
    left, top, width, height = rect
    W, H = size
    w, h = min(W, round(width * W)), min(H, round(height * H))
    x = min(W - w, round(left * W))
    y = min(H - h, round(top * H))
    result = np.full((H, W, 3), 255, dtype="uint8")
    result[y : y + h, x : x + w] = resize(image, (w, h))
    return result


def aligned(row, meta):
    rect = meta.get("placed_frame")
    if not rect or rect == [0, 0, 1, 1]:
        return row
    left, top, width, height = rect
    W, H = meta["size"]
    x, y, w, h = row["ink_box"]
    return dict(
        row, ink_box=[x * width + W * left, y * height + H * top, w * width, h * height]
    )
