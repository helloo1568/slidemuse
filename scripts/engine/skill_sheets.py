"""Measure raw contact sheets. Keep the sheet, the user's view and the style crop separate."""

from __future__ import annotations

import io
import itertools
import re
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageOps, ImageStat
from pro_common import box, child, digest, get, sha, write
from skill_grid import (
    FORMAT,
    GRID,
    content_key,
    expected_rects,
    gather_materials,
    summary,
)


def validate_plan(data):
    info = dict(data)
    plan_id = info.pop("plan_id", None)
    if (
        plan_id != digest(info)
        or info.get("format") != FORMAT
        or info.get("grid") != GRID
    ):
        raise ValueError("六宫格计划已更改或版本不同。请用本轮 grid.json。")
    slots = info["slots"]
    count = min(6, info["total_pages"])
    pages = [s["page"] for s in slots if s]
    if not (
        1 <= count <= 6
        and len(slots) == 6
        and slots[count:] == [None] * (6 - count)
        and len(pages) == count
        and pages == sorted(set(pages))
        and min(pages) >= 1
        and max(pages) <= info["total_pages"]
        and len({s["id"] for s in slots if s}) == count
        and [s["slot"] for s in slots if s] == list(range(1, count + 1))
        and 1 <= info["focus_slot"] <= count
        and [opt["id"] for opt in info["options"]] == ["01", "02", "03", "04"]
    ):
        raise ValueError("请用同一份六宫格计划按原页序准备四张图。")
    return data


def load_plan(inputs, names, grid, boxes):
    path = Path(grid).resolve() if grid else inputs[0].parent / "grid.json"
    if not path.is_file():
        raise ValueError(
            "需要本轮 grid.json。用 generate preview --export-plan 先准备四套六宫格。"
        )
    data = validate_plan(get(path))
    for opt, src, name in zip(data["options"], inputs, names, strict=True):
        key = opt["id"]
        if opt["name"] and opt["name"] != name.strip():
            raise ValueError(f"第 {key} 套名称与画风计划不符。")
        if src.stem in {"01", "02", "03", "04"} and src.stem != key:
            raise ValueError("四张六宫格原图请按 01 至 04 顺序提供。")
        local = src.parent / "grid.json"
        if local.exists() and get(local) != data:
            raise ValueError("四张原图不属于同一份六宫格计划。")
        log = src.parent / ".slidemuse-jobs" / (src.stem + ".json")
        if log.is_file():
            record = get(log)
            if (
                record.get("plan_id") != data["plan_id"]
                or record.get("id") != key
                or record.get("state") != "done"
                or record.get("sha256") != sha(src)
            ):
                raise ValueError("原图、编号与生图记录不符。请保留原图。")
    measured = get(boxes) if boxes else {}
    if not set(measured) <= {"01", "02", "03", "04"}:
        raise ValueError("实测框应按 01 至 04 的套号登记。")
    return data, measured


def crop(im, rect):
    x, y, w, h = rect
    return im.crop((x, y, x + w, y + h))


def validate_rect(slot, rect, size):
    x, y, w, h = box(rect, size)
    width, height = size
    row, col = divmod(slot, 3)
    if not (
        1.45 <= w / h <= 2.04
        and 0.218 * width <= w <= 0.342 * width
        and abs((x + w / 2) / width - (col + 0.5) / 3) < 0.068
        and abs((y + h / 2) / height - (0.3 + 0.4 * row)) < 0.108
    ):
        raise ValueError(
            f"第 {slot + 1} 格未量出独立的横向缩略页，不能用整张总览作参考。"
        )
    return [x, y, w, h]


def panel_seams(im):
    """A generated preview may leave unequal top/bottom margins. Keep the complete tile.

    Measure actual gutters and edges instead of squeezing the artwork or cutting off copy.
    This applies only to real 3-by-2 preview sheets, never a final slide.
    """
    arr = np.asarray(im, dtype=np.float32)

    def gaps(axis, starts):
        # Require each gutter to be nearly uniform along its complete span.
        deviation = arr.std(axis=axis).mean(axis=1)
        n = len(deviation)
        bounds = np.flatnonzero(np.diff(np.r_[0, (deviation < 7.5).astype(int), 0]))
        runs = [
            (a, b)
            for a, b in zip(bounds[::2], bounds[1::2])
            if b - a >= max(3, n * 0.002)
        ]
        result = []
        for middle, tolerance in starts:
            options = [
                (a, b) for a, b in runs if abs((a + b) * 0.5 / n - middle) < tolerance
            ]
            if not options:
                if middle in (0, 1):
                    result.append((int(n * middle),) * 2)
                    continue
                return None
            a, b = min(options, key=lambda pair: abs(sum(pair) * 0.5 / n - middle))
            if b - a > n * (0.23 if middle in (0, 1) else 0.14):
                return None
            result.append((int(a), int(b)))
        return [(l[1], r[0] - l[1]) for l, r in itertools.pairwise(result)]

    xs = gaps(0, [(0, 0.045), (1 / 3, 0.033), (2 / 3, 0.033), (1, 0.045)])
    ys = gaps(1, [(0, 0.12), (0.5, 0.05), (1, 0.12)])
    if not xs or not ys:
        return None
    for spans in (xs, ys):
        widths = [length for _, length in spans]
        if min(widths) < 0.81 * max(widths):
            return None
    try:
        return [
            validate_rect(3 * j + i, [x, y, w, h], im.size)
            for j, (y, h) in enumerate(ys)
            for i, (x, w) in enumerate(xs)
        ]
    except ValueError:
        return None


def measurable(im, occupied):
    """Locate equal rectangular slides on a shared mat, allowing modest shifts and color noise."""
    import cv2

    ratio = min(1, 1440 / im.width)
    small = im.resize(
        (round(im.width * ratio), round(im.height * ratio)), Image.Resampling.BILINEAR
    )
    pixels = np.asarray(small, dtype=np.int16)
    h, w = pixels.shape[:2]
    baseline = np.median(pixels[: max(3, h // 18), ::4], axis=(0, 1))
    delta = np.max(np.abs(pixels - baseline), axis=2)
    approx = expected_rects(im.size)
    # Look for actual panel contours before using the prompt's coordinates.
    found = {}
    for threshold in (9, 4, 18, 35):
        binary = (delta > threshold).astype("uint8") * 255
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(
            binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for boundary in contours:
            x, y, bw, bh = cv2.boundingRect(boundary)
            if (
                bw < 0.22 * w
                or bh < 0.21 * h
                or cv2.contourArea(boundary) < 0.72 * bw * bh
            ):
                continue
            i = int((y + bh / 2) >= h / 2) * 3 + int(3 * (x + bw / 2) / w)
            if i >= occupied or i in found:
                continue
            try:
                found[i] = validate_rect(
                    i, [round(v / ratio) for v in (x, y, bw, bh)], im.size
                )
            except ValueError:
                pass
    if len(found) == occupied:
        return [found.get(i, b) for i, b in enumerate(approx)], "contours"
    if occupied == 6:
        detected = panel_seams(im)
        if detected:
            return detected, "panel_seams"

    # Same-color paper and mat can hide edges. Accept only clear gutters and an empty outside band.
    def seam(profile, point):
        middle = round(len(profile) * point)
        tolerance = max(3, round(len(profile) * 0.024))
        nearby = profile[middle - tolerance : middle + tolerance + 1]
        thickness = max(2, round(len(profile) * 0.004))
        return (
            np.convolve(nearby, np.ones(thickness) / thickness, mode="valid").min()
            < 0.027
        )

    active = delta > 14
    if (
        not seam(active.mean(axis=0), 1 / 3)
        or not seam(active.mean(axis=0), 2 / 3)
        or not seam(active.mean(axis=1), 0.5)
        or active[: h // 8].mean() > 0.028
        or active[-h // 8 :].mean() > 0.028
    ):
        raise ValueError(
            "没有检测到清楚的三列两行分隔。请核对是否误用了单页，边界有偏移时传 --boxes 实测六格。"
        )
    return approx, "gutters"


def measure(im, plan, manual=None):
    if im.width < 960 or abs(im.width / im.height - 16 / 9) > 0.09:
        raise ValueError("六宫格原图需为宽度至少 960 像素的 16:9 横图。")
    n = min(plan["total_pages"], 6)
    if manual is None:
        rects, method = measurable(im, n)
    else:
        if not isinstance(manual, list) or len(manual) != 6:
            raise ValueError("每套实测框应按顺序包含六个 [左,上,宽,高] 像素框。")
        rects, method = manual, "measured"
    rects = [validate_rect(i, r, im.size) for i, r in enumerate(rects)]
    seen = []
    for i, (x, y, w, h) in enumerate(rects):
        if (
            i
            and i % 3
            and x < sum(rects[i - 1][::2]) - 2
            or i >= 3
            and y < sum(rects[i - 3][1::2]) - 2
        ):
            raise ValueError("相邻缩略页出现重叠，请重新量取六宫格。")
        tile = crop(im, [x, y, w, h])
        tile = tile.crop((w // 22, h // 22, w - w // 22, h - h // 22))
        small = tile.resize((112, 63), Image.Resampling.LANCZOS)
        deviation = max(ImageStat.Stat(small).stddev)
        if i >= n:
            if deviation >= 6.0:
                raise ValueError(f"稿件只有 {n} 页，第 {i + 1} 格应留空。")
            continue
        if deviation < 4.5:
            raise ValueError(f"第 {i + 1} 格为空或看不清。请补回对应原页。")
        if any(
            max(ImageStat.Stat(ImageChops.difference(small, other)).mean) < 1.35
            for other in seen
        ):
            raise ValueError(f"第 {i + 1} 格和另一格重复，不能用单页复制填满总览。")
        seen.append(small)
    if max(b[2] for b in rects[:n]) / min(b[2] for b in rects[:n]) > 1.15:
        raise ValueError("六宫格的页幅差异太大，请核实原图或校正边界。")
    return rects, method


def make_card(source, number, name, stage, plan, measured, temp):
    from build_style_overview import build_overview

    key = f"{number:02}"
    raw = stage / f"raw-{key}.png"
    with Image.open(source) as source_image:
        if (
            source_image.info.get("slidemuse_style_option")
            or getattr(source_image, "n_frames", 1) != 1
        ):
            raise ValueError("请使用尚未加编号的单帧六宫格原图。")
        if source_image.width * source_image.height > 48000000:
            raise ValueError("预览画幅过大。")
        rgb = ImageOps.exif_transpose(source_image).convert("RGB")
    try:
        rects, method = measure(rgb, plan, measured.get(key))
    except ValueError as exc:
        raise ValueError(f"第 {key} 套。{exc}") from None
    rgb.info.clear()
    rgb.save(raw, format="PNG")
    focus = Path(temp) / f"check-{key}.png"
    crop(rgb, rects[plan["focus_slot"] - 1]).save(focus)
    items = [
        {"file": raw.name, "box": r, "slide_id": s["id"], "label": f"第 {s['page']} 页"}
        for s, r in zip(plan["slots"], rects, strict=True)
        if s
    ]
    spec = stage / f"layout-{key}.json"
    out = stage / f"{key}.png"
    width = min(3840, max(1920, round(rgb.width / 16) * 16))
    write(
        spec,
        {
            "slides": items,
            "width": width,
            "height": width * 9 // 16,
            "title": f"{key}   ·   {name}",
            "option": number,
            "name": name,
        },
    )
    result = build_overview(spec, out)
    spec.unlink()
    preview = io.BytesIO()
    with Image.open(out) as sheet:
        sheet.thumbnail((2880, 1620), Image.Resampling.LANCZOS)
        sheet.save(preview, "JPEG", quality=94, subsampling=0)
    return (
        {
            "number": number,
            "name": name,
            "image": out.name,
            "raw": raw.name,
            "source_sha256": sha(source),
            "size": list(rgb.size),
            "boxes": rects,
            "measurement": method,
            "shown_boxes": [s["content_box"] for s in result["tiles"]],
        },
        preview,
        focus,
    )


def check_gallery(data):
    if data.get("version") != 2:
        raise ValueError("旧的单页风格图不能当作四套六宫格。请重新展示六宫格。")
    validate_plan(data["plan"])
    for i, card in enumerate(data["cards"], 1):
        if card.get("raw") != f"raw-{i:02}.png" or len(card.get("boxes", [])) != 6:
            raise ValueError("缺少六宫格原图或实测位置。")
        for pos, rect in enumerate(card["boxes"]):
            validate_rect(pos, rect, card["size"])


def _cell_pattern(slot, rect, rows):
    """Use only OCR inside this exact cell. Distinguish prose from short section headings."""
    from pro_common import clean_word
    from pro_space import column_pattern

    x, y, w, h = rect
    headings = {clean_word(s) for s in slot.get("subheadings", [])}
    title = clean_word(slot.get("title", ""))
    marks = {}
    body = []
    for row in rows:
        box = row.get("ocr_box_px")
        if not box or len(box) != 4 or row.get("confidence", 0) < 0.75:
            continue
        left, top, width, height = box
        u, v = left - x, top - y
        if min(u, v) < 0 or u + width > w or v + height > h or min(width, height) <= 0:
            continue
        word = clean_word(row["text"])
        if not word or (word in title and v < h * 0.32):
            continue
        if word in headings:
            if len(word) >= 2 and row["confidence"] >= 0.86:
                marks[word] = ((u + width / 2) / w, (v + height / 2) / h)
            continue
        body.append({**row, "ocr_box_px": [u, v, width, height]})
    placement = column_pattern({"size": (w, h), "observed": body})
    if placement != "unknown":
        return placement, "body"
    # Some thumbnails contain headings only. Missing labels on the other side
    # can make a balanced page look one-sided, so require every planned heading.
    if len(marks) >= 2 and set(marks) == headings:
        placement = column_pattern(
            {
                "space": {
                    "composition": {"groups": [{"center": pt} for pt in marks.values()]}
                }
            }
        )
        if placement != "unknown":
            return placement, "subheadings"
    return "unknown", "unknown"


def review_columns(packet, stage, cache):
    """Compare all equivalent content cells. Keep independent focus-crop measurements."""
    from pro_ocr import cached

    plan, cards = packet["plan"], packet["cards"]
    result = packet["observed_layout"]
    slots = [
        s
        for s in plan["slots"]
        if s
        and s["role"]
        not in {
            "cover",
            "closing",
            "agenda",
            "section-divider",
            "title",
            "summary",
            "conclusion",
            "封面",
            "目录",
            "过渡",
            "结尾",
            "结束",
        }
    ]
    rows = [cached(stage / card["raw"], cache) for card in cards] if slots else []
    results, repeated = [], []
    for slot in slots:
        pos = slot["slot"] - 1
        patterns, basis = [], []
        for card, lines in zip(cards, rows, strict=True):
            pattern, source = _cell_pattern(slot, card["boxes"][pos], lines)
            if slot["slot"] == plan["focus_slot"]:
                pilot = result["patterns"].get(f"{card['number']:02}", "unknown")
                if pilot != "unknown":
                    pattern, source = pilot, "body"
            patterns.append(pattern)
            basis.append(source)
        locked = any((o.get("fixed") or [False] * 6)[pos] for o in plan["options"])
        results.append(
            {
                "page": slot["page"],
                "slot": slot["slot"],
                "patterns": patterns,
                "basis": basis,
                "fixed": locked,
            }
        )
        if (
            not locked
            and len(patterns) == 4
            and len(set(patterns)) == 1
            and patterns[0] in {"left", "right"}
        ):
            repeated.append(slot["page"])
            side = "左" if patterns[0] == "left" else "右"
            what = "正文" if set(basis) == {"body"} else "可识别的正文或小标题"
            result["advice"].append(
                f"原第 {slot['page']} 页在四套实图中，{what}都集中在{side}侧。"
                "核对是否需要改用上下分区、居中解读或逐组图文。"
            )
    result["content_cells"] = results
    result["same_side_pages"] = repeated
    result["unmeasured_pages"] = [
        r["page"] for r in results if "unknown" in r["patterns"]
    ]


def explicit_slot(reply, slot):
    phrase = unicodedata.normalize("NFKC", reply)
    matches = re.findall(
        r"(?:套的?|以|参考|取|就用|样图用|选用|使用|选|按)\s*第?\s*0?([1-6一二三四五六])\s*格",
        phrase,
    )
    slots = {"123456一二三四五六".index(x) % 6 + 1 for x in matches}
    if len(slots) > 1 or (slot is not None and slots and slot not in slots):
        raise ValueError("取样格与选择原话不符，请核对该套中实际使用的格子。")
    return next(iter(slots), slot)


def reference(folder, data, card, slot=None, rect=None, *, verify=None):
    plan = data["plan"]
    if slot is None:
        if rect is None:
            slot = plan["focus_slot"]
        else:
            x, y, w, h = box(rect, card["size"])
            slot = (
                1
                + int((y + h / 2) >= card["size"][1] / 2) * 3
                + int((x + w / 2) * 3 / card["size"][0])
            )
    if type(slot) is not int or not 1 <= slot <= 6 or not plan["slots"][slot - 1]:
        raise ValueError("请从选中套中指定实际有页面的一格。")
    area = card["boxes"][slot - 1]
    rect = validate_rect(slot - 1, rect if rect is not None else area, card["size"])
    x, y, w, h = rect
    ax, ay, aw, ah = area
    if (
        min(w / aw, h / ah) < 0.86
        or x < ax - 3
        or y < ay - 3
        or x + w > ax + aw + 3
        or y + h > ay + ah + 3
    ):
        raise ValueError("只能取一页完整的缩略图，请核实原图中的边界。")
    original = child(folder, card["raw"])
    with Image.open(original) as raw:
        if list(raw.size) != card["size"]:
            raise ValueError("原图的尺寸已更改。")
        chosen = crop(raw, rect).convert("RGB")
    target = child(
        folder, f"reference-{card['number']:02}-{slot}-{digest(rect)[:10]}.png"
    )
    if verify is None and not target.exists():
        with target.open("xb") as fp:
            chosen.save(fp, format="PNG")
    with Image.open(target) as retained:
        if (
            retained.size != chosen.size
            or retained.mode != "RGB"
            or ImageChops.difference(retained, chosen).getbbox()
        ):
            raise ValueError("单页风格参考与所选原图不一致。")
    entry = {
        "file": target.name,
        "sha256": sha(target),
        "slot": slot,
        "page_id": plan["slots"][slot - 1]["id"],
        "box": rect,
        "raw_sha256": sha(original),
    }
    if verify is not None and verify != entry:
        raise ValueError("风格参考的单页、裁框或文件有变化。")
    return entry


def active_selection(folder, data, reply):
    ref = reply.get("reference")
    if not isinstance(ref, dict):
        raise TypeError("需先从六宫格中选取单页风格参考。")
    card = data["cards"][reply["number"] - 1]
    reference(folder, data, card, ref.get("slot"), ref.get("box"), verify=ref)
    return {
        **reply,
        "overview": str(child(folder, card["image"])),
        "image": str(child(folder, ref["file"])),
        "sha256": ref["sha256"],
        "plan": data["plan"],
    }


def verify_content(selection, draft, report, root):
    plan = selection["plan"]
    if plan["content_id"] != content_key(draft):
        raise ValueError("文稿内容已改变，请用当前稿件核对预览与选择。")
    selected = [report["slides"][p["page"] - 1] for p in plan["slots"] if p]
    materials, routes = gather_materials(selected, root)
    from skill_reference import preview_refs

    requirements = plan.get("reference_requirements") or {}
    if requirements.get("reference"):
        preview_refs(
            dict(requirements, decision="locked-reference"),
            selected,
            root,
            materials,
            routes,
        )
    if [r["sha256"] for r in materials] != plan["references"]:
        raise ValueError("预览使用的素材已更改，请重新检查风格选择。")


def receipt(info):
    return {
        **summary(info),
        "page_order": [p["page"] if p else None for p in info["slots"]],
    }
