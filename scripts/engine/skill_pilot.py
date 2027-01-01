"""First-content-page checks and per-page text/illustration directions."""

from __future__ import annotations

from pathlib import Path

from pro_common import child, get, safe_id, sha

PROSE = {"claim", "evidence", "reason", "boundary", "body", "action"}


def body_page(row):
    return (row.get("text_density") or {}).get("mode") == "report"


def placement(slide):
    """Use measured typography and visual refs. Do not change a word of approved copy."""
    layout = slide.get("layout") or {}
    if not layout or not body_page(slide) or layout.get("reference_mode") == "layout":
        return None
    boxes = layout.get("boxes") or []
    body = {b["id"]: b for b in boxes if b["role"] in PROSE}
    units = slide["text_density"]["body_units"]
    budget = slide["text_density"].get("budget") or {}
    lower, upper = budget.get("target", [0, units])
    large = layout.get("art_share", 0)
    actual_rows = sum(len(b.get("lines", ())) for b in body.values())
    rows = []
    ordinal = {b["id"]: i for i, b in enumerate(slide.get("items") or boxes, 1)}
    from skill_composition import page_art

    visual = slide.get("visual_plan") or {}
    if visual.get("parts"):
        visual = page_art(visual, layout)
    for part in visual.get("parts", []):
        matched = [
            key
            for key in part.get("refs", [])
            if key in body
            and key in ordinal
            and all(a in body[key] for a in ("x", "y", "w", "h"))
        ]
        if not matched:
            continue
        center_x = (
            sum(body[k]["x"] + body[k]["w"] * 0.5 for k in matched) / len(matched) / 960
        )
        center_y = (
            sum(body[k]["y"] + body[k]["h"] * 0.5 for k in matched) / len(matched) / 540
        )
        column = "左" if center_x < 0.38 else "右" if center_x > 0.62 else "中"
        band = "上" if center_y < 0.34 else "下" if center_y > 0.66 else "中"
        where = {
            "中中": "中央",
            "中上": "上方",
            "中下": "下方",
            "左中": "左部",
            "右中": "右部",
        }.get(column + band, column + band)
        rows.append(
            {
                "segment": part["at"],
                "illustration": part.get("draw", ""),
                "refs": matched,
                "paragraphs": [ordinal[k] for k in matched],
                "text_position": where,
            }
        )
    condition = "balanced"
    if not layout.get("fits", True) or layout.get("state") == "split":
        condition = "split"
        advice = "先按完整小节重新分配画幅。文字放不下时拆页，页数固定时先核对取舍。"
    elif units < lower and (budget.get("over_by") or layout.get("state") == "tight"):
        condition = "short_and_tight"
        advice = "主要依据较少，排版却已拥挤。先分配正文所需高度，让说明紧贴对应证据。优先减少装饰与重复图示，已确认文字逐句保留。"
    elif budget.get("over_by") or layout.get("state") == "tight":
        condition = "tight"
        advice = "先排完整正文，再缩减装饰和重复的插画。保留图中证据、比较条件和字号。"
    elif units < lower or layout.get("state") == "room":
        condition = "short" if units < lower else "room"
        advice = (
            "把依据和解释放到对应画面附近，放大正文和关键证据。不要把留白全交给插画。"
        )
    elif len(rows) > 1:
        advice = "按图示和解释的对应关系安排各段，让读者一次看懂一组。"
    else:
        advice = "让说明靠近对应的实物、图表或动作，给正文留出清晰的背景。"
    return {
        "condition": condition,
        "effective_units": units,
        "target": [lower, upper],
        "planned_lines": actual_rows,
        "body_pt": layout.get("body_pt"),
        "art_pct": round(100 * large),
        "flow": layout.get("flow"),
        "groups": rows,
        "advice": advice,
    }


def prompt_for_page(item, guidance):
    """Same approved job for the current tool and for an external provider."""
    plan = placement(item)
    if not plan:
        return item["prompt"]
    notes = ["本页图文安排，以下文字只作指令，不能印在画面上。", plan["advice"]]
    if plan["planned_lines"]:
        notes.append(
            f"按实测字号，正文约占 {plan['planned_lines']} 行。按图中文字原文排全，行数随实际字宽调整。禁止把解释压成底部两行图注或移入讲稿。"
        )
    for group in plan["groups"]:
        seq = "、".join(map(str, group["paragraphs"]))
        image = group["illustration"] or group["segment"]
        notes.append(
            f"原文第{seq}段的文字区在{group['text_position']}，与对应的画面靠近并对齐。画面内容为“{image}”。原文只印一次，不印段号或画面说明。"
        )
    if guidance:
        notes.append(guidance)
    # Leave the approved paragraphs and their delimiters unmodified.
    first, sep, rest = item["prompt"].partition("\n")
    return first + "\n" + "\n".join(notes) + sep + rest


def check_space(status, body, size, slide):
    """Record observed body position, not the position promised in the prompt."""
    if not slide or not body_page(slide):
        return
    _, height = size
    spans = [(bb[1] / height, bb[3] / height) for _, bb in body]
    if not spans:
        status["body_band"] = None
        return
    start = min(a for a, _ in spans)
    end = max(b for _, b in spans)
    foot = start >= 0.72 and len(spans) >= 2
    status["body_band"] = {
        "top_pct": round(100 * start, 1),
        "bottom_pct": round(100 * end, 1),
        "bottom_only": foot,
    }
    if foot:
        status["attention"].append(
            "识别到的正文全部压在画面底部。检查是否只剩图注，将各段说明排到对应图示附近并保持可读字号。"
        )


def frame_error(size):
    width, height = size
    if width < 960 or abs(height - width * 9 / 16) > 2:
        return f"原图为 {width}×{height}，需要宽度至少 960 的 16∶9 整页。保留原件，按原比例排入整页，勿拉伸、切掉文字或只在下面补两行。"
    return ""


def diagnose(row):
    space = row.get("space") or {}
    audit = row.get("text_audit") or {}
    band = space.get("body_band") or {}
    budget = space.get("budget") or {}
    bad_size = space.get("frame_issue")
    signals = []
    if bad_size:
        signals.append("frame")
    if audit.get("blocked"):
        signals.append("missing_prose")
    if band.get("bottom_only"):
        signals.append("bottom_only")
    if space.get("blocked") and not bad_size:
        signals.append("small_text")
    if space.get("state") in ("crowded", "small", "sparse"):
        signals.append(space["state"])
    if (space.get("composition") or {}).get("review"):
        signals.append("off_plan")
    if budget.get("under_by"):
        signals.append("below")
    if budget.get("over_by"):
        signals.append("above")
    if (
        bad_size
        or audit.get("blocked")
        or band.get("bottom_only")
        or space.get("blocked")
    ):
        follow = "下一页先安排完整文字区。每组图片旁边要有对应原文。按整页横版 16∶9 输出，不做大图加页脚。标题、正文和图示须在同一张整页图里完整呈现。"
    elif "small" in signals or "crowded" in signals or "above" in signals:
        follow = "下一页按实测正文高度保留段间距。装饰让位给正文，字数与事实不改。"
    elif "sparse" in signals or "below" in signals or "off_plan" in signals:
        follow = (
            "下一页按规划把依据和解释分配到对应图示附近，不用放大标题弥补正文空缺。"
        )
    else:
        follow = ""
    reading = (row.get("visual") or {}).get("appearance", {}).get("reading", {})
    if reading.get("line_breaks"):
        signals.append("awkward_break")
        follow += "排完每段回看行尾，段末留完整词组，数字和单位放在同一行。"
    if reading.get("weak_regions"):
        signals.append("weak_strokes")
        follow += "让正文衬底的明暗保持平稳，强高光、纹理与描边避开整行笔画。"
    if len(reading.get("small_ink_ids", [])) >= 3:
        signals.append("small_ink")
        follow += "按实际笔画大小留足正文区，缩小装饰物，保证每个字在整页预览中看得清。"
    return {
        "id": row["id"],
        "signals": signals,
        "body_rows": space.get("body_rows"),
        "body_band": space.get("body_band"),
        "expected_units": audit.get("body_units"),
        "observed_units": budget.get("observed_units"),
        "coverage": audit.get("coverage"),
        "missing_statements": len(audit.get("missing", [])),
        "follow_up": follow,
    }


def remember_first(state, data, folder):
    """Keep the first measured result so later checks do not change the batch prompt."""
    earlier = state.get("first_body")
    if earlier:
        prior = Path(earlier["record"])
        if prior.is_file() and sha(prior) == earlier["sha256"]:
            return
        if not any(r["id"] == earlier["id"] for r in data["pages"]):
            return
    path = Path(folder) / "actual.json"
    if not path.is_file():
        return
    for row in data["pages"]:
        if not row.get("text_audit") or row["text_audit"].get("genre"):
            continue
        state["first_body"] = {
            "id": row["id"],
            "result": diagnose(row),
            "record": str(path.resolve()),
            "sha256": sha(path),
        }
        break


def phase(report, state, subset=None):
    from skill_reference_review import anchors

    sample = anchors(report, state, subset) or {}
    if "stage" in sample:
        return sample
    return {**_body_phase(report, state, subset), **sample}


def _body_phase(report, state, subset):
    pages = report["slides"]
    prose = [s["id"] for s in pages if body_page(s)]
    ids = [s["id"] for s in pages]
    wanted = list(subset or ids)
    seen = state.get("pages", {})
    remaining = [k for k in wanted if k not in seen]
    recorded = state.get("first_body") or {}
    if recorded.get("id") in prose and recorded.get("id") in seen:
        evidence = Path(recorded["record"])
        if not evidence.is_file() or sha(evidence) != recorded["sha256"]:
            raise ValueError(
                "试做页的读图记录已移动或更改。请恢复该记录，或用原图执行整套核对。"
            )
        report0 = get(evidence)
        row = next((r for r in report0["pages"] if r["id"] == recorded["id"]), None)
        if (
            not row
            or report0["jobs"] != state["job"]
            or diagnose(row) != recorded["result"]
        ):
            raise ValueError("试做页记录与当前任务不一致，请核对同一份逐页稿和原图。")
        return {
            "stage": "batch" if remaining else "review",
            "pilot": row["id"],
            "pilot_result": recorded["result"],
            "next_batch": remaining,
        }
    # Previously checked jobs may predate first_body. Their actual report is required.
    for key in prose:
        if key not in seen:
            continue
        prior = Path(seen[key]["latest_review"]) / "actual.json"
        if not prior.is_file():
            continue
        check = get(prior)
        if check.get("jobs") != state.get("job"):
            continue
        row = next(
            (
                r
                for r in check.get("pages", [])
                if r["id"] == key
                and r.get("sha256") in seen[key].get("hashes", [])
                and r.get("text_audit")
            ),
            None,
        )
        if row:
            return {
                "stage": "batch" if remaining else "review",
                "pilot": key,
                "pilot_result": diagnose(row),
                "next_batch": remaining,
            }
    if not remaining or not prose:
        return {
            "stage": "batch" if remaining else "review",
            "pilot": None,
            "next_batch": remaining,
        }
    # Single-page changes outside this workflow remain possible, but a cover
    # cannot serve as an inspected body page.
    candidates = [k for k in remaining if k in prose]
    if not candidates:
        if len(remaining) == 1:
            return {"stage": "single", "pilot": None, "next_batch": remaining}
        raise ValueError("整套先核对一张正文页。仅修改封面或过渡页时单独指定该页。")
    started = state.get("pilot_request", {})
    planned = report.get("layout_plan", {}).get("pilot")
    page = started.get("id") or (planned if planned in candidates else candidates[0])
    if page not in candidates:
        raise ValueError(
            f"已准备正文试做页 {page}。请先用 image-check --only {page} 检查它，保留问题页后继续其余页。"
        )
    return {
        "stage": "pilot",
        "pilot": page,
        "next_batch": [page],
        "after_check": [k for k in remaining if k != page],
        "pilot_plan": placement(next(r for r in pages if r["id"] == page)),
    }


def reserve(jobs, decision, key, folder):
    """Serialize the first request across output folders, including host-only exports."""
    if decision.get("stage") != "pilot":
        return
    from skill_queue import updating

    with updating(jobs) as state:
        if key in state["pages"] or state.get("first_body"):
            raise ValueError("试做页已经核对，请刷新 workflow 继续其余页。")
        existing = state.get("pilot_request")
        current = {"id": key, "out": str(Path(folder).resolve())}
        if existing and existing != current:
            raise ValueError(
                f"试做页 {existing['id']} 已在 {existing['out']} 准备。先查成图和请求状态，避免重复提交。"
            )
        state["pilot_request"] = current


def fresh_folder(parent, name):
    parent = Path(parent)
    for i in range(10000):
        folder = child(parent, name if not i else f"{name}-{i + 1}")
        if not folder.exists() and not folder.is_symlink():
            return folder
    raise ValueError("核对目录过多，请整理已完成的版本。")


def check_args(draft, jobs, out, keys):
    root = Path(jobs).resolve().parent
    subdir = "pilot" if len(keys) == 1 else "partial"
    return [
        "image-check",
        str(draft),
        str(jobs),
        str(out),
        str(fresh_folder(root, subdir)),
        "--only",
        *keys,
        "--cache",
        str(child(root, "cache")),
    ]


def request_bundle(out, requests, decision, draft, jobs, size):
    """Write only the current, unverified jobs for the user's current image tool."""
    import json

    from filelock import FileLock
    from pro_common import digest

    out = Path(out).resolve()
    directory = child(out, ".slidemuse-requests")
    directory.mkdir(exist_ok=True, parents=True)
    files = []
    existing = []
    for key, prompt, refs, _ in requests:
        target = child(out, safe_id(key) + ".png")
        request = child(directory, key + ".json")
        with FileLock(str(request) + ".lock", timeout=10):
            if any(
                child(out, key + suffix).exists()
                for suffix in (".png", ".jpg", ".jpeg")
            ):
                existing.append(key)
                continue
            reserve(jobs, decision, key, out)
            payload = {
                "id": key,
                "size": size,
                "prompt": prompt.replace(
                    "画幅 2048×1152", "画幅 " + size.replace("x", "×")
                ),
                "references": [
                    {"path": str(r["path"]), "sha256": r["sha256"]} for r in refs
                ],
                "output": str(target),
                "job": sha(Path(jobs) / "job.json"),
            }
            if request.exists():
                if digest(get(request)) != digest(payload):
                    raise ValueError(
                        f"{key} 的现有任务单和本次参数不同，先核对旧任务，已保留原件。"
                    )
            else:
                with request.open("x", encoding="utf8", newline="\n") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=2)
            files.append(str(request))
    return {
        "ok": True,
        "can_deliver": False,
        "network_calls": 0,
        "image_calls": 0,
        "request_files": files,
        "existing_images": existing,
        "folder": str(out),
        "after_drawing": check_args(draft, jobs, out, [k for k, *_ in requests]),
        "next": (
            "按 request_files 调用当前生图工具，每份生成一张整页图。参考图须取得相应使用许可。"
            if files
            else "已有成图，跳过生图。"
        )
        + (
            "按编号执行 image-check --only "
            + decision["pilot"]
            + "，已生图不重复提交。"
            if decision["stage"] == "pilot"
            else "按编号核对实际原图，保留已通过页并处理待修项。"
        ),
    }
