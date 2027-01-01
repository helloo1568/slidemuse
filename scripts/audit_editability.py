#!/usr/bin/env python3
"""Inspect exported PPTX objects and compare them with the source scene."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import BadZipFile

from scene_audit import (
    audit,
    color_hex,
    expected_geometry,
    group_transform_matches,
    kind,
    objects,
    pixel_hash,
    workbook_data_matches,
)

__all__ = [
    "audit",
    "color_hex",
    "expected_geometry",
    "group_transform_matches",
    "kind",
    "main",
    "objects",
    "pixel_hash",
    "workbook_data_matches",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--scene", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return nonzero for warnings as well as errors",
    )
    args = parser.parse_args()
    try:
        report = audit(args.pptx, args.scene, output_path=args.output)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, BadZipFile) as error:
        parser.exit(2, f"audit_editability: {error}\n")
    print(json.dumps(report, ensure_ascii=True, indent=2))
    raise SystemExit(1 if report["errors"] or (args.strict and report["warnings"]) else 0)


if __name__ == "__main__":
    main()
