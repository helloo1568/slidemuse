"""Measured, reviewable paragraph joins and local restoration of flat backdrops."""

from __future__ import annotations

import itertools
import re
from statistics import median

from pro_common import norm, safe_id


def bounds(rects):
    x = min(b[0] for b in rects)
    y = min(b[1] for b in rects)
    return [
        x,
        y,
        max(b[0] + b[2] for b in rects) - x,
        max(b[1] + b[3] for b in rects) - y,
    ]


def compatible(prev, row):
    x, y, w, h = prev["ocr_box_px"]
    a, b, c, d = row["ocr_box_px"]
    return (
        min(h, d) > 0
        and abs(a - x) <= 0.55 * min(h, d)
        and 0.8 <= d / h <= 1.24
        and max(0.82 * h, 0.93 * h - 3) <= b - y <= 2.05 * h
        and c <= w * 1.25
        and not re.search(r"^(?:[•●▪◆■]|[（(]?\d+[、)）])", row["text"])
    )


def _aligned(items):
    boxes = [row["ocr_box_px"] for row in items]
    height = median(r[3] for r in boxes)
    left = [x for x, y, w, h in boxes]
    centers = [x + w / 2 for x, y, w, h in boxes]

    def spread(values):
        return max(values) - min(values)

    if spread(centers) <= height * 0.65 and spread(centers) + 2 < spread(left):
        return "center"
    if spread(left) <= height * 0.65:
        return "left"
    return None


def _verified_lines(items):
    """Permit OCR padding and centered lines only when the approved paragraph matches."""
    for first, second in itertools.pairwise(items):
        x, y, w, h = first["ocr_box_px"]
        a, b, c, d = second["ocr_box_px"]
        if (
            min(h, d, w, c) <= 0
            or max(h, d) > 1.36 * min(h, d)
            or not 0.72 * min(h, d) <= b - y <= 1.8 * max(h, d)
            or min(x + w, a + c) - max(x, a) < 0.55 * min(w, c)
            or re.search(r"^(?:[•●▪◆■]|[（(]?\d+[、)）])", second["text"])
        ):
            return False
    return bool(_aligned(items))


def _english_groups(lines, targets, used):
    # Whitespace at a real word boundary may be absent in OCR. Preserve all other
    # characters exactly, including punctuation. Ambiguous chains require review.
    for target in targets:
        if len(re.findall(r"[a-zA-Z]{2,}", target)) < 4:
            continue
        solutions = []
        for line in lines:
            if (
                line["id"] in used
                or len(line["text"].strip()) < 3
                or not target.startswith(line["text"])
            ):
                continue
            chain = [line]
            text = line["text"]
            joins = []
            while len(chain) < 24 and text != target:
                found = []
                for row in lines:
                    if row["id"] in used or not row["text"].strip():
                        continue
                    if not _verified_lines([*chain, row]):
                        continue
                    for sep in ("", " "):
                        if target.startswith(text + sep + row["text"]):
                            found.append((row, sep))
                if len(found) != 1:
                    break
                row, sep = found[0]
                chain.append(row)
                joins.append(sep)
                text += sep + row["text"]
            if text != target or len(chain) < 2:
                continue
            ids = [r["id"] for r in chain]
            box = bounds([r["ocr_box_px"] for r in chain])
            x, y, w, h = box
            if any(
                x < a + c / 2 < x + w and y < b + d / 2 < y + h
                for r in lines
                if r["id"] not in ids
                for a, b, c, d in [r["ocr_box_px"]]
            ):
                continue
            solutions.append(
                {
                    "lines": ids,
                    "box": box,
                    "matched_copy": True,
                    "text": text,
                    "joins": joins,
                    "align": _aligned(chain),
                }
            )
        if len(solutions) == 1:
            used.update(solutions[0]["lines"])
            yield solutions[0]


def paragraph_options(page, corrections=None):
    """Only join verified text in a single column. Keep old IDs bound to the same source lines."""
    from pro_words import BODY

    targets = [r["text"] for r in page.get("approved", []) if r["role"] in BODY]
    if (
        not targets
        and page.get("approved")
        and all(
            r.get("role") in {"label", "title", "subtitle", "number", "kicker"}
            for r in page["approved"]
        )
    ):
        return []
    lines = []
    for original in page["lines"]:
        patch = (corrections or {}).get(original["id"], {})
        if isinstance(patch, str):
            patch = {"text": patch}
        lines.append(
            {**original, **{k: patch[k] for k in ("text", "ocr_box_px") if k in patch}}
        )
    lines.sort(key=lambda r: (r["ocr_box_px"][1], r["ocr_box_px"][0]))
    history = page.get("object_plan", {}).get("paragraphs", [])
    existing = {tuple(p["lines"]): p["id"] for p in history}
    reserved = set(existing.values())
    options, partial, used = [], [], set()
    options.extend(_english_groups(lines, targets, used))
    for start in lines:
        if start["id"] in used or len(norm(start["text"])) < (5 if targets else 8):
            continue
        chain = [start]
        while len(chain) < 24:
            last = chain[-1]
            content = "".join(r["text"] for r in chain)
            if content in targets or (
                not targets and re.search(r"[。！？!?;；]$", last["text"].strip())
            ):
                break
            possible = [r for r in lines if r["id"] not in used and compatible(last, r)]
            if targets:
                possible = [
                    r
                    for r in possible
                    if any(content + r["text"] in t for t in targets)
                ]
            if not possible:
                break
            chain.append(possible[0])
        if len(chain) < 2:
            continue
        content = "".join(r["text"] for r in chain)
        ids = [r["id"] for r in chain]
        group = bounds([r["ocr_box_px"] for r in chain])
        x, y, w, h = group
        if any(
            x < a + c / 2 < x + w and y < b + d / 2 < y + h
            for r in lines
            if r["id"] not in ids
            for a, b, c, d in [r["ocr_box_px"]]
        ):
            continue
        row = {
            "lines": ids,
            "box": group,
            "matched_copy": bool(targets),
            "text": content,
        }
        if targets and content not in targets:
            if any(t.startswith(content) or t.endswith(content) for t in targets):
                partial.append(row)
            continue
        used.update(ids)
        options.append(row)
    # A single approved passage can flow through two distinct columns. Require both
    # halves, exact punctuation, unambiguous order and no intersecting source lines.
    for target in targets:
        pairs = []
        for left in partial:
            x, y, w, h = left["box"]
            for right in partial:
                u, v, _a, b = right["box"]
                if (
                    x + w < u
                    and min(y + h, v + b) > max(y, v)
                    and left["text"] + right["text"] == target
                    and not used.intersection(left["lines"] + right["lines"])
                ):
                    pairs.append((left, right))
        if len(pairs) == 1:
            for row in pairs[0]:
                used.update(row["lines"])
                options.append({**row, "split_columns": True})
    next_num = 1
    for row in options:
        found = existing.get(tuple(row["lines"]))
        if not found:
            while f"para_{next_num:02}" in reserved:
                next_num += 1
            found = f"para_{next_num:02}"
            reserved.add(found)
        row["id"] = found
    return options


def revised_plan(page, change):
    old = page.get("object_plan", {}).get("paragraphs", [])
    updates = change.get("correct", {})
    dirty = {
        k
        for k, v in updates.items()
        if isinstance(v, str)
        or (isinstance(v, dict) and ("text" in v or "ocr_box_px" in v))
    }
    if old and not dirty and page.get("object_plan", {}).get("join_version") == 3:
        return old
    return paragraph_options(page, updates)


def paragraph_plan(project):
    from pathlib import Path

    from pro_common import child, digest, get, sha

    folder = Path(project).resolve()
    catalog, edits = (get(folder / f) for f in ("inventory.json", "decisions.json"))
    if edits["inventory_id"] != digest(catalog):
        raise ValueError("校字记录和识字清单不符")
    results = []
    for page in catalog["pages"]:
        if sha(child(folder, page["source"])) != page["sha256"]:
            raise ValueError(page["id"] + " 原图已变，请按当前图重新核对")
        change = edits["pages"][page["id"]]
        options = revised_plan(page, change)
        chosen = change.get("use_paragraphs", [])
        results.append(
            {
                "page": page["id"],
                "candidates": options,
                "chosen": chosen,
                "review": [k for k in chosen if not any(r["id"] == k for r in options)],
            }
        )
    return {
        "pages": results,
        "next": "按候选中的原行核对，确认后才加入 use_paragraphs。未匹配原文的异字仍需校正。",
    }


def materialize(page, change):
    selected = change.pop("use_paragraphs", [])
    if "paragraph_groups" in change:
        raise ValueError("请用 use_paragraphs 选择实测段落。")
    if not selected:
        return
    available = {r["id"]: r for r in revised_plan(page, change)}
    if (
        not isinstance(selected, list)
        or not all(isinstance(k, str) and k in available for k in selected)
        or len(set(selected)) != len(selected)
    ):
        raise ValueError(page["id"] + " 段落编号须来自本页 object-plan.json 且不重复。")
    excluded = set(change.get("remove", {})) | set(change.get("ignore", {}))
    excluded.update(r[k] for r in change.get("links", []) for k in ("from", "to"))
    for key in selected:
        if excluded.intersection(available[key]["lines"]):
            raise ValueError(key + " 含移除、忽略或独立关联的行，请保持原行。")
    change["paragraph_groups"] = [available[key] for key in selected]


def promises(rows, changes):
    """QA reconstructs the promise from corrected source lines and their original positions."""
    records = {r["id"]: r for r in rows}
    joined = {}
    skip = set()
    for group in changes.get("paragraph_groups", []):
        ids = group["lines"]
        name = safe_id(group["id"])
        if (
            name in records
            or len(ids) < 2
            or skip.intersection(ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError(name + " 合并编号冲突")
        subset = [records[k] for k in ids]
        joins = group.get("joins", [""] * (len(subset) - 1))
        aligned = (
            _verified_lines(subset)
            if "joins" in group and group.get("matched_copy")
            else all(compatible(a, b) for a, b in itertools.pairwise(subset))
        )
        if (
            len(joins) != len(subset) - 1
            or any(s not in ("", " ") for s in joins)
            or any("removed" in r or "\n" in r["text"] for r in subset)
            or not aligned
        ):
            raise ValueError(name + " 合并区域已变化，请按原行复核。")
        content = "".join(r["text"] + sep for r, sep in zip(subset, [*joins, ""]))
        if group.get("matched_copy") and content != group["text"]:
            raise ValueError(name + " 校正后与文稿不符，请保留逐行编辑。")
        joined[ids[0]] = {
            "id": name,
            "text": content,
            "joined": True,
            "ocr_box_px": bounds([r["ocr_box_px"] for r in subset]),
        }
        skip.update(ids)
    return [
        joined.get(r["id"], r) for r in rows if r["id"] not in skip or r["id"] in joined
    ]


def paragraph_family(parts, style):
    """Keep intentional run-level typography. Otherwise prefer one verified face for all lines."""
    from collections import Counter

    from pro_type import supports, system_faces

    content = "".join(e["text"] for e in parts)
    choices = Counter(e["font"] for e in parts)
    if (
        len(choices) < 2
        or not re.search("[\u3400-\u9fff]", content)
        or any("font" in style.get(e["id"], {}) for e in parts)
    ):
        return None
    for family, _ in choices.most_common():
        if any(
            supports(file, content)
            for name, file, bold in system_faces(family, content, fetch=False)
        ):
            return family
    return None


def paragraph_reference(parts, texts, style):
    """Use a nearby explicit body face only when size, colour and script agree across the passage."""
    if any("font" in style.get(p["id"], {}) for p in parts):
        return None
    content = "".join(p["text"] for p in parts)
    if len(re.findall("[一-龥]", content)) < 10:
        return None
    from statistics import median

    from pro_type import supports, system_faces

    pt = median(p["font_size"] for p in parts)

    def rgb(text):
        return bytes.fromhex(text["color"].lstrip("#"))

    candidates = set()
    for e in texts:
        settings = style.get(e["id"], {})
        if (
            not settings.get("font")
            or len(re.findall("[一-龥]", e["text"])) < 10
            or abs(e["font_size"] - pt) > 0.14 * pt
            or any(max(abs(a - b) for a, b in zip(rgb(e), rgb(p))) > 34 for p in parts)
        ):
            continue
        candidates.add((e["font"], settings.get("bold")))
    if len(candidates) == 1:
        family, bold = candidates.pop()
        if any(
            supports(file, content)
            for _, file, _ in system_faces(family, content, fetch=False)
        ):
            return family, bold
    return None


def script_spacing(element, options, target_pt=None):
    """Keep cursive joins legible and avoid crushing ordinary Latin words."""
    slanted = (
        element.get("italic")
        and element["text"].isascii()
        and element["text"].isdigit()
    )
    if (
        "tracking_pt" in options
        or "spans" in element
        or "text_arc" in element
        or not (slanted or re.search("[A-Za-z]{2,}", element["text"]))
    ):
        return element
    size = element["font_size"]
    script = re.search(
        r"script|handwrit|cursive|callig|chancery|penmanship|brush|手写|花体|连笔",
        str(element.get("font", "")),
        re.IGNORECASE,
    )
    tracking = element.get("tracking_pt", 0)
    if tracking >= 0 or (
        not script
        and not slanted
        and (tracking >= -0.048 * size or re.search("[一-龥]", element["text"]))
    ):
        return element
    if "font_size" not in options:
        advance = 0.5 * len(element["text"])
        if target_pt and element.get("font"):
            from PIL import ImageFont
            from skill_font_catalog import family_faces, split_file

            fonts = family_faces(element["font"], element["text"], fetch=False)
            if fonts:
                face = min(
                    fonts,
                    key=lambda f: (
                        f.bold != element.get("bold", False),
                        f.italic != element.get("italic", False),
                    ),
                )
                file, index = split_file(face.file)
                try:
                    advance = max(
                        0.1,
                        ImageFont.truetype(str(file), 128, index=index).getlength(
                            element["text"]
                        )
                        / 128,
                    )
                except (OSError, ValueError, AttributeError):
                    pass
        target = (
            target_pt * (0.968 if script else 1)
            if target_pt
            else size * advance + tracking * (len(element["text"]) - 1)
        )
        element["font_size"] = round(
            max(
                min(size, 6),
                size * (0.65 if target_pt else 0.82),
                min(size, target / advance),
            ),
            2,
        )
    element["tracking_pt"] = 0.0
    return element


def build_paragraphs(texts, metrics, changes, size):
    groups = changes.get("paragraph_groups", [])
    if not groups:
        return texts, []
    target = promises(metrics, changes)
    by_id = {t["id"]: t for t in texts}
    ink = {row["id"]: row["ink_box"] for row in metrics}
    style = {row["id"]: row.get("style", {}) for row in metrics}
    for group in groups:
        codes = group["lines"]
        parts = [by_id[k] for k in codes]
        reference = paragraph_reference(parts, texts, style)
        family = reference[0] if reference else paragraph_family(parts, style)
        if family:
            parts = [dict(t, font=family) for t in parts]
            if reference and reference[1] is not None:
                for part in parts:
                    if "bold" not in style[part["id"]]:
                        part["bold"] = reference[1]
            for code in codes:
                row = next(row for row in metrics if row["id"] == code)
                row["paragraph_font"] = family
        fonts = [t["font_size"] for t in parts]
        if max(fonts) > min(fonts) * 1.25 or any(
            "spans" in t or "text_gradient" in t or "text_arc" in t for t in parts
        ):
            raise ValueError(group["id"] + " 字号或字效差异较大，请保留分行。")
        breaks = []
        text = ""
        spaces = group.get("joins", [""] * (len(parts) - 1))
        for part, sep in zip(parts, [*spaces, ""], strict=True):
            text += part["text"] + sep
            breaks.append(len(text))
        x, y, w, h = bounds([[t[k] for k in ("x", "y", "w", "h")] for t in parts])
        centers = [t["y"] + t["h"] * 0.5 for t in parts]
        pitch = median(b - a for a, b in itertools.pairwise(centers))
        pt = median(fonts)
        # Centered OCR frames have padding on both sides; the joined frame is
        # left-aligned. Start at actual ink and fit each run to its own width.
        x = max(0, min(ink[k][0] for k in codes) - max(1, pt * size[0] / 960 * 0.045))
        w = max(
            w, max(ink[k][0] + ink[k][2] for k in codes) - x + pt * size[0] / 960 * 0.8
        )
        if group.get("align") == "center":
            center = median(ink[k][0] + ink[k][2] / 2 for k in codes)
            half = min(center, size[0] - center, max(center - x, x + w - center))
            x, w = center - half, 2 * half
        spans = []
        import unicodedata

        begin = 0
        for part, end in zip(parts, breaks, strict=True):
            content = part["text"]
            tracking = part.get("tracking_pt", 0)
            if "tracking_pt" not in style[part["id"]] and all(
                unicodedata.east_asian_width(c) in ("W", "F") for c in content
            ):
                advance = ink[part["id"]][2] * 960 / size[0] + pt * (
                    0.55 if content[-1] in "。！？，；" else 0.08
                )
                tracking = max(-pt * 0.12, min(pt * 0.12, advance / len(content) - pt))
            span = {
                "start": begin,
                "end": end,
                "tracking_pt": round(tracking, 2),
                "color": part["color"],
                "bold": part.get("bold", False),
            }
            if part["font"] != parts[0]["font"]:
                span["font"] = part["font"]
            spans.append(span)
            begin = end
        line_spacing = max(0.8, min(1.8, pitch * 960 / size[0] / (1.2 * pt)))
        merged = {
            **parts[0],
            "id": group["id"],
            "source": "pro-paragraph",
            "text": text,
            "name": text[:36],
            "soft_breaks": breaks[:-1],
            "font_size": pt,
            "x": x,
            "y": y,
            "w": min(size[0] - x, w),
            "h": min(size[1] - y, h),
            "valign": "middle",
            "align": group.get("align", "left"),
            "line_spacing": round(line_spacing, 3),
            "tracking_pt": median(t.get("tracking_pt", 0) for t in parts),
            "spans": spans,
        }
        by_id[group["id"]] = merged
    return [by_id[r["id"]] for r in target if "removed" not in r], [
        g["id"] for g in groups
    ]


def repair_background(image, mask, fallback, gradients=None):
    """Fill measured flat and linear backgrounds within the selected mask only."""
    import cv2
    import numpy as np

    if mask.mean() > 0.85:
        raise ValueError("待清除区过大，需对齐的干净底图")
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"), 8)
    result = image.copy()
    pending = mask.copy()
    restored = []
    for i in range(1, count):
        x, y, w, h, area = map(int, stats[i])
        if min(w, h) < 12 or area < 0.5 * w * h:
            continue
        pad = max(4, min(12, round(min(w, h) * 0.07)))
        if (
            x < pad
            or y < pad
            or x + w + pad > image.shape[1]
            or y + h + pad > image.shape[0]
        ):
            continue
        roi = (slice(y - pad, y + h + pad), slice(x - pad, x + w + pad))
        pixels = image[roi]
        target = labels[roi] == i
        # Sample all four faces, keeping anti-aliased edge pixels out of the estimate.
        good = mask[roi] == 0
        faces = [
            (slice(0, pad - 2), slice(pad, w + pad)),
            (slice(-pad + 2, None), slice(pad, w + pad)),
            (slice(pad, h + pad), slice(0, pad - 2)),
            (slice(pad, h + pad), slice(-pad + 2, None)),
        ]
        sides = [pixels[f][good[f]] for f in faces]
        if min(map(len, sides)) < 12:
            continue
        paper = np.median(np.concatenate(sides), axis=0)
        if not all((np.abs(v - paper).max(axis=1) <= 4).mean() >= 0.95 for v in sides):
            from skill_fidelity import gradient_patch

            patch = gradient_patch(pixels, good, target, pad)
            if patch is not None:
                result[roi][target] = patch
                pending[roi][target] = 0
                if gradients is not None:
                    gradients.append([x, y, w, h])
            continue
        result[roi][target] = np.rint(paper).astype("uint8")
        pending[roi][target] = 0
        restored.append([x, y, w, h])
    if pending.any():
        result = fallback(result, pending)
    return result, restored
