"""Reference motifs are local, optional geometry preferences, never a page template."""

from __future__ import annotations

import re

MOTIFS = {
    "arc": r"大圆弧|弧形(?:排版|图框|分割|切图|构图|边界)|弧面分隔",
    "wave": r"曲线分割|波浪(?:切图|分界|构图)|波形分割",
    "lens": r"圆形(?:视窗|取景|主图|图框|裁切|排版|构图)|圆窗|圆形或环形",
    "rings": r"环形(?:排版|节点|构图|图框|或弧形)|圆环(?:节点|构图|图序)|连环图",
    "insets": r"圆形(?:小窗|放大窗|局部)|主图带小圆",
    "gallery": r"四联图|四联画|四图横排|一行四图|四套格子|一排四格|横排组图",
    "grid": r"四宫格|(?<!一排)四格(?:图|排列|排版|布局)?|四套格子|[两二2]行[两二2]列|2\s*[x×]\s*2\s*(?:图|宫格|网格|grid)",
}
NEGATION = re.compile(r"不要|不使用|不用|不做|避免|禁止|排除|去掉|拒绝|别用|取消")
MULTI = {"gallery", "grid", "rings", "insets"}
FAMILY = {
    "arc": "curve",
    "wave": "curve",
    "lens": "round",
    "insets": "detail",
    "rings": "nodes",
    "gallery": "row",
    "grid": "matrix",
    "sequence": "strip",
    "panorama": "strip",
    "timeline": "strip",
    "cut": "subject",
    "macro": "subject",
    "diagram": "explain",
    "locator": "explain",
    "spread": "pair",
    "compare": "pair",
}


def preferences(style):
    if not isinstance(style, dict):
        return [], []
    explicit = style.get("motifs", [])
    wanted = [k for k in MOTIFS if isinstance(explicit, list) and k in explicit]
    blocked = set()
    for source in ("authorization", "visual_spec"):
        for clause in re.split(r"[，,。；;\n]|但是|改用", str(style.get(source, ""))):
            for name, pattern in MOTIFS.items():
                match = re.search(pattern, clause, re.IGNORECASE)
                if match:
                    if NEGATION.search(clause[: match.start()]):
                        blocked.add(name)
                    elif name not in wanted:
                        wanted.append(name)
            if re.search(
                r"(?:不要|不用|禁用|避免|取消|不使用)(?:任何|所有)?(?:圆形|圆框|圆窗)",
                clause,
            ):
                blocked.update({"lens", "rings", "insets"})
    return [k for k in wanted if k not in blocked], sorted(blocked)


def scenes(page, slide):
    """Keep shot identities tied to the approved objects. Parts alone do not imply shots."""
    plan = slide.get("visual_plan") or {}
    parts = plan.get("parts") or []
    keys = [p.get("id") for p in parts]
    valid = {
        r["id"]
        for r in slide.get("items", [])
        if r["role"] not in {"title", "source", "unit"}
    }
    if (
        len(parts) not in (3, 4)
        or not all(keys)
        or len(set(keys)) != len(keys)
        or len({str(p.get("draw", "")).strip() for p in parts}) != len(parts)
        or not all(
            str(p.get("draw", "")).strip() and valid.intersection(p.get("refs", []))
            for p in parts
        )
    ):
        return []
    if "scene_sequence" in page:
        return keys if page["scene_sequence"] == keys else []
    if plan.get("kind") not in {"process", "timeline"}:
        return []
    if len({tuple(sorted(p["refs"])) for p in parts}) != len(parts):
        return []
    return keys


def profile(spec, page, slide):
    plan = slide.get("visual_plan") or {}
    kind = plan.get("kind")
    if kind not in {"process", "timeline", "spatial", "structure", "mechanism"}:
        return {}
    wanted, blocked = preferences(spec.get("style"))
    sequence = scenes(page, slide)
    if not sequence and "rings" in wanted and "lens" not in wanted + blocked:
        wanted.append("lens")
    if not (wanted or blocked or sequence):
        return {}
    return {"preferred": wanted, "exclude": blocked, "shots": sequence, "kind": kind}


def compatible(p, layout):
    """Use the same feasibility test before selection and after final text adjustments."""
    zones = layout.get("zones") or []
    if (
        not p
        or len(zones) != 1
        or layout["flow"] in {"text", "pair", "essay", "aligned"}
    ):
        return []
    _, _, w, h = zones[0]
    n, kind = len(p["shots"]), p["kind"]
    options = []
    if n in (3, 4):
        tile = (w - 12 * (n - 1)) / n
        if tile >= 135 and h >= 115 and 0.7 <= tile / h <= 2.2:
            if kind in {"process", "timeline"} and min(tile, h) >= 135:
                options.append("rings")
            options.append("gallery")
        if n == 4 and min(w, h) >= 265 and 0.68 <= w / h <= 1.65:
            options.append("grid")
        if n == 3 and min(w, h) >= 275 and w / h <= 1.6 and kind != "timeline":
            options.append("insets")
    elif (
        kind not in {"timeline", "process"}
        and min(w, h) >= 195
        and 0.55 <= w / h <= 1.8
    ):
        if layout["flow"] == "focus":
            options.append("lens")
        else:
            options.extend(["arc", "wave"])
            if 0.8 <= w / h <= 1.25:
                options.append("lens")
    return [k for k in options if k not in p["exclude"]]
