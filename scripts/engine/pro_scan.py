"""Normalize source pages once. Record independent OCR measurements before authors make any edits."""

from __future__ import annotations

import io
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageOps
from pro_common import (
    IMAGE_SUFFIXES,
    child,
    digest,
    fresh,
    get,
    natural,
    norm,
    sha,
    write,
)
from pro_content import numbered, source_line, visible_rows
from skill_pagefit import aspect


def intersection(a, b):
    x, y, w, h = a
    l, t, u, v = b
    return max(0, min(x + w, l + u) - max(x, l)) * max(0, min(y + h, t + v) - max(y, t))


def area(a):
    return a[2] * a[3]


def same_region(a, b):
    overlap = intersection(a, b)
    return overlap / max(1, min(area(a), area(b))) > 0.6


def admit_images(source):
    if source.is_dir():
        paths = sorted(
            [
                p
                for p in source.iterdir()
                if p.suffix.lower() in IMAGE_SUFFIXES
                and p.is_file()
                and not p.is_symlink()
            ],
            key=natural,
        )
        if not paths:
            raise ValueError("未找到页面图片")
        return paths
    return [source]


def sources(source, stage, keep_notes=False):
    """Yield original-sized RGB surfaces, preserving source order and selected notes."""
    for p in admit_images(Path(source)):
        suffix = p.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            with Image.open(p) as im:
                yield ImageOps.exif_transpose(im).convert("RGB"), p.name, ""
        elif suffix == ".pdf":
            import pypdfium2 as pdfium

            doc = pdfium.PdfDocument(str(p))
            try:
                for n in range(len(doc)):
                    page = doc[n]
                    try:
                        scale = min(4, 2048 / max(page.get_size()))
                        bmp = page.render(scale=scale)
                        try:
                            yield bmp.to_pil().convert("RGB"), f"{p.name}#{n + 1}", ""
                        finally:
                            bmp.close()
                    finally:
                        page.close()
            finally:
                doc.close()
        elif suffix == ".pptx":
            from pptx import Presentation
            from pptx.enum.shapes import MSO_SHAPE_TYPE

            doc = Presentation(p)
            selected = []
            photos = {}
            for i, slide in enumerate(doc.slides, 1):
                if len(slide.shapes) == 1:
                    shape = slide.shapes[0]
                    if (
                        shape.shape_type == MSO_SHAPE_TYPE.PICTURE
                        and not shape.rotation
                        and max(
                            abs(shape.left),
                            abs(shape.top),
                            abs(shape.width - doc.slide_width),
                            abs(shape.height - doc.slide_height),
                        )
                        <= 8
                        and not any(
                            [
                                shape.crop_left,
                                shape.crop_top,
                                shape.crop_right,
                                shape.crop_bottom,
                            ]
                        )
                        and not shape._element.xpath(
                            ".//a:xfrm[@flipH='1' or @flipV='1']|.//a:blip/*[not(self::a:extLst)]"
                        )
                        and not slide._element.xpath(".//p:transition")
                    ):
                        with Image.open(io.BytesIO(shape.image.blob)) as ref:
                            if aspect(ref.size, (doc.slide_width, doc.slide_height)):
                                photos[i] = shape.image.blob
                                continue
                selected.append(i)
            if selected:
                from render_deck import render_selected

                render_selected(
                    p.resolve(), stage / "input-render", 2048, "auto", selected
                )
            for i, slide in enumerate(doc.slides, 1):
                notes = ""
                if keep_notes and slide.has_notes_slide:
                    frame = slide.notes_slide.notes_text_frame
                    notes = frame.text if frame is not None else ""
                file = (
                    io.BytesIO(photos[i])
                    if i in photos
                    else stage / "input-render" / f"{i:03}.png"
                )
                with Image.open(file) as im:
                    yield (
                        ImageOps.exif_transpose(im).convert("RGB"),
                        f"{p.name}#{i}",
                        notes,
                    )
        else:
            raise ValueError("可还原单张图片、图片目录、PDF 或图片版 PPTX")


def reconcile(detail, quick):
    """Prefer more precise boxes and separate size runs. Keep uncertain or conflicting readings visible."""
    rows = []
    consumed = set()
    for a in detail:
        rect = a["ocr_box_px"]
        nearby = [
            (j, b) for j, b in enumerate(quick) if same_region(rect, b["ocr_box_px"])
        ]
        pieces = [
            (j, b)
            for j, b in nearby
            if intersection(rect, b["ocr_box_px"]) / area(b["ocr_box_px"]) > 0.65
        ]
        pieces.sort(key=lambda pair: pair[1]["ocr_box_px"][0])
        if (
            len(pieces) > 1
            and norm("".join(b["text"] for j, b in pieces)) == norm(a["text"])
            and all(b["confidence"] >= 0.82 for j, b in pieces)
        ):
            for j, b in pieces:
                if j not in consumed:
                    rows.append(dict(b, origin="split", flags=[]))
                    consumed.add(j)
            continue
        line = dict(a, origin="detail", flags=[])
        if nearby:
            j, other = max(
                nearby, key=lambda pair: intersection(rect, pair[1]["ocr_box_px"])
            )
            alt = other["text"]
            if norm(alt) != norm(a["text"]):
                line["alternative"] = alt
                line["alternative_box"] = other["ocr_box_px"]
                line["flags"].append(
                    "数字或符号分歧"
                    if numbered(a["text"]) != numbered(alt)
                    else "两次识别不一致"
                )
                if (
                    len(norm(alt)) > len(norm(a["text"]))
                    and norm(a["text"]) in norm(alt)
                    and other["confidence"] >= 0.88
                    # The smaller pass can hallucinate a dash or 一 at a line end.
                    # Require either extra image width or better recognition before
                    # preferring the longer string. Retain the other reading for review.
                    and (
                        other["ocr_box_px"][2] - rect[2] >= max(3, rect[3] * 0.24)
                        or other["confidence"] > a["confidence"]
                    )
                    and len(nearby) == 1
                    and sum(
                        same_region(other["ocr_box_px"], c["ocr_box_px"])
                        for c in detail
                    )
                    == 1
                ):
                    line.update(
                        text=alt,
                        ocr_box_px=other["ocr_box_px"],
                        alternative=a["text"],
                        alternative_box=rect,
                        origin="combined",
                    )
            consumed.add(j)
        else:
            line["flags"].append("仅精读检出")
        rows.append(line)
    for j, item in enumerate(quick):
        if j in consumed or any(
            same_region(item["ocr_box_px"], line["ocr_box_px"]) for line in rows
        ):
            continue
        rows.append(dict(item, origin="second", flags=["补检区域，核对是否为文字"]))
    for i, row in enumerate(rows, 1):
        row["id"] = f"R{i:02}"
        if row["confidence"] < 0.90:
            row["flags"].append("低置信度")
        if source_line(row["text"]):
            row["flags"].append("原有来源标记")
        if re.search(
            r"\d\s*[一—–\-−]\s*\d|(?:^|[（(])[-−]\s*\d|^[一\-−]\D", row["text"]
        ):
            row["flags"].append("核对横线、负号或汉字一")
        if len(norm(row["text"])) == 1:
            row["flags"].append("单字符")
    return rows


def scan(
    source,
    out,
    *,
    cache=None,
    spec_path=None,
    keep_notes=None,
    only=None,
    text_only=False,
    review_path=None,
    reuse_scan=None,
):
    from pro_space import measure_page, observed_rhythm
    from skill_regions import save_plan, scan_plan

    source = Path(source).resolve()
    out = fresh(out)
    cache = Path(cache).resolve() if cache else out.parent / ".slidemuse-ppt-ocr"
    spec = get(spec_path) if spec_path else None
    from skill_transfer import apply, load

    memory = load(spec_path, review_path, reuse_scan)
    if keep_notes is None:
        keep_notes = bool(spec and spec.get("notes_requested") is True)
    if only is not None and (not only or len(set(only)) != len(only) or min(only) < 1):
        raise ValueError("页码从 1 开始，不可重复")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "inventory"
        stage.mkdir()
        refs = stage / "originals"
        refs.mkdir()
        pages = []
        space = []
        edits = {}
        count = 0
        for i, (im, label, notes) in enumerate(sources(source, stage, keep_notes), 1):
            count += 1
            if only and i not in only:
                continue
            if pages and not aspect(im.size, pages[0]["size"]):
                raise ValueError(f"第 {i} 页宽高比不同，请分组还原，避免变形")
            path = refs / f"{i:03}.png"
            im.save(path, compress_level=2)
            from skill_review import read_pair

            source_id = sha(path)
            detail, fast = read_pair(im.convert("RGB"), cache)
            if sha(path) != source_id:
                raise ValueError("识别期间还原原图有变化")
            rows = reconcile(detail, fast)
            task = {}
            if spec:
                if i > len(spec["slides"]):
                    raise ValueError("输入比内容稿页数多")
                task = spec["slides"][i - 1]
                if task.get("image_file") and task.get("image_status") == "approved":
                    ref = child(Path(spec_path).resolve().parent, task["image_file"])
                    if task.get("image_sha256") and sha(ref) != task["image_sha256"]:
                        raise ValueError(f"第 {i} 页已批准图片已被替换，请先重新核对")
                    with Image.open(ref) as origin:
                        if (
                            ImageOps.exif_transpose(origin).convert("RGB").tobytes()
                            != im.tobytes()
                            or origin.size != im.size
                        ):
                            raise ValueError(f"第 {i} 页与已批准的图片不一致")
            page = {
                "number": i,
                "id": f"s{i:02}",
                "input": label,
                "size": list(im.size),
                "source": path.relative_to(stage).as_posix(),
                "sha256": sha(path),
                "lines": rows,
                "notes": notes if keep_notes else "",
            }
            if task:
                page["approved"] = visible_rows(task)
                page["declared_assets"] = [
                    e
                    for e in task.get("elements", [])
                    if e.get("kind") == "image"
                    and e.get("separate_asset")
                    and e.get("role") not in ("background", "整页视觉底", "背景")
                ]
                if keep_notes and not page["notes"]:
                    page["notes"] = task.get("speaker_notes", "")
                page["data_objects"] = [
                    e
                    for e in task.get("elements", [])
                    if e.get("kind") in ("table", "chart")
                ]
            page["object_plan"] = scan_plan(task, im, rows)
            from skill_edit import paragraph_options

            page["object_plan"]["paragraphs"] = paragraph_options(page)
            page["object_plan"]["join_version"] = 3
            from skill_fineart import hints

            page["object_plan"]["reading_hints"] = hints(page, im)
            if text_only:
                page["declared_assets"] = []
                page["data_objects"] = []
            metrics = measure_page(
                rows, im.size, {"items": page.get("approved", [])}, im
            )
            space.append({"id": page["id"], **metrics})
            pages.append(page)
            edits[page["id"]] = {
                "correct": {},
                "extra": [],
                "ignore": {},
                "remove": {},
                "pictures": [],
                "object_map": {},
                "use_regions": [],
                "use_guides": [],
                "use_paragraphs": [],
                "use_columns": {},
                "use_shapes": [],
                "use_data": {},
                "protected": [],
                "native": [],
                "links": [],
                "checked": "",
            }
            apply(page, task, edits[page["id"]], memory)
        if spec and len(spec["slides"]) != count:
            raise ValueError("内容稿与原图总页数不一致")
        if not pages or (only and len(pages) != len(only)):
            raise ValueError("未找到指定页面")
        inventory = {
            "version": 2,
            "scope": "text_only" if text_only else "objects",
            "pages": pages,
            "source_count": count,
            "spec_sha256": sha(spec_path) if spec_path else None,
            "keep_notes": keep_notes,
        }
        overview = save_plan(stage, inventory)
        write(stage / "inventory.json", inventory)
        rhythm = observed_rhythm(pages)
        write(
            stage / "readability.json",
            {
                "pages": space,
                "observed_layout": rhythm,
                "scope": "按原图测量字高、行距和正文位置，不设篇幅下限。没有内容稿时按位置估算标题和正文。照图还原时位置提示仅供参考，保留原构图。",
            },
        )
        write(
            stage / "decisions.json",
            {"inventory_id": digest(inventory), "pages": edits},
        )
        stage.rename(out)
    return {
        "status": "needs_visual_check",
        "notes_kept": sum(bool(p["notes"]) for p in pages),
        "word_handoff": {
            p["id"]: p["object_plan"]["review_handoff"]
            for p in pages
            if "review_handoff" in p["object_plan"]
        },
        "scope": inventory["scope"],
        "object_plan": str(out / "object-plan.json"),
        **overview,
        "folder": str(out),
        "pages": len(pages),
        "lines": sum(len(p["lines"]) for p in pages),
        "readability": str(out / "readability.json"),
        "observed_layout": rhythm,
        "readability_review": [p["id"] for p in space if p["attention"]],
        "flagged": sum(bool(r["flags"]) for p in pages for r in p["lines"]),
        "next": "明确只改文字。对照原图逐行核对，在交付时标为文字可编辑版。"
        if text_only
        else "先对照 originals 和 object-plan.json 核对图件及数据。逐项填写 decisions.json 的 pictures、native、object_map，再复查单位、小字和对应关系。不能只改文字。",
    }


def verified(folder):
    folder = Path(folder).resolve()
    inventory = get(folder / "inventory.json")
    edits = get(folder / "decisions.json")
    if edits["inventory_id"] != digest(inventory) or set(edits["pages"]) != {
        p["id"] for p in inventory["pages"]
    }:
        raise ValueError("对象确认记录和原图清单不匹配")
    for page in inventory["pages"]:
        if sha(child(folder, page["source"])) != page["sha256"]:
            raise ValueError(f"{page['id']} 原图已变，请重新识别")
    from skill_regions import expand

    return inventory, expand(inventory, edits)
