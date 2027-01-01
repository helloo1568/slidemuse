"""Index trusted font directories locally. Use family names outside the measuring code."""

from __future__ import annotations

import hashlib
import json
import logging
import lzma
import os
import re
import struct
import sys
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import skill_font_cloud as cloud


@lru_cache(maxsize=1)
def chinese():
    from skill_runtime import ROOT

    return json.loads((ROOT / "data" / "font-list.json").read_bytes())


def short_title(family):
    return (
        chinese().get(family, cloud.catalog().get(family, {})).get("short_title", False)
    )


BAD_NAME = re.compile(r"[\\/:<>\x00-\x1f]")
STYLES = (
    (
        "brush",
        r"书法|行楷|行书|隶书|小楷|毛笔|草书|手写|楷体|颜体|xingkai|kaiti|shuti|ma shan zheng|lishu|^lisu|stliti|script|segoe print|calligraph",
    ),
    ("rounded", r"幼圆|圆体|圆黑|圆润|软萌|youyuan|rounded|yuanti|quicksand|nunito"),
    (
        "poster",
        r"海报|琥珀|标题黑|综艺|新魏|彩云|特粗|超粗|^impact|arial black|sthupo|stxinwei|stcaiyun|display|poster|headline",
    ),
    (
        "editorial",
        r"宋体|中宋|仿宋|明朝|宋黑|simsun|zhongsong|song|mingliu|(?<!sans )serif|georgia|cambria|times new roman|garamond|baskerville|lora",
    ),
    (
        "tech",
        r"进步体|科技|数码|几何|未来|dingtalk|jinbuti|barlow|slidemuse tech|din\b|bahnschrift|orbitron|rajdhani|eurostile|mono\b",
    ),
)


def style(name):
    return next(
        (s for s, pattern in STYLES if re.search(pattern, name, re.IGNORECASE)), "plain"
    )


def restriction(flags):
    if flags is None:
        return "缺少嵌入许可信息"
    if flags & 0x0002:
        return "限制嵌入"
    if flags & 0x0004:
        return "只允许预览或打印"
    if flags & 0x0200:
        return "只允许嵌入位图"
    if flags & ~0x0108:
        return "嵌入许可标记不明确"
    return ""  # Always include the complete face, including when fsType has bit 8.


def unpack(family):
    from skill_runtime import ROOT, storage

    digest = chinese()[family]["raw_sha256"]
    stem = family.replace(" ", "")
    cache = storage() / "fonts"
    target = cache / (stem + "-" + digest[:16] + ".ttf")
    if (
        target.is_file()
        and not target.is_symlink()
        and hashlib.sha256(target.read_bytes()).hexdigest() == digest
    ):
        return target
    raw = lzma.decompress(
        (ROOT / "data" / (stem + "-Regular.ttf.xz")).read_bytes(), memlimit=64 << 20
    )
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("随包字体校验失败，请重新安装原包 " + family)
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as f:
        temp = Path(f.name)
        f.write(raw)
    try:
        try:
            os.replace(temp, target)
        except PermissionError:
            if (
                target.is_symlink()
                or hashlib.sha256(target.read_bytes()).hexdigest() != digest
            ):
                raise
    finally:
        temp.unlink(missing_ok=True)
    return target


def bundled_files():
    from skill_runtime import ROOT

    data = ROOT / "data"
    return [
        *(unpack(name) for name in chinese()),
        data / "SlidemuseTech-Regular.ttf",
        data / "SlidemuseTech-Bold.ttf",
        data / "SlidemuseSerif-Regular.ttf",
    ]


def directories():
    if os.name == "nt":
        if os.getenv("LOCALAPPDATA"):
            yield "user", Path(os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Fonts"
        yield "system", Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
    else:
        yield "user", Path.home() / ".fonts"
        yield "user", Path.home() / ".local/share/fonts"
        yield "system", Path("/usr/share/fonts")
        yield "system", Path("/usr/local/share/fonts")
        if sys.platform == "darwin":
            yield "user", Path.home() / "Library/Fonts"
            yield "system", Path("/Library/Fonts")
            yield "system", Path("/System/Library/Fonts")
        if (
            sys.platform.startswith("linux")
            and "microsoft" in os.uname().release.lower()
        ):
            yield "system", Path("/mnt/c/Windows/Fonts")


def font_paths():
    for path in bundled_files():
        yield "bundled", path
    for origin, base in directories():
        if not base.is_dir() or base.is_symlink():
            continue
        for folder, subs, files in os.walk(base):
            subs[:] = sorted(
                d
                for d in subs
                if not (Path(folder) / d).is_symlink()
                and not getattr(Path(folder) / d, "is_junction", lambda: False)()
            )
            for item in sorted(files):
                path = Path(folder) / item
                if (
                    path.suffix.casefold() in {".ttf", ".otf", ".ttc", ".otc"}
                    and not path.is_symlink()
                ):
                    yield origin, path


def split_file(file):
    # Only internal measure tokens have an index. They never become scene font names.
    parts = re.fullmatch(r"(.+\.[ot]tc)#(\d+)", str(file), re.IGNORECASE)
    return (Path(parts[1]), int(parts[2])) if parts else (Path(file), 0)


def identifiers(table):
    names = []
    for rec in table.names:
        if rec.nameID in {1, 4, 6, 16} and rec.langID in {
            0x409,
            0x804,
            0x404,
            0xC04,
            0,
        }:
            try:
                name = rec.toUnicode().strip()
                if name and len(name) <= 96 and not BAD_NAME.search(name):
                    names.append(name)
            except (UnicodeError, LookupError):
                pass
    return tuple(dict.fromkeys(names))


@dataclass(frozen=True)
class Face:
    family: str
    file: str
    bold: bool
    italic: bool
    source: str
    aliases: tuple
    kind: str
    cjk: bool
    variable: bool
    flags: int | None
    skip: str
    size: int
    modified: int

    def row(self):
        return self.family, self.file, self.bold

    def info(self):
        cn = next(
            (n for n in self.aliases if re.search(r"[\u3400-\u9fff]", n)), self.family
        )
        record = {
            "font": self.family,
            "name": cn,
            "bold": self.bold,
            "italic": self.italic,
            "origin": self.source,
            "style": self.kind,
            "cjk": self.cjk,
            "editable_embedding": not self.skip,
            "reason": self.skip,
        }
        if self.source in ("bundled", "cloud") and self.family in library():
            record["hanzi"] = library()[self.family]["hanzi"]
            record["short_title"] = short_title(self.family)
        return record


def metadata(tt, path, index, source, stat):
    table = tt["name"]
    name = table.getDebugName(1) or table.getBestFamilyName()
    if (
        not name
        or len(name) > 96
        or BAD_NAME.search(name)
        or name.startswith(("@", "SMBrush "))
    ):
        return None
    names = identifiers(table)
    os2 = tt.get("OS/2")
    flags = getattr(os2, "fsType", None)
    mac = struct.unpack_from(">H", tt.reader["head"], 44)[0]
    selection = getattr(os2, "fsSelection", 0)
    b = bool(selection & 32 or mac & 1)
    i = bool(selection & 513 or mac & 2)
    ch = bool(
        getattr(os2, "ulCodePageRange1", 0) & (1 << 18 | 1 << 20)
        or getattr(os2, "ulUnicodeRange2", 0) & (1 << 27)
        or re.search("[\u3400-\u9fff]", "".join(names))
    )
    skip = restriction(flags)
    if not skip and (
        "glyf" not in tt
        or "loca" not in tt
        or "fvar" in tt
        or any(key in tt for key in ("COLR", "SVG ", "CBDT", "sbix"))
    ):
        skip = "当前仅嵌入静态 TrueType 轮廓"
    token = str(path) + (f"#{index}" if index else "")
    kind = style(" ".join([name, *names]))
    if source in ("bundled", "cloud") and name in library():
        row = library()[name]
        names = tuple(dict.fromkeys([row["label"], *row.get("aliases", ()), *names]))
        kind = row["kind"]
    return Face(
        name,
        token,
        b,
        i,
        source,
        names,
        kind,
        ch,
        "fvar" in tt,
        flags,
        skip,
        stat.st_size,
        stat.st_mtime_ns,
    )


def read_faces(source, path):
    from fontTools.ttLib import TTFont

    stat = path.stat()
    if not 0 < stat.st_size <= 128 << 20:
        return
    with path.open("rb") as handle:
        head = handle.read(12)
    count = struct.unpack(">I", head[8:12])[0] if head[:4] == b"ttcf" else 1
    if not 1 <= count <= 256:
        return
    for index in range(count):
        with TTFont(path, fontNumber=index, lazy=True, recalcTimestamp=False) as tt:
            face = metadata(tt, path, index, source, stat)
            if face:
                yield face


def _read_all():
    seen = {}
    for source, path in font_paths():
        try:
            for face in read_faces(source, path):
                if face.family in cloud.catalog():
                    continue  # Unverified local files cannot shadow the bundled catalogue.
                seen.setdefault((face.family.casefold(), face.bold, face.italic), face)
        except Exception:
            # A damaged, missing or unsupported system face must not stop the scan.
            if source == "bundled":
                raise
    found = tuple(seen.values())
    expected = {
        (family, False) for family in (*chinese(), "Slidemuse Tech", "Slidemuse Serif")
    }
    expected.add(("Slidemuse Tech", True))
    if {
        (f.family, f.bold) for f in found if f.source == "bundled" and not f.italic
    } != expected:
        raise ValueError("随包字体不完整，请重新安装原包")
    return found


@lru_cache(maxsize=1)
def faces():
    log = logging.getLogger("fontTools.ttLib.tables._n_a_m_e")
    level = log.level
    try:
        log.setLevel(logging.CRITICAL)
        return _read_all()
    finally:
        log.setLevel(level)


@lru_cache(maxsize=1)
def library():
    return {**chinese(), **cloud.catalog()}


def fingerprint():
    known = [
        (f.family, f.bold, f.italic, f.size, f.modified, f.flags, f.source)
        for f in faces()
    ]
    known += [(family, row["raw_sha256"]) for family, row in cloud.catalog().items()]
    return hashlib.sha256(repr(known).encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def lookup():
    exact, aliases = {}, {}
    for f in faces():
        exact.setdefault(f.family.casefold(), []).append(f)
        for n in f.aliases:
            aliases.setdefault(n.casefold(), f.family)
    for family, row in cloud.catalog().items():
        for n in (family, row["label"], *row.get("aliases", ())):
            aliases.setdefault(n.casefold(), family)
    for alias, family in (
        ("钉钉进步体", "DingTalk JinBuTi"),
        ("马善政", "Ma Shan Zheng"),
        ("Barlow", "Slidemuse Tech"),
        ("随包科技体", "Slidemuse Tech"),
        ("随包黑体", "Slidemuse Hei"),
        ("随包西文衬线", "Slidemuse Serif"),
    ):
        if family.casefold() in exact:
            aliases.setdefault(alias.casefold(), family)
    for alias, term in (
        ("思源宋体", "Source Han Serif CN"),
        ("思源黑体", "Source Han Sans CN"),
    ):
        if term.casefold() in aliases:
            aliases.setdefault(alias, aliases[term.casefold()])
    # A specific installed name always wins over a generic style request.
    for alias, family in GENERIC.items():
        if family.casefold() in exact or family in cloud.catalog():
            aliases.setdefault(alias, family)
    return exact, aliases


def resolve(name):
    if not isinstance(name, str) or len(name) > 96 or BAD_NAME.search(name):
        raise ValueError("请填写字体名称，不支持文件路径")
    key = name.strip().casefold()
    exact, aliases = lookup()
    if key in exact:
        return exact[key][0].family
    return aliases.get(key, "")


def family_faces(name, text=None, *, fetch=True):
    key = resolve(name)
    if key in cloud.catalog():
        return cloud.faces(key, text, fetch)
    return lookup()[0].get(key.casefold(), ())


def regular_faces(name, text=None, *, fetch=True):
    return tuple(f.row() for f in family_faces(name, text, fetch=fetch) if not f.italic)


def classify(name):
    key = resolve(name)
    if key in library():
        return library()[key]["kind"]
    local = family_faces(name, fetch=False)
    return local[0].kind if local else style(name)


GENERIC = {
    "楷体": "Slidemuse Kai",
    "宋体": "Slidemuse Song",
    "圆体": "Slidemuse Round",
    "斜黑体": "Slidemuse Sprint",
    "马克体": "Slidemuse Marker",
    "行书": "Slidemuse Running",
    "行楷": "Slidemuse Pen",
    "草书": "Slidemuse Cursive",
    "草体": "Slidemuse Cursive",
    "像素体": "Slidemuse Pixel",
    "点阵体": "Slidemuse Dot",
}


@lru_cache(maxsize=1)
def phrases():
    names = {}
    for family, row in cloud.catalog().items():
        for n in (family, row["label"], *row.get("aliases", ())):
            names.setdefault(n, row["kind"])
    for f in faces():
        if f.italic:
            continue
        for n in (f.family, *f.aliases):
            if (
                re.search(r"[\u3400-\u9fff]", n)
                and len(n) >= 4
                or n.isascii()
                and len(n) >= 5
            ):
                names.setdefault(n, f.kind)
    names.update(
        {
            "钉钉进步体": "tech",
            "马善政": "brush",
            "随包黑体": "plain",
            "Barlow": "tech",
            "随包科技体": "tech",
            "思源黑体": "plain",
            "思源宋体": "editorial",
            "随包西文衬线": "editorial",
        }
    )
    for alias in GENERIC:
        if resolve(alias) and alias not in {"宋体", "圆体"}:
            names.setdefault(alias, classify(alias))
    return names


def nearest(name, cjk, *, headings=False):
    """Prefer the same visual genre, then a clear face in the right script."""
    from pro_type import PROFILES

    kind = classify(name)
    if not headings and kind in {"brush", "poster", "rounded"}:
        kind = "plain"
    picks = PROFILES[kind][1 if cjk else 2]
    preferred = []
    if cjk:
        original = classify(name)
        if original == "editorial":
            preferred.append("Slidemuse Song")
        elif original == "brush" and (
            headings or re.search("楷|kai|wenkai", name, re.IGNORECASE)
        ):
            preferred.append("Slidemuse Kai")
    return list(
        dict.fromkeys([*preferred, *picks, *PROFILES["plain"][1 if cjk else 2]])
    )


def missing(text):
    from pro_type import supports

    data = list(dict.fromkeys(c for c in text if not c.isspace()))
    unresolved = [
        c for c in data if not any(supports(f.file, c) for f in faces() if not f.italic)
    ]
    if not unresolved:
        return "没有单一字体能完整显示这段文字，请按语种分开设置字体后再测量"
    chars = " ".join(f"{c} (U+{ord(c):04X})" for c in unresolved[:10])
    return (
        "当前可用字体缺少字形 " + chars + "，请联网重试或提供覆盖这些字的字体后再排版"
    )


def backups(text, name, heading=False):
    from pro_type import CJK, supports

    cjk = bool(CJK.search(text))
    seen = set()
    found = False
    for family in nearest(name, cjk, headings=heading):
        for f in family_faces(family, text, fetch=False):
            if (
                f.italic
                or f in seen
                or f.skip
                or (not heading and short_title(f.family))
            ):
                continue
            seen.add(f)
            if supports(f.file, text):
                found = True
                yield f
    for f in sorted(
        faces(), key=lambda v: (bool(v.skip), v.cjk != cjk, v.kind != "plain", v.bold)
    ):
        if f.italic or f in seen or restriction(f.flags):
            continue
        if not heading and (
            f.kind in {"brush", "poster", "rounded"} or short_title(f.family)
        ):
            continue
        if supports(f.file, text):
            found = True
            yield f
    # Last resort for uncommon ideographs. Do not walk the remote catalogue.
    if not found and cjk and resolve(name) != cloud.WIDE:
        for f in family_faces(cloud.WIDE, text):
            if f not in seen and supports(f.file, text):
                yield f


def cursive_number(text, opts, requested):
    return (
        requested
        and re.search(
            r"corsiva|script|cursive|callig|handwrit|chancery|手写|花体",
            requested,
            re.IGNORECASE,
        )
        and text.isascii()
        and text.isdigit()
        and 1 <= len(text) <= 3
        and "italic" not in opts
    )


def measuring_options(text, opts, display, requested, regular, extra):
    from pro_type import supports

    weight = opts.get("bold")
    original = (
        regular_faces(requested, text)
        if requested
        else regular + (extra if display else [])
    )
    fine = [item for item in original if supports(item[1], text)]
    matches = [item for item in fine if weight is None or weight == item[2]]
    if matches:
        return matches, ""
    if fine:
        return fine, "缺少指定字重，改用可测量的字重"
    reason = "字体未安装" if requested and not original else "字体未覆盖全部文字"
    if requested:
        reason = cloud.reason(resolve(requested), text, reason)
    if cursive_number(text, opts, requested):
        # Keep two-digit section numbers in one italic family across the set.
        for name in ("Garamond", "Times New Roman", "Georgia", "Slidemuse Serif"):
            for face in family_faces(name, text, fetch=False):
                if (
                    face.bold == bool(weight)
                    and (face.italic or name == "Slidemuse Serif")
                    and supports(face.file, text)
                ):
                    return [face.row()], reason + "，已按斜体数字重新测量"
    choices = []
    kind = classify(requested)
    for f in backups(text, requested, display):
        if choices and f.kind != kind and choices[0][0] != f.family:
            break
        choices.append(f.row())
        if len(choices) >= 6:
            break
    if not choices:
        raise ValueError(missing(text))
    same = [item for item in choices if item[2] == weight]
    return same or choices, reason + "，已按替代字体重新测量"
