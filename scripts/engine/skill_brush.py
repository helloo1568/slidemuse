"""Reconstruct real Unicode outlines for reviewed, horizontal brush lettering."""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import struct
from functools import lru_cache
from zipfile import ZipFile

import cv2
import numpy as np

PREFIX = "SMBrush "
BASE_HASH = "6d2546bb189c732a8ca29af9e22457b152387d158aa459e4ac2ce1e51788b7fb"


def hairlines(rgb, ink, light, protected):
    """Include pale threads in both the erase pass and glyph segmentation."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("float32")
    if not light:
        gray = 255 - gray
    bg = float(np.median(gray[~ink]))
    fg = float(np.percentile(gray[ink], 80))
    # Protected art can cross an oversized bounding rectangle. Never remove
    # a substantial stroke on its behalf.
    if (ink & protected).sum() > 0.01 * ink.sum():
        raise ValueError("题字主体与保护区重叠，请分开核对")
    floor = bg + max(
        14, (fg - bg) * 0.078, float(np.percentile(gray[~ink], 85) - bg) * 2
    )
    # Respect the initial assignment of actual strokes. Thresholding the whole
    # crop again would bring back adjacent words, ribbons, birds and branches.
    tone = np.median(rgb[ink], axis=0)
    limit = float(np.clip((fg - bg) * 0.23, 26, 64))
    close = np.max(np.abs(rgb.astype("int16") - tone), axis=2) <= limit
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype("uint8"))
    hits = np.bincount(labels[close], minlength=count)
    core = hits >= np.maximum(1, stats[:, 4] * 0.25)
    core[0] = False
    seed = core[labels] & ~protected
    if seed.sum() < 0.45 * ink.sum():
        # A genuinely multicolored inscription requires independent treatment.
        seed = ink & ~protected
    if not seed.any():
        raise ValueError("题字未定位到独立笔画，需核对墨色和保护区")
    pixels = ((gray > floor) | seed) & ~protected
    count, labels, stats, _ = cv2.connectedComponentsWithStats(pixels.astype("uint8"))
    support = np.bincount(labels[seed], minlength=count)
    keep = support > 0
    keep[0] = False
    selected = keep[labels]
    # Detached fine points and flying-white threads may be paler than the main
    # strokes. Include nearby components without a single size cutoff.
    radius = max(2, min(12, round(ink.shape[0] * 0.023)))
    neighborhood = cv2.dilate(
        selected.astype("uint8"), np.ones((2 * radius + 1, 2 * radius + 1), "uint8")
    )
    neighbors = np.bincount(labels[neighborhood != 0], minlength=count)
    keep |= (neighbors >= np.maximum(1, 0.24 * stats[:, 4])) & (stats[:, 4] >= 2)
    keep[0] = False
    return (keep[labels] | seed) & ~protected


def register(frame, reference, result, labels=None, bounds=None, valid=None):
    """Correlate the whole word. Nearby borders and swashes bias the bounding rectangle."""
    x, y, w, h = result["expected"]
    reach = max(5, round(h * 0.3))
    u, v = max(0, x - reach), max(0, y - reach)
    target = reference[y : y + h, x : x + w]
    window = frame[v : y + h + reach, u : x + w + reach]
    corr = cv2.matchTemplate(window, target, cv2.TM_CCOEFF_NORMED)
    _, score, _, (a, b) = cv2.minMaxLoc(corr)
    result["glyph_match"] = round(score, 5)
    if score < 0.60:
        result["review"] = "书法字形与原稿差别较大，请确认放映软件已加载内嵌字体"
        return
    offsets = [x - u - a, y - v - b]
    # Fit a parabola through the peak for sub-pixel correction at export size.
    for k, (pos, values) in enumerate(((a, corr[b]), (b, corr[:, a]))):
        if 0 < pos < len(values) - 1:
            l, m, r = map(float, values[pos - 1 : pos + 2])
            if 2 * m - l - r > 1e-6:
                offsets[k] += (l - r) / (2 * (2 * m - l - r))
    result["glyph_offset"] = [round(z, 3) for z in offsets]
    if score >= 0.92 and labels is not None:
        # Use the position found in the actual render, including genuine shifts.
        # Keep whole components that enter the word. Thin borders and a line of
        # type outside it sometimes land in the same overscanned search region.
        left = u + a - bounds[1].start
        top = v + b - bounds[0].start
        inside = labels[max(0, top) : max(0, top + h), max(0, left) : max(0, left + w)]
        keep = np.zeros_like(valid)
        keep[np.unique(inside)] = True
        mask = (keep & valid)[labels]
        if mask.any() and not np.array_equal(mask, valid[labels]):
            l, t, ww, hh = cv2.boundingRect(mask.astype("uint8"))
            l += bounds[1].start
            t += bounds[0].start
            result.update(
                unfiltered_box=result["actual"],
                actual=[l, t, ww, hh],
                offset=[x + w / 2 - l - ww / 2, y + h / 2 - t - hh / 2],
                size_error=[ww - w, hh - h],
            )


def _segments(text, body):
    """Use the dense body for pitch and let flourishes project beyond the side bearings."""
    from skill_letterfit import cells

    h, w = body.shape
    core = np.flatnonzero(body.sum(axis=0) >= max(2, h * 0.085))
    if not core.size:
        raise ValueError("缺少能辨认的题字笔画")
    start, stop = int(core[0]), int(core[-1]) + 1
    pieces = cells(text, body[:, start:stop]) if len(text) > 1 else [(0, stop - start)]
    if len(pieces) != len(text):
        raise ValueError("题字宽度与字数不匹配，请核对原文和范围")
    cuts = [0] + [start + b for _, b in pieces[:-1]] + [w]
    for a, b in itertools.pairwise(cuts):
        if body[:, a:b].sum() < max(8, h * h * 0.004):
            raise ValueError("分字后缺少笔画，请核对原文和字间边界")
    # A full em for each replacement character. Leave spacing inside the original
    # bearings, so typing a new word does not inherit a series of arbitrary kerns.
    em = min(1.36 * h, max(h * 1.04, (stop - start) / len(text)))
    left = (start + stop - len(text) * em) * 0.5
    return cuts, left, em


def _paths(ink, left, em, mid, zoom, units=1000):
    # OpenCV's outside contours are clockwise in image space. Flip y, then
    # reverse both outside and inside paths to preserve TrueType winding.
    paths, _ = cv2.findContours(ink, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    result = []
    for path in paths:
        fine = units > 1000
        if abs(cv2.contourArea(path)) < (0.22 if fine else 0.28) * zoom**2:
            continue
        epsilon = max(0.43, zoom * 0.115) if fine else max(0.55, zoom * 0.24)
        points = cv2.approxPolyDP(path, epsilon, True)[:, 0, :]
        if len(points) < 3:
            continue
        xy = (points[::-1].astype(float) + 0.5) / zoom
        xy[:, 0] = (xy[:, 0] - left) * units / em
        xy[:, 1] = 0.38 * units - (xy[:, 1] - mid) * units / em
        result.append(np.rint(xy).astype(int).tolist())
    if not result or sum(map(len, result)) > 16000:
        raise ValueError("题字轮廓缺失或过于复杂，请单独量取这一行")
    return result


def trace(row, source, glyphs, size, *, precision=True):
    """Convert stroke coverage into scalable glyphs. No bitmap or vector shape is drawn."""
    text = row["text"]
    x, y, w, h = row["ink_box"]
    if h < 24 or w * h > 6000000 or not 1 <= len(text) <= 36:
        raise ValueError("题字需为清楚的单行短标题，请单独量取范围")
    body = glyphs[y : y + h, x : x + w].astype("uint8")
    cuts, left, em = _segments(text, body)
    # Reconstruct the contour at subpixel precision. The fringe can contain
    # dry-brush hairlines that were too pale to count as ink for segmentation.
    pad = 2
    x0, y0 = max(0, x - pad), max(0, y - pad)
    rgb = source[y0 : y + h + pad, x0 : x + w + pad]
    seed = np.zeros(rgb.shape[:2], np.uint8)
    ox, oy = x - x0, y - y0
    seed[oy : oy + h, ox : ox + w] = body
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("float32")
    if not row["light"]:
        gray = 255 - gray
    bg = float(np.median(gray[seed == 0]))
    fg = float(np.percentile(gray[seed != 0], 80))
    if fg - bg < 25:
        raise ValueError("题字与背景反差不足，请调整量取范围")
    from skill_hairline import adapt, locate

    areas = (
        locate(gray, seed, bg, fg - bg, h)
        if precision and not row.get("freeze")
        else []
    )
    zoom = 4 if w * h <= 650000 else 2
    if areas and w * h <= 350000:
        zoom = 6
    expanded = cv2.resize(gray, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    mask = cv2.resize(
        cv2.dilate(seed, np.ones((3, 3), np.uint8)),
        None,
        fx=zoom,
        fy=zoom,
        interpolation=cv2.INTER_NEAREST,
    )
    # A fine hairline may never reach the density of a downstroke. Use a
    # local peak on the fringe to recover it without thickening the core.
    peak = cv2.dilate(gray, np.ones((5, 5), np.uint8))
    peak = cv2.resize(peak, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_LINEAR)
    cutoff = np.clip(0.50 * (peak - bg), 0.135 * (fg - bg), 0.465 * (fg - bg))
    mask &= (expanded >= bg + cutoff).astype("uint8")
    details = adapt(mask, areas, zoom, (x0, y0))
    units = 4000 if any(d["adjusted"] for d in details) else 1000
    glyph_data = {}
    for i, c in enumerate(text):
        a = (cuts[i] + ox) * zoom if i else 0
        b = (cuts[i + 1] + ox) * zoom if i + 1 < len(text) else mask.shape[1]
        try:
            paths = _paths(
                mask[:, a:b], ox + left + i * em - a / zoom, em, oy + h / 2, zoom, units
            )
        except ValueError:
            if not areas:
                raise
            # Some dry-brush artwork exceeds the outline budget at fine resolution.
            item = trace(row, source, glyphs, size, precision=False)
            row["brush_metrics"]["details"] = [
                {**d, "adjusted": False} for d in details
            ]
            return item
        glyph_data.setdefault(c, paths)
    unit = 960 / size[0]
    # Measured Office ascent for the bundled face. Refine against the actual export.
    cx, cy = x + left + len(text) * em / 2, y + h / 2 + 0.105 * em
    bw = min(2 * cx, 2 * (size[0] - cx), max(w + em * 0.10, (len(text) + 0.26) * em))
    bh = min(size[1], 1.24 * em)
    row["brush_metrics"] = {"cuts": cuts, "em_px": round(em, 3), "ink": row["ink_box"]}
    if details:
        row["brush_metrics"]["details"] = details
    return {
        "type": "text",
        "id": row["id"],
        "source": "pro-ocr-line",
        "name": text,
        "text": text,
        "x": round(cx - bw / 2, 3),
        "y": round(max(0, min(size[1] - bh, cy - bh / 2)), 3),
        "w": round(bw, 3),
        "h": round(bh, 3),
        "font_size": round(em * unit, 2),
        "bold": False,
        "margin": 0,
        "line_spacing": 1.0,
        "align": "center",
        "valign": "middle",
        "color": row.get("style", {}).get("color", row["color"]),
        "brush_glyphs": glyph_data,
        **({"brush_units": units} if units != 1000 else {}),
        "brush_height": round(h / em, 3),
    }


def _lines(scene):
    from scene import walk

    for slide in scene["slides"]:
        for e in walk(slide["elements"]):
            if "brush_glyphs" in e:
                yield e


def _key(glyphs):
    return json.dumps(glyphs, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def assign(scene):
    """Share full faces between rows without overwriting two different forms of one character."""
    pools = []
    for e in _lines(scene):
        paths = e["brush_glyphs"]
        for glyphs, members in pools:
            if members[0].get("brush_units", 1000) != e.get("brush_units", 1000):
                continue
            if abs(members[0]["brush_height"] - e["brush_height"]) > 0.11:
                continue
            if all(c not in glyphs or glyphs[c] == v for c, v in paths.items()):
                break
        else:
            glyphs, members = {}, []
            pools.append((glyphs, members))
        glyphs.update(paths)
        members.append(e)
    for glyphs, members in pools:
        height = min(e["brush_height"] for e in members)
        units = members[0].get("brush_units", 1000)
        identity = [height, glyphs] if units == 1000 else [height, glyphs, units]
        name = PREFIX + hashlib.sha256(_key(identity).encode()).hexdigest()[:12].upper()
        for e in members:
            e["font"] = name
            e["brush_height"] = height


def _fontpath():
    from skill_font_catalog import unpack

    return unpack("Ma Shan Zheng")


def _outline(paths, units=1000):
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    if not isinstance(paths, list) or not paths or sum(map(len, paths)) > 16000:
        raise ValueError("书法字轮廓超出范围")
    pen = TTGlyphPen(None)
    for points in paths:
        if not isinstance(points, list) or len(points) < 3:
            raise ValueError("书法字轮廓不完整")
        for i, pair in enumerate(points):
            if (
                not isinstance(pair, list)
                or len(pair) != 2
                or any(type(p) is not int or abs(p) > 4 * units for p in pair)
            ):
                raise ValueError("书法字坐标超出范围")
            (pen.lineTo if i else pen.moveTo)(tuple(pair))
        pen.closePath()
    return pen.glyph()


def _eot(font, face):
    """Uncompressed, editable EOT 2.0 with the complete Unicode fallback repertoire."""
    stream = io.BytesIO()
    font.save(stream)
    raw = stream.getvalue()
    os2 = font["OS/2"]
    head = font.getTableData("head")
    header = struct.pack(
        "<IIII10sBBIHH4I2II4IH",
        0,
        len(raw),
        0x20001,
        0,
        font.getTableData("OS/2")[32:42],
        134,
        0,
        os2.usWeightClass,
        os2.fsType,
        0x504C,
        *(getattr(os2, f"ulUnicodeRange{i}") for i in range(1, 5)),
        os2.ulCodePageRange1,
        os2.ulCodePageRange2,
        struct.unpack_from(">I", head, 8)[0],
        0,
        0,
        0,
        0,
        0,
    )
    for label in (face, "Regular", font["name"].getDebugName(5), face + " Regular"):
        data = label.encode("utf-16le")
        header += struct.pack("<H", len(data)) + data + b"\0\0"
    header += b"\0\0"
    return struct.pack("<I", len(header) + len(raw)) + header[4:] + raw


def _points(coords):
    """View FontTools' packed pairs when supported, otherwise use its public API."""
    values = getattr(coords, "_a", None)
    if (
        getattr(values, "typecode", None) == "d"
        and values.itemsize == 8
        and len(values) == 2 * len(coords)
    ):
        return np.frombuffer(values, dtype=np.float64).reshape(-1, 2)
    return None


def _fit_alphabet(font, height):
    """Give new CJK text the same line center and usable height as the source.

    Native PowerPoint does no fitting when replacing a single run. The bundled
    face's ideographs center on 354 and the traced em centers on 380.
    """
    glyf = font["glyf"]
    scale = min(1.0, height / 0.98)
    names = {name for cp, name in font.getBestCmap().items() if 0x3400 <= cp <= 0x9FFF}
    for name in names:
        glyph = glyf[name]
        if glyph.numberOfContours <= 0:
            continue
        # This face is unhinted. Never change component transforms of shared glyphs.
        coords = glyph.coordinates
        points = _points(coords)
        if points is None:
            coords.translate((0, -354))
            coords.scale((1.0, scale))
            coords.translate((0, 380))
            coords.toInt()
        else:
            # Retain double precision and the original order of operations,
            # including OpenType rounding for negative half-integers.
            y = points[:, 1]
            y -= 354
            y *= scale
            y += 380
            np.floor(y + 0.5, out=y)
        glyph.recalcBounds(glyf)


def _scale_outlines(font, units):
    """The verified base has integral coordinates. Our only upscale is exactly 4x."""
    from fontTools.ttLib.scaleUpem import ScalerVisitor

    glyf = font["glyf"]

    class OutlineScaler(ScalerVisitor):
        def visitObject(self, obj, *args, **kwargs):
            # Let the standard visitor handle all metrics and composite glyphs.
            if obj is not glyf:
                return super().visitObject(obj, *args, **kwargs)
            glyphs = tuple(obj.glyphs.values())
            if any(
                g.isComposite()
                or (hasattr(g, "coordinates") and _points(g.coordinates) is None)
                for g in glyphs
            ):
                return super().visitObject(obj, *args, **kwargs)
            for glyph in glyphs:
                for attr in ("xMin", "xMax", "yMin", "yMax"):
                    value = getattr(glyph, attr, None)
                    if value is not None:
                        setattr(glyph, attr, self.scale(value))
                if hasattr(glyph, "coordinates"):
                    points = _points(glyph.coordinates)
                    points *= self.scaleFactor

    OutlineScaler(units / font["head"].unitsPerEm).visit(font)


@lru_cache(maxsize=8)
def _compile(face, key, height, units=1000):
    from fontTools.ttLib import TTFont

    raw = _fontpath().read_bytes()
    if hashlib.sha256(raw).hexdigest() != BASE_HASH:
        raise ValueError("缺少随包书法字库或校验失败")
    font = TTFont(io.BytesIO(raw), recalcTimestamp=False)
    if font["OS/2"].fsType or font["head"].unitsPerEm != 1000:
        raise ValueError("书法字库不支持完整嵌入")
    # Keep the OFL and attribution, give each derived face its own family and PS name.
    for n, label in (
        (1, face),
        (3, face + " 1.00"),
        (4, face + " Regular"),
        (6, face.replace(" ", "") + "-Regular"),
    ):
        font["name"].setName(label, n, 3, 1, 1033)
    font["OS/2"].ulCodePageRange1 |= (1 << 18) | 1
    font["OS/2"].fsSelection = 64
    _fit_alphabet(font, height)
    if units != 1000:
        if units != 4000:
            raise ValueError("书法字形精度无效")
        # Scale every advance and the fallback alphabet before adding the outlines.
        # One unit in a tall title can otherwise swallow an entire pale strand.
        _scale_outlines(font, units)
    cmap = font.getBestCmap()
    for char, paths in json.loads(key).items():
        # Never overwrite another codepoint that shares a glyph or is a component.
        if len(char) != 1 or not 0x3400 <= ord(char) <= 0x9FFF:
            raise ValueError("请只对汉字题字生成书法字形")
        name = f"brush{ord(char):04X}"
        glyph = _outline(paths, units)
        font["glyf"][name] = glyph
        glyph.recalcBounds(font["glyf"])
        font["hmtx"][name] = (units, glyph.xMin)
        for table in font["cmap"].tables:
            if table.isUnicode():
                table.cmap[ord(char)] = name
        if cmap.get(ord(char)) != name:
            raise ValueError("题字未写入 Unicode 字符表")
    return _eot(font, face)


def _families(scene):
    fonts = {}
    for e in _lines(scene):
        name = e.get("font", "")
        if not name.startswith(PREFIX) or len(name) > 30:
            raise ValueError("缺少书法字体名称")
        height = e["brush_height"]
        family = fonts.setdefault((name, height, e.get("brush_units", 1000)), {})
        for char, paths in e["brush_glyphs"].items():
            if char in family and family[char] != paths:
                raise ValueError("同一字体出现冲突字形")
            family[char] = paths
    return fonts


def embed(prs, scene):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement

    families = _families(scene)
    if not families:
        return
    root = prs._element
    root.set("embedTrueTypeFonts", "1")
    root.set("saveSubsetFonts", "0")
    listing = OxmlElement("p:embeddedFontLst")
    root.find(qn("p:notesSz")).addnext(listing)
    for i, ((face, height, units), glyphs) in enumerate(families.items(), 1):
        part = Part(
            PackURI(f"/ppt/fonts/font{i}.fntdata"),
            "application/x-fontdata",
            prs.part.package,
            _compile(face, _key(glyphs), height, units),
        )
        entry = OxmlElement("p:embeddedFont")
        font = OxmlElement("p:font")
        font.set("typeface", face)
        font.set("charset", "-122")
        entry.append(font)
        reg = OxmlElement("p:regular")
        reg.set(qn("r:id"), prs.part.relate_to(part, RT.FONT))
        entry.append(reg)
        listing.append(entry)


def audit(prs, scene):
    from pptx.oxml.ns import qn

    families = _families(scene)
    if not families:
        return
    entries = prs._element.xpath("./p:embeddedFontLst/p:embeddedFont")
    actual = {
        e.find(qn("p:font")).get("typeface"): e.find(qn("p:regular")) for e in entries
    }
    for (face, height, units), glyphs in families.items():
        link = actual.get(face)
        if link is None or prs.part.related_part(link.get(qn("r:id"))).blob != _compile(
            face, _key(glyphs), height, units
        ):
            raise ValueError("PPT 中的书法字形缺失或被替换 " + face)


def needs_proof(deck):
    with ZipFile(deck) as archive:
        return b"embeddedFontLst" in archive.read("ppt/presentation.xml")


def rasterize(path, output, slides, w, h, count):
    """Slide.Export substitutes fonts on some Office installs. Use Office's own fixed-layout output."""
    import pypdfium2 as pdfium
    from PIL import Image

    with pdfium.PdfDocument(str(path)) as pdf:
        if len(pdf) != count:
            raise RuntimeError("PowerPoint 导出页数不符，请核对隐藏页")
        for index in slides or range(1, count + 1):
            page = pdf[index - 1]
            try:
                bitmap = page.render(
                    scale=max(w / page.get_width(), h / page.get_height()) * 1.5
                )
                try:
                    bitmap.to_pil().convert("RGB").resize(
                        (w, h), Image.Resampling.LANCZOS
                    ).save(output / f"{index:03}.png")
                finally:
                    bitmap.close()
            finally:
                page.close()
