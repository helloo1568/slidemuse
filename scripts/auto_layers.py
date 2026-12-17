"""Reviewable image decomposition. No service, input annotations or reference plate."""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

import cv2
import numpy as np
from json_io import write_json
from local_ocr import grid_candidates, load_engine, recognize
from PIL import Image
from rebuild_layers import read_image, smooth_surface


def bounds(box, shape, pad=0):
    x, y, w, h = box
    return (slice(max(y - pad, 0), min(y + h + pad, shape[0])),
            slice(max(x - pad, 0), min(x + w + pad, shape[1])))


def graphic_boxes(rgb, reserved):
    """Group disconnected marks of the same flat ink, excluding recognized text."""
    h, w = rgb.shape[:2]
    scale = max(1, min(h, w) // 400)
    sample = rgb[::scale, ::scale][~reserved[::scale, ::scale]]
    if not len(sample):
        return
    # Sample frequent exact colors rather than treating photographic detail as a collection of icons.
    colors, counts = np.unique(sample, axis=0, return_counts=True)
    gap = max(3, round(min(h, w) * .028))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (gap, gap))
    for i in counts.argsort()[::-1][:18]:
        if counts[i] < max(10, sample.shape[0] * .00015) or counts[i] > sample.shape[0] * .25:
            continue
        color = colors[i].astype(int)
        mask = cv2.inRange(rgb, np.maximum(0, color - 3), np.minimum(255, color + 3))
        mask[reserved] = 0
        contours, _ = cv2.findContours(cv2.dilate(mask, kernel), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, width, height = cv2.boundingRect(contour)
            if x == 0 or y == 0 or x + width >= w or y + height >= h:
                continue
            if width * height > h * w * .32:
                continue
            inner = mask[y:y + height, x:x + width]
            if cv2.countNonZero(inner) < max(24, h * w * .00007):
                continue
            u, v, bw, bh = cv2.boundingRect(inner)
            if min(bw, bh) >= 3:
                yield [x + u, y + v, bw, bh], color


def isolated_art(rgb, protected, conflicts=None):
    """Find a single dense, multicolor cutout surrounded by a predictable surface."""
    h, w = protected.shape
    kernel = np.ones((3, 3), np.uint8)
    edges = cv2.morphologyEx(rgb, cv2.MORPH_GRADIENT, kernel).max(axis=2)
    contours, _ = cv2.findContours(cv2.morphologyEx((edges > 24).astype(np.uint8), cv2.MORPH_CLOSE, kernel),
                                   cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        box = cv2.boundingRect(contour)
        x, y, bw, bh = box
        if min(bw, bh) < 24 or not .003 * h * w <= bw * bh <= .55 * h * w:
            continue
        if min(x, y, w - x - bw, h - y - bh) < 5 or cv2.contourArea(contour) < .35 * bw * bh:
            continue
        area = bounds(box, rgb.shape, pad=5)
        if conflicts is None and protected[area].any():
            continue
        crop = rgb[area]
        rim = np.ones(crop.shape[:2], dtype=bool)
        rim[3:-3, 3:-3] = False
        surface = smooth_surface(crop, rim).astype(np.uint8)
        diff = cv2.absdiff(crop, surface).max(axis=2)
        if diff[rim].max() > 4:
            continue
        mask = diff > 5
        # Reject groups of disconnected objects and unrelated pixels inside the crop.
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
        if count < 2:
            continue
        largest = 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
        size = stats[largest, cv2.CC_STAT_AREA]
        if size < .35 * bw * bh or size < .995 * mask.sum():
            continue
        mask = labels == largest
        # Single-ink objects benefit from the more precise opacity fit below.
        colors = crop[mask & (diff > 40)]
        if len(colors) < .2 * size:
            continue
        lo, hi = np.percentile(colors, [10, 90], axis=0)
        if (hi - lo).max() < 36:
            continue
        # A closed rectangular photo may contain highlights matching the slide.
        # Keep them opaque only when all four sides and nearly all pixels agree.
        left, top, width, height = stats[largest, :4]
        inner = mask[top:top + height, left:left + width]
        if inner.mean() >= .97 and inner[[0, -1]].all() and inner[:, [0, -1]].all():
            inner[:] = True
        if protected[area].any():
            if conflicts is not None and (mask & protected[area]).any():
                conflicts.append([area[1].start + int(left), area[0].start + int(top), int(width), int(height)])
            continue
        yield area, surface, mask


def artwork_layer(crop, surface, mask):
    """Undo background blending along a narrow edge with nearby opaque color evidence."""
    alpha = mask.astype(np.uint8) * 255
    foreground = np.where(mask[..., None], crop, 0)
    x, y, w, h = cv2.boundingRect(alpha)
    # Preserve every pixel of rectangular photos, including light borders.
    if not mask[y:y + h, x:x + w].all():
        interior = cv2.erode(alpha, np.ones((5, 5), np.uint8)) > 0
        if interior.any():
            distance, labels = cv2.distanceTransformWithLabels(
                (~interior).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            edge = mask & ~interior & (distance <= 6)
            palette = np.zeros((int(labels.max()) + 1, 3), dtype=np.uint8)
            palette[labels[interior]] = crop[interior]
            ink = palette[labels[edge]].astype(np.float32)
            bg = surface[edge].astype(np.float32)
            delta = crop[edge] - bg
            direction = ink - bg
            power = (direction ** 2).sum(axis=1)
            weight = (delta * direction).sum(axis=1) / np.maximum(1, power)
            opacity = np.rint(np.clip(weight, 0, 1) * 255)
            error = np.abs(delta - direction * (opacity[:, None] / 255)).max(axis=1)
            # Only replace a pixel if compositing it back reproduces the source.
            valid = (power >= 60 ** 2) & (opacity >= 5) & (opacity < 251) & (error <= 1)
            yy, xx = np.nonzero(edge)
            positions = yy[valid], xx[valid]
            foreground[positions] = ink[valid]
            alpha[positions] = opacity[valid]
    asset = Image.fromarray(foreground)
    asset.putalpha(Image.fromarray(alpha))
    return asset, int(np.count_nonzero((alpha > 0) & (alpha < 255)))


def gap_marks(rgb, candidates):
    """Keep isolated separators between aligned words, without guessing their meaning."""
    for first in candidates:
        x, y, width, height = first["ocr_box_px"]
        start = x + width
        matches = [other["ocr_box_px"][0] for other in candidates
                   if other["estimated_color"] == first["estimated_color"]
                   and 8 < other["ocr_box_px"][0] - start < height * 4
                   and abs(other["ocr_box_px"][1] - y) < height * .25]
        if not matches:
            continue
        color = np.frombuffer(bytes.fromhex(first["estimated_color"][1:]), dtype=np.uint8)
        gap = rgb[y:y + height, start:min(matches)]
        core = np.max(np.abs(gap.astype(np.int16) - color), axis=2) < 24
        if core.sum() < 3:
            continue
        u, v, w, h = cv2.boundingRect(core.astype(np.uint8))
        if u >= 6 and u + w + 6 <= gap.shape[1] and w <= height:
            yield [start + u, y + v, w, h], color


def restore_rules(src, repaired, mask):
    """Continue a grid line only when visible samples agree along the same row or column."""
    for pixels, result, missing in ((src, repaired, mask),
                                    (src.transpose(1, 0, 2), repaired.transpose(1, 0, 2), mask.T)):
        ends = np.abs(pixels[:, 0] - pixels[:, -1]).max(axis=1) <= 2
        contrast = np.abs(pixels[:, 0] - np.median(pixels[:, 0], axis=0)).max(axis=1)
        for i in np.flatnonzero(ends & (contrast > 8) & missing.any(axis=1)):
            row = pixels[i, ~missing[i]]
            if len(row) < 4 or missing[i, :2].any() or missing[i, -2:].any():
                continue
            color = pixels[i, 0]
            if (np.abs(row - color).max(axis=1) <= 3).mean() > .90:
                result[i, missing[i]] = color


def restore_radial(src, repaired, mask):
    """Extend concentric decoration only if visible arcs predict held-out pixels."""
    h, w = mask.shape
    if min(h, w) < 96 or h * w > 2_000_000:
        return False
    gray = cv2.cvtColor(src, cv2.COLOR_RGB2GRAY)
    smooth = cv2.GaussianBlur(gray, (5, 5), 1)
    gx = cv2.Scharr(smooth, cv2.CV_32F, 1, 0)
    gy = cv2.Scharr(smooth, cv2.CV_32F, 0, 1)
    clear = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)) == 0
    edges = clear & (gx * gx + gy * gy > 40 ** 2)
    y, x = np.nonzero(edges)
    if len(x) < 200:
        return False
    # The gradient of a circular edge points along a radius. Intersect these
    # lines by least squares and refine the center to subpixel precision.
    a, b = gy[edges], -gx[edges]
    center, _, rank, _ = np.linalg.lstsq(np.column_stack((a, b)), a * x + b * y, rcond=None)
    if rank < 2 or not (-w < center[0] < 2 * w and -h < center[1] < 2 * h):
        return False
    yy, xx = np.indices(mask.shape, dtype=np.float32)
    test = clear & ((xx + 3 * yy) % 7 == 0)
    train = ~mask & ~test
    if gray[test].std() < 3:
        return False

    def radii(cx, cy):
        return np.rint(2 * np.hypot(xx - cx, yy - cy)).astype(np.int32)

    def error(point):
        r = radii(*point)
        counts = np.bincount(r[train], minlength=int(r.max()) + 1)
        valid = test & (counts[r] >= 12)
        if valid.sum() < test.sum() * .8:
            return float("inf")
        means = np.bincount(r[train], gray[train], minlength=len(counts)) / counts.clip(min=1)
        return np.mean((means[r[valid]] - gray[valid]) ** 2)

    candidates = [(center[0] + dx, center[1] + dy) for dx in (-.5, 0, .5) for dy in (-.5, 0, .5)]
    best = min(candidates, key=error)
    if error(best) > gray[test].var() * .25:
        return False
    r = radii(*best)
    counts = np.bincount(r[~mask], minlength=int(r.max()) + 1)
    fill = mask & (counts[r] >= 12)
    if fill.sum() < mask.sum() * .75:
        return False
    for channel in range(3):
        sums = np.bincount(r[~mask], src[..., channel][~mask], minlength=len(counts))
        repaired[..., channel][fill] = np.rint(sums[r[fill]] / counts[r[fill]])
    return True


def estimate(region, ink):
    """Keep flat ink only when it can be distinguished from the surrounding colors."""
    src = region.astype(np.float32)
    rim = np.ones(src.shape[:2], dtype=bool)
    rim[2:-2, 2:-2] = False
    backdrop = smooth_surface(src, rim)
    diff = np.max(np.abs(src - backdrop), axis=2)
    noise = float(np.percentile(diff[rim], 98))
    if noise > 54 or diff[rim].max() > 85:
        return None
    if ink is None:
        # The highest contrast pixels in a padded OCR crop normally belong to the glyph interiors.
        ink = np.median(src[diff >= np.percentile(diff, 98)], axis=0)
    vector = ink.astype(np.float32) - backdrop
    power = (vector * vector).sum(axis=2)
    if np.min(power) < max(45, 2.8 * noise) ** 2:
        return None
    weight = np.clip(((src - backdrop) * vector).sum(axis=2) / power, 0, 1)
    error = np.max(np.abs(src - backdrop - weight[..., None] * vector), axis=2)
    core = (weight > .48) & (error <= max(10, noise))
    if core.sum() < 6 or core[rim].any() or np.any((error > max(28, noise * 1.6)) & (diff > 60)):
        return None
    near = cv2.dilate(core.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    pixels = near & (diff > max(2, noise + 2)) & (weight > .015)
    if pixels[rim].any():
        return None
    if diff[rim].max() <= 4:
        method = "smooth"
    else:
        method = "inpaint"
        # Repair a narrow margin around antialiased strokes, leaving unmasked texture intact.
        pixels = cv2.dilate(pixels.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        backdrop = cv2.inpaint(region, pixels.astype(np.uint8), 3, cv2.INPAINT_NS).astype(np.float32)
        if restore_radial(src, backdrop, pixels):
            method = "radial-inpaint"
        else:
            restore_rules(src, backdrop, pixels)
        vector = ink.astype(np.float32) - backdrop
        weight = np.clip(((src - backdrop) * vector).sum(axis=2) / np.maximum(1, (vector * vector).sum(axis=2)), 0, 1)
    alpha = np.where(pixels & near & (weight > .015), np.rint(weight * 255), 0).astype(np.uint8)
    return backdrop.astype(np.uint8), pixels, alpha, ink.astype(np.uint8), method


def decompose(image, lines, stage, portrait_models=None, sessions=None):
    rgb = np.asarray(image)
    h, w = rgb.shape[:2]
    background = rgb.copy()
    reserved = np.zeros((h, w), dtype=bool)
    repaired = np.zeros_like(reserved)
    candidates, regions, skipped = [], [], []
    elements = [{"id": "background", "type": "image", "role": "background", "path": "background.png", "x": 0, "y": 0, "w": w, "h": h}]

    def process(key, box, ink=None, line=None):
        area = bounds(box, rgb.shape, pad=5)
        result = estimate(rgb[area], ink)
        if result is None:
            return False
        patch, mask, alpha, color, method = result
        if np.any(mask & repaired[area]) or not alpha.any():
            return False
        background[area][mask] = patch[mask]
        repaired[area] |= mask
        x, y, width, height = cv2.boundingRect(alpha)
        rect = [area[1].start + x, area[0].start + y, width, height]
        regions.append({"id": key, "source_box_px": rect, "method": method, "kind": "native" if line else "object"})
        if line:
            candidates.append({**line, "estimated_color": "#" + bytes(color).hex().upper()})
        else:
            layer = Image.new("RGB", (width, height), tuple(map(int, color)))
            layer.putalpha(Image.fromarray(alpha[y:y + height, x:x + width]))
            name = f"object-{key}.png"
            layer.save(stage / name)
            elements.append({"id": key, "type": "image", "role": "asset", "path": name,
                             "x": rect[0], "y": rect[1], "w": width, "h": height})
        return True

    for line in lines:
        box = line["ocr_box_px"]
        if line["confidence"] < .9 or box[3] > .32 * h or not any(c.isalnum() for c in line["text"]):
            skipped.append({"id": line["id"], "box_px": box, "reason": "uncertain-text"})
            continue
        reserved[bounds(box, rgb.shape)] = True
        if not process(line["id"], box, line=line):
            skipped.append({"id": line["id"], "box_px": box, "reason": "inspect-background"})
    for index, (box, ink) in enumerate(gap_marks(rgb, candidates), 1):
        if not reserved[bounds(box, rgb.shape)].any() and process(f"mark-{index}", box, ink=ink):
            reserved[bounds(box, rgb.shape)] = True
    protected = reserved.copy()
    for line in lines:
        protected[bounds(line["ocr_box_px"], rgb.shape)] = True
    conflicts = []
    for index, (area, patch, mask) in enumerate(isolated_art(rgb, protected, conflicts), 1):
        if reserved[area].any() or repaired[area].any():
            continue
        key = f"art-{index}"
        x, y, width, height = cv2.boundingRect(mask.astype(np.uint8))
        rect = [area[1].start + x, area[0].start + y, width, height]
        layer, softened = artwork_layer(rgb[area], patch, mask)
        name = f"object-{key}.png"
        layer.crop((x, y, x + width, y + height)).save(stage / name)
        background[area][mask] = patch[mask]
        repaired[area] |= mask
        reserved[bounds(rect, rgb.shape)] = True
        regions.append({"id": key, "source_box_px": rect, "method": "multicolor-mask",
                        "kind": "object", "soft_edge_pixels": softened})
        elements.append({"id": key, "type": "image", "role": "asset", "path": name,
                         "x": rect[0], "y": rect[1], "w": width, "h": height})
    for box in conflicts:
        # Do not let the flat-color pass peel pieces off a text/illustration composite.
        reserved[bounds(box, rgb.shape)] = True
        skipped.append({"box_px": box, "reason": "inspect-art-overlap"})
    for index, (box, ink) in enumerate(graphic_boxes(rgb, reserved), 1):
        key = f"graphic-{index}"
        if reserved[bounds(box, rgb.shape)].any():
            continue
        if process(key, box, ink=ink):
            reserved[bounds(box, rgb.shape)] = True
        elif len(skipped) < 100:
            skipped.append({"id": key, "box_px": box, "reason": "inspect-graphic"})
    if regions:
        Image.fromarray(background).save(stage / "background.png")
    else:
        # Do not offer an untouched slide as a clean background.
        elements.clear()
        skipped.append({"reason": "no-confident-layers", "box_px": [0, 0, w, h]})
    Image.fromarray(repaired.astype(np.uint8) * 255).save(stage / "repair-mask.png")
    report = {"review_required": True, "background_method": "single-image-estimate",
            "source_size": [w, h], "elements": elements, "regions": regions,
            "text_candidates": candidates, "table_candidates": grid_candidates(candidates),
            "unresolved": skipped, "repair_mask": "repair-mask.png"}
    if portrait_models:
        from portrait_layers import propose
        report["portrait"] = propose(rgb, lines, report, stage, Path(portrait_models))
        if report["portrait"]["status"] == "candidate":
            from portrait_repair import repair
            report["portrait"]["repair"] = repair(rgb, lines, report, stage, Path(portrait_models), sessions)
    return report


def process_page(path, stage, portrait_models, sessions):
    source, digest = read_image(path.parent, path.name)
    slide = {"width": 13.333333, "height": 13.333333 * source.height / source.width}
    if "ocr" not in sessions:
        sessions["ocr"] = load_engine(False)
    lines = recognize(sessions["ocr"], source, {"slide": slide})
    stage.mkdir()
    report = decompose(source, lines, stage, portrait_models, sessions)
    report["source_sha256"] = digest
    report["sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in stage.glob("*.png")}
    write_json(stage / "layers.json", report)
    return report


def auto_layers(path: Path, output: Path, portrait_models=None):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new layer output directory")
    batch = path.is_dir()
    if batch:
        pages = sorted((p for p in path.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                        and not p.is_symlink() and p.is_file()), key=lambda p: p.name)
        if not pages:
            raise ValueError("No slide images found in input directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    sessions = {}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "layers"
        if batch:
            stage.mkdir()
            report = {"pages": []}
            for index, page in enumerate(pages, 1):
                relative = f"{index:03d}"
                result = process_page(page, stage / relative, portrait_models, sessions)
                report["pages"].append({"source": page.name, "source_sha256": result["source_sha256"],
                                        "report": f"{relative}/layers.json"})
            write_json(stage / "index.json", report)
        else:
            report = process_page(path, stage, portrait_models, sessions)
        stage.rename(output)
    return report
