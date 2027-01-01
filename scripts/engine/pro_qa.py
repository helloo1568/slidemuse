"""Gate real publication on independent evidence and actual edits, with explicit visual review."""

from __future__ import annotations

import io
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from audit_editability import audit
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pro_common import (
    box,
    check_state,
    clean_word,
    digest,
    file_state,
    fresh,
    get,
    norm,
    region,
    sha,
    write,
)
from pro_ghost import check_layers
from pro_probe import key, rectangle, shapes
from pro_rebuild import decisions, pixels, resize
from skill_isolation import probe


def compare_layout(source, render):
    """Compare decoded slide pixels. MAE is raw channel difference, not a percentage of correctness."""
    target = resize(source, render.shape[1::-1])
    difference = cv2.absdiff(target, render)
    w, h = render.shape[1::-1]
    intensity = difference.max(axis=2)
    mean = float(difference.mean())
    changed = float((intensity > 32).mean())
    blurred = cv2.absdiff(
        cv2.GaussianBlur(target, (0, 0), max(1, w / 270)),
        cv2.GaussianBlur(render, (0, 0), max(1, w / 270)),
    )
    coarse = float(blurred.mean())
    local = cv2.resize(
        blurred.astype("float32").mean(axis=2), (12, 7), interpolation=cv2.INTER_AREA
    )
    hot = []
    for idx in np.argsort(local.ravel())[::-1][:5]:
        r, c = divmod(int(idx), 12)
        if local[r, c] < 9:
            continue
        hot.append(
            {
                "box": [
                    round(c * w / 12),
                    round(r * h / 7),
                    round(w / 12),
                    round(h / 7),
                ],
                "difference": round(float(local[r, c]), 2),
            }
        )
    return {
        "mean_abs_rgb": round(mean, 4),
        "coarse_rgb": round(coarse, 4),
        "changed_fraction_32": round(changed, 6),
        "local_review": hot,
        "major_drift": bool(coarse > 16 or mean > 28 or changed > 0.28),
    }


def location(obj):
    if obj.shape_type == Shape.LINE:
        return (obj.end_x, obj.end_y, 0, 0)
    return (obj.left, obj.top, obj.width, obj.height)


def linked(first, second, side):
    x, y, w, h = location(first)
    a, b, c, d = location(second)
    dx = a + c / 2 - x - w / 2
    dy = b + d / 2 - y - h / 2
    if side in {"below", "above"}:
        return bool(
            (dy > 0 if side == "below" else dy < 0) and abs(dx) <= max(w, c) * 0.62
        )
    if side in {"right", "left"}:
        return bool(
            (dx > 0 if side == "right" else dx < 0) and abs(dy) <= max(h, d) * 0.70
        )
    if side == "inside":
        return a <= x + w / 2 <= a + c and b <= y + h / 2 <= b + d
    if side == "points_to":
        if first.shape_type != Shape.LINE:
            return False
        return a - c * 0.08 <= x <= a + c * 1.08 and b - d * 0.08 <= y <= b + d * 1.08
    raise ValueError("未知关系 " + str(side))


def promise_checks(page, change, slide, deck):
    index = {}
    faults = []
    warnings = []
    for s in shapes(slide.shapes):
        index.setdefault(key(s), []).append(s)

    def find(identifier, kind):
        candidates = index.get(identifier, [])
        if len(candidates) != 1:
            faults.append(f"{identifier} {kind}缺失或重名")
            return None
        return candidates[0]

    from skill_edit import promises

    for line in promises(decisions(page, change), change):
        if line.get("removed"):
            if line["id"] in index:
                faults.append(f"{line['id']} 已要求删除却仍在页面中")
            continue
        obj = find(line["id"], "文本框")
        if obj is None:
            continue
        actual_text = (
            obj.text.replace("\v", "")
            if obj.has_text_frame and line.get("joined")
            else getattr(obj, "text", None)
        )
        if not obj.has_text_frame or actual_text != line["text"]:
            faults.append(f"{line['id']} 文字和确认稿不一致")
            continue
        expected = box(line["ocr_box_px"], page["size"])
        x, y, w, h = expected
        W, H = page["size"]
        ox, oy, ow, oh = rectangle(obj, deck)
        if (
            abs((ox + ow / 2) * W - (x + w / 2)) > max(0.25 * w, 0.72 * h)
            or abs((oy + oh / 2) * H - (y + h / 2)) > h * 0.68
        ):
            faults.append(f"{line['id']} 文本框脱离原图位置")
    promised = set()
    for item in change.get("pictures", []):
        name = item["id"]
        obj = find(name, "独立图片")
        if obj is None:
            continue
        x, y, w, h = box(item.get("target", item["box"]), page["size"])
        expected = [
            x / page["size"][0],
            y / page["size"][1],
            w / page["size"][0],
            h / page["size"][1],
        ]
        if (
            obj.shape_type != Shape.PICTURE
            or key(obj) == "plate"
            or obj.width * obj.height >= 0.8 * deck.slide_width * deck.slide_height
        ):
            faults.append(f"{name} 应为单独可替换的图片")
        elif max(abs(a - b) for a, b in zip(rectangle(obj, deck), expected)) > 0.002:
            faults.append(f"{name} 图片离开原来位置")
        else:
            promised.add(item.get("source_id", name))
    for item in page.get("declared_assets", []):
        if item["id"] not in promised:
            faults.append(f"{item['id']} 文稿要求独立，但没有对应的图片对象")
    for item in page.get("data_objects", []):
        obj = find(item["id"], item["kind"])
        if obj is not None and not getattr(obj, "has_" + item["kind"], False):
            faults.append(f"{item['id']} 未还原为原生数据对象")
    for relation in change.get("links", []):
        first = find(relation["from"], "关联对象")
        second = find(relation["to"], "关联对象")
        if (
            first is not None
            and second is not None
            and not linked(first, second, relation["position"])
        ):
            faults.append(
                f"{relation['from']} 和 {relation['to']} 图文关系或箭头位置不符"
            )
    if len(norm(change.get("checked", ""))) < 6:
        faults.append("尚未记录原图检查，应核对单字、日期、单位、图件数和对应关系")
    approved = page.get("approved", [])
    if approved:
        from pro_images import fragments

        texts = [s.text for s in shapes(slide.shapes) if s.has_text_frame]
        seen = "".join(norm(t) for t in texts)
        missing = []
        for e in approved:
            t = norm(e["text"])
            if (
                len(t) > 1
                and t not in seen
                and clean_word(t) not in clean_word(seen)
                and not fragments(t, texts)
            ):
                missing.append(e["text"])
        if missing:
            warnings.append(
                "确认稿与图上分行或用词有差异，逐项复核 "
                + " / ".join(dict.fromkeys(missing))
            )
    return faults, warnings


def background_checks(root, record, change, slide, deck):
    """Examine the plate embedded in the actual PPTX. Detect both accidental erasure and residual glyphs."""
    alerts = []
    problems = []
    info = check_layers(slide, deck.slide_width, deck.slide_height)
    if info["scope"] != "top_level_pictures":
        problems.append("不能唯一定位底图，无法检验分层")
        return problems, alerts, info
    for item in info["checks"]:
        if item["status"] == "review_duplicate":
            problems.append(
                f"{item['name']} 与底图重复，偏移 {item.get('offset_px', [0, 0])} 像素"
            )
        elif item["status"] != "no_match":
            alerts.append(f"{item['name']} 透明或低反差区域需要移开复查")
    photos = [s for s in slide.shapes if s.shape_type == Shape.PICTURE]
    with Image.open(io.BytesIO(photos[0].image.blob)) as im:
        background = np.asarray(im.convert("RGB"))
    source = pixels(root / "original.png")
    mask = pixels(root / "repair.png")[:, :, 0] > 0
    ink = pixels(root / "glyphs.png")[:, :, 0] > 0
    if background.shape != source.shape:
        problems.append("底图尺寸变化")
        return problems, alerts, info
    delta = cv2.absdiff(source, background).max(axis=2)
    if np.any(delta[~mask] > 0):
        problems.append("修复区外的底图像素被改动")
    for reserved in change.get("protected", []):
        if delta[region(reserved, record["size"])].any():
            problems.append("受保护区域有变化")
    for sheet in get(root / "measurements.json")["controls"].get("components", []):
        for member in sheet["members"]:
            alerts.extend(member["id"] + " " + reason for reason in member["review"])
            if member.get("lettering"):
                alerts.append(
                    member["id"]
                    + " 保留为可移动题字图片，字样为 "
                    + member["lettering"]
                )
    from skill_optical import picture_ink

    layered = picture_ink(photos[1:], deck, background, source, ink, delta)
    info["text_over_pictures"] = []
    matches = []
    for row in get(root / "measurements.json")["lines"]:
        r = region(row["ink_box"], record["size"])
        stroke = ink[r]
        retained = layered[0][r] if layered is not None else (delta[r] < 15) & stroke
        if layered is not None and layered[1][r].any():
            info["text_over_pictures"].append(row["id"])
        ratio = float(retained.sum() / max(1, stroke.sum()))
        if ratio > 0.32:
            problems.append(f"{row['id']} 去字后仍保留大量原字形")
        elif ratio > 0.09:
            alerts.append(f"{row['id']} 去字区与原图局部相似，复核残影")
        if ratio > 0.02:
            matches.append({"id": row["id"], "unchanged_ink_fraction": round(ratio, 4)})
        # Look just beyond a tightly cropped punctuation mark for adjacent old ink.
        area = region(
            row["ink_box"],
            record["size"],
            max(4, min(14, round(row["ink_box"][3] * 0.10))),
        )
        ink_color = np.array(list(bytes.fromhex(row["color"][1:])), np.int16)
        near_color = (
            np.max(np.abs(background[area].astype(np.int16) - ink_color), axis=2) < 28
        )
        touching = cv2.dilate(
            ink[area].astype("uint8"), np.ones((17, 17), np.uint8)
        ).astype(bool)
        if (near_color & touching & (~mask[area])).sum() > max(
            16, row["ink_pixels"] * 0.001
        ):
            alerts.append(f"{row['id']} 字框边缘仍有相近亮度的笔画或邻近图件")
    info["residuals"] = matches
    info["unchanged_outside_repair"] = bool(not delta[~mask].any())
    return problems, alerts, info


def check_candidate(folder):
    root = Path(folder).resolve()
    state = get(root / "candidate-state.json")
    check_state(root, state["files"])
    spec = get(root / "inventory.json")
    choices = get(root / "decisions.json")
    scene = get(root / "candidate.json")
    if (
        state["inventory_id"] != digest(spec)
        or choices["inventory_id"] != digest(spec)
        or state["scene_id"] != digest(scene)
        or not state["pages"] == len(scene["slides"]) == len(spec["pages"])
    ):
        raise ValueError("候选稿和验收记录不是同一版本")
    deck_path = root / "candidate.pptx"
    legacy = False
    if "fonts.json" not in state["files"] and "reuse.json" in state["files"]:
        version = get(root / "reuse.json").get("version", "")
        legacy = (
            version.count(".") == 2
            and all(v.isdigit() for v in version.split("."))
            and tuple(map(int, version.split("."))) < (4, 15, 0)
        )
    audit_result = audit(deck_path, root / "candidate.json", legacy_fonts=legacy)
    prs = Presentation(deck_path)
    if len(prs.slides) != state["pages"]:
        raise ValueError("成品页数和原图页数不符")
    fit = get(root / "fit.json")
    rows = []
    errors = list(audit_result["errors"])
    from skill_objects import from_candidate

    editability = from_candidate(root, prs)
    for n, (slide, page) in enumerate(zip(prs.slides, spec["pages"], strict=True), 1):
        id_ = page["id"]
        place = root / id_
        change = choices["pages"][id_]
        if sha(place / "original.png") != page["sha256"]:
            raise ValueError(id_ + " 原图哈希不一致")
        faults, warnings = promise_checks(page, change, slide, prs)
        details = editability["pages"][n - 1]
        for identifier in details.get("literal_formulas", []):
            warnings.append(
                identifier + " 公式语法暂不支持，保留可编辑原文，请复核显示效果"
            )
        faults.extend(details["issues"])
        warnings.extend(
            "保留 " + x["id"] + "，" + x["reason"] for x in details["retained"]
        )
        p, w, ghost = background_checks(place, page, change, slide, prs)
        faults += p
        warnings += w
        source = pixels(place / "original.png")
        rendered = pixels(root / "candidate-render" / f"{n:03}.png")
        compare = compare_layout(source, rendered)
        if compare["major_drift"]:
            faults.append("与原图差异过大，请恢复原构图与底图")
        local = fit["pages"][n - 1]["lines"]
        for code, item in local.items():
            if item.get("review"):
                warnings.append(code + " " + item["review"])
            if item["status"] != "measured":
                warnings.append(f"{code} 字形位置没有测量结果")
                continue
            w, h = item["expected"][2:4]
            if (
                max(map(abs, item["offset"])) > max(4, h * 0.12)
                or abs(item["size_error"][1]) > max(4, h * 0.2)
                or abs(item["size_error"][0]) > max(10, w * 0.09)
            ):
                warnings.append(f"{code} 文字尺寸或位置有偏差")
        layout = root / "candidate-render" / f"{n:03}.layout.json"
        if layout.exists():
            for item in get(layout)["items"]:
                if item["status"] == "measured":
                    if item["content_width_pt"] > item["available_width_pt"] + 1.5:
                        warnings.append(item["element_id"] + " 文字宽度超出文本框")
                    if item["content_height_pt"] > item["available_height_pt"] + 1.5:
                        if local.get(item["element_id"], {}).get("members"):
                            faults.append(
                                item["element_id"]
                                + " 整段溢出，请调整合并范围或按原行还原。"
                            )
                        else:
                            warnings.append(item["element_id"] + " 文字高度超出文本框")
                    if (
                        len(item.get("lines") or []) > 1
                        and len(item["lines"][-1].strip()) == 1
                    ):
                        warnings.append(item["element_id"] + " 最后一行仅一个字")
        else:
            warnings.append("渲染器不支持实际文本框测量")
        errors.extend(f"{id_} {e}" for e in faults)
        rows.append(
            {
                "page": n,
                "id": id_,
                "layout": compare,
                "layer_checks": ghost,
                "brush_details": [
                    d for line in local.values() for d in line.get("hairlines", [])
                ],
                "objects": audit_result["slides"][n - 1]["objects"],
                "links": len(change.get("links", [])),
                "errors": faults,
                "review": list(dict.fromkeys(warnings)),
            }
        )
    return {
        "candidate_sha256": sha(deck_path),
        "fonts": get(root / "fonts.json")
        if "fonts.json" in state["files"]
        else audit_result.get("fonts"),
        "state_id": digest(state),
        "pages": rows,
        "errors": errors,
        "can_review": not errors,
        "editability": editability,
        "renderer": state["renderer"],
    }


def inspect(folder, out):
    folder = Path(folder).resolve()
    out = fresh(out)
    report = check_candidate(folder)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "review"
        stage.mkdir()
        if not report["errors"]:
            checks = probe(
                folder / "candidate.pptx",
                stage / "probe",
                report["renderer"],
                get(folder / "fit.json")["width"],
                folder / "candidate-render",
            )
            report["errors"].extend(checks["errors"])
            report["probe_warnings"] = checks["warnings"]
            report["isolation"] = checks["isolation"]
            report["isolation_render"] = checks["isolation_render"]
            report["probe_sha256"] = checks["copy_sha256"]
        report["can_review"] = not report["errors"]
        from pro_report import report_file

        report_file(folder, stage, report, stage / "还原对照.html")
        write(stage / "inspection.json", report)
        write(stage / "editability.json", report["editability"])
        review = {"inspection_id": digest(report), "pages": []}
        for p in report["pages"]:
            review["pages"].append(
                {
                    "id": p["id"],
                    "status": "pending",
                    "observations": "",
                    "checks": dict.fromkeys(
                        [
                            "words_and_units",
                            "visual_match",
                            "removed_layers",
                            "caption_links",
                            "edits",
                        ],
                        False,
                    ),
                }
            )
        write(stage / "review.json", review)
        files = file_state(
            stage,
            [p for p in stage.rglob("*") if p.is_file() and p.name != "review.json"],
        )
        write(stage / "evidence.json", files)
        stage.rename(out)
    return report


def publish(folder, inspection, out):
    root = Path(folder).resolve()
    inspection = Path(inspection).resolve()
    target = Path(out)
    if target.exists() or target.is_symlink() or target.suffix.lower() != ".pptx":
        raise ValueError("请提供新的 .pptx 输出文件，保留原稿")
    check_state(inspection, get(inspection / "evidence.json"))
    state = get(root / "candidate-state.json")
    check_state(root, state["files"])
    report = get(inspection / "inspection.json")
    if (
        not report.get("can_review")
        or report["errors"]
        or not report.get("probe_sha256")
    ):
        raise ValueError("存在未修正的对象或试改问题，请返回候选稿")
    if (
        report["state_id"] != digest(state)
        or sha(root / "candidate.pptx") != report["candidate_sha256"]
    ):
        raise ValueError("验收记录已失效")
    if sha(inspection / "probe" / "试改副本.pptx") != report["probe_sha256"]:
        raise ValueError("试改副本已变化")
    from skill_objects import from_candidate

    actual = from_candidate(root)
    if not actual["ok"]:
        raise ValueError("可编辑范围未达标。" + " / ".join(actual["errors"][:12]))
    if actual != report.get("editability"):
        raise ValueError("缺少本版逐页对象核对或核对结果有变化。请重新运行 inspect。")
    if actual["scope"] == "text_only" and not any(
        label in target.stem.lower()
        for label in ("文字可编辑", "文本可编辑", "仅文字", "仅文本", "text-only")
    ):
        raise ValueError("本次仅改字，请将文件名标为“文字可编辑版”。")
    answer = get(inspection / "review.json")
    if answer.get("inspection_id") != digest(report) or [
        r["id"] for r in answer["pages"]
    ] != [r["id"] for r in report["pages"]]:
        raise ValueError("缺少逐页验收记录或记录过期")
    remarks = set()
    for row in answer["pages"]:
        checks = row.get("checks", {})
        comment = norm(row.get("observations", ""))
        if (
            row.get("status") != "approved"
            or not comment
            or len(comment) < 8
            or comment in remarks
            or set(checks)
            != {
                "words_and_units",
                "visual_match",
                "removed_layers",
                "caption_links",
                "edits",
            }
            or any(v is not True for v in checks.values())
        ):
            raise ValueError(
                row["id"] + " 需要对照实际渲染和试改副本，记录本页具体观察"
            )
        remarks.add(comment)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        dest = Path(temp) / "verified.pptx"
        shutil.copyfile(root / "candidate.pptx", dest)
        if sha(dest) != report["candidate_sha256"] or len(
            Presentation(dest).slides
        ) != len(report["pages"]):
            raise ValueError("发布时重开或一致性检查失败")
        if target.exists():
            raise FileExistsError(target)
        dest.rename(target)
    return {
        "status": "published",
        "fonts": report.get("fonts"),
        "editability": actual,
        "file": str(target.resolve()),
        "pages": state["pages"],
        "sha256": report["candidate_sha256"],
    }
