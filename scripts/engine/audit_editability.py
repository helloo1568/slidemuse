#!/usr/bin/env python3
"""Inspect exported PPTX objects and compare them with the source scene."""

from __future__ import annotations

from pathlib import Path

import scene_audit
from scene_audit import (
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
    "objects",
    "pixel_hash",
    "workbook_data_matches",
]


def audit(
    pptx: Path,
    scene_path: Path | None = None,
    *,
    output_path: Path | None = None,
    legacy_fonts=False,
) -> dict:
    def font_audit(prs, scene):
        from skill_brush import audit as check_brush

        check_brush(prs, scene)
        import skill_font_embed

        if legacy_fonts:
            return {
                "legacy": True,
                "embedded": [],
                "replacements": [],
                "synthetic": [],
                "local_only": [
                    {
                        "font": "旧稿普通字体",
                        "reason": "历史候选稿未记录嵌入情况，换机前需复核",
                    }
                ],
            }
        return skill_font_embed.audit(prs, skill_font_embed.prepare(scene))

    def native_check(shape, e, errors, warnings, label):
        if e["type"] == "text":
            expected_text = e["text"]
            for offset in sorted(e.get("soft_breaks", []), reverse=True):
                if 0 < offset < len(e["text"]) and "\n" not in e["text"][offset - 1 : offset + 1]:
                    expected_text = expected_text[:offset] + "\v" + expected_text[offset:]
            import skill_font_embed
            from skill_native import validate_text

            validate_text(shape, e, expected_text, errors, warnings, label)
            if not legacy_fonts and not skill_font_embed.matches_text(shape, e):
                errors.append(label + " 字体或字重与确认的排版不同")
        if e["type"] == "line" and "ends" in e:
            from skill_native import read_ends, sizes_match

            if read_ends(shape) != e["ends"]:
                errors.append(label + " 线端样式不同")
            if "end_sizes" in e and not sizes_match(shape, e):
                errors.append(label + " 箭头尺寸不同")

    return scene_audit.audit(
        pptx,
        scene_path,
        output_path=output_path,
        font_audit=font_audit,
        native_check=native_check,
    )
