"""Lift reviewed foregrounds and editable paths from a single picture in a native PPTX."""

from __future__ import annotations

import hashlib
import io
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from pro_common import child, fresh, get, safe_id, sha, write
from pro_probe import key, replace_picture, shapes


def picture(prs, page, identifier):
    if type(page) is not int or not 1 <= page <= len(prs.slides):
        raise ValueError("页码应在原稿范围内")
    slide = prs.slides[page - 1]
    found = [o for o in slide.shapes if key(o) == identifier]
    if len(found) != 1 or found[0].shape_type != Shape.PICTURE:
        raise ValueError("找不到唯一的独立图片 " + identifier)
    return slide, found[0]


def png(data):
    stream = io.BytesIO()
    Image.fromarray(data).save(stream, format="PNG", compress_level=4)
    return stream.getvalue()


def points(raw, size, minimum):
    p = np.asarray(raw, dtype=float)
    if (
        p.ndim != 2
        or p.shape[1] != 2
        or len(p) < minimum
        or not np.isfinite(p).all()
        or p.min() < 0
        or np.any(p > size)
    ):
        raise ValueError("轮廓坐标应在原图范围内")
    return p


def mask_for(item, rgb, origin):
    """Contours can have holes. Thin rails and cables need separate strokes."""
    mask = np.zeros(rgb.shape[:2], np.uint8)
    h, w = mask.shape

    def local(raw, minimum):
        p = points(raw, origin + [w, h], minimum) - origin
        if p.min() < 0:
            raise ValueError("图件超出所选照片")
        return np.rint(p).astype("int32")

    for field, alpha in (("polygons", 255), ("holes", 0)):
        for path in item.get(field, []):
            cv2.fillPoly(mask, [local(path, 3)], alpha, lineType=cv2.LINE_AA)
    for thickness, path in item.get("strokes", []):
        if not 1 <= thickness <= 40:
            raise ValueError("线宽超出范围")
        cv2.polylines(mask, [local(path, 2)], False, 255, thickness, cv2.LINE_AA)
    for threshold, path in item.get("highlights", []):
        roi = np.zeros_like(mask)
        cv2.fillPoly(roi, [local(path, 3)], 255)
        bright = (rgb.max(axis=2) >= threshold).astype("uint8")
        keep = (roi > 0) & (cv2.dilate(bright, np.ones((3, 3), np.uint8)) > 0)
        mask[keep] = 255
    if np.count_nonzero(mask) < 12 or mask.mean() > 0.80 * 255:
        raise ValueError(item["id"] + " 缺少可靠的前景轮廓")
    return mask


def path_data(item, size):
    """A path begins with a point followed by straight or cubic Bézier segments."""
    path = item["path"]
    if len(path) < 2 or len(path[0]) != 2 or any(len(s) not in (2, 6) for s in path):
        raise ValueError("路径需要起点和有效的直线或三次曲线")
    controls = [points(np.reshape(s, (-1, 2)), size, 1) for s in path]
    samples = [controls[0]]
    t = np.linspace(0, 1, 40)[1:, None]
    for seg in controls[1:]:
        if len(seg) == 1:
            samples.append(seg)
        else:
            p = samples[-1][-1]
            a, b, c = seg
            samples.append(
                (1 - t) ** 3 * p
                + 3 * (1 - t) ** 2 * t * a
                + 3 * (1 - t) * t * t * b
                + t**3 * c
            )
    return controls, np.vstack(samples)


def native_path(slide, item, controls, sx, sy):
    # Store real drawing commands so PowerPoint's Edit Points and fill controls work.
    coords = np.vstack(controls)
    lo = coords.min(axis=0)
    extent = np.maximum(1, coords.max(axis=0) - lo)
    outline = item["kind"] == "leader"
    builder = slide.shapes.build_freeform(0, 0)
    builder.add_line_segments([(100, 0), (100, 100)], close=not outline)
    obj = builder.convert_to_shape()
    obj.left, obj.top = (round(v) for v in lo * [sx, sy])
    obj.width, obj.height = (round(v) for v in extent * [sx, sy])
    geom = obj._element.spPr.xpath("./a:custGeom/a:pathLst/a:path")[0]
    geom.clear()
    geom.set("w", str(obj.width))
    geom.set("h", str(obj.height))
    for idx, seg in enumerate(controls):
        tag = "a:moveTo" if idx == 0 else "a:lnTo" if len(seg) == 1 else "a:cubicBezTo"
        command = OxmlElement(tag)
        for x, y in np.rint((seg - lo) * [sx, sy]).astype(int):
            pt = OxmlElement("a:pt")
            pt.set("x", str(x))
            pt.set("y", str(y))
            command.append(pt)
        geom.append(command)
    color = item["color"].lstrip("#")
    if outline:
        geom.set("fill", "none")
        obj.fill.background()
        obj.line.color.rgb = RGBColor.from_string(color)
        obj.line.width = Pt(float(item["width_pt"]))
        end = OxmlElement("a:tailEnd")
        end.set("type", "oval")
        obj._element.spPr.get_or_add_ln().append(end)
    else:
        geom.append(OxmlElement("a:close"))
        obj.fill.solid()
        obj.fill.fore_color.rgb = RGBColor.from_string(color)
        obj.line.fill.background()
    props = obj._element.spPr
    effects = OxmlElement("a:effectLst")
    if item.get("glow_pt"):
        glow = OxmlElement("a:glow")
        glow.set("rad", str(Pt(item["glow_pt"])))
        tone = OxmlElement("a:srgbClr")
        tone.set("val", item.get("glow_color", color).lstrip("#"))
        alpha = OxmlElement("a:alpha")
        alpha.set("val", "80000")
        tone.append(alpha)
        glow.append(tone)
        effects.append(glow)
    props.append(effects)
    return obj


def split_picture(source, plan_path, out):
    source, plan_path = Path(source), Path(plan_path)
    out = fresh(out)
    plan = get(plan_path)
    prs = Presentation(source)
    slide, base = picture(prs, plan["page"], plan["picture"])
    if base.rotation or any(
        [
            base.crop_left,
            base.crop_top,
            base.crop_right,
            base.crop_bottom,
            base._element.xpath("./p:spPr/a:xfrm[@flipH='1' or @flipV='1']"),
        ]
    ):
        raise ValueError("请按未旋转、未裁切的图件测量轮廓")
    raw = base.image.blob
    if hashlib.sha256(raw).hexdigest() != plan["image_sha256"]:
        raise ValueError("轮廓与图片不匹配，请重新核对")
    with Image.open(io.BytesIO(raw)) as im:
        if ("A" in im.getbands() or "transparency" in im.info) and im.convert(
            "RGBA"
        ).getchannel("A").getextrema()[0] < 255:
            raise ValueError("请从不透明原图分离前景，避免丢失已有透明轮廓")
        pixels = np.asarray(im.convert("RGB"))
        w, h = im.size
    sx = prs.slide_width / plan["canvas"][0]
    sy = prs.slide_height / plan["canvas"][1]
    origin = np.rint([base.left / sx, base.top / sy]).astype(int)
    if abs(base.width / sx - w) > 1 or abs(base.height / sy - h) > 1:
        raise ValueError("图件和测量画布的比例不一致")
    clean = None
    if plan.get("underlay"):
        donor = child(plan_path.parent, plan["underlay"])
        if sha(donor) != plan["underlay_sha256"]:
            raise ValueError("补景参考已改变")
        with Image.open(donor) as im:
            if abs(im.width * h / (im.height * w) - 1) > 0.025:
                raise ValueError("补景参考与原图宽高比不符")
            clean = np.asarray(
                im.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
            )
    reserved = {key(o) for o in shapes(slide.shapes)}
    source_id = sha(source)
    marks = np.zeros((h, w), np.uint8)
    clear = marks.copy()
    vectors = {}
    parts = plan["parts"]
    if not parts:
        raise ValueError("请选择独立图件")
    for item in parts:
        k = safe_id(item["id"])
        if k in reserved:
            raise ValueError("图件编号重复 " + k)
        reserved.add(k)
        kind = item["kind"]
        if kind == "picture":
            continue
        if kind not in {"arrow", "leader"}:
            raise ValueError("未知拆分类型 " + kind)
        controls, path = path_data(item, plan["canvas"])
        vectors[k] = controls
        local = np.rint(path - origin).astype("int32")
        if np.any(local < 0) or np.any(local > [w, h]):
            raise ValueError("路径超出图片")
        if kind == "leader":
            cv2.polylines(marks, [local], False, 255, 5)
            cv2.circle(marks, tuple(local[-1]), 6, 255, -1)
        else:
            cv2.fillPoly(clear, [local], 255)
            cv2.polylines(clear, [local], True, 255, 10)
    # Remove crossing leaders before lifting the foreground objects.
    foreground = (
        cv2.inpaint(pixels, marks, 4, cv2.INPAINT_NS) if marks.any() else pixels
    )
    prev = base._element
    receipts = []
    for item in parts:
        k = item["id"]
        if k in vectors:
            obj = native_path(slide, item, vectors[k], sx, sy)
        else:
            alpha = mask_for(item, foreground, origin)
            x, y, u, v = cv2.boundingRect(alpha)
            crop = np.s_[y : y + v, x : x + u]
            rgba = np.dstack([foreground[crop], alpha[crop]])
            rgba[rgba[:, :, 3] == 0, :3] = 0
            blob = png(rgba)
            obj = slide.shapes.add_picture(
                io.BytesIO(blob),
                round((origin[0] + x) * sx),
                round((origin[1] + y) * sy),
                round(u * sx),
                round(v * sy),
            )
            clear = cv2.max(clear, alpha)
        prev.addnext(obj._element)
        prev = obj._element
        obj.name = k + " | " + item.get("name", k)
        receipts.append({"id": k, "kind": item["kind"], "shape_id": obj.shape_id})
    for polygon in plan.get("extra_clear", []):
        poly = points(polygon, plan["canvas"], 3) - origin
        if np.any(poly < 0) or np.any(poly > [w, h]):
            raise ValueError("补景范围越界")
        cv2.fillPoly(clear, [np.rint(poly).astype("int32")], 255)
    # Limit donor use to the reviewed footprints and their antialiased edge.
    weight = cv2.GaussianBlur(cv2.dilate(clear, np.ones((5, 5), np.uint8)), (5, 5), 1)
    feather = int(plan.get("blend_px", 0))
    if not 0 <= feather <= 32:
        raise ValueError("补景过渡距离应在 0 到 32 像素之间")
    if feather:
        distance = cv2.distanceTransform((weight == 0).astype("uint8"), cv2.DIST_L2, 5)
        weight = np.maximum(
            weight,
            np.clip(255 - (distance + 1) * 255 / (feather + 1), 0, 255).astype("uint8"),
        )
    f = weight.astype("float32")[:, :, None] / 255
    if clean is None:
        from pro_layer import complete_patch
        from skill_edit import repair_background

        clean, _ = repair_background(
            foreground, (weight > 0).astype("uint8"), complete_patch
        )
    ground = np.rint(f * clean + (1 - f) * foreground).astype("uint8")
    outside = (weight == 0) & (marks == 0)
    if not np.array_equal(pixels[outside], ground[outside]):
        raise ValueError("补景改变了选区以外的画面")
    replace_picture(base, png(ground))
    if plan.get("background_name"):
        base.name = plan["picture"] + " | " + plan["background_name"]
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "split"
        stage.mkdir()
        result = stage / "layered.pptx"
        prs.save(result)
        saved = Presentation(result)
        actual = {key(o): o for o in saved.slides[plan["page"] - 1].shapes}
        for row in receipts:
            o = actual[row["id"]]
            if o.shape_id != row["shape_id"] or (o.shape_type == Shape.PICTURE) != (
                row["kind"] == "picture"
            ):
                raise ValueError("保存后图层不符 " + row["id"])
        if sha(source) != source_id:
            raise ValueError("源文件已更改")
        report = {
            "file": str(out / result.name),
            "can_deliver": False,
            "rendered": False,
            "repair": "supplied" if plan.get("underlay") else "local",
            "source_sha256": source_id,
            "result_sha256": sha(result),
            "page": plan["page"],
            "objects": receipts,
            "unchanged_pixels_outside_mask": True,
            "fill_fraction": round(float((weight > 0).mean()), 5),
        }
        write(stage / "split.json", report)
        stage.rename(out)
    return report
