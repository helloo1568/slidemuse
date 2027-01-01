#!/usr/bin/env python3
"""Deterministically overlay accurate text onto background images to produce slide pages."""

from __future__ import annotations

from overlay_fonts import (
    DEFAULTS,
    fail,
    load_font,
    parse_color,
)
from overlay_fonts import FONT_CANDIDATES as SYSTEM_FONTS
from skill_fonts import candidates

__all__ = ["DEFAULTS", "FONT_CANDIDATES", "fail", "load_font", "parse_color"]

FONT_CANDIDATES = (*candidates(), *SYSTEM_FONTS)
