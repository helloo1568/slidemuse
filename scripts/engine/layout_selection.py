"""Choose a layout from fully measured pages, without leaving the current process.

First eliminate unreadable combinations when a better fit exists. Then apply
framing, cross-page diversity and the score. Keep measurements unrounded
until selection is complete, including when breaking close ties.
"""

from statistics import median

from pro_compose import FLOWS
from skill_framing import MULTI, compatible
from skill_reading import PROSE


def affinity(flow, kind, groups, cover):
    if cover:
        return 0.58 if flow == "hero" else 0
    matches = {
        "overview": {"frieze": 0.6, "essay": 0.44, "panorama": 0.36},
        "comparison": {"pair": 0.89, "focus": 0.30, "columns": 0.25, "essay": 0.24},
        "process": {"frieze": 0.56, "essay": 0.47, "crossing": 0.31, "panorama": 0.15},
        "timeline": {"frieze": 0.81, "panorama": 0.46, "crossing": 0.36, "essay": 0.28},
        "mechanism": {"focus": 0.81, "side": 0.22, "portrait": 0.13},
        "spatial": {"focus": 0.54, "portrait": 0.36},
        "structure": {"focus": 0.52, "side": 0.30},
        "evidence": {"pair": 0.32, "side": 0.30},
        "closing": {"panorama": 0.57, "crossing": 0.33, "focus": 0.22},
    }
    return matches.get(kind, {}).get(flow, 0) + (
        0.13 if flow == "essay" and groups == 3 else 0
    )


def sequence(flow, placement, recent):
    """Penalize repeated composition, including mirrored variations of the same structure."""
    family = FLOWS[flow][1]
    amount = 0.0
    for i, layout in enumerate(reversed(recent[-5:])):
        if layout.get("flow") not in FLOWS:
            continue
        if FLOWS[layout["flow"]][1] == family:
            amount += (1.75, 0.71, 0.39, 0.24, 0.14)[i]
            if flow == layout["flow"]:
                amount += 0.38 / (1 + i)
        if family == "side" and layout.get("art_side") == placement:
            amount += 0.22 / (1 + i)
    return amount


def diversify(result, candidates, recent, avoid):
    """Prevent ABAB mirrors and long runs of identical scale when a good fit exists."""
    history = [r for r in recent[-4:] if not r.get("fixed")]
    family = result["family"]
    if len(history) < 2:
        return result
    repeated = sum(r.get("family") == family for r in history) >= 2
    scale = all(
        abs(r.get("art_share", -1) - result["art_share"]) < 0.035 for r in history[-2:]
    )
    if not repeated and not scale:
        return result
    rank = next((r[1] for r, c in candidates if c is result), None)
    if rank is None:
        return result
    alternatives = [
        (r, c)
        for r, c in candidates
        if c["fits"]
        and not c["fixed"]
        and c["family"] not in (avoid or ())
        and c["family"] not in (family, history[-1].get("family"))
        and c["body_pt"] >= result["body_pt"]
        and c["title_pt"] >= result["title_pt"] - 1
        and c["art_fit"] >= max(0.48, result["art_fit"] - 0.08)
        and c["visible_art_share"] >= 0.88 * result["visible_art_share"]
        and r[1] >= rank - 0.62
        and (repeated or abs(c["art_share"] - result["art_share"]) > 0.06)
    ]
    return max(alternatives, key=lambda p: p[0])[1] if alternatives else result


def alignment_cost(boxes, kind, flow, zones, ratios, recent, em, ts):
    # Only soften scores. Existing geometry, exact user requests and fit checks take priority.
    cost = 0.0
    for b in boxes:
        lines = b.get("lines", [])
        if not lines:
            continue
        if b["role"] == "subheading" and len(lines) > 1:
            cost += 0.47
        if b["role"] == "title":
            if len(lines) > 1 and len(lines[-1].strip()) <= 2:
                cost += 0.38
            continue
        if b["role"] in ("source", "label", "unit"):
            continue
        if len(lines) >= 3 and b["w"] / max(1, b["pt"]) < 10:
            cost += 0.42
        if len(lines) > 1 and len(lines[-1].strip()) == 1:
            cost += 0.09
    if ratios and len(zones) == len(ratios) and len(ratios) > 1:
        cost -= 0.32
    if kind in ("timeline", "process") and flow in ("frieze", "aligned"):
        cost -= 0.48
    if kind == "comparison" and flow in ("pair", "aligned"):
        cost -= 0.52
    if kind in ("mechanism", "spatial", "structure") and flow == "focus":
        cost -= 0.38
    recent_body = [
        p["body_pt"]
        for p in recent[-3:]
        if p.get("body_pt") and p["body_pt"] <= 23 and p.get("title_pt", 0) <= 49
    ]
    if recent_body:
        cost += min(0.32, 0.08 * abs(em - median(recent_body)))
    if ts < em * 1.45:
        cost += 0.26
    return cost


def preferred(candidates, avoid, recent):
    """Drop optional layouts if unavailable, narrower than readable or already previewed."""
    normal = [i for i, c in enumerate(candidates) if not c.get("panel")]
    largest = max((c["body_pt"] for c in candidates if c["fits"]), default=0)
    keep = []
    for i, c in enumerate(candidates):
        panel = c.get("panel")
        if not panel or not c["fits"] or c["body_pt"] < largest or c["family"] in avoid:
            continue
        kind = panel.get("family", panel["kind"])
        if panel.get("automatic") and any(panel_family(c) == kind for c in recent[-3:]):
            continue
        if panel.get("groups") and recent and panel_family(recent[-1]) == kind:
            continue
        if any(
            b["role"] not in {"label", "unit", "source", "title", "subheading"}
            and b["w"] < 10 * b["pt"]
            for b in c["boxes"]
        ):
            continue
        keep.append(i)
    return keep or normal


def reading_limits(boxes, flow, ratios, fill, painted, cover):
    """Only column equality and line counts up to five matter, even in uneven columns."""
    text = [b for b in boxes if b["role"] in PROSE]
    narrow = [b for b in text if b["w"] < 18 * b["pt"] and len(b["lines"]) >= 4]
    columns = {b["x"] for b in text if b["w"] < 350}
    crowded = len(columns) >= 3 and (
        len(narrow) >= 2 or any(len(b["lines"]) >= 5 for b in narrow)
    )
    crowded |= any(b["w"] < 12 * b["pt"] and len(b["lines"]) >= 5 for b in text)
    crowded |= any(b["role"] == "subheading" and len(b["lines"]) > 1 for b in boxes)
    # With several figures and a single band, avoid the appearance of unrelated
    # thumbnails centered above three or four very narrow paragraphs.
    if ratios and flow in {"frieze", "panorama", "essay", "aligned"}:
        crowded |= bool(narrow and len(ratios) != len(columns) and len(columns) >= 3)
    small = bool(ratios) and (fill < 0.49 or painted < (0.16 if cover else 0.115))
    return crowded, small


def admissible(measures, limits, fixed):
    """Trim only when a readable alternative actually fits; preserve explicit settings."""
    if fixed:
        return None
    valid = [i for i, r in enumerate(measures) if r["fits"]]
    if not valid:
        return None
    # Do not shrink everything to gain a marginally wider column.
    floor = max(measures[i]["body_pt"] for i in valid) - 2
    pool = [i for i in valid if measures[i]["body_pt"] >= floor]
    both = [i for i in pool if not any(limits[i])]
    if both:
        return both
    return (
        [i for i in pool if not limits[i][0]]
        or [i for i in pool if not limits[i][1]]
        or None
    )


def prefer_readable_figures(measures, keep, avoid):
    """Do not lose two points to the recent-page score on illustrated report pages."""
    if not keep:
        return keep

    # When filling the 2nd to 4th preview, preserve available structural choices.
    # For the full page compare across all geometries that passed the reading checks.
    def key(m):
        return m["family"] if avoid else None

    best = {}
    for i in keep:
        m = measures[i]
        size, area = m["body_pt"], m["_area"] * m["_fill"]
        best[key(m)] = max(best.get(key(m), (0, 0)), (size, area))
    preferred = []
    for i in keep:
        m = measures[i]
        size, area = best[key(m)]
        # A small illustration can be a side effect of the sequencing score.
        # Reject a loss of over 40% if equal-sized text and a larger image fit.
        if m["_area"] * m["_fill"] < min(0.18, 0.60 * area):
            continue
        if m["body_pt"] >= size or (
            m["body_pt"] >= size - 1 and area < 0.85 * m["_area"] * m["_fill"]
        ):
            preferred.append(i)
    return preferred


def varied_pool(measures, recent, avoid):
    """Keep usable fits. Exclude a third repeat or ABAB only where another family fits."""

    history = []
    for p in reversed(recent[-4:]):
        if not p.get("fits") or p.get("fixed") or p.get("structural"):
            break
        history.append(p["family"])
    blocked = set()
    if len(history) >= 2 and history[0] == history[1]:
        blocked.add(history[0])
    if len(history) >= 3 and history[0] == history[2] != history[1]:
        blocked.update(history[:2])
    if not blocked and not avoid:
        return None
    fits = [i for i, m in enumerate(measures) if m["fits"]]
    if not fits:
        return None
    largest = max(measures[i]["body_pt"] for i in fits)
    # Never buy variety with illegible copy or a vanishing illustration.
    fits = [
        i
        for i in fits
        if measures[i]["body_pt"] >= largest - 1
        and (
            measures[i]["_edge"] is None
            or (
                measures[i]["_area"] * measures[i]["_fill"] >= 0.115
                and measures[i]["_fill"] >= 0.49
            )
        )
    ]

    def keep(skip):
        return [i for i in fits if measures[i]["family"] not in skip]

    return keep(blocked.union(avoid)) or (keep(blocked) if blocked else None)


def framing_pool(candidates, pool, p, recent):
    """Narrow readable choices only. Final selection still compares all surviving layouts."""
    if not p or not (p["preferred"] or p["shots"]):
        return None
    ids = [i for i in (pool or range(len(candidates))) if candidates[i]["fits"]]
    if not ids:
        return None
    largest = max(c["body_pt"] for c in candidates if c["fits"])
    available = {}
    for i in ids:
        c = candidates[i]
        if c["body_pt"] < largest or c["art_share"] < 0.14:
            continue
        for k in compatible(p, c):
            if k in p["preferred"] or (p["shots"] and k in MULTI):
                available.setdefault(k, []).append(i)
    if not available:
        return None
    # Prefer an unused framing for another page with the same number of scenes.
    used = [
        q.get("framing", {}).get("target")
        for q in recent
        if len(q.get("framing", {}).get("shots", [])) == len(p["shots"])
    ]

    def cost(k):
        # Sequence and comparison retain their reading order independent of writing style.
        order = {
            "timeline": ("rings", "gallery", "grid"),
            "process": ("grid", "insets", "gallery", "rings"),
            "spatial": ("gallery", "grid", "insets", "lens", "arc", "wave"),
        }.get(p["kind"], ("arc", "lens", "wave", "gallery", "grid", "insets"))
        return (
            k not in p["preferred"],
            used.count(k),
            bool(used and used[-1] == k),
            order.index(k) if k in order else len(order),
        )

    target = min(available, key=cost)
    p["target"] = target
    if target == "lens":
        central = [i for i in available[target] if candidates[i]["flow"] == "focus"]
        if central:
            return central
    return available[target]


def panel_family(layout):
    panel = layout.get("panel", {})
    return panel.get("family", panel.get("kind"))


def score_layout(
    *,
    kind,
    groups,
    cover,
    picture,
    heading_compact,
    height,
    min_body,
    min_title,
    ratios,
    layout,
    placement,
    em,
    ts,
    load,
    frac,
    fill,
    edge,
    main_lines,
    fail,
    ratio,
    balance,
    zones,
    boxes,
    recent,
):
    painted = frac * fill
    # Prefer comfortable sizes, large original illustrations and a clear reading order.
    target_area = 0.43 if cover or picture else 0.31
    if layout == "focus":
        target_area = 0.16
    if layout == "pair":
        target_area = 0.22
    if layout == "crossing":
        target_area = 0.25
    score = (
        0.22 * (em - min_body)
        + 0.029 * (ts - min_title)
        - abs(load - (0.65 if cover else 0.89)) * 2.2
        - abs(frac - target_area) * 4.4
        - max(0, 0.205 - frac) * 6
        - max(0, main_lines - 1) * (0.16 if cover else 0.85)
        - balance / height
        + affinity(layout, kind, len(groups), cover)
        + (0.24 if layout == "portrait" and (heading_compact or cover) else 0)
        - (0.8 if layout == "columns" and picture else 0)
        - sequence(layout, placement, recent)
        - (1 - fill) * (2 if cover else 2.75)
        - (
            max(0, (0.33 if cover else 0.185) - painted) * (9 if cover else 5)
            if ratios
            else 0
        )
        - (max(0, 54 - edge) / 25 if edge else 0)
    )
    score -= alignment_cost(boxes, kind, layout, zones, ratios, recent, em, ts)
    fits = ratio <= 1.0001 and not fail
    return (
        fits,
        score
        if fits
        else -max(0, ratio - 1) - (1.2 if fail and ratio <= 1 else 0) + 0.01 * score,
    )


def best(options, recent, avoid, ratios, fixed):
    candidates = [(c["_rank"], c) for c in options]
    rank, result = max(candidates, key=lambda x: x[0])
    if (
        not fixed
        and recent
        and result["fits"]
        and recent[-1].get("family") == result["family"]
    ):
        # Repeating the layout is preferable to small type, an unusable figure or an orphan heading.
        fresh_choices = [
            (r, c)
            for r, c in candidates
            if c["fits"]
            and c["family"] != result["family"]
            and c["body_pt"] >= result["body_pt"] - 1
            and c["art_fit"] >= 0.43
            and r[1] >= rank[1] - 0.72
        ]
        if fresh_choices:
            result = max(fresh_choices, key=lambda x: x[0])[1]
    if avoid and not fixed and result["fits"] and result["family"] in avoid:
        alternate = [
            (r, c)
            for r, c in candidates
            if c["fits"]
            and c["family"] not in avoid
            and c["body_pt"] >= result["body_pt"] - 1
            and c["art_fit"] >= 0.45
            and (
                not ratios
                or c["visible_art_share"] >= 0.75 * result["visible_art_share"]
            )
        ]
        if alternate:
            result = max(alternate, key=lambda x: x[0])[1]
    if not fixed and recent and result["fits"]:
        result = diversify(result, candidates, recent, avoid)
    result["alternatives"] = list(
        dict.fromkeys(
            c["flow"]
            for rank, c in sorted(candidates, key=lambda p: p[0], reverse=True)
            if c["fits"] and c["flow"] != result["flow"]
        )
    )[:3]
    return result


def select(
    candidates,
    recent,
    avoid,
    *,
    fixed,
    structural,
    pattern,
    illustrated,
    framing,
    ratios,
):
    """Select within the requested constraints, keeping fixed geometry intact."""
    if pattern:
        ids = preferred(candidates, avoid, recent)
        if ids:
            candidates = [candidates[i] for i in ids]
        if candidates[0].get("panel"):
            framing = {}
    keep = admissible(candidates, [c["_limits"] for c in candidates], fixed)
    if keep and illustrated:
        keep = prefer_readable_figures(candidates, keep, avoid)
    if keep:
        candidates = [candidates[i] for i in keep]
    if framing:
        pool = varied_pool(candidates, recent, avoid)
        framed = framing_pool(candidates, pool, framing, recent)
        if framed:
            candidates = [candidates[i] for i in framed]
    # Compare the share before centering titles, exactly as at measurement time.
    history = [
        dict(c, art_share=c.get("selection_share", c.get("art_share", -1)))
        for c in recent
    ]
    result = best(candidates, history, avoid, ratios, fixed)
    pool = None if fixed or structural else varied_pool(candidates, recent, avoid)
    if pool and result["family"] not in {candidates[i]["family"] for i in pool}:
        result = best([candidates[i] for i in pool], history, avoid, ratios, fixed)
    for field in ("_limits", "_rank", "_area", "_fill", "_edge"):
        del result[field]
    return result, framing
