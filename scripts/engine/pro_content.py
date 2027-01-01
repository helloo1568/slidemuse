"""Validate the words the audience will actually see, before any image call."""

from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from itertools import pairwise
from pathlib import Path

from pro_common import clean_word, digest, file_state, fresh, get, norm, safe_id, write
from pro_plan import outline, plan_page
from pro_visual import (
    PLAN_VERSION,
    bind_materials,
    key_for,
    material_links,
    plan_for,
    prompt_for,
)
from pro_words import policy, profile

ASK = "把 PDF、论文、报告、书籍、Word、Markdown、图片或文字直接发给我即可。"
BRIEF = {
    "cover",
    "agenda",
    "qa",
    "section-divider",
    "closing",
    "封面",
    "目录",
    "过渡",
    "结束",
}
ROLES = {
    "claim",
    "evidence",
    "reason",
    "action",
    "boundary",
    "source",
    "title",
    "body",
    "label",
    "unit",
    "subheading",
}
SOURCE = re.compile(
    r"(?:数据|资料|图片|图表|图像|素材|插图|信息|数据及图片|参考文献)?(?:来源|出处|引自|摘自|取自|图源|数据出自)\s*[:：丨|·]|(?:数据|资料|图片|图表|信息|素材)来源(?:于|为|自|[\s（(])|(?:^|[\s·|])(?:data\s+|image\s+|photo\s+)?(?:sources?|credits?)\s*[:：]|^(?:参考文献|参考资料|参考来源|图源)[：:\s]|(?:来源于|源自)\s*(?:《|http)",
    re.IGNORECASE,
)
META = re.compile(
    r"^(?:本页|这一页|本张|这里|用(?:一|两|三|四|五|六|七|八|九|十|\d+)[项份组张条]|说明|介绍|展示|列出|给出|通过.*(?:说明|展示|介绍))|(?:数据口径统一|均为官方公开统计|具体见原文|详见附录|待补充|见讲稿)"
)
DIGITS = re.compile(r"(?<!\d)[+\-−]?\d+(?:[.,]\d+)*(?:[%％‰])?")
REASON = re.compile(
    r"说明|意味着|表明|因为|因此|所以|如果|导致|从而|以便|才能|利于|用于|取决|反映|相比|不足以|不能|不等于|仍需|需要|建议|优先|先看|再看|使得|避免|减少|增加|降低|提升|缩短|拉长|决定|区别|影响|转向|限制|关键|瓶颈|难以|衡量|判断|通过|让|保障|只[能有]|才[是可]|带来|[Bb]ecause|[Tt]herefore|[Ww]hich|[Rr]equires|[Ss]uggest|[Mm]eans|[Rr]educes|[Cc]annot"
)


def source_line(value):
    value = unicodedata.normalize("NFKC", str(value))
    compact = re.sub(r"[\u200b-\u200f\ufeff \t]", "", value)
    return bool(
        SOURCE.search(value)
        or SOURCE.search(compact)
        or re.search(
            r"^(?:\[[\d一二三]+\]|[\*注•※·0-9.、]+)?(?:数据及图片|数据|图片|资料|图表|信息|素材|插图)来源(?:$|[：:—《]|(?!(?:分析|构成|分布|分类|调查|管理|说明|统计|概述|有|不|的|与|和))[\u4e00-\u9fff]{2})",
            compact,
        )
        or re.search(
            r"(?:^|[\n·丨|])(?:来源|出处|引自|取自|图源|摘自)(?:$|\s|《|http|[：:—]|(?:国家|中国|[一二12][〇零0-9]))",
            value.strip(),
        )
        or re.search(
            r"(?:^|[·|丨])(?:数据|图表|图片|资料)?(?:来自|引自|取自|摘自|据)(?:《|https?://)|(?:^|[·|丨])(?:参考文献|参考资料|数据出处|图片出处)(?:$|《|[：:—])",
            compact,
        )
        or re.search(
            r"^(?:data\s+|image\s+|photo\s+)?(?:sources?|credits?)\s+(?:https?:|www\.|[A-Z]{2,}\b)",
            value.strip(),
            re.IGNORECASE,
        )
    )


def draw_sources(value):
    return source_line(value) or bool(
        re.search(
            r"(?:标注|注明|写入|写上|印上|列出|显示|加上|附上|标明|添加|注明其|保留)(?:数据|图片|图表|资料)?(?:来源|出处|图源|参考文献|署名)",
            re.sub(
                r"(?:不要|无需|不必|禁止|不再|不)(?:标注|注明|写入|写上|印上|列出|显示|加上|附上|标明|添加|保留)",
                "",
                str(value),
            ),
        )
    )


def contains_source(obj):
    if isinstance(obj, dict):
        return any(contains_source(v) for v in obj.values())
    if isinstance(obj, list):
        return any(contains_source(v) for v in obj)
    return isinstance(obj, str) and source_line(obj)


def numbered(value):
    return DIGITS.findall(norm(value))


def visible_rows(page):
    title = str(page.get("title", "")).strip()
    rows = []
    if title:
        rows.append({"id": "_title", "role": "title", "text": title})
    for idx, item in enumerate(page.get("copy", page.get("elements", []))):
        if isinstance(item, str):
            item = {"id": f"t{idx + 1}", "text": item, "role": "body"}
        if not isinstance(item, dict):
            raise ValueError("上屏文案需要文字或包含 text 的对象")  # noqa: TRY004 - draft format error
        if item.get("kind", "text") != "text":
            continue
        if item.get("confirmation_status") == "unresolved":
            raise ValueError("上屏文字还有未确定项")
        text = item.get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("上屏文字不能为空")
        key = safe_id(item.get("id", f"t{idx + 1}"))
        role = item.get("role", "body")
        role = {
            "结论": "claim",
            "依据": "evidence",
            "证据": "evidence",
            "解释": "reason",
            "影响": "reason",
            "行动": "action",
            "限制": "boundary",
            "来源": "source",
            "标题": "title",
            "小标题": "subheading",
            "副标题": "subheading",
            "subtitle": "subheading",
            "数据口径与来源": "source",
        }.get(role, role)
        rows.append(
            {"id": key, "role": role if role in ROLES else "body", "text": text.strip()}
        )
    for i, val in enumerate(page.get("required_visible_values", [])):
        if not isinstance(val, str) or not val.strip():
            raise ValueError("逐字清单只能写确需上屏的文案")
        if norm(val) not in norm("\n".join(e["text"] for e in rows)):
            rows.append({"id": f"_visible{i + 1}", "role": "label", "text": val})
    if len({e["id"] for e in rows}) != len(rows):
        raise ValueError("文案对象编号有重复")
    return rows


def substance(text):
    without = re.sub(
        r"[0-9.\s,%％‰+−\-—/年月日亿万千百个元件吨条人次米公里辆架列场户台]",
        "",
        norm(text),
    )
    return sum(c.isalnum() for c in without)


def similar(a, b):
    a, b = clean_word(a), clean_word(b)
    if not a or not b:
        return False
    return a == b or SequenceMatcher(None, a, b, autojunk=False).ratio() > 0.88


def attribution(spec):
    policy = spec.get("attribution", {})
    if not isinstance(policy, dict) or set(policy) - {"show", "request"}:
        raise ValueError("attribution 只接受 show 和 request")
    show = policy.get("show", False)
    why = policy.get("request")
    if type(show) is not bool or (
        show
        and (
            not isinstance(why, str)
            or not re.search(
                r"(?:来源|出处|署名|图源|引文|参考文献|参考资料|数据源|引用|sources?|credits?|attribution|citation)",
                why,
                re.IGNORECASE,
            )
            or re.search(
                r"(?:不(?:想|必|需|用|要)?|别|禁止|取消|删(?:掉|除)?|去掉|隐藏|省略|无需).{0,8}(?:来源|出处|署名|脚注|图源|参考|引用)|(?:来源|出处|署名|图源|参考文献).{0,6}(?:不|删|省略|去掉|隐藏|别|免了|取消)|(?:no|without|omit|remove|don.t)\b.{0,16}(?:source|credit|citation|attribution)|[?？]",
                why,
                re.IGNORECASE,
            )
        )
    ):
        raise ValueError("显示来源须记录用户明确要求")
    return show


def validate(spec):
    pages = spec.get("slides")
    if not isinstance(pages, list) or not pages:
        raise ValueError("没有逐页内容")
    permitted = attribution(spec)
    errors = []
    notices = []
    checked = []
    waiting = []
    ids = set()
    reasons = {}
    depicted = {}
    pending = []
    for i, page in enumerate(pages, 1):
        key = safe_id(page.get("id", f"s{i:02}"))
        if key.casefold() == "job":
            raise ValueError("job 为任务清单保留名，请用 s01 等页码")
        if key.casefold() in ids:
            raise ValueError(f"第 {i} 页编号重复")
        ids.add(key.casefold())
        rows = visible_rows(page)
        title = page.get("title", "")
        local = []
        if not isinstance(title, str) or not title.strip():
            local.append("需要可读标题")
        if not permitted:
            for obj in page.get("elements", []):
                if obj.get("kind") in {"table", "chart"}:
                    visible = {
                        k: v
                        for k, v in obj.items()
                        if k
                        in {
                            "data",
                            "labels",
                            "legend",
                            "rows",
                            "series",
                            "title",
                            "categories",
                            "caption",
                            "notes_on_slide",
                        }
                    }
                    if contains_source(visible):
                        local.append("表图内含未要求的来源署名")
            for e in rows:
                if e["role"] == "source" or source_line(e["text"]):
                    local.append(
                        f"{e['id']} 含未要求的来源署名。把出处移到 source_refs，保留日期、单位与适用范围"
                    )
            for field in ("visual_brief", "generation_prompt", "brief"):
                value = str(page.get(field, ""))
                if draw_sources(value):
                    local.append(f"{field} 中有要求绘制来源的指令")
            for left, right in pairwise(rows):
                if (
                    not source_line(left["text"])
                    and not source_line(right["text"])
                    and source_line(left["text"] + right["text"])
                ):
                    local.append("分行文字包含额外署名，请移至内部出处")
        role = page.get("role", "content")
        body = [
            e
            for e in rows
            if e["role"] not in ("source", "unit", "label", "title", "subheading")
            and norm(e["text"]) != norm(title)
        ]
        sentences = [
            e for e in body if substance(e["text"]) >= 5 and not META.search(e["text"])
        ]
        mode = page.get("density", spec.get("density", {}))
        if not isinstance(mode, dict):
            raise ValueError(f"{key} 的 density 需要对象")  # noqa: TRY004 - draft format error
        from skill_density import GENRES, genre_for

        genre = genre_for(spec, page, mode, role in BRIEF, rows)
        if genre:
            body = [
                e
                for e in rows
                if e["role"] not in ("source", "unit", "label", "title", "subheading")
                and norm(e["text"]) != norm(title)
            ]
            sentences = [
                e
                for e in body
                if substance(e["text"]) >= 5 and not META.search(e["text"])
            ]
        text_mode, mode_errors = policy(mode, role in BRIEF)
        text_mode = genre or text_mode
        local.extend(mode_errors)
        brief = text_mode in {"brief", "structure"} or text_mode in GENRES
        reason = [
            e
            for e in sentences
            if e["role"] in {"reason", "action", "boundary"} or REASON.search(e["text"])
        ]
        claim = [e for e in sentences if e["role"] == "claim"]
        proof = [e for e in body if e["role"] == "evidence" or numbered(e["text"])]
        visual_first = text_mode == "visual"
        from pro_plan import options
        from skill_density import advice, decide

        budget = None
        if text_mode == "report":
            try:
                cfg = options(spec, page)
                budget = decide(spec, page, cfg["purpose"])
            except (ValueError, TypeError, AttributeError):
                pass  # The normal validation path below reports malformed layouts.
        density, gaps = profile(
            body,
            text_mode,
            [e["id"] for e in proof],
            [e["id"] for e in reason],
            minimum=budget["minimum"] if budget else 120,
        )
        if budget:
            density["budget"] = advice(density, budget, body)
            if density["budget"]["over_by"] or density["budget"].get("under_by"):
                notices.append(key + " " + density["budget"]["advice"])
        local.extend(gaps)
        evidence_visual = any(
            e.get("kind") in ("table", "chart")
            and (e.get("data") or e.get("rows") or e.get("series"))
            for e in page.get("elements", [])
            if isinstance(e, dict)
        )
        if not brief:
            if not visual_first and len({norm(e["text"]) for e in sentences}) < 2:
                local.append(
                    "正文只有数字、标签或一句概括。写清一个具体证据和一个有用的解释"
                )
            if not claim and (
                substance(title) < 6
                or META.search(title)
                or re.search(
                    r"(?:主要数据|统计概况|指标汇总|数据一览|数据分析|数据展示|发展概况|指标概览|主要指标)$",
                    norm(title),
                )
            ):
                local.append("把本页能得出的判断写进标题或一条 claim 文案")
            if not visual_first and (
                not reason
                or all(
                    similar(r["text"], title)
                    or not any(
                        not similar(r["text"], q["text"]) for q in sentences if q != r
                    )
                    for r in reason
                )
            ):
                local.append(
                    "页面上缺少独立的解释。告诉读者为何重要、如何比较、适用范围或下一步"
                )
            if (
                not proof
                and not evidence_visual
                and not any(e["role"] == "body" and e not in reason for e in sentences)
            ):
                local.append("补一个看得到的依据，例如实例、比较、过程或有口径的数字")
            for r in reason:
                text = norm(r["text"])
                if text in reasons and reasons[text] != key:
                    notices.append(
                        f"{key} 和 {reasons[text]} 重复同一解释，请核对各页作用"
                    )
                reasons[text] = key
            if page.get("boundary") and not any(
                e["role"] == "boundary" or norm(page["boundary"]) in norm(e["text"])
                for e in rows
            ):
                local.append(
                    "适用范围只在内部记录，请写进页面或用 boundary 标出上屏表达"
                )
            core, exp = page.get("core_message", ""), page.get("explanation", "")
            if (
                core
                and exp
                and (
                    norm(exp).startswith(norm(core))
                    and (norm(core) == norm(exp) or META.search(exp))
                )
            ):
                local.append("解释沿用了写稿指令或重复结论，请给出这一页独有的分析")
        slide = {
            "id": key,
            "role": role,
            "items": rows,
            "brief": brief,
            "analysis_ids": [e["id"] for e in reason],
            "proof_ids": [e["id"] for e in proof],
            "text_density": density,
        }
        try:
            plan = plan_for(page, slide)
            if plan is None:
                pending.append(key)
                if visual_first:
                    local.append("图解正文需要先给出 visual_plan，让图形呈现解释")
            else:
                slide["visual_plan"] = plan
                if visual_first:
                    # Only a user-requested short version can rely on pairs of labels.
                    evidence = {e["id"] for e in proof if not META.search(e["text"])}
                    labels = {
                        e["id"]: e["text"]
                        for e in rows
                        if e["role"] in {"evidence", "label", "body"}
                        and substance(e["text"]) >= 2
                        and not META.search(e["text"])
                    }
                    facts = []
                    for part in plan["parts"]:
                        refs = set(part["refs"])
                        names = {norm(labels[v]) for v in refs & labels.keys()}
                        if refs & evidence and names:
                            facts.append((refs & evidence, names))
                    if not any(a != c and b != d for a, b in facts for c, d in facts):
                        raise ValueError(
                            "图解正文要画出至少两处不同的证据。用短标签写清对象或条件，再把各自证据连到图上"
                        )
                    slide["visual_first"] = True
                links = material_links(page, plan)
                if links:
                    slide["visual_materials"] = links
                fingerprint = key_for(plan)
                if not brief and fingerprint in depicted:
                    notices.append(
                        f"{key} 与 {depicted[fingerprint]} 画了同一组对象，请逐页核对新增的信息和变化"
                    )
                if not brief:
                    depicted[fingerprint] = key
        except ValueError as exc:
            local.append(str(exc))
        from skill_people import apply_to_slide

        apply_to_slide(slide, spec, page)
        waiting.append((i, key, page, slide, rows, local, text_mode))
    from skill_report import navigation

    navigation(spec, [r[3] for r in waiting])
    for i, key, page, slide, rows, local, text_mode in waiting:
        if rows:
            try:
                layout = plan_page(
                    spec, page, slide, [s.get("layout", {}) for s in checked[-5:]]
                )
                slide["layout"] = layout
                if (
                    layout["state"] == "split"
                    and layout["load"] > 1.30
                    and text_mode == "report"
                ):
                    local.append(
                        "正文远超当前字号可用空间。按 layout.split 中的小节重排，保留原文和比较条件。"
                    )
            except ValueError as exc:
                local.append(str(exc))
        if local:
            errors.append({"page": i, "id": key, "issues": list(dict.fromkeys(local))})
        checked.append(slide)
    from pro_plan import balance_neighbors

    balance_neighbors(spec, pages, checked)
    for entry in checked:
        layout = entry.get("layout", {})
        notices.extend(
            entry["id"] + " " + n for n in layout.get("design", {}).get("attention", [])
        )
        if layout.get("state") in {"tight", "split", "room"}:
            notices.append(f"{entry['id']} {layout['status']}。{layout['guidance'][0]}")
    if pending:
        notices.append(
            "待为这些页面补 visual_plan。按页写清画什么、分别在哪、与哪条文案对应、怎样看出关系。不要让用户填写。"
            + "、".join(pending)
        )
    plan_summary = outline(checked)
    notices.extend(plan_summary["composition"]["advice"])
    from skill_density import summarize

    density_review = summarize(checked)
    from skill_review import editorial

    density_review["editorial"] = editorial(checked)
    for ident, notes in density_review["editorial"].items():
        notices.extend(ident + " " + note for note in notes)
    if density_review["mostly_below"]:
        notices.insert(0, density_review["advice"])
    return {
        "ok": not errors,
        "ready_for_images": not errors and not pending,
        "missing_visual_plans": pending,
        "errors": errors,
        "warnings": notices,
        "density_review": density_review,
        "slides": checked,
        "layout_plan": plan_summary,
        "text_density": [{"id": r["id"], **r["text_density"]} for r in checked],
        "show_sources": permitted,
        "draft_id": digest(spec),
        "scope": "按页型、阅读用途、本机字宽和图示空间试排。有效陈述中汉字按字计，英文每词折算两单位。试排是估算，生成后复查实际段落、字号、行距和图文关系。",
    }


def prepare(path, out, style_dir=None):
    from pro_gallery import chosen

    spec = get(path)
    report = validate(spec)
    if not report["ok"]:
        raise ValueError(json.dumps(report["errors"], ensure_ascii=False))
    if (
        not isinstance(spec.get("content_authorization"), str)
        or not spec["content_authorization"].strip()
        or spec.get("content_approved") is not True
    ):
        raise ValueError("先向用户展示逐页内容，记录已确认或明确委托的版本")
    from skill_workflow import require_approval

    require_approval(spec, style=True)
    style = spec.get("style", {})
    mode = style.get("decision")
    if mode == "selected":
        if not style_dir:
            raise ValueError("先发四套真图并记录用户选择，再传入 --gallery")
        from skill_sheets import verify_content

        sel = chosen(style_dir)
        verify_content(sel, spec, report, Path(path).resolve().parent)
        if (
            style.get("option", sel["number"]) != sel["number"]
            or style.get("choice", sel["name"]) != sel["name"]
        ):
            raise ValueError("文稿风格与已选图片不一致")
        reference = {
            "option": sel["number"],
            "name": sel["name"],
            "image": sel["image"],
            "sha256": sel["sha256"],
            "slot": sel["reference"]["slot"],
            "page_id": sel["reference"]["page_id"],
            "preview_id": sel["preview_id"],
        }
    elif (
        mode in {"specified", "locked-reference", "delegated", "skipped"}
        and isinstance(style.get("authorization"), str)
        and style["authorization"].strip()
    ):
        reference = {"decision": mode}
        if mode == "locked-reference":
            from pro_common import child, sha

            target = child(Path(path).resolve().parent, style.get("reference", ""))
            reference.update(image=str(target), sha256=sha(target))
    else:
        raise ValueError(
            "没有风格决定。先展示四套图，或沿用用户明确指定、授权代选、跳过的决定"
        )
    look = style.get("visual_spec", "")
    if not isinstance(look, str) or not look.strip():
        raise ValueError("缺少风格说明，需要说明字体、色彩、构图和留白")
    if not report["show_sources"] and draw_sources(look):
        raise ValueError("风格说明夹带了来源署名")
    if not report["ready_for_images"]:
        raise ValueError(
            "以下页面缺少 visual_plan，请为每页具体设计图示后再出图 "
            + "、".join(report["missing_visual_plans"])
        )
    bindings = {
        s["id"]: bind_materials(s, Path(path).resolve().parent)
        for s in report["slides"]
    }
    from skill_reference import binding, require_ready

    require_ready(spec, report, path)
    out = fresh(out)
    out.mkdir()
    for page, item in zip(spec["slides"], report["slides"], strict=True):
        whitelist = [e["text"] for e in item["items"]]
        prompt = prompt_for(
            item,
            look,
            str(page.get("visual_brief", page.get("brief", ""))),
            report["show_sources"],
        )
        write(
            out / (item["id"] + ".json"),
            {
                "id": item["id"],
                "prompt": prompt,
                "style": binding(
                    reference, style, item, Path(path).resolve().parent, out, write=True
                ),
                **(
                    {"visual_materials": bindings[item["id"]]}
                    if bindings[item["id"]]
                    else {}
                ),
                "visible": whitelist,
                "text_density": item["text_density"],
                "layout": item["layout"],
                "visual_plan": item["visual_plan"],
                "draft_id": report["draft_id"],
            },
        )
    write(
        out / "job.json",
        {
            "draft_id": report["draft_id"],
            "style": reference,
            "files": file_state(out, list(out.glob("*.json"))),
            "pages": [p["id"] for p in report["slides"]],
            "visual_version": PLAN_VERSION,
        },
    )
    from skill_steps import prepared

    return {
        "status": "ready_for_host",
        "pages": len(report["slides"]),
        "folder": str(out),
        "draft_id": report["draft_id"],
        "layout_plan": report["layout_plan"],
        **prepared(report, path, out),
    }
