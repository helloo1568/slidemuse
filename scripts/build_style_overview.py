#!/usr/bin/env python3
"""Label a style card, compare four style cards, or arrange a 3x2 slide preview."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from style_overview import (
    COLUMNS,
    ROWS,
    SLOTS,
    build_overview,
    check_output,
    compare_styles,
    label_overview,
)

__all__ = [
    "COLUMNS",
    "ROWS",
    "SLOTS",
    "build_overview",
    "check_output",
    "compare_styles",
    "label_overview",
    "main",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="+", type=Path, help="Layout JSON, one image to label, or four labeled cards")
    parser.add_argument("output", type=Path)
    parser.add_argument("--compare", action="store_true", help="Arrange four labeled style cards by option in a 2x2 PNG")
    parser.add_argument("--html", action="store_true", help="With --compare, also make a self-contained HTML preview")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--option", type=int, choices=range(1, 5), help="Stable number of an existing style preview")
    parser.add_argument("--name", help="Short name printed next to --option")
    parser.add_argument("--font", help="Font file for the option label; layout JSON uses its own font field")
    parser.add_argument("--width", type=int, help="Labeled output canvas width; 3840 for 4K (no source upscaling)")
    args = parser.parse_intermixed_args()
    if args.compare:
        if any(value is not None for value in (args.option, args.name, args.font, args.width)):
            parser.error("--compare uses existing labels; omit labeling options")
    elif args.html:
        parser.error("--html requires --compare")
    elif len(args.source) != 1:
        parser.error("provide one source unless using --compare")
    elif (args.option is None) != (args.name is None) or ((args.font or args.width is not None) and args.option is None):
        parser.error("labeling requires both --option and --name")
    try:
        if args.compare:
            result = compare_styles(args.source, args.output, args.overwrite, html_preview=args.html)
        elif args.option is None:
            result = build_overview(args.source[0], args.output, args.overwrite)
        else:
            result = label_overview(args.source[0], args.output, args.option, args.name,
                                    font_path=args.font, overwrite=args.overwrite,
                                    width=args.width if args.width is not None else 1600)
    except (TypeError, ValueError, OSError) as error:
        parser.exit(2, f"build_style_overview: {error}\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
