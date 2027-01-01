"""Measure joined PowerPoint paragraphs against the same pixels as the source lines."""

from __future__ import annotations

from itertools import pairwise
from math import ceil, floor
from statistics import median


def fit_group_height(element, item, layout, slide, canvas):
    """Grow around the observed vertical anchor only into free space."""
    if element.get("valign") != "middle" or not layout.get("slide_height_pt"):
        return
    needed = item.get("content_height_pt", 0) - item.get("available_height_pt", 0)
    if needed <= 0:
        return
    sy = canvas["height"] / layout["slide_height_pt"]
    sx = canvas["width"] / layout["slide_width_pt"]
    extra = (needed + 0.5) * sy
    top, height = element["y"], element["h"]
    new_top, new_bottom = top - extra / 2, top + height + extra / 2
    if new_top < 0 or new_bottom > canvas["height"]:
        return
    # Neighbouring OCR frames include font padding. Check the real rendered ink
    # against the new space, not the oversized frame of another line.
    ink = {
        r["element_id"]: r["bounds"]
        for r in layout["items"]
        if r["status"] == "measured" and len(r.get("bounds", [])) == 4
    }
    if element["id"] not in ink:
        return
    start, _, length, _ = ink[element["id"]]
    x1, x2 = start * sx, (start + length) * sx
    for other in slide["elements"]:
        if other is element or other["id"] == "plate":
            continue
        if not all(k in other for k in ("x", "y", "w", "h")):
            continue
        x, y, w, h = (other[k] for k in ("x", "y", "w", "h"))
        if other["id"] in ink:
            a, b, c, d = ink[other["id"]]
            x, y, w, h = a * sx, b * sy, c * sx, d * sy
        if x < x2 and x1 < x + w and y < new_bottom and new_top < y + h:
            # A full-height neighbouring picture may already underlie the native type's
            # side bearing. A small, centred height correction preserves the glyph centres
            # and cannot cross either horizontal edge of this picture. Verify it in Office.
            if (
                other.get("type") == "image"
                and needed <= 2
                and y <= new_top
                and y + h >= new_bottom
                and min(x + w, x2) - max(x, x1) <= 0.05 * (x2 - x1)
            ):
                continue
            return
    element.update(y=round(new_top, 4), h=round(height + extra, 4))


def measure_paragraph(image, plate, source, element, members, scale):
    """Use individual ink extents. An average across the whole slide can hide a bad line."""
    from pro_fit import measure
    from skill_edit import bounds

    rows = [
        measure(
            image,
            plate,
            source,
            {**element, "id": r["id"], "text": r["text"]},
            r,
            scale,
        )
        for r in members
    ]
    expected = bounds([m["expected"] for m in rows])
    result = {
        "id": element["id"],
        "status": "unmeasured",
        "expected": expected,
        "members": rows,
        "visual_error": round(sum(m["visual_error"] for m in rows) / len(rows), 4),
    }
    if len(rows) < 2 or not all(m["status"] == "measured" for m in rows):
        result["review"] = "未稳定测到所有行的字形，核对多余换行、截字和底板。"
        return result
    actual = bounds([m["actual"] for m in rows])
    left = [m["expected"][0] - m["actual"][0] for m in rows]
    dy = [m["offset"][1] for m in rows]
    target_pitch = median(
        b["expected"][1] - a["expected"][1] for a, b in pairwise(rows)
    )
    pitch = median(b["actual"][1] - a["actual"][1] for a, b in pairwise(rows))
    worst = max(abs(v) for v in left + dy)
    result.update(
        status="measured",
        actual=actual,
        offset=[round(median(left), 2), round(median(dy), 2)],
        size_error=[actual[2] - expected[2], actual[3] - expected[3]],
        expected_pitch=target_pitch,
        actual_pitch=pitch,
        worst_line_shift=round(worst, 2),
    )
    h = median(r["expected"][3] for r in rows)
    if (
        worst > max(4, 0.16 * h)
        or abs(target_pitch - pitch) > max(2, 0.1 * h)
        or any(
            abs(m["size_error"][0]) > max(8, 0.055 * m["expected"][2])
            or abs(m["size_error"][1]) > max(4, 0.2 * h)
            for m in rows
        )
    ):
        result["review"] = (
            "对照原图复查段落行首、行距、行尾和数字单位，必要时恢复分行。"
        )
    return result


def adjust_paragraph(element, members, metric, scale, canvas):
    if metric.get("status") != "measured" or any(m.get("freeze") for m in members):
        return element
    rows = metric["members"]
    height = median(m["expected"][3] for m in rows)
    pitch = metric["actual_pitch"]
    if pitch <= 0 or metric["worst_line_shift"] > max(14, height * 0.6):
        return element

    def clamp(x, lo, hi):
        return min(hi, max(lo, x))

    def permitted(name):
        return not any(name in m.get("style", {}) for m in members)

    result = dict(element)
    for i, axis in enumerate(("x", "y")):
        delta = metric["offset"][i] / scale[i]
        if abs(delta) > 0.15:
            result[axis] = round(
                clamp(element[axis] + delta, 0, max(0, canvas[i] - element["wh"[i]])), 4
            )
    zoom = 1.0
    if permitted("font_size"):
        zoom = clamp(
            median(m["expected"][3] / m["actual"][3] for m in rows), 0.94, 1.06
        )
        result["font_size"] = round(element["font_size"] * zoom, 2)
    if permitted("line_spacing"):
        spacing = clamp(metric["expected_pitch"] / pitch, 0.91, 1.09) / zoom
        result["line_spacing"] = round(
            clamp(element["line_spacing"] * spacing, 0.8, 1.8), 4
        )
    if permitted("tracking_pt"):
        cuts = [0, *element.get("soft_breaks", []), len(element["text"])]
        if (
            element.get("spans")
            and len(cuts) == len(rows) + 1
            and all("tracking_pt" in s for s in element["spans"])
        ):
            from bisect import bisect_right

            spans = []
            for part in element["spans"]:
                # A colored quantity may split one line into several native runs.
                i = bisect_right(cuts, part["start"]) - 1
                m = rows[i]
                shift = (
                    (m["expected"][2] - m["actual"][2] * zoom)
                    * 960
                    / (scale[0] * canvas[0] * max(1, cuts[i + 1] - cuts[i]))
                )
                step = element["font_size"] * 0.065
                spans.append(
                    {
                        **part,
                        "tracking_pt": round(
                            clamp(
                                part["tracking_pt"] + clamp(shift, -step, step), -20, 50
                            ),
                            2,
                        ),
                    }
                )
            result["spans"] = spans
            return result
        errors = [
            (m["expected"][2] - m["actual"][2] * zoom) / (len(src["text"]) - 1)
            for m, src in zip(rows, members, strict=True)
            if len(src["text"]) >= 6
        ]
        if errors:
            shift = median(errors) * 960 / (scale[0] * canvas[0])
            step = element["font_size"] * 0.065
            result["tracking_pt"] = round(
                clamp(
                    element.get("tracking_pt", 0) + clamp(shift, -step, step), -20, 50
                ),
                2,
            )
    return result


def accept_local(before, after):
    """A better page average alone must not hide clipping or a worse paragraph."""
    if (
        after.get("status") != "measured"
        or after["visual_error"] + 0.035 >= before["visual_error"]
    ):
        return False
    if before.get("glyph_match") is not None:
        from skill_hairline import preserves_details

        if after.get("glyph_match", 0) < before[
            "glyph_match"
        ] - 0.005 or not preserves_details(before, after):
            return False
    if "members" not in before:
        return True
    if before["status"] != "measured" or len(before["members"]) != len(
        after["members"]
    ):
        return False
    if after["worst_line_shift"] > before["worst_line_shift"] + 1:
        return False
    return all(
        b["visual_error"] <= a["visual_error"] + max(0.75, a["visual_error"] * 0.05)
        for a, b in zip(before["members"], after["members"], strict=True)
    )


def add_render_bounds(values, layout, size):
    """Some punctuation and overhangs fall beyond the OCR box on the canvas."""
    if not layout.get("slide_width_pt") or not layout.get("slide_height_pt"):
        return
    sx = size[0] / layout["slide_width_pt"]
    sy = size[1] / layout["slide_height_pt"]
    for item in layout["items"]:
        key = item["element_id"]
        if (
            key not in values
            or item["status"] != "measured"
            or len(item.get("bounds", [])) != 4
        ):
            continue
        x, y, w, h = item["bounds"]
        if (
            item.get("content_width_pt", 0) > item.get("available_width_pt", 0) + 0.01
            or item.get("content_height_pt", 0)
            > item.get("available_height_pt", 0) + 0.01
        ):
            values[key]["office_overflow"] = True
        left, top = max(0, floor(x * sx)), max(0, floor(y * sy))
        right, bottom = (
            min(size[0], ceil((x + w) * sx)),
            min(size[1], ceil((y + h) * sy)),
        )
        if left < right and top < bottom:
            values[key]["office_bounds"] = [left, top, right - left, bottom - top]


def check_region(before, after, targets, original_frame, trial_frame):
    """Accept a combined render only within the old/new ink of the selected edits."""
    import cv2
    import numpy as np
    from skill_hairline import preserves_details

    if before.keys() != after.keys() or original_frame.shape != trial_frame.shape:
        return {"reason": "测量对象或画幅改变"}
    changed = cv2.absdiff(original_frame, trial_frame).max(axis=2) > 16
    h, w = changed.shape
    for key, old in before.items():
        new = after[key]
        if old["status"] == "measured" and new["status"] != "measured":
            return {"reason": "原有文字无法复测", "id": key}
        if not preserves_details(old, new):
            return {"reason": "细线浓淡或连续性变差", "id": key}
        if old.get("members") and new["visual_error"] > old["visual_error"] + 0.05:
            return {"reason": "段落变差", "id": key}
        if key not in targets:
            # The ordinary visual_error crop includes neighbours. Protect the
            # reference ink itself so an adjacent repair is not penalized.
            old_rows = old.get("members", [old])
            new_rows = new.get("members", [new])
            if len(old_rows) != len(new_rows):
                return {"reason": "相邻段落行数改变", "id": key}
            for a, b in zip(old_rows, new_rows, strict=True):
                ref = a.get("ink_error", a["visual_error"])
                if b.get("ink_error", b["visual_error"]) > ref + max(0.3, ref * 0.025):
                    return {"reason": "相邻文字变差", "id": key}
            continue
        if new["visual_error"] > old["visual_error"] + 0.05:
            return {"reason": "合并后局部变差", "id": key}
        for value in (old, new):
            for row in (value, *value.get("members", [])):
                for field in ("expected", "actual", "office_bounds"):
                    if field in row:
                        x, y, a, b = row[field]
                        pad = (
                            2
                            if field == "office_bounds"
                            else max(3, min(10, round(0.06 * b)))
                        )
                        changed[
                            max(0, y - pad) : min(h, y + b + pad),
                            max(0, x - pad) : min(w, x + a + pad),
                        ] = False
    amount = int(np.count_nonzero(changed))
    if amount > max(12, round(w * 0.02)):
        return {"reason": "校正区域外有变化", "pixels": amount}
    return None


def widen(element, target, canvas):
    """Enlarge in PowerPoint units so a centred text anchor stays exactly in place."""
    total = int(canvas.get("width_inches", 13.333333) * 914400)
    scale = total / canvas["width"]
    left, width = round(element["x"] * scale), round(element["w"] * scale)
    delta = round(target * scale) - width
    if delta <= 0:
        return
    align = element.get("align", "center")
    if align == "left":
        shift = 0
    elif align == "right":
        shift = delta
    else:
        # A centred width grows by an even number of EMUs. Rounding the width
        # and starting point separately can change Office's subpixel placement.
        delta += delta % 2
        shift = delta // 2
    width = min(total, width + delta)
    left = max(0, min(total - width, left - shift))
    element.update(x=left / scale, w=min(width / scale, canvas["width"] - left / scale))


def _propose_page(meta, prior, proposed, measured, canvas, size_only, optical=False):
    """Keep required frame repairs separate from optional style changes."""
    from pro_fit import propose
    from skill_optical import refine

    metrics, _, pixel_scale = measured
    records = {r["id"]: r for r in meta["measurements"]}
    scale = tuple(pixel_scale[j] * meta["size"][j] / canvas[j] for j in range(2))
    for i, element in enumerate(proposed):
        key = element["id"]
        if key not in metrics:
            proposed[i] = prior[i]
            continue
        group = meta.get("groups", {}).get(key)
        rows = [records[k] for k in (group or [key])]
        if any(row.get("freeze") for row in rows):
            proposed[i] = prior[i]
            continue
        before = metrics[key]
        fallback = element if before.get("office_overflow") else prior[i]
        aligned = refine(element, rows, before, scale, canvas) if optical else None
        if size_only:
            proposed[i] = fallback
        elif group:
            proposed[i] = adjust_paragraph(element, rows, before, scale, canvas)
        else:
            proposed[i] = propose(element, rows[0], before, scale, canvas)
        if aligned == proposed[i]:
            aligned = None
        if proposed[i] != prior[i] or aligned:
            yield i, key, fallback, aligned


def _better_strokes(best, trial):
    """The optional ink correction must beat the best ordinary render, line by line."""
    if (
        trial.get("office_overflow")
        or not accept_local(best, trial)
        or (trial.get("review") and not best.get("review"))
    ):
        return False
    return all(
        new["ink_error"] <= old["ink_error"] + 0.05
        and new["visual_error"] <= old["visual_error"] + 0.05
        for old, new in zip(
            best.get("members", [best]), trial.get("members", [trial]), strict=True
        )
    )


def align_repaired_frame(element, metric, actual, source, canvas_width):
    """Try one horizontal pixel only if both the ink and the context favour it."""
    import cv2

    x, y, w, h = metric["expected"]
    pad = max(5, round(h * 0.26))
    height, width = actual.shape[:2]
    if min(x, width - x - w) <= pad or y < pad or y + h + pad > height:
        return element

    def errors(dx):
        for margin in (0, pad):
            band = slice(y - margin, y + h + margin)
            left, right = x - margin, x + w + margin
            yield float(
                cv2.absdiff(
                    actual[band, left - dx : right - dx], source[band, left:right]
                ).mean()
            )

    base = list(errors(0))
    for dx in (1, -1):
        moved = element["x"] + dx * canvas_width / width
        if moved < 0 or moved + element["w"] > canvas_width:
            continue
        if all(
            a + max(0.3, b * 0.02) < b for a, b in zip(errors(dx), base, strict=True)
        ):
            return {**element, "x": moved}
    return element


def fit(scene, stage, pages, backend, width, rounds, *, keep_trials=False):
    """Compare each page against its last accepted render, including all frame changes."""
    from copy import deepcopy

    from pro_rebuild import (
        expand_frames,
        page_metrics,
        pixels,
        render,
        resize,
        text_surface,
    )

    # The background and original are fixed within this fit. The final candidate
    # is measured independently from disk. Never cache a rendered trial as input.
    remaining = 64 * 1024 * 1024
    fixed = {}

    def references(meta, size):
        nonlocal remaining
        key = meta["id"], tuple(size)
        if key in fixed:
            return fixed[key]
        from skill_pagefit import fit as fit_reference

        plate = fit_reference(text_surface(stage, meta), size, meta)
        source = fit_reference(pixels(stage / meta["id"] / "original.png"), size, meta)
        cost = plate.nbytes + source.nbytes
        if cost <= remaining:
            plate.flags.writeable = source.flags.writeable = False
            fixed[key] = plate, source
            remaining -= cost
        return plate, source

    def metrics(doc, n, stem):
        return page_metrics(
            stage, pages[n - 1], doc["slides"][n - 1], n, stem, references=references
        )

    def trial(doc, stem, indexes):
        # Keep the entire slide list and all native resources unchanged. The
        # index is always the real position in this calibration document.
        if keep_trials:
            indexes = range(len(pages))
        if not indexes:
            return {}
        numbers = [i + 1 for i in sorted(indexes)]
        render(
            doc,
            stage,
            stem,
            backend,
            width,
            True,
            numbers=numbers,
            temporary=not keep_trials,
        )
        return {n - 1: metrics(doc, n, stem) for n in numbers}

    def frame(stem, index):
        return pixels(stage / f"{stem}-render" / f"{index + 1:03}.png")

    backend = render(scene, stage, "initial", backend, width, temporary=not keep_trials)
    active = ["initial"] * len(pages)
    if len(pages) != len(scene["slides"]):
        raise ValueError("试排页与测量记录数量不一致")
    current = [metrics(scene, n, "initial") for n in range(1, len(pages) + 1)]
    history = [{"step": "initial", "means": [m[1] for m in current]}]
    canvas = [scene["canvas"]["width"], scene["canvas"]["height"]]
    for step in range(1, rounds + 2):
        # The last pass runs only if a just-accepted proposal now needs a larger frame.
        size_only = step > rounds
        if size_only and not any(
            m.get("office_overflow") for row in current for m in row[0].values()
        ):
            break
        draft = deepcopy(scene)
        expand_frames(draft, stage, active, padding=step == 1 and not size_only)
        changes = []
        for n, page in enumerate(pages):
            prior = scene["slides"][n]["elements"]
            proposed = draft["slides"][n]["elements"]
            for idx, key, fallback, aligned in _propose_page(
                page,
                prior,
                proposed,
                current[n],
                canvas,
                size_only,
                optical=step == rounds and rounds >= 2,
            ):
                changes.append((n, idx, key, fallback, aligned))
        if not changes:
            break
        stem = f"trial-{step}"
        tests = trial(draft, stem, {n for n, *_ in changes})
        measured_at = dict.fromkeys(tests, stem)
        targets = {n for n, _, _, _, aligned in changes if aligned}
        optical_tests = {}
        optical_picks = []
        if targets:
            alternate = deepcopy(scene)
            for n, idx, _, _, aligned in changes:
                if aligned:
                    alternate["slides"][n]["elements"][idx] = aligned
            optical_tests = trial(alternate, f"strokes-{step}", targets)
            del alternate
        rerender = set()
        selected = [[] for _ in pages]
        cached = None
        for n, idx, key, fallback, aligned in changes:
            proposed = draft["slides"][n]["elements"]
            prior = scene["slides"][n]["elements"][idx]
            before = current[n][0][key]
            ordinary = tests[n][0][key]
            keep = proposed[idx] != prior and accept_local(before, ordinary)
            if aligned and _better_strokes(
                ordinary if keep else before, optical_tests[n][0][key]
            ):
                proposed[idx] = aligned
                optical_picks.append([pages[n]["id"], key])
                rerender.add(n)
            elif not keep:
                if (
                    fallback["w"] > prior["w"]
                    and before["status"] == "measured"
                    and "brush_glyphs" not in fallback
                    and "members" not in before
                ):
                    if cached != n:
                        actual = frame(active[n], n)
                        size = actual.shape[1::-1]
                        saved = fixed.get((pages[n]["id"], size))
                        source = (
                            saved[1]
                            if saved
                            else resize(
                                pixels(stage / pages[n]["id"] / "original.png"), size
                            )
                        )
                        cached = n
                    fallback = align_repaired_frame(
                        fallback, before, actual, source, canvas[0]
                    )
                if proposed[idx] != fallback:
                    rerender.add(n)
                proposed[idx] = fallback
            if proposed[idx] != prior:
                selected[n].append(key)
        if not any(selected):
            history.append({"step": stem, "tried": len(changes), "accepted": []})
            break
        if rerender:
            stem = f"combined-{step}"
            # Partial rollback changes only its own slide. An unchanged trial
            # keeps its real Office layout and pixels from this same step.
            updated = trial(draft, stem, {n for n in rerender if selected[n]})
            tests.update(updated)
            measured_at.update(dict.fromkeys(updated, stem))
        accepted, rolled_back = [], []
        for n, targets in enumerate(selected):
            if not targets:
                continue
            page_id = pages[n]["id"]
            reason = check_region(
                current[n][0],
                tests[n][0],
                set(targets),
                frame(active[n], n),
                frame(measured_at[n], n),
            )
            if tests[n][1] > current[n][1] + 0.00001:
                reason = reason or {"reason": "整页误差增大"}
            if reason:
                rolled_back.append({"page": page_id, **reason})
                continue
            scene["slides"][n] = draft["slides"][n]
            current[n] = tests[n]
            active[n] = measured_at[n]
            accepted.extend([page_id, key] for key in targets)
        history.append(
            {
                "step": stem,
                "tried": len(changes),
                "accepted": accepted,
                "stroke_adjustments": [k for k in optical_picks if k in accepted],
                "rolled_back": rolled_back,
                "means": [m[1] for m in current],
            }
        )
        if not accepted:
            break
    return scene, backend, history


def gradient_patch(pixels, valid, target, pad):
    """Extrapolate a linear RGB gradient only when opposite edges agree on the same plane."""
    import numpy as np

    h, w = target.shape
    if min(h, w) < 24:
        return None
    rim = np.zeros_like(valid, dtype=bool)
    rim[: pad - 2] = rim[-pad + 2 :] = True
    rim[:, : pad - 2] = rim[:, -pad + 2 :] = True
    y, x = np.where(valid & rim)
    if len(x) < 96 or any(
        int(mask.sum()) < 16
        for mask in (x < pad - 2, x >= w - pad + 2, y < pad - 2, y >= h - pad + 2)
    ):
        return None
    stride = max(1, len(x) // 5000)
    x = x[::stride]
    y = y[::stride]
    xy = np.stack((x / w, y / h, np.ones_like(x)), axis=1)
    sample = pixels[y, x].astype("float64")
    # Hold out a subset of boundary samples; do not fit against the covered foreground.
    held = np.arange(len(x)) % 4 == 0
    coef, _, rank, _ = np.linalg.lstsq(xy[~held], sample[~held], rcond=None)
    if rank < 3 or not np.isfinite(coef).all():
        return None
    residual = np.max(np.abs(xy @ coef - sample), axis=1)
    if (
        np.percentile(residual[held], 95) > 2.6
        or np.percentile(residual, 99) > 4.0
        or residual.mean() > 1.5
    ):
        return None
    yy, xx = np.where(target)
    if not len(xx):
        return None
    rgb = coef[2] + (xx / w)[:, None] * coef[0] + (yy / h)[:, None] * coef[1]
    return np.clip(np.rint(rgb), 0, 255).astype("uint8")
