"""Evidence and layout review for new decks only. Never amend an approved sentence."""

from __future__ import annotations

import re
from itertools import combinations

from pro_common import norm

VALUE = re.compile(
    r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?:万亿|亿|万|千)?"
    r"(?:个百分点|千瓦时|平方米|摄氏度|小时|分钟|公里|千米|公斤|人次|万人|美元|亿元|万元|元|人|件|次|个|台|倍|年|月|日|天|秒|吨|%|‰|°c|km|kg|kwh|ms|min|h)?"
)
POLARITY = re.compile(
    r"不再|并未|没有|无须|不|未|无|上升|下降|增加|减少|提升|降低|超过|低于|高于|增长|下滑|同比|环比|上限|下限"
)
CAUSE = re.compile(
    r"导致|带来|得益于|原因|由于|因此|因为|从而|使得|造成|说明|意味着|影响|需要|避免|才能|以便|有助于|如果|否则|因而|结果|所以|建议|为此|应当|because|therefore|result|due to",
    re.IGNORECASE,
)
COMPARE = re.compile(
    r"增长|增加|减少|改善|差距|提高|提升|降低|下降|上升|下滑|翻番|节省|快了|慢了"
)
BASE = re.compile(
    r"相较|比较|相比|相对|基准|基期|同比|环比|同期|原来|原先|从.+到|由.+至|比.+[高低快慢多减少]|较.+[高低多减少]"
)


def normalize(text):
    return norm(text).replace("–", "-").replace("—", "-").replace("﹣", "-")


def scene_brief(brief, layout):
    """Only remove provisional page geometry. Keep directions inside an illustration."""
    from skill_composition import art_words
    from skill_relations import scene_notes

    if layout and layout.get("reference_mode") == "layout":
        from skill_composition import reference_art

        return "" if layout.get("reference_person") == "keep" else reference_art(brief)
    from skill_composition import free_art

    return (
        brief.strip()
        if not layout or layout.get("fixed")
        else scene_notes(art_words(free_art(brief, layout)), layout)
    )


def anchors(text):
    value = normalize(text)
    numbers = tuple(m[0].replace(",", "") for m in VALUE.finditer(value))
    return numbers, tuple(POLARITY.findall(value))


def distinct_key(text):
    """Ignore list ordinals. Keep time, units, direction and signs in fact identity."""
    phrase = re.sub(r"^\s*(?:[（(]\d+[)）]|\d+[、.)）](?!\d))\s*", "", text)
    return anchors(phrase)


def editorial(slides):
    from pro_words import BODY, statements

    seen = {}
    feedback = {}
    for page in slides:
        if page.get("text_density", {}).get("mode") != "report":
            continue
        key = page["id"]
        lines = [v for v in page.get("items", []) if v["role"] in BODY]
        notes = []
        sentences = list(statements(lines))
        body = "。".join(s for _, s, _ in sentences)
        if (
            body
            and not CAUSE.search(body)
            and not any(s["role"] in ("reason", "action", "boundary") for s in lines)
        ):
            notes.append("核对正文是否解释原因或影响，必要时用材料中的具体情境补清。")
        if VALUE.search(body) and COMPARE.search(body) and not BASE.search(body):
            notes.append("比较数据要说明和谁比、起止时间或适用条件。")
        repeats = []
        for _, phrase, _ in sentences:
            token = re.sub(r"[，,。；;！!]", "", normalize(phrase))
            if token in seen and seen[token] != key:
                repeats.append(seen[token])
            seen.setdefault(token, key)
        if repeats:
            notes.append(
                "正文和 "
                + "、".join(dict.fromkeys(repeats))
                + " 有重复陈述，核对本页新增的事实或推论。"
            )
        if notes:
            feedback[key] = notes
    return feedback


def read_pair(rgb, cache):
    """Keep the two model settings and output order independent of scheduling."""
    import hashlib
    import os
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    from filelock import FileLock
    from pro_common import digest, write
    from pro_ocr import MODELS, OCR_VERSION, _from_cache, lines

    folder = Path(cache)
    folder.mkdir(parents=True, exist_ok=True)
    base = {"rgb_v1": hashlib.sha256(rgb.tobytes()).hexdigest(), "size": list(rgb.size)}
    results = {}
    missing = {}
    for detail in (True, False):
        settings = {"models": digest(MODELS), "ocr": OCR_VERSION, "detail": detail}
        identity = {**base, **settings}
        target = folder / (digest(identity) + ".json")
        result = _from_cache(target, identity)
        if result is not None:
            results[detail] = result
        else:
            missing[detail] = target, identity

    def recognize(detail):
        target, identity = missing[detail]
        with FileLock(str(target) + ".lock", timeout=180):
            result = _from_cache(target, identity)
            if result is None:
                result = lines(rgb, detail)
                write(
                    target,
                    {
                        "identity": identity,
                        "lines": result,
                        "checksum": digest([identity, result]),
                    },
                )
            return result

    # Each engine already runs up to four CPU threads. For large originals
    # leave room for full-resolution RGB and detector scratch buffers.
    cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    if len(missing) == 2 and cpus >= 8 and rgb.width * rgb.height <= 8_000_000:
        worker = None
        try:
            try:
                worker = ThreadPoolExecutor(max_workers=1)
                quick = worker.submit(recognize, False)
            except (OSError, RuntimeError):
                # A restricted host may disallow starting a thread.
                pass
            else:
                # Recognition errors must still propagate for either model.
                results[True] = recognize(True)
                results[False] = quick.result()
        finally:
            if worker is not None:
                worker.shutdown(wait=True)
    for detail in missing:
        if detail not in results:
            results[detail] = recognize(detail)
    return [results[True], results[False]]


def binding_mismatches(items, reads):
    """Check values *with their local context*, including swapped labels with equal totals."""
    from pro_common import clean_word
    from pro_images import fragments
    from pro_words import BREAK, _reading_orders

    observed = [
        re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", normalize(row["text"]))
        for rows in reads
        for row in rows
    ]
    sequences = [line for rows in reads for line in _reading_orders(rows)]
    actual = [clean_word(t) for t in observed] + sequences
    problems = []
    for item in items:
        text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", normalize(item["text"]))
        if not VALUE.search(text):
            continue
        # Identical nearby words can hide a swap between years, branches or cohorts.
        # Compare each complete numerical statement before relying on short neighbors.
        for sentence in BREAK.split(text):
            values = VALUE.findall(sentence)
            if not values or clean_word(sentence) in values:
                continue
            if not any(clean_word(sentence) in s for s in actual) and not fragments(
                sentence, observed
            ):
                problems.append(
                    {
                        "id": item.get("id"),
                        "value": " / ".join(values),
                        "context": sentence,
                    }
                )
        for m in VALUE.finditer(text):
            before = clean_word(text[: m.start()])[-5:]
            after = clean_word(text[m.end() :])[:4]
            token = clean_word(m[0])
            if not token or not before and not after:
                continue
            pattern = re.compile(
                re.escape(before)
                + (r"(?<![\d.+-])" if not before else "")
                + re.escape(token)
                + (r"(?![\d.])" if not after and token[-1].isdigit() else "")
                + re.escape(after)
            )
            if not any(pattern.search(row) for row in actual):
                problems.append(
                    {
                        "id": item.get("id"),
                        "value": m[0],
                        "context": before + m[0] + after,
                    }
                )
    return problems


def structure_runs(rows, slides, patterns):
    streak = []
    runs = []
    order = {k: n for n, k in enumerate(slides)}
    for row in rows:
        key = row["id"]
        pattern = patterns.get(key, "unknown")
        if pattern in ("left", "right"):
            pattern = "side"
        cfg = slides[key]
        layout = cfg.get("layout", {})
        # A fixed template or a chapter boundary interrupts a run of automatic layouts.
        if cfg.get("text_density", {}).get("mode") != "report" or layout.get("fixed"):
            pattern = "unknown"
        groups = row.get("space", {}).get("composition", {}).get("groups", [])
        if pattern in ("distributed", "middle") and groups:
            centers = [p["center"] for p in groups]
            pattern += (
                "-"
                + str(min(len(groups), 4))
                + "-"
                + str(round(sum(c[1] for c in centers) / len(centers) * 4))
            )
        if streak and (
            pattern != streak[-1][1] or order[key] != order[streak[-1][0]] + 1
        ):
            if len(streak) >= 3:
                runs.append([i for i, _ in streak])
            streak = []
        if pattern != "unknown":
            streak.append((key, pattern))
    if len(streak) >= 3:
        runs.append([i for i, _ in streak])
    return runs


def deck_review(report, rows):
    from pro_common import clean_word
    from pro_space import observed_rhythm
    from pro_words import BODY, statements

    slides = {s["id"]: s for s in report["slides"]}
    rhythm = observed_rhythm(rows)
    runs = structure_runs(rows, slides, rhythm["patterns"])
    from skill_composition import repair_pages, repeated_regions

    matches = repeated_regions(rows, slides)
    from skill_direction import visual_runs

    contours = visual_runs(rows, slides)
    reflow = repair_pages(matches)
    # Similar artwork is advisory. Coarse OCR regions must never override
    # the measured paragraph positions used to request a reflow.
    runs += [run for run in matches if run not in runs]
    alerts, measures, seen = {}, {}, {}

    def add(key, text):
        if text not in alerts.setdefault(key, []):
            alerts[key].append(text)

    for row in rows:
        key = row["id"]
        slide = slides[key]
        audit = row.get("text_audit") or {}
        area = row.get("space", {})
        vals = row.get("difference", {}).get("value_context", [])
        measures[key] = {
            "appearance": row.get("visual", {}).get("appearance", {}),
            "placement": rhythm["patterns"][key],
            "coverage": audit.get("coverage"),
            "text_area": area.get("all_text_area"),
            "body_area": area.get("body_area"),
            "median_height_960": area.get("median_height_960"),
            "observed_units": (area.get("budget") or {}).get("observed_units"),
            "art_direction": slide.get("layout", {}).get("art_direction", {}),
            "planned_art_pct": round(slide.get("layout", {}).get("art_share", 0) * 100),
            "numbers_to_check": vals,
        }
        if vals:
            add(
                key,
                "对照原图检查数值、单位及对应的对象："
                + "、".join(v["context"] for v in vals[:5]),
            )
        if audit.get("blocked") or audit.get("missing"):
            add(key, "正文未读全，先检查漏句、字高和换行。")
        if (area.get("body_band") or {}).get("bottom_only"):
            add(key, "正文只在底部出现，请核对是否将主要论据缩成了图注。")
        if row.get("similar_pages"):
            add(
                key,
                "与 "
                + "、".join(row["similar_pages"])
                + " 插图近似，核实是否确实表达不同事实。",
            )
        for note in area.get("attention", []) + row.get("visual", {}).get(
            "attention", []
        ):
            add(key, note)
        if slide.get("text_density", {}).get("mode") != "report":
            continue
        actual = "".join(clean_word(line["text"]) for line in row["observed"])
        # Only count a cross-page repetition when the text was also read from the bitmap.
        repeated = set()
        visible = 0
        for _, s, _ in statements(slide["items"]):
            token = clean_word(s)
            if token not in actual:
                continue
            visible += 1
            if token in seen:
                repeated.add(seen[token])
            seen.setdefault(token, key)
        measures[key]["fully_read_statements"] = visible
        if repeated:
            add(
                key,
                "图上正文与 "
                + "、".join(sorted(repeated))
                + " 有相同陈述，确认本页新增的依据与影响。",
            )
        refs = {
            r
            for p in (slide.get("visual_plan") or {}).get("parts", [])
            for r in p.get("refs", [])
        }
        ids = {v["id"] for v in slide.get("items", []) if v["role"] in BODY}
        if ids and refs and ids.isdisjoint(refs):
            add(key, "图示没有直接对应正文的标记，目视核对图中对象、动作和结论。")
    ratios = {
        k: m["appearance"].get("title_to_body_height")
        for k, m in measures.items()
        if slides[k].get("text_density", {}).get("mode") == "report"
        and m["appearance"].get("measured_body_lines", 0) >= 3
    }
    ratios = {k: r for k, r in ratios.items() if r is not None and r > 0}
    if len(ratios) >= 4:
        from statistics import median

        center = median(ratios.values())
        for k, r in ratios.items():
            if r > center * 1.55 or r < center * 0.65:
                add(
                    k,
                    "标题与正文字高比明显偏离同套正文页，核对是否有意强调或错认标题。",
                )
    from skill_relations import review_reading

    review_reading(rows, slides, add)
    from skill_contours import frame_review

    framing = frame_review(rows, slides)
    for key, message in framing["attention"].items():
        add(key, message)
    for group in contours:
        for key in group:
            add(
                key,
                "遮去文字后，"
                + "、".join(group)
                + " 的主图轮廓或镜像相近，核对主体大小、边界和阅读路径。",
            )
    for key in reflow:
        add(key, "本页与相邻页实测图文位置重复。保留原文，改变图文分区后重新核对。")
    for run in runs:
        for key in run:
            add(
                key,
                "连续 "
                + "、".join(run)
                + " 正文分布近似。左右镜像算同一种，按文意核对是否需要变化。",
            )
    return {
        "scope": "full" if [r["id"] for r in rows] == list(slides) else "partial",
        "pages": measures,
        "consecutive_layouts": runs,
        "frame_review": framing,
        "repeated_regions": matches,
        "similar_art_runs": contours,
        "reflow_pages": reflow,
        "attention": alerts,
        "review_pages": list(alerts),
        "automatic_redraw": False,
    }


def verify_design(report, data):
    expected = deck_review(report, data["pages"])
    if (
        expected["scope"] != "full"
        or data.get("design_review") != expected
        or any(
            row.get("design_attention", []) != expected["attention"].get(row["id"], [])
            for row in data["pages"]
        )
    ):
        raise ValueError(
            "整套审查缺失或与原图记录不一致，请用本版 image-check 核对全稿。"
        )
    from skill_composition import require_variety

    require_variety(expected)


def compare_previews(stage, cards, plan):
    """Compare same-slot contours, insensitive to recoloring. Include horizontal mirrors."""
    import cv2
    import numpy as np
    from PIL import Image

    features = {}
    for card in cards:
        number = card["number"]
        with Image.open(stage / card["raw"]) as im:
            for rect, slot in zip(card["boxes"], plan["slots"], strict=True):
                if not slot:
                    continue
                x, y, w, h = rect
                data = np.asarray(
                    im.crop((x, y, x + w, y + h)).convert("RGB").resize((240, 135))
                )
                gray = cv2.cvtColor(data, cv2.COLOR_RGB2GRAY)
                edges = cv2.Canny(cv2.equalizeHist(gray), 65, 150)
                edges[:4, :] = edges[-4:, :] = edges[:, :4] = edges[:, -4:] = 0
                edge = cv2.resize(edges, (24, 15), interpolation=cv2.INTER_AREA).astype(
                    float
                )
                edge -= edge.mean()
                mag = np.linalg.norm(edge)
                if mag > 1:
                    features[number, slot["slot"]] = edge / mag
    matches = []
    for a, b in combinations([v["number"] for v in cards], 2):
        common = [s for i, s in features if i == a and (b, s) in features]
        similar = []
        for s in common:
            left, right = features[a, s], features[b, s]
            if (
                max(float((left * right).sum()), float((left * right[:, ::-1]).sum()))
                >= 0.88
            ):
                similar.append(s)
        if (
            common
            and len(similar) * 3 >= len(common) * 2
            and len(similar) >= min(2, plan["total_pages"])
        ):
            matches.append({"options": [a, b], "slots": similar})
    from skill_direction import sheet_runs

    local_runs = sheet_runs(features, cards, plan)
    return {
        "within_sheet": local_runs,
        "similar_pairs": matches,
        "compared_slots": len(features),
        "advice": [
            f"第 {m['options'][0]}、{m['options'][1]} 套多个对应格轮廓相近，请核对是否只换了颜色或左右翻转。"
            for m in matches
        ]
        + [
            f"第 {m['option']} 套的第 "
            + "、".join(map(str, m["slots"]))
            + " 格主体分布相近，请检查是否复用了同一版式。"
            for m in local_runs
        ],
    }


def revise_page(a):
    """One-image correction. Keep previous originals, review and export available."""
    import shutil
    import tempfile
    from pathlib import Path

    from PIL import Image
    from pro_common import child, digest, fresh, get, sha
    from pro_images import check_jobs, image_check
    from skill_steps import files_for

    report = check_jobs(a.draft, a.jobs)
    ids = [s["id"] for s in report["slides"]]
    old = get(a.review / "actual.json")
    answers = get(a.review / "review.json")
    if (
        a.page not in ids
        or [p["id"] for p in old["pages"]] != ids
        or answers["observation_id"] != digest(old)
        or [p["id"] for p in answers["pages"]] != ids
    ):
        raise ValueError("请使用同一套完整页序及其审核记录，核实要替换的页码。")
    out = fresh(a.out)
    if out.is_relative_to(a.images.resolve()) or out.is_relative_to(a.review.resolve()):
        raise ValueError("返修副本须放在原图和核对目录外。")
    with Image.open(a.replacement) as im:
        if im.format not in ("PNG", "JPEG") or getattr(im, "n_frames", 1) != 1:
            raise ValueError("替换页应为单张 PNG 或 JPG。")
        suffix = ".png" if im.format == "PNG" else ".jpg"
        im.verify()
    replacement_id = sha(a.replacement)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "revision"
        art = stage / "art"
        art.mkdir(parents=True)
        for page in old["pages"]:
            key = page["id"]
            if key == a.page:
                if replacement_id == page["sha256"]:
                    raise ValueError("替换图与当前原图完全相同，请直接沿用原核对记录。")
                original = files_for(a.images, key)
                if (
                    not original
                    or original.name != page["file"]
                    or sha(original) != page["sha256"]
                ):
                    raise ValueError("原图与核对记录不同，无法制作返修对照")
                src, stamp = a.replacement, replacement_id
                name = key + suffix
            else:
                src = files_for(a.images, key)
                if not src or src.name != page["file"]:
                    raise ValueError(f"{key} 缺少当时核对的原图。")
                name, stamp = src.name, page["sha256"]
            target = child(art, name)
            shutil.copyfile(src, target)
            if sha(target) != stamp:
                raise ValueError(key + " 与核对时的文件不符，请先确认原图。")
        from skill_compare import compare

        delta = compare(original, art / (a.page + suffix), stage / "compare", a)
        if sha(original) != next(
            p["sha256"] for p in old["pages"] if p["id"] == a.page
        ):
            raise ValueError("返修过程中原图发生变化")
        stage.rename(out)
    result = image_check(
        a.draft,
        a.jobs,
        out / "art",
        out / "review",
        cache=a.cache or a.jobs.resolve().parent / "cache",
        reuse=[a.review],
    )
    result.update(
        replaced=a.page,
        comparison=str(out / "compare" / "index.html"),
        changes=delta,
        originals_kept=len(ids) - 1,
        images=str(out / "art"),
        network_calls=0,
        next="先看 compare/index.html 核对选区和框外变化，再看 design-review.json 和需复核的原图。整套放映和交付核对仍须重做。",
    )
    return result
