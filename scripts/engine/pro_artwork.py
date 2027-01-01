"""Measure reference artwork and choose colours for the full-page composition plan."""

from __future__ import annotations

import itertools
import re
from pathlib import Path

from PIL import Image
from pro_common import child, natural
from pro_plan import balance_neighbors, plan_page
from pro_type import scoped_style

COLORS = {
    "dark": ("#041536", "#F4FAFF", "#F7FCFF", "#56E8E6", "#FFF09F"),
    "brush": ("#FCF8F0", "#182521", "#073F3D", "#164861", "#AA351B"),
    "poster": ("#FFF2CF", "#1D2018", "#9B280D", "#1D5738", "#9B280D"),
    "editorial": ("#FAF6EE", "#191810", "#171610", "#933820", "#8E301E"),
    "tech": ("#F6FAFC", "#0B2647", "#082844", "#006473", "#B33E14"),
    "rounded": ("#FFFAF1", "#193833", "#143951", "#80401F", "#90431E"),
    "plain": ("#FFFCF6", "#152438", "#102648", "#153D77", "#AB4915"),
}


def palette(header, look, brief=""):
    """Keep the paper, body and accent consistent when a different display face is used."""
    clauses = sorted(
        scoped_style(look, header.get("role", "content")), key=lambda v: v[1]
    )
    from skill_art import red_palette

    gold = red_palette("。".join(x for x, _ in clauses), brief)
    if gold:
        return gold
    settings = [
        p
        for p, local in clauses
        if not re.search(
            r"不用|避免|不要|不设|不做|不采用|without|avoid|(?:插图|照片|画面中|图中|插画)(?:里|用|为|的|画|中)?",
            p,
            re.IGNORECASE,
        )
        and (
            not local
            or re.search(
                r"底|背景|底色|底纹|纸色|纸面|background|theme", p, re.IGNORECASE
            )
        )
    ]
    settings.extend(
        p
        for p in re.split(r"[，。,;；\n]", brief)
        if re.search(r"全页|整页|全幅|页面背景|page background", p, re.IGNORECASE)
        and not re.search(r"不用|避免|不要|不做|不采用|without|avoid", p, re.IGNORECASE)
    )
    key = header["kind"] if not look.strip() else "plain"
    for part in settings:
        if re.search(
            r"深(?:色|蓝|墨|灰|午夜蓝|藏青|海蓝|靛蓝)[^，。]{0,3}(?:底|背景)|黑底|黑色背景|午夜蓝底|dark (?:theme|background)|navy background",
            part,
            re.IGNORECASE,
        ):
            key = "dark"
        elif re.search(
            r"(?:纯白|白色)背景|(?<!暖)白底|white background", part, re.IGNORECASE
        ):
            key = "white"
        elif key == "plain":
            for target, pattern in [
                ("brush", "宣纸|水墨|书法|国风"),
                ("poster", "丝网|版画|暖黄|招贴"),
                ("editorial", "书刊|米白|出版|摄影杂志|editorial"),
                ("tech", "蓝图|科技|科技蓝|工程图"),
                ("rounded", "儿童|童趣|亲子"),
            ]:
                if re.search(pattern, part, re.IGNORECASE):
                    key = target
                    break
    if key == "white":
        return {
            **dict(
                zip(
                    ("paper", "ink", "title", "sub", "accent"),
                    COLORS["plain"],
                    strict=True,
                )
            ),
            "paper": "#FFFFFF",
        }
    return dict(
        zip(("paper", "ink", "title", "sub", "accent"), COLORS[key], strict=True)
    )


def _assets(folder, ident):
    """Allow one file or a folder of already verified figures for the page."""
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError("配图目录不存在")
    valid = {".png", ".jpg", ".jpeg"}
    files = [
        p
        for p in folder.iterdir()
        if p.is_file() and p.stem == ident and p.suffix.lower() in valid
    ]
    store = child(folder, ident)
    if store.is_dir():
        if files:
            raise ValueError(f"{ident} 同时存在单图与同名配图目录，请保留一种输入")
        files = sorted(
            (p for p in store.iterdir() if p.is_file() and p.suffix.lower() in valid),
            key=natural,
        )
    elif len(files) > 1:
        raise ValueError(f"{ident} 存在多张同名图片，请按顺序放在同名目录")
    return [child(folder, p.relative_to(folder)) for p in files]


def fit_artwork(content, spec, artwork, only=None, *, cache=None):
    """Verify actual image proportions, then sequence the selected designs in full-deck order."""
    recent = []
    plans = []
    for slide, page in zip(content["slides"], spec["slides"], strict=True):
        key = slide["id"]
        adjusted = page
        if only is None or key in only:
            sources = _assets(artwork, key)
            if sources and slide.get("visual_plan", {}).get("kind") == "typography":
                raise ValueError(f"{key} 为纯文字页，请移除同名配图")
            if not sources and slide.get("visual_plan", {}).get("kind") != "typography":
                raise ValueError(
                    f"{key} 需要无标题和正文的配图。提供同名 PNG、JPG 或配图目录"
                )
            from skill_reading import verify_art

            verify_art(sources, slide, cache)
            ratios = []
            for path in sources:
                with Image.open(path) as picture:
                    w, h = picture.size
                    orientation = picture.getexif().get(274, 1)
                    ratios.append(
                        round(h / w if orientation in (5, 6, 7, 8) else w / h, 6)
                    )
            adjusted = {
                **page,
                "layout": {**page.get("layout", {}), "figure_ratios": ratios},
            }
        plans.append(adjusted)
    for i, (slide, adjusted) in enumerate(zip(content["slides"], plans, strict=True)):
        if only is None or slide["id"] in only:
            slide["layout"] = plan_page(spec, adjusted, slide, recent)
            slide["layout"]["figures"] = len(adjusted["layout"]["figure_ratios"])
        recent.append(slide["layout"])
    balance_neighbors(spec, plans, content["slides"])
    return content


def emphasis(items, accent):
    """Highlight one informative measurement or a comparison, preserving its printed units."""
    units = r"万亿|亿|万|千|百"
    measures = (
        r"标准箱|千瓦时|平方米|公里|千米|分钟|小时|公斤|吨|倍|元|人次|%|％|[KMG]B|km|kg"
    )
    pattern = re.compile(
        r"(?<![\d.])\d+(?:[.,]\d+)*(?:[ \t]*(?:"
        + units
        + r"))?[ \t]*(?:"
        + measures
        + r")|(?<![\d.])\d+(?:[.,]\d+)*[ \t]*(?:万亿|亿|万)(?!年)",
        re.IGNORECASE,
    )
    best = (-1, {})
    for row in items:
        if row["role"] not in {"body", "evidence", "claim", "reason", "action"}:
            continue
        found = list(pattern.finditer(row["text"]))
        if not found:
            continue
        # Never colour every number in a list. Prefer an explicit pair over a detached total.
        match = found[:1]
        rank = 2 if row["role"] == "claim" else 1
        for first, second in itertools.pairwise(found):
            left = re.sub(r"[\d.,\s]", "", first[0])
            right = re.sub(r"[\d.,\s]", "", second[0])
            if (
                left == right
                and first[0] != second[0]
                and second.start() - first.end() <= 16
            ):
                match = [first, second]
                rank += 3
                break
        if rank > best[0]:
            best = (
                rank,
                {
                    row["id"]: [
                        {
                            "start": m.start(),
                            "end": m.end(),
                            "color": accent,
                            "bold": True,
                        }
                        for m in match
                    ]
                },
            )
    return best[1]
