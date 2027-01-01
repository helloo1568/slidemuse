"""Measured cutouts, transparent material sheets, and independent placement."""

from collections import defaultdict

import cv2
import numpy as np
from PIL import Image
from pro_common import box, child, region, safe_id, sha, write

GAP = 12
SIDE = 3072


def normalize(page, change):
    """Only the source footprint participates in clearing. Target never changes that footprint."""
    size = page["size"]
    ids = set()
    for p in change.get("pictures", []):
        k = safe_id(p["id"])
        if k in ids:
            raise ValueError("重复的图片编号 " + k)
        ids.add(k)
        if "source_parts" in p:
            parts = [box(b, size) for b in p["source_parts"]]
            if not parts or p.get("mode") != "motif":
                raise ValueError("分部范围仅用于非空的纹样或题字")
            x = min(b[0] for b in parts)
            y = min(b[1] for b in parts)
            p["box"] = [
                x,
                y,
                max(b[0] + b[2] for b in parts) - x,
                max(b[1] + b[3] for b in parts) - y,
            ]
        source = box(p["box"], size)
        if "target" in p:
            target = box(p["target"], size)
            if abs(source[2] * target[3] / (source[3] * target[2]) - 1) > 0.035:
                raise ValueError("图件目标框会拉伸原图 " + p["id"])
            p["target"] = list(target)
        if "foreground_box" in p or "board" in p:
            if not all(
                p.get(key) for key in ("board", "board_sha256", "foreground_box")
            ):
                raise ValueError("外部图层需要组件板、文件校验值和实际裁片范围")
            if p.get("mode") != "motif":
                raise ValueError("透明板只替换已核对的独立纹样")
        if p.get("lettering") and p.get("mode") != "motif":
            raise ValueError("特殊题字需要按完整轮廓取样")


def references(edits, project):
    return {
        p["board"]: sha(child(project, p["board"]))
        for p in edits.get("pictures", [])
        if p.get("board")
    }


def cutout(rgb, item):
    """Keep antialiasing and disjoint fine strokes on locally uniform paper."""
    size = rgb.shape[1::-1]
    x, y, w, h = box(item["box"], size)
    roi = region(item["box"], size)
    patch = rgb[roi].astype(np.float32)
    mask = np.zeros((h, w), np.uint8)
    for part in item.get("source_parts", [item["box"]]):
        a, b, u, v = box(part, size)
        mask[b - y : b - y + v, a - x : a - x + u] = 1
    sides = np.concatenate((patch[0], patch[-1], patch[:, 0], patch[:, -1]))
    paper = np.median(sides, axis=0)
    noise = np.percentile(np.max(abs(sides - paper), axis=1), 70)
    if noise > 29 and "paper" not in item:
        raise ValueError(item["id"] + " 底纹过于复杂，请核对纸色、轮廓或提供独立底图")
    if "paper" in item:
        paper = np.array(
            list(bytes.fromhex(item["paper"].lstrip("#"))), dtype=np.float32
        )
        if paper.shape != (3,):
            raise ValueError("底色需要六位 RGB")
    delta = patch - paper
    contrast = np.max(abs(delta), axis=2)
    low = float(item.get("threshold", max(10, min(26, noise + 5))))
    if not 2 <= low <= 100:
        raise ValueError("请核对纹样色差阈值")
    # A minimum required opacity per channel allows the original colour to be recovered.
    polarity = item.get(
        "polarity",
        "dark" if paper.mean() > 196 else "light" if paper.mean() < 55 else "both",
    )
    if polarity not in ("dark", "light", "both"):
        raise ValueError("请核对前景明暗")
    # Bright halos from JPEG sharpening are not white strokes on rice paper.
    # Estimate edge coverage in the direction of the ink, with a saturated core.
    darker = np.max(-delta / np.maximum(1, paper), axis=2)
    lighter = np.max(delta / np.maximum(1, 255 - paper), axis=2)
    if polarity == "dark":
        coverage, contrast = darker, (-delta).max(axis=2)
    elif polarity == "light":
        coverage, contrast = lighter, delta.max(axis=2)
    else:
        coverage = np.maximum(darker, lighter)
    if item.get("ink") == "vermilion":
        r, g, b = patch.transpose(2, 0, 1)
        mask[(r - g < 30) | (r - b < 25)] = 0
    for rect in item.get("exclude_text", []):
        a, b, u, v = box(rect, size)
        left, top = max(0, a - x - 2), max(0, b - y - 2)
        right, bottom = min(w, a + u - x + 2), min(h, b + v - y + 2)
        if left < right and top < bottom:
            mask[top:bottom, left:right] = 0
    active = (contrast > low) & (mask != 0)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        active.astype("uint8"), 8
    )
    # Remove isolated low-energy paper noise, never detached full-colour ink dots.
    if count > 1:
        active &= (stats[labels, cv2.CC_STAT_AREA] >= 5) | (
            contrast >= max(40, low * 2)
        )
    scale = 200 if item.get("lettering") else 142
    alpha = np.where(active, np.clip(np.maximum(coverage, contrast / scale), 0, 1), 0)
    if np.count_nonzero(alpha) < 12 or (alpha > 0).mean() > 0.94:
        raise ValueError(item["id"] + " 未分离出可信轮廓")
    fg = np.clip(paper + delta / np.maximum(0.01, alpha[:, :, None]), 0, 255)
    fg[alpha == 0] = 0
    out = np.rint(np.dstack([fg, alpha * 255])).astype(np.uint8)
    # JPEG ringing around dark brush strokes extends past their visible antialiasing.
    pad = int(item.get("pad", 3 if item.get("lettering") else 1))
    if not 0 <= pad <= 12:
        raise ValueError("纹样清边须在 0 至 12 像素内")
    hole = cv2.dilate(
        active.astype("uint8"),
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1)),
    )
    if polarity != "both" and pad:
        halo = (np.max(abs(delta), axis=2) > low) & (contrast <= low)
        nearby = cv2.dilate(hole, np.ones((5, 5), np.uint8))
        hole[halo & (nearby > 0)] = 1
    if "source_parts" in item or item.get("exclude_text"):
        hole &= mask
    return roi, out, hole


def check_external(items, project):
    """One board can supply multiple slots. Every assigned slot must have a transparent border."""
    groups = defaultdict(list)
    for p in items:
        if p.get("board"):
            groups[child(project, p["board"])].append(p)
    result = {}
    for path, group in groups.items():
        identity = sha(path)
        with Image.open(path) as image:
            if image.format != "PNG" or (
                "A" not in image.getbands() and "transparency" not in image.info
            ):
                raise ValueError("需要带真实透明通道的 PNG 组件板")
            occupied = []
            for p in group:
                k = safe_id(p["id"])
                if p["board_sha256"] != identity:
                    raise ValueError(k + " 组件板有变动，请重新核对")
                x, y, w, h = box(p["foreground_box"], image.size)
                if any(
                    x < r and x + w > l and y < b and y + h > t
                    for l, t, r, b in occupied
                ):
                    raise ValueError(k + " 裁片与其他成员串格")
                occupied.append((x, y, x + w, y + h))
                crop = image.crop(occupied[-1]).convert("RGBA")
                alpha = np.asarray(crop)[:, :, 3]
                if not alpha.any() or alpha[[0, -1]].any() or alpha[:, [0, -1]].any():
                    raise ValueError(k + " 组件缺失或边界截断，请保留透明间隔")
                _, _, u, v = p.get("target", p["box"])
                # The measured crop includes the source margins, not an arbitrary grid slot.
                if abs(w * v / (h * u) - 1) > 0.035 or min(w / u, h / v) < 0.90:
                    raise ValueError(k + " 分辨率不足或图幅不匹配")
                result[k] = np.asarray(crop.resize((u, v), Image.Resampling.LANCZOS))
    return result


def extract(rgb, item, external, standard):
    roi, pixels, hole = (
        cutout(rgb, item) if item.get("mode") == "motif" else standard(rgb, item)
    )
    _, _, w, h = map(round, item.get("target", item["box"]))
    if item["id"] in external:
        new = external[item["id"]]
        # A shifted or missing component must not silently overwrite the measured original.
        prev = cv2.resize(pixels[:, :, 3], (w, h), interpolation=cv2.INTER_LINEAR) > 20
        now = new[:, :, 3] > 20
        if (prev & now).sum() / max(1, (prev | now).sum()) < 0.55:
            raise ValueError(item["id"] + " 回图与原图轮廓差异过大，请校正实际裁片范围")
        pixels = new
    elif pixels.shape[:2] != (h, w):
        pixels = np.asarray(
            Image.fromarray(pixels).resize((w, h), Image.Resampling.LANCZOS)
        )
    return roi, pixels, hole


def export(folder, items):
    """Pack native-resolution slots with transparent gutters. Read back every slot losslessly."""
    members = []
    for p in items:
        if p.get("mode", "photo") == "photo" and not p.get("radius"):
            continue
        path = folder / ("asset-" + safe_id(p["id"]) + ".png")
        with Image.open(path) as image:
            w, h = image.size
        members.append((h, w, p, path))
    sheets = []
    x = y = GAP
    rowh = 0
    for h, w, p, path in sorted(members, key=lambda a: (-a[0], -a[1], a[2]["id"])):
        if (
            not sheets
            or x + w + GAP > SIDE
            and y + rowh + h + 2 * GAP > SIDE
            or y + h + GAP > SIDE
        ):
            sheets.append([])
            x = y = GAP
            rowh = 0
        if x > GAP and x + w + GAP > SIDE:
            y += rowh + GAP
            x = GAP
            rowh = 0
        sheets[-1].append((x, y, w, h, p, path))
        x += w + GAP
        rowh = max(rowh, h)
    log = []
    for i, slots in enumerate(sheets, 1):
        size = (
            max(a + c for a, _, c, *_ in slots) + GAP,
            max(b + d for _, b, _, d, *_ in slots) + GAP,
        )
        board = Image.new("RGBA", size)
        file = folder / f"components-{i:02d}.png"
        rows = []
        for x, y, w, h, p, path in slots:
            with Image.open(path) as im:
                asset = im.convert("RGBA")
                board.paste(asset, (x, y))
                alpha = np.asarray(asset)[:, :, 3]
                if not alpha.any():
                    raise ValueError(p["id"] + " 素材为空")
                issues = []
                if alpha.min() > 0:
                    issues.append("不透明底色")
                if p.get("mode") == "motif" and (
                    alpha[[0, -1]].any() or alpha[:, [0, -1]].any()
                ):
                    issues.append("边缘有像素，请查看细笔画和轮廓")
                _, _, u, v = p["box"]
                if min(u / w, v / h) < 0.9 and not p.get("board"):
                    issues.append("放大后清晰度需目视确认")
                rows.append(
                    {
                        "id": p["id"],
                        "box": p["box"],
                        "source_parts": p.get("source_parts"),
                        "visible_pixels": int(np.count_nonzero(alpha)),
                        "transparent_pixels": int(np.sum(alpha == 0)),
                        "target": p.get("target", p["box"]),
                        "foreground_box": [x, y, w, h],
                        "lettering": p.get("lettering"),
                        "input_board": p.get("board_sha256"),
                        "input_crop": p.get("foreground_box"),
                        "review": issues,
                    }
                )
        board.save(file)
        with Image.open(file) as saved:
            for x, y, w, h, p, path in slots:
                with Image.open(path) as im:
                    if (
                        saved.crop((x, y, x + w, y + h)).tobytes()
                        != im.convert("RGBA").tobytes()
                    ):
                        raise ValueError(p["id"] + " 组件板裁片回读不一致")
        log.append({"board": file.name, "board_sha256": sha(file), "members": rows})
    if log:
        write(folder / "components.json", log)
    return log
