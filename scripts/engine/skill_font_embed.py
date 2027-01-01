"""Resolve each text style before measuring and embed only permitted complete TrueType faces."""

from __future__ import annotations

import io
import struct
from functools import lru_cache

import skill_font_cloud as cloud
from skill_font_catalog import backups, family_faces, metadata, missing, split_file

MIME = "application/x-fontdata"
SLOTS = ("regular", "bold", "italic", "boldItalic")


def slot(bold, italic):
    return SLOTS[int(bool(bold)) + 2 * int(bool(italic))]


def choose_face(family, bold, italic, text):
    from pro_type import supports

    styles = sorted(
        family_faces(family, text), key=lambda f: (f.bold != bold, f.italic != italic)
    )
    if not styles:
        return None
    chosen = styles[0]
    # Native synthetic bold/italic is safe only on the actual base style.
    if (chosen.italic and not italic) or (chosen.bold and not bold and len(styles) > 1):
        return None
    return chosen if supports(chosen.file, text) else None


def runs(e):
    kind = e["type"]
    if kind == "text":
        data = e["text"]
        at = 0
        for part in e.get("spans", ()):
            if at < part["start"]:
                yield e, e, data[at : part["start"]]
            yield (
                part if "font" in part else e,
                {**e, **part},
                data[part["start"] : part["end"]],
            )
            at = part["end"]
        if at < len(data) or not data:
            yield e, e, data[at:]
    elif kind == "table":
        for i, row in enumerate(e["rows"]):
            b = bool(e.get("bold") or (not i and e.get("header", True)))
            yield (
                e,
                {"bold": b, "italic": e.get("italic", False)},
                "".join(map(str, row)),
            )
    elif kind == "chart":
        text = "".join(map(str, e["categories"])) + "".join(
            s["name"] for s in e["series"]
        )
        yield e, {}, text + "0123456789.-%"
        if e.get("data_labels") and e.get("data_label_bold"):
            yield e, {"bold": True}, "0123456789.-%"


class FontPlan:
    def __init__(self):
        self.assets = {}
        self.local = []
        self.changed = []
        self.synthetic = []
        self.lettering = []

    def record(self, face, bold, italic):
        actual = slot(face.bold, face.italic)
        wanted = slot(bold, italic)
        if actual != wanted:
            row = {"font": face.family, "requested": wanted, "available": actual}
            if row not in self.synthetic:
                self.synthetic.append(row)
        if face.skip:
            row = {"font": face.family, "style": actual, "reason": face.skip}
            if row not in self.local:
                self.local.append(row)
        else:
            self.assets[face.family, actual] = face

    def report(self):
        return {
            "embedded": [
                {"font": f.family, "style": s, "origin": f.source}
                for (_, s), f in self.assets.items()
            ],
            "local_only": self.local,
            "replacements": self.changed,
            "synthetic": self.synthetic,
            "lettering": self.lettering,
        }

    def element(self, sid, e):
        from pro_type import canonical

        if (
            "brush_glyphs" in e
        ):  # traced lettering has its own complete-font builder and audit
            if e.get("font") and e["font"] not in self.lettering:
                self.lettering.append(e["font"])
            return
        if e.get("formula"):
            from skill_equations import formula_xml

            try:
                formula_xml(e["text"])
            except ValueError:
                pass
            else:
                entry = {
                    "font": "Cambria Math",
                    "style": "math",
                    "reason": "由放映软件处理的原生公式",
                }
                if entry not in self.local:
                    self.local.append(entry)
                return
        spans = {}
        for owner, style, text in runs(e):
            key = id(owner)
            if key not in spans:
                spans[key] = (owner, {})
            styles = spans[key][1]
            pair = (bool(style.get("bold")), bool(style.get("italic")))
            styles[pair] = styles.get(pair, "") + text
        for owner, styles in spans.values():
            given = owner.get("font", "Arial")
            name = canonical(given)
            used = [choose_face(name, b, i, raw) for (b, i), raw in styles.items()]
            if not all(used):
                text = "".join(styles.values())
                reason = cloud.reason(
                    name,
                    text,
                    "未安装"
                    if not family_faces(name, fetch=False)
                    else "字形或字重不完整",
                )
                heading = (
                    e["type"] == "text"
                    and len(text) <= 16
                    and e.get("font_size", 20) >= 24
                )
                for f in backups(text, name, heading):
                    other = [
                        choose_face(f.family, b, i, raw)
                        for (b, i), raw in styles.items()
                    ]
                    if all(other):
                        name, used = f.family, other
                        break
                else:
                    raise ValueError(f"{sid}/{e['id']} {missing(text)}")
                self.changed.append(
                    {
                        "slide": sid,
                        "object": e["id"],
                        "requested": given,
                        "font": name,
                        "reason": reason,
                        "start": owner.get("start", 0),
                    }
                )
            owner["font"] = name
            for face, (b, i) in zip(used, styles):
                self.record(face, b, i)


def prepare(scene):
    from scene import walk

    plan = FontPlan()
    for slide in scene["slides"]:
        for element in walk(slide["elements"]):
            if element["type"] in {"text", "chart", "table"}:
                plan.element(slide["id"], element)
    return plan


def changes(plan, pages):
    rows = list(plan.changed)
    for meta in pages:
        for line in meta.get("measurements", []):
            note = line.get("font_match", {})
            if note.get("fallback"):
                rows.append(
                    {
                        "slide": meta["id"],
                        "object": line["id"],
                        "requested": note.get("requested_font", ""),
                        "font": note["font"],
                        "reason": note["fallback"],
                    }
                )
    return rows


def matches_text(shape, spec):
    if spec.get("formula") or "brush_glyphs" in spec:
        return (
            True  # separate native checks including the math tree and traced lettering
        )
    default = spec.get("font", "Arial")
    at = 0
    for p in shape.text_frame.paragraphs:
        for kind in ("latin", "ea"):
            if p._p.xpath(f"./a:pPr/a:defRPr/a:{kind}/@typeface") != [default]:
                return False
        if p.font.bold != spec.get("bold", False) or p.font.italic != spec.get(
            "italic", False
        ):
            return False
        for run in p.runs:
            style = next(
                (s for s in spec.get("spans", ()) if s["start"] <= at < s["end"]), {}
            )
            for kind in ("latin", "ea"):
                names = run._r.xpath(f"./a:rPr/a:{kind}/@typeface")
                if (names or [default]) != [style.get("font", default)]:
                    return False
            for flag in ("bold", "italic"):
                actual = getattr(run.font, flag)
                if (spec.get(flag, False) if actual is None else actual) != style.get(
                    flag, spec.get(flag, False)
                ):
                    return False
            at += len(run.text)
        at += 1
    return True


def _header(tt, face, raw):
    # Uncompressed EOT 2.0. Keep all tables and the original embedding flags.
    os2, names = tt["OS/2"], tt["name"]
    charset = 134 if face.cjk else 0
    header = struct.pack(
        "<IIII10sBBIHH4I2II4IH",
        0,
        len(raw),
        0x20001,
        0,
        tt.reader["OS/2"][32:42],
        charset,
        int(face.italic),
        os2.usWeightClass,
        os2.fsType,
        0x504C,
        *(getattr(os2, f"ulUnicodeRange{n}", 0) for n in range(1, 5)),
        getattr(os2, "ulCodePageRange1", 0),
        getattr(os2, "ulCodePageRange2", 0),
        struct.unpack_from(">I", tt.reader["head"], 8)[0],
        0,
        0,
        0,
        0,
        0,
    )
    for label in (
        face.family,
        names.getDebugName(2) or "Regular",
        names.getDebugName(5) or "",
        names.getDebugName(4) or face.family,
    ):
        data = label.encode("utf-16le")
        header += struct.pack("<H", len(data)) + data + b"\0\0"
    header += b"\0\0"
    return struct.pack("<I", len(header) + len(raw)) + header[4:] + raw


@lru_cache(maxsize=8)
def _payload(face):
    from fontTools.ttLib import TTFont

    path, index = split_file(face.file)
    stat = path.stat()
    raw = path.read_bytes()
    if face.source == "cloud":
        import hashlib

        if (
            hashlib.sha256(raw).hexdigest()
            != cloud.catalog()[face.family]["raw_sha256"]
        ):
            raise ValueError("扩展字体内容发生变化，请重新排版 " + face.family)
    if raw[:4] == b"ttcf":
        # Extract a complete collection member without changing the names or outlines.
        out = io.BytesIO()
        with TTFont(
            io.BytesIO(raw), fontNumber=index, recalcTimestamp=False, lazy=True
        ) as tt:
            tt.save(out, reorderTables=False)
        raw = out.getvalue()
    with TTFont(io.BytesIO(raw), lazy=True, recalcTimestamp=False) as tt:
        current = metadata(tt, path, index, face.source, stat)
        if face.skip or current != face:
            raise ValueError("字体或嵌入许可发生变化，请重新排版 " + face.family)
        return _header(tt, face, raw)


def payload(face):
    path, _ = split_file(face.file)
    stat = path.stat()
    if (
        face.skip
        or path.is_symlink()
        or stat.st_size != face.size
        or stat.st_mtime_ns != face.modified
    ):
        raise ValueError("字体或嵌入许可发生变化，请重新排版 " + face.family)
    return _payload(face)


def embed(prs, plan):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement

    if not plan.assets:
        return
    root = prs._element
    listing = root.find(qn("p:embeddedFontLst"))
    if listing is None:
        listing = OxmlElement("p:embeddedFontLst")
        root.find(qn("p:notesSz")).addnext(listing)
    root.set("embedTrueTypeFonts", "1")
    root.set("saveSubsetFonts", "0")
    entries = {}
    for n, ((family, style), face) in enumerate(
        sorted(plan.assets.items(), key=lambda a: (a[0][0], SLOTS.index(a[0][1]))), 1
    ):
        if family not in entries:
            entry = OxmlElement("p:embeddedFont")
            font = OxmlElement("p:font")
            font.set("typeface", family)
            font.set("charset", "-122" if face.cjk else "0")
            entry.append(font)
            entries[family] = entry
            listing.append(entry)
        part = Part(
            PackURI(f"/ppt/fonts/native{n}.fntdata"),
            MIME,
            prs.part.package,
            payload(face),
        )
        ref = OxmlElement("p:" + style)
        ref.set(qn("r:id"), prs.part.relate_to(part, RT.FONT))
        entries[family].append(ref)


def audit(prs, plan):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn
    from skill_brush import PREFIX

    root = prs._element
    lists = root.xpath("./p:embeddedFontLst")
    if len(lists) > 1 or (
        (plan.assets or plan.lettering)
        and (
            root.get("embedTrueTypeFonts") != "1" or root.get("saveSubsetFonts") != "0"
        )
    ):
        raise ValueError("PPT 字体嵌入设置发生变化")
    expected = dict(plan.assets)
    linked = set()
    families = set()
    for node in root.xpath("./p:embeddedFontLst/p:embeddedFont"):
        names = node.findall(qn("p:font"))
        family = names[0].get("typeface", "") if len(names) == 1 else ""
        if not family or family in families or len(node) < 2 or node[0] is not names[0]:
            raise ValueError("PPT 中有重复或无名称的嵌入字体")
        families.add(family)
        for part in list(node)[1:]:
            rid = part.get(qn("r:id"))
            if (
                rid in linked
                or rid not in prs.part.rels
                or prs.part.rels[rid].reltype != RT.FONT
            ):
                raise ValueError("PPT 中的嵌入字体链接无效 " + family)
            linked.add(rid)
            if family.startswith(PREFIX):
                if (
                    family not in plan.lettering
                    or part.tag != qn("p:regular")
                    or len(node) != 2
                ):
                    raise ValueError("PPT 中的书法字体记录有误 " + family)
                continue
            key = (family, part.tag.split("}")[-1])
            face = expected.pop(key, None)
            item = prs.part.related_part(rid)
            if not face or item.content_type != MIME or item.blob != payload(face):
                raise ValueError("PPT 中的字体或字重被替换 " + family)
    if expected:
        raise ValueError("PPT 中缺少嵌入字体 " + next(iter(expected))[0])
    if not set(plan.lettering).issubset(families):
        raise ValueError("PPT 中缺少原笔迹字体")
    if linked != {r.rId for r in prs.part.rels.values() if r.reltype == RT.FONT}:
        raise ValueError("PPT 中存在未登记的嵌入字体")
    return plan.report()
