"""Separate annotated, non-overlapping slide objects from a registered or smooth background."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from io import BytesIO
from pathlib import Path

from json_io import read_json, write_json
from PIL import Image, ImageColor, ImageOps
from scene import asset_path


def read_image(base, name):
    data = asset_path(base, name).read_bytes()
    with Image.open(BytesIO(data)) as original:
        image = ImageOps.exif_transpose(original).convert("RGBA")
    if image.getchannel("A").getextrema() != (255, 255):
        raise ValueError(f"{name}: use an opaque slide render or use extract_assets.py with an explicit mask")
    return image.convert("RGB"), hashlib.sha256(data).hexdigest()


def regions(spec, size):
    entries = spec.get("regions")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Specify at least one object or native region")
    occupied = []
    names = {"background", "layers"}
    for entry in entries:
        key = entry["id"]
        if (not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", key)
                or key.casefold() in names):
            raise ValueError(f"Invalid, duplicate or reserved layer ID: {key}")
        names.add(key.casefold())
        if entry.get("kind") not in ("object", "native"):
            raise ValueError(f"{key}: choose object or native")
        box = entry["box"]
        if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError(f"{key}: expected integer source pixels [x,y,width,height]")
        x, y, w, h = box
        if min(x, y) < 0 or min(w, h) < 6 or x + w > size[0] or y + h > size[1]:
            raise ValueError(f"{key}: select a region inside the slide with two clear pixels on all sides")
        for other, (l, t, r, b) in occupied:
            if max(l, x) < min(r, x + w) and max(t, y) < min(b, y + h):
                raise ValueError(f"{key} overlaps {other}. Separate occluded objects using independent source assets.")
        rect = (x, y, x + w, y + h)
        occupied.append((key, rect))
        yield entry, rect


def smooth_surface(pixels, rim):
    """Fit a bilinear color surface from the empty border, without sampling the subject."""
    import numpy as np

    h, w = pixels.shape[:2]
    x, y = np.linspace(0, 1, w, dtype=np.float32), np.linspace(0, 1, h, dtype=np.float32)
    v, u = np.nonzero(rim)
    basis = np.column_stack((np.ones(len(v)), x[u], y[v], x[u] * y[v]))
    a, b, c, d = np.linalg.lstsq(basis, pixels[rim], rcond=None)[0].astype(np.float32)
    return np.clip(a + x[:, None] * b + y[:, None, None] * (c + x[:, None] * d), 0, 255).round()


def separate(entry, crop, clean):
    import numpy as np

    key = entry["id"]
    src = np.asarray(crop, dtype=np.float32)
    rim = np.ones(src.shape[:2], dtype=bool)
    rim[2:-2, 2:-2] = False
    bg = smooth_surface(src, rim) if clean is None else np.asarray(clean, dtype=np.float32)
    delta = src - bg
    difference = np.max(np.abs(delta), axis=2)
    border_error = difference[rim].max()
    if border_error > 5:
        raise ValueError(f"{key}: background mismatch at region border. Check alignment, padding or supply a clean background.")
    if difference.max() <= 5:
        raise ValueError(f"{key}: no separated content. Check for a repeated object in the clean background.")
    # A pixel-aligned clean plate can recover even faint antialiased edges.
    changed = difference > (0 if clean is not None and border_error == 0 else 5)
    # Keep the original pixels outside detected changes. Never replace the whole slide with a generated reference.
    patch = Image.fromarray(np.where(changed[..., None], bg, src).astype(np.uint8))
    if entry["kind"] == "native":
        return patch, None, "native"
    if "color" in entry:
        if not re.fullmatch(r"#[a-fA-F0-9]{6}", str(entry["color"])):
            raise ValueError(f"{key}: expected a single foreground color #RRGGBB")
        color = ImageColor.getrgb(entry["color"])
        direction = np.array(color, dtype=np.float32) - bg
        opacity = (delta * direction).sum(axis=2) / np.maximum(1, (direction * direction).sum(axis=2))
        opacity = np.clip(opacity, 0, 1)
        residual = delta - opacity[..., None] * direction
        if np.max(np.abs(residual[changed])) > 5:
            raise ValueError(f"{key}: pixels do not match the supplied foreground color. Check for multiple objects or colors.")
        asset = Image.new("RGB", crop.size, color)
        alpha = np.where(changed, np.rint(255 * opacity), 0).astype(np.uint8)
        method = "single-color-alpha"
    else:
        asset = Image.fromarray(np.where(changed[..., None], src, 0).astype(np.uint8))
        alpha = changed.astype(np.uint8) * 255
        method = "difference-mask"
    asset.putalpha(Image.fromarray(alpha))
    return patch, asset, method


def split_layers(spec_path, output):
    spec_path = spec_path.resolve()
    spec = read_json(spec_path, expect_object=True)
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new layer output directory")
    source, digest = read_image(spec_path.parent, spec["source"])
    reference = reference_hash = None
    if "clean_background" in spec:
        reference, reference_hash = read_image(spec_path.parent, spec["clean_background"])
        if reference.size != source.size:
            raise ValueError("The clean background must use the same canvas as the source")
    width, height = source.size
    elements = [{"type": "image", "id": "background", "role": "background", "path": "background.png",
                 "x": 0, "y": 0, "w": width, "h": height}]
    report = {"source_sha256": digest, "clean_background_sha256": reference_hash,
              "background_method": "registered-reference" if reference else "estimated-smooth",
              "elements": elements, "regions": [], "review_required": True}
    background = source.copy()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "layers"
        stage.mkdir()
        for entry, rect in regions(spec, source.size):
            crop = source.crop(rect)
            patch, asset, method = separate(entry, crop, reference.crop(rect) if reference else None)
            background.paste(patch, rect)
            key = entry["id"]
            report["regions"].append({"id": key, "source_box_px": entry["box"], "method": method})
            if asset is not None:
                bounds = asset.getchannel("A").getbbox()
                if not bounds:
                    raise ValueError(f"{key}: empty object")
                left, top, right, bottom = bounds
                name = f"object-{key}.png"
                asset.crop(bounds).save(stage / name)
                elements.append({"type": "image", "id": key, "role": "asset", "path": name,
                                 "x": rect[0] + left, "y": rect[1] + top, "w": right - left, "h": bottom - top})
        background.save(stage / "background.png")
        report["sha256"] = {e["path"]: hashlib.sha256((stage / e["path"]).read_bytes()).hexdigest()
                            for e in elements}
        write_json(stage / "layers.json", report)
        stage.rename(output)
    return report


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="Layer specification, or a single slide image with --auto")
    parser.add_argument("output", type=Path)
    parser.add_argument("--auto", action="store_true", help="Propose layers and repair a single slide locally")
    parser.add_argument("--portrait-models", type=Path, help="Local YuNet and MODNet directory for --auto")
    args = parser.parse_args(argv)
    if args.portrait_models and not args.auto:
        parser.error("--portrait-models requires --auto")
    try:
        if args.auto:
            from auto_layers import auto_layers
            result = auto_layers(args.spec, args.output, args.portrait_models or os.getenv("SLIDEMUSE_PORTRAIT_MODELS"))
        else:
            result = split_layers(args.spec, args.output)
    except ImportError as exc:
        option = "--with-local-ocr" if args.auto else "--with-editable"
        parser.error(f"Install {option} for layer separation. {exc}")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0
