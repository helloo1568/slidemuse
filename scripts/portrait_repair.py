"""Local portrait background estimates. Never download weights at inference time."""
from __future__ import annotations

import os

import cv2
import numpy as np
from PIL import Image
from portrait_layers import model
from rebuild_layers import smooth_surface


def lama_session(folder):
    import onnxruntime as ort

    options = ort.SessionOptions()
    # Limit CPU contention on large hosts and do not spin between pages.
    cpu_count = getattr(os, "process_cpu_count", os.cpu_count)
    options.intra_op_num_threads = min(8, cpu_count() or 1)
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(model(folder, "lama.onnx"), options, providers=["CPUExecutionProvider"])


def inpaint(crop, missing, folder, sessions=None):

    h, w = missing.shape
    scale = 512 / max(h, w)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    pixels = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
    mask = cv2.resize(missing.astype(np.float32), size, interpolation=cv2.INTER_AREA) > 0
    # Mirror context in the unused part of the square instead of stretching the photo.
    borders = (0, 512 - size[1], 0, 512 - size[0], cv2.BORDER_REFLECT)
    image = cv2.copyMakeBorder(pixels, *borders).astype(np.float32) / 255
    holes = cv2.copyMakeBorder(mask.astype(np.float32), *borders)
    try:
        # Only the active batch owns the session. Never persist user images or predictions.
        session = sessions.get(folder) if sessions is not None else None
        if session is None:
            session = lama_session(folder)
            if sessions is not None:
                sessions[folder] = session
        out = session.run(None, {"image": image.transpose(2, 0, 1)[None], "mask": holes[None, None]})[0]
    except Exception as exc:
        # ONNX Runtime exposes backend-specific exception types across versions.
        raise RuntimeError(f"LaMa inference failed: {exc}") from exc
    if out.shape != (1, 3, 512, 512) or not np.isfinite(out).all():
        raise ValueError("Invalid LaMa output")
    rgb = out[0, :, :size[1], :size[0]].transpose(1, 2, 0)
    return cv2.resize(np.rint(rgb.clip(0, 255)).astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)


def smooth_fill(crop, missing):
    """Estimate a simple surface from a bounded sample, checking all visible pixels."""
    samples = np.zeros_like(missing)
    step = max(1, max(missing.shape) // 100)
    samples[::step, ::step] = True
    samples &= ~missing
    if samples.sum() < 64:
        return None
    predicted = smooth_surface(crop, samples).astype(np.uint8)
    if cv2.absdiff(predicted, crop)[~missing].max() <= 5:
        return predicted
    return None


def repair(rgb, lines, report, stage, folder, sessions=None):
    portrait = report["portrait"]
    parent = portrait["source_layer"]
    h, w = rgb.shape[:2]
    layer = next((item for item in report["elements"] if item["id"] == parent), None)
    if layer is None:
        if parent != "background" or report["elements"]:
            return {"status": "review-source"}
        layer = {"type": "image", "id": parent, "role": "background", "x": 0, "y": 0, "w": w, "h": h}
        crop = rgb
    else:
        with Image.open(stage / layer["path"]) as image:
            if "A" in image.getbands() and image.getchannel("A").getextrema() != (255, 255):
                return {"status": "review-transparent-source"}
            crop = np.asarray(image.convert("RGB"))
    x, y, cw, ch = (layer[key] for key in ("x", "y", "w", "h"))
    area = np.s_[y:y + ch, x:x + cw]
    with Image.open(stage / portrait["mask"]) as image:
        alpha = np.asarray(image)[area]
    radius = max(2, min(12, round(min(cw, ch) * .009)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2)
    missing = cv2.dilate(alpha, kernel) > 0
    if not 0 < missing.mean() < .80:
        return {"status": "review-coverage"}
    full = np.zeros((h, w), dtype=bool)
    full[area] = missing
    for line in lines:
        l, t, bw, bh = line["ocr_box_px"]
        if full[t:t + bh, l:l + bw].any():
            return {"status": "review-text-overlap"}
    with Image.open(stage / report["repair_mask"]) as image:
        previous = np.asarray(image) > 0
    if parent == "background" and (full & previous).any():
        return {"status": "review-layer-overlap"}
    patch = smooth_fill(crop, missing)
    method = "smooth"
    if patch is None:
        if not (folder / "lama.onnx").is_file():
            return {"status": "model-not-installed"}
        method = "lama"
        try:
            patch = inpaint(crop, missing, folder, sessions)
        except (ImportError, OSError, ValueError, RuntimeError, cv2.error) as exc:
            return {"status": "model-unavailable", "detail": str(exc)}
    if np.array_equal(patch[missing], crop[missing]):
        return {"status": "review-unchanged"}
    cleaned = crop.copy()
    cleaned[missing] = patch[missing]
    path = "background.png" if parent == "background" else "portrait-background.png"
    Image.fromarray(cleaned).save(stage / path)
    Image.fromarray(full.astype(np.uint8) * 255).save(stage / "portrait-repair-mask.png")
    Image.fromarray((previous | full).astype(np.uint8) * 255).save(stage / report["repair_mask"])
    if not report["elements"]:
        report["elements"].append(layer)
        report["unresolved"] = [s for s in report["unresolved"] if s["reason"] != "no-confident-layers"]
    layer["path"] = path
    report["elements"].insert(report["elements"].index(layer) + 1, portrait["element"])
    portrait["requires_clean_background"] = False
    report["regions"].append({"id": "portrait", "kind": "object", "method": method,
                              "source_box_px": [portrait["element"][k] for k in ("x", "y", "w", "h")]})
    return {"status": "estimated", "method": method, "path": path, "mask": "portrait-repair-mask.png",
            "coverage": round(float(missing.mean()), 4), "review_required": True}
