"""Separate ink islands from ruled paper without treating a connected panorama as pieces."""

import cv2
import numpy as np


def disk(radius):
    return cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1)
    )


def runs(flags):
    q = np.flatnonzero(np.diff(np.r_[False, flags, False]))
    return [(int(a), int(b)) for a, b in zip(q[::2], q[1::2])]


def painted(a, lines):
    h, w = a.shape[:2]
    if min(h, w) < 300 or h * w > 10000000:
        return
    sample = a[::5, ::5].astype("int16")
    if (
        (sample[:, :, 0] - sample[:, :, 1] > 65) & (sample[:, :, 1] < 98)
    ).mean() < 0.007:
        return
    r, g, b = np.moveaxis(a.astype(np.int16), 2, 0)
    light = (r > 210) & (g > 181) & (b > 142) & (r - b < 76)
    if light.mean() < 0.25:
        return
    warm = (r - g > 65) & (r > 110) & (g < 96)
    row = warm.mean(axis=1)
    k = min(w, h)
    edge = round(k * 0.035)
    if not (row[:edge].max() > 0.38 and row[-edge:].max() > 0.38):
        return
    band = np.zeros(h, bool)
    for start, stop in runs(row > 0.49):
        if stop - start > 0.12 * h:
            band[start:stop] = True
    trim = np.ones_like(warm)
    cut = np.flatnonzero(row > 0.38)
    pad = max(2, round(k * 0.004))
    # Protect connected red corner work and the continuous edge rules, not the object beside them.
    red = (warm & ~band[:, None] & (r - g > 94) & (r - b > 83)).astype("uint8")
    frame = np.zeros_like(red)
    for corner in (frame, frame[::-1]):
        for strip in (corner, corner[:, ::-1]):
            strip[: round(k * 0.19), : round(k * 0.19)] = 1
    marks = red & frame
    n, ids, stats, _ = cv2.connectedComponentsWithStats(marks)
    part = np.zeros(n, bool)
    for i, (x, y, u, v, p) in enumerate(stats[1:].tolist(), 1):
        dx, dy = min(x, w - x - u), min(y, h - y - v)
        if (
            min(dx, dy) < edge
            and max(dx, dy) < edge
            or min(dx, dy) < edge * 0.48
            and (max(dx, dy) < 0.07 * k or max(u, v) > 2 * min(u, v))
        ) and p > 0.00008 * w * h:
            part[i] = True
    linear = cv2.morphologyEx(
        red, cv2.MORPH_OPEN, np.ones((round(0.075 * k), 1), np.uint8)
    )
    linear[:, edge:-edge] = 0
    for y in cut[~band[cut]]:
        if y < edge or y >= h - edge:
            linear[y] = red[y]
    guides = cv2.dilate(
        (part[ids] | (linear > 0)).astype("uint8"), disk(max(2, round(0.0023 * k)))
    )
    trim[guides > 0] = False
    for block in (trim, trim[::-1]):
        for side in (block, block[:, ::-1]):
            c = round(k * 0.036)
            side[: 2 * c, :c] = False
            side[:c, : 2 * c] = False
    for item in lines:
        x, y, u, v = item["ocr_box_px"]
        trim[max(0, y - pad) : y + v + pad, max(0, x - pad) : x + u + pad] = False
    paper = np.median(a[light][::7], axis=0).astype("uint8")
    field = np.full_like(a, paper)
    if band.any():
        paint = np.median(a[band[:, None] & warm][::6], axis=0).astype("uint8")
        field[band] = paint
    diff = cv2.absdiff(field, a).max(axis=2)
    for y, t in runs(band):
        # Avoid obvious seams at the boundary of the banner
        for split in (y, t):
            m = diff[split - pad : split + pad]
            if len(m) == 2 * pad:
                m[:] = np.minimum(m, np.minimum(diff[split - pad], diff[split + pad]))
    threshold = np.where(band[:, None], 34, 49)
    active = ((diff > threshold) & trim).astype("uint8")
    labels = cv2.connectedComponentsWithStats(active)
    accepted = labels[2][:, 4] >= max(6, k * k * 0.000014)
    accepted[0] = False
    active = accepted[labels[1]].astype("uint8")
    # Suppress isolated straight page ornaments.
    for x, y, u, v, n in labels[2][1:].tolist():
        if min(u, v) < 0.01 * k and max(u, v) > 0.14 * k and max(u, v) > 12 * min(u, v):
            active[y : y + v, x : x + u] = 0
    return field, diff, trim, active, band


def divide(mask):
    # On the two sides of a banner, islands may touch only *after* closing.
    # Split only with two substantial, staggered, spatially separate originals.
    h, w = mask.shape
    _, lab, stats, centers = cv2.connectedComponentsWithStats(mask)
    ids = sorted(range(1, len(stats)), key=lambda i: -int(stats[i, 4]))
    if len(ids) < 2:
        return [mask]
    l, r = sorted(ids[:2], key=lambda i: centers[i, 0])
    x, y, u, v, p = map(int, stats[l])
    a, b, j, k, q = map(int, stats[r])
    if (
        min(p, q) < 0.016 * mask.size
        or min(u, j) < 0.13 * w
        or min(v, k) < 0.16 * h
        or centers[r, 0] - centers[l, 0] < 0.38 * w
        or abs(b - y) < 0.09 * h
        or x + u > a + 0.04 * w
    ):
        return [mask]
    sides = np.zeros(len(stats), np.uint8)
    sides[l], sides[r] = 1, 2
    mid = (centers[l, 0] + centers[r, 0]) / 2
    for i in ids[2:]:
        cx, _cy = centers[i]
        sides[i] = 1 if cx < mid else 2
    return [(sides[lab] == i).astype("uint8") for i in (1, 2)]


def groups(a, lines):
    z = painted(a, lines)
    if z is None:
        return
    field, diff, trim, active, band = z
    h, w = active.shape
    k = min(w, h)
    ink = cv2.dilate(active, disk(round(0.017 * k)))
    _n, lab, stats, _ = cv2.connectedComponentsWithStats(ink)
    items = []
    for i, (x, y, u, v, p) in enumerate(stats[1:].tolist(), 1):
        if (
            p < 0.022 * w * h
            or u * v > 0.76 * w * h
            or min(u, v) < 0.13 * k
            or p < 0.18 * u * v
        ):
            continue
        mask = (active & (lab == i)).astype("uint8")
        if not mask.any():
            continue
        items.extend(divide(mask) if band.any() and u >= 0.81 * w else [mask])
    if not 2 <= len(items) <= 8:
        return
    # Dilate using distances to the actual ink so neighbours share no selected pixels.
    owners = np.zeros((h, w), np.uint8)
    nearest = np.full((h, w), np.inf, dtype=np.float32)
    for i, mask in enumerate(items, 1):
        distance = cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5)
        here = distance < nearest
        owners[here] = i
        nearest[here] = distance[here]
    result = []
    for i, ink in enumerate(items, 1):
        radius = max(3, round(0.013 * k))
        connected = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, disk(radius))
        contours, _ = cv2.findContours(
            connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        filled = np.zeros_like(active)
        cv2.drawContours(
            filled,
            [c for c in contours if cv2.contourArea(c) > 0.000028 * w * h],
            -1,
            1,
            -1,
        )
        coverage = cv2.dilate(filled, disk(max(2, round(0.009 * k))))
        coverage[band] &= diff[band] > 26
        for start, end in runs(band):
            for seam in (start, end):
                radius = max(2, round(k * 0.005))
                edge = coverage[seam - radius : seam + radius]
                if len(edge) == radius * 2 and seam + radius < h:
                    thick = cv2.dilate(
                        coverage[seam - radius : seam + radius + 1],
                        np.ones((1, 7), np.uint8),
                    )
                    column = thick[0] & thick[-1]
                    edge[:] = column[None, :]
        coverage[~trim | (owners != i)] = 0
        x, y, u, v = cv2.boundingRect(coverage)
        if min(u, v) < 0.115 * k or coverage.sum() < 0.002 * w * h:
            continue
        box = [x, y, u, v]
        result.append(
            (
                {
                    "id": f"wash{i:02}",
                    "kind": "illustration",
                    "mode": "wash",
                    "box": box,
                    "area": round(u * v / (w * h), 4),
                    "ocr_overlap": 0,
                    "exclude_text": [l["ocr_box_px"] for l in lines],
                },
                coverage,
            )
        )
    if len(result) >= 2:
        return field, band, result


def underpaint(a, field, band, items):
    from skill_letterfit import paper_grain

    holes = np.zeros(a.shape[:2], np.uint8)
    for _, m in items:
        holes |= m
    paper = (holes > 0) & ~band[:, None]
    h, w = holes.shape
    diff = cv2.absdiff(a, field).max(axis=2)
    ground = field.copy()
    # Measure broad paper variations only on exposed paper. Restore the fine grain separately.
    for area, level in [(~band, 31), (band, 22)]:
        if not area.any():
            continue
        good = (area[:, None] & (holes == 0) & (diff < level)).astype("float32")
        if good.sum() < 64:
            continue
        footprint = (max(12, w // 18), max(9, h // 18))
        support = cv2.resize(good, footprint, interpolation=cv2.INTER_AREA)
        signal = cv2.resize(
            a * good[..., None], footprint, interpolation=cv2.INTER_AREA
        )
        values = np.clip(signal / np.maximum(1e-4, support[..., None]), 0, 255).astype(
            "uint8"
        )
        coarse = cv2.inpaint(
            values, (support < 0.34).astype(np.uint8), 4, cv2.INPAINT_NS
        )
        enlarged = cv2.resize(cv2.GaussianBlur(coarse, (5, 5), 1), (w, h))
        ground[area] = enlarged[area]
    if paper.any():
        ground = paper_grain(a, holes, paper, ground, measured=True)
    # Continue a measured edge rule only when visible along the same track above and below a lifted object.
    red = (
        (a[:, :, 0].astype(np.int16) - a[:, :, 1] > 85)
        & (a[:, :, 1] < 92)
        & ~band[:, None]
    )
    rows = np.arange(h)
    core = (rows > h * 0.17) & (rows < h * 0.83) & ~band
    if core.sum() > 0.25 * h:
        span = round(0.025 * w)
        for x in [*range(span), *range(w - span, w)]:
            valid = core & (holes[:, x] == 0)
            signal = red[:, x] & valid
            if signal.sum() < h * 0.17 or signal.sum() < 0.88 * valid.sum():
                continue
            for start, stop in runs(holes[:, x] > 0):
                before = signal[max(0, start - 50) : start]
                after = signal[stop : stop + 50]
                if min(before.sum(), after.sum()) >= 15 and not band[start:stop].any():
                    ground[start:stop, x] = np.median(a[signal, x], axis=0)
    return ground


def lift(a, base, box, mask):
    x, y, w, h = box
    roi = np.s_[y : y + h, x : x + w]
    crop = a[roi].astype(np.int16)
    ground = base[roi]
    delta = crop - ground
    contrast = np.abs(delta).max(axis=2)
    # Recover light wash and disconnected fine strokes without an opaque rectangle of paper.
    alpha = np.clip((contrast.astype(np.float32) - 9) / 36, 0, 1)
    inside = cv2.morphologyEx(
        (contrast > 35).astype(np.uint8), cv2.MORPH_CLOSE, disk(3)
    )
    contours, _ = cv2.findContours(inside, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(inside, contours, -1, 1, -1)
    alpha[inside != 0] = 1
    alpha[mask[roi] == 0] = 0
    fg = np.clip(ground + delta / np.maximum(0.04, alpha[:, :, None]), 0, 255)
    fg[alpha == 0] = 0
    return roi, np.rint(np.dstack([fg, alpha * 255])).astype("uint8"), mask[roi]


def candidates(image, lines):
    if min(image.size) < 300 or image.width * image.height > 10000000:
        return []
    data = groups(np.asarray(image.convert("RGB")), lines)
    if not data:
        return []
    return [r for r, m in data[2]]


def select(a, changes):
    selected = [r for r in changes.get("pictures", []) if r.get("mode") == "wash"]
    if not selected:
        return separated(a, changes)
    exclusions = selected[0].get("exclude_text", [])
    if any(r.get("exclude_text", []) != exclusions for r in selected):
        raise ValueError("请按同一页扫描结果选择插图")
    data = groups(a, [{"ocr_box_px": b} for b in exclusions])
    if not data:
        raise ValueError("插图与本页测量不符，请重新扫描。")
    field, band, items = data
    matches = {r["id"]: (r, m) for r, m in items}
    ground = underpaint(a, field, band, items)
    assets = {}
    for item in selected:
        key = item["id"]
        if (
            key not in matches
            or list(item["box"]) != matches[key][0]["box"]
            or key in assets
        ):
            raise ValueError(key + " 与本页插图位置不符，请重新核准 use_regions。")
        assets[key] = lift(a, ground, item["box"], matches[key][1])
    return assets, ground


def restore(background, photos, assets, ground, blocked):
    remaining = photos.copy()
    for key, (roi, rgba, mask) in assets.items():
        selected = mask > 0
        if np.any(blocked[roi][selected]):
            raise ValueError(key + " 与文字或线条相交，请核对图件边界。")
        background[roi][selected] = ground[roi][selected]
        remaining[roi][selected] = 0
    return remaining


def separated(a, changes):
    from pro_layer import object_pixels

    shapes = [
        r
        for r in changes.get("pictures", [])
        if r.get("mode") == "polygon" and r.get("paper") and "flush_edges" in r
    ]
    if not shapes:
        return {}, None
    base = a.copy()
    assets = {}
    for r in shapes:
        key = r["id"]
        if key in assets:
            raise ValueError("图件编号重复 " + key)
        roi, rgba, hole = object_pixels(a, r)
        target = np.zeros(a.shape[:2], np.uint8)
        target[roi] = hole
        tone = np.frombuffer(bytes.fromhex(r["paper"].lstrip("#")), dtype=np.uint8)
        field = np.full_like(a, tone)
        repaired = underpaint(a, field, np.zeros(a.shape[0], bool), [(r, target)])
        base[roi][hole != 0] = repaired[roi][hole != 0]
        if not r["flush_edges"] and r.get("pad", 1) > 2:
            # Carry the measured soft shadow, ignoring normal fluctuations in the paper.
            distance = cv2.distanceTransform(
                (rgba[:, :, 3] == 0).astype(np.uint8), cv2.DIST_L2, 5
            )
            shade = cv2.GaussianBlur(
                cv2.cvtColor(base[roi], cv2.COLOR_RGB2GRAY).astype("float32")
                - cv2.cvtColor(a[roi], cv2.COLOR_RGB2GRAY),
                (5, 5),
                1,
            )
            strength = np.clip((shade - 9) * 1.75, 0, 120) * np.clip(
                1.2 - distance / r["pad"], 0, 1
            )
            active = (hole != 0) & (rgba[:, :, 3] == 0) & (strength > 2)
            rgba[active, :3] = 0
            rgba[active, 3] = np.rint(strength[active]).astype("uint8")
        assets[key] = (roi, rgba, hole)
    return assets, base


def contour(arr, candidate, lines=()):
    # Measure the bare margin on every non-bleeding edge. Cut only a dominant, nearly closed silhouette.
    x, y, w, h = candidate["box"]
    H, W = arr.shape[:2]
    side = candidate.get("kind") == "art"
    if (
        candidate["mode"] != "photo"
        or w * h > 4800000
        or candidate["ocr_overlap"] > (0.034 if side else 0)
        or min(w, h) < 56
        or (
            not side
            and (
                not 0.003 < candidate["area"] < 0.027
                or not 0.64 < w / h < 1.65
                or min(x, y, W - x - w, H - y - h) < 8
            )
        )
    ):
        return
    pad = 0 if side else max(4, round(0.06 * min(w, h)))
    a, b = max(0, x - pad), max(0, y - pad)
    patch = arr[b : y + h + pad, a : x + w + pad, :3]
    u, v = patch.shape[1], patch.shape[0]
    margins = [
        z.reshape(-1, 3)
        for z, on in (
            (patch[:4], b > 0),
            (patch[-4:], b + v < H),
            (patch[:, :4], a > 0),
            (patch[:, -4:], a + u < W),
        )
        if on
    ]
    if not margins:
        return
    edge = np.concatenate(margins)
    tone = np.median(edge, axis=0).astype("uint8")
    dev = np.max(np.abs(edge.astype(np.int16) - tone), axis=1)
    noise = np.percentile(dev, 86)
    if noise > (13 if side else 22):
        return
    difference = np.max(np.abs(patch.astype(np.int16) - tone), axis=2)
    mask = (difference > max(10 if side else 35, noise * 2.6)).astype(np.uint8)
    radius = max(2, round(0.008 * min(w, h)))
    joint = cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1)),
    )
    contours = sorted(
        cv2.findContours(joint, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0],
        key=cv2.contourArea,
        reverse=True,
    )
    if not contours:
        return
    main = contours[0]
    filled = cv2.contourArea(main)
    if (
        filled < w * h * (0.8 if side else 0.20)
        or sum(cv2.contourArea(k) for k in contours[1:]) > filled * 0.05
    ):
        return
    if side:
        rows = np.flatnonzero(mask.mean(axis=1) > 0.53)
        cols = np.flatnonzero(mask.mean(axis=0) > 0.53)
        if len(rows) < 0.8 * h or len(cols) < 0.8 * w:
            return
        xs, xe = int(cols[0]), int(cols[-1]) + 1
        ys, ye = int(rows[0]), int(rows[-1]) + 1
        small = mask[ys:ye, xs:xe]
        small = cv2.morphologyEx(small, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        small = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        variants = cv2.findContours(small, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[
            0
        ]
        if not variants:
            return
        main = max(variants, key=cv2.contourArea)
        if cv2.contourArea(main) < 0.92 * small.size:
            return
        if cv2.contourArea(main) > 0.9995 * (small.shape[1] - 1) * (small.shape[0] - 1):
            main = np.array(
                [
                    [[0, 0]],
                    [[0, ye - ys - 1]],
                    [[xe - xs - 1, ye - ys - 1]],
                    [[xe - xs - 1, 0]],
                ],
                np.int32,
            )
        main = main + np.array([xs, ys], np.int32)
    else:
        if filled > w * h * 0.83 or max(dev) < 10:
            return
        main = cv2.approxPolyDP(main, 1, True)
    x0, y0, n, m = cv2.boundingRect(main)
    if (
        n < w * 0.84
        or m < h * 0.84
        or not side
        and (a + x0 < x or b + y0 < y or a + x0 + n > x + w or b + y0 + m > y + h)
    ):
        return
    points = (cv2.approxPolyDP(main, 0.95, True)[:, 0] - np.array([x0, y0])).tolist()
    if not 3 <= len(points) <= 180:
        return
    pad = 1 if side else min(16, max(4, round(0.095 * min(n, m))))
    if side:
        # Include the antialiased perimeter in the repair, keeping its outside pixels transparent.
        left, top = min(x0, 1), min(y0, 1)
        right, bottom = min(u - x0 - n, 1), min(v - y0 - m, 1)
        points = [[p + left, q + top] for p, q in points]
        x0 -= left
        y0 -= top
        n += left + right
        m += top + bottom
    else:
        from skill_regions import overlap

        grow = [a + x0 - pad, b + y0 - pad, n + 2 * pad, m + 2 * pad]
        if (
            min(grow[:2]) < 0
            or grow[0] + grow[2] > W
            or grow[1] + grow[3] > H
            or any(overlap(grow, r["ocr_box_px"]) for r in lines)
        ):
            return
        points = [[p + pad, q + pad] for p, q in points]
        x0 -= pad
        y0 -= pad
        n, m = n + pad * 2, m + pad * 2
    candidate.update(
        box=[a + x0, b + y0, n, m],
        points=points,
        mode="polygon",
        flush_edges=side,
        paper="#" + bytes(tone).hex(),
        pad=pad,
        area=round(n * m / (W * H), 4),
    )
