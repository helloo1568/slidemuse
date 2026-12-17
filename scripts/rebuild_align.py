"""Align native Scene text against source images, then verify each changed page."""
from __future__ import annotations

import argparse
import copy
import itertools
import shutil
import tempfile
from pathlib import Path

import numpy as np
from build_editable_ppt import build_deck
from json_io import read_json, write_json
from PIL import Image, ImageChops, ImageOps
from render_deck import build_review, reference_files, render_selected, sha256
from scene import asset_path, load_scene, walk

ART_EFFECTS = {"text_gradient", "text_outline", "text_arc", "text_warp", "text_depth"}


def translation(reference, rendered):
    """Correlate stroke profiles. Ignore flat, weak or ambiguous matches."""
    offsets = []
    for axis in (1, 0):
        def profile(a, axis=axis):
            return np.abs(np.diff(a, axis=axis)).sum(axis=1-axis, dtype=float)

        a, b = profile(reference), profile(rendered)
        if min(len(a), len(b)) < 10 or min(a.sum(), b.sum()) < 1000:
            return None
        a -= a.mean()
        b -= b.mean()
        power = np.linalg.norm(a) * np.linalg.norm(b)
        if power < 1:
            return None
        radius = min(64, len(a) // 3)
        center = len(a) - 1
        scores = np.correlate(a, b, "full")[center-radius:center+radius+1] / power
        best = int(scores.argmax())
        if scores[best] < .48:
            return None
        offsets.append(best - radius if scores[best] > scores[radius] + .02 else 0)
    if max(map(abs, offsets)) < 3:
        return None
    # Refine the projected offsets against the actual glyphs, including grid backgrounds.
    h, w = reference.shape

    def error(dx, dy):
        l, t, r, b = max(0, -dx), max(0, -dy), min(w, w-dx), min(h, h-dy)
        return np.abs(rendered[t:b, l:r] - reference[t+dy:b+dy, l+dx:r+dx]).mean()

    x, y = offsets
    score, dx, dy = min((error(i, j), i, j) for i in range(x-3, x+4) for j in range(y-3, y+4))
    initial = error(0, 0)
    if max(abs(dx), abs(dy)) >= 3 and score < initial * .85:
        return dx, dy, score / initial
    return None


def rectangle(e):
    return e["x"], e["y"], e["x"] + e["w"], e["y"] + e["h"]


def overlap(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def proposals(slide, canvas, source, render, jobs=None, fonts=None):
    if source.stat().st_size == render.stat().st_size and sha256(source) == sha256(render):
        return [], []
    with Image.open(render) as im:
        w, h = im.size
        image = im.convert("RGB")
    with Image.open(source) as im:
        ref = ImageOps.exif_transpose(im)
        if abs(ref.width * h / ref.height - w) > 2:
            return [], ["aspect-mismatch"]
        original = ref.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
    reference = np.asarray(original.convert("L"), dtype=np.int16)
    rendered = np.asarray(image.convert("L"), dtype=np.int16)
    sx, sy = w / canvas["width"], h / canvas["height"]
    moves, warnings = [], []
    text = [e for e in slide["elements"] if e["type"] == "text"]
    for e in text:
        if e.get("rotation") or not e.get("text", "").strip():
            continue
        x, y, r, b = rectangle(e)
        left, top, end, bottom_px = round(x*sx), round(y*sy), round(r*sx), round(b*sy)
        crop = np.s_[top:bottom_px, left:end]
        bounds = (left, top, end, bottom_px)
        if np.array_equal(reference[crop], rendered[crop]) and original.crop(bounds) == image.crop(bounds):
            continue
        pad = min(48, max(10, round(e["h"] * sy * .5)))
        l, t = max(0, round(x*sx) - pad), max(0, round(y*sy) - pad)
        right, bottom = min(w, round(r*sx) + pad), min(h, round(b*sy) + pad)
        area = np.s_[t:bottom, l:right]
        offset = translation(reference[area], rendered[area])
        if jobs is not None and w == 1600 and (not offset or offset[2] > .25):
            from rebuild_typography import screen, script
            protected = not ART_EFFECTS.isdisjoint(e) or any(k in e for k in ("spans", "brush_stroke", "tracking_pt"))
            families = (fonts or {}).get(script(e["text"]), ())
            job = None
            if not protected and min(end-left, bottom_px-top) >= 12:
                change = reference[crop] - rendered[crop]
                balance = abs(int(change.sum()))
                magnitude = int(np.abs(change).sum())
                # Skip tiny antialiasing differences and balanced subpixel shifts.
                rich = balance > max(1200, .02*magnitude) and np.count_nonzero(np.abs(change) > 32) >= 36
                if not rich and magnitude >= 1200 and len(e["text"]) >= 4 and "\n" not in e["text"]:
                    def extent(pixels):
                        cols = np.flatnonzero(np.max(np.abs(pixels - int(pixels[0, 0])), axis=0) > 40)
                        return int(np.ptp(cols)) if len(cols) else 0

                    old_width = extent(rendered[crop])
                    rich = abs(extent(reference[crop])-old_width) > max(8, old_width*.04)
                if not rich and magnitude < 1200:
                    delta = ImageChops.difference(original.crop(bounds), image.crop(bounds))
                    rich = max(c[1] for c in delta.getextrema()) > 48
            else:
                rich = False
            if rich:
                from rebuild_rich import screen_rich
                scale = w / (72 * canvas.get("width_inches", 13.333333))
                job = screen_rich(e, original.crop(bounds), image.crop(bounds), scale, families, (fonts or {}).get("other", ()))
            if not protected and job is None:
                job = screen(e, reference[crop], rendered[crop], families)
            if job and not any(other is not e and overlap(rectangle(e), rectangle(other)) for other in text):
                jobs.append(dict(job, element=e, box=[max(0, left-2), max(0, top-2),
                                                      min(w, end+3), min(h, bottom_px+3)]))
        if not offset:
            continue
        dx, dy = offset[0] / sx, offset[1] / sy
        target = (x+dx, y+dy, r+dx, b+dy)
        if (target[0] < 0 or target[1] < 0 or target[2] > canvas["width"] or target[3] > canvas["height"]
                or any(other is not e and overlap(target, rectangle(other)) for other in text)
                or any(overlap(target, m["target"]) for m in moves)):
            warnings.append(f"{e['id']}: bounds or text overlap")
            continue
        box = [max(0, int(min(x, x+dx)*sx)-2), max(0, int(min(y, y+dy)*sy)-2),
               min(w, int(max(r, r+dx)*sx)+3), min(h, int(max(b, b+dy)*sy)+3)]
        if any(overlap(box, m["check_px"]) for m in moves):
            warnings.append(f"{e['id']}: coupled edits")
            continue
        moves.append({"id": e["id"], "from": [x, y], "target": target, "check_px": box})
    return moves, warnings


def improves(source, before, after, moves):
    with Image.open(before) as im:
        first = np.asarray(im.convert("RGB"), dtype=np.int16)
        size = im.size
    with Image.open(after) as im:
        if im.size != size:
            return False
        last = np.asarray(im.convert("RGB"), dtype=np.int16)
    with Image.open(source) as im:
        ref = np.asarray(ImageOps.exif_transpose(im).convert("RGB").resize(size, Image.Resampling.LANCZOS),
                         dtype=np.int16)
    old, new = np.abs(first - ref), np.abs(last - ref)
    changed = np.any(first != last, axis=2)
    for move in moves:
        l, t, r, b = move["check_px"]
        area = np.s_[t:b, l:r]
        scores = [int(diff[area].sum()) for diff in (old, new)]
        move["absolute_error"] = scores
        cuts = move.get("line_cuts_px", ())
        for start, stop in itertools.pairwise(cuts):
            band = np.s_[start:stop, l:r]
            if new[band].sum() > old[band].sum():
                return False
        changed[area] = False
    # Office may switch page rasterization when adding WordArt.
    # Outside the edited boxes, allow only pixels restored exactly to the source.
    if changed.any() and any(not ART_EFFECTS.isdisjoint(m.get("style", {})) for m in moves):
        changed &= new.any(axis=2)
    return (not changed.any() and new.sum() < old.sum()
            and all(a > 0 and b <= .90 * a for a, b in (m["absolute_error"] for m in moves)))


def flag_regions(row, slide, canvas, source):
    """Associate visible residuals with objects, without guessing missing words."""
    with Image.open(source) as image:
        w, h = ImageOps.exif_transpose(image).size
    sx, sy = canvas["width"] / w, canvas["height"] / h
    objects = [e for e in walk(slide["elements"])
               if e.get("role") != "background" and all(k in e for k in ("x", "y", "w", "h"))]
    for region in row["review_regions"]:
        l, t, bw, bh = region["source_box_px"]
        area = (l*sx, t*sy, (l+bw)*sx, (t+bh)*sy)
        region["objects"] = [e["id"] for e in objects if overlap(area, rectangle(e))]
    text = [e for e in objects if e["type"] == "text"]
    for i, first in enumerate(text):
        for second in text[i+1:]:
            if overlap(rectangle(first), rectangle(second)):
                row["warnings"].append(f"{first['id']} / {second['id']}: check overlapping text boxes")


def portable_scene(scene, base, stage):
    assets = {}
    for slide in scene["slides"]:
        for item in [slide, *walk(slide["elements"])]:
            key = "source_image" if item is slide else "path"
            if item is not slide and item["type"] != "image":
                continue
            if item.get(key):
                source = asset_path(base, item[key])
                if source not in assets:
                    target = stage / "assets" / f"{len(assets):04d}{source.suffix}"
                    target.parent.mkdir(exist_ok=True)
                    shutil.copyfile(source, target)
                    assets[source] = target.relative_to(stage).as_posix()
                item[key] = assets[source]


def apply_typography(rows, jobs, canvas, root, backend):
    if not jobs:
        return
    from rebuild_typography import DEFAULTS, choose
    choose(jobs, canvas, root, backend)
    for job in jobs:
        if "patch" not in job:
            continue
        e, patch = job["element"], job["patch"]
        row = rows[job["page"]]
        others = [m for m in row["moves"] if m["id"] != e["id"]]
        if any(overlap(m["check_px"], job["box"]) for m in others):
            continue
        others.append({"id": e["id"], "from": [e["x"], e["y"]], "target": rectangle(e),
                       "check_px": job["box"], "style": patch,
                       "previous_style": {k: e.get(k, DEFAULTS.get(k)) for k in patch}})
        if "cuts" in job:
            top = round(e["y"] * 1600 / canvas["width"])
            others[-1]["line_cuts_px"] = [top + y for y in job["cuts"]]
        row["moves"] = others


def align(path, output, spec=None, backend="auto", fonts=()):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new alignment output directory")
    scene, _ = load_scene(path)
    pages = scene["slides"]
    numbers = list(range(1, len(pages) + 1))
    if spec:
        sources = reference_files(spec, len(pages))
        spec_data = read_json(spec)
        if [s["id"] for s in spec_data["slides"]] != [s["id"] for s in pages]:
            raise ValueError("Scene and Page Spec page IDs must agree in order")
    else:
        if not all(s.get("source_image") for s in pages):
            raise ValueError("Supply --page-spec or a source_image on every Scene slide")
        sources = [asset_path(path.parent, s["source_image"]) for s in pages]
    families = list(fonts)
    if spec:
        tokens = spec_data.get("style", {}).get("tokens", {}).get("typography", {})
        if isinstance(tokens, dict):
            families.extend(tokens.get(k) for k in ("heading_font", "body_font"))
    from rebuild_typography import script
    families = list(dict.fromkeys(f for f in families if isinstance(f, str) and f.strip()))
    pools = {"cjk": families.copy(), "other": families.copy()}
    for slide in pages:
        for item in walk(slide["elements"]):
            if item["type"] == "text":
                pool = pools[script(item["text"])]
                family = item.get("font", "Arial")
                if family not in pool and len(pool) < 4:
                    pool.append(family)
    hashes = [sha256(s) for s in sources]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        stage = root / "result"
        stage.mkdir()
        portable_scene(scene, path.parent, stage)
        base = copy.deepcopy(pages)
        scene_file, deck = stage / "scene.json", stage / "editable.pptx"
        write_json(scene_file, scene)
        build_deck(scene_file, deck, spec)
        frames = stage / "renders"
        backend = render_selected(deck, frames, 1600, backend, numbers)
        rows, selected, jobs = [], [], []
        for n, slide, source in zip(numbers, pages, sources):
            frame = frames / f"{n:03d}.png"
            pending = []
            moves, warnings = proposals(slide, scene["canvas"], source, frame, pending, pools)
            jobs.extend(dict(job, page=n-1) for job in pending)
            rows.append({"id": slide["id"], "moves": moves, "warnings": warnings, "alignment": "unchanged"})
        apply_typography(rows, jobs, scene["canvas"], root, backend)
        for n, slide, row in zip(numbers, pages, rows):
            moves = row["moves"]
            if moves:
                selected.append(n)
                by_id = {e["id"]: e for e in slide["elements"]}
                for move in moves:
                    by_id[move["id"]].update(x=move["target"][0], y=move["target"][1], **move.get("style", {}))
        if selected:
            before = stage / "before"
            before.mkdir()
            build_review([frames / f"{n:03d}.png" for n in selected], before, sources, selected)
            trial = root / "trial.pptx"
            write_json(scene_file, scene)
            build_deck(scene_file, trial, spec)
            render_selected(trial, root / "trial", 1600, backend, selected)
            accepted = []
            for n in selected:
                file = f"{n:03d}.png"
                row = rows[n-1]
                if improves(sources[n-1], frames / file, root / "trial" / file, row["moves"]):
                    accepted.append(n)
                else:
                    pages[n-1] = base[n-1]
                    row["alignment"] = "reverted"
            if accepted and accepted != selected:
                write_json(scene_file, scene)
                build_deck(scene_file, trial, spec)
                render_selected(trial, root / "verified", 1600, backend, accepted)
                if any(sha256(root / "trial" / f"{n:03d}.png") != sha256(root / "verified" / f"{n:03d}.png")
                       for n in accepted):
                    for n in accepted:
                        pages[n-1] = base[n-1]
                        rows[n-1]["alignment"] = "reverted"
                    accepted = []
            write_json(scene_file, scene)
            if accepted:
                trial.replace(deck)
                for n in accepted:
                    file = f"{n:03d}.png"
                    rows[n-1]["alignment"] = "corrected"
                    (root / "trial" / file).replace(frames / file)
        measurements = build_review([frames / f"{n:03d}.png" for n in numbers], stage, sources)
        for row, check, digest, slide, source in zip(rows, measurements, hashes, pages, sources):
            if check["reference_sha256"] != digest:
                raise ValueError("Source changed during alignment")
            row.update({k: check[k] for k in ("reference_sha256", "rendered_sha256", "review_regions",
                                             "mean_absolute_difference")})
            flag_regions(row, slide, scene["canvas"], source)
            row["inspect"] = bool(row["review_regions"] or row["warnings"] or row["alignment"] == "reverted")
        write_json(stage / "alignment.json", {"backend": backend, "sha256": sha256(deck), "pages": rows})
        stage.rename(output)
    return output / "alignment.json"


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--page-spec", type=Path)
    parser.add_argument("--backend", choices=["auto", "powerpoint", "libreoffice"], default="auto")
    parser.add_argument("--font", action="append", default=[], help="Additional approved font candidate (repeatable)")
    args = parser.parse_args(argv)
    try:
        print(align(args.scene, args.output, args.page_spec, args.backend, args.font))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    return 0
