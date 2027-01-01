"""Review local changes at original pixel coordinates, without certifying their meaning."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from pro_common import fresh, get, sha, write


def requirements(a):
    from pro_content import visible_rows
    from skill_people import apply_to_slide, subject_rule

    conditions = list(getattr(a, "detail", None) or [])
    items = []
    title = "画面细节"
    if getattr(a, "restore", False):
        conditions.insert(0, "原样还原，以原图的内容、构图和原有物件为准。")
    elif getattr(a, "draft", None):
        draft = get(a.draft)
        task = next((s for s in draft["slides"] if s["id"] == a.page), None)
        if not task:
            raise ValueError("请用 --page 指定稿件中的页面编号")
        title = task.get("title") or task["id"]
        slide = dict(task)
        if (draft.get("style") or {}).get("reference_pages") and slide.get(
            "visual_plan"
        ):
            apply_to_slide(slide, draft, task)
        plan = slide.get("visual_plan") or {}
        if not isinstance(plan, dict):
            raise ValueError("画面要求应按页填写")
        for q in plan.get("parts", []):
            if q.get("draw"):
                conditions.append(q["draw"])
        conditions.extend(
            [plan.get("relation"), task.get("visual_brief", task.get("brief"))]
        )
        from skill_people import authorized

        req = authorized(task.get("people_request", draft.get("people_request")))
        conditions.append(
            subject_rule(
                slide.get("people_request", req), slide.get("reference_person")
            )
        )
        items = [row["text"] for row in visible_rows(task)]
    return {
        "title": title,
        "details": list(
            dict.fromkeys(
                t.strip() for t in conditions if isinstance(t, str) and t.strip()
            )
        ),
        "words": items,
    }


def compare(original, revised, folder, a):
    def image(path):
        with Image.open(path) as im:
            if (
                im.format not in ("PNG", "JPEG", "WEBP")
                or getattr(im, "n_frames", 1) != 1
            ):
                raise ValueError("对照需要两张静态图片")
            return ImageOps.exif_transpose(im).convert("RGB")

    report = requirements(a)
    before, after = sha(original), sha(revised)
    old, new = image(original), image(revised)
    W, H = old.size
    from skill_pagefit import aspect

    if not aspect(old.size, new.size):
        raise ValueError("前后画幅比例不同，不能把整页变化当成局部修订")
    folder.mkdir()
    areas = list(getattr(a, "region", None) or [])
    if len(areas) > 32:
        raise ValueError("每次最多圈选 32 处")
    selected = np.zeros((H, W), dtype=bool)
    for x, y, w, h in areas:
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > W or y + h > H:
            raise ValueError("圈选区域超出原图，按左、上、宽、高填写原图像素")
        selected[y : y + h, x : x + w] = True
    old.save(folder / "before.png", compress_level=2)
    new.save(folder / "after.png", compress_level=2)
    aligned = (
        new if new.size == old.size else new.resize(old.size, Image.Resampling.LANCZOS)
    )
    # A slight blur suppresses compression noise. Keep thin lines and punctuation visible.
    a1, a2 = [cv2.GaussianBlur(np.asarray(im), (3, 3), 0.65) for im in (old, aligned)]
    diff = cv2.absdiff(a1, a2).max(axis=2)
    changed = diff >= 28
    outside = changed & ~selected
    shade = np.zeros((H, W, 4), dtype="uint8")
    shade[changed] = (238, 27, 85, 213)
    overlay = Image.fromarray(shade)
    overlay.save(folder / "marks.png", compress_level=2)
    shade[selected] = 0
    overview = Image.alpha_composite(aligned.convert("RGBA"), Image.fromarray(shade))
    from PIL import ImageDraw

    pen = ImageDraw.Draw(overview)
    focus = []
    for i, (x, y, w, h) in enumerate(areas, 1):
        pen.rectangle(
            (x, y, x + w - 1, y + h - 1), outline="#00877f", width=max(2, W // 600)
        )
        pad = max(12, round(max(w, h) * 0.18))
        box = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
        crops = [
            ImageOps.contain(im.crop(box), (760, 680), Image.Resampling.LANCZOS)
            for im in (old, aligned)
        ]
        width, height = crops[0].size
        sheet = Image.new("RGB", (width * 2 + 12, height), "#d8e2e4")
        sheet.paste(crops[0])
        sheet.paste(crops[1], (width + 12, 0))
        name = f"focus-{i:02}.png"
        sheet.save(folder / name)
        focus.append(
            {
                "region": [x, y, w, h],
                "changed": int(changed[y : y + h, x : x + w].sum()),
                "file": name,
            }
        )
    overview.convert("RGB").save(folder / "outside.png", compress_level=2)
    report.update(
        before=before,
        after=after,
        size=list(old.size),
        new_size=list(new.size),
        regions=areas,
        crops=focus,
        changed_pixels=int(changed.sum()),
        outside_pixels=int(outside.sum()),
        inside_pixels=int((changed & selected).sum()),
        review_required=True,
        note="红色表示框外明显变化，请复读文字并核对相邻线条和图案。",
    )
    if sha(original) != before or sha(revised) != after:
        raise ValueError("对照期间图片已改变")
    write(folder / "compare.json", report)
    layout = (
        Path(__file__).resolve().parents[1] / "data/skill_compare.html"
    ).read_text("utf8")
    content = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c")
    (folder / "index.html").write_text(
        layout.replace("__REVIEW_DATA__", content), "utf8"
    )
    return {
        k: report[k]
        for k in (
            "changed_pixels",
            "outside_pixels",
            "inside_pixels",
            "review_required",
        )
    }


def run(a):
    out = fresh(a.out)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "review"
        result = compare(a.source, a.replacement, stage, a)
        stage.rename(out)
    return dict(result, ok=True, can_deliver=False, comparison=str(out / "index.html"))
