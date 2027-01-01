"""Absolute, ordered style changes on an isolated copy of an existing presentation."""

from __future__ import annotations

import gc
import math
import re
import tempfile
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

import skill_navigation as nav
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from pro_common import fresh, get, sha, write
from pro_probe import key, shapes
from skill_package import font_parts, patch_package, rels, slide_paths, structure, xml


def kind(s):
    if s.shape_type == Shape.PICTURE:
        return "picture"
    if s.has_text_frame and s.text.strip():
        return "text"
    if s.shape_type == Shape.GROUP:
        return "group"
    return "shape"


def inventory(source):
    deck = structure(source)
    result = []
    with ZipFile(source) as archive:
        order = slide_paths(archive)
        for n, slide in enumerate(deck.slides, 1):
            path = order[n - 1]
            refs = xml(archive.read(rels(path)))
            objects = []
            for obj in shapes(slide.shapes):
                row = {
                    "id": key(obj),
                    "number": obj.shape_id,
                    "kind": kind(obj),
                    "box_pt": [
                        round(getattr(obj, k) / 12700, 2)
                        for k in ("left", "top", "width", "height")
                    ],
                    "rotation": obj.rotation,
                    "link": nav.current(obj, path, refs, order),
                }
                if obj.has_text_frame and obj.text:
                    row["text"] = obj.text
                objects.append(row)
            result.append({"page": n, "objects": objects})
    return {"pages": result, "sha256": sha(source)}


def _num(value, low, high):
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or not low <= value <= high
    ):
        raise ValueError(f"设置值应在 {low} 到 {high} 之间")
    return value


def _rgb(value):
    if not isinstance(value, str) or not re.fullmatch("#?[0-9A-Fa-f]{6}", value):
        raise ValueError("颜色要用六位 RGB 值")
    return value.lstrip("#").upper()


def _color(node, value):
    from pptx.dml.color import RGBColor

    node.fill.solid()
    node.fill.fore_color.rgb = RGBColor.from_string(_rgb(value))


def _mask(obj, style):
    if style not in ("ellipse", "rect"):
        raise ValueError("照片形状只接受 ellipse 或 rect")
    paths = obj._element.xpath("./p:spPr/a:prstGeom")
    if len(paths) != 1 or paths[0].get("prst") not in ("ellipse", "rect"):
        raise ValueError("不能自动覆盖自定义图形或蒙版")
    paths[0].set("prst", style)


def _gradient(node, colors):
    if not isinstance(colors, list) or not 2 <= len(colors) <= 12:
        raise ValueError("渐变使用 2 到 12 个颜色值")
    fill = node.find(qn("a:gradFill"))
    if fill is None:
        raise ValueError("只修改已有渐变，请核对文字或形状的色标")
    stops = fill.find(qn("a:gsLst"))
    if stops is None or len(stops) != len(colors):
        raise ValueError("渐变颜色数应等于现有色标数，以保留位置与透明度")
    for stop, color in zip(stops, colors):
        if len(stop) != 1 or stop[0].tag != qn("a:srgbClr"):
            raise ValueError("渐变使用主题色，请先核对待修改范围")
        stop[0].set("val", _rgb(color))


def _paint_text(prop, color):
    for tag in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"):
        old = prop.find(qn("a:" + tag))
        if old is not None:
            prop.remove(old)
    fill = OxmlElement("a:solidFill")
    ink = OxmlElement("a:srgbClr")
    ink.set("val", _rgb(color))
    fill.append(ink)
    prop.insert(1 if prop.find(qn("a:ln")) is not None else 0, fill)


def _breaks(frame, offsets):
    if (
        not isinstance(offsets, list)
        or len(frame.paragraphs) != 1
        or any(type(v) is not int for v in offsets)
        or sorted(set(offsets)) != offsets
    ):
        raise ValueError("断行用单段内递增的字符位置，空列表表示自动换行")
    p = frame.paragraphs[0]
    raw = "".join(r.text for r in p.runs)
    if any(v < 1 or v >= len(raw) for v in offsets) or p._p.xpath("./a:fld"):
        raise ValueError("断行位置超出段落或段内有动态字段")
    runs = [deepcopy(r._r) for r in p.runs]
    for node in p._p.xpath("./a:r|./a:br"):
        p._p.remove(node)
    pos = 0
    for run in runs:
        text = run.find(qn("a:t")).text or ""
        stops = [v - pos for v in offsets if pos < v < pos + len(text)] + [len(text)]
        start = 0
        for end in stops:
            piece = deepcopy(run)
            piece.find(qn("a:t")).text = text[start:end]
            p._p.insert_element_before(piece, "a:endParaRPr")
            if pos + end in offsets:
                p._p.insert_element_before(OxmlElement("a:br"), "a:endParaRPr")
            start = end
        pos += len(text)


def _text(obj, values, faces):
    if kind(obj) != "text":
        raise ValueError(key(obj) + " 不是独立文字，请核对选择范围")
    frame = obj.text_frame
    if "breaks" in values:
        _breaks(frame, values["breaks"])
    if "wrap" in values:
        if not isinstance(values["wrap"], bool):
            raise ValueError("wrap 应为布尔值")
        frame.word_wrap = values["wrap"]
    if "vertical" in values:
        from skill_stability import vertical

        if values["vertical"] is not True:
            raise ValueError("vertical 仅用于已核实的单列中文题签")
        if not all(len(p.text) == 1 for p in frame.paragraphs):
            vertical(obj, obj.text)
    if "font" in values:
        from pro_type import canonical
        from skill_font_embed import choose_face

        family = canonical(values["font"])
        face = choose_face(
            family, False, False, obj.text.replace("\v", "").replace("\n", "")
        )
        if face is None or face.skip:
            raise ValueError(f"{key(obj)} 字形不全或不能嵌入，请用 font-check 检查")
        faces.add(face)
    if "color" in values and "gradient" in values:
        raise ValueError("同一次不能同时设置纯色和渐变")
    for p in frame.paragraphs:
        if "line_spacing_pt" in values:
            p.line_spacing = Pt(_num(values["line_spacing_pt"], 1, 1600))
        if "line_spacing" in values:
            p.line_spacing = float(_num(values["line_spacing"], 0.5, 4))
        if set(values) & {"font", "font_pt", "tracking_pt", "color"}:
            props = [p._p.get_or_add_pPr().get_or_add_defRPr()]
            props.extend(r._r.get_or_add_rPr() for r in p.runs)
            props.extend(p._p.xpath("./a:endParaRPr|./a:br/a:rPr"))
            for prop in props:
                if "font_pt" in values:
                    prop.set("sz", str(round(_num(values["font_pt"], 1, 1600) * 100)))
                if "tracking_pt" in values:
                    prop.set(
                        "spc", str(round(_num(values["tracking_pt"], -40, 100) * 100))
                    )
                if "font" in values:
                    for name in ("latin", "ea"):
                        node = prop.find(qn("a:" + name))
                        if node is None:
                            node = OxmlElement("a:" + name)
                            prop.insert_element_before(
                                node,
                                "a:ea",
                                "a:cs",
                                "a:sym",
                                "a:hlinkClick",
                                "a:hlinkMouseOver",
                                "a:extLst",
                            )
                        node.set("typeface", face.family)
                if "color" in values:
                    _paint_text(prop, values["color"])
    if "gradient" in values:
        props = obj._element.xpath("./p:txBody//a:gradFill/..")
        if not props:
            raise ValueError(key(obj) + " 未发现文字渐变")
        for prop in props:
            _gradient(prop, values["gradient"])


def apply_values(obj, values, faces, deck):
    text_options = {
        "font",
        "font_pt",
        "tracking_pt",
        "line_spacing",
        "line_spacing_pt",
        "color",
        "wrap",
        "breaks",
        "gradient",
        "vertical",
    }
    if (
        not isinstance(values, dict)
        or not values
        or values.keys()
        - text_options
        - {
            "left_pt",
            "top_pt",
            "width_pt",
            "height_pt",
            "rotation",
            "crop",
            "mask",
            "fill",
        }
    ):
        raise ValueError("修改项为空或字段未识别")
    if "line_spacing" in values and "line_spacing_pt" in values:
        raise ValueError("行距请选择磅数或倍数其中一种")
    geo = False
    for field in ("left", "top", "width", "height"):
        if field + "_pt" in values:
            setattr(
                obj,
                field,
                Pt(
                    _num(
                        values[field + "_pt"],
                        0 if field in ("left", "top") else 0.1,
                        10000,
                    )
                ),
            )
            geo = True
    if geo and (
        obj._element.xpath("ancestor::p:grpSp")
        or obj.left + obj.width > deck.slide_width + 1
        or obj.top + obj.height > deck.slide_height + 1
    ):
        raise ValueError("组合内坐标或对象越界，请复核原稿位置")
    if "rotation" in values:
        obj.rotation = _num(values["rotation"], -360, 360)
    if "fill" in values:
        if not hasattr(obj, "fill"):
            raise ValueError("该对象不支持填色")
        _color(obj, values["fill"])
    if "mask" in values or "crop" in values:
        if kind(obj) != "picture":
            raise ValueError("取景和裁切只用于图片")
        if "mask" in values:
            _mask(obj, values["mask"])
        if "crop" in values:
            crop = values["crop"]
            if (
                not isinstance(crop, list)
                or len(crop) != 4
                or not all(0 <= _num(v, 0, 0.999) < 1 for v in crop)
                or crop[0] + crop[2] >= 1
                or crop[1] + crop[3] >= 1
            ):
                raise ValueError("取景用左、上、右、下四边的裁去比例，须保留可见画面")
            for name, v in zip(("left", "top", "right", "bottom"), crop):
                setattr(obj, "crop_" + name, v)
    if text_options.intersection(values):
        _text(obj, values, faces)


def _pages(nums, count):
    if (
        not isinstance(nums, list)
        or not all(type(n) is int and 1 <= n <= count for n in nums)
        or len(nums) != len(set(nums))
    ):
        raise ValueError("请核实页码，页数从 1 起，每页只填一次")
    return set(nums)


def matches(obj, where):
    if "kind" in where and where["kind"] != kind(obj):
        return False
    if "prefix" in where and not key(obj).startswith(where["prefix"]):
        return False
    if "ids" in where and key(obj) not in where["ids"]:
        return False
    return not (
        "text" in where and (not obj.has_text_frame or obj.text != where["text"])
    )


def revise(deck, rules, omitted):
    if not isinstance(rules, list):
        raise ValueError("rules 应为列表")  # noqa: TRY004 - invalid JSON field, reported as a validation error
    faces = set()
    matched = []
    for pos, rule in enumerate(rules, 1):
        if not isinstance(rule, dict) or set(rule) != {"where", "set"}:
            raise ValueError("每条规则都要指定 where 和 set")
        w = rule["where"]
        if (
            not isinstance(w, dict)
            or not w
            or set(w) - {"pages", "ids", "prefix", "kind", "text"}
            or (
                "ids" in w
                and (
                    not isinstance(w["ids"], list)
                    or not all(isinstance(i, str) and i for i in w["ids"])
                )
            )
            or any(
                k in w and (not isinstance(w[k], str) or not w[k])
                for k in ("prefix", "kind", "text")
            )
        ):
            raise ValueError("请用 pages、ids、prefix、kind、text 指定对象")
        pages = _pages(
            w.get("pages", list(range(1, len(deck.slides) + 1))), len(deck.slides)
        )
        count = 0
        for n in sorted(pages - omitted):
            found = [o for o in shapes(deck.slides[n - 1].shapes) if matches(o, w)]
            if "ids" in w and sorted(w["ids"]) != sorted(key(o) for o in found):
                raise ValueError(f"第 {n} 页对象名重复或缺失，请核对 ids")
            for obj in found:
                apply_values(obj, rule["set"], faces, deck)
                count += 1
                matched.append(
                    {"rule": pos, "page": n, "id": key(obj), "number": obj.shape_id}
                )
        if not count and pages - omitted:
            raise ValueError(f"第 {pos} 条规则没有匹配对象")
    return faces, matched


def _content(deck):
    return [
        [
            (
                s.shape_id,
                key(s),
                s.text.replace("\v", "").replace("\n", "") if s.has_text_frame else "",
            )
            for s in shapes(sl.shapes)
        ]
        for sl in deck.slides
    ]


def run(args):
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_isolation import _finish

    src, out = Path(args.source).resolve(), fresh(args.out)
    before = sha(src)
    data = get(args.spec)
    if args.cmd == "chapter-links":
        data = {"navigation": data}
    if (
        not isinstance(data, dict)
        or data.keys() - {"rules", "navigation"}
        or not (data.get("rules") or data.get("navigation"))
    ):
        raise ValueError("请指定批量规则或交互目录配置")
    deck = structure(src)
    original = _content(deck)
    initial = [sha_bytes(s.part.blob) for s in deck.slides]
    skip = _pages(args.except_pages or [], len(deck.slides))
    faces, matched = revise(deck, data.get("rules", []), skip)
    with ZipFile(src) as archive:
        paths = slide_paths(archive)
        updates = font_parts(archive, faces)
        links = {}
        if data.get("navigation"):
            links, changed, refs = nav.apply(deck, data["navigation"], archive, paths)
            if skip.intersection(changed):
                raise ValueError("目录需要修改被排除的页面，请分开处理目录和样式")
            updates.update(refs)
        affected = []
        for i, sl in enumerate(deck.slides, 1):
            if sha_bytes(sl.part.blob) != initial[i - 1]:
                if i in skip:
                    raise ValueError("排除的页面意外变化")
                updates[paths[i - 1]] = sl.part.blob
                affected.append(i)
    del deck
    gc.collect()
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "change"
        stage.mkdir()
        copy = stage / "修改副本.pptx"
        patch_package(src, copy, updates)
        reopened = structure(copy)
        if _content(reopened) != original:
            raise ValueError("重开后发现文字、对象或顺序变化，已停止")
        with ZipFile(copy) as archive:
            if paths != slide_paths(archive):
                raise ValueError("页序有变化")
            targets = nav.verify(reopened, links, archive, paths)
        del reopened
        gc.collect()
        errors = []
        warnings = []
        hosts = {}
        if args.backend != "file" and affected:
            _num(args.width, 480, 5000)
            with rendering_options(timeout=300, retries=1, measure_text=True):
                try:
                    hosts["before"] = render_selected(
                        src, stage / "before", args.width, args.backend, affected
                    )
                    hosts["after"] = render_selected(
                        copy, stage / "after", args.width, hosts["before"], affected
                    )
                    for page in affected:
                        risks = {}
                        for name in ("before", "after"):
                            metrics = stage / name / f"{page:03}.layout.json"
                            if not metrics.is_file():
                                warnings.append(
                                    f"第 {page} 页 {name} 未取得文字实测，需对照两张导出图"
                                )
                                continue
                            rows = get_layout(metrics)
                            risks[name] = {
                                r["element_id"]: max(
                                    r["content_height_pt"] - r["available_height_pt"],
                                    r["content_width_pt"] - r["available_width_pt"],
                                )
                                for r in rows
                                if r["status"] == "measured"
                            }
                        if "after" not in risks:
                            continue
                        for ident, size in risks["after"].items():
                            if size <= 1.5:
                                continue
                            if size > risks.get("before", {}).get(ident, 0) + 0.5:
                                errors.append(
                                    f"第 {page} 页 {ident} 文字比可用尺寸多 {size:.1f} 磅"
                                )
                            else:
                                warnings.append(
                                    f"第 {page} 页 {ident} 原稿已有文字越框，请对照导出图"
                                )
                except (OSError, RuntimeError, ValueError) as exc:
                    errors.append(str(exc))
        if affected:
            from skill_preview import showing, thumbnail

            first = showing(copy)
            if first in affected:
                if hosts.get("after"):
                    thumbnail(copy, stage / "after" / f"{first:03}.png")
                else:
                    warnings.append(
                        "放映首页有改动，尚未实渲染，内嵌预览需通过 refresh-preview 更新"
                    )
        if before != sha(src):
            raise ValueError("原稿在执行时变化")
        result = {
            "original_sha256": before,
            "copy_sha256": sha(copy),
            "matched": matched,
            "changed_pages": affected,
            "preserved_pages": [
                i for i in range(1, len(paths) + 1) if i not in affected
            ],
            "links": targets,
            "faces": sorted(f.family for f in faces),
            "hosts": hosts,
            "errors": errors,
            "warnings": warnings,
            "ok": not errors,
            "note": "重开核对文字、对象和链接目标。复用原稿与规则，加 --except-pages 可保留指定页的原设置。",
        }
        write(stage / "changes.json", result)
        _finish(stage, out)
    return result


def sha_bytes(data):
    import hashlib

    return hashlib.sha256(data).digest()


def get_layout(file):
    import json

    return json.loads(Path(file).read_text("utf-8-sig"))["items"]
