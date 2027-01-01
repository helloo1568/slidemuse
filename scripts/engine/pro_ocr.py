"""Offline-only OCR with model verification, actual recognition tests and source-bound caches."""

from __future__ import annotations

import hashlib
import os
import sys
import time
from functools import lru_cache
from importlib import metadata, util
from pathlib import Path

from pro_common import digest, get, norm, sha, write

OCR_VERSION = "3.10.1"
MODELS = {
    "Det": (
        "PP-OCRv6_det_small.onnx",
        "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    ),
    "Rec": (
        "PP-OCRv6_rec_small.onnx",
        "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    ),
}
EXPLAIN = "本地文字识别（OCR）用于读出图片中的字，测量它们的位置。识别在本机完成。"


def model_paths():
    try:
        dist = metadata.distribution("rapidocr")
        if dist.version != OCR_VERSION:
            raise RuntimeError(f"识别组件版本不匹配，要求 RapidOCR {OCR_VERSION}")
        metadata.version("onnxruntime")
    except metadata.PackageNotFoundError as exc:
        raise RuntimeError("当前运行环境没有安装 RapidOCR 或 ONNX Runtime。") from exc
    paths = {}
    for key, (name, expected) in MODELS.items():
        path = Path(dist.locate_file("rapidocr/models/" + name))
        if not path.is_file() or sha(path) != expected:
            raise RuntimeError(f"本地模型缺失或损坏 {name}")
        paths[key + ".model_path"] = str(path)
    return paths


@lru_cache(maxsize=2)
def engine(detail=True):
    models = model_paths()
    from rapidocr import RapidOCR

    return RapidOCR(
        params={
            **models,
            "Global.use_cls": False,
            "Global.log_level": "error",
            "EngineConfig.onnxruntime.intra_op_num_threads": min(
                4, os.cpu_count() or 2
            ),
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            "Det.limit_type": "max",
            "Det.limit_side_len": 1600 if detail else 960,
        }
    )


def lines(image, detail=True):
    import numpy as np

    result = engine(detail)(image.convert("RGB"))
    if result.boxes is None:
        return []
    rows = []
    for points, text, score in zip(
        result.boxes, result.txts, result.scores, strict=True
    ):
        text = text.strip()
        if not text or not np.isfinite(score):
            continue
        left, top = map(round, points.min(axis=0))
        r, b = map(round, points.max(axis=0))
        left, top = max(0, left), max(0, top)
        r, b = min(image.width, r), min(image.height, b)
        if r <= left or b <= top:
            continue
        rows.append(
            {
                "id": f"R{len(rows) + 1:02}",
                "text": text,
                "confidence": round(float(score), 5),
                "ocr_box_px": [left, top, r - left, b - top],
            }
        )
    return rows


def _from_cache(target, identity):
    if target.is_file():
        try:
            data = get(target)
            if data.get("identity") == identity and data.get("checksum") == digest(
                [identity, data["lines"]]
            ):
                return data["lines"]
        except (ValueError, TypeError, KeyError, OSError):
            pass
    return None


def cached(image_path, cache, detail=True):
    from PIL import Image, ImageOps

    # The PNG is re-encoded when it enters the picture deck. Match the actual
    # pixels read by the engine, while keeping source-file checks for provenance.
    source = sha(image_path)
    settings = {"models": digest(MODELS), "ocr": OCR_VERSION, "detail": detail}
    with Image.open(image_path) as original:
        upright = original.getexif().get(274, 1) == 1
        rgb = ImageOps.exif_transpose(original).convert("RGB")
    identity = {
        "rgb_v1": hashlib.sha256(rgb.tobytes()).hexdigest(),
        "size": list(rgb.size),
        **settings,
    }
    target = Path(cache) / (digest(identity) + ".json")
    out = _from_cache(target, identity)
    needs_write = out is None
    if needs_write and upright:
        old = {"source": source, **settings}
        out = _from_cache(Path(cache) / (digest(old) + ".json"), old)
    if out is None:
        out = lines(rgb, detail)
    if sha(image_path) != source:
        raise ValueError("识别时输入图片已变化")
    if needs_write:
        write(
            target,
            {"identity": identity, "lines": out, "checksum": digest([identity, out])},
        )
    return out


def self_test():
    from PIL import Image, ImageDraw, ImageFont
    from skill_fonts import sample_font

    found = sample_font()
    if not found:
        raise RuntimeError("未找到能显示中文的字体，请用含中文字体的任务环境。")
    target = "交通识别 2026 12.5%"
    sample = Image.new("RGB", (660, 116), "white")
    ImageDraw.Draw(sample).text(
        (25, 14), target, fill="#142844", font=ImageFont.truetype(str(found), 54)
    )
    start = time.monotonic()
    observed = "".join(item["text"] for item in lines(sample))
    if norm(observed) != norm(target):
        raise RuntimeError(f"中文和数字实测不一致，读到 {observed!r}")
    return {
        "expected": target,
        "recognized": observed,
        "seconds": round(time.monotonic() - start, 2),
    }


def doctor(test=False):
    result = {
        "python": sys.executable,
        "python_version": sys.version.split()[0],
        "local_only": True,
        "description": EXPLAIN,
        "ready": False,
        "smoke": "未运行",
        "models": [],
        "installation": "由本技能的安装自检准备，识别时不上传图片。",
    }
    try:
        model_paths()
        result["models"] = [n for n, h in MODELS.values()]
        result["versions"] = {
            n: metadata.version(n)
            for n in ["rapidocr", "onnxruntime", "numpy", "pillow", "python-pptx"]
        }
        for name in [
            "rapidocr",
            "onnxruntime",
            "cv2",
            "PIL",
            "numpy",
            "pptx",
            "filelock",
            "jsonschema",
        ]:
            if util.find_spec(name) is None:
                raise RuntimeError("缺少运行组件 " + name)
        if test:
            result["smoke"] = self_test()
        result.update(
            ready=True,
            status="verified" if test else "installed",
            message="本机文字识别已通过中文和数字实测。"
            if test
            else "已检测到文字识别组件和两份模型，可运行 doctor --test 实测。",
        )
    except Exception as exc:  # noqa: BLE001 - the offline diagnostic must report model and native engine failures
        result.update(
            status="unavailable",
            message=str(exc),
            repair="用本技能的 install --repair 检查和修复依赖后运行 doctor --test。",
        )
    return result
