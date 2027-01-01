"""Match the optical weight of long, faint brush strokes using only font outlines."""

from __future__ import annotations

import cv2
import numpy as np


def _solid(alpha, height):
    # A strong centre two or three pixels wide belongs to the main body. Give it
    # a margin so that a pale antialiased edge never becomes a second stroke.
    core = cv2.erode(
        (alpha > 0.56).astype("uint8"),
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)),
    )
    side = 2 * max(2, min(8, round(height * 0.02))) + 3
    return cv2.dilate(core, np.ones((side, side), np.uint8))


def locate(gray, seed, bg, span, height):
    """Return local stroke samples and supports, clipped to reviewed ink."""
    if height < 40 or seed.size > 1_600_000:
        return []
    alpha = np.clip((gray - bg) / span, 0, 1).astype("float32")
    fringe = (seed > 0) & (alpha > 0.08) & (_solid(alpha, height) == 0)
    if not fringe.any():
        return []
    radius = max(1, min(4, round(height * 0.014)))
    joined = cv2.dilate(
        fringe.astype("uint8"), np.ones((2 * radius + 1,) * 2, np.uint8)
    )
    _, labels, stats, _ = cv2.connectedComponentsWithStats(joined)
    areas = []
    for i, (x, y, w, h, n) in enumerate(stats[1:].tolist(), 1):
        if max(w, h) <= max(20, 0.16 * height) or n < 30:
            continue
        roi = np.s_[y : y + h, x : x + w]
        mask = labels[roi] == i
        support = mask & fringe[roi]
        signal = alpha[roi][support]
        if (
            signal.size <= max(20, 0.20 * height)
            or np.percentile(signal, 92) >= 0.86
            or signal.size > 15 * max(w, h)
        ):
            continue
        # Limit the working set on large or textured images. Do not interpret
        # a field of flecks or a shaded illustration as brush threads.
        if min(w, h) > 0.85 * height or len(areas) >= 16:
            continue
        samples = np.where(mask & (seed[roi] > 0), alpha[roi], 0)
        areas.append(((x, y, w, h), mask, samples))
    return sorted(areas, key=lambda a: a[0])


def _ribbon(samples, zoom):
    """Keep the ink centroid, use integrated coverage as width, split at valleys."""
    # Sample across each strand. A grey anti-aliased source pixel can represent
    # just a fraction of a pixel of opaque ink in the final monochrome glyph.
    strip = cv2.resize(samples, None, fx=zoom, fy=1, interpolation=cv2.INTER_LINEAR)
    out = np.zeros((samples.shape[0] * zoom, strip.shape[1]), np.uint8)
    for i in np.flatnonzero(strip.max(axis=0) > 0.035):
        col = strip[:, i]
        idx = np.flatnonzero(col > 0.035)
        for run in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1):
            line = col[run]
            valleys = (
                np.flatnonzero(
                    (line[1:-1] < line[:-2])
                    & (line[1:-1] <= line[2:])
                    & (line[1:-1] < 0.32)
                )
                + 1
            )
            for branch in np.split(run, valleys):
                weight = float(col[branch].sum())
                centre = float(np.dot(col[branch], branch + 0.5)) / weight
                width = max(0.29, weight)
                # OpenCV traces the centres of the two boundary pixels.
                first = round((centre - width / 2) * zoom - 0.5)
                last = round((centre + width / 2) * zoom - 0.5)
                out[max(0, first) : last + 1, i] = 1
    return out


def _estimate(mask, samples, region):
    # Approximate the half-pixel border on each side of the traced contour.
    inner = cv2.erode(mask, np.ones((3, 3), np.uint8))
    fill = (mask.astype("float32") + inner) * 0.5
    coverage = cv2.resize(fill, samples.shape[::-1], interpolation=cv2.INTER_AREA)
    delta = float(np.abs(coverage[region] - samples[region]).mean())
    weak = (samples > 0.13) & (cv2.dilate(coverage, np.ones((3, 3), np.uint8)) < 0.06)
    return delta, int(weak.sum())


def adapt(mask, areas, zoom, origin):
    """Only substitute a local outline if its estimated opacity is closer."""
    details = []
    for (x, y, w, h), region, samples in areas:
        horizontal = w >= h
        candidate = _ribbon(samples, zoom) if horizontal else _ribbon(samples.T, zoom).T
        old = mask[y * zoom : (y + h) * zoom, x * zoom : (x + w) * zoom]
        selected = (
            cv2.resize(
                region.astype("uint8"),
                (old.shape[1], old.shape[0]),
                interpolation=cv2.INTER_NEAREST,
            )
            > 0
        )

        before, missing = _estimate(old, samples, region)
        after, lost = _estimate(candidate, samples, region)
        accepted = after < before and lost <= missing
        if accepted:
            old[selected] = candidate[selected]
        details.append(
            {
                "box": [origin[0] + x, origin[1] + y, w, h],
                "adjusted": accepted,
                "coverage_before": round(before, 5),
                "coverage_trial": round(after, 5),
            }
        )
    return details


def measure(frame, base, ref, row, scale, result):
    """Use identical coordinates in the real render, original and cleared plate."""
    regions = row.get("brush_metrics", {}).get("details", [])
    if not regions:
        return
    details = []
    alerts = []
    sx, sy = scale
    height, width = frame.shape[:2]
    sign = 1 if row["light"] else -1

    def contrast(img, area):
        return sign * (
            cv2.cvtColor(img[area], cv2.COLOR_RGB2GRAY).astype("float32")
            - cv2.cvtColor(base[area], cv2.COLOR_RGB2GRAY)
        )

    x, y, w, h = result["expected"]
    dark = float(np.percentile(contrast(ref, np.s_[y : y + h, x : x + w]), 99))
    if dark < 25:
        result.setdefault("review", "细线与底图反差不足，请放大查看原笔迹")
        return
    for j, zone in enumerate(regions, 1):
        l, t, a, b = zone["box"]
        x1, y1 = max(0, round(l * sx)), max(0, round(t * sy))
        x2, y2 = min(width, round((l + a) * sx)), min(height, round((t + b) * sy))
        if x2 <= x1 or y2 <= y1:
            continue
        area = np.s_[y1:y2, x1:x2]
        target = np.maximum(0, contrast(ref, area) / dark)
        current = np.maximum(0, contrast(frame, area) / dark)
        ink = (target > 0.08) & (_solid(target, h) == 0)
        band = cv2.dilate(ink.astype("uint8"), np.ones((5, 5), np.uint8)) > 0
        if ink.sum() < 5:
            continue
        energy = float(np.maximum(0, target[band] - 0.04).sum())
        ratio = float(np.maximum(0, current[band] - 0.04).sum()) / max(0.01, energy)
        near = cv2.dilate(current, np.ones((3, 3), np.uint8))
        missing = float((near[ink] < 0.065).mean())
        error = float(cv2.absdiff(frame[area], ref[area])[band].mean())
        margin = max(5, round(h * 0.05))
        details.append(
            {
                "text": row["text"],
                "box": zone["box"],
                "adjusted": zone["adjusted"],
                "area": [
                    max(0, x1 - margin) / width,
                    max(0, y1 - margin) / height,
                    min(width, x2 + margin) / width,
                    min(height, y2 + margin) / height,
                ],
                "relative_ink": round(ratio, 4),
                "missing_fraction": round(missing, 5),
                "mean_abs_rgb": round(error, 4),
            }
        )
        if missing > 0.06 or not 0.70 <= ratio <= 1.35:
            alerts.append(str(j))
    result["hairlines"] = details
    if alerts:
        result.setdefault(
            "review", "请放大检查题字细线第 " + "、".join(alerts) + " 处的浓淡和断点"
        )
    elif len(details) != len(regions):
        result.setdefault("review", "部分细线在当前分辨率下难以测量，请对照原稿复核")


def preserves_details(before, after):
    """A better full-title score cannot excuse a new gap or a darker stroke."""
    a, b = before.get("hairlines", []), after.get("hairlines", [])
    if not a:
        return True
    if len(a) != len(b):
        return False
    for old, new in zip(a, b, strict=True):
        if (
            old["box"] != new["box"]
            or new["mean_abs_rgb"]
            > old["mean_abs_rgb"] + max(0.5, old["mean_abs_rgb"] * 0.06)
            or new["missing_fraction"] > old["missing_fraction"] + 0.015
            or abs(new["relative_ink"] - 1) > abs(old["relative_ink"] - 1) + 0.055
        ):
            return False
    return True
