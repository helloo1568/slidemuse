"""Separate edit evidence from overlapping neighbours in native slide copies."""

from __future__ import annotations

import math
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from audit_editability import workbook_data_matches
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pro_common import fresh, sha, write
from render_deck import render_selected
from render_process import rendering_options

MIN_PIXELS = 3


def _transform(points, center, angle, sx=1, sy=1):
    cx, cy = center
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    return [
        (
            cx + sx * (x - cx) * c - sy * (y - cy) * s,
            cy + sx * (x - cx) * s + sy * (y - cy) * c,
        )
        for x, y in points
    ]


def _world_box(shape, deck, local):
    """Group child coordinates are local. Follow every enclosing drawing transform."""
    groups = shape._element.xpath("ancestor::p:grpSp/p:grpSpPr/a:xfrm")
    if not groups and not shape.rotation:
        return local
    x, y, w, h = shape.left, shape.top, shape.width, shape.height
    pts = _transform(
        [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
        (x + w / 2, y + h / 2),
        shape.rotation,
    )
    for xf in reversed(groups):
        if any(v is None for v in (xf.off, xf.ext, xf.chOff, xf.chExt)):
            raise ValueError("组合的坐标不完整，无法核实试改范围")
        x, y, w, h = xf.off.x, xf.off.y, xf.ext.cx, xf.ext.cy
        sx = w / xf.chExt.cx if xf.chExt.cx else 1
        sy = h / xf.chExt.cy if xf.chExt.cy else 1
        pts = [(x + (u - xf.chOff.x) * sx, y + (v - xf.chOff.y) * sy) for u, v in pts]
        pts = _transform(
            pts,
            (x + w / 2, y + h / 2),
            float(xf.get("rot", 0)) / 60000,
            -1 if xf.flipH else 1,
            -1 if xf.flipV else 1,
        )
    xx, yy = zip(*pts)
    return [
        min(xx) / deck.slide_width,
        min(yy) / deck.slide_height,
        (max(xx) - min(xx)) / deck.slide_width,
        (max(yy) - min(yy)) / deck.slide_height,
    ]


def _snapshot(slide, deck):
    from pro_probe import identity, rectangle, shapes, signature

    states = {}
    for obj in shapes(slide.shapes):
        ident = tuple(identity(obj))
        if ident in states:
            raise ValueError(f"试改对象标识重复 {ident}")
        body = signature(obj)
        box = rectangle(obj, deck)
        # Avoid including child text in the fingerprint of a group containing it.
        xml = obj._element
        props = xml.grpSpPr if obj.shape_type == Shape.GROUP else xml
        style = tuple(
            (part.tag, tuple(sorted(part.attrib.items())))
            for part in props.iter()
            if part.attrib
        )
        states[ident] = body, box, _world_box(obj, deck, box), style
    return states


def _verify(deck, snapshots, receipts, errors):
    from pro_probe import member

    if len(deck.slides) != len(receipts):
        raise ValueError("试改副本页数异常")
    for slide, page, initial in zip(deck.slides, receipts, snapshots, strict=True):
        number = page["page"]
        current = _snapshot(slide, deck)
        changed = {tuple(r["object"]) for r in page["edits"]}
        if len(changed) != len(page["edits"]):
            raise ValueError(f"第 {number} 页同一对象重复试改")
        if list(current) != list(initial):
            errors.append(f"第 {number} 页对象清单或叠放顺序发生变化")
        for chart in page.get("untested_charts", ()):
            ident = tuple(chart["object"])
            chart["preserved"] = ident in initial and initial[ident] == current.get(
                ident
            )
            if not chart["preserved"]:
                errors.append(
                    f"第 {number} 页 {ident[1]} 三维图表或其数据、位置发生变化"
                )
        for key in initial.keys() - changed:
            # If the parent group moved, child slide positions move with it.
            a, b = initial[key], current.get(key)
            if b is None or a[:2] != b[:2] or a[3] != b[3]:
                errors.append(f"第 {number} 页 {key[1]} 在其他对象试改时意外改变")
        for edit in page["edits"]:
            key = tuple(edit["object"])
            if key not in current or key not in initial:
                edit["verified"] = False
                errors.append(f"第 {number} 页 {key[1]} 的试改对象缺失")
                continue
            a, b = initial[key], current[key]
            ok = a[:2] == (edit["before"], edit["from"]) and b[:2] == (
                edit["after"],
                edit["to"],
            )
            if edit["action"] == "chart":
                obj = member(slide, edit["object"])
                edit["workbook_verified"] = workbook_data_matches(
                    obj.chart, edit["after"]
                )
                ok = ok and edit["workbook_verified"]
            if a[2] != a[1] or b[2] != b[1]:
                edit["slide_boxes"] = [a[2], b[2]]
            edit["verified"] = ok
            if not ok:
                errors.append(f"第 {number} 页 {key[1]} 无法重开验证")


def _regions(row, w, h):
    """Old and new footprints stay separate. Include the actual endpoint clearances."""

    def clip(x1, y1, x2, y2):
        return (
            max(0, min(w, x1)),
            max(0, min(h, y1)),
            max(0, min(w, x2)),
            max(0, min(h, y2)),
        )

    body, tips = [], []
    for rect in row.get("slide_boxes", [row["from"], row["to"]]):
        x, y, sw, sh = [round(v * s) for v, s in zip(rect, (w, h, w, h))]
        body.append(clip(x - 5, y - 5, x + sw + 5, y + sh + 5))
        for dx, dy, size in row.get("line_marks", []):
            r = round(size * w) + 2
            if "slide_boxes" in row:
                # A rotated arrow's former local endpoint may point elsewhere.
                tips.append(clip(x - r, y - r, x + sw + r + 1, y + sh + r + 1))
            else:
                px, py = x + round(dx * w), y + round(dy * h)
                tips.append(clip(px - r, py - r, px + r + 1, py + r + 1))
    return body, tips


def _conflict(a, b):
    return any(
        l < r2 and l2 < r and t < b2 and t2 < bottom
        for l, t, r, bottom in a
        for l2, t2, r2, b2 in b
    )


def effect(before, after, receipts):
    """Credit each pixel at most once. Zero is free, -1 belongs to multiple edits."""
    if before.shape != after.shape:
        raise ValueError("试改前后画幅不同")
    h, w = before.shape[:2]
    channels = cv2.split(cv2.absdiff(before, after))
    peak = channels[0]
    for channel in channels[1:]:
        cv2.max(peak, channel, dst=peak)
    delta = peak > 16
    owners = np.zeros((h, w), np.int32)
    for idx, row in enumerate(receipts, 1):
        body, tips = _regions(row, w, h)
        for l, t, r, b in body + tips:
            area = owners[t:b, l:r]
            area[area == 0] = idx
            area[area != idx] = -1
        row["changed_pixels_in_box"] = max(
            int(delta[t:b, l:r].sum()) for l, t, r, b in body
        )
    counts = np.bincount(owners[delta] + 1, minlength=len(receipts) + 2)
    for idx, row in enumerate(receipts, 1):
        row["exclusive_changed_pixels"] = int(counts[idx + 1])
        body, tips = _regions(row, w, h)
        shared = any(np.any(owners[t:b, l:r] == -1) for l, t, r, b in body + tips)
        row["evidence"] = (
            "isolate" if shared and counts[idx + 1] < MIN_PIXELS else "exclusive"
        )
    return int(counts[1])


def _batches(receipts, sizes):
    """Pack disjoint edits on all affected pages into one Office call per round."""
    rounds = []
    for page, (w, h) in zip(receipts, sizes, strict=True):
        n = page["page"]
        used = []
        for edit in page["edits"]:
            if edit["evidence"] != "isolate":
                continue
            body, tips = _regions(edit, w, h)
            regions = body + tips
            k = next(
                (i for i, boxes in enumerate(used) if not _conflict(boxes, regions)),
                len(used),
            )
            if k == len(used):
                used.append([])
            if k == len(rounds):
                rounds.append({})
            used[k].extend(regions)
            rounds[k][(n, *edit["object"])] = edit
    return rounds


def _compare_pages(frames, folder, pages, width, warnings, label=""):
    from pro_probe import read_frame

    sizes = []
    for page in pages:
        n = page["page"]
        before = read_frame(frames, n)
        sizes.append(before.shape[1::-1])
        outside = effect(before, read_frame(folder, n), page["edits"])
        page["changed_outside"] = outside
        if outside > max(50, width * 0.3):
            warnings.append(
                f"第 {n} 页{label}对象外有 {outside} 个明显变化像素，需要复查"
            )
    return sizes


def _isolate(
    source,
    replacement,
    stage,
    frames,
    backend,
    width,
    snapshots,
    batches,
    errors,
    warnings,
):
    from pro_probe import perform
    from skill_probe_batch import render_batches

    logs = []
    grouped, reason = None, None
    if len(batches) > 1:
        grouped, reason = render_batches(
            source,
            replacement,
            stage,
            frames,
            backend,
            width,
            snapshots,
            batches,
            render_selected,
        )
    for seq, selected in enumerate(batches, 1):
        name = f"isolated-{seq}"
        folder = stage / name
        if grouped is None:
            deck = Presentation(source)
            pages = perform(deck, replacement, only=selected)
            path = stage.parent / f"check-{seq}.pptx"
            deck.save(path)
            del deck
            _verify(Presentation(path), snapshots, pages, errors)
            subset = [page for page in pages if page["edits"]]
            numbers = [p["page"] for p in subset]
            if render_selected(path, folder, width, backend, numbers) != backend:
                raise ValueError("补测使用的渲染程序与原图不同")
            path.unlink()
        else:
            subset = grouped[seq - 1]
        observed = {
            (page["page"], *r["object"]): r for page in subset for r in page["edits"]
        }
        if observed.keys() != selected.keys():
            raise ValueError("单独试改对象与原记录不同")
        _compare_pages(frames, folder, subset, width, warnings, f"单独试改第 {seq} 组")
        for key, edit in selected.items():
            other = observed[key]
            if any(
                other[k] != edit[k] for k in ("action", "before", "after", "from", "to")
            ):
                raise ValueError(f"单独试改未重现同一操作 {key}")
            if other["evidence"] != "exclusive":
                errors.append(f"第 {key[0]} 页 {key[2]} 单独试改范围仍重叠")
            edit.update(
                evidence="isolated",
                isolation_round=seq,
                isolated_changed_pixels=other["exclusive_changed_pixels"],
                isolated_verified=other["verified"],
            )
        logs.append(
            {
                "round": seq,
                "frames": name,
                "count": len(selected),
                "pages": [
                    {"page": p["page"], "changed_outside": p["changed_outside"]}
                    for p in subset
                ],
            }
        )
    strategy = "combined" if grouped is not None else ("separate" if logs else "none")
    return logs, {"mode": strategy, "fallback": reason}


def _finish(stage, out):
    """An Office or indexing handle can briefly keep a finished folder busy."""
    for delay in (0.08, 0.24, 0.6, None):
        if out.exists() or out.is_symlink():
            raise FileExistsError(f"保留已有文件，请换一个新目录 {out}")
        try:
            stage.rename(out)
            return
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def probe(
    source,
    out,
    backend="auto",
    width=1600,
    frames=None,
    replacement=None,
    picture_roles=None,
):
    """Keep one ordinary edit copy, then rerender only objects lacking exclusive evidence."""
    from pro_probe import perform

    source = Path(source).resolve()
    out = fresh(out)
    before_hash = sha(source)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "edit"
        stage.mkdir()
        deck = Presentation(source)
        snapshots = [_snapshot(slide, deck) for slide in deck.slides]
        from pro_probe import key
        from skill_growth import pick

        length_checks = [
            {"page": n, "id": key(obj)}
            for n, sl in enumerate(deck.slides, 1)
            if (obj := pick(sl, deck)) is not None
        ]
        from skill_picture_checks import options, summarize

        replacement = options(deck, replacement, picture_roles)
        from skill_picture_checks import bindings

        roles = bindings(deck, replacement)
        if roles:
            write(stage / "picture-roles.json", roles)
        receipts = perform(deck, replacement)
        unsupported = [
            f"第 {page['page']} 页 {item['object'][1]}（ID {item['object'][0]}）{item['reason']}"
            for page in receipts
            for item in page.get("untested_charts", ())
        ]
        if not any(r["edits"] for r in receipts):
            result = {
                "ok": False,
                "original_sha256": before_hash,
                "pages": receipts,
                "backend": None,
                "picture_coverage": summarize(receipts, []),
                "warnings": [],
                "errors": unsupported
                or ["未发现可试改文字、独立图件、表格或图表，请核对各页图片用途"],
            }
            write(stage / "probe.json", result)
            _finish(stage, out)
            return result
        after = stage / "试改副本.pptx"
        deck.save(after)
        del deck
        errors, warnings = unsupported, []
        _verify(Presentation(after), snapshots, receipts, errors)
        numbers = list(range(1, len(receipts) + 1))
        with rendering_options(timeout=420, retries=1, measure_text=False):
            if frames is None:
                frames = stage / "before"
                backend = render_selected(source, frames, width, backend, numbers)
            backend = render_selected(after, stage / "after", width, backend, numbers)
            sizes = _compare_pages(frames, stage / "after", receipts, width, warnings)
            batches = _batches(receipts, sizes)
            logs, isolation_render = _isolate(
                source,
                replacement,
                stage,
                frames,
                backend,
                width,
                snapshots,
                batches,
                errors,
                warnings,
            )
        for page in receipts:
            for edit in page["edits"]:
                pixels = edit.get(
                    "isolated_changed_pixels", edit["exclusive_changed_pixels"]
                )
                edit["visible_verified"] = pixels >= MIN_PIXELS
                if not edit["visible_verified"]:
                    errors.append(
                        f"第 {page['page']} 页 {edit['object']} 试改看不到独立变化"
                    )
        if sha(source) != before_hash:
            raise ValueError("试改时原稿已变化")
        result = {
            "original_sha256": before_hash,
            "copy_sha256": sha(after),
            "backend": backend,
            "pages": receipts,
            "picture_coverage": summarize(receipts, warnings),
            "length_candidates": length_checks,
            "length_next": "缩短试改与加字互补。另用 probe-length 在副本测试首行、段中和邻栏。"
            if length_checks
            else "",
            "isolation": logs,
            "isolation_render": isolation_render,
            "errors": errors,
            "warnings": warnings,
            "ok": not errors,
        }
        write(stage / "probe.json", result)
        _finish(stage, out)
    return result
