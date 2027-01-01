"""Check flat plates in the footprints shared by transparent image layers."""

from __future__ import annotations

import gc
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pro_common import fresh, sha, write


def _mask(obj, deck, width, height):
    from pro_probe import rectangle
    from skill_picture_checks import visible_crop

    x, y, w, h = rectangle(obj, deck)
    if (
        w <= 0
        or h <= 0
        or max(w, h) > 3
        or obj._element.xpath('./p:spPr/a:prstGeom[@prst!="rect"]')
    ):
        return None
    try:
        image = visible_crop(obj)
    except (OSError, ValueError, NotImplementedError):
        return None
    if image is None:
        return None
    image = image.getchannel("A")
    if image.getextrema()[0] > 32:
        return None
    alpha = Image.new("L", (width, height))
    alpha.paste(
        image.resize(
            (max(1, round(w * width)), max(1, round(h * height))),
            Image.Resampling.BILINEAR,
        ),
        (round(x * width), round(y * height)),
    )
    return (np.asarray(alpha) >= 80).astype("uint8")


def frame_decorations(rgb, distance):
    """Recognize a two-sided, repeated frame color. Do not dismiss a multicolored fragment."""
    h, w = distance.shape
    vivid = distance > 64
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    confident = vivid & (hsv[:, :, 1] > 110) & (hsv[:, :, 2] > 85)
    if confident.sum() < min(w, h):
        return None
    hue = hsv[:, :, 0].astype("int16")
    peak = np.bincount(hue[confident], minlength=180).argmax()
    part = (
        (np.abs((hue - int(peak) + 90) % 180 - 90) <= 9) & (hsv[:, :, 1] > 78) & vivid
    )
    cols = np.nonzero(part.sum(axis=0) > h * 0.36)[0]
    rows = np.nonzero(part.sum(axis=1) > w * 0.30)[0]
    if (
        len(cols) < 2
        or len(rows) < 2
        or cols[-1] - cols[0] < 0.34 * w
        or rows[-1] - rows[0] < 0.34 * h
        or len(cols) > 0.07 * w
        or len(rows) > 0.07 * h
    ):
        return None
    y, x = np.ogrid[:h, :w]
    pad = min(h, w) * 0.08
    border = (
        (abs(x - cols[0]) < pad)
        | (abs(x - cols[-1]) < pad)
        | (abs(y - rows[0]) < pad)
        | (abs(y - rows[-1]) < pad)
    )
    return (part & border).astype("uint8")


def inspect_plate(slide, deck, overrides=None, page=None):
    from pro_probe import key, rectangle
    from skill_picture_checks import classify, visible_crop

    pictures = [p for p in slide.shapes if p.shape_type == Shape.PICTURE]
    texts = any(s.has_text_frame and s.text.strip() for s in slide.shapes)
    roles = {
        p.shape_id: classify(p, deck, texts, (overrides or {}).get((page, p.shape_id)))[
            0
        ]
        for p in pictures
    }
    plates = [
        p
        for p in pictures
        if roles[p.shape_id] == "fixed"
        and all(abs(x - y) < 0.001 for x, y in zip(rectangle(p, deck), (0, 0, 1, 1)))
    ]
    report = {"status": "not_applicable", "risks": [], "subjects": []}
    if "unknown" in roles.values():
        report.update(
            status="review",
            reason="满版图用途未确认，请按对象编号指定用途",
            unknown=[i for i, r in roles.items() if r == "unknown"],
        )
    if len(plates) != 1 or len(pictures) < 2:
        return report
    plate = plates[0]
    try:
        base = visible_crop(plate)
    except (OSError, ValueError, NotImplementedError):
        base = None
    if base is None or base.getchannel("A").getextrema()[0] < 255:
        return dict(report, status="review", reason="底画有旋转、透明或特殊裁切")
    base.thumbnail((2000, 2000))
    w, h = base.size
    report.update(plate=key(plate), size=[w, h])
    radius = max(3, round(0.021 * min(w, h)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius * 2 + 1,) * 2)
    masks = {}
    for pic in pictures:
        if pic is plate or roles[pic.shape_id] != "replace":
            continue
        mask = _mask(pic, deck, w, h)
        if mask is not None and mask.any():
            masks[pic.shape_id] = (key(pic), mask, cv2.dilate(mask, kernel))
            report["subjects"].append({"name": key(pic), "shape_id": pic.shape_id})
    if not masks:
        return report
    inside = np.maximum.reduce([a for _, a, _ in masks.values()])
    band = np.maximum.reduce([a for _, _, a in masks.values()])
    arr = np.asarray(base.convert("RGB"))
    samples = arr[band > 0][::8]
    origin = np.median(samples, axis=0).astype(np.int16)
    distance = np.max(np.abs(arr.astype(np.int16) - origin), axis=2)
    if (np.max(np.abs(samples.astype(np.int16) - origin), axis=1) > 38).mean() > 0.12:
        return dict(
            report, status="review", reason="连续底画或纹理较多，需查看移图副本"
        )
    raw = np.asarray((distance > 64) & (band > 0), dtype="uint8")
    frame = frame_decorations(arr, distance)
    if frame is not None:
        report["frame_pixels"] = int((raw & frame).sum())
        raw[frame > 0] = 0
    n, labels, stats, _ = cv2.connectedComponentsWithStats(raw)
    minimum = max(12, int(w * h * 0.00004))
    for idx in range(1, n):
        x, y, dx, dy, size = map(int, stats[idx])
        if size < minimum or max(dx, dy) < max(5, radius // 2):
            continue
        if (
            frame is not None
            and min(dx, dy) <= max(2, int(min(w, h) * 0.005))
            and max(dx, dy) > 6 * min(dx, dy)
        ):
            report.setdefault("thin_edges", []).append([x, y, dx, dy])
            continue
        box = np.s_[y : y + dy, x : x + dx]
        pixels = labels[box] == idx
        names = []
        for name, _, outer in masks.values():
            if np.any(outer[box][pixels]):
                names.append(name)
        hidden = int(inside[box][pixels].sum())
        # An isolated mark close to, but entirely outside, one picture may be an ornament.
        if not hidden and len(names) < 2:
            continue
        report["risks"].append(
            {
                "box": [x, y, dx, dy],
                "objects": names,
                "pixels": size,
                "covered": hidden,
                "location": "交叠处" if len(names) > 1 else "图件下方或边缘",
            }
        )
    report["risks"].sort(key=lambda item: -item["pixels"])
    report["status"] = (
        "review" if report["risks"] or report.get("unknown") else "no_signal"
    )
    return report


def _removed(source, dest, targets, names, initial):
    """Modify only the requested slide XML. Stream media instead of loading another deck."""
    selected = {names[n]: n for n in targets}
    ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}

    def root(blob):
        return ET.fromstring(
            blob, ET.XMLParser(resolve_entities=False, no_network=True)
        )

    with ZipFile(source) as original, ZipFile(dest, "x") as changed:
        for info in original.infolist():
            name = info.filename
            if name not in selected:
                with original.open(info) as inp, changed.open(name, "w") as out:
                    shutil.copyfileobj(inp, out, 1024 * 1024)
                continue
            n = selected[name]
            page = root(original.read(info))
            for pic in page.xpath("./p:cSld/p:spTree/p:pic", namespaces=ns):
                ident = int(pic.xpath("./p:nvPicPr/p:cNvPr/@id", namespaces=ns)[0])
                if ident in targets[n]:
                    pic.getparent().remove(pic)
            changed.writestr(
                name,
                ET.tostring(
                    page, encoding="UTF-8", xml_declaration=True, standalone=True
                ),
            )
    with ZipFile(dest) as opened:
        for name, n in selected.items():
            page = root(opened.read(name))
            actual = [
                int(i)
                for i in page.xpath("./p:cSld/p:spTree/*/*/p:cNvPr/@id", namespaces=ns)
            ]
            if actual != [k for k in initial[n] if k not in targets[n]]:
                raise ValueError(f"第 {n} 页移图后对象顺序不符")


def layer_check(
    source, out, numbers=None, backend="file", width=1400, picture_roles=None
):
    """Re-open each isolated copy. Never resave the original deck."""
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_isolation import _finish
    from skill_picture_checks import classify, crop_warnings

    source, out = Path(source).resolve(), fresh(out)
    digest = sha(source)
    deck = Presentation(source)
    numbers = list(range(1, len(deck.slides) + 1)) if numbers is None else numbers
    if (
        not numbers
        or len(set(numbers)) != len(numbers)
        or any(type(i) is not int or not 1 <= i <= len(deck.slides) for i in numbers)
    ):
        raise ValueError("请按实际页码指定检查范围，每页只填一次")
    from skill_picture_checks import bindings, options

    config = options(deck, scope=picture_roles)
    roles = bindings(deck, config)
    rows, targets, initial = [], {}, {}
    for n in numbers:
        slide = deck.slides[n - 1]
        rows.append(
            {
                "page": n,
                "crop": crop_warnings(slide, deck),
                "residue": inspect_plate(slide, deck, config["overrides"], n),
            }
        )
        initial[n] = [s.shape_id for s in slide.shapes]
        texts = any(s.has_text_frame and s.text.strip() for s in slide.shapes)
        ids = [
            s.shape_id
            for s in slide.shapes
            if s.shape_type == Shape.PICTURE
            and classify(s, deck, texts, config["overrides"].get((n, s.shape_id)))[0]
            == "replace"
        ]
        if ids:
            targets[n] = ids
    names = {n: str(deck.slides[n - 1].part.partname).lstrip("/") for n in targets}
    del deck, slide
    gc.collect()
    copies = []
    with (
        tempfile.TemporaryDirectory(dir=out.parent) as tmp,
        rendering_options(timeout=300, retries=1),
    ):
        stage = Path(tmp) / "check"
        stage.mkdir()
        if targets:
            tests = [("all", targets)]
            for i in range(max(map(len, targets.values()))):
                subset = {
                    p: [ids[i]] for p, ids in targets.items() if len(ids) > max(i, 1)
                }
                if subset:
                    tests.append((f"single-{i + 1}", subset))
            for label, group in tests:
                dest = Path(tmp) / (label + ".pptx")
                _removed(source, dest, group, names, initial)
                copies.append({"test": label, "removed": group, "reopened": True})
                if backend != "file":
                    backend = render_selected(
                        dest, stage / label, width, backend, sorted(group)
                    )
                dest.unlink()
                gc.collect()
        if sha(source) != digest:
            raise ValueError("检查期间原稿有改动")
        result = {
            "backend": backend,
            "original_sha256": digest,
            "pages": rows,
            "copies": copies,
            "review": [
                p["page"]
                for p in rows
                if p["crop"] or p["residue"]["status"] == "review"
            ],
            "note": "仅检查平底上的透明前景和页内直切边，疑点需对照原图和移图结果。",
        }
        if roles:
            write(stage / "picture-roles.json", roles)
        write(stage / "layers.json", result)
        _finish(stage, out)
    return result
