#!/usr/bin/env python3
"""Render a PPTX and create a review sheet with optional source comparison."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from json_io import read_json
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageStat
from pptx import Presentation
from record_work import locked_log
from render_process import OPTIONS, execute, rendering_options


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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
    office = shutil.which("soffice") or shutil.which("libreoffice")
    raster = shutil.which("pdftoppm")
    inspector = shutil.which("pdfinfo")
    if not office or not raster or not inspector:
        raise RuntimeError("LibreOffice renderer requires soffice, pdftoppm and pdfinfo on PATH")
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        # PDF page indices must remain identical to the original PPTX indices,
        # including slides excluded from the presentation's slide show.
        export_filter = "pdf:impress_pdf_Export:" + json.dumps({
            "ExportHiddenSlides": {"type": "boolean", "value": "true"},
            "ExportNotesPages": {"type": "boolean", "value": "false"},
        }, separators=(",", ":"))
        execute(
            [office, "-env:UserInstallation=" + temp_dir.as_uri(), "--headless", "--convert-to", export_filter,
             "--outdir", str(temp_dir), str(deck)],
            label="LibreOffice",
        )
        pdf = temp_dir / (deck.stem + ".pdf")
        if not pdf.is_file():
            raise RuntimeError("LibreOffice did not produce a PDF")
        metadata = execute([inspector, str(pdf)], label="Poppler PDF inspection")
        page_count = re.search(r"^Pages:\s*(\d+)\s*$", metadata, re.MULTILINE)
        if page_count is None or int(page_count[1]) != count:
            actual = page_count[1] if page_count else "unknown"
            raise RuntimeError(f"LibreOffice PDF has {actual} pages for {count} PPTX slides; page identity cannot be verified")
        wanted = slides if slides is not None else list(range(1, count + 1))
        for first, last in ([(1, count)] if slides is None else [(n, n) for n in wanted]):
            execute(
                [raster, "-f", str(first), "-l", str(last), "-png", "-r", "144", str(pdf), str(temp_dir / "slide")],
                label="Poppler",
            )
        pages = {int(path.stem.rsplit("-", 1)[1]): path for path in temp_dir.glob("slide-*.png")}
        if set(pages) != set(wanted):
            raise RuntimeError(f"LibreOffice rendered {len(pages)} of {count} slides")
        for index in wanted:
            page = pages[index]
            with Image.open(page) as image:
                ImageOps.pad(image.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS, color="white").save(output / f"{index:03d}.png")


def verify_pages(output: Path, numbers: list[int], width: int, height: int) -> None:
    for number in numbers:
        with Image.open(output / f"{number:03d}.png") as page:
            if page.format != "PNG":
                raise ValueError(f"Renderer did not produce a PNG for slide {number}")
            if page.size != (width, height):
                raise ValueError(f"Renderer produced incorrect dimensions for slide {number}: "
                                 f"{page.width}x{page.height}, expected {width}x{height}")
            page.verify()


def clear_rendered_pages(output: Path, numbers: list[int]) -> None:
    for number in numbers:
        for suffix in ("png", "layout.json"):
            (output / f"{number:03d}.{suffix}").unlink(missing_ok=True)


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


def reference_files(spec_path: Path, count: int) -> list[Path]:
    spec = read_json(spec_path)
    slides = spec.get("slides", [])
    if len(slides) != count:
        raise ValueError("Page Spec slide count differs from the PPTX")
    result = []
    for slide in slides:
        if slide.get("image_status") not in ("approved", "revision"):
            raise ValueError(f"Reference slide {slide.get('id')} has no approved or historical image")
        source = (spec_path.parent / slide["image_file"]).resolve()
        if not source.is_relative_to(spec_path.parent.resolve()):
            raise ValueError(f"Reference image escapes Page Spec directory: {slide['image_file']}")
        if not source.is_file():
            raise ValueError(f"Reference image is missing: {source}")
        result.append(source)
    return result


def _neighborhood(image: Image.Image, combine) -> Image.Image:
    """Per-channel extrema over a 3x3 neighborhood without wrapping at page edges."""
    for dx, dy in ((1, 0), (0, 1)):
        left, right = image.copy(), image.copy()
        left.paste(image, (-dx, -dy))
        right.paste(image, (dx, dy))
        image = combine(image, combine(left, right))
    return image


def review_regions(source: Image.Image, rendered: Image.Image, diff: Image.Image,
                   source_size: tuple[int, int]) -> list[dict]:
    """Mark up to three areas to inspect on the difference panel only. Never grade a page."""
    if not diff.getbbox():
        return []

    def outside(a, b):
        # Ignore a one-thumbnail-pixel shift, including antialiased edge colors.
        return ImageChops.lighter(
            ImageChops.subtract(a, _neighborhood(b, ImageChops.lighter)),
            ImageChops.subtract(_neighborhood(b, ImageChops.darker), a),
        )

    red, green, blue = ImageChops.lighter(outside(source, rendered), outside(rendered, source)).split()
    delta = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    # Rank local concentrations of visible changes. An isolated digit can have
    # almost no effect on the page-wide mean. Suppress specks and repeated hits.
    density = delta.point(lambda v: 255 if v >= 42 else 0).filter(ImageFilter.BoxBlur(7))
    width, height = source_size
    scale = min(source.width / width, source.height / height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    x, y = round((source.width - w) / 2), round((source.height - h) / 2)
    density = density.crop((x, y, x + w, y + h))
    draw = ImageDraw.Draw(diff)
    regions = []
    for _ in range(3):
        peak = density.getextrema()[1]
        if peak < 12:  # fewer than about ten changed pixels in a 15x15 window
            break
        cy, cx = divmod(density.tobytes().index(peak), w)
        left, top = max(0, cx - 36), max(0, cy - 22)
        right, bottom = min(w, cx + 37), min(h, cy + 23)
        draw.rectangle((x + left, y + top, x + right - 1, y + bottom - 1), outline="#ffb443")
        x0, y0 = int(left * width / w), int(top * height / h)
        x1, y1 = (right * width + w - 1) // w, (bottom * height + h - 1) // h
        regions.append({"source_box_px": [x0, y0, x1 - x0, y1 - y0]})
        density.paste(0, (cx - 72, cy - 44, cx + 73, cy + 45))
    return regions


def build_review(images: list[Path], output: Path, references: list[Path] | None,
                 slide_numbers: list[int] | None = None) -> list[dict]:
    numbers = range(1, len(images) + 1) if slide_numbers is None else slide_numbers
    if not images or len(numbers) != len(images):
        raise ValueError("Review requires one slide number per rendered image")
    if any(i < 1 or (references and i > len(references)) for i in numbers):
        raise ValueError("Review slide number outside the available page range")
    with Image.open(images[0]) as first:
        thumb_w = max(1, min(640, round(960 * first.width / first.height)))
        thumb_h = max(1, min(960, round(thumb_w * first.height / first.width)))
    row_height = thumb_h + 28
    sheet = Image.new("RGB", (thumb_w * (3 if references else 1), row_height * len(images)), "#f3f4f6")
    draw = ImageDraw.Draw(sheet)
    report = []
    for index, path in zip(numbers, images):
        with Image.open(path) as opened:
            rendered = ImageOps.pad(opened.convert("RGB"), (thumb_w, thumb_h), method=Image.Resampling.LANCZOS, color="white")
            original_size = list(opened.size)
        parts = [rendered]
        item = {"slide": index, "rendered": str(path), "rendered_sha256": sha256(path), "size": original_size}
        if references:
            with Image.open(references[index - 1]) as opened:
                oriented = ImageOps.exif_transpose(opened)
                source_size = oriented.size
                source = ImageOps.pad(oriented.convert("RGB"), (thumb_w, thumb_h), method=Image.Resampling.LANCZOS, color="white")
                oriented.close()
            diff = ImageChops.difference(rendered, source)
            item["reference"] = str(references[index - 1])
            item["reference_sha256"] = sha256(references[index - 1])
            item["mean_absolute_difference"] = round(sum(ImageStat.Stat(diff).mean) / 3, 2)
            item["review_regions"] = review_regions(source, rendered, diff, source_size)
            parts = [source, rendered, diff]
        y = len(report) * row_height
        label = f"Slide {index:03d}" + ("  |  source / render / difference" if references else "")
        if item.get("review_regions"):
            label += "  |  inspect amber boxes"
        draw.text((8, y + 7), label, fill="#172b4d")
        for column, part in enumerate(parts):
            sheet.paste(part, (column * thumb_w, y + 28))
        report.append(item)
    # Resume jobs may still have a valid review. Publish only a complete PNG.
    with tempfile.TemporaryDirectory(dir=output, prefix=".sheet-") as staging:
        target = Path(staging) / "review.png"
        sheet.save(target)
        os.replace(target, output / "review.png")
    return report


def review_names(output: Path, numbers: list[int]) -> set[str]:
    names = {"review.png", "render-report.json"}
    names.update(f"{n:03d}{suffix}" for n in numbers for suffix in (".png", ".layout.json"))
    if output.is_dir():
        names.update(path.name for path in output.iterdir()
                     if re.fullmatch(r"\d{3,}\.(?:png|layout\.json)", path.name))
    return names


def check_review_targets(output: Path, names: set[str], inputs: list[Path]) -> None:
    """Protect inputs against every write and stale-render deletion, before rendering."""
    for name in names:
        target = output / name
        if any(target.resolve() == source or (target.exists() and target.samefile(source)) for source in inputs):
            raise ValueError(f"render outputs must not overwrite the deck, Page Spec or reference images: {target}")
        if target.exists() and not target.is_file():
            raise ValueError(f"Review output path is not a file: {target}")


def publish_review(staged: Path, output: Path, names: set[str]) -> None:
    """Publish a complete review, rolling back file replacement errors."""
    output.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=f".{output.name}-previous-", dir=output.parent))
    moved = []
    published = []
    try:
        for name in sorted(names):
            target = output / name
            if target.exists() or target.is_symlink():
                os.replace(target, backup / name)
                moved.append(name)
        for name in sorted(names):
            source = staged / name
            if source.is_file():
                os.replace(source, output / name)
                published.append(name)
    except BaseException as error:
        try:
            for name in reversed(published):
                (output / name).unlink()
            for name in reversed(moved):
                os.replace(backup / name, output / name)
        except OSError as restore_error:
            # Keep the backup outside the temporary render directory if even
            # rollback is blocked (for example by permissions or a full disk).
            raise RuntimeError(f"Review publication failed; previous files remain in {backup}: {restore_error}") from error
        shutil.rmtree(backup)
        raise
    else:
        shutil.rmtree(backup)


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
