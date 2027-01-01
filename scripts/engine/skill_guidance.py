"""Load the instructions for the current task from editable Markdown files."""

import re
from pathlib import Path

GUIDES = Path(__file__).resolve().parents[2] / "references" / "local"
TOPICS = (
    "composition",
    "deliver",
    "detail",
    "edit",
    "example",
    "inspect",
    "objects",
    "paint",
    "preview",
    "provider",
    "read",
    "resume",
    "retry",
    "scan",
    "select",
    "visual",
    "write",
)
PHASES = {
    "write": "draft revise_draft show_content",
    "visual": "plan_visuals map_reference ask_reference_people check_reference_photo",
    "provider": "choose_provider configure_fyai",
    "preview": "compare_styles write_styles prepare_previews preview_estimate draw_previews",
    "select": "name_styles assemble_gallery display_styles wait_selection check_selection record_style",
    "paint": "prepare prepare_pilot prepare_pages draw_pilot draw_pages pilot_estimate batch_estimate produce_pages",
    "read": "reference_review inspect_pilot inspect_pages gather_images check_all repair_pages review_content review_all missing_page_images missing_checks",
    "deliver": "assemble_images image_deck_verified candidate_only",
    "scan": "continue_editable",
}
BY_STEP = {step: name for name, steps in PHASES.items() for step in steps.split()}
BY_COMMAND = {
    "draft": "visual",
    "plan": "visual",
    "gallery": "select",
    "preview": "select",
    "select": "paint",
    "prepare": "paint",
    "image-check": "read",
    "images": "deliver",
    "scan": "objects",
    "build": "inspect",
    "inspect": "inspect",
    "split-picture": "edit",
    "replace-picture": "edit",
    "revise-page": "read",
}


class GuidanceUnavailable(RuntimeError):
    pass


# Only standalone links to a single local Markdown file are expanded. No nesting.
_SHARED = re.compile(r"^\[[^\]\n]+\]\((shared/[a-z-]+\.md)\)$", re.MULTILINE)


def _read(name, report):
    try:
        value = (GUIDES / name).read_text(encoding="utf-8-sig").strip()
        if not value:
            raise ValueError("empty guide")
    except (OSError, ValueError) as exc:
        if report is not None:
            report["task_notes_error"] = "local_file"
        raise GuidanceUnavailable(
            f"请恢复本地说明 references/local/{name}，保留已完成的文件，按原进度继续。"
        ) from exc
    return value


def note(topic, *, args=None, report=None):
    if topic not in TOPICS:
        raise GuidanceUnavailable("没有这项操作说明")
    text = _read(topic + ".md", report)
    value = _SHARED.sub(lambda link: _read(link[1], report), text)
    if report is not None:
        report["task_notes_source"] = "local"
    return value


def attach(command, report, args=None):
    if type(report) is not dict:
        return
    topic = (
        BY_STEP.get(report.get("step"))
        if command == "workflow"
        else BY_COMMAND.get(command)
    )
    if topic:
        report["task_phase"] = topic
        try:
            report["task_notes"] = note(topic, args=args, report=report)
            report["task_notes_ready"] = True
        except GuidanceUnavailable as exc:
            # The command has already completed. Preserve its result and any receipts.
            report["task_notes_ready"] = False
            report["task_notes"] = str(exc)
