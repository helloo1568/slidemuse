#!/usr/bin/env python3
"""Label a style card, compare four style cards, or arrange a 3x2 slide preview."""

from __future__ import annotations

from pathlib import Path

import style_overview
from style_overview import (
    COLUMNS,
    ROWS,
    SLOTS,
    check_output,
    label_overview,
)

__all__ = ["COLUMNS", "ROWS", "SLOTS", "build_overview", "check_output", "compare_styles", "label_overview"]


def compare_styles(
    sources: list[Path], output: Path, overwrite: bool = False, *, html_preview: bool = False
) -> dict:
    return style_overview.compare_styles(
        sources, output, overwrite, html_preview=html_preview, title="Slidemuse PPT"
    )


def build_overview(spec_path: Path, output: Path, overwrite: bool = False) -> dict:
    return style_overview.build_overview(spec_path, output, overwrite, tag_style=True)
