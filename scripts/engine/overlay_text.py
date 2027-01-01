#!/usr/bin/env python3
"""Deterministically overlay accurate text onto background images to produce slide pages."""

from __future__ import annotations

import re

from PIL import ImageFont

DEFAULTS = {
    "font_size": 48,
    "color": "#333333",
    "align": "left",
    "valign": "top",
    "line_spacing": 1.25,
    "bold": False,
}
from skill_fonts import candidates

FONT_CANDIDATES = (
    *candidates(),
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "DejaVuSans.ttf",
)


def fail(message: str) -> None:
    raise SystemExit(f"overlay_text: {message}")


def parse_color(value: object) -> tuple[int, int, int]:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        fail(f"invalid color {value!r}; expected #RRGGBB")
    return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))


def load_font(size: int, candidates: list[str]) -> ImageFont.FreeTypeFont:
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    fail('no usable TrueType font found; pass --font PATH or set "font" in the spec')
