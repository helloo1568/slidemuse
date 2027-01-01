#!/usr/bin/env python3
"""Render a PPTX and create a review sheet with optional source comparison."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from json_io import read_json
from pptx import Presentation
from record_work import locked_log
from render_process import OPTIONS, execute, rendering_options
from render_review import (
    _neighborhood,
    build_review,
    check_review_targets,
    clear_rendered_pages,
    export_libreoffice,
    publish_review,
    reference_files,
    review_names,
    review_regions,
    sha256,
    verify_pages,
)

__all__ = [
    "_neighborhood",
    "build_review",
    "check_review_targets",
    "clear_rendered_pages",
    "main",
    "publish_review",
    "reference_files",
    "render_cli",
    "render_libreoffice",
    "render_powerpoint",
    "render_selected",
    "review_names",
    "review_regions",
    "sha256",
    "verify_pages",
]


def render_powerpoint(deck: Path, output: Path, width: int, height: int, slides: list[int] | None = None) -> None:
    shell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not shell:
        raise RuntimeError("PowerPoint renderer requires Windows PowerShell")
    marker = output / ".powerpoint-process.json"
    execute(
        [shell, "-NoProfile", "-NonInteractive", "-File", str(Path(__file__).with_name("render_powerpoint.ps1")),
         "-Deck", str(deck), "-OutputDir", str(output), "-Width", str(width), "-Height", str(height),
         "-ProcessMarker", str(marker),
         *(["-MeasureText"] if OPTIONS.get()["measure_text"] else []),
         *(["-SlideNumbers", ",".join(str(n) for n in slides)] if slides is not None else [])],
        label="PowerPoint", retry_safe=False, powerpoint_marker=marker,
    )
    marker.unlink(missing_ok=True)


def render_libreoffice(deck: Path, output: Path, width: int, height: int, count: int,
                      slides: list[int] | None = None) -> None:
    export_libreoffice(execute, deck, output, width, height, count, slides)


def render_selected(deck: Path, output: Path, width: int, backend: str,
                    slides: list[int]) -> str:
    """Render selected current-deck indices into a fresh directory, preserving indices."""
    presentation = Presentation(deck)
    count = len(presentation.slides)
    if (not slides or len(set(slides)) != len(slides)
            or any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= count for n in slides)):
        raise ValueError("Selected slide indices must be unique and inside the deck")
    if backend not in ("auto", "powerpoint", "libreoffice"):
        raise ValueError("Unknown render backend")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Selected render output must be empty")
    output.mkdir(parents=True, exist_ok=True)
    height = round(width * presentation.slide_height / presentation.slide_width)
    candidates = [backend] if backend != "auto" else (["powerpoint", "libreoffice"] if os.name == "nt" else ["libreoffice"])
    errors = []
    for candidate in candidates:
        try:
            if candidate == "powerpoint":
                render_powerpoint(deck, output, width, height, slides)
            else:
                render_libreoffice(deck, output, width, height, count, slides)
            verify_pages(output, slides, width, height)
            return candidate
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
            errors.append(f"{candidate}: {error}")
            clear_rendered_pages(output, slides)
    raise RuntimeError("No presentation renderer succeeded: " + "; ".join(errors))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--page-spec", type=Path, help="Approved images for a visual comparison sheet")
    parser.add_argument("--slides", nargs="+", type=int, help="One-based slide numbers for spot-checking; default: all slides")
    parser.add_argument("--backend", choices=("auto", "powerpoint", "libreoffice"), default="auto")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--measure-text", action="store_true", help="Collect actual PowerPoint text bounds")
    args = parser.parse_args(argv)
    deck = args.deck.resolve()
    output = args.output.resolve()
    if not deck.is_file() or args.width < 320:
        parser.error("deck must exist and width must be at least 320 pixels")
    presentation = Presentation(deck)
    count = len(presentation.slides)
    if not count:
        parser.error("PPTX has no slides")
    if args.slides and (len(set(args.slides)) != len(args.slides) or any(not 1 <= n <= count for n in args.slides)):
        parser.error("selected slide numbers must be unique and inside the deck")
    numbers = sorted(args.slides) if args.slides else list(range(1, count + 1))
    spec = args.page_spec.resolve() if args.page_spec else None
    references = reference_files(spec, count) if spec else None
    height = round(args.width * presentation.slide_height / presentation.slide_width)
    with locked_log(output.parent / f".{output.name}-render", wait_seconds=15):
        if output.exists() and not output.is_dir():
            parser.error("output must be a directory")
        if output.exists() and any(output.iterdir()) and not args.overwrite:
            parser.error("output directory is not empty; pass --overwrite to replace its review files")
        names = review_names(output, numbers)
        inputs = list(dict.fromkeys([deck, *([spec] if spec else []), *(references or [])]))
        try:
            check_review_targets(output, names, inputs)
        except ValueError as error:
            parser.error(str(error))
        input_hashes = {path: sha256(path) for path in inputs}
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{output.name}-render-", dir=output.parent) as temporary:
            render_cli(args, presentation, deck, spec, references, numbers, height, count,
                       Path(temporary), output, names, input_hashes)


def render_cli(args, presentation, deck, spec, references, numbers, height, count,
               staging, output, names, input_hashes):
    backends = [args.backend] if args.backend != "auto" else (["powerpoint", "libreoffice"] if os.name == "nt" else ["libreoffice"])
    with rendering_options(timeout=args.timeout, retries=args.retries, measure_text=args.measure_text):
        if args.slides:
            backend = render_selected(deck, staging, args.width, args.backend, numbers)
        else:
            backend = _render_cli(backends, deck, staging, args, height, count)
    images = [staging / f"{index:03d}.png" for index in numbers]
    slides = build_review(images, staging, references, numbers)
    for slide, image in zip(slides, images):
        slide["rendered"] = str(output / image.name)
    from measured_layout import findings
    from render_environment import fingerprint, font_preflight
    fonts = font_preflight(presentation, backend)
    report = {"deck": str(deck), "deck_sha256": input_hashes[deck], "backend": backend,
              "environment": fingerprint(), "font_preflight": fonts,
              "measured_layout": [item for n in numbers if (staging / f"{n:03d}.layout.json").is_file()
                                  for item in findings(read_json(staging / f"{n:03d}.layout.json"), f"s{n:02d}")],
              "page_spec_sha256": input_hashes[spec] if spec else None,
              "slides": slides, "deck_slide_count": count, "review_sheet": str(output / "review.png"),
              "note": "Pixel differences are diagnostic only; inspect typography, clipping, content and composition manually."}
    (staging / "render-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if any(sha256(path) != expected for path, expected in input_hashes.items()):
        raise ValueError("Render input changed during rendering; previous review files were retained")
    check_review_targets(output, names, list(input_hashes))
    publish_review(staging, output, names)
    print(json.dumps({"backend": backend, "slides": len(slides), "review": str(output / "review.png"), "font_preflight": fonts}, ensure_ascii=False))


def _render_cli(backends, deck, output, args, height, count):
    numbers = list(range(1, count + 1))
    errors = []
    for candidate in backends:
        try:
            if candidate == "powerpoint":
                render_powerpoint(deck, output, args.width, height)
            else:
                render_libreoffice(deck, output, args.width, height, count)
            verify_pages(output, numbers, args.width, height)
            return candidate
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
            errors.append(f"{candidate}: {error}")
            clear_rendered_pages(output, numbers)
    raise SystemExit("No presentation renderer succeeded: " + "; ".join(errors))


if __name__ == "__main__":
    main()
