"""Check the exported slides independently of the Scene authoring file."""

from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageOps, ImageStat
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pptx.shapes.group import GroupShape


def inventory(shapes):
    for shape in shapes:
        yield shape
        if isinstance(shape, GroupShape):
            yield from inventory(shape.shapes)


def check_promises(slide, plan):
    # Slidemuse PPT's Scene exporter names shapes "<element ID> | <description>".
    by_id = {}
    for shape in inventory(slide.shapes):
        by_id.setdefault(shape.name.split(" | ", 1)[0], []).append(shape)
    results = {}
    for item in plan["elements"]:
        if item.get("separate_asset") is not True or item.get("kind") != "image":
            continue
        key = item["id"]
        found = by_id.get(key, [])
        if not found:
            status = "missing_id"
        elif len(found) > 1:
            status = "ambiguous_id"
        elif found[0].shape_type == Shape.PICTURE:
            status = "picture_found"
        elif found[0].shape_type == Shape.GROUP:
            status = (
                "review_group"
                if any(
                    s.shape_type == Shape.PICTURE for s in inventory(found[0].shapes)
                )
                else "review_type"
            )
        else:
            status = "review_type"
        results[key] = status
    return results


def visible_image(pic):
    if pic.rotation or pic._element.xpath(
        './p:spPr/a:xfrm[@flipH="1" or @flipV="1" or @flipH="true" or @flipV="true"]'
    ):
        return None
    if pic._element.xpath(
        './p:blipFill/a:blip/a:* | ./p:spPr/a:prstGeom[@prst!="rect" and @prst!="roundRect"]'
        " | ./p:spPr/a:custGeom | ./p:blipFill/a:tile"
    ):
        return None
    with Image.open(BytesIO(pic.image.blob)) as original:
        image = ImageOps.exif_transpose(original).convert("RGBA")
    x1, y1 = pic.crop_left, pic.crop_top
    x2, y2 = 1 - pic.crop_right, 1 - pic.crop_bottom
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        return None
    w, h = image.size
    image = image.crop((round(w * x1), round(h * y1), round(w * x2), round(h * y2)))
    if pic._element.xpath('./p:spPr/a:prstGeom[@prst="roundRect"]'):
        # Only compare the interior, independent of the PowerPoint corner radius.
        w, h = image.size
        dx, dy = round(w * 0.16), round(h * 0.16)
        mask = Image.new("L", image.size)
        mask.paste(255, (dx, dy, w - dx, h - dy))
        image.putalpha(ImageChops.darker(image.getchannel("A"), mask))
    return image


def direct_compare(base, bg, picture):
    fg = visible_image(picture)
    if fg is None:
        return {"status": "unsupported"}
    x = round((picture.left - bg.left) * base.width / bg.width)
    y = round((picture.top - bg.top) * base.height / bg.height)
    w = round(picture.width * base.width / bg.width)
    h = round(picture.height * base.height / bg.height)
    if min(w, h, *fg.size) < 12 or w > 2 * base.width or h > 2 * base.height:
        return {"status": "scale_skipped"}
    rect = max(x, 0), max(y, 0), min(x + w, base.width), min(y + h, base.height)
    if rect[2] <= rect[0] or rect[3] <= rect[1]:
        return {"status": "off_background"}
    fg = fg.resize((w, h)).crop((rect[0] - x, rect[1] - y, rect[2] - x, rect[3] - y))
    under = base.crop(rect)
    mask = ImageChops.darker(fg.getchannel("A"), under.getchannel("A")).point(
        lambda v: 255 if v >= 240 else 0
    )
    if mask.histogram()[255] < 256:
        return {"status": "too_little_opaque_detail"}
    # Compare the effect of removing the picture, ignoring its transparent padding.
    fg, under = fg.convert("RGB"), under.convert("RGB")
    spread = max(ImageStat.Stat(fg, mask).stddev)
    if spread < 12:
        return {"status": "low_contrast"}
    diff = ImageStat.Stat(ImageChops.difference(fg, under), mask)
    error = max(diff.rms)
    result = {
        "status": "review_duplicate" if error < min(10, spread * 0.2) else "no_match",
        "max_channel_rmse": round(error, 2),
        "contrast": round(spread, 2),
    }
    # Compression and placement rounding change fine edges. For opaque photos only,
    # compare lower-frequency detail within one pixel of the mapped position.
    if (
        result["status"] == "no_match"
        and min(fg.size) >= 64
        and mask.getextrema() == (255, 255)
    ):
        target = fg.crop((1, 1, fg.width - 1, fg.height - 1))
        target.thumbnail((96, 96), Image.Resampling.BOX)
        variation = max(ImageStat.Stat(target).stddev)
        if variation >= 12:
            distances = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    box = (1 + dx, 1 + dy, under.width - 1 + dx, under.height - 1 + dy)
                    sample = under.crop(box).resize(target.size, Image.Resampling.BOX)
                    distances.append(
                        (
                            max(
                                ImageStat.Stat(
                                    ImageChops.difference(target, sample)
                                ).rms
                            ),
                            dx,
                            dy,
                        )
                    )
            best, dx, dy = min(distances)
            if best < min(8, variation * 0.15):
                result.update(
                    status="review_duplicate",
                    preview_rmse=round(best, 2),
                    offset_px=[dx, dy],
                )
    return result


def check_layers(slide, width, height):
    pictures = [s for s in slide.shapes if s.shape_type == Shape.PICTURE]
    back = [
        s
        for s in pictures
        if abs(s.left) <= width * 0.01
        and abs(s.top) <= height * 0.01
        and abs(s.width - width) <= width * 0.01
        and abs(s.height - height) <= height * 0.01
    ]
    if len(back) != 1 or back[0] is not pictures[0]:
        return {"scope": "no_unique_base", "checks": []}
    bg = back[0]
    base = visible_image(bg)
    if base is None:
        return {"scope": "unsupported_base", "checks": []}
    checks = []
    for pic in pictures[1:]:
        try:
            result = compare(base, bg, pic)
        except (OSError, ValueError, KeyError, ZeroDivisionError, AttributeError):
            result = {"status": "unsupported"}
        checks.append({"shape_id": pic.shape_id, "name": pic.name, **result})
    return {"scope": "top_level_pictures", "checks": checks}


def nearby(front, under):
    # Find one best translation via RGB correlation, verify its absolute error separately.
    r = max(4, min(10, round(min(front.shape[:2]) * 0.02)))
    if min(front.shape[:2]) < 64 or front.shape != under.shape:
        return False, None
    a = np.ascontiguousarray(front[r:-r, r:-r])
    if np.std(a, axis=(0, 1)).max() < 12:
        return False, None
    response = cv2.matchTemplate(np.ascontiguousarray(under), a, cv2.TM_SQDIFF)
    _, _, (x, y), _ = cv2.minMaxLoc(response)
    b = under[y : y + a.shape[0], x : x + a.shape[1]]
    ratio = min(1, 96 / max(a.shape[:2]))
    size = tuple(round(v * ratio) for v in a.shape[1::-1])
    a, b = [
        cv2.resize(arr, size, interpolation=cv2.INTER_AREA).astype(np.float32)
        for arr in (a, b)
    ]
    spread = np.std(a, axis=(0, 1)).max()
    error = np.sqrt(np.mean((a - b) ** 2, axis=(0, 1))).max()
    return bool(spread >= 12 and error < min(8, spread * 0.15)), [x - r, y - r]


def nearby_opaque_pixels(front, under):
    """Locate a shifted cutout using its opaque interior. Never compare its transparent corners."""
    if min(front.shape[:2]) < 64 or front.shape[:2] != under.shape[:2]:
        return False, None
    r = max(4, min(10, round(min(front.shape[:2]) * 0.02)))
    core = front[r:-r, r:-r]
    support = cv2.erode(
        (core[:, :, 3] >= 240).astype("uint8"), np.ones((3, 3), np.uint8)
    )
    visible = support.astype(bool)
    if visible.sum() < 256 or np.std(core[:, :, :3][visible], axis=0).max() < 12:
        return False, None
    patch = np.ascontiguousarray(core[:, :, :3])
    response = cv2.matchTemplate(
        np.ascontiguousarray(under), patch, cv2.TM_SQDIFF, mask=support
    )
    if not np.isfinite(response).any():
        return False, None
    _, _, (x, y), _ = cv2.minMaxLoc(response)
    sample = under[y : y + patch.shape[0], x : x + patch.shape[1]]
    a, b = [
        cv2.GaussianBlur(t, (5, 5), 1.25)[visible].astype("float32")
        for t in (patch, sample)
    ]
    spread = np.std(a, axis=0).max()
    error = np.sqrt(np.mean((a - b) ** 2, axis=0)).max()
    return bool(spread >= 12 and error < min(9, spread * 0.16)), [x - r, y - r]


def compare(base, bg, pic):
    result = direct_compare(base, bg, pic)
    if result["status"] != "no_match":
        return result
    fg = visible_image(pic)
    x, y, w, h = [
        round(k)
        for k in (
            (pic.left - bg.left) * base.width / bg.width,
            (pic.top - bg.top) * base.height / bg.height,
            pic.width * base.width / bg.width,
            pic.height * base.height / bg.height,
        )
    ]
    if x < 0 or y < 0 or x + w > base.width or y + h > base.height or min(w, h) < 64:
        return result
    region = base.crop((x, y, x + w, y + h))
    if region.getchannel("A").getextrema() != (255, 255):
        return result
    target = np.asarray(region.convert("RGB"))
    if fg.getchannel("A").getextrema() == (255, 255):
        found, delta = nearby(np.asarray(fg.convert("RGB").resize((w, h))), target)
    else:
        found, delta = nearby_opaque_pixels(np.asarray(fg.resize((w, h))), target)
    if found:
        result.update(status="review_duplicate", offset_px=delta, extended=True)
    return result
