"""Compose a 3:4 showcase from rendered frames without writing promotional copy into slides."""

from __future__ import annotations

import colorsys
import re
import shutil

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps
from pro_common import sha


def palette(im, override):
    if override:
        if not re.fullmatch("#[0-9a-fA-F]{6}", override):
            raise ValueError("请用 #RRGGBB 指定主图底色")
        color = ImageColor.getrgb(override)
    else:
        pixels = np.array(im.resize((100, 56))).reshape((-1, 3)).astype("float32")
        chroma = np.ptp(pixels, axis=1)
        threshold = 118 if (chroma > 118).mean() > 0.12 else 34
        selected = pixels[(chroma > threshold) & (pixels.max(axis=1) > 82)]
        if not len(selected):
            color = (49, 67, 83)
        else:
            # Estimate palette from chromatic ink and art. Avoid letting white margins wash out the layout.
            rgb = np.median(selected, axis=0) / 255
            h, s, v = colorsys.rgb_to_hsv(*rgb)
            if s < 0.08:
                rgb = selected[np.argmax(np.ptp(selected, axis=1))] / 255
                h, s, v = colorsys.rgb_to_hsv(*rgb)
            color = tuple(
                round(255 * c)
                for c in colorsys.hsv_to_rgb(
                    h, max(0.28, min(0.88, s)), min(0.63, max(0.31, v * 0.8))
                )
            )
            if (pixels.mean(axis=1) < 55).mean() > 0.32:
                # Deep, cool shadows let bright lettering and multi-colour illustrations stand out.
                cool = pixels[
                    (pixels[:, 2] > pixels[:, 1] + 32)
                    & (pixels[:, 2] > pixels[:, 0] + 15)
                ]
                if len(cool) > 36:
                    h, s, v = colorsys.rgb_to_hsv(*(np.median(cool, axis=0) / 255))
                    h = (h + 0.075) % 1
                color = tuple(
                    round(255 * c) for c in colorsys.hsv_to_rgb(h, 0.54, 0.27)
                )
    base = np.array(color)
    if base @ [0.213, 0.715, 0.072] > 136:
        base = np.int32(base * 132 / (base @ [0.213, 0.715, 0.072]))
    cool = base[2] > base[1] * 1.12
    return (
        tuple(int(v) for v in base),
        ("#ffdfeb" if cool else "#fff0d1"),
        ("#f1a9cd" if cool else "#f4cc89"),
    )


def font(text, size, latin=False, modern=False):
    from pro_type import supports
    from skill_font_catalog import family_faces, split_file

    names = ["Slidemuse Song", "Slidemuse Kai", "Slidemuse Hei"]
    if modern:
        names.insert(0, "Slidemuse Hei")
    if latin:
        names.insert(0, "Slidemuse Tech" if modern else "Slidemuse Serif")
    for family in names:
        for face in family_faces(family, text, fetch=False):
            if supports(face.file, text):
                path, index = split_file(face.file)
                return ImageFont.truetype(str(path), size, index=index)
    raise ValueError("主图标题含当前字体缺少的文字，请核对标题用字")


def backdrop(cover, color):
    w, h = 1800, 2400
    y, x = np.ogrid[-1:1:480j, -1:1:360j]
    light = 1.12 - 0.22 * (x * x) - 0.16 * (y * y) + 0.06 * np.cos(3 * y)
    bg = np.clip(np.array(color) * light[..., None], 0, 255).astype("uint8")
    sheet = Image.fromarray(bg).resize((w, h), Image.Resampling.BICUBIC)
    # Echo the outer margins in the corners only. The full-size slides are never cropped.
    yy, xx = np.ogrid[0:1:420j, 0:1:580j]
    mask = Image.fromarray((np.clip(1 - xx**1.3 - yy**1.5, 0, 1) * 89).astype("uint8"))
    block = cover.resize((1800, 1012), Image.Resampling.LANCZOS)
    for left in (True, False):
        for top in (True, False):
            x, y = (0 if left else 1220), (0 if top else 592)
            piece = block.crop((x, y, x + 580, y + 420)).convert("L")
            edge = piece.crop(
                (
                    0 if left else 210,
                    0 if top else 225,
                    370 if left else 580,
                    195 if top else 420,
                )
            )
            if (np.asarray(edge) < 58).mean() > 0.65:
                other = 1220 - x
                piece = ImageOps.mirror(
                    block.crop((other, y, other + 580, y + 420)).convert("L")
                )
                if (np.asarray(piece) < 58).mean() > 0.60:
                    continue
            piece = ImageOps.colorize(piece, "#160f11", "#ffe9c6")
            layer = mask if left else ImageOps.mirror(mask)
            sheet.paste(
                piece,
                (x, 0 if top else h - 420),
                layer if top else ImageOps.flip(layer),
            )
    rng = np.random.default_rng(501)
    grain = rng.integers(0, 9, size=(h, w), dtype="uint8")
    from PIL import ImageChops

    return ImageChops.add(sheet, Image.fromarray(grain).convert("RGB"), offset=-4)


def label(draw, text, x, y, face, ink, stroke=0):
    a, b, c, d = draw.textbbox((0, 0), text, font=face)
    draw.text(
        (round(x - (a + c) / 2), round(y - (b + d) / 2)),
        text,
        font=face,
        fill=ink,
        stroke_width=stroke,
        stroke_fill=ink,
    )


def compose(a, count, frames, stage):
    title, subtitle = a.title.strip(), a.subtitle.strip()
    if (
        not title
        or not subtitle
        or any(ord(c) < 32 for c in title + subtitle)
        or len(title) > 26
        or len(subtitle) > 44
    ):
        raise ValueError("主图请填写一行风格标题和一行作品名称，分别不超过 26 和 44 字")
    folder = stage
    leaf = "推广主图.jpg"
    if a.archive_name:
        match = re.fullmatch(
            r'(\d{2,4})-([^-\\/:*?"<>|\x00-\x1f]+)-([^\\/:*?"<>|\x00-\x1f]+)',
            a.archive_name,
        )
        if (
            not match
            or a.archive_name.endswith((" ", "."))
            or len(a.archive_name) > 110
        ):
            raise ValueError("请按“编号-作品名-风格”指定收录名称")
        from pro_probe import shapes
        from skill_package import structure

        deck = structure(a.source)
        if not any(
            s.has_text_frame and s.text.strip() or s.has_table or s.has_chart
            for slide in deck.slides
            for s in shapes(slide.shapes)
        ):
            raise ValueError("没有找到可编辑内容，不能标为可编辑版。可以单独生成主图")
        folder = stage / a.archive_name
        folder.mkdir()
        leaf = match[2] + "-推广主图.jpg"
        deck_file = folder / (a.archive_name + "-可编辑版.pptx")
        shutil.copyfile(a.source, deck_file)
        if sha(a.source) != sha(deck_file):
            raise ValueError("收录副本与选定稿件不一致")
    with Image.open(frames[0]) as first:
        cover = first.convert("RGB")
    base, ink, accent = palette(cover, a.color)
    page = backdrop(cover, base)
    draw = ImageDraw.Draw(page)
    text = title if title.upper().endswith("PPT") else title + " PPT"
    modern = (np.asarray(cover.resize((100, 56))).mean(axis=2) < 55).mean() > 0.32
    face = font(text, 152, modern=modern)
    face = face.font_variant(
        size=int(min(152, 1360 * 152 / max(1, face.getlength(text))))
    )
    main_width = face.getlength(text)
    x = (1800 - 178) / 2
    label(draw, text, x + 2, 155, face, "#4a241f", 2)
    label(draw, text, x, 150, face, ink, 2)
    cx, cy = round(x + main_width / 2 + 105), 150
    for radius, weight in ((72, 2), (65, 3)):
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            outline=accent,
            width=weight,
        )
    label(
        draw,
        str(count),
        cx,
        cy - 17,
        font(str(count), 58 if count < 100 else 43, True),
        ink,
        1,
    )
    label(draw, "页", cx, cy + 30, font("页", 29), ink, 1)
    small = font(subtitle, 53, modern=modern)
    small = small.font_variant(
        size=int(min(53, 1340 * 53 / max(1, small.getlength(subtitle))))
    )
    label(draw, subtitle, 900, 282, small, ink)

    def rules(y, width):
        for k in (-1, 1):
            start = round(900 + (width / 2 + 40) * k)
            draw.line((start, y, start + 122 * k, y), fill=accent, width=2)
            draw.ellipse((start - 4, y - 4, start + 4, y + 4), fill=accent)

    rules(282, small.getlength(subtitle))
    word = "Slidemuse PPT"
    brand = font(word, 57, True, modern=modern)
    label(draw, word, 900, 2310, brand, ink, 1)
    rules(2310, brand.getlength(word))
    positions = []
    for i, path in enumerate(frames):
        bound = (1600, 900) if i == 0 else (782, 440)
        x, y = (
            (900, 814)
            if i == 0
            else (491 + 818 * ((i - 1) % 2), 1519 + 476 * ((i - 1) // 2))
        )
        with Image.open(path) as pic:
            frame = ImageOps.contain(
                pic.convert("RGB"), bound, method=Image.Resampling.LANCZOS
            )
        x, y = x - frame.width // 2, y - frame.height // 2
        pad = 44
        shadow = Image.new("L", (frame.width + 2 * pad, frame.height + 2 * pad))
        ImageDraw.Draw(shadow).rectangle(
            (pad, pad, pad + frame.width, pad + frame.height), fill=134
        )
        page.paste(
            "#100c12",
            (x - pad, y - pad + 13, x + frame.width + pad, y + frame.height + pad + 13),
            shadow.filter(ImageFilter.GaussianBlur(18)),
        )
        draw.rectangle(
            (x - 2, y - 2, x + frame.width + 1, y + frame.height + 1),
            outline=accent,
            width=2,
        )
        page.paste(frame, (x, y))
        positions.append([x, y, frame.width, frame.height])
    dest = folder / leaf
    page.save(dest, "JPEG", quality=95, subsampling=0)
    return {
        "file": dest.relative_to(stage).as_posix(),
        "poster_sha256": sha(dest),
        "size": list(page.size),
        "boxes": positions,
        "title": text,
        "subtitle": subtitle,
        "background": "#{:02x}{:02x}{:02x}".format(*base),
    }
