"""Rebuild the approved OFL assets from locally verified upstream files. Not shipped."""

from __future__ import annotations

import hashlib
import io
import lzma
import sys
from pathlib import Path

SOURCES = {
    "notosanssc/NotoSansSC[wght].ttf": "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
    "notosanssc/OFL.txt": "1c05c68c34f9708415aada51f17e1b0092d2cea709bf4a94cd38114f9e73d7d9",
    "barlow/Barlow-Regular.ttf": "95aa02c7c43096e0dd44d787ba6216864a67157e402adab59b35572e0c1577ea",
    "barlow/Barlow-Bold.ttf": "84e6a4d61e7c3e21f3c50ea6a4f7e5303a3467864c038be6ea3759bab8d547f9",
    "barlow/OFL.txt": "186d750eb496a4c17a76385f82be6aea2ac1cf2de074a811d63786cf374ea73f",
    "lora/Lora[wght].ttf": "822a6621ccbe8d97d20ac88c1c41f5615c9c2c202eaa75f272cd452aac6475a7",
    "lora/OFL.txt": "1d9a970809ac804b582a6ce7f0ebc4e7fefcbfd7ff6299cad35ee656a21be716",
}


def gb2312():
    return "".join(
        bytes([hi, lo]).decode("gb2312", "ignore")
        for hi in range(0xA1, 0xF8)
        for lo in range(0xA1, 0xFF)
    )


def label(tt, family, weight):
    names = tt["name"]
    names.names = [
        rec for rec in names.names if rec.nameID in (0, 5, 7, 8, 9, 10, 11, 12, 13, 14)
    ]
    ps = family.replace(" ", "") + "-" + weight
    for n, text in {
        1: family,
        2: weight,
        3: "1.0;SMUS;" + ps,
        4: family + " " + weight,
        6: ps,
        16: family,
        17: weight,
    }.items():
        names.setName(text, n, 3, 1, 0x409)


def tech(raw, weight):
    from fontTools.ttLib import TTFont

    # A distinct family avoids the Office cloud font with the upstream name.
    tt = TTFont(io.BytesIO(raw), recalcTimestamp=False)
    if "DSIG" in tt:
        del tt["DSIG"]
    label(tt, "Slidemuse Tech", weight)
    out = io.BytesIO()
    tt.save(out)
    return out.getvalue()


def static(raw, family, chinese):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    tt = TTFont(io.BytesIO(raw), recalcTimestamp=False)
    if chinese:
        extras = "〇・™℃℉㎜㎝㎞㎡㎥㎏㎗㎎㎖±×÷≈≠∑√αβγπμΩ∆Δ≥≤¥￥€£®©●○★☆→←↑↓↗↘✓✔✗✓−∞"
        uni = (
            set(range(0x20, 0x250))
            | set(range(0x2000, 0x2070))
            | set(range(0x3000, 0x3040))
        )
        uni.update(map(ord, gb2312() + extras))
        opts = subset.Options()
        opts.hinting = False
        opts.name_IDs = opts.name_languages = ["*"]
        opts.layout_features = ["kern", "locl", "liga"]
        sub = subset.Subsetter(options=opts)
        sub.populate(unicodes=uni)
        sub.subset(tt)
    instantiateVariableFont(tt, {"wght": 400}, inplace=True, optimize=False)
    if "STAT" in tt:
        del tt["STAT"]
    label(tt, family, "Regular")
    tt["OS/2"].usWeightClass = 400
    tt["OS/2"].fsSelection = (tt["OS/2"].fsSelection & ~0x21) | 0x40
    tt["head"].macStyle &= ~3
    tt["OS/2"].recalcUnicodeRanges(tt)
    if chinese:
        required = {ord(c) for c in gb2312() if "\u4e00" <= c <= "\u9fff"}
        assert len(required) == 6763 and not required.difference(tt.getBestCmap())
        tt["OS/2"].ulCodePageRange1 |= 1 << 18
    assert tt["OS/2"].fsType == 0 and "fvar" not in tt and tt["name"].getDebugName(0)
    out = io.BytesIO()
    tt.save(out)
    print(
        family,
        len(tt.getBestCmap()),
        "cmap entries",
        hashlib.sha256(out.getvalue()).hexdigest(),
    )
    return out.getvalue()


def main(directory):
    import fontTools

    if fontTools.__version__ != "4.61.1":
        raise ValueError("请使用发货环境中的 fontTools 4.61.1")
    inputs = {}
    for key, digest in SOURCES.items():
        data = (directory / key).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("上游字体或许可发生变化，请重新核对 " + key)
        inputs[key] = data
    output = {
        "SlidemuseTech-Regular.ttf": tech(
            inputs["barlow/Barlow-Regular.ttf"], "Regular"
        ),
        "SlidemuseTech-Bold.ttf": tech(inputs["barlow/Barlow-Bold.ttf"], "Bold"),
        "SlidemuseTech-OFL.txt": inputs["barlow/OFL.txt"],
        "SlidemuseHei-OFL.txt": inputs["notosanssc/OFL.txt"],
        "SlidemuseSerif-OFL.txt": inputs["lora/OFL.txt"],
        "SlidemuseHei-Regular.ttf.xz": lzma.compress(
            static(inputs["notosanssc/NotoSansSC[wght].ttf"], "Slidemuse Hei", True),
            preset=7,
        ),
        "SlidemuseSerif-Regular.ttf": static(
            inputs["lora/Lora[wght].ttf"], "Slidemuse Serif", False
        ),
    }
    folder = Path(__file__).resolve().parents[2] / "work/fonts"
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in output.items():
        print(name, len(data), hashlib.sha256(data).hexdigest())
        (folder / name).write_bytes(data)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
