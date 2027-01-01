"""Repair selected short headings on a copy and compare actual glyph bounds on export."""

from __future__ import annotations

import gc
import json
import re
import tempfile
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt
from pro_common import fresh, sha, write


def _style(shape):
    sizes = [
        int(e.get("sz")) / 100
        for e in shape._element.xpath(".//a:defRPr[@sz]|.//a:rPr[@sz]")
    ]
    return max(sizes, default=0)


def risks(slide):
    from pro_probe import key

    rows = []
    for shape in slide.shapes:
        if not shape.has_text_frame or not shape.text.strip() or not shape.height:
            continue
        f = shape.text_frame
        size = _style(shape)
        fixed = any(p._p.xpath("./a:pPr/a:lnSpc/a:spcPts") for p in f.paragraphs)
        vert = shape._element.xpath("./p:txBody/a:bodyPr[@vert='eaVert']")
        if (
            re.fullmatch("[0-9]", shape.text)
            and size > 0.75 * shape.height.pt
            and (
                fixed
                or f.margin_top > shape.height * 0.1
                or size > shape.height.pt * 1.45
            )
        ):
            reason = "大数字可能出画，请在副本中核对上下沿和改字"
        elif vert and len(shape.text) > 1:
            reason = "按原图核对列数、末字和相邻题字"
        else:
            continue
        rows.append(
            {
                "id": key(shape),
                "shape_id": shape.shape_id,
                "font_pt": size,
                "reason": reason,
            }
        )
    return rows


def _single(shape, expected):
    frame = shape.text_frame
    if (
        shape.rotation
        or shape.text != expected
        or len(frame.paragraphs) != 1
        or len(frame.paragraphs[0].runs) != 1
        or _style(shape) <= 0
        or shape._element.xpath(".//a:br|.//a:fld|.//a:rPr/a:hlinkClick[@r:id]")
    ):
        raise ValueError(
            f"{shape.name} 内容与预期不符，或含多段、混排、链接和旋转，请单独核对"
        )
    return frame, frame.paragraphs[0], _style(shape)


def vertical(shape, expected):
    """Keep one editable shape. Each upright glyph occupies its own line, with explicit pitch."""
    frame, p, size = _single(shape, expected)
    body = frame._txBody.bodyPr
    if not (
        re.fullmatch(r"[\u3400-\u9fff\uf900-\ufaff]{2,14}", expected)
        and body.get("vert", "horz") in ("eaVert", "horz")
        and shape.height > shape.width
    ):
        raise ValueError("仅处理已核对原图的一列中文题签，多列和中西文混排请保留原排法")
    h = (shape.height - frame.margin_top - frame.margin_bottom) / 12700
    w = (shape.width - frame.margin_left - frame.margin_right) / 12700
    step = h / (len(expected) + 0.22)
    size = min(size, step / 1.10, w / 1.10)
    if size < 6 or size < 0.76 * _style(shape):
        raise ValueError(f"{shape.name} 留白不足，请核对列数或扩大题签文字框")
    for k in ("vert", "anchorCtr", "numCol", "spcCol"):
        body.attrib.pop(k, None)
    body.set("wrap", "none")
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    p.alignment = PP_ALIGN.CENTER
    p.line_spacing = Pt(step)
    p.space_before = p.space_after = Pt(0)
    p.runs[0].text = expected[0]
    p.runs[0].font.size = Pt(size)
    for r in p._p.xpath(".//a:defRPr|.//a:rPr|.//a:endParaRPr"):
        r.set("sz", str(round(size * 100)))
        r.attrib.pop("spc", None)
    for c in expected[1:]:
        line = deepcopy(p._p)
        line.xpath(".//a:t")[0].text = c
        frame._txBody.append(line)
    return {
        "font_pt": round(size, 2),
        "pitch_pt": round(step, 2),
        "columns": 1,
        "lines": len(expected),
    }


def outline(shape, expected):
    frame, p, size = _single(shape, expected)
    if not (
        re.fullmatch("[0-9]", expected)
        and shape._element.xpath(".//a:rPr/a:ln|.//a:defRPr/a:ln")
    ):
        raise ValueError("请选择单个可编辑描边数字")
    # The character's typographic line box is often far taller than the visible digit.
    h = shape.height.pt
    size = min(size, 1.425 * h, 1.64 * shape.width.pt)
    frame.margin_top, frame.margin_bottom = Pt(0), Pt(size * 0.044)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.word_wrap = False
    p.line_spacing = 1.0
    p.alignment = PP_ALIGN.CENTER
    p.space_before = p.space_after = Pt(0)
    p.runs[0].font.size = Pt(size)
    for r in p._p.xpath(".//a:defRPr|.//a:rPr|.//a:endParaRPr"):
        r.set("sz", str(round(size * 100)))
    return {
        "font_pt": round(size, 2),
        "natural_line_spacing": True,
        "bottom_inset_pt": round(size * 0.044, 2),
    }


def select(deck, row):
    from pro_probe import key

    n = row["page"]
    if type(n) is not int or not 1 <= n <= len(deck.slides):
        raise ValueError("页码超出实际范围")
    found = [
        s for s in deck.slides[n - 1].shapes if key(s) == row["id"] and s.has_text_frame
    ]
    if len(found) != 1:
        raise ValueError(f"第 {n} 页 {row['id']} 对象名重复或未找到")
    return found[0]


def _sample(path, rows, output, trial=None):
    deck = Presentation(path)
    for row in rows:
        shape = select(deck, row)
        if trial is None:
            shape._element.getparent().remove(shape._element)
        elif trial < len(row.get("edits", [])):
            value = row["edits"][trial]
            rule = (
                r"[0-9]"
                if row["kind"] == "outline"
                else r"[\u3400-\u9fff\uf900-\ufaff]+"
            )
            if (
                not isinstance(value, str)
                or not re.fullmatch(rule, value)
                or len(value) != len(row["expected"])
            ):
                raise ValueError("试改需用同长度的中文题签或一位数字")
            for p, c in zip(shape.text_frame.paragraphs, value, strict=True):
                p.runs[0].text = c
    deck.save(output)
    opened = Presentation(output)
    if trial is not None:
        for row in rows:
            edits = row.get("edits", [])
            expected = edits[trial] if trial < len(edits) else row["expected"]
            if select(opened, row).text.replace("\n", "") != expected:
                raise ValueError("副本重开后文字不一致")


def _diff(folder, control, shape, deck, row):
    """Subtract a render without the selected shapes, preserving artwork and neighbouring text."""
    name = f"{row['page']:03}.png"
    with Image.open(folder / name) as img, Image.open(control / name) as base:
        a = np.asarray(img.convert("RGB"), dtype=np.int16)
        b = np.asarray(base.convert("RGB"), dtype=np.int16)
    x, y = a.shape[1] / deck.slide_width, a.shape[0] / deck.slide_height
    left, top = max(0, int(shape.left * x) - 2), max(0, int(shape.top * y) - 2)
    right = min(a.shape[1], round((shape.left + shape.width) * x) + 2)
    bottom = min(a.shape[0], round((shape.top + shape.height) * y) + 2)
    mask = (
        np.max(np.abs(a[top:bottom, left:right] - b[top:bottom, left:right]), axis=2)
        > 30
    )
    yy, xx = np.where(mask)
    if len(yy) < 5:
        return {"ok": False, "reason": "此处未识别到独立字形"}
    box = [
        int(xx.min()) + left,
        int(yy.min()) + top,
        int(xx.max()) + left + 1,
        int(yy.max()) + top + 1,
    ]
    gap = min(box[0] - left, box[1] - top, right - box[2], bottom - box[3])
    result = {"box": box, "clearance_px": gap, "ok": gap >= 2}
    if row["kind"] == "vertical":
        # Check the last glyph as well as changes of column. Use occupied pixels per intended line.
        parts = np.array_split(mask, len(row["expected"]), axis=0)
        present = [int(part.sum()) for part in parts]
        centers = [
            round(float(np.mean(np.where(part)[1])), 1) if part.any() else None
            for part in parts
        ]
        result.update(line_pixels=present, centers=centers)
        result["ok"] = (
            result["ok"]
            and min(present) >= 4
            and max(centers) - min(centers) < 0.35 * mask.shape[1]
        )
    return result


def _neighbours(deck, row):
    from pro_probe import key

    shape = select(deck, row)
    names = row.get("protect", [])
    if (
        not isinstance(names, list)
        or not all(isinstance(k, str) for k in names)
        or len(set(names)) != len(names)
    ):
        raise ValueError("protect 须列出不重复的相邻对象名")
    objects = []
    for s in deck.slides[row["page"] - 1].shapes:
        if s.shape_id == shape.shape_id:
            continue
        if names:
            if key(s) in names:
                objects.append(s)
        elif (
            s.has_text_frame
            and s.text.strip()
            and s.width < 0.55 * shape.width
            and shape.left < s.left + s.width / 2 < shape.left + shape.width
            and shape.top < s.top + s.height / 2 < shape.top + shape.height
        ):
            objects.append(s)
    if names and sorted(key(s) for s in objects) != sorted(names):
        raise ValueError("未能唯一定位所有相邻对象")
    return objects


def clearance(root, runs, deck, row):
    """Compare actual strokes and adjacent labels, then find a common free strip for every edit."""
    import cv2
    from pro_probe import key

    objects = _neighbours(deck, row)
    if not objects:
        return None

    def pixels(k):
        with Image.open(root / k / f"{row['page']:03}.png") as img:
            return np.asarray(img.convert("RGB"), dtype=np.int16)

    base = pixels("control")
    h, w = base.shape[:2]
    rx = w / deck.slide_width
    ry = h / deck.slide_height
    rects = [
        [
            round(s.left * rx),
            round(s.top * ry),
            round((s.left + s.width) * rx),
            round((s.top + s.height) * ry),
        ]
        for s in objects
    ]
    x, y = min(r[0] for r in rects), min(r[1] for r in rects)
    r, b = max(r[2] for r in rects), max(r[3] for r in rects)
    if min(x, y, w - r, h - b) < 0 or y >= b or x >= r:
        return {"ok": False, "reason": "邻近区越界或尺寸不正确"}
    ink = np.zeros((h, w), dtype="uint8")
    selected = np.zeros_like(ink)
    for l, t, right, bottom in rects:
        selected[t:bottom, l:right] = 1
    gap = max(3, round(w * 0.005))
    marks = {}
    for name in runs:
        if name == "before":
            continue
        delta = (np.max(np.abs(pixels(name) - base), axis=2) > 30).astype("uint8")
        ink |= delta
        marks[name] = int(
            (cv2.dilate(delta, np.ones((gap * 2 + 1,) * 2, np.uint8)) & selected).sum()
        )
    result = {
        "ok": not any(marks.values()),
        "overlap": marks,
        "objects": [key(o) for o in objects],
    }
    if result["ok"]:
        return result
    # Only offer movement across an unbroken flat background. Never move a label implicitly.
    bg = np.median(base[y:b:3, x:r:3], axis=(0, 1))
    occupied = (np.max(abs(base - bg), axis=2) > 28).astype("uint8")
    occupied[selected > 0] = 0
    occupied |= ink
    busy = np.any(occupied[max(0, y - gap) : b + gap], axis=0)
    spans = np.flatnonzero(np.diff(np.r_[False, ~busy, False]))
    candidates = []
    for a, z in zip(spans[::2], spans[1::2]):
        free = int(z - a - (r - x))
        if free >= 2 * gap + 2:
            candidates.append(int(a + free // 2 - x))
    if candidates:
        result["suggested_shift_pt"] = round(min(candidates, key=abs) / rx / 12700, 1)
    return result


def stabilize(source, spec, out, backend="auto", width=1600, compare=False):
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_isolation import _finish

    source, out = Path(source).resolve(), fresh(out)
    digest = sha(source)
    data = json.loads(Path(spec).read_text("utf-8-sig"))
    if not isinstance(data, list) or not data or width < 480 or width > 5000:
        raise ValueError("请列出要调整的对象，导出宽度须在 480 至 5000 之间")
    deck = Presentation(source)
    results = []
    seen = set()
    for row in data:
        if (
            not isinstance(row, dict)
            or not {"page", "id", "expected", "kind"} <= row.keys()
            or row.keys()
            - {"page", "id", "expected", "kind", "edits", "protect", "shift_pt"}
            or row["kind"] not in ("outline", "vertical")
            or not isinstance(row["expected"], str)
            or not isinstance(row.get("edits", []), list)
            or len(row.get("edits", [])) > 6
        ):
            raise ValueError("每项填 page、id、expected、kind，可加 edits 试改文字列表")
        target = select(deck, row)
        uid = (row["page"], target.shape_id)
        if uid in seen:
            raise ValueError("同一对象只能调整一次")
        seen.add(uid)
        if "protect" in row or "shift_pt" in row:
            if row["kind"] != "outline" or not row.get("protect"):
                raise ValueError("只可为描边数字指定相邻保护对象及水平调整量")
            for neighbor in _neighbours(deck, row):
                ref = (row["page"], neighbor.shape_id)
                if ref in seen:
                    raise ValueError("相邻对象与其他操作重复")
                seen.add(ref)
                neighbor.left += Pt(row.get("shift_pt", 0))
                if (
                    neighbor.left < 0
                    or neighbor.left + neighbor.width > deck.slide_width
                ):
                    raise ValueError("相邻文字调整后越界")
        fix = outline if row["kind"] == "outline" else vertical
        results.append(
            {
                "page": row["page"],
                "id": row["id"],
                "before_pt": _style(target),
                **fix(target, row["expected"]),
            }
        )
    pages = sorted({n for n, _ in seen})
    trials = max(len(r.get("edits", [])) for r in data)
    hosts = {}
    errors = []
    with (
        tempfile.TemporaryDirectory(dir=out.parent) as temp,
        rendering_options(timeout=300, retries=1, measure_text=True),
    ):
        root = Path(temp)
        stage = root / "stabilize"
        stage.mkdir()
        target = stage / "稳定副本.pptx"
        deck.save(target)
        del deck
        gc.collect()
        deck = Presentation(target)
        for row in data:
            if select(deck, row).text.replace("\n", "") != row["expected"]:
                raise ValueError("重开副本后原字不一致")
        if backend != "file":
            tests = {
                "control": root / "control.pptx",
                "before": source,
                "after": target,
            }
            _sample(target, data, tests["control"])
            gc.collect()
            if any(row.get("shift_pt") for row in data):
                tests = {"original-control": root / "original-control.pptx", **tests}
                _sample(source, data, tests["original-control"])
                gc.collect()
            for i in range(trials):
                trial = root / f"edit-{i + 1}.pptx"
                _sample(target, data, trial, i)
                gc.collect()
                tests[trial.stem] = trial
            for kind in ["wps", "powerpoint"] if compare else [backend]:
                runs, actual = {}, kind
                for label, file in tests.items():
                    gc.collect()
                    path = stage / kind / label
                    try:
                        actual = render_selected(file, path, width, actual, pages)
                        if label not in ("control", "original-control"):
                            reference = (
                                "original-control"
                                if label == "before" and "original-control" in tests
                                else "control"
                            )
                            runs[label] = [
                                dict(
                                    page=r["page"],
                                    id=r["id"],
                                    **_diff(
                                        path,
                                        stage / kind / reference,
                                        select(deck, r),
                                        deck,
                                        r,
                                    ),
                                )
                                for r in data
                            ]
                            if label != "before":
                                errors.extend(
                                    f"{actual} {label} 第 {p['page']} 页 {p['id']} 需核对字形或边缘"
                                    for p in runs[label]
                                    if not p["ok"]
                                )
                    except (RuntimeError, ValueError, OSError) as exc:
                        errors.append(f"{kind} {label} {exc}")
                        break
                guards = []
                if "after" in runs:
                    for row in data:
                        if row["kind"] == "outline":
                            guard = clearance(stage / kind, runs, deck, row)
                            if guard:
                                guards.append(
                                    {"id": row["id"], "page": row["page"], **guard}
                                )
                                if not guard["ok"]:
                                    errors.append(
                                        f"{actual} 第 {row['page']} 页 {row['id']} 描边与相邻文字或装饰过近"
                                    )
                hosts[kind] = {
                    "renderer": actual if runs else None,
                    "tests": runs,
                    "clearance": guards,
                }
        if sha(source) != digest:
            raise ValueError("原文件已变化，未输出副本")
        result = {
            "original_sha256": digest,
            "copy_sha256": sha(target),
            "changes": results,
            "hosts": hosts,
            "errors": errors,
            "ok": not errors,
            "rendered": bool(hosts) and not errors,
            "note": "按实渲染字形核对边界，字框测量另存。请看相邻小字、印章与分隔线。",
        }
        write(stage / "stability.json", result)
        _finish(stage, out)
    return result
