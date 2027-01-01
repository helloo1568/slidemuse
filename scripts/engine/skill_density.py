"""Editorial targets guide new writing. Never truncate, delete, or replace approved text."""

from __future__ import annotations

import re

GENRES = {
    "greeting": r"寄语|新春致辞|祝词|贺[词卡辞]|祝福语|贺岁词|贺年|greeting card",
    "journal": r"手记|日记|札记|随笔|散文|游记|旅行笔记|journal|diary",
    "portfolio": r"作品集|作品展示|设计展示|作品赏析|品牌展示|portfolio",
}
GENRE_NOTE = {
    "greeting": "让寄语与当页场景相互呼应，完整保留每一句祝福和分行。",
    "journal": "保留叙述者、具体细节和原有语气，每段文字与相应场景放在一起。",
    "portfolio": "将设计说明贴近对应局部，读者应能从原文看懂选择、方法或效果。",
}


def genre_for(spec, page, mode, structural, rows):
    """A contextual genre can preserve intentional short prose, never thin a report."""
    if structural or mode.get("mode", "report") != "report":
        return None

    def context(obj):
        return "。".join(
            str(obj.get(k, ""))
            for k in ("purpose", "content_authorization", "title", "topic")
        )

    genre = page.get("genre", spec.get("genre"))
    if genre and (not isinstance(genre, str) or genre not in GENRES):
        return None
    purpose = context(spec) + "。" + context(page)
    if re.search(
        r"汇报|分析|答辩|研究|课件|报告|述职|路演|详实|数据密度|信息密度|调研|教学|竞赛|商业计划",
        purpose,
    ):
        return None
    if not genre:
        return None
    # If the project was only identified by its sample, a page still needs
    # a matching genre and an actual description of the intended text.
    if not purpose.strip("。 ") or not str(spec.get("purpose", "")).strip():
        style = spec.get("style")
        purpose += "。" + str(
            style.get("visual_spec", "") if isinstance(style, dict) else ""
        )
    if not re.search(GENRES[genre], purpose, re.IGNORECASE):
        return None
    if genre in ("journal", "greeting"):
        for row in rows:
            if (
                row["role"] == "label"
                and re.search(r"[，,。！？!?；;]$", row["text"])
                and len(row["text"]) >= 4
            ):
                row["role"] = "body"
    return genre


def genre_profile(body, mode):
    from pro_words import BODY, VAGUE, units

    actual = [
        r
        for r in body
        if r["role"] in BODY
        and not VAGUE.search(r["text"])
        and not r["text"].endswith(("？", "?"))
        and units(r["text"])
    ]
    joined = "".join(r["text"] for r in actual)
    issues = []
    if not joined:
        issues.append("请保留本页上实际可读的原句，不能只列标题、色名或标签。")
    elif mode == "portfolio" and not any(
        (r["role"] in {"reason", "action", "evidence"} and units(r["text"]) >= 8)
        or (
            units(r["text"]) >= 8
            and re.search(
                r"因为|为了|保留|使|所以|便于|通过|衬托|避免|呼应|对比|组合|突出|方便|加入|沿用|采用|强调|形成|让|以便|用于|作为|搭配|because|so that|allows?|uses?",
                r["text"],
                re.IGNORECASE,
            )
        )
        for r in actual
    ):
        issues.append(
            "作品说明需要讲清一处具体设计选择、组合方法或实际效果，不能只列色名。"
        )
    return {
        "mode": mode,
        "body_units": units(joined),
        "body_ids": [r["id"] for r in actual],
        "han_characters": len(re.findall(r"[\u3400-\u9fff]", joined)),
        "statements": len([t for t in re.split(r"[。！？!?；;]", joined) if t.strip()]),
    }, issues


# (recommended range, safeguard for distinctly incomplete material)
# These units are for visible, different statements. Labels, values and notes don't count.
BUDGETS = {
    ("reading", False): (150, 190, 120),
    ("reading", True): (130, 165, 105),
    ("talk", False): (110, 145, 90),
    ("talk", True): (100, 130, 80),
}
DETAILED = {
    ("reading", False): (180, 240, 120),
    ("reading", True): (155, 200, 120),
    ("talk", False): (130, 175, 120),
    ("talk", True): (125, 165, 120),
}


def target(purpose, graphic, detail=False):
    lower, upper, minimum = (DETAILED if detail else BUDGETS)[purpose, bool(graphic)]
    return {
        "level": "detailed" if detail else "balanced",
        "purpose": purpose,
        "graphic": bool(graphic),
        "target": [lower, upper],
        "minimum": minimum,
    }


def decide(spec, page, purpose):
    mode = page.get("density", spec.get("density", {}))
    layout = page.get("layout", {})
    setting = spec.get("layout", {})
    ratios = layout.get("figure_ratios", setting.get("figure_ratios", []))
    plan = page.get("visual_plan", {})
    picture = bool(
        page.get("visual_materials")
        or len(ratios or []) >= 3
        or (
            isinstance(plan, dict)
            and plan.get("kind") in {"evidence", "mechanism", "structure", "spatial"}
        )
        or any(
            isinstance(e, dict) and e.get("kind") in {"chart", "table"}
            for e in page.get("elements", [])
        )
    )
    return target(purpose, picture, mode.get("mode") == "detailed")


def advice(facts, budget, body):
    from pro_words import BODY, units

    visible = sum(units(row["text"]) for row in body if row["role"] in BODY)
    effective = facts["body_units"]
    count = max(visible, effective)
    lower, upper = budget["target"]
    excess = max(0, count - upper)
    short = max(0, lower - effective)
    msg = ""
    if excess:
        msg = (
            f"正文约 {count} 个计量单位，超出本页建议上沿约 {excess}。先合并重复判断，删去铺垫和第二个同类例子，"
            "保留比较基准、关键数字、条件与结论。已确认的原句不改写，必要时按意思拆页。"
        )
    result = {**budget, "visible_units": visible, "over_by": excess}
    if short:
        result["under_by"] = short
        msg += (
            f"有效正文 {effective}，比建议下沿少 {short}。"
            "检查是否只剩图题和数值。按材料补清条件、计算依据或结果的影响，"
            "在图中就近安排正文。已讲清的页面可以短些，不填空话。"
        )
    return {**result, "advice": msg}


def summarize(slides):
    """Differentiate real copy from occupied space, without padding short pages."""
    below, above, pages = [], [], []
    for slide in slides:
        facts = slide.get("text_density") or {}
        budget = facts.get("budget")
        if not budget or facts.get("mode") != "report":
            continue
        key = slide["id"]
        pages.append(facts["body_units"])
        if facts["body_units"] < budget["target"][0]:
            below.append(key)
        if budget["over_by"]:
            above.append(key)
    widespread = len(below) >= 3 and 2 * len(below) > len(pages)
    result = {
        "body_pages": len(pages),
        "mean_effective_units": round(sum(pages) / len(pages), 1) if pages else None,
        "below": below,
        "above": above,
        "mostly_below": widespread,
    }
    if widespread:
        result["advice"] = (
            f"{len(pages)} 张正文页有 {len(below)} 张低于建议范围。"
            "先确认用途和事实是否齐全。国赛、路演或艺术字不代表只要短句。"
            "先把关键依据、条件和影响放回图中，避免全稿只剩大图和两行图注。"
            "原文已确认时保留原句。"
        )
    return result


def audit(slide, body):
    from pro_words import units

    budget = slide.get("text_density", {}).get("budget")
    if not budget:
        return None
    lower, upper = budget["target"]
    count = sum(units(row["text"]) for row, _ in body)
    return {
        "observed_units": count,
        "target": [lower, upper],
        "over_by": max(0, count - upper),
        **({"under_by": lower - count} if count < lower else {}),
    }


def density(a):
    if a.draft is None:
        return {
            **target(a.purpose, a.with_figure, a.detailed),
            "unit": "正文汉字，英文每词折算两单位。只计算不同的完整陈述。",
            "guidance": "正文先说一个判断，再用一至两组事实和解释说清依据。图上的字要能读完，够用就停，不为凑数补段落。",
        }
    from pro_common import get
    from pro_content import validate
    from skill_pilot import placement

    result = validate(get(a.draft))
    summary = summarize(result["slides"])
    pages = []
    for s in result["slides"]:
        info = s["text_density"]
        pages.append(
            {
                "id": s["id"],
                "body_units": info["body_units"],
                "statements": info["statements"],
                "mode": info["mode"],
                "budget": info.get("budget"),
                "state": s.get("layout", {}).get("state"),
                "placement": placement(s),
            }
        )
    return {
        "ok": result["ok"],
        "pages": pages,
        "summary": summary,
        "review": [
            p["id"]
            for p in pages
            if p["id"] in summary["below"] or p["id"] in summary["above"]
        ],
        "errors": result["errors"],
        "automatic_edits": 0,
    }
