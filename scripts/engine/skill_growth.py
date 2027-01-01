"""Probe expanded body text independently from the short-text background test."""

from __future__ import annotations

import gc
import json
import re
import tempfile
from pathlib import Path
from zipfile import ZipFile

from json_io import read_json
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pro_common import fresh, sha, write
from pro_probe import key
from skill_batch import _content, _pages
from skill_navigation import one
from skill_package import patch_package, slide_paths, structure


def _point(s):
    return [n / 12700 for n in (s.left, s.top, s.width, s.height)]


def _intersect(a, b):
    x, y, w, h = a
    u, v, m, n = b
    return max(0, min(x + w, u + m) - max(x, u)), max(0, min(y + h, v + n) - max(y, v))


def _text(s):
    return (
        s.has_text_frame
        and s.text.strip()
        and not s.rotation
        and not s._element.xpath(
            "ancestor::p:grpSp|.//a:fld|.//a:bodyPr[@vert and @vert!='horz']"
        )
        and any(r.text for p in s.text_frame.paragraphs for r in p.runs)
    )


def pick(sl, deck):
    rows = [s for s in sl.shapes if _text(s) and len(s.text.strip()) >= 16]
    if not rows:
        return None

    def distance(s):
        x, y, w, h = _point(s)
        gaps = [deck.slide_width.pt - x - w, deck.slide_height.pt - y - h]
        for other in rows:
            a, b, _u, v = _point(other)
            if min(b + v, y + h) > max(b, y) and a >= x + w - 1:
                gaps.append(a - x - w)
        body = bool(re.search(r"body|para_|copy|正文", key(s), re.IGNORECASE))
        return not body, min(gaps), -len(s.text)

    return min(rows, key=distance)


def _targets(deck, spec, pages):
    use = _pages(
        pages if pages is not None else list(range(1, len(deck.slides) + 1)),
        len(deck.slides),
    )
    if spec:
        data = read_json(spec)
    else:
        data = []
        for i in sorted(use):
            obj = pick(deck.slides[i - 1], deck)
            if obj is not None:
                data.append({"page": i, "id": key(obj)})
    if not data or not isinstance(data, list):
        raise ValueError("请指定至少一处可试加字的原生正文框")
    targets = {}
    for row in data:
        if (
            not isinstance(row, dict)
            or set(row) - {"page", "id", "insert"}
            or type(row.get("page")) is not int
            or row["page"] not in use
            or row["page"] in targets
        ):
            raise ValueError("每页选一处试加字，分别核对邻栏、下沿和装饰线")
        n = row["page"]
        slide = deck.slides[n - 1]
        obj = one(slide, row["id"])
        if not _text(obj):
            raise ValueError(
                f"第 {n} 页 {row['id']} 含旋转、组合或动态字段，请单独试改"
            )
        value = row.get(
            "insert",
            "在同一条件下，" if re.search("[一-龥]", obj.text) else "In this example, ",
        )
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > 120
            or re.search(r"[\r\n\v]", value)
        ):
            raise ValueError("试加文字须为不超过 120 字的一行文字")
        others = [
            {"id": key(s), "box": _point(s), "line": s.shape_type == Shape.LINE}
            for s in slide.shapes
            if s.shape_id != obj.shape_id and (s.shape_type == Shape.LINE or _text(s))
        ]
        targets[n] = {
            "page": n,
            "id": key(obj),
            "box": _point(obj),
            "insert": value,
            "others": others,
        }
    return targets


def _artwork(source, deck, targets):
    """Read alpha at the picture's actual scale. Ignore full-bleed backgrounds."""
    from io import BytesIO

    from PIL import Image
    from pptx.oxml.ns import qn
    from skill_package import rels, resolve, xml

    with ZipFile(source) as archive:
        paths = slide_paths(archive)
        for n, target in targets.items():
            path = paths[n - 1]
            refs = {
                r.get("Id"): r.get("Target")
                for r in xml(archive.read(rels(path)))
                if r.get("TargetMode") != "External"
            }
            for s in deck.slides[n - 1].shapes:
                if (
                    s.shape_type != Shape.PICTURE
                    or s.rotation
                    or (
                        s.width >= deck.slide_width * 0.94
                        and s.height >= deck.slide_height * 0.94
                    )
                ):
                    continue
                blips = s._element.xpath(".//a:blip")
                if not blips or blips[0].get(qn("r:embed")) not in refs:
                    continue
                name = resolve(path, refs[blips[0].get(qn("r:embed"))])
                if not name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                    continue
                with Image.open(BytesIO(archive.read(name))) as im:
                    if "A" not in im.getbands() and "transparency" not in im.info:
                        continue
                    x, y, w, h = _point(s)
                    if min(w, h) <= 0:
                        continue
                    alpha = im.convert("RGBA").getchannel("A")
                    left, top, right, bottom = (
                        s.crop_left,
                        s.crop_top,
                        1 - s.crop_right,
                        1 - s.crop_bottom,
                    )
                    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                        continue
                    alpha = alpha.crop(
                        (
                            left * im.width,
                            top * im.height,
                            right * im.width,
                            bottom * im.height,
                        )
                    )
                    alpha.thumbnail((480, 480), Image.Resampling.BOX)
                    target["others"].append(
                        {
                            "id": key(s),
                            "box": [x, y, w, h],
                            "line": False,
                            "alpha": alpha,
                        }
                    )


def _ink(alpha, box, origin):
    from math import ceil, floor

    x, y, w, h = box
    a, b, u, v = origin
    sx, sy = alpha.width / u, alpha.height / v
    region = (
        max(0, floor((x - a) * sx)),
        max(0, floor((y - b) * sy)),
        min(alpha.width, ceil((x + w - a) * sx)),
        min(alpha.height, ceil((y + h - b) * sy)),
    )
    if region[2] <= region[0] or region[3] <= region[1]:
        return 0
    return sum(alpha.crop(region).histogram()[96:]) / (sx * sy)


def _insert(shape, text, middle, flow):
    frame = shape.text_frame
    if flow:
        frame.word_wrap = True
        for p in frame.paragraphs:
            for br in p._p.xpath("./a:br"):
                prev = br.getprevious()
                nxt = br.getnext()
                if prev is not None and nxt is not None:
                    a = prev.find("{*}t")
                    b = nxt.find("{*}t")
                    if (
                        a is not None
                        and b is not None
                        and re.search(r"[A-Za-z0-9]$", a.text or "")
                        and re.match(r"[A-Za-z0-9]", b.text or "")
                    ):
                        a.text += " "
                p._p.remove(br)
    runs = [r for p in frame.paragraphs for r in p.runs if r.text]
    where = sum(len(r.text) for r in runs) // 2 if middle else 0
    if middle:
        whole = "".join(r.text for r in runs)
        if re.search(r"[a-zA-Z]$", whole[:where]) and re.match(
            r"[a-zA-Z]", whole[where:]
        ):
            choices = [
                i + 1
                for i, c in enumerate(whole)
                if c.isspace() and abs(i + 1 - where) < 16
            ]
            where = min(choices, key=lambda i: abs(i - where), default=where)
    for r in runs:
        if where <= len(r.text):
            r.text = r.text[:where] + text + r.text[where:]
            return
        where -= len(r.text)
    raise ValueError("找不到加字位置")


def _variant(source, dest, targets, loc, flow):
    deck = structure(source)
    original = _content(deck)
    changes = {}
    with ZipFile(source) as archive:
        paths = slide_paths(archive)
    for n, row in targets.items():
        slide = deck.slides[n - 1]
        _insert(one(slide, row["id"]), row["insert"], loc == "middle", flow)
        changes[paths[n - 1]] = slide.part.blob
    expected = _content(deck)
    if any(
        a != b and (n not in targets or a[1] != targets[n]["id"])
        for n, (aa, bb) in enumerate(zip(original, expected), 1)
        for a, b in zip(aa, bb)
    ):
        raise ValueError("试改改变了其他对象")
    patch_package(source, dest, changes)
    del deck, slide
    gc.collect()
    if _content(structure(dest)) != expected:
        raise ValueError("保存重开后文字或邻栏与预期不符")
    gc.collect()


def _records(folder, n):
    f = folder / f"{n:03}.layout.json"
    if not f.is_file():
        return {}
    data = json.loads(f.read_text("utf-8-sig"))
    rows = [
        r for r in data["items"] if r.get("status") == "measured" and not r.get("cell")
    ]
    ids = [v["element_id"] for v in rows]
    return {v["element_id"]: v for v in rows if ids.count(v["element_id"]) == 1}


def inspect(folder, target, size, initial=None):
    n, name = target["page"], target["id"]
    rows = _records(folder, n)
    result = {"page": n, "id": name, "issues": [], "overlaps": []}
    if name not in rows:
        return dict(
            result,
            ok=False,
            unmeasured=True,
            issues=["未得到唯一的文字实测范围，请核对导出图"],
        )
    e = rows[name]
    x, y, w, h = e["bounds"]
    result["bounds_pt"] = [round(m, 2) for m in e["bounds"]]
    if w > e["available_width_pt"] + 1.25:
        result["issues"].append("超过文字框可用宽度")
    if h > e["available_height_pt"] + 1.25:
        result["issues"].append("超过文字框可用高度")
    if min(x, y, size[0] - x - w, size[1] - y - h) < -1.25:
        result["issues"].append("越过页边")
    for other in target["others"]:
        key = other["id"]
        bounds = rows.get(key, {}).get("bounds", other["box"])
        if other["line"]:
            a, b, u, v = bounds
            bounds = [a - 1, b - 1, max(u, 1) + 2, max(v, 1) + 2]
        dx, dy = _intersect(e["bounds"], bounds)
        if (
            initial
            and key in initial
            and key in rows
            and max(abs(v - u) for v, u in zip(initial[key]["bounds"], bounds)) > 1.0
        ):
            result["issues"].append(key + " 位置或尺寸变化")
        if min(dx, dy) > 1.25:
            clash = {"id": key, "width_pt": round(dx, 2), "height_pt": round(dy, 2)}
            if "alpha" in other:
                ink = _ink(other["alpha"], e["bounds"], bounds)
                baseline = (
                    _ink(other["alpha"], initial[name]["bounds"], bounds)
                    if initial and name in initial
                    else 0
                )
                if ink <= max(2, baseline + 1, 0.005 * w * h):
                    continue
                clash.update(
                    picture=True,
                    visible_area_pt2=round(ink, 2),
                    review="文字外框碰到可见图饰，请按导出图核对笔画",
                )
            result["overlaps"].append(clash)
    result["ok"] = not (result["issues"] or result["overlaps"])
    return result


def probe_length(source, out, spec=None, pages=None, backend="auto", width=1400):
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_isolation import _finish

    source, out = Path(source).resolve(), fresh(out)
    digest = sha(source)
    if backend == "file" or not 480 <= width <= 5000:
        raise ValueError("加字测试须实渲染，导出宽度 480 到 5000")
    deck = structure(source)
    size = (deck.slide_width.pt, deck.slide_height.pt)
    targets = _targets(deck, spec, pages)
    _artwork(source, deck, targets)
    del deck
    gc.collect()
    cases = {}
    with (
        tempfile.TemporaryDirectory(dir=out.parent) as tmp,
        rendering_options(timeout=360, retries=1, measure_text=True),
    ):
        root = Path(tmp)
        stage = root / "growth"
        stage.mkdir()
        backend = render_selected(
            source, stage / "before", width, backend, sorted(targets)
        )
        cases["before"] = [inspect(stage / "before", r, size) for r in targets.values()]
        failed = set()
        for flow in (False, True):
            group = {n: r for n, r in targets.items() if not flow or n in failed}
            if not group:
                break
            for label in ("start", "middle"):
                name = ("wrap-" if flow else "") + label
                trial = root / (name + ".pptx")
                _variant(source, trial, group, label, flow)
                render_selected(trial, stage / name, width, backend, sorted(group))
                cases[name] = [
                    inspect(stage / name, r, size, _records(stage / "before", n))
                    for n, r in group.items()
                ]
                failed.update(r["page"] for r in cases[name] if not r["ok"])
                trial.unlink()
        fits = [
            n
            for n in sorted(failed)
            if all(
                any(r["page"] == n and r["ok"] for r in cases[key])
                for key in ("wrap-start", "wrap-middle")
            )
        ]
        if sha(source) != digest:
            raise ValueError("试改时源文件发生了更改")
        unknown = {
            r["page"] for group in cases.values() for r in group if r.get("unmeasured")
        }
        fits = [n for n in fits if n not in unknown]
        result = {
            "ok": not failed and all(r["ok"] for r in cases["before"]),
            "backend": backend,
            "tests": cases,
            "source_sha256": digest,
            "inserted": [
                {"page": n, "id": v["id"], "characters": len(v["insert"])}
                for n, v in targets.items()
            ],
            "needs_review": sorted(
                failed | unknown | {v["page"] for v in cases["before"] if not v["ok"]}
            ),
            "unmeasured": sorted(unknown),
            "wrap_candidates": fits,
            "insufficient_space": sorted(failed - set(fits) - unknown),
            "next": "对照首行与段中加字后的实图。可自然换行的段落按原位置设 wrap 为 true，单段软断行可用空 breaks 清除。空间不足请调整版面，保留原字号与邻栏。",
        }
        write(stage / "growth.json", result)
        _finish(stage, out)
    return result
