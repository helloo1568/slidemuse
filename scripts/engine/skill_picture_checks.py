"""Picture intent, edit coverage, and edge checks for the visible crop."""

from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape


def large(pic, prs):
    return pic.width * pic.height >= 0.8 * prs.slide_width * prs.slide_height


def classify(pic, prs, text_present, requested=None):
    from pro_probe import key

    name = key(pic).strip().lower()
    if requested:
        role = requested
    elif (
        (
            large(pic, prs)
            and (
                name in {"paper", "canvas", "底纸", "纸纹", "整页底画"}
                or re.search(
                    r"底纹|宣纸底|纸张背景|固定底[图画]|paper texture",
                    pic.name,
                    re.IGNORECASE,
                )
            )
        )
        or name in {"plate", "background", "bg", "backdrop", "底画", "背景", "底图"}
        or re.fullmatch(r"(?:plate|background|bg|背景|底画|底图)[\s_\-]*\d+", name)
    ):
        role = "fixed"
    elif not large(pic, prs):
        role = "replace"
    elif re.search(r"截图|截屏|screenshot|screen shot", pic.name, re.IGNORECASE):
        role = "screenshot"
    elif (
        not text_present
        or "|" not in pic.name
        or re.fullmatch(r"(?:picture|image|图片|图像|图形)\s*\d*", name)
    ):
        role = "unknown"
    else:
        role = "replace"
    return role, {
        "fixed": "固定底画，保留原位",
        "screenshot": "整页截图，不按独立插画计",
        "unknown": "满版图用途未确认，请核对是否含字并指定用途",
        "replace": "",
    }[role]


def options(prs, replacement=None, scope=None):
    """Resolve overrides once, before editing. Reuse identical bytes during isolated exports."""
    from pro_probe import key, shapes

    if isinstance(replacement, dict):
        return replacement

    def image(path):
        data = Path(path).read_bytes()
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        return data

    config = {
        "default": image(replacement) if replacement else None,
        "overrides": {},
        "pictures": {},
    }
    if scope is None:
        return config
    path = Path(scope).resolve()
    entries = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("图片用途表须是非空列表")
    for row in entries:
        if not isinstance(row, dict) or set(row) - {
            "page",
            "id",
            "number",
            "sha256",
            "role",
            "image",
        }:
            raise ValueError("请填写 page、number 或 id、role 和可选的 sha256、image")
        page, name, number, role = (
            row.get(k) for k in ("page", "id", "number", "role")
        )
        if (
            type(page) is not int
            or not 1 <= page <= len(prs.slides)
            or (number is None and not isinstance(name, str))
            or (number is not None and (type(number) is not int or number < 1))
            or role not in ("fixed", "replace", "screenshot")
        ):
            raise ValueError(
                "核对页码、对象编号或名称与图片用途 replace、fixed 或 screenshot"
            )
        targets = [
            p
            for p in shapes(prs.slides[page - 1].shapes)
            if p.shape_type == Shape.PICTURE
            and (p.shape_id == number if number is not None else key(p) == name)
        ]
        if len(targets) != 1:
            raise ValueError(
                f"第 {page} 页 {number or name} 未找到或重复，不能确定换图对象"
            )
        pic = targets[0]
        uid = (page, pic.shape_id)
        if uid in config["overrides"]:
            raise ValueError(f"第 {page} 页图片 {pic.shape_id} 的用途重复")
        if (
            "sha256" in row
            and hashlib.sha256(pic.image.blob).hexdigest() != row["sha256"]
        ):
            raise ValueError(f"第 {page} 页图片 {pic.shape_id} 已变化，请重新核对用途")
        config["overrides"][uid] = role
        if "image" in row:
            if role != "replace" or not isinstance(row["image"], str):
                raise ValueError("只有可换插画可填写试换图片路径")
            config["pictures"][uid] = image(path.parent / row["image"])
    return config


def bindings(prs, config):
    """Write reusable picture roles by physical object number and actual image bytes."""
    from pro_probe import shapes

    rows = []
    for n, page in enumerate(prs.slides, 1):
        objects = list(shapes(page.shapes))
        has_text = any(o.has_text_frame and o.text.strip() for o in objects)
        for obj in objects:
            if obj.shape_type == Shape.PICTURE:
                role = classify(
                    obj, prs, has_text, config["overrides"].get((n, obj.shape_id))
                )[0]
                if role != "unknown":
                    rows.append(
                        {
                            "page": n,
                            "number": obj.shape_id,
                            "role": role,
                            "sha256": hashlib.sha256(obj.image.blob).hexdigest(),
                        }
                    )
    return rows


def choose(pic, digest, page, config, pool, full):
    from pro_probe import key

    data = config["pictures"].get((page, pic.shape_id), config["default"])
    if data:
        if hashlib.sha256(data).hexdigest() == digest:
            raise ValueError(f"第 {page} 页 {key(pic)} 替换图和原图相同")
        return data
    if not full:
        for other, blob in pool.items():
            if other != digest:
                return blob
    # A neutral test tile never imports text from a different page.
    buf = io.BytesIO()
    tile = Image.new("RGB", (96, 54), (27, 55, 77))
    tile.paste((50, 90, 99), (48, 0, 96, 54))
    tile.save(buf, "PNG")
    if hashlib.sha256(buf.getvalue()).hexdigest() == digest:
        buf = io.BytesIO()
        ImageOps.invert(tile).save(buf, "PNG")
    return buf.getvalue()


def visible_crop(pic):
    with Image.open(io.BytesIO(pic.image.blob)) as src:
        src = ImageOps.exif_transpose(src)
        crop = (pic.crop_left, pic.crop_top, 1 - pic.crop_right, 1 - pic.crop_bottom)
        if (
            min(crop) < 0
            or max(crop) > 1
            or crop[0] >= crop[2]
            or crop[1] >= crop[3]
            or pic.rotation
            or pic._element.xpath('./p:spPr/a:xfrm[@flipH="1" or @flipV="1"]')
        ):
            return None
        out = src.crop(tuple(round(v * src.size[i % 2]) for i, v in enumerate(crop)))
        if min(out.size) < 1:
            return None
        return out.convert("RGBA")


def edges(pic, prs):
    """Find long runs of clipped ink against a transparent or nearly uniform surround."""
    from pro_probe import rectangle

    if (
        pic.shape_type != Shape.PICTURE
        or large(pic, prs)
        or pic.rotation
        or pic._element.xpath('./p:spPr/a:prstGeom[@prst!="rect"]|./p:spPr/a:custGeom')
        or pic._element.xpath("ancestor::p:grpSp")
    ):
        return []
    x, y, w, h = rectangle(pic, prs)
    exposed = [x, y, 1 - x - w, 1 - y - h]
    if max(exposed) <= 0.004:
        return []
    try:
        im = visible_crop(pic)
    except (OSError, ValueError, NotImplementedError):
        return []
    if im is None or min(im.size) < 24:
        return []
    a = np.asarray(im)
    rim = np.vstack([a[:, 0], a[0], a[:, -1], a[-1]])
    bg = np.median(rim, axis=0)
    if bg[3] < 50:

        def ink(p):
            return p[:, 3] > 100
    elif (np.max(abs(rim - bg), axis=1) < 24).mean() >= 0.74:

        def ink(p):
            return (np.max(abs(p[:, :3] - bg[:3]), axis=1) > 42) & (p[:, 3] > 100)
    else:
        return []
    results = []
    for side, margin, line in zip(
        "左上右下", exposed, (a[:, 0], a[0], a[:, -1], a[-1])
    ):
        if margin <= 0.004:
            continue
        points = np.flatnonzero(np.diff(np.r_[False, ink(line), False]))
        lengths = points[1::2] - points[::2]
        if len(lengths) and lengths.max() >= max(9, 0.05 * len(line)):
            n = int(np.argmax(lengths))
            results.append(
                {
                    "side": side,
                    "first": int(points[n * 2]),
                    "pixels": int(lengths[n]),
                    "fraction": round(float(lengths[n] / len(line)), 4),
                }
            )
    return results


def crop_warnings(slide, prs):
    from pro_probe import key

    issues = []
    for pic in slide.shapes:
        if pic.shape_type != Shape.PICTURE:
            continue
        risks = edges(pic, prs)
        if risks:
            issues.append(
                {
                    "id": key(pic),
                    "shape_id": pic.shape_id,
                    "edges": risks,
                    "media": hashlib.sha256(pic.image.blob).hexdigest(),
                }
            )
    return issues


def readability(slide, prs, pic):
    from pro_probe import key, rectangle
    from skill_contrast import choose_ink, fonts_for, region_for, text_area

    if pic._element.xpath("ancestor::p:grpSp"):
        return {"status": "review", "reason": "组合变换需看实际放映", "items": []}
    try:
        img = visible_crop(pic)
    except (OSError, ValueError, NotImplementedError):
        img = None
    if img is None or img.getchannel("A").getextrema()[0] < 255:
        return {
            "status": "review",
            "reason": "旋转、透明或特殊裁切，需核对合成画面",
            "items": [],
        }
    items = []
    on_top = False
    for shape in slide.shapes:
        if shape.shape_id == pic.shape_id:
            on_top = True
            continue
        if not on_top or not shape.has_text_frame or not shape.text.strip():
            continue
        area = text_area(rectangle(pic, prs), rectangle(shape, prs))
        if not area:
            continue
        fonts = fonts_for(shape)
        item = {"id": key(shape), "status": "review"}
        if fonts:
            ink = tuple(bytes.fromhex(fonts[0].get("val")))
            best, score, alt = choose_ink(region_for(img, area), ink)
            item.update(score=score, status="ok" if score >= 4.5 else "low")
            if score < 4.5 and alt >= 4.5:
                item["suggested_ink"] = bytes(best).hex().upper()
        items.append(item)
    states = {v["status"] for v in items}
    status = (
        "low"
        if "low" in states
        else "review"
        if "review" in states or not states
        else "ok"
    )
    return {"status": status, "items": items, "threshold": 4.5}


def summarize(pages, warnings):
    counts = {"total": 0, "replaced": 0, "verified": 0, "skipped": 0, "unknown": 0}
    checks = []
    for page in pages:
        edits = {tuple(r["object"]): r for r in page["edits"]}
        for pic in page.get("pictures", []):
            counts["total"] += 1
            row = edits.get(tuple(pic["object"]))
            if not row:
                counts["skipped"] += 1
                counts["unknown"] += int(pic["role"] == "unknown")
                continue
            counts["replaced"] += 1
            pic["verified"] = bool(row.get("verified") and row.get("visible_verified"))
            counts["verified"] += int(pic["verified"])
            if "readability" in pic:
                result = pic["readability"]["status"]
                checks.append(result)
                if result != "ok":
                    warnings.append(
                        f"第 {page['page']} 页 {pic['object'][1]} 已试换，需另看底图上的文字对比度"
                    )
    counts["full_page_readability"] = {
        k: checks.count(k) for k in ("ok", "low", "review")
    }
    return counts
