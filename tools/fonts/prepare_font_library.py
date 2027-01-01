"""Reproduce pinned OFL families for SlideMuse. Each compressed object contains the renamed font and the corresponding notice."""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import io
import json
import logging
import lzma
import re
import zlib
from hashlib import sha256
from pathlib import Path

from prepare_fonts import gb2312, label

SYMBOLS = (
    "“”‘’《》〈〉、【】『』「」〔〕（）—–…￥×÷±·：！？；，。＋－／％～＜＞＃＆＠＄０１２３４５６７８９"
    "㎜㎝㎞㎡®©™℃→←↑↓‰μΩπβγη∆≤≥√＝•￥$：ⅠⅡⅢⅣⅤ﹣－／ー© ■●★℃°≠≈、　"
)

HERE = Path(__file__).resolve().parent
LIB = HERE.parents[1] / "work/fonts"
INDEX = HERE / "font-library.json"
REQUIRED = "听芯智检研发进度创新驱动项目进展中国山水春风设计数据报告"
SAMPLE = (
    REQUIRED
    + "教育未来科技文化城市金融健康绿色管理品牌风格图表装置设备实现系统公司我们一起验证样片计划"
)
HEAD = b"SMFONT1\n"


def sha(data):
    return sha256(data).hexdigest()


def pack_coverage(m):
    # The catalogue answers a yes/no glyph question without downloading or sending any text.
    bits = bytearray(8192)
    for cp, glyph in m.items():
        if cp < 65536 and glyph not in (".notdef", None):
            bits[cp >> 3] |= 1 << (cp & 7)
    return base64.b64encode(zlib.compress(bits, 9)).decode("ascii")


def to_true_type(tt):
    """Convert a static CFF outline to quadratic contours before embedding in Office."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable

    if "glyf" in tt:
        return
    if "CFF " not in tt:
        raise ValueError("不支持的字体轮廓")
    glyphset = tt.getGlyphSet()
    glyphs = {}
    for name in tt.getGlyphOrder():
        pen = TTGlyphPen(None)
        glyphset[name].draw(
            Cu2QuPen(pen, tt["head"].unitsPerEm / 1000, reverse_direction=True)
        )
        glyphs[name] = pen.glyph()
    del tt["CFF "]
    tt["loca"] = newTable("loca")
    tt["glyf"] = table = newTable("glyf")
    table.glyphOrder = tt.getGlyphOrder()
    table.glyphs = glyphs
    tt["maxp"] = maximum = newTable("maxp")
    maximum.tableVersion = 0x00010000
    maximum.numGlyphs = len(glyphs)
    maximum.maxZones = 1
    for field in (
        "maxTwilightPoints",
        "maxStorage",
        "maxFunctionDefs",
        "maxInstructionDefs",
        "maxStackElements",
        "maxSizeOfInstructions",
    ):
        setattr(maximum, field, 0)
    tt["post"].formatType = 3.0
    tt.sfntVersion = "\x00\x01\x00\x00"
    tt.recalcBBoxes = True


def prepare(data, spec, license_bytes):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    family = spec["family"]
    tt = TTFont(io.BytesIO(data), recalcTimestamp=False)
    original_flags = tt["OS/2"].fsType
    if original_flags not in (0, 8) or not re.fullmatch(r"Slidemuse [A-Za-z]+", family):
        raise ValueError("不支持修改或编辑嵌入 " + family)
    notice = license_bytes.decode("utf-8-sig")
    if (
        "\0" in notice
        or len(license_bytes) > 65536
        or "SIL OPEN FONT LICENSE" not in notice.upper()
    ):
        raise ValueError("须逐项核对许可 " + family)
    opts = subset.Options()
    opts.hinting = False
    opts.name_IDs = list(range(18))
    opts.name_languages = ["*"]
    opts.drop_tables += [
        "DSIG",
        "BASE",
        "STAT",
        "vhea",
        "vmtx",
        "VORG",
        "GDEF",
        "GSUB",
        "GPOS",
        "gasp",
        "LTSH",
        "VDMX",
        "hdmx",
        "kern",
        "FFTM",
        "meta",
    ]
    chars = gb2312() + SYMBOLS + (HERE / "hanzi-standard.txt").read_text("utf8").strip()
    chars += "₂₃₄₅₆₇₈₉₀₁⁰¹²³⁴⁵⁶⁷⁸⁹−✓㎏㎎㎞㎝℃℉‰ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ·°〈〉「」【】—€£©®™±×÷«»•₿↔→"
    included = set(range(32, 127)) | set(map(ord, chars))
    if spec.get("traditional"):
        # Use the standard codepage, independent of customer material or the host locale.
        start, stop = 0xA440, {"common": 0xC67F, "all": 0xF9FF}[spec["traditional"]]
        for i in range(start, stop):
            char = i.to_bytes(2, "big").decode("cp950", errors="ignore")
            if len(char) == 1 and "\u4e00" <= char <= "\u9fff":
                included.add(ord(char))
    if spec.get("wide"):
        included.update(range(0x4E00, 0xA000))
    subsetter = subset.Subsetter(options=opts)
    subsetter.populate(unicodes=included)
    subsetter.subset(tt)
    if "fvar" in tt:
        if [axis.axisTag for axis in tt["fvar"].axes] != ["wght"] or not spec.get(
            "weight"
        ):
            raise ValueError("必须明确指定静态字重 " + family)
        instantiateVariableFont(
            tt, {"wght": spec["weight"]}, inplace=True, optimize=False
        )
    for key in ("STAT", "DSIG", "kern"):
        if key in tt:
            del tt[key]
    cff_notice = ""
    if "CFF " in tt:
        header = tt["CFF "].cff.topDictIndex[0].rawDict
        cff_notice = "\n".join(
            header[k] for k in ("Notice", "Copyright") if header.get(k)
        )
        try:
            cff_notice = cff_notice.encode("latin-1").decode("utf8")
        except UnicodeError:
            pass
    to_true_type(tt)
    # Remove empty placeholder ideographs. Do not claim a glyph the source didn't draw.
    m = tt.getBestCmap()
    empty = {
        name
        for code, name in m.items()
        if code >= 0x4E00 and code <= 0x9FFF and not tt["glyf"][name].numberOfContours
    }
    for cmap in tt["cmap"].tables:
        if cmap.isUnicode():
            for cp, glyph in list(cmap.cmap.items()):
                if 0x4E00 <= cp <= 0x9FFF and glyph in empty:
                    del cmap.cmap[cp]
            if 0x2022 in cmap.cmap:
                cmap.cmap.setdefault(0xB7, cmap.cmap[0x2022])
    label(tt, family, "Regular")
    names = tt["name"]
    if not names.getDebugName(0):
        copyright_text = notice.split("This Font Software")[0].strip()
        if not copyright_text or len(copyright_text) > 4000:
            raise ValueError("缺少版权信息 " + family)
        names.setName(copyright_text, 0, 3, 1, 0x409)
    if cff_notice and cff_notice not in names.getDebugName(0):
        names.setName(names.getDebugName(0) + "\n" + cff_notice, 0, 3, 1, 0x409)
    if not names.getDebugName(13):
        names.setName(
            notice
            if len(notice) < 19000
            else "SIL Open Font License 1.1. See included notices.",
            13,
            3,
            1,
            0x409,
        )
    tt["head"].macStyle &= ~3
    os2 = tt["OS/2"]
    os2.usWeightClass = 400
    os2.fsSelection = (os2.fsSelection & ~0x221) | 64
    os2.ulCodePageRange1 = getattr(os2, "ulCodePageRange1", 0) | (1 << 18)
    if spec.get("traditional"):
        os2.ulCodePageRange1 |= 1 << 20
    os2.ulCodePageRange2 = getattr(os2, "ulCodePageRange2", 0)
    os2.recalcUnicodeRanges(tt)
    buf = io.BytesIO()
    tt.save(buf)
    raw = buf.getvalue()
    with TTFont(io.BytesIO(raw), lazy=True) as proof:
        mapping = proof.getBestCmap()
        hanzi = sum(0x4E00 <= c <= 0x9FFF for c in mapping)
        must = REQUIRED + "，。0123456789"
        absent = "".join(c for c in must if ord(c) not in mapping)
        if absent or hanzi < 6000:
            raise ValueError(f"{family} 不满足覆盖要求 {hanzi} {absent}")
        assert proof["name"].getDebugName(1) == family and proof["name"].getDebugName(0)
        assert (
            proof["OS/2"].fsType == original_flags
            and "fvar" not in proof
            and "glyf" in proof
        )
        assert len(raw) <= (32 << 20)
        return raw, {
            "hanzi": hanzi,
            "raw_sha256": sha(raw),
            "raw_bytes": len(raw),
            "coverage": pack_coverage(mapping),
            "fs_type": original_flags,
        }


def build_job(args):
    folder, spec, record = args
    try:
        logging.getLogger("fontTools").setLevel(logging.ERROR)
        origin = folder / spec["key"]
        data = (origin / spec["filename"]).read_bytes()
        license_bytes = (origin / spec["notice"]).read_bytes()
        if sha(data) != spec["sha256"] or sha(license_bytes) != spec["notice_sha256"]:
            raise ValueError("上游文件变更")
        raw, info = prepare(data, spec, license_bytes)
        # A cloud object always carries the complete notice as well as its font.
        content = raw if spec.get("bundled") else HEAD + license_bytes + b"\0" + raw
        packed = lzma.compress(content, preset=6)
        info.update(xz_sha256=sha(packed), bytes=len(packed))
        if not record and info != spec["output"]:
            raise ValueError("本地重建与固定发行记录不一致")
        LIB.mkdir(parents=True, exist_ok=True)
        target = LIB / (info["xz_sha256"] + ".bin")
        if target.exists():
            if sha(target.read_bytes()) != info["xz_sha256"] or target.is_symlink():
                raise ValueError("暂存文件已变化")
        else:
            with target.open("xb") as f:
                f.write(packed)
        return info, ""
    except Exception as e:  # noqa: BLE001 - report each failed face to the parent process
        return None, f"{type(e).__name__}: {e}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--record", action="store_true")
    p.add_argument("--index", type=Path, default=INDEX)
    p.add_argument("--only", nargs="+")
    p.add_argument("--jobs", type=int, default=3)
    args = p.parse_args()
    rows = json.loads(args.index.read_text("utf8"))
    selected = [
        r for r in rows if not args.only or r["family"].split()[-1] in args.only
    ]
    assert selected and len(selected) == len({r["family"] for r in selected})
    assert not args.only or set(args.only) == {
        r["family"].split()[-1] for r in selected
    }
    errors = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        tasks = {
            pool.submit(build_job, (args.folder, spec, args.record)): spec
            for spec in selected
        }
        for future in concurrent.futures.as_completed(tasks):
            row = tasks[future]
            result, error = future.result()
            if error:
                errors.append(row["family"])
                print("FAIL", row["family"], error, flush=True)
                continue
            if args.record:
                row["output"] = result
            print(row["family"], result["hanzi"], result["bytes"], flush=True)
    if args.record and (not errors or args.index != INDEX):
        args.index.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
    if errors:
        raise SystemExit(f"需复核 {errors}")


if __name__ == "__main__":
    main()
