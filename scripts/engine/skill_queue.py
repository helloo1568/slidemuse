"""Durable page-level progress. An OCR warning alone never asks for another generation."""

from __future__ import annotations

import re
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock
from pro_common import child, get, norm, safe_id, sha

GUIDE = (
    "先处理 continue_with 中未检查的页。已查过的页面不要重复生图。"
    "核实 spot_checks 所指的原图一次。识别误读记入 discrepancies，真实的单个正文错字可用 fix-word 局部校正一次。"
    "仍不清楚、漏段或有小字，保留原图并登记待修，在整页图副本上修复，重新核对整页。"
    "最终仍须逐页核对文字、数据与图意，待修页不能当作已通过。"
)


def text_positions(raw):
    letters, positions = [], []
    for i, c in enumerate(raw):
        for token in norm(c):
            letters.append(token)
            positions.append(i)
    return "".join(letters), positions


def pinpoint(page):
    """Narrow only an unambiguous one-character difference. Do not change the audit."""
    clues = []
    for line in page["observed"]:
        raw = line["text"]
        text, map_to_raw = text_positions(raw)
        if not 7 <= len(text) <= 128:
            continue
        hits = set()
        for original in page["difference"]["missing"]:
            target = norm(original)
            if text in target:
                hits.clear()
                break
            # A rough item can include several lines or interrupted columns.
            # For a single substitution at least one half of this line is exact.
            k = len(text) // 2
            for offset, part in ((0, text[:k]), (k, text[k:])):
                left = target.find(part)
                while left >= 0:
                    start = left - offset
                    if 0 <= start <= len(target) - len(text):
                        other = target[start : start + len(text)]
                        delta = [
                            pos
                            for pos, (one, two) in enumerate(
                                zip(text, other, strict=True)
                            )
                            if one != two
                        ]
                        if len(delta) == 1:
                            j = delta[0]
                            hits.add((map_to_raw[j], other[j]))
                    left = target.find(part, left + 1)
        if len(hits) != 1:
            continue
        i, correct = hits.pop()
        seen = raw[i]
        if (
            not seen.isalnum()
            or not correct.isalnum()
            or unicodedata.normalize("NFKC", seen).casefold() == correct
        ):
            continue
        han = bool(re.fullmatch(r"[\u3400-\u9fff]{2}", seen + correct))
        clues.append(
            {
                "line": line["id"],
                "box": line["ocr_box_px"],
                "index": i + 1,
                "length": len(raw),
                "observed": seen,
                "approved": correct,
                "context": raw[max(0, i - 6) : i + 7],
                "type": "han" if han else "value",
                "needs_visual_check": True,
            }
        )
    return clues


def review_summary(row):
    """Show small mismatches separately. Keep the full original audit for final checks."""
    from pro_images import fragments

    diff = dict(row["difference"])
    issues = pinpoint(row)
    if issues:
        diff["spot_checks"] = issues
        lookup = {issue["line"]: issue for issue in issues}
        hypothetical = []
        for line in row["observed"]:
            text = line["text"]
            issue = lookup.get(line["id"])
            if issue:
                i = issue["index"] - 1
                text = text[:i] + issue["approved"] + text[i + 1 :]
            hypothetical.append(text)
        diff["missing"] = [s for s in diff["missing"] if not fragments(s, hypothetical)]
    return {"id": row["id"], **diff}


def progress_file(jobs):
    return child(Path(jobs), ".slidemuse-ppt-queue/pages.json")


def load(jobs):
    path = progress_file(jobs)
    current = sha(Path(jobs) / "job.json")
    if not path.is_file():
        return {"job": current, "pages": {}}
    data = get(path)
    if data.get("job") != current or not isinstance(data.get("pages"), dict):
        raise ValueError("此处的页进度与本版任务不一致。请核对原任务目录。")
    # Old task directories may refer to a retired repair command.
    for page in data["pages"].values():
        if page.get("action") not in {
            "review_once",
            "review_without_redraw",
            "check_artwork",
            "check_character",
            "repair_page_image",
            "check_local_copy",
            "reflow_layout",
        }:
            page["action"] = "repair_page_image"
    return data


@contextmanager
def updating(jobs):
    from skill_image import journal

    path = progress_file(jobs)
    path.parent.mkdir(exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=10):
        data = load(jobs)
        yield data
        journal(path, data)


def queue_view(keys, pages):
    inspected = [k for k in keys if k in pages]
    todo = [k for k in keys if k not in pages]
    return {
        "continue_with": todo,
        "already_checked": inspected,
        "needs_attention": [k for k in inspected if pages[k]["attention"]],
        "avoid_redraw": [k for k in inspected if pages[k]["stop_redraw"]],
        "checks": [
            {
                "id": k,
                **{
                    name: pages[k][name]
                    for name in (
                        "checks",
                        "versions",
                        "action",
                        "spot_checks",
                        "latest_review",
                        "last_image",
                    )
                },
            }
            for k in inspected
        ],
        "next": GUIDE
        if todo
        else "所有页均有检查记录。合并各页选定版本，核实待修项，使用 --reuse 做整套复核和最终验收。",
    }


def queue(draft, jobs):
    from pro_images import check_jobs
    from skill_pilot import phase

    report = check_jobs(draft, jobs)
    data = load(jobs)
    result = queue_view([s["id"] for s in report["slides"]], data["pages"])
    result.update(phase(report, data))
    if result["stage"].startswith("reference_"):
        result["continue_with"] = result["next_batch"]
    if result["stage"] == "pilot":
        result["next"] = (
            f"先做正文页 {result['pilot']}。只查一次实图，记录漏段和文字位置，再取其余页。"
        )
    return {"can_deliver": False, **result}


def note_page(row, old, folder, images, blocked):
    result = dict(old)
    versions = list(dict.fromkeys([*old.get("hashes", []), row["sha256"]]))
    # A whole-deck comparison can revisit the pilot or a previously accepted page.
    # Only a newly inspected bitmap consumes another correction attempt.
    attempts = old.get("checks", 0) + int(row["sha256"] not in old.get("hashes", []))
    diff = row["difference"]
    clues = pinpoint(row)
    attention = bool(
        blocked
        or any(diff.values())
        or row["visual"]["attention"]
        or row["space"]["attention"]
    )
    text_problem = bool(
        clues
        or (row.get("text_audit") or {}).get("blocked")
        or row["space"]["blocked"]
        or (row["space"].get("body_band") or {}).get("bottom_only")
    )
    stop = bool(
        attempts >= 2 or old.get("local_attempt") or old.get("repaint") or text_problem
    )
    if not attention:
        action = "review_once"
    elif attempts >= 2 or old.get("local_attempt"):
        action = (
            "repair_page_image"
            if text_problem or diff["missing"]
            else "review_without_redraw"
        )
    elif blocked:
        action = "repair_page_image" if text_problem else "check_artwork"
    elif clues:
        action = "check_character"
    else:
        action = "review_once"
    result.update(
        hashes=versions,
        checks=attempts,
        versions=len(versions),
        last_image=str(Path(images).resolve() / row["file"]),
        latest_review=str(Path(folder).resolve()),
        attention=attention,
        action=action,
        stop_redraw=stop,
        spot_checks=clues,
    )
    return result


def record_checks(jobs, data, folder, images, keys, report=None):
    from skill_pilot import phase, remember_first

    with updating(jobs) as state:
        if state["job"] != data["jobs"]:
            raise ValueError("检查时任务已经变化，请先核对任务。")
        items = state["pages"]
        for row in data["pages"]:
            key = row["id"]
            items[key] = note_page(
                row, items.get(key, {}), folder, images, key in data["blocking"]
            )
            if row.get("reference_check"):
                items[key]["reference_record"] = sha(Path(folder) / "actual.json")
            if key in data.get("design_review", {}).get("reflow_pages", []):
                items[key].update(action="reflow_layout", stop_redraw=True)
        view = queue_view(keys, items)
        if report:
            remember_first(state, data, folder)
            view.update(phase(report, state))
            if view["stage"].startswith("reference_"):
                view["continue_with"] = view["next_batch"]
            follow = (view.get("pilot_result") or {}).get("follow_up")
            if follow and view["continue_with"]:
                view["next"] = follow + view["next"]
        current = {p["id"] for p in data["pages"]}
        view["checks"] = [r for r in view["checks"] if r["id"] in current]
    return view


def allow_requests(a, jobs):
    stored = load(a.jobs)["pages"]
    if getattr(a, "redraw_reviewed", False):
        if not a.only or len(a.only) != 1 or a.only[0] not in stored:
            raise ValueError("整页修图只能明确指定一张已检查且图意错误的页。")
        key = a.only[0]
        record = stored[key]
        if record.get("stop_redraw") or record.get("repaint"):
            raise ValueError(
                "此页已停止整页重画。先推进其余页，在整页图副本上修复正文并核对。"
            )
        return jobs, []
    held = [k for k, *_ in jobs if k in stored]
    return [job for job in jobs if job[0] not in stored], held


def reserve_repaint(a, key):
    """Reserve just one explicit illustration correction across output directories."""
    if not getattr(a, "redraw_reviewed", False):
        return
    with updating(a.jobs) as state:
        current = state["pages"][safe_id(key)]
        if current.get("stop_redraw") or current.get("repaint"):
            raise ValueError("这张图已有整页修订记录。先查上次结果，不再重复提交。")
        current.update(repaint=True, stop_redraw=True)
