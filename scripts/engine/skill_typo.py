"""Fix one visually confirmed Chinese body glyph on a plain background, in a new copy."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from pro_common import child, digest, fresh, get, norm, safe_id, sha, write
from pro_fit import CJK, FONTS, font, rendering_score
from pro_layer import complete_patch, locate
from pro_type import supports
from skill_queue import pinpoint, updating

FALLBACK = "保留原图，先做其余页。在该页整图副本上修复文字，核对完整画面后再还原。"


def glyph_bounds(image, row, index):
    """Measure actual gaps. Never erase adjacent ink using only an estimated advance."""
    text = row["text"]
    if not re.fullmatch(r"[\u3400-\u9fff，、。！？；：“”《》（）]+", text):
        raise ValueError("该行含混合宽度字符。" + FALLBACK)
    roi, glyph, rect, color, _ = locate(image, row["ocr_box_px"], tight=True)
    x, y, w, h = rect
    mask = glyph[
        y - roi[0].start : y - roi[0].start + h, x - roi[1].start : x - roi[1].start + w
    ]
    pitch = (w + (h * 0.56 if text[-1] in "，、。！？；：”》）" else 0)) / len(text)
    if h < 17 or h > image.shape[0] * 0.07 or not 0.77 * h <= pitch <= 1.35 * h:
        raise ValueError("此处字号或间距无法可靠估计。" + FALLBACK)
    gaps = np.flatnonzero(mask.sum(axis=0) == 0).tolist()

    def gap(i):
        if i in (0, len(text)):
            return 0 if i == 0 else w
        predicted = round(i * pitch)
        matches = [v for v in gaps if abs(v - predicted) <= pitch * 0.24]
        if not matches:
            raise ValueError("相邻字符有粘连。" + FALLBACK)
        return min(matches, key=lambda v: abs(v - predicted))

    start, end = gap(index), gap(index + 1)
    target = mask[:, start:end]
    if not 0.7 * pitch <= end - start <= 1.3 * pitch or not target.any():
        raise ValueError("此处的单字边界不确定。" + FALLBACK)
    u, v, a, b = cv2.boundingRect(target.astype("uint8"))
    if not 0.68 * pitch <= a <= 1.17 * pitch or not 0.65 * h <= b <= h:
        raise ValueError("目标字形与相邻正文差异过大。" + FALLBACK)
    box = [x + start + u, y + v, a, b]
    return box, target[v : v + b, u : u + a], color


def choose_face(ink, old, new):
    candidates = []
    for family, filename, bold in CJK:
        path = FONTS / filename
        if not supports(filename, old + new):
            continue
        face = font(str(path), bold)

        def glyph(ch, face=face):
            pic = face.getmask(ch, "L")
            bounds = pic.getbbox()
            if not bounds:
                raise ValueError("当前字体缺少目标字形。" + FALLBACK)
            x, y, r, b = bounds
            return np.asarray(pic, dtype="uint8").reshape(pic.size[::-1])[y:b, x:r]

        observed, expected = glyph(old), glyph(new)
        score = rendering_score(observed, ink)
        candidates.append(
            (score, rendering_score(expected, ink), family, bold, expected)
        )
    if not candidates:
        raise ValueError("没有可用的匹配字体。" + FALLBACK)
    best = min(candidates, key=lambda e: e[0])
    if min(item[1] for item in candidates) + 0.01 < best[0]:
        raise ValueError("此处字形更接近确认稿，先核实是否为识别误读。没有修改图片。")
    if best[0] > 0.34:
        raise ValueError("无法匹配该字的字体。" + FALLBACK)
    return best


def change_one(pixels, line, issue):
    target, orig, color = glyph_bounds(pixels, line, issue["index"] - 1)
    x, y, w, h = target
    diff, _, family, bold, glyph = choose_face(
        orig, issue["observed"], issue["approved"]
    )
    pad = max(4, round(0.22 * h))
    if min(x, y, pixels.shape[1] - x - w, pixels.shape[0] - y - h) < pad:
        raise ValueError("文字太靠近画幅边界。" + FALLBACK)
    region = pixels[y - pad : y + h + pad, x - pad : x + w + pad]
    mask = np.zeros(region.shape[:2], np.uint8)
    mask[pad : pad + h, pad : pad + w] = orig
    margin = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    ring = (cv2.dilate(margin, np.ones((3, 3), np.uint8)) > 0) & (margin == 0)
    surroundings = region[ring].astype("float32")
    if (
        len(surroundings) < 12
        or np.percentile(np.abs(surroundings - np.median(surroundings, axis=0)), 90)
        > 28
    ):
        raise ValueError("此字背后有纹理、线条或其他文字。" + FALLBACK)
    clean = complete_patch(region, margin, lettering=True)
    alpha = (
        cv2.resize(glyph, (w, h), interpolation=cv2.INTER_AREA).astype("float32")[
            ..., None
        ]
        / 255
    )
    fill = np.array(list(bytes.fromhex(color[1:])), dtype="float32")
    inner = clean[pad : pad + h, pad : pad + w]
    inner[:] = np.rint(inner * (1 - alpha) + fill * alpha).clip(0, 255).astype("uint8")
    output = pixels.copy()
    output[y - pad : y + h + pad, x - pad : x + w + pad] = clean
    return output, {
        "glyph_box": target,
        "changed_box": [x - 1, y - 1, w + 2, h + 2],
        "font": family,
        "bold": bold,
        "match_error": round(diff, 4),
        "color": color,
    }


def repair(a):
    from pro_images import check_jobs

    report = check_jobs(a.draft, a.jobs)
    actual = get(a.review / "actual.json")
    response = get(a.review / "review.json")
    if (
        response.get("observation_id") != digest(actual)
        or actual.get("jobs") != sha(a.jobs / "job.json")
        or actual.get("draft_id") != report["draft_id"]
    ):
        raise ValueError("这份记录与当前文稿、任务或图像核对结果不符。")
    page = safe_id(a.page)
    row = next((p for p in actual["pages"] if p["id"] == page), None)
    if (
        not row
        or page in actual["blocking"]
        or a.line in row["space"].get("title_ids", [])
    ):
        raise ValueError("仅支持正文中已定位的单个错字。" + FALLBACK)
    candidate = [
        r
        for r in pinpoint(row)
        if r["type"] == "han"
        and r["line"] == a.line
        and r["observed"] == a.seen
        and r["approved"] == a.to
    ]
    if len(candidate) != 1:
        raise ValueError(
            "请核对目视读到的字和确认稿。只能修改已定位的差异，数字、日期、单位需要按原稿单独核实。"
        )
    issue = candidate[0]
    line = next(p for p in row["observed"] if p["id"] == a.line)
    i = issue["index"] - 1
    line_text = line["text"][:i] + a.to + line["text"][i + 1 :]
    approved = next(p for p in report["slides"] if p["id"] == page)
    if not any(
        norm(line_text) in norm(t["text"])
        for t in approved["items"]
        if t["role"] not in {"title", "label", "source", "unit"}
    ):
        raise ValueError("修改后的文字不属于这页确认稿的正文。")
    path = child(a.images, row["file"])
    if path.stem != page or sha(path) != row["sha256"]:
        raise ValueError("原图与检查记录不符。请确认当前版本。")
    out = fresh(a.out)
    with updating(a.jobs) as state:
        current = state["pages"].get(page, {})
        if current.get("local_attempt") or current.get("checks", 0) >= 2:
            raise ValueError("这页已经处理过一次。" + FALLBACK)
        if current.get("latest_review") != str(a.review.resolve()) or row[
            "sha256"
        ] not in current.get("hashes", []):
            raise ValueError("需要使用本页最新的实测记录。")
        current.update(local_attempt=True, stop_redraw=True, action="check_local_copy")
    with Image.open(path) as original:
        bitmap = ImageOps.exif_transpose(original).convert("RGB")
    revised, measurements = change_one(np.asarray(bitmap), line, issue)
    if sha(path) != row["sha256"]:
        raise ValueError("处理时原图发生变化，已停止。")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "correction"
        stage.mkdir()
        file = stage / (page + ".png")
        Image.fromarray(revised).save(file, format="PNG")
        result = {
            "page": page,
            "input_sha256": row["sha256"],
            "output_sha256": sha(file),
            "corrected": str(out / file.name),
            "issue": issue,
            **measurements,
            "image_calls": 0,
            "network_calls": 0,
            "next": "仅修改了新副本。原图不变。核对该字与相邻文字，保留正确版本，随整稿做最终核对。仍有问题时保留待修状态，修好整页图后再还原。",
        }
        write(stage / "correction.json", result)
        stage.rename(out)
    return result
