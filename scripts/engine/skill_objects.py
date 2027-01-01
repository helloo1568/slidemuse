"""Check the actual content of a PPTX against the pictures and graphics seen in the source."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from audit_editability import workbook_data_matches
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as Shape
from pro_common import child, get, norm, sha, write
from pro_probe import key, shapes, signature
from skill_regions import measured, requested

TYPES = (
    "texts",
    "backgrounds",
    "pictures",
    "charts",
    "tables",
    "shapes",
    "lines",
    "groups",
)
LABEL = {
    "picture": "独立图件",
    "chart": "原生图表",
    "table": "原生表格",
    "diagram": "独立形状与连线",
}
DRAWINGS = (Shape.AUTO_SHAPE, Shape.FREEFORM, Shape.LINE)


def drawable(obj):
    return obj.shape_type in DRAWINGS and not (obj.has_text_frame and obj.text.strip())


def movable(obj, prs):
    return (
        drawable(obj)
        and key(obj) != "plate"
        and obj.width * obj.height < 0.80 * prs.slide_width * prs.slide_height
        and (obj.width > 0 or obj.height > 0)
    )


def edited_shape(obj, prs):
    """Try a real move in a copy, staying on the page even for horizontal/vertical lines."""
    axes = (
        ("left", obj.width, prs.slide_width),
        ("top", obj.height, prs.slide_height),
    )
    if obj.width >= 0.99 * prs.slide_width:
        axes = axes[::-1]
    for pos, extent, canvas in axes:
        start = getattr(obj, pos)
        room = canvas - extent
        if room <= 0:
            continue
        distance = max(1, min(canvas // 65, room // 2))
        end = start + distance if start + distance <= room else max(0, start - distance)
        if end != start:
            setattr(obj, pos, end)
            return
    raise ValueError(key(obj) + " 的图形没有可试移空间")


def visible(obj, prs):
    if obj._element.xpath("./*/p:cNvPr[@hidden='1' or @hidden='true']"):
        return False
    return (
        obj.left + obj.width >= 0
        and obj.top + obj.height >= 0
        and obj.left < prs.slide_width
        and obj.top < prs.slide_height
    )


def read_slide(slide, prs):
    counts = Counter(dict.fromkeys(TYPES, 0))
    catalog = {}
    seen = set()
    defects = []
    from skill_picture_checks import classify

    text_present = any(
        o.has_text_frame and o.text.strip() for o in shapes(slide.shapes)
    )
    for obj in shapes(slide.shapes):
        identifier = key(obj)
        if not visible(obj, prs):
            continue
        if obj.has_text_frame and (
            obj.text.strip()
            or obj._element.findall(
                ".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"
            )
        ):
            counts["texts"] += 1
        kind = None
        if obj.shape_type == Shape.PICTURE:
            if classify(obj, prs, text_present)[0] != "replace":
                counts["backgrounds"] += 1
            elif obj.width > 0 and obj.height > 0:
                kind = "picture"
        elif obj.has_table:
            kind = "table"
        elif obj.has_chart:
            try:
                valid = workbook_data_matches(obj.chart, signature(obj))
            except (
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                IndexError,
                NotImplementedError,
            ):
                valid = False
            if valid:
                kind = "chart"
            else:
                defects.append(identifier + " 的图表数据或内嵌工作簿无法验证")
        elif obj.shape_type == Shape.GROUP:
            counts["groups"] += 1
            if any(
                movable(o, prs)
                or o.has_chart
                or o.has_table
                or o.shape_type == Shape.PICTURE
                for o in shapes(obj.shapes)
            ):
                catalog[identifier] = "group"
        elif movable(obj, prs):
            kind = "line" if obj.shape_type == Shape.LINE else "shape"
        if kind:
            counts[kind + "s"] += 1
            if identifier in seen:
                catalog[identifier] = "ambiguous"
            else:
                catalog[identifier] = kind
            seen.add(identifier)
    return dict(counts), catalog, defects


def promised(change):
    result = {str(x["id"]): "picture" for x in change.get("pictures", ())}

    def add(element):
        typ = element.get("type")
        if typ in {"shape", "line", "table", "chart", "group"}:
            result[str(element["id"])] = typ
        for item in element.get("children", []):
            add(item)

    for item in change.get("native", ()):
        add(item["element"])
    return result


def visual_plan(page, folder=None):
    if "object_plan" in page:
        return page["object_plan"]
    # Older inventories did not record the visual brief. Look at the original pixels too.
    info = {
        "parts": requested(
            {
                "elements": [
                    *page.get("declared_assets", []),
                    *page.get("data_objects", []),
                ]
            }
        )
    }
    if folder:
        source = child(folder, page["id"] + "/original.png")
        if not source.is_file():
            source = child(folder, page["source"])
        if sha(source) != page["sha256"]:
            raise ValueError(page["id"] + " 的原图已变，不能核对对象范围")
        with Image.open(source) as im:
            info.update(measured(im, page["lines"]))
    return info


def reconcile(plan, change, index, *, text_only=False):
    """An OCR text box cannot satisfy a chart, picture, or process node."""
    misses = []
    kept = []
    if text_only:
        return misses, kept
    mappings = change.get("object_map", {})
    if not isinstance(mappings, dict):
        raise ValueError("object_map 应逐项填写原图编号与成品对象的对应关系")  # noqa: TRY004 - invalid project record
    defaults = {
        str(i.get("source_id", i["id"])): str(i["id"])
        for i in change.get("pictures", [])
    }
    used = {}
    for item in plan.get("parts", []):
        code = item["id"]
        target = item["target"]
        if target == "background" and code not in mappings:
            continue
        decision = mappings.get(code, defaults.get(code, code))
        note = decision.get("keep", "") if isinstance(decision, dict) else ""
        if isinstance(note, str) and len(norm(note)) >= 6 and not item.get("required"):
            kept.append({"id": code, "reason": note, "target": target})
            continue
        name = decision.get("object", "") if isinstance(decision, dict) else decision
        if not isinstance(name, str):
            raise ValueError(f"{code} 的对应对象应为编号，或填写具体保留原因")  # noqa: TRY004 - invalid project record
        actual = index.get(name)
        if target == "background":
            continue
        allowed = {
            "chart": {"chart"},
            "table": {"table"},
            "picture": {"picture", "shape", "group", "chart", "table"},
            "diagram": {"shape", "line", "group"},
        }
        if actual not in allowed[target]:
            misses.append(f"{code} 缺{LABEL[target]}")
        elif name in used and actual in {"picture", "line", "shape"}:
            misses.append(
                f"{code} 和 {used[name]} 共用同一图件，请拆分或逐项说明保留原因"
            )
        else:
            used[name] = code
    if (
        plan.get("possible_charts")
        and not any(p["target"] == "chart" for p in plan.get("parts", []))
        and "chart" not in index.values()
    ):
        reason = mappings.get("_bars", {})
        reason = reason.get("keep", "") if isinstance(reason, dict) else ""
        if len(norm(reason)) < 6:
            misses.append(
                "发现平齐的柱或条，请核对数据图表，若为色块或无原值则说明保留范围"
            )
        else:
            kept.append({"id": "_bars", "reason": reason, "target": "chart"})
    return misses, kept


def source_data_faults(page, slide):
    """Compare data cells/series, even if an object of the right type is present."""
    from skill_graphics import has_values

    expected = [x for x in page.get("data_objects", []) if has_values(x)]
    if not expected:
        return []
    objects = {key(x): x for x in shapes(slide.shapes)}
    problems = []
    for item in expected:
        identifier = item["id"]
        obj = objects.get(identifier)
        if obj is None:
            continue
        if item["kind"] == "table" and obj.has_table:
            rows = [[str(c) for c in row] for row in item["rows"]]
            if rows != signature(obj)["cells"]:
                problems.append(identifier + " 表格内容与已核实的原始行列不一致")
        if item["kind"] == "chart" and obj.has_chart:
            values = {
                "categories": [str(x) for x in item["categories"]],
                "series": [
                    {"name": x["name"], "values": x["values"]} for x in item["series"]
                ],
            }
            if values != signature(obj):
                problems.append(identifier + " 图表类别、数值或系列与原数据不一致")
    return problems


def pure_scenery(plan, change):
    """A continuous backdrop may remain intact on a page without information graphics."""
    value = change.get("object_map", {}).get("_background")
    reason = value.get("keep", "") if isinstance(value, dict) else ""
    if (
        not isinstance(reason, str)
        or len(norm(reason)) < 6
        or any(p["target"] != "background" for p in plan.get("parts", []))
        or plan.get("possible_charts")
    ):
        return None
    return {"id": "_background", "target": "background", "reason": reason}


def assess(page, change, counts, catalog, plan, *, text_only=False):
    problems, kept = reconcile(plan, change, catalog, text_only=text_only)
    graphic_count = sum(
        counts[k] for k in ("pictures", "charts", "tables", "shapes", "lines")
    )
    has_text = bool(counts["texts"])
    expected = any(x["target"] != "background" for x in plan.get("parts", []))
    if text_only and not has_text:
        problems.append("未找到独立文字")
    elif not text_only:
        scenery = pure_scenery(plan, change)
        if not has_text and not graphic_count:
            problems.append("没有可编辑对象")
        elif not graphic_count and scenery:
            kept.append(scenery)
        elif not graphic_count and (expected or plan.get("visual_evidence")):
            problems.append("图件仍在背景里，本页只有文字可改")
        elif (
            not graphic_count
            and "visual_evidence" not in plan
            and counts["backgrounds"]
        ):
            problems.append("只有文字和整页底图，需对照原图检查漏拆图件")
        if (
            not has_text
            and page.get("lines")
            and not (counts["tables"] or counts["charts"])
        ):
            problems.append("原图有文字但未找到可编辑文字")
    data = [x["id"] for x in plan.get("parts", []) if x["target"] in {"chart", "table"}]
    return {
        "id": page["id"],
        "counts": counts,
        "text_only": has_text and not graphic_count,
        "data_to_check": data,
        "retained": kept,
        "issues": problems,
    }


def preflight(project, inventory, changes):
    if inventory.get("scope") == "text_only":
        return
    missing = []
    for page in inventory["pages"]:
        change = changes["pages"][page["id"]]
        index = promised(change)
        plan = visual_plan(page, project)
        issues, _ = reconcile(plan, change, index)
        if not index and plan.get("visual_evidence") and not pure_scenery(plan, change):
            issues.append("只有文字，未拆图件")
        if issues:
            missing.append(page["id"] + " " + "、".join(issues[:4]))
    if missing:
        raise ValueError(
            "制作前发现漏拆对象。请对照原图与 object-plan.json，在 decisions.json 补 pictures、native 和 object_map。"
            + " / ".join(missing[:12])
        )


def report(deck, inventory=None, changes=None, folder=None):
    prs = deck if hasattr(deck, "slides") else Presentation(deck)
    scope = (inventory or {}).get("scope", "objects")
    text_only = scope == "text_only"
    source = (inventory or {}).get("pages", [])
    if inventory is not None and len(source) != len(prs.slides):
        raise ValueError("对象核对清单与成品页数不同")
    totals = Counter()
    rows = []
    errors = []
    for i, slide in enumerate(prs.slides, 1):
        page = source[i - 1] if source else {"id": f"s{i:02}"}
        pid = page["id"]
        change = (changes or {}).get("pages", {}).get(pid, {})
        plan = visual_plan(page, folder) if source else {}
        counts, index, faults = read_slide(slide, prs)
        if not text_only and not faults:
            faults.extend(source_data_faults(page, slide))
        row = assess(page, change, counts, index, plan, text_only=text_only)
        from skill_picture_checks import crop_warnings
        from skill_stability import risks

        row["typography_review"] = risks(slide)
        row["crop_warnings"] = crop_warnings(slide, prs)
        if counts["backgrounds"] and counts["pictures"]:
            from skill_residue import inspect_plate

            row["residue"] = inspect_plate(slide, prs)
        from skill_native import details

        formulas = [
            key(o) for o in shapes(slide.shapes) if o.has_text_frame and details(o)
        ]
        if formulas:
            row["office_math"] = formulas
        retained_art = [
            {"id": p["id"], "text": p["lettering"]}
            for p in change.get("pictures", [])
            if p.get("lettering")
        ]
        if retained_art:
            row["lettering_images"] = retained_art
        fallback = [
            n["element"]["id"]
            for n in change.get("native", [])
            if n["element"].get("formula") and n["element"]["id"] not in formulas
        ]
        if fallback:
            row["literal_formulas"] = fallback
        for k, kind in promised(change).items():
            if index.get(k) != kind:
                faults.append(k + " 未在成品中找到对应的独立对象")
        row["issues"] += faults
        totals.update(counts)
        rows.append(row)
        if row["issues"]:
            errors.append(pid + " " + "、".join(row["issues"]))
    only = [r["id"] for r in rows if r["text_only"]]
    retained = [r["id"] for r in rows if r["retained"]]
    if len(only) == len(rows) and retained and not text_only and not errors:
        errors.append(
            "整套只有文字可改，无法按完整图文还原发布。请核对可分离对象和实际交付范围。"
        )
    status = (
        "text_only"
        if len(only) == len(rows) and rows
        else "image_only"
        if not sum(totals[k] for k in TYPES if k not in {"groups", "backgrounds"})
        else "partial"
        if errors or retained
        else "objects_found"
    )
    return {
        "status": status,
        "scope": scope,
        "pages": rows,
        "totals": dict(totals),
        "residue_review": [
            r["id"] for r in rows if r.get("residue", {}).get("status") == "review"
        ],
        "crop_review": [
            {"page": r["id"], **w} for r in rows for w in r["crop_warnings"]
        ],
        "text_only_pages": only,
        "retained_pages": retained,
        "errors": errors,
        "ok": not errors,
        "source_checked": bool(source),
        "next": "逐页补全缺少的图件、形状及原生表图，核对保留项后重新试改。"
        if errors
        else "逐项告知用户哪些可以换图、改数据以及哪些保留为背景。结构清点仍需配合原图对照和试改。",
    }


def from_candidate(folder, deck=None):
    root = Path(folder).resolve()
    return report(
        deck if deck is not None else root / "candidate.pptx",
        get(root / "inventory.json"),
        get(root / "decisions.json"),
        root,
    )


def audit(a):
    specs = changes = folder = None
    if a.spec and a.project:
        raise ValueError("--spec 与 --project 只选一项")
    if a.spec:
        slides = get(a.spec)["slides"]
        specs = {
            "pages": [
                {
                    "id": f"s{i:02}",
                    "object_plan": {"parts": requested(x)},
                    "data_objects": [
                        e
                        for e in x.get("elements", [])
                        if e.get("kind") in {"table", "chart"}
                    ],
                }
                for i, x in enumerate(slides, 1)
            ]
        }
    elif a.project:
        from pro_scan import verified

        folder = a.project.resolve()
        specs, changes = verified(folder)
    data = report(a.source, specs, changes, folder)
    if a.out:
        if a.out.exists() or a.out.is_symlink() or a.out.suffix.lower() != ".json":
            raise ValueError("请为对象报告选择新的 .json 文件名")
        write(a.out, data)
    return data


def shape_movers(container, prs):
    for obj in container:
        if obj.shape_type == Shape.GROUP:
            if (
                key(obj).startswith("linked-shape")
                and obj.width * obj.height < 0.8 * prs.slide_width * prs.slide_height
            ):
                yield obj
            else:
                yield from shape_movers(obj.shapes, prs)
        elif movable(obj, prs):
            yield obj
