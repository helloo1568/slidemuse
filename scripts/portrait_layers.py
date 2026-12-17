"""Optional offline portrait proposals. Downloads are only available via explicit setup."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

MODELS = {
    "lama.onnx": (
        "https://huggingface.co/sapienkit/LaMa-ONNX/resolve/0153b00d76c01058d825296ee162b46ff75ce05d/lama_fp32.onnx",
        "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6", 208044816),
    "yunet.onnx": (
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 232589),
    "modnet.onnx": (
        "https://huggingface.co/Xenova/modnet/resolve/fa2fa546052fba4c08921230a26cc69a333fca12/onnx/model.onnx",
        "07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9", 25888640),
}


def checked(data, name):
    _, digest, size = MODELS[name]
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected model file: {name}")
    return data


def model(folder, name):
    with (folder / name).open("rb") as f:
        return checked(f.read(MODELS[name][2] + 1), name)


def install(folder, with_inpaint=False):
    import urllib.request

    folder.mkdir(parents=True, exist_ok=True)
    for name, (url, _, size) in MODELS.items():
        if name == "lama.onnx" and not with_inpaint:
            continue
        path = folder / name
        if path.exists():
            model(folder, name)
            continue
        with urllib.request.urlopen(url, timeout=60) as response:
            data = checked(response.read(size + 1), name)
        with path.open("xb") as f:
            f.write(data)


def textured(rgb, lines):
    """Require a patch with sustained photographic detail outside OCR boxes."""
    import cv2
    import numpy as np

    h, w = rgb.shape[:2]
    if min(h, w) < 96:
        return False
    thumb = cv2.resize(rgb, (256, 256), interpolation=cv2.INTER_LINEAR)
    gray = cv2.cvtColor(thumb, cv2.COLOR_RGB2GRAY)
    delta = cv2.absdiff(gray, cv2.GaussianBlur(gray, (5, 5), 0))
    detail = ((delta >= 2) & (delta <= 22)).astype(np.float32)
    for line in lines:
        x, y, bw, bh = line["ocr_box_px"]
        detail[max(0, y * 256 // h - 2):(y + bh) * 256 // h + 3,
               max(0, x * 256 // w - 2):(x + bw) * 256 // w + 3] = 0
    return bool(cv2.blur(detail, (48, 48), borderType=cv2.BORDER_CONSTANT).max() >= .42)


def detect(rgb, folder):
    import cv2
    import numpy as np

    h, w = rgb.shape[:2]
    scale = min(1., 640 / max(h, w))
    sw, sh = round(w * scale), round(h * scale)
    if min(sw, sh) < 32:
        return []
    preview = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    detector = cv2.FaceDetectorYN_create("onnx", np.frombuffer(model(folder, "yunet.onnx"), np.uint8),
                                        np.empty(0, np.uint8), (sw, sh), .85)
    faces = detector.detect(cv2.cvtColor(preview, cv2.COLOR_RGB2BGR))[1]
    if faces is None:
        return []
    return [tuple(round(float(v) / scale) for v in face[:4]) for face in faces
            if min(face[2:4]) >= 24 and face[2] * face[3] >= .002 * sw * sh]


def matte(crop, folder):
    import cv2
    import numpy as np
    import onnxruntime as ort

    h, w = crop.shape[:2]
    scale = min(512 / min(h, w), 960 / max(h, w))
    size = tuple(max(32, round(v * scale / 32) * 32) for v in (w, h))
    pixels = cv2.resize(crop, size).astype(np.float32) / 127.5 - 1
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(model(folder, "modnet.onnx"), options, providers=["CPUExecutionProvider"])
    alpha = session.run(["output"], {"input": pixels.transpose(2, 0, 1)[None]})[0][0, 0]
    return cv2.resize(np.clip(alpha, 0, 1), (w, h))


def propose(rgb, lines, report, stage, folder):
    import cv2
    import numpy as np
    from PIL import Image

    if not textured(rgb, lines):
        return {"status": "skip-simple"}
    try:
        faces = detect(rgb, folder)
        if not faces:
            return {"status": "skip-no-face"}
        if len(faces) != 1:
            return {"status": "review-group"}
        fx, fy, fw, fh = faces[0]
        h, w = rgb.shape[:2]
        x = y = 0
        parent = None
        for item in report["elements"]:
            if item.get("role") != "asset":
                continue
            left, top = item["x"], item["y"]
            if (left <= fx and top <= fy and fx + fw <= left + item["w"] and fy + fh <= top + item["h"]):
                x, y, w, h = left, top, item["w"], item["h"]
                parent = item["id"]
                break
        crop = rgb[y:y + h, x:x + w]
        alpha = matte(crop, folder)
    except (ImportError, OSError, ValueError, RuntimeError, cv2.error) as exc:
        return {"status": "model-unavailable", "detail": str(exc)}
    cx, cy = fx + fw // 2 - x, fy + fh // 2 - y
    if (not 0 <= cx < w or not 0 <= cy < h or not np.isfinite(alpha).all()
            or alpha[cy, cx] < .8 or not .015 < (alpha > .5).mean() < .95):
        return {"status": "review-mask"}
    for line in lines:
        l, t, bw, bh = line["ocr_box_px"]
        overlap = alpha[max(0, t-y):max(0, t-y+bh), max(0, l-x):max(0, l-x+bw)]
        if (overlap > .25).any():
            return {"status": "review-text-overlap"}
    mask = np.rint(alpha * 255).astype(np.uint8)
    mask[mask < 5] = 0
    u, v, bw, bh = cv2.boundingRect(mask)
    asset = Image.fromarray(np.where(mask[..., None] > 0, crop, 0))
    asset.putalpha(Image.fromarray(mask))
    asset.crop((u, v, u + bw, v + bh)).save(stage / "portrait.png")
    full = Image.new("L", (rgb.shape[1], rgb.shape[0]))
    full.paste(Image.fromarray(mask), (x, y))
    full.save(stage / "portrait-mask.png")
    return {"status": "candidate", "source_layer": parent or "background", "mask": "portrait-mask.png",
            "requires_clean_background": True, "model": "Xenova/modnet",
            "element": {"type": "image", "role": "asset", "id": "portrait", "path": "portrait.png",
                        "x": x + u, "y": y + v, "w": bw, "h": bh}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download and verify YuNet and MODNet for local slide reconstruction")
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--with-inpaint", action="store_true", help="Also install LaMa for complex backgrounds")
    args = parser.parse_args()
    install(args.install, args.with_inpaint)
