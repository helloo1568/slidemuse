"""Render and review the exact recorded rebuild before publishing it."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from math import isfinite
from pathlib import Path

from json_io import read_json, write_json
from pptx import Presentation
from render_deck import build_review, render_selected

RUNTIME = (Path(__file__).resolve().parents[1] / "vendor/image-to-editable/skills/image-to-editable-ppt/cli/editppt/runtime")
sys.path.insert(0, str(RUNTIME))
from build_pptx_from_manifest import (
    content_box_for_manifest,
    page_entries_from_deck_manifest,
    write_deck,
)
from deck_run_state import (
    load_deck,
    load_jobs,
    resolve_inside,
    run_dir_from_target,
    sha256_file,
)


def fingerprint(assembly):
    payload = {key: value for key, value in assembly.items() if key != "completed_at"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def pinned_sources(run, assembly):
    paths = []
    for page in assembly["pages"]:
        source = resolve_inside(run, page["source_image"])
        if not source.is_file() or (page.get("source_sha256") and sha256_file(source) != page["source_sha256"]):
            raise ValueError(f"{page['page_id']}: source image is missing or has changed since prepare")
        paths.append(source)
    return paths


def anchor_issues(slide, manifest):
    """Check actual PPTX object bounds against independently observed source regions."""
    anchors = manifest.get("visual_anchors", [])
    if not isinstance(anchors, list):
        return ["visual_anchors must be an array"]
    has_objects = any(manifest.get(key) for key in ("text_boxes", "charts", "tables", "shapes", "images"))
    if has_objects and not anchors:
        return ["record at least one independently measured source anchor on this page"]
    content = content_box_for_manifest(manifest)
    left, top, width, height = (content[key] for key in ("left", "top", "width", "height"))
    source_w, source_h = (manifest["source"][key] for key in ("width_px", "height_px"))
    sx, sy = source_w / width, source_h / height
    by_name = {}
    for shape in slide.shapes:
        full_name = shape.name
        for key in {full_name, full_name.split(" | ", 1)[0]}:
            by_name.setdefault(key, []).append(shape)
    errors = []
    seen = set()
    for anchor in anchors:
        name = anchor.get("object") if isinstance(anchor, dict) else None
        if not isinstance(name, str) or not name.strip() or name in seen:
            errors.append("each source anchor needs a unique named object")
            continue
        seen.add(name)
        box = anchor.get("source_box_px")
        if (not isinstance(box, list) or len(box) != 4
                or any(isinstance(n, bool) or not isinstance(n, (int, float)) or not isfinite(n) for n in box)
                or min(box[:2]) < 0 or min(box[2:]) <= 0
                or box[0] + box[2] > source_w + 0.01 or box[1] + box[3] > source_h + 0.01):
            errors.append(f"{name}: invalid independently measured source box")
            continue
        matches = by_name.get(name, [])
        if len(matches) != 1:
            errors.append(f"{name}: source anchor must identify exactly one object in the exported slide")
            continue
        shape = matches[0]
        actual = [(shape.left.inches - left) * sx, (shape.top.inches - top) * sy,
                  shape.width.inches * sx, shape.height.inches * sy]
        x, y, w, h = (abs(a - b) for a, b in zip(actual, box))
        if (x > max(12, source_w * .025) or y > max(12, source_h * .025)
                or w > max(18, box[2] * .22) or h > max(18, box[3] * .30)):
            errors.append(f"{name}: exported box differs from the source by ({x:.0f}, {y:.0f}, {w:.0f}, {h:.0f}) px")
    return errors


def review_dir(run, assembly):
    return resolve_inside(run, f"visual-review/{fingerprint(assembly)}")


def prepare_review(run, assembly, backend):
    output = review_dir(run, assembly)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        _, report, _ = verify_review(run, assembly)
        if backend != "auto" and report["backend"] != backend:
            raise ValueError(f"Existing review used {report['backend']}, requested {backend}. "
                             "Archive the existing review directory before rendering again.")
        return output
    sources = pinned_sources(run, assembly)
    with tempfile.TemporaryDirectory(prefix=".review-", dir=output.parent) as temp:
        stage = Path(temp) / "review"
        stage.mkdir()
        candidate = stage / "candidate.pptx"
        write_json(stage / "assembly.json", assembly)
        deck, entries, notes = page_entries_from_deck_manifest(stage / "assembly.json")
        write_deck(deck, entries, candidate, notes)
        document = Presentation(candidate)
        if len(document.slides) != len(sources):
            raise ValueError("candidate page count differs from the source")
        frames = stage / "renders"
        selected = list(range(1, len(sources) + 1))
        backend = render_selected(candidate, frames, 1440, backend, selected)
        rows = []
        for index, (slide, entry, page) in enumerate(zip(document.slides, entries, assembly["pages"]), 1):
            pair = resolve_inside(stage, page["page_id"])
            pair.mkdir()
            rendered = frames / f"{index:03d}.png"
            measurement = build_review([rendered], pair, sources, [index])[0]
            if page.get("source_sha256") and measurement["reference_sha256"] != page["source_sha256"]:
                raise ValueError(f"{page['page_id']}: source image changed during review")
            rows.append({"page_id": page["page_id"], "source_sha256": measurement["reference_sha256"],
                         "render": rendered.relative_to(stage).as_posix(), "render_sha256": measurement["rendered_sha256"],
                         "comparison": f"{page['page_id']}/review.png", "comparison_sha256": sha256_file(pair / "review.png"),
                         "mean_absolute_difference": measurement["mean_absolute_difference"],
                         "review_regions": measurement["review_regions"],
                         "anchor_issues": anchor_issues(slide, entry["manifest"])})
        report = {"assembly_sha256": fingerprint(assembly), "candidate_sha256": sha256_file(candidate),
                  "backend": backend, "pages": rows}
        write_json(stage / "visual-review.json", report)
        write_json(stage / "observations-template.json", {"candidate_sha256": report["candidate_sha256"], "pages": [
            {"page_id": row["page_id"], "comparison_sha256": row["comparison_sha256"], "status": "pending", "note": ""}
            for row in rows]})
        stage.rename(output)
    return output


def verify_review(run, assembly):
    output = review_dir(run, assembly)
    sources = pinned_sources(run, assembly)
    report_path = output / "visual-review.json"
    if not report_path.is_file():
        raise ValueError("Render and inspect all source comparisons with rebuild run review before finalizing")
    report = read_json(report_path)
    candidate = resolve_inside(output, "candidate.pptx")
    if (report["assembly_sha256"] != fingerprint(assembly) or report["backend"] not in {"powerpoint", "libreoffice"}
            or report["candidate_sha256"] != sha256_file(candidate)
            or [row["page_id"] for row in report["pages"]] != [page["page_id"] for page in assembly["pages"]]):
        raise ValueError("visual review does not match the current candidate and recorded pages")
    for row, source in zip(report["pages"], sources):
        if (row["source_sha256"] != sha256_file(source)
                or row["render_sha256"] != sha256_file(resolve_inside(output, row["render"]))
                or row["comparison_sha256"] != sha256_file(resolve_inside(output, row["comparison"]))):
            raise ValueError(f"{row['page_id']}: visual review evidence has changed")
    return output, report, candidate


def verify_observations(report, observations):
    pages = observations.get("pages") if isinstance(observations, dict) else None
    if (not isinstance(pages, list) or len(pages) != len(report["pages"])
            or observations.get("candidate_sha256") != report["candidate_sha256"]):
        raise ValueError("observations must cover every page of this exact candidate")
    for row, item in zip(report["pages"], pages):
        if not isinstance(item, dict) or not item:
            raise ValueError(f"{row['page_id']}: expected an observation object")
        if row["anchor_issues"]:
            raise ValueError(f"{row['page_id']}: " + "; ".join(row["anchor_issues"]))
        note = item.get("note")
        if (item.get("page_id") != row["page_id"] or item.get("comparison_sha256") != row["comparison_sha256"]
                or item.get("status") != "pass" or not isinstance(note, str) or not note.strip()):
            raise ValueError(f"{row['page_id']}: record a passing observation after checking the actual comparison")


def accepted_candidate(run, assembly):
    output, report, candidate = verify_review(run, assembly)
    observations = output / "accepted-observations.json"
    if not observations.is_file():
        raise ValueError("Inspect the page comparisons and submit observations with rebuild run review --observations before finalizing")
    verify_observations(report, read_json(observations))
    document = Presentation(candidate)
    if len(document.slides) != len(assembly["pages"]):
        raise ValueError("candidate page count differs from the recorded page count")
    for slide, page in zip(document.slides, assembly["pages"]):
        errors = anchor_issues(slide, read_json(resolve_inside(run, page["manifest"])))
        if errors:
            raise ValueError(f"{page['page_id']}: " + "; ".join(errors))
    return candidate, output


def main(argv=None):
    from finalize_deck_run import assert_pages_ready, recorded_deck

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--backend", choices=("auto", "powerpoint", "libreoffice"), default="auto")
    parser.add_argument("--observations", type=Path)
    args = parser.parse_args(argv)
    run = run_dir_from_target(args.run)
    deck, jobs = load_deck(run), load_jobs(run)
    assert_pages_ready(run, jobs)
    assembly = recorded_deck(run, deck, jobs)
    try:
        if args.observations:
            output, report, _ = verify_review(run, assembly)
            observations = read_json(args.observations)
            verify_observations(report, observations)
            write_json(output / "accepted-observations.json", observations)
        else:
            output = prepare_review(run, assembly, args.backend)
        print(output / "visual-review.json")
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from exc
    return 0
