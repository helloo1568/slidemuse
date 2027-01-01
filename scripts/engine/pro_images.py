"""Bind approved copy to actual image files. OCR reads pixels, never a reviewer-supplied transcription."""

from __future__ import annotations

import tempfile
from collections import Counter
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageOps
from pptx import Presentation
from pptx.util import Inches
from pro_common import (
    check_state,
    child,
    clean_word,
    digest,
    fresh,
    get,
    norm,
    sha,
    write,
)
from pro_content import numbered, source_line, validate
from pro_scan import reconcile
from pro_space import measure_page, observed_rhythm
from pro_visual import (
    PLAN_VERSION,
    bind_materials,
    compare_art,
    empty_observation,
    image_signals,
    prompt_for,
    verify_visual,
)
from pro_words import readback
from render_deck import render_selected


def fragments(expected, chunks):
    """Two wrapped sentences in adjacent columns can be interleaved in OCR reading order."""
    target = clean_word(expected)
    if not target:
        return True
    compact = [clean_word(item) for item in chunks if clean_word(item)]
    if len(target) == 1:
        return target in compact or (
            not target.isdecimal() and any(target in t for t in compact)
        )
    if any(target in token for token in compact):
        return True
    ends = {0}
    for _ in range(6):
        next_ends = {
            n + len(t) for n in ends for t in compact if t and target.startswith(t, n)
        }
        if len(target) in next_ends:
            return True
        ends = next_ends - ends
        if not ends:
            break
    return False


def digits(lines):
    # Do not concatenate separate numeric labels across OCR boxes.
    return {v.replace(",", "") for t in lines for v in numbered(t)}


def compare_copy(items, reads, show_sources=False):
    from skill_review import binding_mismatches

    expected = [r["text"] for r in items]
    marked = []
    for read in reads:
        marked.extend(line["text"] for line in read if source_line(line["text"]))
        for left, right in pairwise(read):
            combined = left["text"] + right["text"]
            if (
                not source_line(left["text"])
                and not source_line(right["text"])
                and source_line(combined)
            ):
                marked.append(combined)
    visible = [[line["text"] for line in read] for read in reads]
    missing = [
        s for s in expected if not any(fragments(s, chunks) for chunks in visible)
    ]
    wanted = digits(expected)
    observed = set().union(*(digits(v) for v in visible))
    reported = list(dict.fromkeys(marked))
    unrequested = [
        text
        for text in reported
        if not show_sources or not any(norm(text) in norm(value) for value in expected)
    ]
    # Catch added mini-captions and dropped repeated units. A merged OCR row can also
    # contain two adjacent approved phrases, so treat mismatches as review items.
    target_counts = Counter(clean_word(row) for row in expected)
    observed_counts = [
        Counter(clean_word(text) for text in chunks) for chunks in visible
    ]
    absent_repeats = []
    for token, count in target_counts.items():
        if (
            token
            and count > 1
            and max(
                (
                    sum(s.count(token) * n for s, n in counter.items())
                    for counter in observed_counts
                ),
                default=0,
            )
            < count
        ):
            absent_repeats.append(
                next(row for row in expected if clean_word(row) == token)
            )
    added = []
    for chunks in visible:
        tokens = [clean_word(s) for s in chunks]
        for text, t in zip(chunks, tokens, strict=True):
            if len(t) < 3 or not any(ch.isalpha() for ch in t) or source_line(text):
                continue
            permitted = sum(s.count(t) * n for s, n in target_counts.items())
            actual = sum(s.count(t) for s in tokens)
            if (not permitted and not fragments(text, expected)) or (
                permitted and actual > permitted
            ):
                added.append(text)
    return {
        "missing": list(dict.fromkeys(missing)),
        "numbers_missing": sorted(wanted - observed),
        "value_context": binding_mismatches(items, reads),
        "unexpected_numbers": sorted(observed - wanted),
        "unexpected_attribution": unrequested,
        "check_extra_labels": list(dict.fromkeys(added)),
        "check_repeated_labels": absent_repeats,
    }


def check_jobs(draft, jobs):
    spec = get(draft)
    from skill_workflow import require_approval

    require_approval(spec, style=True)
    report = validate(spec)
    if not report["ok"]:
        raise ValueError("内容检查未通过 " + str(report["errors"]))
    jobs = Path(jobs).resolve()
    state = get(jobs / "job.json")
    if not report["ready_for_images"] or state.get("visual_version") != PLAN_VERSION:
        raise ValueError("请补齐逐页 visual_plan 后用本版 prepare 重新生成生图任务")
    if (
        spec.get("content_approved") is not True
        or not str(spec.get("content_authorization", "")).strip()
    ):
        raise ValueError("需要确认内容或明确委托")
    if state["draft_id"] != report["draft_id"] or state["pages"] != [
        e["id"] for e in report["slides"]
    ]:
        raise ValueError("出图任务与已确认文稿不一致，请重新生成任务")
    if set(state.get("files", {})) != {k + ".json" for k in state["pages"]}:
        raise ValueError("出图任务不完整")
    from skill_reference import binding, require_ready

    require_ready(spec, report, draft)
    check_state(jobs, state["files"])
    if spec["style"]["decision"] == "locked-reference":
        from pro_common import child

        source = child(Path(draft).resolve().parent, spec["style"]["reference"])
        if state["style"].get("image") != str(source) or state["style"].get(
            "sha256"
        ) != sha(source):
            raise ValueError("本轮参考图已变化，请按原任务重新核对。")
    for page, slide in zip(spec["slides"], report["slides"], strict=True):
        item = get(jobs / (slide["id"] + ".json"))
        expected = prompt_for(
            slide,
            spec["style"]["visual_spec"],
            str(page.get("visual_brief", page.get("brief", ""))),
            report["show_sources"],
        )
        if (
            item.get("visual_plan") != slide["visual_plan"]
            or item.get("prompt") != expected
            or item.get("visible") != [r["text"] for r in slide["items"]]
            or item.get("text_density") != slide["text_density"]
            or item.get("layout") != slide["layout"]
            or item.get("id") != slide["id"]
            or item.get("draft_id") != report["draft_id"]
            or item.get("style")
            != binding(
                state["style"], spec["style"], slide, Path(draft).resolve().parent, jobs
            )
            or item.get("visual_materials", [])
            != bind_materials(slide, Path(draft).resolve().parent)
        ):
            raise ValueError(
                slide["id"] + " 生图要求与画面计划或参考图不一致，请重新 prepare"
            )
    if state["style"].get("preview_id"):
        from pro_gallery import chosen
        from skill_sheets import verify_content

        active = chosen(Path(state["style"]["image"]).parent)
        verify_content(active, spec, report, Path(draft).resolve().parent)
        if (
            active["preview_id"] != state["style"]["preview_id"]
            or state["style"]["option"] != active["number"]
            or state["style"]["image"] != active["image"]
            or state["style"].get("sha256") != active["sha256"]
            or state["style"].get("slot") != active["reference"]["slot"]
            or state["style"].get("page_id") != active["reference"]["page_id"]
        ):
            raise ValueError("当前用户选择已更新，请按新选择出图")
    if (
        state["style"].get("sha256")
        and sha(state["style"]["image"]) != state["style"]["sha256"]
    ):
        raise ValueError("模板已变化")
    return report


def _prior_reviews(roots, report, jobs_id):
    index = {}
    for root in roots or []:
        actual = get(Path(root) / "actual.json")
        answers = get(Path(root) / "review.json")
        if (
            actual.get("visual_version") != PLAN_VERSION
            or answers.get("observation_id") != digest(actual)
            or [p["id"] for p in actual["pages"]] != [p["id"] for p in answers["pages"]]
        ):
            raise ValueError("旧核对记录不完整或不属于该批图片，请检查 --reuse 目录")
        same = actual["draft_id"] == report["draft_id"] and actual["jobs"] == jobs_id
        for row, reply in zip(actual["pages"], answers["pages"], strict=True):
            if same or row.get("page_input"):
                index.setdefault(row["id"], []).append((row, reply, same))
    return index


def _keep_checked(row, slide, bitmap, candidates):
    for prior, reply, same in candidates:
        if prior.get("page_input") != row["page_input"]:
            continue
        # Compare the fresh OCR output, actual image, evidence, warnings and plan.
        # A partial review from an older build is usable only for precisely the same job.
        if any(prior.get(k) != v for k, v in row.items() if k != "page_input"):
            continue
        if prior.get("design_attention") != row.get("design_attention"):
            continue
        if prior.get("similar_pages") != row.get("similar_pages"):
            continue
        sample = {"visual_version": PLAN_VERSION, "pages": [row]}
        try:
            verify_answers(sample, {"observation_id": digest(sample), "pages": [reply]})
            verify_visual(row, reply, slide, bitmap)
        except (TypeError, ValueError, KeyError):
            continue
        return reply
    return None


def _blank_review(row):
    from skill_reference_review import blank

    return {
        **blank(row),
        "id": row["id"],
        "checked_words": False,
        "checked_meaning": False,
        "checked_style": False,
        **({"title_observed": ""} if row.get("title_design") else {}),
        "no_extra_attribution": False,
        "notes": "",
        "discrepancies": "",
        "visual": empty_observation(row["visual"]),
    }


def image_check(draft, jobs, images, out, cache=None, only=None, reuse=None):
    report = check_jobs(draft, jobs)
    keys = [slide["id"] for slide in report["slides"]]
    if only is not None and (
        not only or len(only) != len(set(only)) or not set(only).issubset(keys)
    ):
        raise ValueError("请选择实际任务中的页面编号，例如 --only s05")
    out = fresh(out)
    images = Path(images).resolve()
    cache = Path(cache) if cache else out.parent / ".slidemuse-ppt-ocr"
    rows = []
    jobs_id = sha(Path(jobs) / "job.json")
    previous = _prior_reviews(reuse, report, jobs_id)
    keep = {}
    comparisons = []
    slides = {s["id"]: s for s in report["slides"]}
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "review"
        stage.mkdir()
        for page in report["slides"]:
            key = page["id"]
            if only and key not in only:
                continue
            files = [
                child(images, key + ext)
                for ext in [".png", ".jpg", ".jpeg"]
                if child(images, key + ext).is_file()
            ]
            if len(files) != 1:
                raise ValueError(f"{key} 需要一张编号相同的 PNG 或 JPG")
            path = files[0]
            ident = sha(path)
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                if min(im.size) < 64 or im.width * im.height > 48000000:
                    raise ValueError(f"{key} 请提供清晰、可读取的单页 PNG 或 JPG。")
                size = list(im.size)
            from skill_review import read_pair

            reads = read_pair(im, cache)
            observed = reconcile(*reads)
            compare = compare_copy(page["items"], reads, report["show_sources"])
            signals = image_signals(page, im, observed)
            space = measure_page(observed, size, page, im)
            from skill_pilot import frame_error

            framing = frame_error(size)
            if framing:
                space.update(blocked=True, frame_issue=framing, status="原图画幅待处理")
                space["attention"].insert(0, framing)
            job = get(Path(jobs) / (key + ".json"))
            job.pop("draft_id")
            page_input = digest([job, page, report["show_sources"]])
            if sha(path) != ident:
                raise ValueError(key + " 识别期间图片有变化")
            rows.append(
                {
                    "id": key,
                    "page_input": page_input,
                    "file": path.name,
                    "sha256": ident,
                    "size": size,
                    "observed": observed,
                    "text_audit": readback(page, [observed]),
                    "space": space,
                    "difference": compare,
                    "visual": signals,
                    **(
                        {"title_design": page["layout"]["headline"]["lettering"]}
                        if page["layout"]["headline"].get("lettering")
                        and not page["layout"]["headline"].get("accent_range")
                        else {}
                    ),
                }
            )
            from skill_reference_review import observe

            if result := observe(job, page, im, observed):
                rows[-1]["reference_check"] = result
            if not page["brief"]:
                compare_art(rows[-1], im, comparisons)
        from skill_review import deck_review

        design = deck_review(report, rows)
        for row in rows:
            key = row["id"]
            if key in design["attention"]:
                row["design_attention"] = design["attention"][key]
            if key in previous:
                with Image.open(child(images, row["file"])) as raw:
                    old = _keep_checked(
                        row,
                        slides[key],
                        ImageOps.exif_transpose(raw).convert("RGB"),
                        previous[key],
                    )
                if old:
                    keep[key] = old
        data = {
            "draft_id": report["draft_id"],
            "jobs": jobs_id,
            "visual_version": PLAN_VERSION,
            "pages": rows,
            "observed_layout": observed_rhythm(rows),
            "design_review": design,
            "blocking": [
                p["id"]
                for p in rows
                if p["id"] in design["reflow_pages"]
                or p.get("reference_check", {}).get("duplicate")
                or p["difference"]["unexpected_attribution"]
                or not p["observed"]
                or (p.get("text_audit") or {}).get("blocked")
                or p["space"]["blocked"]
            ],
        }
        write(stage / "actual.json", data)
        write(stage / "design-review.json", design)
        write(
            stage / "review.json",
            {
                "observation_id": digest(data),
                "pages": [keep.get(p["id"]) or _blank_review(p) for p in rows],
            },
        )
        from pro_visual import review_sheet

        first = next((i for i, r in enumerate(rows) if r["id"] not in keep), 0)
        review_sheet(
            stage / "看图核对.html",
            images,
            report,
            rows,
            observations=keep,
            start=first,
        )
        from skill_reference_review import COMPARE, comparison

        compared = comparison(stage, jobs, images, rows, slides)
        stage.rename(out)
    from skill_queue import record_checks, review_summary

    progress = record_checks(jobs, data, out, images, keys, report)
    return {
        "can_deliver": False,
        "pilot_result": progress.get("pilot_result"),
        "next_batch": progress.get("next_batch", []),
        "status": "repair" if data["blocking"] else "inspect_images",
        "progress": progress,
        "continue_with": progress["continue_with"],
        "folder": str(out),
        "blocking": data["blocking"],
        "checked": [p["id"] for p in rows],
        "observed_layout": data["observed_layout"],
        "design_review": design,
        "design_report": str(out / "design-review.json"),
        "body_readback": [
            {"id": p["id"], **p["text_audit"]} for p in rows if p.get("text_audit")
        ],
        "readability": [{"id": p["id"], **p["space"]} for p in rows],
        "reused": list(keep),
        "needs_review": [p["id"] for p in rows if p["id"] not in keep],
        "similar_art": {
            p["id"]: p["similar_pages"] for p in rows if p.get("similar_pages")
        },
        "pending": progress["continue_with"],
        "visual_review": str(out / "看图核对.html"),
        **({"reference_comparison": str(out / COMPARE)} if compared else {}),
        "visual_attention": [
            {
                "id": p["id"],
                "attention": p["visual"]["attention"] + p["space"]["attention"],
            }
            for p in rows
            if p["visual"]["attention"] or p["space"]["attention"]
        ],
        "review": [review_summary(p) for p in rows if any(p["difference"].values())],
        "next": progress["next"],
    }


def verify_answers(data, reply):
    from skill_composition import require_variety

    require_variety(data.get("design_review", {}))
    if reply.get("observation_id") != digest(data) or [
        p.get("id") for p in reply["pages"]
    ] != [p["id"] for p in data["pages"]]:
        raise ValueError("图片或识别结果已更新，原审核无效")
    seen = set()
    for page, review in zip(data["pages"], reply["pages"], strict=True):
        if page.get("space", {}).get("frame_issue"):
            raise ValueError(page["id"] + " " + page["space"]["frame_issue"])
        if page.get("space", {}).get("blocked"):
            raise ValueError(
                f"{page['id']} 实际画面有多行正文过小，请放大重排或按小节拆页"
            )
        if (page.get("text_audit") or {}).get("blocked"):
            raise ValueError(
                f"{page['id']} 成图没有读到完整正文。检查漏段、截字和字号，重新排版或提供更清晰的原图。"
            )
        if page["difference"]["unexpected_attribution"] or not page["observed"]:
            raise ValueError(f"{page['id']} 检出额外来源或无法读到页面，请先修复")
        from skill_reference_review import check as check_reference

        check_reference(page, review)
        if page.get("title_design"):
            observed = review.get("title_observed")
            if (
                not isinstance(observed, str)
                or len(norm(observed)) < 6
                or norm(observed) == norm(page["title_design"])
            ):
                raise ValueError(
                    page["id"]
                    + " 请看成图，在 title_observed 简述标题的实际笔形、层次或与参考图的差异。不能照抄计划。"
                )
        notes = norm(review.get("notes", ""))
        if (
            not all(
                review.get(k) is True
                for k in (
                    "checked_words",
                    "checked_meaning",
                    "checked_style",
                    "no_extra_attribution",
                )
            )
            or len(notes) < 8
            or notes in seen
        ):
            raise ValueError(f"{page['id']} 需要逐页实际观察，不能用内容稿自动填通过")
        seen.add(notes)
        if (
            any(page["difference"].values())
            and len(norm(review.get("discrepancies", ""))) < 8
        ):
            raise ValueError(f"{page['id']} 请逐项核对识别与原图的不同")
        if data.get("visual_version"):
            verify_visual(page, review)


def assemble(draft, jobs, images, review, out, backend="auto"):
    content = check_jobs(draft, jobs)
    data = get(Path(review) / "actual.json")
    spec = get(draft)
    if (
        data.get("visual_version") != PLAN_VERSION
        or data["draft_id"] != content["draft_id"]
        or data["jobs"] != sha(Path(jobs) / "job.json")
        or [s["id"] for s in data["pages"]] != [s["id"] for s in content["slides"]]
    ):
        raise ValueError("图片核对和当前任务不一致")
    from skill_review import verify_design

    verify_design(content, data)
    answer = get(Path(review) / "review.json")
    verify_answers(data, answer)
    out = fresh(out)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "delivery"
        folder = stage / "pages"
        folder.mkdir(parents=True)
        prs = Presentation()
        prs.slide_width = Inches(13.333333)
        prs.slide_height = Inches(7.5)
        visual_history = []
        for n, (page, raw) in enumerate(
            zip(data["pages"], spec["slides"], strict=True), 1
        ):
            path = child(images, page["file"])
            if sha(path) != page["sha256"]:
                raise ValueError(f"{page['id']} 图片已换，请重新识别")
            audit = readback(content["slides"][n - 1], [page["observed"]])
            if audit != page.get("text_audit") or (audit and audit["blocked"]):
                raise ValueError(
                    f"{page['id']} 成图的正文核对与识别记录不符，请重新 image-check"
                )
            target = folder / f"{n:03}.png"
            with Image.open(path) as im:
                bitmap = ImageOps.exif_transpose(im).convert("RGB")
                if content["slides"][n - 1]["layout"].get("reference_purpose"):
                    from skill_reference_review import verify as verify_reference

                    verify_reference(
                        get(child(jobs, page["id"] + ".json")),
                        content["slides"][n - 1],
                        bitmap,
                        page,
                    )
                actual_space = measure_page(
                    page["observed"], bitmap.size, content["slides"][n - 1], bitmap
                )
                if page.get("space") != actual_space or actual_space["blocked"]:
                    raise ValueError(
                        f"{page['id']} 正文疏密与原始测量不符，请重新 image-check"
                    )
                verify_visual(
                    page, answer["pages"][n - 1], content["slides"][n - 1], bitmap
                )
                if not content["slides"][n - 1]["brief"]:
                    compare_art(
                        {k: page[k] for k in ("id", "sha256", "observed")},
                        bitmap,
                        visual_history,
                    )
                bitmap.save(target, compress_level=2)
            s = prs.slides.add_slide(prs.slide_layouts[6])
            s.shapes.add_picture(str(target), 0, 0, prs.slide_width, prs.slide_height)
            if spec.get("notes_requested") is True and raw.get("speaker_notes"):
                s.notes_slide.notes_text_frame.text = raw["speaker_notes"]
            raw.update(
                image_file=target.relative_to(stage).as_posix(),
                image_status="approved",
                image_sha256=sha(target),
            )
        peers = {
            item[0]["id"]: item[0].get("similar_pages", []) for item in visual_history
        }
        for row in data["pages"]:
            if peers.get(row["id"], []) != row.get("similar_pages", []):
                raise ValueError(row["id"] + " 跨页图件比对有变化，请重新核对整套")
        file = stage / "图片版.pptx"
        prs.save(file)
        again = Presentation(file)
        if len(again.slides) != len(spec["slides"]):
            raise ValueError("导出页数不匹配")
        for slide, raw in zip(again.slides, spec["slides"], strict=True):
            if (
                len(slide.shapes) != 1
                or slide.shapes[0].image.blob
                != child(stage, raw["image_file"]).read_bytes()
            ):
                raise ValueError("页面图片与输出不符")
            speaker = (
                slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
            )
            if speaker != (
                raw.get("speaker_notes", "")
                if spec.get("notes_requested") is True
                else ""
            ):
                raise ValueError("演讲备注不符")
        from skill_export import file_only, finish
        from skill_preview import thumbnail

        if file_only(backend):
            thumbnail(file, folder / "001.png")
            write(stage / "image-deck.pages.json", spec)
            return finish(stage, out, file, len(again.slides))
        actual = render_selected(
            file, stage / "render", 1600, backend, list(range(1, len(again.slides) + 1))
        )
        from pro_qa import compare_layout
        from pro_rebuild import pixels

        measures = []
        for i in range(1, len(again.slides) + 1):
            diff = compare_layout(
                pixels(folder / f"{i:03}.png"), pixels(stage / "render" / f"{i:03}.png")
            )
            if diff["mean_abs_rgb"] > 6 or diff["major_drift"]:
                raise ValueError(f"第 {i} 页渲染与原图不一致")
            measures.append(diff)
        thumbnail(file, stage / "render" / "001.png")
        write(stage / "image-deck.pages.json", spec)
        write(
            stage / "render.json",
            {"backend": actual, "pages": measures, "pptx_sha256": sha(file)},
        )
        stage.rename(out)
    return {
        "file": str(out / "图片版.pptx"),
        "pages": len(again.slides),
        "renderer": actual,
        "approved": str(out / "image-deck.pages.json"),
        "images": str(out / "pages"),
    }
