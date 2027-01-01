"""Pick a bounded measuring set from the local catalog. Never install system fonts."""

from __future__ import annotations

from functools import lru_cache

from skill_font_catalog import chinese, faces, family_faces, library, split_file

BASIC = (
    "Microsoft YaHei",
    "DengXian",
    "SimHei",
    "SimSun",
    "Noto Sans SC",
    "Noto Sans CJK SC",
    "PingFang SC",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "Slidemuse Hei",
)
BOOK = (
    "STZhongsong",
    "STSong",
    "SimSun",
    "Noto Serif SC",
    "Noto Serif CJK SC",
    "Slidemuse Song",
)
LATIN = ("Arial", "Calibri", "Slidemuse Tech", "Liberation Sans", "DejaVu Sans")


@lru_cache(maxsize=1)
def available():
    explicit = set(
        BASIC
        + BOOK
        + LATIN
        + (
            *chinese(),
            "Slidemuse Serif",
            "DejaVu Serif",
            "KaiTi",
            "STXingkai",
            "LiSu",
            "FangSong",
            "YouYuan",
        )
    )
    kinds = {}
    result = []
    for f in faces():
        if f.italic:
            continue
        category = (
            (
                "cjk"
                if f.kind == "plain"
                or f.family in BASIC
                or f.family in ("Slidemuse Song", "Slidemuse Kai", "Slidemuse Round")
                else "display"
            )
            if f.cjk
            else (
                "latin"
                if f.kind in ("plain", "tech") or f.family == "Slidemuse Serif"
                else "art"
            )
        )
        if f.family not in explicit:
            if f.source != "user" or f.skip:
                continue
            budget = (category, f.kind)
            if kinds.get(budget, 0) >= 3:
                continue
            kinds[budget] = kinds.get(budget, 0) + 1
        result.append((*f.row(), category))
    return result


def candidates():
    return [
        f.file
        for name in BASIC
        for f in family_faces(name)
        if not f.italic and not f.bold and split_file(f.file)[1] == 0
    ]


def sample_font():
    return next(iter(candidates()), None)


def extend_catalog(basic, display, latin, art):
    groups = {"cjk": basic, "display": display, "latin": latin, "art": art}
    selected = set()
    for group in groups.values():
        rows = group[:]
        group.clear()
        for family, _, bold in rows:
            for f in family_faces(family, fetch=False):
                if not f.italic and f.bold == bold and f.row() not in selected:
                    group.append(f.row())
                    selected.add(f.row())
    for family, path, bold, kind in available():
        item = (family, path, bold)
        if item not in selected:
            groups[kind].append(item)
            selected.add(item)


@lru_cache(maxsize=128)
def variable(path):
    return any(f.variable and f.file == str(path) for f in faces())


def measured_font(path, size, heavy=False):
    from PIL import ImageFont

    file, index = split_file(path)
    font = ImageFont.truetype(str(file), size=size, index=index)
    if variable(path):
        try:
            axes = font.get_variation_axes()
            values = [
                max(a["minimum"], min(a["maximum"], 700 if heavy else 400))
                if a["name"].lower() in (b"weight", b"wght")
                else a["default"]
                for a in axes
            ]
            if values:
                font.set_variation_by_axes(values)
        except (AttributeError, ValueError, OSError):
            return font
    return font


def local_families(preferred, *, cjk=True, serif=False):
    core = ((*BOOK, *BASIC) if serif else BASIC) if cjk else LATIN
    return list(
        dict.fromkeys(
            [
                *preferred,
                *core,
                *(
                    name
                    for name, _, _, kind in available()
                    if kind == ("cjk" if cjk else "latin")
                ),
            ]
        )
    )


def extend_profiles(profiles, names):
    names.update({name: row["label"] for name, row in library().items()})
    names.update(
        {
            "Noto Serif SC": "思源宋体",
            "Noto Serif CJK SC": "思源宋体 CJK",
            "Slidemuse Hei": "随包黑体",
            "Slidemuse Serif": "随包西文衬线",
            "Slidemuse Tech": "随包科技体",
            "Ma Shan Zheng": "马善政",
            "DingTalk JinBuTi": "钉钉进步体",
        }
    )
    for f in faces():
        if f.family not in names and not f.italic:
            names[f.family] = f.info()["name"]
    for kind, (_, cjk, latin) in profiles.items():
        for is_cjk, target in ((True, cjk), (False, latin)):
            local = list(
                dict.fromkeys(
                    f.family
                    for f in faces()
                    if f.cjk == is_cjk
                    and f.kind == kind
                    and not f.italic
                    and not f.skip
                    and f.source != "bundled"
                )
            )
            first = {
                ("tech", True): ["DingTalk JinBuTi", "Slidemuse Sprint"],
                ("tech", False): ["Slidemuse Tech"],
                ("poster", True): [
                    "Slidemuse Banner",
                    "DingTalk JinBuTi",
                    "Slidemuse Marker",
                ],
                ("editorial", True): ["Slidemuse Song"],
                ("editorial", False): ["Slidemuse Serif"],
                ("brush", True): ["Ma Shan Zheng", "Slidemuse Kai"],
                ("rounded", True): ["Slidemuse Round", "YouYuan", "Slidemuse Pop"],
            }.get((kind, is_cjk), [])
            # Do not let an arbitrary system face or display style displace ordinary body fonts.
            tail = local_families([], cjk=is_cjk, serif=kind in {"editorial", "brush"})
            if kind == "rounded":
                target[:1] = list(dict.fromkeys([*first, *local[:4]]))
            target[:] = list(dict.fromkeys([*first, *target, *local[:6], *tail]))
