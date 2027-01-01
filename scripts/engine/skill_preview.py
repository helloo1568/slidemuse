"""Embed a real first frame, preserving presentation parts and their checksums."""

from __future__ import annotations

import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image
from pro_common import fresh, sha, write
from skill_package import CT, PRES, REL, dump, patch_package, resolve, slide_paths, xml

THUMB = REL + "/metadata/thumbnail"


def showing(source):
    with ZipFile(source) as z:
        order = slide_paths(z)
        for i, p in enumerate(order, 1):
            if xml(z.read(p)).get("show", "1").lower() not in ("0", "false", "off"):
                return i
    raise ValueError("找不到可放映的首页")


def thumbnail(source, frame, dest=None):
    """Use dest for existing documents. In-place updates are limited to our private staging files."""
    changes = {}
    with ZipFile(source) as z:
        root = xml(z.read("_rels/.rels"))
        refs = [r for r in root if r.get("Type") == THUMB]
        if (
            len(refs) > 1
            or refs
            and refs[0].get("TargetMode", "Internal") != "Internal"
        ):
            raise ValueError("文件预览关系重复或指向外部，已保留原稿")
        if refs:
            name = resolve("", refs[0].get("Target", ""))
            if not name.startswith("docProps/") or len(name.split("/")) != 2:
                raise ValueError("缩略图位于非常规位置，请核对原稿")
        else:
            index = 1
            while "rId" + str(index) in {r.get("Id") for r in root}:
                index += 1
            name = "docProps/thumbnail.jpeg"
            while name in z.namelist():
                name = name[:-5] + "-new.jpeg"
            ET.SubElement(
                root,
                "{" + REL + "}Relationship",
                Id="rId" + str(index),
                Type=THUMB,
                Target=name,
            )
            changes["_rels/.rels"] = dump(root)
        extension = Path(name).suffix.lower().lstrip(".")
        if extension not in ("jpg", "jpeg", "png"):
            raise ValueError("预览应使用 JPEG 或 PNG 格式")
        kind = "png" if extension == "png" else "jpeg"
        types = xml(z.read("[Content_Types].xml"))
        item = next((e for e in types if e.get("PartName") == "/" + name), None)
        default = next(
            (e for e in types if e.get("Extension", "").lower() == extension), None
        )
        chosen = item if item is not None else default
        if chosen is None or chosen.get("ContentType") != "image/" + kind:
            if item is None:
                item = ET.SubElement(types, "{" + CT + "}Override", PartName="/" + name)
            item.set("ContentType", "image/" + kind)
            changes["[Content_Types].xml"] = dump(types)
        canvas = xml(z.read(PRES)).find("{*}sldSz")
        with Image.open(frame) as src:
            if canvas is not None:
                w, h = int(canvas.get("cx")), int(canvas.get("cy"))
                if abs(src.width * h - src.height * w) > max(w, h) * 2:
                    raise ValueError("首页预览长宽比不符，请用当前稿件的放映图")
            image = src.convert("RGB")
        image.thumbnail((960, 960), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        image.save(buffer, kind.upper(), quality=94, subsampling=0)
        changes[name] = buffer.getvalue()
    if dest is None:
        with tempfile.TemporaryDirectory(dir=Path(source).parent) as stage:
            target = Path(stage) / "result.pptx"
            patch_package(source, target, changes)
            target.replace(source)
    else:
        patch_package(source, dest, changes)
    return {"part": name, "size": list(image.size), "frame_sha256": sha(frame)}


def export(a):
    """Render only the requested frames and atomically publish to a fresh folder."""
    from render_deck import render_selected
    from render_process import rendering_options
    from skill_isolation import _finish

    src, out = Path(a.source).resolve(), fresh(a.out)
    if a.backend == "file":
        raise ValueError("请使用实际放映软件输出预览")
    original = sha(src)
    with ZipFile(src) as z:
        count = len(slide_paths(z))
    poster = a.cmd == "poster"
    pages = a.pages if poster else [showing(src)]
    if len(set(pages)) != len(pages) or any(
        type(i) is not int or not 1 <= i <= count for i in pages
    ):
        raise ValueError("请按实际顺序选页，页码从 1 开始，不可重复")
    with (
        tempfile.TemporaryDirectory(dir=out.parent) as tmp,
        rendering_options(timeout=360, retries=1, measure_text=False),
    ):
        stage = Path(tmp) / "output"
        stage.mkdir()
        host = render_selected(src, stage / "render", 1600, a.backend, sorted(pages))
        frames = [stage / "render" / f"{i:03}.png" for i in pages]
        result = {
            "backend": host,
            "pages": pages,
            "total": count,
            "original_sha256": original,
            "can_deliver": False,
        }
        if poster:
            from skill_poster import compose

            result.update(compose(a, count, frames, stage))
        else:
            target = stage / "预览副本.pptx"
            result["thumbnail"] = thumbnail(src, frames[0], target)
            result.update(file=target.name, copy_sha256=sha(target))
        if sha(src) != original:
            raise ValueError("导出期间原稿发生变化，请重新生成预览")
        write(stage / "preview.json", result)
        _finish(stage, out)
    return dict(result, ok=True, out=str(out))
