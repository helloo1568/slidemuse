"""Selective PPTX updates using logical slide order, without rewriting unrelated parts."""

from __future__ import annotations

import copy
import posixpath
import re
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as ET
from pptx.oxml.ns import qn

REL = "http://schemas.openxmlformats.org/package/2006/relationships"
REF = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
PRES = "ppt/presentation.xml"


def xml(raw):
    return ET.fromstring(raw, ET.XMLParser(resolve_entities=False, no_network=True))


def dump(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def rels(path):
    return posixpath.join(
        posixpath.dirname(path), "_rels", posixpath.basename(path) + ".rels"
    )


def resolve(parent, target):
    if "\\" in target or ":" in target or "\0" in target:
        raise ValueError("幻灯片内部目标无效")
    path = posixpath.normpath(posixpath.join(posixpath.dirname(parent), target)).lstrip(
        "/"
    )
    if path in ("", ".", "..") or path.startswith("../"):
        raise ValueError("幻灯片内部目标越界")
    return path


def structure(source):
    """Read XML only for metadata and edits. Never save this in-memory deck.
    Edited slide XML goes back via patch_package using the original binary parts.
    """
    from io import BytesIO

    from pptx import Presentation

    with BytesIO() as buffer:
        with ZipFile(source) as src, ZipFile(buffer, "w") as dst:
            for info in src.infolist():
                path = info.filename
                if path.lower().endswith((".xml", ".rels", ".vml")):
                    dst.writestr(path, src.read(info))
                elif not info.is_dir():
                    dst.writestr(path, b"")
        buffer.seek(0)
        return Presentation(buffer)


def slide_paths(archive):
    root = xml(archive.read(PRES))
    refs = {
        r.get("Id"): resolve(PRES, r.get("Target"))
        for r in xml(archive.read(rels(PRES)))
        if r.get("Type") == REF + "slide" and r.get("TargetMode") != "External"
    }
    slides = [
        refs[n.get(qn("r:id"))]
        for n in root.findall("./" + qn("p:sldIdLst") + "/" + qn("p:sldId"))
    ]
    if len(slides) != len(set(slides)) or not slides:
        raise ValueError("文稿页序不唯一或为空")
    return slides


def add_link(relationships, parent, part, kind):
    relative = posixpath.relpath(part, posixpath.dirname(parent))
    for ref in relationships:
        if (
            ref.get("Type") == REF + kind
            and ref.get("TargetMode") != "External"
            and resolve(parent, ref.get("Target")) == part
        ):
            return ref.get("Id")
    used = {r.get("Id") for r in relationships}
    number = len(used) + 1
    while f"rId{number}" in used:
        number += 1
    ident = "rId" + str(number)
    ET.SubElement(
        relationships,
        "{" + REL + "}Relationship",
        Id=ident,
        Type=REF + kind,
        Target=relative,
    )
    return ident


def patch_package(source, dest, changes):
    """Stream originals, preserve their compression and timestamps, and verify written members."""
    if Path(dest).exists() or Path(dest).is_symlink():
        raise FileExistsError(dest)
    with ZipFile(source) as src:
        names = src.namelist()
        if len(set(names)) != len(names) or any(
            n.startswith("_xmlsignatures/") for n in names
        ):
            raise ValueError("文件含重复项或数字签名，请使用可修改的普通副本")
        pending = {
            k: v for k, v in changes.items() if k not in names or src.read(k) != v
        }
        if not pending:
            with open(source, "rb") as orig, open(dest, "xb") as new:
                shutil.copyfileobj(orig, new, 1 << 20)
            return
        with ZipFile(dest, "x", compression=ZIP_DEFLATED) as out:
            for info in src.infolist():
                if info.filename in pending:
                    out.writestr(copy.copy(info), pending[info.filename])
                else:
                    item = copy.copy(info)
                    if (
                        hasattr(item, "compress_level")
                        and item.compress_type == ZIP_DEFLATED
                    ):
                        item.compress_level = 1
                    with src.open(info) as orig, out.open(item, "w") as new:
                        shutil.copyfileobj(orig, new, 65536)
            for name in sorted(pending.keys() - set(names)):
                if (
                    not re.fullmatch(r"[A-Za-z0-9._/-]+", name)
                    or name.startswith("/")
                    or ".." in name.split("/")
                ):
                    raise ValueError("新文件名无效")
                out.writestr(name, pending[name])
        with ZipFile(dest) as check:
            if set(check.namelist()) != set(names) | pending.keys():
                raise ValueError("副本重开时校验失败")
            for entry in src.infolist():
                if entry.filename not in pending:
                    saved = check.getinfo(entry.filename)
                    if (entry.CRC, entry.file_size) != (saved.CRC, saved.file_size):
                        raise ValueError("副本内未改项目校验失败 " + entry.filename)
            for name, content in pending.items():
                if check.read(name) != content:
                    raise ValueError("副本文件与计划不符 " + name)


def font_parts(archive, faces):
    """Embed newly selected faces while retaining existing family slots and relationship IDs."""
    from skill_font_embed import MIME, payload, slot

    if not faces:
        return {}
    root = xml(archive.read(PRES))
    relationships = xml(archive.read(rels(PRES)))
    types = xml(archive.read("[Content_Types].xml"))
    current = root.find(qn("p:embeddedFontLst"))
    if current is None:
        current = ET.Element(qn("p:embeddedFontLst"))
        root.find(qn("p:notesSz")).addnext(current)
    changes = {}
    registry = {entry.find(qn("p:font")).get("typeface"): entry for entry in current}
    for f in sorted(faces, key=lambda x: (x.family, x.bold, x.italic)):
        if f.skip:
            raise ValueError(f.family + " 不能嵌入可编辑文件")
        name = f.family
        if name not in registry:
            entry = ET.SubElement(current, qn("p:embeddedFont"))
            ET.SubElement(
                entry, qn("p:font"), typeface=name, charset="-122" if f.cjk else "0"
            )
            registry[name] = entry
        entry = registry[name]
        style = slot(f.bold, f.italic)
        ref = entry.find(qn("p:" + style))
        blob = payload(f)
        if ref is not None:
            path = next(
                (
                    resolve(PRES, r.get("Target"))
                    for r in relationships
                    if r.get("Type") == REF + "font"
                    and r.get("Id") == ref.get(qn("r:id"))
                ),
                None,
            )
            if not path:
                raise ValueError("原有字体关系无效 " + name)
            if archive.read(path) != blob:
                # A deck from an earlier version may contain the smaller signed font.
                if not name.startswith("Slidemuse "):
                    raise ValueError("原文件含不同版本的同名字体 " + name)
                changes[path] = blob
        else:
            i = 1
            while (
                path := f"ppt/fonts/additional{i}.fntdata"
            ) in archive.namelist() or path in changes:
                i += 1
            changes[path] = blob
            ident = add_link(relationships, PRES, path, "font")
            ref = ET.SubElement(entry, qn("p:" + style))
            ref.set(qn("r:id"), ident)
            if not any(
                n.get("Extension") == "fntdata" and n.get("ContentType") == MIME
                for n in types
            ):
                ET.SubElement(
                    types, "{" + CT + "}Override", PartName="/" + path, ContentType=MIME
                )
    if changes:
        root.set("embedTrueTypeFonts", "1")
        root.set("saveSubsetFonts", "0")
        changes.update(
            {
                PRES: dump(root),
                rels(PRES): dump(relationships),
                "[Content_Types].xml": dump(types),
            }
        )
    return changes
