"""Read-only guidance and explicit local progress. No paid calls or inferred approvals."""

from __future__ import annotations

from pathlib import Path

from pro_common import child, get, safe_id, sha
from skill_pilot import check_args, fresh_folder, phase


def step(name, guidance, args=(), **details):
    return {
        "step": name,
        "next": guidance,
        "next_args": [str(i) for i in args],
        **details,
    }


def preview_step(root, draft, gallery, choice, report):
    from pro_gallery import chosen, handoff
    from skill_sheets import verify_content

    if (gallery / "preview.json").is_file():
        verify_content(
            get(gallery / "preview.json"), get(draft), report, draft.resolve().parent
        )
        if (gallery / "choice.json").is_file():
            selected = chosen(gallery)
            option = selected["plan"]["options"][selected["number"] - 1]
            from skill_design import selected_style

            return step(
                "record_style",
                "在稿件中记录实际选择，style.decision 用 selected，写明 visual_spec。沿用用户选择，不再询问。",
                option=selected["number"],
                name_chosen=selected["name"],
                suggested_style=selected_style(
                    selected["image"], selected, selected["plan"]
                ),
                selected_look=option.get("look", ""),
                selected_direction=option.get("direction", ""),
                planned_colors=option.get("colors", []),
            )
        packet = handoff(gallery)
        if (gallery / "display.json").is_file():
            return step(
                "wait_selection",
                "已登记展示。等用户明确选择后再按原话运行 select，不能自行挑选。",
                preview_id=packet["preview_id"],
            )
        return step(
            "display_styles",
            packet["next"] + "实际发出后用 display 登记真实回执。",
            present_files=packet["present_files"],
            style_review=packet.get("style_review", {}),
            observed_layout=packet.get("observed_layout", {}),
            preview_id=packet["preview_id"],
        )
    styles = root / "styles.json"
    previews = root / "previews"
    grid = previews / "grid.json"
    if grid.is_file():
        info = get(grid)
        if info.get("grid") != [3, 2] or len(info.get("options", [])) != 4:
            raise ValueError("预览计划不完整，需四张三列两行的真实六宫格。")
        from skill_grid import content_key

        if info.get("content_id") != content_key(get(draft)):
            raise ValueError("逐页内容已经变化，旧预览不能代表本次选型。")
        pics = [previews / f"{n:02}.png" for n in range(1, 5)]
        if all(pic.is_file() for pic in pics):
            labels = [row.get("name") for row in info["options"]]
            if not all(labels):
                return step(
                    "name_styles",
                    "已收到四套图。用 gallery 登记与各图一致的四个名称，不能重画已有图。",
                    images=[str(p) for p in pics],
                    grid=str(grid),
                )
            return step(
                "assemble_gallery",
                "先逐格核实原图和页序，再生成对比图、独立大图和放大页。",
                [
                    "gallery",
                    gallery,
                    "--grid",
                    grid,
                    "--images",
                    *pics,
                    "--names",
                    *labels,
                    "--check-layout",
                    "--cache",
                    root / "cache",
                ],
            )
        requests = [
            pic.with_suffix(".request.json") for pic in pics if not pic.is_file()
        ]
        if choice == "current" and all(p.is_file() for p in requests):
            return step(
                "draw_previews",
                "用当前生图工具按任务单生成缺少的六宫格。只补缺图，保留已完成的图。",
                request_files=[str(p) for p in requests],
            )
    if not styles.is_file():
        return step(
            "write_styles",
            "按文稿设计四种不同的画风，在 styles.json 里为每套写 name 和 look。四套用同一组代表页。",
            path=str(styles),
        )
    current = choice == "current"
    return step(
        "prepare_previews" if current else "preview_estimate",
        "生成四套六宫格的本地任务单。"
        if current
        else "只预检请求。按用户实际计费授权和上传许可决定是否执行，不能直接付费。",
        [
            "generate",
            "preview",
            "--draft",
            draft,
            "--styles",
            styles,
            "--out",
            previews,
            "--export-plan" if current else "--dry-run",
        ],
    )


def files_for(images, key):
    matches = [
        child(images, safe_id(key) + suffix) for suffix in (".png", ".jpg", ".jpeg")
    ]
    paths = [p for p in matches if p.is_file()]
    if len(paths) > 1:
        raise ValueError(f"{key} 存在多个格式的图片，请在新目录汇集选定版本。")
    return paths[0] if paths else None


def issue_plan(draft, jobs, images, state, choice, report):
    batch = state["next_batch"]
    pilot = state.get("stage") == "pilot"
    ready = [k for k in batch if files_for(images, k)]
    if ready:
        return step(
            "inspect_pilot" if pilot else "inspect_pages",
            "按原图检查上下文、错漏、段落位置和可读性。已存在的图片不要重画。",
            check_args(draft, jobs, images, ready),
        )
    if not choice:
        return step(
            "choose_provider", "根据 welcome.options 确认用户选择的生图工具，再继续。"
        )
    host = choice == "current"
    if host:
        packets = [
            child(images, ".slidemuse-requests/" + safe_id(k) + ".json") for k in batch
        ]
        if packets and all(p.is_file() for p in packets):
            from skill_pilot import prompt_for_page

            mapping = {s["id"]: s for s in report["slides"]}
            follow = (state.get("pilot_result") or {}).get("follow_up", "")
            stamp = sha(Path(jobs) / "job.json")
            for key, path in zip(batch, packets, strict=True):
                item = get(path)
                from skill_reference_review import render_input

                job, refs = render_input(get(child(jobs, key + ".json")), state)
                prompt = prompt_for_page(
                    {**job, "items": mapping[key]["items"]}, follow
                ).strip()
                size = item.get("size")
                if size not in ("1536x864", "2048x1152", "2560x1440", "3840x2160"):
                    raise ValueError("当前工具任务的画幅无效。")
                expected_refs = [
                    {"path": str(Path(r["image"]).resolve()), "sha256": r["sha256"]}
                    for r in refs
                ]
                if (
                    item.get("id") != key
                    or item.get("job") != stamp
                    or item.get("output") != str(child(images, key + ".png"))
                    or item.get("prompt")
                    != prompt.replace(
                        "画幅 2048×1152", "画幅 " + size.replace("x", "×")
                    )
                    or item.get("references") != expected_refs
                ):
                    raise ValueError(
                        "当前工具的任务单与出图目录或稿件不匹配，请保留旧版并核对原任务。"
                    )
            return step(
                "draw_pilot" if pilot else "draw_pages",
                "用选定的当前工具按每份任务单的 prompt 和获准的 references 生成一张整页，在 output 保存原图。没有生图能力就保留任务单说明进度。",
                request_files=[str(p) for p in packets],
            )
    args = [
        "generate",
        "pages",
        "--draft",
        draft,
        "--jobs",
        jobs,
        "--out",
        images,
        "--export-plan" if host else "--dry-run",
    ]
    if host:
        return step(
            "prepare_pilot" if pilot else "prepare_pages",
            "先导出一张正文页的本地任务单。"
            if pilot
            else "只导出尚未检查的页，沿用试做页的核对结果。",
            args,
        )
    return step(
        "pilot_estimate" if pilot else "batch_estimate",
        "先核对当次的页数和参考图。这里只预检，实际生图需明确的计费及上传许可。",
        args,
    )


def prepared(report, draft, jobs, images=None):
    from skill_provider import selection

    pilot = phase(report, {"pages": {}})
    art = Path(images) if images else Path(jobs).resolve().parent / "art"
    action = issue_plan(draft, jobs, art, pilot, selection(), report)
    return {"can_deliver": False, **pilot, **action}


def latest_review(root):
    folders = [
        root / "review",
        *(p for p in root.glob("review-*") if p.name[7:].isdigit()),
    ]
    existing = [
        f
        for f in folders
        if (f / "actual.json").is_file() and (f / "review.json").is_file()
    ]
    return max(
        existing,
        key=lambda p: (p / "actual.json").stat().st_mtime_ns,
        default=root / "review",
    )


def review_step(root, draft, jobs, images, review, state, ids, deck):
    from pro_images import verify_answers
    from skill_workflow import delivery

    originals = {k: files_for(images, k) for k in ids}
    missing = [k for k, path in originals.items() if not path]
    if missing:
        return step(
            "gather_images",
            "汇集各页确认使用的原图。缺图先查上次结果，不能为补目录重复生图。",
            missing=missing,
        )
    actual = review / "actual.json"
    record = get(actual) if actual.is_file() else {}
    rows = record.get("pages") or []
    jobs_id = sha(jobs / "job.json")
    same = (
        record.get("jobs") == jobs_id
        and [r["id"] for r in rows] == ids
        and record.get("design_review", {}).get("scope") == "full"
    )
    hashes = {key: sha(path) for key, path in originals.items()}
    same = same and all(
        originals[r["id"]].name == r["file"] and hashes[r["id"]] == r["sha256"]
        for r in rows
    )
    if not same:
        blocked = []
        earlier_data = {}
        for pending in state["checks"]:
            key = pending["id"]
            source = Path(pending["latest_review"]) / "actual.json"
            if not source.is_file():
                continue
            if source not in earlier_data:
                earlier_data[source] = get(source)
            prior = earlier_data[source]
            if key not in prior.get("blocking", []) or prior.get("jobs") != jobs_id:
                continue
            if key in prior.get("design_review", {}).get("reflow_pages", []):
                # A changed neighbour can resolve a whole run. Measure the new
                # combination before reusing a cross-page decision.
                continue
            if any(
                r["id"] == key and r["sha256"] == hashes[key] for r in prior["pages"]
            ):
                blocked.append(key)
        if blocked:
            return step(
                "repair_pages",
                "其他页已经查完。保留原件，处理这些页的画幅、正文或图意，再用 --images 指向修好的图片目录。不重复识别旧图。",
                blocking=blocked,
            )
        out = fresh_folder(root, "review")
        args = ["image-check", draft, jobs, images, out, "--cache", root / "cache"]
        earlier = list(
            dict.fromkeys(
                [str(review), *(row["latest_review"] for row in state["checks"])]
            )
        )
        valid = [
            p
            for p in earlier
            if (Path(p) / "actual.json").is_file()
            and (Path(p) / "review.json").is_file()
        ]
        if valid:
            args += ["--reuse", *valid]
        return step(
            "check_all",
            "核对本轮整套原图，保留完整的旧记录。已有修订的页使用新图。",
            args,
            changed_images=[
                k
                for k in ids
                if not any(p["id"] == k and p["sha256"] == hashes[k] for p in rows)
            ],
        )
    if record.get("blocking"):
        reflow = record.get("design_review", {}).get("reflow_pages", [])
        return step(
            "repair_pages",
            (
                "连续同版需重排 " + "、".join(reflow) + "，调整图文分区并保留原文。"
                "换色、镜像或只写复核说明不能消除重复。"
                if reflow
                else ""
            )
            + "保留其余原图，处理列出的缺段、画幅或字号问题。修好的整套图用 --images 指向新目录。",
            blocking=record["blocking"],
            design_review=record.get("design_review", {}),
            sheet=str(review / "看图核对.html"),
        )
    try:
        verify_answers(record, get(review / "review.json"))
    except (ValueError, KeyError, FileNotFoundError, TypeError) as exc:
        return step(
            "review_content",
            "先按整套审查提示复核数据、重复构图与图文关系，再逐页记录实际观察。"
            + str(exc),
            design_review=record.get("design_review", {}),
            sheet=str(review / "看图核对.html"),
            answers=str(review / "review.json"),
        )
    # An old export can still be valid for the former review. Keep it and select
    # only an export bound to this exact observation and these reviewed answers.
    audit_id, answers_id = sha(actual), sha(review / "review.json")
    options = [
        deck,
        *(p / deck.name for p in root.glob("export-*") if p.name[7:].isdigit()),
    ]
    for candidate in options:
        manifest = candidate.parent / "delivery.json"
        if candidate.is_file() and manifest.is_file():
            state_file = get(manifest)
            if (
                state_file.get("audit") == audit_id
                and state_file.get("answers") == answers_id
            ):
                return delivery(draft, jobs, review, candidate)
    export = fresh_folder(root, "export")
    return step(
        "assemble_images",
        "按已核对的整页原图在任务目录生成图片版并实渲染。先执行 verify_args 核对，暂不发送图片版。",
        ["images", draft, jobs, images, review, export],
        design_review=record.get("design_review", {}),
        verify_args=[
            "workflow",
            str(draft),
            "--work",
            str(root),
            "--jobs",
            str(jobs),
            "--review",
            str(review),
            "--deck",
            str(export / "图片版.pptx"),
        ],
    )


def guide(a):
    from pro_images import check_jobs
    from skill_provider import welcome
    from skill_queue import load, queue_view
    from skill_workflow import delivery, inspect_draft

    root = Path(a.work).resolve()
    if root.exists() and not root.is_dir():
        raise ValueError("--work 指向本轮任务目录。")
    draft = a.draft or root / "draft.json"
    gallery = a.gallery or root / "styles"
    jobs = a.jobs or root / "jobs"
    review = a.review or latest_review(root)
    deck = a.deck or root / "export" / "图片版.pptx"
    intro = welcome("draw")
    context = {
        "ok": True,
        "can_deliver": False,
        "network_calls": 0,
        "work": str(root),
        "welcome": intro,
    }
    if not draft.is_file():
        if a.draft or a.deck:
            raise ValueError("未找到本轮逐页文稿。请先核对 draft.json。")
        return {
            **context,
            **step(
                "draft",
                "把本轮材料写成逐页稿，先写清读者能看到的正文、事实与图示。只授权选题时等用户确认内容。",
                path=str(draft),
            ),
        }
    if a.deck:
        return {
            **context,
            **delivery(
                draft,
                jobs if (jobs / "job.json").is_file() else None,
                review if (review / "actual.json").is_file() else None,
                deck,
            ),
        }
    if not (jobs / "job.json").is_file():
        result = inspect_draft(
            draft, gallery if (gallery / "choice.json").is_file() else None
        )
        context.update(
            pages=len(result["slides"]),
            density_review=result["density_review"],
            content_confirmed=result["content_confirmed"],
            style_confirmed=result["style_confirmed"],
        )
        current = result["step"]
        if current in ("revise_draft", "plan_visuals"):
            action = step(
                current,
                result["next"],
                ["draft", draft],
                errors=result.get("errors", []),
                missing_visual_plans=result.get("missing_visual_plans", []),
            )
        elif current == "show_content":
            args = (
                []
                if (root / "layout" / "版面规划.html").is_file()
                else ["plan", draft, fresh_folder(root, "layout")]
            )
            action = step("show_content", result["next"], args)
        elif result.get("reference_action"):
            todo = result["reference_action"]
            args = (
                [
                    "reference-map",
                    todo["reference"],
                    fresh_folder(root, "reference-pages"),
                ]
                if current == "map_reference"
                else []
            )
            action = step(current, result["next"], args, reference_action=todo)
        elif intro["ask"]:
            action = step(
                "choose_provider", "先确认用于本次生图的工具。未获许可不调用收费服务。"
            )
        elif current in ("compare_styles", "check_selection"):
            action = preview_step(root, draft, gallery, intro["choice"], result)
        elif current == "prepare":
            if jobs.exists():
                return {
                    **context,
                    **step(
                        "check_jobs_folder",
                        "任务目录已存在但没有完整清单，先保留旧内容。用 --jobs 提供未占用的新目录。",
                    ),
                }
            args = ["prepare", draft, jobs]
            if (get(draft).get("style") or {}).get("decision") == "selected":
                args += ["--gallery", gallery]
            action = step("prepare", "内容与画风已经确定，生成逐页任务。", args)
        else:
            action = step(current, result["next"])
        advice = result["density_review"].get("advice", "")
        if advice and advice not in action["next"]:
            action["next"] = advice + action["next"]
        return {**context, **action}
    report = check_jobs(draft, jobs)
    ids = [s["id"] for s in report["slides"]]
    memory = load(jobs)
    images = a.images or root / "art"
    state = queue_view(ids, memory["pages"])
    state.update(phase(report, memory))
    context.update(pages=len(ids), density_review=report["density_review"])
    context.update(
        {
            k: state[k]
            for k in (
                "stage",
                "pilot",
                "next_batch",
                "needs_attention",
                "avoid_redraw",
                "pilot_result",
                "pilot_plan",
                "reference_pages",
                "reference_pending",
            )
            if k in state
        }
    )
    if state["stage"] == "reference_review":
        action = step("reference_review", state["next"])
    elif state["next_batch"]:
        action = issue_plan(draft, jobs, images, state, intro["choice"], report)
    else:
        action = review_step(root, draft, jobs, images, review, state, ids, deck)
    return {**context, **action}


LOCAL = {
    "prepare": ("prepare",),
    "prepare_previews": ("generate", "preview"),
    "prepare_pilot": ("generate", "pages"),
    "prepare_pages": ("generate", "pages"),
    "inspect_pilot": ("image-check",),
    "inspect_pages": ("image-check",),
    "check_all": ("image-check",),
}


def advance(a):
    """Only call known, local parts of the skill. Never run command text from a file."""
    from pro_cli import dispatch, parser

    root = Path(a.work).resolve()
    trace = []
    current = guide(a)
    # At most one OCR round per call. The next stop is a real human or tool action.
    seen = set()
    for _ in range(4):
        command = LOCAL.get(current["step"])
        if not command or command in seen:
            break
        args = current.get("next_args", [])
        if tuple(args[: len(command)]) != command:
            raise ValueError("下一步与当前新稿状态不一致。")
        item = parser().parse_args(args)
        if item.cmd == "generate" and (
            not getattr(item, "export_plan", False) or item.confirm_paid
        ):
            raise ValueError("本地推进不能发起任何计费生图。")
        written = [item.out]
        if item.cmd == "image-check":
            written.extend([item.jobs, item.cache])
        if item.cmd == "generate" and item.action == "pages":
            written.append(item.jobs)
        if any(p is not None and not p.resolve().is_relative_to(root) for p in written):
            raise ValueError(
                "自动推进只在本轮目录内保存结果。保留源文件，异地输出请使用明确的单步命令。"
            )
        seen.add(command)
        result = dispatch(item)
        note = {"step": current["step"], "command": item.cmd}
        if item.cmd == "image-check":
            note.update(
                checked=result["checked"],
                blocking=result["blocking"],
                review=result["folder"],
            )
        if item.cmd == "generate":
            note["local_requests"] = len(result.get("request_files", []))
        trace.append(note)
        current = guide(a)
        if current.get("can_deliver") or result.get("ok") is False:
            break
    return {**current, "completed_local": trace, "network_calls": 0, "image_calls": 0}
