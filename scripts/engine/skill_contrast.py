"""Replace a picture in place, sampling the rendered scene under each text box."""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

LEVELS = np.arange(256, dtype=float) / 255
LUT = np.where(LEVELS <= 0.04045, LEVELS / 12.92, ((LEVELS + 0.055) / 1.055) ** 2.4)
DARK = (2, 25, 50)
LIGHT = (251, 251, 252)


def luminance(rgb):
    return LUT[np.asarray(rgb, dtype=np.uint8)] @ np.array([0.2126, 0.7152, 0.0722])


def choose_ink(region, current):
    """Prefer the original ink if it works on at least 85% of this region."""
    bg = luminance(region.convert("RGB")) + 0.05

    def score(color):
        ratio = (luminance(color) + 0.05) / bg
        return float(np.quantile(np.maximum(ratio, 1 / ratio), 0.15))

    base = score(current)
    options = [(base, tuple(current)), (score(DARK), DARK), (score(LIGHT), LIGHT)]
    best, color = max(options, key=lambda option: option[0])
    if base >= 4.5 or best - base < 0.25:
        best, color = base, tuple(current)
    return color, round(base, 2), round(best, 2)


def text_area(frame, box):
    """Return the visible text area's normalized edges, ignoring incidental overlaps."""
    x, y, w, h = frame
    a, b, u, v = box
    if min(w, h, u, v) <= 0:
        return None
    x0, y0 = max(x, a), max(y, b)
    x1, y1 = min(x + w, a + u), min(y + h, b + v)
    if max(0, x1 - x0) * max(0, y1 - y0) < 0.5 * u * v:
        return None
    return (x0 - x) / w, (y0 - y) / h, (x1 - x) / w, (y1 - y) / h


def region_for(image, area):
    x, y, u, v = area
    x0, y0 = int(x * image.width), int(y * image.height)
    return image.crop(
        (
            x0,
            y0,
            max(x0 + 1, round(u * image.width)),
            max(y0 + 1, round(v * image.height)),
        )
    )


def fonts_for(shape):
    """Respect mixed runs, themed colors and text on filled labels."""
    from pptx.enum.dml import MSO_FILL_TYPE
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    if (
        shape.shape_type != MSO_SHAPE_TYPE.TEXT_BOX
        or shape.rotation
        or not shape.text.strip()
        or shape.fill.type not in (None, MSO_FILL_TYPE.BACKGROUND)
        or shape._element.xpath("./p:nvSpPr/p:cNvPr[@hidden='1']")
    ):
        return []
    # Font.color can create an empty solidFill in a run that inherits paragraph ink.
    # Only read existing color nodes, including the paragraph defaults.
    fonts = set()
    fill = "/*[self::a:noFill or self::a:solidFill or self::a:gradFill or self::a:blipFill or self::a:pattFill or self::a:grpFill]"
    for p in shape.text_frame.paragraphs:
        if not p.text.strip():
            continue
        default = p._p.xpath("./a:pPr/a:defRPr" + fill)
        for run in p.runs:
            if not run.text.strip():
                continue
            nodes = run._r.xpath("./a:rPr" + fill) or default
            if len(nodes) != 1 or len(nodes[0]) != 1:
                return []
            ink = nodes[0][0]
            if (
                not ink.tag.endswith("}srgbClr")
                or len(ink)
                or len(ink.get("val", "")) != 6
            ):
                return []
            fonts.add(ink)
    return list(fonts) if len({f.get("val") for f in fonts}) == 1 else []


def cover(shape, image):
    from pro_probe import replace_picture

    data = io.BytesIO()
    with Image.open(image) as src:
        im = ImageOps.exif_transpose(src)
        ratio = im.width * shape.height / (im.height * shape.width)
        im.convert(
            "RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB"
        ).save(data, "PNG")
    payload = data.getvalue()
    replace_picture(shape, payload)
    shape.crop_left = shape.crop_right = max(0, (1 - 1 / ratio) / 2)
    shape.crop_top = shape.crop_bottom = max(0, (1 - ratio) / 2)
    return payload


def replace_and_adapt(source, page, identifier, replacement, out, backend="auto"):
    from pptx import Presentation
    from pro_common import fresh, sha, write
    from pro_probe import key, shapes
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_export import file_only, finish
    from skill_scene_parts import picture

    def rect(s):
        return (s.left, s.top, s.width, s.height)

    def words(s):
        return [
            (o.shape_id, o.text)
            for o in shapes(s.shapes)
            if o.has_text_frame and o.text
        ]

    source = Path(source)
    replacement = Path(replacement)
    out = fresh(out)
    digest = sha(source)
    prs = Presentation(source)
    slide, base = picture(prs, page, identifier)
    if base.rotation or not base.width or not base.height:
        raise ValueError("请使用未旋转、有宽高的图片框")
    original = words(slide)
    payload = cover(base, replacement)
    candidates = []
    manual = []
    above = False
    for s in slide.shapes:
        if s.shape_id == base.shape_id:
            above = True
            continue
        if not above or not text_area(rect(base), rect(s)):
            continue
        if not s.has_text_frame:
            if hasattr(s, "shapes") and any(
                t.has_text_frame and t.text.strip() for t in shapes(s.shapes)
            ):
                manual.append(key(s))
            continue
        fonts = fonts_for(s)
        if fonts:
            candidates.append((s, fonts))
        elif s.text.strip() or s._element.findall(
            ".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"
        ):
            manual.append(key(s))
    rows = []
    offline = file_only(backend)
    with (
        tempfile.TemporaryDirectory(dir=out.parent) as tmp,
        rendering_options(timeout=210, retries=1, measure_text=False),
    ):
        root = Path(tmp)
        stage = root / "swap"
        stage.mkdir()
        if candidates and not offline:
            # Remove text in a disposable copy only. Preserve all other layers, including
            # foregrounds crossing the picture or showing through transparent pixels.
            raw = root / "raw.pptx"
            prs.save(raw)
            blank = Presentation(raw)
            ids = {s.shape_id for s, _ in candidates}
            for s in list(blank.slides[page - 1].shapes):
                if s.shape_id in ids:
                    s._element.getparent().remove(s._element)
            sample = root / "sample.pptx"
            blank.save(sample)
            render_selected(sample, root / "sample-render", 1600, backend, [page])
            frame = (0, 0, prs.slide_width, prs.slide_height)
            with Image.open(root / "sample-render" / f"{page:03}.png") as sample_image:
                ground = sample_image.convert("RGB")
        elif candidates:
            frame = rect(base)
            with Image.open(io.BytesIO(payload)) as im:
                ground = region_for(
                    im,
                    (
                        base.crop_left,
                        base.crop_top,
                        1 - base.crop_right,
                        1 - base.crop_bottom,
                    ),
                )
                if base._element.xpath("./p:spPr/a:xfrm[@flipH='1' or @flipH='true']"):
                    ground = ImageOps.mirror(ground)
                if base._element.xpath("./p:spPr/a:xfrm[@flipV='1' or @flipV='true']"):
                    ground = ImageOps.flip(ground)
        for s, fonts in candidates:
            area = text_area(frame, rect(s))
            if area is None:
                continue
            current = tuple(bytes.fromhex(fonts[0].get("val")))
            patch = region_for(ground, area)
            if (
                offline
                and "A" in patch.getbands()
                and patch.getchannel("A").getextrema()[0] < 255
            ):
                rows.append(
                    {
                        "id": key(s),
                        "shape_id": s.shape_id,
                        "old": bytes(current).hex(),
                        "new": bytes(current).hex(),
                        "review": True,
                        "reason": "透明区域需要放映后核对",
                    }
                )
                continue
            color, before, after = choose_ink(patch, current)
            if color != current:
                for font in fonts:
                    font.set("val", bytes(color).hex().upper())
            rows.append(
                {
                    "id": key(s),
                    "shape_id": s.shape_id,
                    "old": bytes(current).hex(),
                    "new": bytes(color).hex(),
                    "before": before,
                    "after": after,
                    "review": after < 4.5,
                }
            )
        target = stage / "adapted.pptx"
        prs.save(target)
        saved = Presentation(target)
        actual, photo = picture(saved, page, identifier)
        if (
            photo.image.blob != payload
            or words(actual) != original
            or sha(source) != digest
        ):
            raise ValueError("换图后回读不符，请核对图片或文字")
        saved_shapes = {s.shape_id: s for s in actual.shapes}
        for row in rows:
            saved_fonts = fonts_for(saved_shapes[row["shape_id"]])
            if not saved_fonts or any(
                f.get("val").lower() != row["new"] for f in saved_fonts
            ):
                raise ValueError("字色保存失败 " + row["id"])
        renderer = (
            None
            if offline
            else render_selected(target, stage / "render", 1920, backend, [page])
        )
        report = {
            "page": page,
            "picture": identifier,
            "backend": renderer,
            "source_sha256": digest,
            "replacement_sha256": sha(replacement),
            "sampled": "picture" if offline else "render",
            "rendered": not offline,
            "result_sha256": sha(target),
            "changed": [r["id"] for r in rows if r["old"] != r["new"]],
            "regions": rows,
            "file": str(out / target.name),
            "can_deliver": False,
            "manual_review": manual + [r["id"] for r in rows if r["review"]],
        }
        write(stage / "contrast.json", report)
        if offline:
            report.update(finish(stage, out, target, len(prs.slides)))
            return report
        stage.rename(out)
    return report
