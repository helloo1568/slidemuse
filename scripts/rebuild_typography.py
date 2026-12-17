"""Screen text mismatches and compare compact typography samples in the actual Office renderer."""
from __future__ import annotations

import itertools

import numpy as np
from build_editable_ppt import add_element
from PIL import Image, ImageColor
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches
from render_deck import render_selected

DEFAULTS = {"font": "Arial", "font_size": 20, "bold": False, "line_spacing": 1.1}


def script(text):
    # Do not borrow a Latin label font for CJK body copy via Office font fallback.
    return "cjk" if any("\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff"
                        or "\uac00" <= ch <= "\ud7af" for ch in text) else "other"


def ink(pixels, color):
    # Reject textured borders and weak contrast rather than fitting decoration.
    edge = np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))
    base = float(np.median(edge))
    if abs(color - base) < 50 or np.percentile(np.abs(edge - base), 95) > 14:
        return None
    return np.clip((pixels.astype(np.float32) - base) / (color - base), 0, 1)


def metrics(pixels, count):
    mask = pixels > .42
    if not 70 <= np.count_nonzero(mask) <= mask.size * .65:
        return None
    transitions = np.flatnonzero(np.diff(np.r_[False, mask.any(axis=1), False]))
    runs = transitions.reshape(-1, 2)
    if len(runs) != count or np.min(runs[:, 1] - runs[:, 0]) < 7:
        return None
    xs = np.flatnonzero(mask.any(axis=0))
    width = int(xs[-1] - xs[0] + 1)
    height = float(np.median(runs[:, 1] - runs[:, 0]))
    pitch = float(np.median(np.diff(runs.mean(axis=1)))) if count > 1 else 0
    return width, height, pitch


def styles(e, reference, rendered, fonts):
    lines = e["text"].split("\n")
    if len(lines) > 6 or any(not line.strip() for line in lines) or len(e["text"].strip()) < 3:
        return
    old, wanted = metrics(rendered, len(lines)), metrics(reference, len(lines))
    if not old or not wanted:
        return
    width, height = wanted[0] / old[0], wanted[1] / old[1]
    if not .67 < width < 1.5 or not .67 < height < 1.5:
        return
    if (abs(wanted[0]-old[0]) <= 2 and abs(wanted[1]-old[1]) <= 1
            and abs(wanted[2]-old[2]) <= 1 and abs(reference.sum()/rendered.sum()-1) < .02):
        return
    if (abs(wanted[0]-old[0]) <= 2 and abs(wanted[1]-old[1]) <= 1
            and abs(wanted[2]-old[2]) <= 1 and abs(reference.sum()/rendered.sum()-1) < .02):
        return
    base = {k: e.get(k, v) for k, v in DEFAULTS.items()}
    sizes = [base["font_size"]]
    if abs(width - 1) > .018 and abs(width - height) < .15:
        estimate = sizes[0] * width
        sizes += [round(estimate * 2) / 2, round(estimate)]
    families = [base["font"], *[f for f in fonts if f != base["font"]][:3]]
    seen = set()
    for size in dict.fromkeys(sizes):
        if size <= 0:
            continue
        spacing = base["line_spacing"]
        if old[2]:
            pitch_ratio = wanted[2] / old[2] * sizes[0] / size
            estimate = round(spacing * pitch_ratio * 20) / 20
            if abs(pitch_ratio - 1) > .035 and .75 <= estimate <= 2:
                spacing = estimate
        for family, bold in itertools.product(families, (base["bold"], not base["bold"])):
            style = {"font": family, "font_size": size, "bold": bold, "line_spacing": spacing}
            patch = {k: v for k, v in style.items() if v != base[k]}
            key = tuple(patch.items())
            if patch and key not in seen:
                seen.add(key)
                yield patch


def screen(e, source, rendered, fonts):
    """Only prepare samples if an isolated, high-contrast text box differs visibly."""
    if min(rendered.shape) < 12:
        return None
    delta = source - rendered
    if np.count_nonzero(np.abs(delta) > 32) < 36:
        return None
    # An almost balanced redistribution of ink on a single line usually signals
    # a tiny shift. Leave it to position alignment without an Office sample.
    if "\n" not in e["text"] and abs(int(delta.sum())) < .015 * np.abs(delta).sum():
        return None
    color = ImageColor.getcolor(e.get("color", "#172B4D"), "L")
    ref, current = ink(source, color), ink(rendered, color)
    if ref is None or current is None:
        return None
    error = float(np.abs(ref - current).sum())
    if error < max(40, .20 * float(ref.sum())):
        return None
    variants = list(styles(e, ref, current, fonts))
    if variants:
        return {"ref": ref, "error": error, "variants": variants}


def choose(jobs, canvas, root, backend):
    """Render all sample boxes together once, without re-rendering any ordinary pages."""
    if not jobs:
        return
    doc = Presentation()
    doc.slide_width = Inches(canvas.get("width_inches", 13.333333))
    doc.slide_height = round(doc.slide_width * canvas["height"] / canvas["width"])
    sx, sy = doc.slide_width / canvas["width"], doc.slide_height / canvas["height"]
    width, height = 1600, round(1600 * doc.slide_height / doc.slide_width)
    samples = []
    left = top = row = 0
    for job in jobs:
        h, w = job["ref"].shape[:2]
        if w > width or h > height:
            continue
        for patch in job["variants"]:
            if left + w > width:
                left, top, row = 0, top + row + 12, 0
            if not samples or top + h > height:
                slide = doc.slides.add_slide(doc.slide_layouts[6])
                slide.background.fill.solid()
                slide.background.fill.fore_color.rgb = RGBColor(255, 255, 255)
                left = top = row = 0
                samples.append([])
            text = dict(job["element"], **patch)
            text.update(x=left * canvas["width"] / width, y=top * canvas["height"] / height,
                        id=f"test-{len(samples[-1])}")
            if "background" not in job:
                text["color"] = "#000000"
            shape = add_element(slide.shapes, text, root, sx, sy)
            if "background" in job:
                shape.fill.solid()
                shape.fill.fore_color.rgb = RGBColor.from_string(job["background"][1:])
            samples[-1].append((job, patch, left, top))
            left += w + 12
            row = max(row, h)
    if not samples:
        return
    path = root / "samples.pptx"
    doc.save(path)
    render_selected(path, root / "samples", width, backend, list(range(1, len(samples)+1)))
    for n, group in enumerate(samples, 1):
        with Image.open(root / "samples" / f"{n:03d}.png") as im:
            rgb = np.asarray(im.convert("RGB"), dtype=np.int16) if any("background" in j[0] for j in group) else None
            pixels = 1 - np.asarray(im.convert("L"), dtype=np.float32) / 255
        for job, patch, x, y in group:
            h, w = job["ref"].shape[:2]
            rich = "background" in job
            candidate = (rgb if rich else pixels)[y:y+h, x:x+w]
            if not rich and not metrics(candidate, len(job["element"]["text"].split("\n"))):
                continue
            difference = np.abs(job["ref"] - candidate)
            if "bands" in job:
                winners = job.setdefault("winners", {})
                for i, (a, b) in enumerate(job["bands"]):
                    error = int(difference[a:b].sum())
                    if error < .78 * job["row_errors"][i] and error < winners.get(i, (float("inf"),))[0]:
                        winners[i] = error, patch["spans"][i]
                if winners:
                    job["patch"] = {"spans": [winners[i][1] for i in sorted(winners)]}
                continue
            error = float(difference.sum())
            # Small rasterization differences do not justify replacing a typeface.
            cost = error + job["error"] * (.10 * ("font" in patch) + .02 * len(patch))
            if error < .78 * job["error"] and cost < job.get("cost", float("inf")):
                job.update(cost=cost, patch=patch)
