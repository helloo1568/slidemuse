"""Transfer only confirmed wording and page notes across the image-to-editable handoff."""

from __future__ import annotations

import itertools
from pathlib import Path

from pro_common import child, digest, get, sha, write


def signature(rows):
    return [[r["id"], r["text"], r["ocr_box_px"]] for r in rows]


def page_key(task):
    from pro_content import visible_rows

    return digest([task.get("id"), task.get("image_sha256"), visible_rows(task)])


def capture(folder, review):
    """Called only on the checked image export, before the task receipt is sealed."""
    folder = Path(folder)
    actual = get(review / "actual.json")
    answers = get(review / "review.json")
    spec = get(folder / "image-deck.pages.json")
    if answers.get("observation_id") != digest(actual):
        raise ValueError("核对记录已变化，暂停向可编辑版传递文字")
    rows = {}
    for task, observation, answer in zip(
        spec["slides"], actual["pages"], answers["pages"], strict=True
    ):
        key = task["id"]
        if (
            observation["id"] != key
            or answer["id"] != key
            or answer.get("checked_words") is not True
            or sha(child(folder, task["image_file"])) != task["image_sha256"]
        ):
            raise ValueError("确认页、原图或逐页内容不对应")
        rows[key] = {
            "key": page_key(task),
            "source": signature(observation["observed"]),
            "review": {
                k: answer.get(k)
                for k in ("discrepancies", "title_observed", "corrections")
            },
        }
    target = folder / "editable-review.json"
    write(target, {"pages": rows})
    return sha(target)


def load(spec_path, review, previous):
    batch = {}
    history = {}
    if spec_path:
        directory = Path(spec_path).resolve().parent
        stamp = directory / "delivery.json"
        state = get(stamp) if stamp.is_file() else {}
        portable = directory / "editable-review.json"
        if (
            state.get("editable_review")
            and state.get("pages") == sha(spec_path)
            and portable.is_file()
            and sha(portable) == state["editable_review"]
        ):
            batch = get(portable)["pages"]
        else:
            # Legacy deliveries did not store the transfer file. Require all
            # three hashes in their original receipt before using the review.
            folder = Path(review) if review else directory.parent / "review"
            actual = folder / "actual.json"
            answers = folder / "review.json"
            if (
                state.get("pages") == sha(spec_path)
                and actual.is_file()
                and answers.is_file()
                and state.get("audit") == sha(actual)
                and state.get("answers") == sha(answers)
            ):
                book = get(actual)
                checks = get(answers)
                if checks.get("observation_id") == digest(book):
                    for task, row, reply in zip(
                        get(spec_path)["slides"],
                        book["pages"],
                        checks["pages"],
                        strict=True,
                    ):
                        if (
                            task["id"] == row["id"] == reply["id"]
                            and reply.get("checked_words") is True
                        ):
                            batch[task["id"]] = {
                                "key": page_key(task),
                                "source": signature(row["observed"]),
                                "review": reply,
                            }
    if previous:
        previous = Path(previous).resolve()
        old = get(previous / "inventory.json")
        edits = get(previous / "decisions.json")
        if edits.get("inventory_id") != digest(old):
            raise ValueError("上次校字清单与识字记录不同，请使用对应的扫描目录")
        for page in old["pages"]:
            change = edits["pages"][page["id"]]
            if (
                str(change.get("checked") or "").strip()
                and sha(child(previous, page["source"])) == page["sha256"]
            ):
                history[page["id"]] = (page, change)
    return batch, history


def suggestions(page, review):
    """Prose is evidence for a person to read, never a machine authorization to rewrite."""
    from difflib import SequenceMatcher

    from pro_common import norm
    from skill_edit import bounds

    lines = page["lines"]
    result = []
    note = review.get("discrepancies") or ""
    title = review.get("title_observed") or ""
    approved = page.get("approved", [])
    # The same phrase may end one paragraph and reappear mid-sentence later on.
    # A full match including punctuation anywhere in the approved text already resolves the line.
    matched = {
        r["id"]
        for r in lines
        if any(
            " ".join(r["text"].split()) in " ".join(i["text"].split()) for i in approved
        )
    }
    for item in approved:
        text = item["text"]
        if not text or any(row["text"] == text for row in lines):
            continue
        if item.get("role") == "title" and (title or not review):
            for i, first in enumerate(lines):
                for count in (2, 3, 4):
                    group = lines[i : i + count]
                    if len(group) != count or norm(
                        "".join(r["text"] for r in group)
                    ) != norm(text):
                        continue
                    areas = [r["ocr_box_px"] for r in group]
                    if all(
                        abs(a[1] - b[1]) < 0.5 * min(a[3], b[3]) and a[0] < b[0]
                        for a, b in itertools.pairwise(areas)
                    ):
                        result.append(
                            {
                                "lines": [r["id"] for r in group],
                                "box": bounds(areas),
                                "observed": [r["text"] for r in group],
                                "consider": text,
                                "reason": title
                                or "同一行章名被分成多段，请按原图核对空格和边界。",
                            }
                        )
                        break
        if review and not note:
            continue
        # Identify the exact source line and a nearby approved phrase. Avoid
        # changing punctuation, moving a frame or dropping artwork automatically.
        for r in lines:
            old = r["text"]
            if len(old) < 3 or r["id"] in matched or not old.strip():
                continue
            hit = SequenceMatcher(None, old, text, autojunk=False).find_longest_match()
            if hit.size < max(3, len(old) * 0.38):
                continue
            # Permit a gap at either end of the matched span (e.g. "HappyNew").
            # Never truncate the first letter of the next word or drop closing quotes.
            start = max(0, hit.b - hit.a)
            last = start + len(old)

            def boundary(i, text=text):
                return (
                    i in (0, len(text))
                    or text[i - 1].isspace()
                    or text[i].isspace()
                    or (not text[i - 1].isascii() and not text[i].isascii())
                )

            choices = [
                text[j:k]
                for j in range(max(0, start - 4), min(hit.b + 1, start + 5))
                for k in range(
                    max(hit.b + hit.size, last - 5), min(len(text), last + 5) + 1
                )
                if boundary(j) and boundary(k) and text[j:k].strip() == text[j:k]
            ]
            if not choices:
                continue
            best = max(
                choices,
                key=lambda t: SequenceMatcher(None, old, t, autojunk=False).ratio(),
            )
            score = SequenceMatcher(None, old, best, autojunk=False).ratio()
            if not review and (
                score < 0.83
                or abs(len(best) - len(old)) > 3
                or norm(old) != norm(best)
                and hit.size < len(old) - 5
            ):
                continue
            if score >= 0.78 and best != old:
                result.append(
                    {
                        "lines": [r["id"]],
                        "box": r["ocr_box_px"],
                        "observed": [old],
                        "consider": best,
                        "reason": "识字结果与确认稿有差异，请放大原图核对文字和装饰线。",
                    }
                )
    return result


def explicit(page, entries, change):
    from pro_common import box
    from skill_edit import bounds

    lines = {r["id"]: r for r in page["lines"]}
    used = set()
    if not isinstance(entries, list):
        raise ValueError("已确认校字请逐条填写 lines 与 text")  # noqa: TRY004 - invalid JSON field, reported as a validation error
    for item in entries:
        if not isinstance(item, dict) or set(item) - {"lines", "text", "ocr_box_px"}:
            raise ValueError("校字仅接受 lines、text 和可选的原图位置 ocr_box_px")
        ids = item.get("lines")
        if (
            not isinstance(ids, list)
            or not ids
            or not all(isinstance(k, str) and k in lines for k in ids)
            or len(set(ids)) != len(ids)
            or used.intersection(ids)
            or not isinstance(item.get("text"), str)
            or not item["text"].strip()
            or any(c in item["text"] for c in "\r\n\v")
        ):
            raise ValueError("校字内容、行号有误或同一行被重复使用")
        used.update(ids)
        original = [lines[k]["ocr_box_px"] for k in ids]
        merged = bounds(original)
        if len(ids) > 1 and any(
            abs(a[1] - b[1]) > 0.5 * min(a[3], b[3])
            or a[0] >= b[0]
            or b[0] - a[0] - a[2] > 2 * max(a[3], b[3])
            for a, b in itertools.pairwise(original)
        ):
            raise ValueError(
                "仅能合并同一行相邻的识字片段，段落请另在 use_paragraphs 核对"
            )
        area = list(box(item.get("ocr_box_px", merged), page["size"]))
        from skill_regions import overlap

        if any(overlap(area, b) < 0.5 for b in original):
            raise ValueError("校字位置与原版不符")
        change["correct"][ids[0]] = {"text": item["text"], "ocr_box_px": area}
        for name in ids[1:]:
            change["ignore"][name] = "已按同一原图的确认记录并入 " + ids[0]


def apply(page, task, change, memory):
    batch, history = memory
    previous = history.get(page["id"])
    plan = page["object_plan"]
    card = batch.get(task.get("id")) if task else None
    info = {"carried": [], "merged": [], "suggestions": []}
    if (
        card
        and card["key"] == page_key(task)
        and signature(page["lines"]) == card["source"]
    ):
        review = card["review"]
        notes = review.get("discrepancies")
        if notes:
            info["review_note"] = notes
        info["suggestions"] = suggestions(page, review)
        explicit(page, review.get("corrections") or [], change)
    if previous:
        old, edits = previous
        if (
            old["sha256"] == page["sha256"]
            and old["size"] == page["size"]
            and old.get("approved") == page.get("approved")
            and signature(old["lines"]) == signature(page["lines"])
        ):
            # Transfer only confirmed text/boxes and their own merged fragments.
            # Page acceptance, masks, deleted content and style remain independent.
            for k, v in edits.get("correct", {}).items():
                if k in change["correct"] or k in change["ignore"]:
                    continue
                value = (
                    {"text": v}
                    if isinstance(v, str)
                    else {f: v[f] for f in ("text", "ocr_box_px") if f in v}
                )
                if value.get("text"):
                    change["correct"][k] = value
            from pro_common import norm
            from skill_regions import overlap

            for k, reason in edits.get("ignore", {}).items():
                if k in change["correct"] or k in change["ignore"]:
                    continue
                row = next((r for r in page["lines"] if r["id"] == k), None)
                if row and any(
                    isinstance(c, dict)
                    and "ocr_box_px" in c
                    and norm(row["text"]) in norm(c["text"])
                    and overlap(c["ocr_box_px"], row["ocr_box_px"]) > 0.55
                    for c in change["correct"].values()
                ):
                    change["ignore"][k] = reason
    info.update(carried=list(change["correct"]), merged=list(change["ignore"]))
    if info["carried"] or info["merged"]:
        used = set(info["carried"] + info["merged"])
        info["suggestions"] = [
            s for s in info["suggestions"] if not used.intersection(s["lines"])
        ]
        from skill_edit import paragraph_options

        plan["paragraphs"] = paragraph_options(page, change["correct"])
    if any(info.values()):
        plan["review_handoff"] = info
