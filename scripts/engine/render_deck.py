#!/usr/bin/env python3
"""Render a PPTX and create a review sheet with optional source comparison."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from pptx import Presentation
from render_process import OPTIONS, execute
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
    "publish_review",
    "reference_files",
    "render_libreoffice",
    "render_powerpoint",
    "render_selected",
    "review_names",
    "review_regions",
    "sha256",
    "verify_pages",
]


def render_powerpoint(
    deck: Path,
    output: Path,
    width: int,
    height: int,
    slides: list[int] | None = None,
    *,
    require_powerpoint=False,
    require_wps=False,
) -> str:
    shell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not shell:
        raise RuntimeError("PowerPoint renderer requires Windows PowerShell")
    from skill_brush import needs_proof, rasterize

    with tempfile.TemporaryDirectory(dir=output) as tmp:
        proof = (
            Path(tmp).resolve() / "embedded.pdf"
            if not require_wps and needs_proof(deck)
            else None
        )
        copy = Path(tmp).resolve() / ("render" + deck.suffix)
        shutil.copyfile(deck, copy)
        actual = _export_office(
            copy,
            output.resolve(),
            width,
            height,
            slides,
            shell,
            proof,
            require_powerpoint,
            require_wps,
        )
        if proof:
            rasterize(
                proof, output, slides, width, height, len(Presentation(deck).slides)
            )
        return actual


def _export_office(
    deck, output, width, height, slides, shell, proof, require_powerpoint, require_wps
):
    marker = output / ".powerpoint-process.json"
    args = [
        shell,
        "-NoProfile",
        "-NonInteractive",
        "-File",
        str(Path(__file__).resolve().parents[1] / "data" / "render_powerpoint.ps1"),
        "-Deck",
        str(deck),
        "-OutputDir",
        str(output),
        "-Width",
        str(width),
        "-Height",
        str(height),
        "-ProcessMarker",
        str(marker),
        *(["-RequirePowerPoint"] if require_powerpoint else []),
        *(["-RequireWps"] if require_wps else []),
        *(["-FontProof", str(proof)] if proof else []),
        *(["-MeasureText"] if OPTIONS.get()["measure_text"] else []),
        *(
            ["-SlideNumbers", ",".join(str(n) for n in slides)]
            if slides is not None
            else []
        ),
    ]
    for attempt in range(OPTIONS.get()["retries"] + 1):
        try:
            from skill_office import export

            if not export(
                shell,
                deck,
                output,
                width,
                height,
                slides,
                marker,
                proof,
                require_powerpoint,
                require_wps,
            ):
                execute(
                    args, label="PowerPoint", retry_safe=False, powerpoint_marker=marker
                )
            actual = json.loads(marker.read_text(encoding="utf-8-sig"))["Renderer"]
            marker.unlink(missing_ok=True)
            return actual
        except RuntimeError as error:
            retryable = any(
                token in str(error)
                for token in (
                    "helper interrupted",
                    "0x80080005",
                    "OutOfMemoryException",
                    "RPC_E_CALL_REJECTED",
                    "RPC_E_SERVERCALL_RETRYLATER",
                    "PowerPoint busy",
                    "0x80010001",
                    "0x8001010A",
                    "0x800706BA",
                )
            )
            if not retryable or attempt >= OPTIONS.get()["retries"]:
                raise
            time.sleep(1.5 * (attempt + 1))


def render_libreoffice(
    deck: Path,
    output: Path,
    width: int,
    height: int,
    count: int,
    slides: list[int] | None = None,
) -> None:
    export_libreoffice(execute, deck, output, width, height, count, slides)


def render_selected(
    deck: Path, output: Path, width: int, backend: str, slides: list[int]
) -> str:
    """Render selected current-deck indices into a fresh directory, preserving indices."""
    import gc

    gc.collect()
    presentation = Presentation(deck)
    count = len(presentation.slides)
    if (
        not slides
        or len(set(slides)) != len(slides)
        or any(
            isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= count
            for n in slides
        )
    ):
        raise ValueError("Selected slide indices must be unique and inside the deck")
    if backend not in ("auto", "powerpoint", "wps", "libreoffice"):
        raise ValueError("Unknown render backend")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Selected render output must be empty")
    output.mkdir(parents=True, exist_ok=True)
    height = round(width * presentation.slide_height / presentation.slide_width)
    candidates = (
        [backend]
        if backend != "auto"
        else (
            ["wps", "powerpoint", "libreoffice"] if os.name == "nt" else ["libreoffice"]
        )
    )
    errors = []
    from skill_recovery import Checkpoint

    all_pages = slides
    for candidate in candidates:
        saved = Checkpoint(presentation, output, width, height, candidate, all_pages)
        slides = saved.restore()
        if not slides:
            return candidate
        try:
            if candidate in ("powerpoint", "wps"):
                actual = render_powerpoint(
                    deck,
                    output,
                    width,
                    height,
                    slides,
                    require_powerpoint=candidate == "powerpoint",
                    require_wps=candidate == "wps",
                )
                if actual != candidate:
                    raise RuntimeError(
                        f"Office automation returned {actual}, expected {candidate}"
                    )
                candidate = actual
            else:
                render_libreoffice(deck, output, width, height, count, slides)
            verify_pages(output, all_pages, width, height)
            saved.save()
            return candidate
        except (
            OSError,
            ValueError,
            RuntimeError,
            ImportError,
            subprocess.CalledProcessError,
        ) as error:
            saved.save(error)
            errors.append(f"{candidate}: {error}")
            (output / ".powerpoint-process.json").unlink(missing_ok=True)
            clear_rendered_pages(output, all_pages)
    raise RuntimeError("No presentation renderer succeeded: " + "; ".join(errors))
