"""Source-locked candidate creation, native Office fitting and reversible per-line corrections."""

from __future__ import annotations

import copy
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from audit_editability import audit
from build_editable_ppt import build_deck
from PIL import Image
from pro_common import (
    VERSION,
    check_state,
    child,
    digest,
    file_state,
    fresh,
    get,
    safe_id,
    sha,
    write,
)
from pro_fit import make_text, measure
from pro_layer import decompose
from pro_scan import verified
from render_deck import render_selected
from render_process import rendering_options
from skill_fidelity import fit
from skill_graphics import attach_labels, node_metadata, node_surface
from skill_graphics import elements as all_elements


def decisions(page, changes):
    known = {
        "correct",
        "extra",
        "ignore",
        "remove",
        "pictures",
        "native",
        "protected",
        "links",
        "checked",
        "text_plate",
        "object_plate",
        "object_map",
        "paragraph_groups",
    }
    if set(changes) - known:
        raise ValueError(f"{page['id']} 未识别字段 {set(changes) - known}")
    rows = {r["id"]: copy.deepcopy(r) for r in page["lines"]}
    ids = set()
    for key in ("ignore", "remove", "correct"):
        if not isinstance(changes.get(key, {}), dict):
            raise ValueError(f"{key} 需要对象")  # noqa: TRY004 - input document validation
        for name, value in changes.get(key, {}).items():
            if name not in rows or name in ids:
                raise ValueError(f"{page['id']} 记录冲突或编号不存在 {name}")
            ids.add(name)
            if key == "correct":
                delta = {"text": value} if isinstance(value, str) else value
                if (
                    not isinstance(delta, dict)
                    or not delta
                    or set(delta)
                    - {
                        "text",
                        "ocr_box_px",
                        "style",
                        "tight",
                        "pad",
                        "polarity",
                        "ink",
                        "name",
                        "freeze",
                        "brush",
                    }
                ):
                    raise ValueError(f"{name} 请明确文字、坐标或样式")
                rows[name].update(delta)
            elif not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} 需要记录忽略或移除的依据")
            elif key == "ignore":
                rows.pop(name)
            else:
                rows[name]["removed"] = value
    for row in changes.get("extra", []):
        key = safe_id(row["id"])
        if key in rows or not str(row.get("text", "")).strip():
            raise ValueError("补充文字缺少内容或编号重复")
        rows[key] = dict(row, origin="manual")
    return list(rows.values())


def pixels(path):
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"))


def resize(img, size):
    return (
        img
        if img.shape[1::-1] == tuple(size)
        else cv2.resize(img, tuple(size), interpolation=cv2.INTER_AREA)
    )


def mapped(e, scales):
    e = copy.deepcopy(e)
    for k in ("x", "x1", "x2", "w", "y", "y1", "y2", "h"):
        if k in e:
            e[k] *= scales[0] if k[0] in "xw" else scales[1]
    if e.get("children"):
        e["children"] = [mapped(c, scales) for c in e["children"]]
    return e


def create_page(page, changes, project, stage, canvas):
    key = page["id"]
    refs = stage / key
    refs.mkdir()
    src = child(project, page["source"])
    shutil.copyfile(src, refs / "original.png")
    rgb = pixels(refs / "original.png")
    size = page["size"]
    if list(rgb.shape[1::-1]) != size:
        raise ValueError("原图尺寸和识别记录不符")
    lines = decisions(page, changes)
    label_nodes = node_metadata(page, changes)
    metrics, pictures, controls = decompose(
        rgb, lines, changes, refs, project, label_nodes=label_nodes
    )
    glyph = pixels(refs / "glyphs.png")[:, :, 0] // 255
    width, height = size
    from skill_pagefit import place, shift

    scale, frame = place(size, canvas)
    elements = [
        {
            "id": "plate",
            "type": "image",
            "role": "background",
            "name": "去字底图",
            "path": key + "/plate.png",
            "x": 0,
            "y": 0,
            "w": width * scale[0],
            "h": height * scale[1],
            "fit": "stretch",
        }
    ]
    overlays = {"ornament-" + n["id"] for n in label_nodes if n.get("band")}
    for pic in pictures:
        pic["path"] = key + "/" + pic["path"]
        if pic["id"] not in overlays:
            elements.append(mapped(pic, scale))
    for obj in changes.get("native", []):
        if obj["element"]["type"] not in {
            "shape",
            "line",
            "table",
            "chart",
            "text",
            "group",
        }:
            raise ValueError("native 请提供可编辑形状、线、表格、图表、文字或组合")
        from skill_guides import fit_ends

        elements.append(mapped(fit_ends(obj["element"], obj.get("trace"), rgb), scale))
    elements.extend(mapped(pic, scale) for pic in pictures if pic["id"] in overlays)
    from skill_brush import trace
    from skill_edit import build_paragraphs
    from skill_spine import align_directory, match_column

    match_column(metrics, glyph)
    align_directory(metrics, glyph, size[0])
    texts = [
        trace(row, rgb, glyph, size)
        if row.get("brush") == "font"
        else make_text(row, glyph, size)
        for row in metrics
        if "removed" not in row
    ]
    texts, groups = build_paragraphs(texts, metrics, changes, size)
    from skill_ink import apply_runs

    apply_runs(texts, metrics, changes.get("paragraph_groups", []))
    from skill_letterfit import refine

    refine(texts, metrics, glyph, size, rgb)
    controls["paragraphs"] = groups
    elements.extend(mapped(item, scale) for item in texts)
    shift(elements, frame, canvas)
    if len(elements) < 2:
        raise ValueError(f"{key} 没有独立对象")
    write(refs / "measurements.json", {"lines": metrics, "controls": controls})
    slide = {"id": key, "source_image": key + "/original.png", "elements": elements}
    if page.get("notes"):
        slide["speaker_notes"] = page["notes"]
    return slide, {
        "id": key,
        "measurements": metrics,
        "groups": {g["id"]: g["lines"] for g in changes.get("paragraph_groups", [])},
        "controls": controls,
        "pictures": pictures,
        "label_nodes": label_nodes,
        "placed_frame": frame,
        "size": size,
        "source": page["sha256"],
        "notes": page.get("notes", ""),
    }


def render(
    scene,
    stage,
    stem,
    backend,
    target_width,
    measure_text=True,
    *,
    numbers=None,
    temporary=False,
):
    path = stage / f"{stem}.json"
    deck = stage / f"{stem}.pptx"
    write(path, scene)
    build_deck(path, deck, temporary=temporary)
    frames = stage / f"{stem}-render"
    with rendering_options(timeout=420, retries=1, measure_text=measure_text):
        backend = render_selected(
            deck.resolve(),
            frames.resolve(),
            target_width,
            backend,
            list(range(1, len(scene["slides"]) + 1)) if numbers is None else numbers,
        )
    return backend


def distance(src, frame):
    return float(cv2.absdiff(src, frame).mean())


def text_surface(stage, meta):
    """Measure type against the visible illustration, including any independent image behind it."""
    plate = pixels(stage / meta["id"] / "plate.png")
    copied = False
    for obj in meta.get("pictures", []):
        x, y, w, h = (int(obj[k]) for k in ("x", "y", "w", "h"))
        if not any(
            a < x + w and x < a + c and b < y + h and y < b + d
            for a, b, c, d in (r["ink_box"] for r in meta["measurements"])
        ):
            continue
        if not copied:
            plate = plate.copy()
            copied = True
        with Image.open(child(stage, obj["path"])) as im:
            if im.size != (w, h):
                raise ValueError("图件与文字测量区域的大小不一致")
            data = np.asarray(im.convert("RGBA"), dtype=np.uint16)
        target = plate[y : y + h, x : x + w]
        alpha = data[:, :, 3:]
        target[:] = (data[:, :, :3] * alpha + target * (255 - alpha) + 127) // 255
    return node_surface(plate, meta)


def page_metrics(stage, meta, slide, n, stem, *, references=None):
    root = stage / slide["id"]
    image = pixels(stage / (stem + "-render") / f"{n:03}.png")
    size = image.shape[1::-1]
    if references is None:
        from skill_pagefit import fit

        plate = fit(text_surface(stage, meta), size, meta)
        source = fit(pixels(root / "original.png"), size, meta)
    else:
        plate, source = references(meta, size)
    scale = (size[0] / meta["size"][0], size[1] / meta["size"][1])
    from skill_pagefit import aligned

    records = {
        m["id"]: aligned(m, meta) for m in meta["measurements"] if not m.get("removed")
    }
    values = {}
    for e in all_elements(slide["elements"]):
        if e["id"] in meta.get("groups", {}):
            from skill_fidelity import measure_paragraph

            members = [records[k] for k in meta["groups"][e["id"]]]
            values[e["id"]] = measure_paragraph(image, plate, source, e, members, scale)
        elif e["id"] in records and e.get("source") != "pro-paragraph":
            values[e["id"]] = measure(image, plate, source, e, records[e["id"]], scale)
    layout_file = stage / (stem + "-render") / f"{n:03}.layout.json"
    if layout_file.is_file():
        from skill_fidelity import add_render_bounds

        add_render_bounds(values, get(layout_file), size)
    return values, round(distance(image, source), 5), scale


def expand_frames(scene, stage, stem, *, padding=False):
    # Use Office advances and preserve the alignment anchor selected for each line.
    w = scene["canvas"]["width"]
    for i, slide in enumerate(scene["slides"], 1):
        active = stem[i - 1] if isinstance(stem, list) else stem
        file = stage / f"{active}-render" / f"{i:03}.layout.json"
        if not file.exists():
            continue
        layout = get(file)
        items = {
            m["element_id"]: m for m in layout["items"] if m["status"] == "measured"
        }
        for e in slide["elements"]:
            item = items.get(e["id"])
            if item and e.get("source") == "pro-paragraph":
                from skill_fidelity import fit_group_height

                fit_group_height(e, item, layout, slide, scene["canvas"])
            if not item or e.get("source") != "pro-ocr-line":
                continue
            target = min(
                w,
                (item["content_width_pt"] + max(3, e["font_size"] * 0.08))
                * w
                / layout["slide_width_pt"],
            )
            if e.get("align") == "left":
                target = min(target, w - e["x"])
            if target > e["w"] and (
                padding or item["content_width_pt"] > item["available_width_pt"] + 0.01
            ):
                from skill_fidelity import widen

                widen(e, target, scene["canvas"])


def page_id(page, edits, project, canvas):
    aux = {
        k: sha(child(project, edits[k]))
        for k in ("text_plate", "object_plate")
        if edits.get(k)
    }
    relevant = {k: v for k, v in edits.items() if k not in {"links", "checked"}}
    from skill_font_catalog import fingerprint

    aux["fonts"] = fingerprint()
    from skill_board import references

    if any(
        "triangle" in (n.get("trace") or {}).get("ends", [])
        for n in edits.get("native", [])
    ):
        aux["triangle_measurement"] = 2
    return digest(
        [VERSION, "layers-18", page, relevant, canvas, aux, references(edits, project)]
    )


def load_checkpoint(folder):
    root = Path(folder).resolve()
    final = root / "candidate-state.json"
    record = get(final if final.is_file() else root / "checkpoint-state.json")
    check_state(root, record["files"])
    if "reuse.json" not in record["files"]:
        raise ValueError("此稿未保存复用信息，请省略 --reuse 完整重建一次")
    data = get(root / "reuse.json")
    if data.get("version") != VERSION:
        raise ValueError("只能复用同版本的任务")
    return root, record["files"], data


def recover_layers(root, stage, files, identity):
    key = safe_id(identity)
    target = child(stage, key)
    target.mkdir()
    matched = False
    for rel in files:
        if not rel.startswith(key + "/"):
            continue
        origin = child(root, rel)
        dest = child(stage, rel)
        if (
            origin.parent != child(root, key)
            or dest.parent != target
            or dest.suffix not in {".json", ".png"}
        ):
            raise ValueError("复用目录中发现额外的对象文件")
        shutil.copyfile(origin, dest)
        matched = True
    if not matched:
        raise ValueError("复用记录没有对应图片")


def remember_failure(stage, out, state, error):
    import uuid

    fallback = fresh(out.with_name(out.name + "-中断-" + uuid.uuid4().hex[:8]))
    fallback.mkdir()
    write(fallback / "reuse.json", state)
    for name in state["pages"]:
        source = child(stage, name)
        dest = child(fallback, name)
        if (
            source.parent != stage.resolve()
            or not source.is_dir()
            or source.is_symlink()
        ):
            raise ValueError("异常图层目录")
        shutil.copytree(source, dest)
    write(
        fallback / "checkpoint-state.json",
        {
            "files": file_state(
                fallback, [p for p in fallback.rglob("*") if p.is_file()]
            )
        },
    )
    raise RuntimeError(
        f'渲染中断，已保留完成的图层。重跑 build 时追加 --reuse "{fallback}"。原始错误 {error}'
    ) from error


def candidate(
    project, out, *, backend="auto", rounds=2, width=None, keep_trials=False, reuse=None
):
    project = Path(project).resolve()
    out = fresh(out)
    if type(rounds) is not int or not 0 <= rounds <= 4:
        raise ValueError("校准次数应为 0–4")
    inventory, changes = verified(project)
    from skill_objects import preflight

    preflight(project, inventory, changes)
    canvas = inventory["pages"][0]["size"]
    width = width or min(2400, canvas[0])
    if not 400 <= width <= 4096:
        raise ValueError("渲染宽度应为 400–4096")
    options = {"width": width, "rounds": rounds, "renderer": backend}
    previous, records, old = (
        load_checkpoint(reuse) if reuse else (None, {}, {"pages": {}})
    )
    cache = {"version": VERSION, "options": options, "pages": {}}
    reused = []
    fit_ids = []
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "candidate"
        stage.mkdir()
        scene = {
            "version": "1.0",
            "title": "Slidemuse PPT · 原图还原",
            "canvas": {"width": canvas[0], "height": canvas[1]},
            "slides": [],
        }
        metadata = []
        for number, page in enumerate(inventory["pages"]):
            key = page["id"]
            change = changes["pages"][key]
            signature = page_id(page, change, project, canvas)
            entry = old["pages"].get(key, {})
            calibrated = False
            try:
                from skill_font_cloud import retry_page

                if (
                    previous is not None
                    and entry.get("input") == signature
                    and not retry_page(entry["meta"])
                ):
                    recover_layers(previous, stage, records, key)
                    calibrated = bool(
                        old.get("options") == options and entry.get("fitted")
                    )
                    slide = copy.deepcopy(
                        entry["fitted"] if calibrated else entry["slide"]
                    )
                    meta = entry["meta"]
                    reused.append(key)
                else:
                    slide, meta = create_page(page, change, project, stage, canvas)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{key} {exc}") from exc
            cache["pages"][key] = {
                "input": signature,
                "slide": copy.deepcopy(entry["slide"] if calibrated else slide),
                "meta": meta,
                "fitted": copy.deepcopy(slide) if calibrated else None,
            }
            scene["slides"].append(slide)
            metadata.append(meta)
            if not calibrated:
                fit_ids.append(number)
        from skill_brush import assign

        assign(scene)
        from skill_font_embed import changes as font_changes
        from skill_font_embed import prepare

        replacements = font_changes(prepare(scene), metadata)
        from skill_export import candidate as export_candidate
        from skill_export import file_only

        if file_only(backend):
            attach_labels(scene, metadata)
            write(stage / "inventory.json", inventory)
            write(stage / "decisions.json", changes)
            return export_candidate(scene, stage, out, "candidate", replacements)
        history = []
        try:
            if rounds and fit_ids:
                batch = {**scene, "slides": [scene["slides"][n] for n in fit_ids]}
                calibrated_scene, backend, history = fit(
                    batch,
                    stage,
                    [metadata[n] for n in fit_ids],
                    backend,
                    width,
                    rounds,
                    keep_trials=keep_trials,
                )
                for pos, n in enumerate(fit_ids):
                    page = calibrated_scene["slides"][pos]
                    scene["slides"][n] = page
                    cache["pages"][page["id"]]["fitted"] = page
            attach_labels(scene, metadata)
            backend = render(scene, stage, "candidate", backend, width)
        except (RuntimeError, OSError) as error:
            remember_failure(stage, out, cache, error)
        write(stage / "reuse.json", cache)
        checks = []
        for i, (slide, meta) in enumerate(
            zip(scene["slides"], metadata, strict=True), 1
        ):
            metrics, mean, scale = page_metrics(stage, meta, slide, i, "candidate")
            checks.append(
                {
                    "id": slide["id"],
                    "source_sha256": meta["source"],
                    "mean_abs_rgb": mean,
                    "scale": scale,
                    "lines": metrics,
                    "layer_check": meta["controls"],
                    "pictures": [p["id"] for p in meta["pictures"]],
                }
            )
        if history:
            for pos, n in enumerate(fit_ids):
                check = checks[n]
                if check["mean_abs_rgb"] > history[0]["means"][pos] + 0.001:
                    raise ValueError(f"{check['id']} 最终复渲染与最优候选不一致")
        from skill_preview import thumbnail

        thumbnail(stage / "candidate.pptx", stage / "candidate-render" / "001.png")
        report = audit(stage / "candidate.pptx", stage / "candidate.json")
        if report["errors"]:
            raise ValueError("PPTX 对象重开检查异常 " + str(report["errors"][:4]))
        from skill_objects import report as object_report

        editability = object_report(stage / "candidate.pptx", inventory, changes, stage)
        write(stage / "editability.json", editability)
        report["fonts"]["replacements"] = replacements + report["fonts"]["replacements"]
        write(stage / "fonts.json", report["fonts"])
        report["pptx"] = "candidate.pptx"
        write(stage / "objects.json", report)
        write(
            stage / "fit.json",
            {
                "backend": backend,
                "width": width,
                "iterations": history,
                "reused": reused,
                "calibration_pages": [metadata[n]["id"] for n in fit_ids]
                if rounds
                else [],
                "pages": checks,
            },
        )
        write(stage / "inventory.json", inventory)
        write(stage / "decisions.json", changes)
        if not keep_trials:
            for path in list(stage.iterdir()):
                if path.stem.startswith(("trial-", "combined-")) or path.name in (
                    "initial.json",
                    "initial.pptx",
                    "initial-render",
                ):
                    if path.resolve().parent != stage.resolve() or path.is_symlink():
                        raise ValueError("异常试排目录")
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
        if verified(project) != (inventory, changes):
            raise ValueError("还原期间原图或确认记录发生变化")
        files = file_state(stage, [p for p in stage.rglob("*") if p.is_file()])
        write(
            stage / "candidate-state.json",
            {
                "files": files,
                "inventory_id": digest(inventory),
                "scene_id": digest(scene),
                "pages": len(checks),
                "renderer": backend,
            },
        )
        stage.rename(out)
    return {
        "status": "candidate",
        "fonts": report["fonts"],
        "editability": editability,
        "folder": str(out),
        "backend": backend,
        "pages": len(checks),
        "reused": reused,
        "mean_abs_rgb": [c["mean_abs_rgb"] for c in checks],
        "text_boxes": sum(len(c["lines"]) for c in checks),
        "pictures": sum(len(c["pictures"]) for c in checks),
        "next": "执行 inspect 并查看原图、去字底图、实际渲染和试改副本。通过前只称候选稿。",
    }
