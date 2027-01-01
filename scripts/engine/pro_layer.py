"""Mask lettering and lifted assets selectively. Never substitute a newly designed slide."""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image
from pro_common import box, child, region, safe_id


def disk(n):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * n + 1, 2 * n + 1))


def locate(rgb, rect, polarity=None, foreground=None, tight=False):
    """Find glyph bodies, retaining dots, punctuation and antialiased strokes in the repair."""
    size = (rgb.shape[1], rgb.shape[0])
    x, y, w, h = box(rect, size)
    if w < 3 or h < 3:
        raise ValueError(f"文字区域太小 {rect}")
    roi = region(rect, size, 0 if tight else min(12, max(2, round(h * 0.08))))
    crop = rgb[roi]
    cx = x - roi[1].start
    cy = y - roi[0].start
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    inner = gray[cy : cy + h, cx : cx + w]
    edge = np.concatenate(
        [gray[:2].ravel(), gray[-2:].ravel(), gray[:, :2].ravel(), gray[:, -2:].ravel()]
    )
    low, high = np.percentile(inner, (2, 98))
    bg = float(np.median(edge))
    light = bool(high - bg >= bg - low)
    if polarity in {"light", "dark"}:
        light = polarity == "light"
    if foreground is not None:
        color = np.array(list(bytes.fromhex(foreground.lstrip("#"))), dtype=np.float32)
        if color.shape != (3,):
            raise ValueError("文字遮罩颜色需要 #RRGGBB")
        delta = np.max(np.abs(crop.astype("float32") - color), axis=2)
        candidate = (delta < 58).astype("uint8")
        color_pixels = delta < 26
    else:
        levels = gray if light else 255 - gray
        target = levels[cy : cy + h, cx : cx + w]
        ink = float(np.percentile(target, 98.5))
        ground = bg if light else 255 - bg
        if ink - ground < 22:
            raise ValueError("字和背景反差太小，请核对框或指定墨色")
        thresh = max(
            ground + (ink - ground) * 0.38,
            min(
                ground + (ink - ground) * 0.69,
                cv2.threshold(target, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0],
            ),
        )
        candidate = (levels > thresh).astype("uint8")
        color_pixels = levels >= ground + (ink - ground) * 0.86
    count, labels, stats, centers = cv2.connectedComponentsWithStats(candidate, 8)
    keep = np.zeros(count, dtype=bool)
    for j in range(1, count):
        u, v, a, b, n = stats[j]
        mx, my = centers[j]
        if n < max(2, h * h * 0.00006) or not (
            cx - 1 <= mx < cx + w + 1 and cy - 1 <= my < cy + h + 1
        ):
            continue
        if not tight and (
            (v == 0 or v + b == crop.shape[0]) and b < h * 0.25 or b > h * 1.12
        ):
            continue
        if a > w * 0.9 and b <= max(2, h * 0.065) and abs(my - (cy + h / 2)) > h * 0.24:
            continue
        keep[j] = True
    glyph = keep[labels]
    if glyph.sum() < max(4, w * h * 0.003) or glyph.mean() > 0.88:
        raise ValueError("没有分出可靠字形，请查看原图")
    ink = crop[glyph & color_pixels]
    if len(ink) < 4:
        ink = crop[glyph]
    color = np.median(ink, axis=0).astype("uint8")
    u, v, a, b = cv2.boundingRect(glyph.astype("uint8"))
    bounds = [u + roi[1].start, v + roi[0].start, a, b]
    return roi, glyph, bounds, "#" + bytes(color).hex().upper(), light


def lettering_surface(pixels, holes, target):
    """Keep a nearby label or rule out of the coarse interpolation of uniform text backgrounds."""
    edge = (cv2.dilate(target.astype("uint8"), disk(2)) != 0) & (holes == 0)
    ring = pixels[edge]
    if len(ring) < 24:
        return pixels
    center = np.median(ring, axis=0).astype("int16")
    spread = np.percentile(np.abs(ring - center).max(axis=1), 90)
    if spread > 26:
        # The last character of a brush label can touch paper beyond the
        # tapered edge. Prevent a few very bright samples tinting the whole
        # hole, retaining the original interpolation on multicolored photos.
        radius = np.abs(ring - center).max(axis=1)
        shoulder, peak = np.percentile(radius, [80, 98])
        if (
            spread > 42
            or shoulder > 24
            or peak < 60
            or len(ring) < 80
            or np.ptp(center) < 38
            or center.mean() > 135
        ):
            return pixels
        spread = min(18, shoulder)
    # A gradient within the small range is useful. Exclude only strong outliers
    # from the interpolation input. The pixels outside the mask are never replaced.
    far = np.abs(pixels.astype("int16") - center).max(axis=2) > max(16, spread * 1.8)
    if not np.any(far & (holes == 0)):
        return pixels
    surface = pixels.copy()
    surface[far] = center
    return surface


def complete_patch(image, mask, *, lettering=False):
    """Blend harmonic infill for wider holes and edge-aware infill for fine lines."""
    if not mask.any():
        return image.copy()
    mask = mask.astype("uint8")
    src = image.copy()
    count, labs, stats, _ = cv2.connectedComponentsWithStats(
        cv2.dilate(mask, disk(3)), 8
    )
    if count < 2 or mask.mean() > 0.85:
        raise ValueError("待清除区过大，需对齐的干净底图")
    for i in range(1, count):
        x, y, w, h, _ = stats[i].tolist()
        pad = max(8, min(90, round(min(w, h) * 0.7)))
        roi = region([x, y, w, h], (image.shape[1], image.shape[0]), pad)
        target = (labs[roi] == i) & (mask[roi] > 0)
        if not target.any():
            continue
        pixels = image[roi]
        all_holes = mask[roi]
        if all_holes.all():
            raise ValueError("遮挡区缺少可供补底的边缘")
        distance = cv2.distanceTransform(all_holes, cv2.DIST_L2, 5)
        if distance.max() <= 5:
            patch = cv2.inpaint(pixels, all_holes, 3, cv2.INPAINT_NS)
        else:
            surface = (
                lettering_surface(pixels, all_holes, target) if lettering else pixels
            )
            patch = harmonic(surface, all_holes)
            if lettering and distance.max() >= 8:
                from skill_letterfit import paper_grain

                patch = paper_grain(pixels, all_holes, target, patch)
        src[roi][target] = patch[target]
    return src


def harmonic(pixels, holes):
    weight = (holes == 0).astype(np.float32)
    total = pixels.astype(np.float32) * weight[..., None]
    levels = []
    while min(weight.shape) > 4:
        levels.append((total, weight))
        total = cv2.pyrDown(total)
        weight = cv2.pyrDown(weight)
    fill = total / np.maximum(0.0001, weight[..., None])
    fill[weight < 0.001] = np.sum(total, axis=(0, 1)) / max(0.001, weight.sum())
    for val, mask in reversed(levels):
        fill = cv2.resize(
            fill, (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_LINEAR
        )
        a = mask[..., None]
        for _ in range(5):
            fill = val + (1 - a) * cv2.GaussianBlur(fill, (5, 5), 1.1)
    return np.clip(np.rint(fill), 0, 255).astype("uint8")


def match_plate(source, plate, edit_mask, protected):
    if source.shape != plate.shape:
        raise ValueError("底图与原图尺寸不同，不能直接套用")
    diff = cv2.absdiff(source, plate).max(axis=2)
    outside = edit_mask == 0
    if (protected & (diff > 16)).any():
        raise ValueError("去字图误删或修改了受保护的画面")
    changed = outside & (diff > 25)
    n, _, stats, _ = cv2.connectedComponentsWithStats(changed.astype("uint8"))
    max_region = int(np.max(stats[1:, 4])) if n > 1 else 0
    if (
        changed.sum() > max(24, source.shape[0] * source.shape[1] * 0.001)
        or max_region >= 25
    ):
        raise ValueError(
            f"底图发生偏移或误删，目标区域外有 {int(changed.sum())} 个明显变动像素"
        )
    return {
        "compared": int(outside.sum()),
        "unexpected": int(changed.sum()),
        "largest": max_region,
    }


def assign_strokes(roi, ink, line, lines):
    """An oversized value box may enclose the first glyph of the smaller unit."""
    x, y, w, h = line["ocr_box_px"]
    if line.get("tight"):
        return ink
    neighbors = []
    for other in lines:
        if other["id"] == line["id"]:
            continue
        l, t, u, v = other["ocr_box_px"]
        if not (l < x + w and x < l + u and t < y + h and y < t + v):
            continue
        if min(h, v) / max(h, v) > 0.80 and min(w, u) / max(w, u) > 0.8:
            continue
        neighbors.append((l, t, u, v))
    if not neighbors:
        return ink
    count, labels, stats, centers = cv2.connectedComponentsWithStats(
        ink.astype("uint8")
    )
    active = np.ones(count, bool)
    active[0] = False
    for j in range(1, count):
        mx, my = centers[j]
        mx += roi[1].start
        my += roi[0].start
        own = max(abs(mx - x - w / 2) / w, abs(my - y - h / 2) / h)
        for l, t, u, v in neighbors:
            other = max(abs(mx - l - u / 2) / u, abs(my - t - v / 2) / v)
            if (
                other < 0.5
                and (v < h * 0.80 or other + 0.1 < own)
                and stats[j, 3] <= v * 1.15
            ):
                active[j] = False
                break
    return active[labels]


def text_masks(rgb, lines, protected):
    size = (rgb.shape[1], rgb.shape[0])
    all_masks = np.zeros(rgb.shape[:2], np.uint8)
    glyphs = np.zeros_like(all_masks)
    metrics = []
    for line in lines:
        try:
            roi, ink, xywh, color, light = locate(
                rgb,
                line["ocr_box_px"],
                line.get("polarity"),
                line.get("ink"),
                line.get("tight", False),
            )
        except ValueError as exc:
            raise ValueError(f"{line['id']} {line['text']} · {exc}") from exc
        from skill_letterfit import column_ink

        roi, ink = column_ink(rgb, roi, ink, line, protected)
        ink = assign_strokes(roi, ink, line, lines)
        if line.get("brush") == "font":
            from skill_brush import hairlines

            ink = hairlines(rgb[roi], ink, light, protected[roi])
        elif light:
            from skill_letterfit import clean_label

            ink = clean_label(ink, line)
        from skill_letterfit import latin_ink

        ink = latin_ink(rgb[roi], ink, line, color)
        if not ink.any():
            raise ValueError(
                f"{line['id']} 的字形都落在相邻识别框中，请合并或缩小重叠框"
            )
        left, top, w, h = cv2.boundingRect(ink.astype("uint8"))
        xywh = [roi[1].start + left, roi[0].start + top, w, h]
        glyph = ink.astype("uint8")
        if np.any(protected[roi] & ink):
            raise ValueError(f"{line['id']} 与受保护对象相交，请缩小文字框")
        if (glyphs[roi] & glyph).sum() > ink.sum() * 0.18:
            raise ValueError(f"{line['id']} 重复覆盖同一字形，请合并识别框")
        glyphs[roi] |= glyph
        # On smooth, dark backgrounds loss of the soft shadow is visible when a large value moves.
        # Keep narrow masks on small text, busy artwork and light paper.
        rim = cv2.cvtColor(rgb[roi], cv2.COLOR_RGB2GRAY)[~ink]
        soft = bool(
            light
            and rim.size
            and (
                h >= 35
                or (
                    h >= 22
                    and np.percentile(rim, 85) < 65
                    and np.percentile(rim, 85) - np.percentile(rim, 15) < 25
                )
            )
            and np.percentile(rim, 75) < 122
            and np.percentile(rim, 85) - np.percentile(rim, 15) < 46
        )
        default = (
            max(2, min(26, round(line["ocr_box_px"][3] * 0.132)))
            if soft
            else max(2, min(10, round(xywh[3] * 0.065)))
        )
        margin = int(line.get("pad", default))
        if not 0 <= margin <= 32:
            raise ValueError("清字范围 pad 应在 0–32 像素之间")
        ys, xs = np.nonzero(glyph)
        xy = region(xywh, size, margin + 3)
        local = np.zeros(all_masks[xy].shape, dtype=np.uint8)
        local[ys + roi[0].start - xy[0].start, xs + roi[1].start - xy[1].start] = 1
        local = cv2.dilate(local, disk(margin))
        if light and xywh[3] >= 36:
            # Soft drop shadows tend to extend a little below the actual glyph.
            shift = max(1, round(margin * 0.8))
            local[shift:] |= local[:-shift].copy()
        if soft and "pad" not in line:
            # Avoid widening into bright separators or artwork located beyond the glyph edge.
            limit = cv2.dilate(glyphs[xy], disk(2))
            bright = cv2.cvtColor(rgb[xy], cv2.COLOR_RGB2GRAY) > np.median(rim) + 48
            local[(limit == 0) & bright] = 0
        all_masks[xy] |= local
        metrics.append(
            {
                **line,
                "ink_box": xywh,
                "color": color,
                "light": light,
                "ink_pixels": int(ink.sum()),
            }
        )
    all_masks[protected] = 0
    return all_masks, glyphs, metrics


def detect_effects(rgb, clean, glyphs, row):
    """Use only opaque stroke interiors for gradient colors and the cleared perimeter for shadows."""
    x, y, w, h = row["ink_box"]
    effects = {}
    if h < 32 or w < 22:
        return effects
    mask = glyphs[y : y + h, x : x + w]
    interior = cv2.erode(mask, disk(max(1, min(5, round(h * 0.022))))) > 0
    paint = rgb[y : y + h, x : x + w]
    rgb_row = []
    for i in range(5):
        part = slice(round(i * h / 5), round((i + 1) * h / 5))
        pts = paint[part][interior[part]]
        if len(pts) < 14 or np.std(pts, axis=0).max() > 26:
            break
        rgb_row.append(np.median(pts, axis=0))
    if len(rgb_row) == 5:
        colors = np.array(rgb_row)
        ramp = colors[-1] - colors[0]
        expected = np.linspace(colors[0], colors[-1], 5)
        if (
            np.max(np.abs(ramp)) >= 20
            and np.mean(np.abs(colors - expected)) <= 8
            and np.max(np.abs(colors - expected)) <= 23
        ):

            def hexcolor(a):
                return (
                    "#"
                    + bytes(np.clip(np.rint(a), 0, 255).astype("uint8")).hex().upper()
                )

            effects["text_gradient"] = {
                "start": hexcolor(colors[0] - 0.11 * ramp),
                "end": hexcolor(colors[-1] + 0.11 * ramp),
                "angle": 270,
            }
    if not row["light"] or h < 42:
        return effects
    radius = max(3, min(13, round(h * 0.065)))
    roi = region(row["ink_box"], rgb.shape[1::-1], radius + 2)
    original = cv2.cvtColor(rgb[roi], cv2.COLOR_RGB2GRAY).astype("float32")
    cleared = cv2.cvtColor(clean[roi], cv2.COLOR_RGB2GRAY).astype("float32")
    perimeter = (cv2.dilate(glyphs[roi], disk(radius)) > 0) & (
        cv2.dilate(glyphs[roi], disk(2)) == 0
    )
    drop = (cleared - original)[perimeter]
    if len(drop) > 120 and np.median(drop) > 3.4 and (drop > 2).mean() > 0.67:
        strength = np.median(drop / np.maximum(18, cleared[perimeter]))
        size = h * 960 / rgb.shape[1]
        effects["text_shadow"] = {
            "color": "#030914",
            "blur_pt": round(min(14, size * 0.13), 2),
            "distance_pt": round(min(5, size * 0.043), 2),
            "opacity": round(float(np.clip(strength * 2.2, 0.14, 0.49)), 3),
        }
    return effects


def object_pixels(rgb, item):
    size = (rgb.shape[1], rgb.shape[0])
    rect = box(item["box"], size)
    roi = region(rect, size)
    _x, _y, w, h = rect
    crop = rgb[roi]
    kind = item.get("mode", "photo")
    opacity = np.full(crop.shape[:2], 255, np.uint8)
    repair = np.ones(crop.shape[:2], np.uint8)
    fg = crop.copy()
    if kind == "polygon":
        points = np.array(item["points"], dtype=np.int32)
        if (
            points.ndim != 2
            or points.shape[1] != 2
            or len(points) < 3
            or points.min() < 0
            or points[:, 0].max() >= w
            or points[:, 1].max() >= h
            or abs(cv2.contourArea(points)) < 25
        ):
            raise ValueError(f"{item['id']} 请使用相对图框的多边形坐标")
        opacity[:] = 0
        cv2.fillPoly(opacity, [points], 255, lineType=cv2.LINE_AA)
        if item.get("flush_edges"):
            cv2.fillPoly(opacity, [points], 255, lineType=cv2.LINE_8)
            for border in (opacity[0], opacity[-1], opacity[:, 0], opacity[:, -1]):
                border[border < 128] = 0
        repair = cv2.dilate(
            (opacity > 0).astype("uint8"), disk(int(item.get("pad", 2)))
        )
        fg[opacity == 0] = 0
    elif kind in {"ink", "linework"}:
        _, ink, _, _, _ = locate(
            crop, (0, 0, w, h), item.get("polarity"), item.get("ink"), True
        )
        repair = cv2.dilate(ink.astype("uint8"), disk(int(item.get("pad", 3))))
        if item.get("fine_detail"):
            # Secondary fine strokes or shadows may be dimmer than the primary ink.
            gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
            rough = cv2.medianBlur(gray, 21)
            faint = (cv2.absdiff(gray, rough) > 11) & (cv2.dilate(repair, disk(20)) > 0)
            ink = ink | faint
            repair = cv2.dilate(ink.astype("uint8"), disk(int(item.get("pad", 3))))
            regions, _ = cv2.findContours(
                repair, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            cv2.drawContours(repair, regions, -1, 1, cv2.FILLED)
        clear = harmonic(crop, repair).astype("float32")
        if ink.sum() < 8 or repair.mean() > 0.94:
            raise ValueError(f"{item['id']} 线条提取需更准确区域")
        # Estimate transparency against the observed surface, including subpixel strokes.
        cv = ink.astype("uint8") * 255
        outer = cv2.dilate(cv, disk(2)) > 0
        palette = np.percentile(
            crop[ink], 80 if item.get("polarity", "light") == "light" else 20, axis=0
        )
        color = palette - clear
        coverage = np.clip(
            ((crop - clear) * color).sum(axis=2)
            / np.maximum(1, (color**2).sum(axis=2)),
            0,
            1,
        )
        coverage = np.where(outer & (coverage > 0.035), coverage, 0)
        opacity = np.rint(coverage * 255).astype("uint8")
        fg = np.clip(
            clear + (crop - clear) / np.maximum(0.1, coverage[..., None]), 0, 255
        ).astype("uint8")
        fg[opacity == 0] = 0
    elif kind == "photo":
        if "radius" in item:
            r = int(item["radius"])
            if r < 1 or r * 2 > min(w, h):
                raise ValueError("图片圆角超出范围")
            opacity[:] = 0
            cv2.rectangle(opacity, (r, 0), (w - 1 - r, h - 1), 255, -1)
            cv2.rectangle(opacity, (0, r), (w - 1, h - 1 - r), 255, -1)
            for u in [r, w - r - 1]:
                for v in [r, h - r - 1]:
                    cv2.circle(opacity, (u, v), r, 255, -1, lineType=cv2.LINE_AA)
            repair = (opacity > 0).astype("uint8")
            fg[opacity == 0] = 0
    else:
        raise ValueError(f"{item['id']} 不认识的图件拆分方式")
    return roi, np.dstack((fg, opacity)), repair


def decompose(rgb, lines, changes, folder, project, *, label_nodes=()):
    size = (rgb.shape[1], rgb.shape[0])
    protected = np.zeros(rgb.shape[:2], bool)
    for region_px in changes.get("protected", []):
        protected[region(region_px, size)] = True
    text_mask, glyphs, metrics = text_masks(rgb, lines, protected)
    if not metrics and not changes.get("pictures") and not changes.get("native"):
        raise ValueError("没有可重建的文字、图片或形状，请先核对原图")
    total = text_mask.copy()
    plates = {}
    background = complete_patch(rgb, text_mask, lettering=True)
    if changes.get("text_plate"):
        with Image.open(child(project, changes["text_plate"])) as plate:
            clean = np.asarray(plate.convert("RGB"))
        plates["text"] = match_plate(rgb, clean, text_mask, protected)
        background[text_mask > 0] = clean[text_mask > 0]
    for row in metrics:
        if "removed" not in row:
            row["effects"] = detect_effects(rgb, background, glyphs, row)
            from skill_ink import accent_runs

            colors = accent_runs(rgb, background, glyphs, row)
            if colors:
                row["accent_runs"] = colors
    from skill_board import check_external, export, extract
    from skill_guides import lift

    external = check_external(changes.get("pictures", []), project)
    background, trace = lift(background, changes, protected)
    total |= trace
    from skill_graphics import photo_surface

    surface, lifted = photo_surface(
        background, changes, label_nodes, protected, complete_patch
    )
    plates["labels_on_photos"] = sorted(lifted)
    from skill_painted import restore, select

    isolated, ground = select(rgb, changes)
    photo_mask = np.zeros_like(total)
    pics = []
    for item in changes.get("pictures", []):
        key = safe_id(item["id"])
        roi, asset, mask = (
            isolated[key]
            if key in isolated
            else extract(surface, item, external, object_pixels)
        )
        if np.any(protected[roi] & (mask > 0)) or (photo_mask[roi] & mask).any():
            raise ValueError(f"{key} 和保护区或其他图片重叠，请提供无重叠的拆分区域")
        if mask.sum() >= total.size * 0.8:
            raise ValueError(f"{key} 不应将整张页面当作单独图件")
        if item.get("mode", "photo") == "photo" and item.get("pad", 0):
            pad = int(item["pad"])
            if not 1 <= pad <= 32:
                raise ValueError("图件清边范围应为 1–32 像素")
            padded = np.zeros_like(total)
            padded[roi] = mask
            padded = cv2.dilate(padded, disk(pad))
            if (padded & protected).any() or (photo_mask & padded).any():
                raise ValueError("图件清边区域与保护区或其他对象相交")
            photo_mask |= padded
        else:
            photo_mask[roi] |= mask
        path = folder / f"asset-{key}.png"
        Image.fromarray(asset).save(path, compress_level=3)
        x, y, w, h = box(item.get("target", item["box"]), size)
        pics.append(
            {
                "id": key,
                "type": "image",
                "role": "asset",
                "name": item.get("name", key),
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "path": path.name,
                "fit": "stretch",
            }
        )
    from skill_graphics import band_overlays

    bands = band_overlays(
        background, label_nodes, changes, pics, photo_mask, protected, total, folder
    )
    for native in changes.get("native", []):
        if native["element"]["id"] in bands:
            continue
        if "clear" in native and native["element"]["id"] not in lifted:
            roi = region(native["clear"], size)
            if protected[roi].any() or photo_mask[roi].any():
                raise ValueError("原生对象覆盖区和图件或保护区相交")
            photo_mask[roi] = 1
    if changes.get("object_plate"):
        with Image.open(child(project, changes["object_plate"])) as plate:
            clean = np.asarray(plate.convert("RGB"))
        plates["object"] = match_plate(background, clean, photo_mask, protected)
        background[photo_mask > 0] = clean[photo_mask > 0]
    elif photo_mask.any():
        from skill_edit import repair_background

        gradients = []
        pending = (
            restore(background, photo_mask, isolated, ground, total)
            if isolated
            else photo_mask
        )
        flat_regions = []
        if pending.any():
            background, flat_regions = repair_background(
                background, pending, complete_patch, gradients
            )
        plates["gradient_regions"] = gradients
        plates["flat_regions"] = flat_regions
    total |= photo_mask
    if not total.any() or np.array_equal(rgb, background):
        raise ValueError("底图仍等于整页原图，不能交付")
    if not np.array_equal(rgb[total == 0], background[total == 0]):
        raise ValueError("清理过程改动了未授权区域")
    Image.fromarray(background).save(folder / "plate.png", compress_level=3)
    Image.fromarray(total * 255).save(folder / "repair.png")
    Image.fromarray(glyphs * 255).save(folder / "glyphs.png")
    controls = {
        "outside_mask_changes": 0,
        "guide_pixels": int(trace.sum()),
        "components": export(folder, changes.get("pictures", [])),
        "protected_pixels": int(protected.sum()),
        "coverage": round(float(total.mean()), 5),
        "text_plate_checks": plates,
        "source_size": list(size),
        "ink_count": int(glyphs.sum()),
    }
    return metrics, pics, controls
