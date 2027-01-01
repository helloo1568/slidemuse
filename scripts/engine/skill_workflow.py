"""Separate planning, consent, image production, and proof of delivery for new decks."""

from __future__ import annotations

import re
from pathlib import Path

from pro_common import child, digest, get, norm, sha, write

# The recorded scope and the user's own words must agree. A general brief,
# a broad occasion, or permission to pick a topic cannot grant either decision.
END = r"[^,。;!?、]{0,8}"
COPY = r"(?:正文|逐页稿?|文案|内容|提纲|大纲|稿件|初稿|定稿|讲稿|稿子|原文|这份稿|这版|原稿)"
LOOK = r"(?:配色|排版|风格|画风|设计|样式|视觉|方案|美术)"
PREVIEW = r"(?:预览|选型|画风|风格|样式|模板|方案|六宫格|[四4]套|对比图)"
ALL = re.compile(
    r"(?:^|[,。;!])(?:这次|这份ppt|本次|整套|其他|其它|剩下的|其余|剩下|我|都|就|请){0,3}"
    r"(?:全权(?:委托|交给|授权|由你|负责|处理|代办|代做)|(?:所有|全部|全套|一切|都|全)(?:交给|由|让|听|随)你)"
    r"|(?:^|[,。;!])(?:你|请你)(?:来)?(?:全部|全权|全程|全套)(?:负责|代办|代做|决定|安排|做主|处理|搞定)"
    r"|youdecideeverything|fullcreativecontrol"
)
COPY_HOLD = re.compile(
    rf"{COPY}{END}(?:还没|尚未|未|暂不|不要|没有|不能|不予|不|没|等我|待我|让我)(?:再)?(?:确认|通过|批准|同意|定|授权)"
    rf"|{COPY}{END}(?:先给我看|先看一下|我先看看|还要改|还得改|要修改|稍后定|等一下|再说)"
    rf"|(?:还没|尚未|未|暂不|不要|没有|待我|等我|还没来得及|别|没|不|请先|先让用户)(?:确认|批准|通过|同意|授权){END}{COPY}"
    rf"|(?:先给我|先发我|等我|我先|让我先){END}(?:看|过目|审核|确认|把关){END}{COPY}"
    r"|(?:先不要|别|不要|不能|不可|不许|禁止)(?:跳过.{0,3}确认|直接做|直接出稿|开始做|生图|出图|制图)"
    r"|(?:no|not)approved|waitformyapproval"
)
COPY_OK = re.compile(
    rf"{COPY}{END}(?:通过|确认|同意|没问题|就这样|定了|批准|可以|照旧|不改|按原|委托|授权|代定|交给你|由你|给你|随你|让你|听你|你全权|(?:给|由|随|让|听|请)?你(?:来|定|写|选|做|拟|帮|决定|负责|安排|处理|发挥))"
    rf"|(?:委托|确认|同意|批准|授权|代定|按|沿用|照|采用){END}{COPY}(?:原文|来|做|制作|不改|执行|继续|定稿)?"
    r"|(?:授权|委托)(?:制作|重做|代做)|(?:^|[,。;!])(?:不用(?:我|再)?确认|直接(?:帮我)?(?:做|制作|出稿|出整套|生成整套|按你想的做))"
    r"|(?:content|copy|outline|draft)(?:is)?(?:approved|confirmed)|approve(?:the)?(?:content|copy|outline|draft)"
)
ACK = re.compile(
    r"(?:好[的哇啊]?|行|可以[的啊]?|ok|yes|通过|已?确认|同意|没问题|满意|继续|定稿|就按这个来|就这样|就用这版|approved)"
    r"(?:[,。!]*(?:继续|下一步|往下做|开始|出图|做吧))?[,。!.]*"
)
LOOK_HOLD = re.compile(
    rf"{PREVIEW}{END}(?:我来选|自己选|我自己|等我|让我选|给我选|我决定|我挑|我确认|我定|未定|没定|还没选|还没确定|没确认|未确认|没选|先不定|不能定|别定|我先看|未选|先别|暂不|不要定)"
    rf"|(?:我来选|等我选|我自己选|让我选|给我选|我要选|我来定|我选|先看|先给|先发|先展示|先出|给我看|我要看|让我看|想看|发我|展示|给我|看完){END}{PREVIEW}"
    rf"|{PREVIEW}{END}(?:给我看|我看看|让我看|发给我|给我挑|我再选|我再定|先给我|看后再选|再决定)"
    r"|(?:showme|letmechoose|don'?tskip)(?:the|all|four|4)?(?:styles?|preview|options?)"
)
SKIP_LOOK = re.compile(
    rf"(?:跳过|免选|省略|略过|无需|不用|不需(?:要)?|不要|不想|不必){END}{PREVIEW}"
    rf"|{PREVIEW}(?:不用|无需|不必|不需要)(?:我|再|给我)?(?:看|选|确认|展示)"
    r"|免选|skip(?:the)?(?:preview|styles?)|nopreview"
)
DELEGATE_LOOK = re.compile(
    rf"{LOOK}(?:由|也|都|你来|交给|全部|给|让|请|随|就|直接|帮我|全|听|任|看|按|自己){{0,5}}(?:你(?:来|定|选|决定|看|挑|安排|做主|负责|发挥|代选|代定|随意|自己|喜欢|把握)|代选|代定|授权|委托|自定|任选|随意|不限|自由发挥|自己定|你$)"
    rf"|(?:代选|代定|帮我选|替我选|你选|你挑|你定|你来定|你决定|你来选|交给你){END}{LOOK}"
    rf"|(?:沿用|照搬|套用|按|参照|参考){END}(?:样本|原样|样稿|模板|原版|示例|参考图|样张)"
    r"|(?:youpick|youchoose|decide)(?:the)?(?:style|design)"
)
SPECIFIC_LOOK = re.compile(
    r"水墨|蓝白|红金|黑金|青绿|包豪斯|瑞士|新中式|极繁|孟菲斯|赛博朋克|[红蓝灰金黑绿白橙紫]色|插画|手绘|油画|摄影|国潮|极简|复古|像素|扁平|渐变|水彩|莫兰迪|低饱和|高饱和|中国风|科技风|深蓝|海报风|玻璃拟态|拼贴|剪纸|版画|[a-z0-9]d渲染|#[0-9a-f]{6}"
    r"|(?:按|采用|用|指定|选定|我要|要用|做成|照着|走|定为)[^,。;!?]{1,14}(?:风格|画风|色调|风|配色|样式|美学|质感)"
    r"|^[\w-]{1,14}(?:美学|主义|画派|插图|画风|表现风|海报风)$"
    r"|(?:风格|画风|主色|配色|色调)(?:锁定|定为|选用|指定|用|就用|是|选|为|:)[^,。;!?]{2,}"
)
BRIEF = re.compile(
    r"(?:国赛|省赛|参赛|大赛|竞赛|比赛|路演|答辩|汇报|吸引评委|打动评委)(?:风格|风|级|感)?"
    r"|(?:主题|选题|题材|题目)(?:由|也|让|随|给|交给)?(?:你|自己|自拟|自选|随意|任意|自由|自定|不限|代定|决定)"
)


QUESTION = re.compile(
    r"[?？]|[吗呢么](?:[,。!;]|$)|能不能|可不可以|能否|是否|行不行|好不好|会不会|要不要|"
    r"可否|为什么|怎么样|怎么办|多久|多少钱|需不需要|是不是|有没有"
)
PENDING = re.compile(
    rf"{COPY}{END}(?:(?:再|等|待|稍后|回头|之后|稍等|还需|需要我|由我)(?:我|来|再|去)?(?:确定|确认|看|审核|审批|决定)|"
    r"(?:还|想|请|要|再|需|得|先|可以)(?:再|帮我|继续)?(?:改|修改|调整|完善|优化|补充|修改一下|润色))"
    rf"|(?:再|待|等我|稍后|需要我)(?:来)?(?:确认|核对|审核|修改){END}{COPY}"
    r"|确认(?:之前|以后|之后|后)(?:才|再)|(?:先|暂时)?(?:别|不要|暂缓|暂不)(?:继续|开始|往下|制作|动手)"
)
LOOK_EXCLUSION = re.compile(
    r"(?:不要|不想|别|禁止|避免|不许|不喜欢|不用|不选|去掉|排除|拒绝|取消|换掉|不采用|不考虑|不能用)"
    r"(?:再|采用|使用|做成|用|选|这种|这个|那种|这个方案|的)*"
)


def content_confirmed(spec):
    text = spec.get("content_authorization")
    if not isinstance(text, str) or spec.get("content_approved") is not True:
        return False
    phrase = norm(text)
    if re.search(
        r"(?:先|等我)(?:把|发|给|让|看|我|你|一下|一下子|审核|过目|读|确认|再|一遍|展示|发给我|我先){0,6}(?:文案|逐页稿|初稿|正文|内容|提纲|大纲)"
        r"|(?:文案|内容|正文|稿子|提纲|大纲)[^。;!]{0,14}(?:先(?:发|给|让我|看|审)|我先看|等我确认)"
        r"|(?:先给我看看|先发我看看|先让我看看)(?:[,。;!]|$)",
        phrase,
    ):
        return False
    if QUESTION.search(phrase) or re.search(
        r"(?:还要|还得|仍需|先|还需|需要|想|等我)再?(?:调整|改|修改|优化|润色|完善|确认一下)",
        phrase,
    ):
        return False
    phrase = re.sub(r"(?:不用|不需要|无需|不必)(?:我|再|我再)?确认", "直接做", phrase)
    if not phrase or COPY_HOLD.search(phrase) or PENDING.search(phrase):
        return False
    return bool(ACK.fullmatch(phrase) or ALL.search(phrase) or COPY_OK.search(phrase))


def style_decided(style):
    if not isinstance(style, dict) or not isinstance(style.get("authorization"), str):
        return False
    decision = style.get("decision")
    from skill_reference import (
        explicit_reference,
        requested_layout,
        updates,
        without_length_questions,
    )

    phrase = without_length_questions(
        norm("。".join([style["authorization"], *updates(style)]).replace("\n", "。"))
    )
    if not phrase or QUESTION.search(phrase):
        return False
    # Remove explicit waivers before looking for requests to see the previews.
    # "不用给我选风格" is a waiver, but "不能跳过风格预览" is a veto.
    if re.search(
        r"(?:别|不要|不能|不许|不准|不得|禁止|不可|不想)(?:再|自行|直接|自己)?(?:跳过|省略|略过|免选|代选|代定|帮我选|替我选|擅自)",
        phrase,
    ):
        return False
    # A veto on a particular palette is not a waiver of the four previews.
    clauses = []
    for piece in re.split(r"[,。;!]", phrase):
        if (
            re.search(COPY, piece)
            and not re.search(
                r"画风|风格|样式|配色|预览|模板|版式|六宫格|全权|全部交给你", piece
            )
            and (
                COPY_HOLD.search(piece)
                or PENDING.search(piece)
                or re.search(r"先看|先给我|等我确认|我先看", piece)
            )
        ):
            continue
        if re.search(
            r"别急|再考虑|还没想好|再看看|稍后再|还没定|等我确认|我再选", piece
        ):
            return False
        if re.search(
            r"(?:不要|别|不能|不许|禁止)(?:你|自行|擅自|替我|帮我)?(?:选|定|决定|挑)",
            piece,
        ):
            return False
        if re.fullmatch(
            r"(?:这次|本次)?(?:不用|不必|无需|不要|不需要)(?:我|再|给我)?(?:看|选|确认|展示)?(?:预览|风格预览|四套预览|六宫格|风格选型|风格)",
            piece,
        ):
            clauses.append(piece)
            continue
        excluded = LOOK_EXCLUSION.search(piece)
        if excluded and (
            SPECIFIC_LOOK.search(piece[excluded.end() :])
            or re.search(
                r"用|采用|选择|风格的|这种|这个|参考图|配色", piece[excluded.start() :]
            )
            and not re.search(
                r"(?:不用|无需|不必|不需要)(?:我|再|给我)?(?:选|看|确认|展示)", piece
            )
        ):
            continue
        if re.search(
            r"(?:关于|介绍|讲解|讲授|主题是|主题为|主题叫|为主题|教学|技巧|课程|教程|历史|课件)",
            piece,
        ) and not re.search(
            r"(?:风格|画风|配色|视觉|色调)(?:用|就用|选|为|指定|由你)|(?:使用|采用|选用).{1,12}(?:风格|配色|色调|画风)",
            piece,
        ):
            continue
        clauses.append(piece)
    phrase = ",".join(clauses).strip(",")
    if not phrase or LOOK_HOLD.search(SKIP_LOOK.sub("", phrase)):
        return False
    if decision == "locked-reference":
        return bool(
            style.get("reference")
            and (explicit_reference(phrase) or SPECIFIC_LOOK.search(phrase))
        )
    if decision not in {"specified", "skipped", "delegated"}:
        return False
    if ALL.search(phrase) or DELEGATE_LOOK.search(phrase):
        return True
    if SKIP_LOOK.search(phrase):
        return decision == "skipped" or (
            decision == "specified"
            and bool(SPECIFIC_LOOK.search(BRIEF.sub("", phrase)))
        )
    if decision != "specified":
        return False
    return bool(SPECIFIC_LOOK.search(BRIEF.sub("", phrase)) or requested_layout(phrase))


def require_approval(spec, *, style=False):
    if not content_confirmed(spec):
        raise ValueError(
            "选题授权只用于选题。请先确认逐页内容或记录用户明确委托的内容范围。"
        )
    choice = spec.get("style") or {}
    if style and choice.get("decision") != "selected" and not style_decided(choice):
        raise ValueError(
            "未确认画风。国赛、路演等场景或代选主题不代表免选风格，请先展示四套六宫格。"
        )


def selection_ready(spec, report, draft, gallery):
    style = spec.get("style") or {}
    if not isinstance(style, dict):
        raise TypeError("style 需要写明风格决定。")
    if style.get("decision") == "selected":
        if not gallery:
            return False
        from pro_gallery import chosen
        from skill_sheets import verify_content

        current = chosen(gallery)
        verify_content(current, spec, report, Path(draft).resolve().parent)
        if (
            style.get("option", current["number"]) != current["number"]
            or style.get("choice", current["name"]) != current["name"]
        ):
            raise ValueError("文稿风格和用户实际选择不同。")
    elif not style_decided(style):
        return False
    elif style["decision"] == "locked-reference":
        if (
            not style.get("reference")
            or not child(Path(draft).resolve().parent, style["reference"]).is_file()
        ):
            raise ValueError("请提供已指定的实际参考页。")
    return bool(
        isinstance(style.get("visual_spec"), str) and style["visual_spec"].strip()
    )


def inspect_draft(draft, gallery=None):
    from pro_content import validate

    spec = get(draft)
    report = validate(spec)
    ready = report["ready_for_images"]
    approved = content_confirmed(spec)
    # A preview choice still needs its receipt and verified content. An explicitly
    # supplied style can be checked before the user approves a new outline.
    style = spec.get("style") or {}
    decided = (
        selection_ready(spec, report, draft, gallery)
        if (ready and approved)
        or (isinstance(style, dict) and style.get("decision") != "selected")
        else False
    )
    from skill_reference import preflight

    todo = preflight(spec, report, draft) if ready and approved and decided else {}
    if not report["ok"]:
        state, message = "revise_draft", "先按 errors 处理内容问题。"
    elif not ready:
        state, message = "plan_visuals", "补齐每页的画面计划。"
    elif not approved:
        state, message = (
            "show_content",
            "画风已指定，沿用该要求。只展示逐页稿并等内容确认。"
            if decided
            else "展示逐页稿并等确认。仅代选主题不等于代定内容或风格。",
        )
    elif not decided:
        if (spec.get("style") or {}).get("decision") == "selected":
            state, message = (
                "check_selection",
                "传入 --gallery 核对图片、展示回执、选择和单格参考。",
            )
        else:
            state, message = (
                "compare_styles",
                "用 generate preview 准备四套六宫格。展示真实图片并等选择。",
            )
    elif todo:
        state, message = todo["step"], todo["next"]
    else:
        state, message = "prepare", "运行 prepare，按独立任务和实际参考图逐页生图。"
    if report["density_review"]["mostly_below"]:
        message = report["density_review"]["advice"] + message
    return {
        "step": state,
        "next": message,
        "can_deliver": False,
        "visual_plans_ready": ready,
        "content_confirmed": approved,
        "style_confirmed": decided,
        **report,
        **({"reference_action": todo} if todo else {}),
        "ready_for_images": bool(ready and approved and decided and not todo),
        "scope_note": "draft 和 plan 只检查内容与版面。要交付完整新稿，须核对实际逐页成图和图片版 PPTX。",
    }


def seal(result, draft, jobs, review, out):
    out = Path(out)
    if not (out / "image-deck.pages.json").is_file():
        raise ValueError("缺少实际图片版页面清单。")
    render = out / "render.json"
    from skill_transfer import capture

    manifest = {
        "editable_review": capture(out, review),
        "kind": "slidemuse-image-deck-v1",
        "draft": digest(get(draft)),
        "jobs": sha(jobs / "job.json"),
        "audit": sha(review / "actual.json"),
        "answers": sha(review / "review.json"),
        "pages": sha(out / "image-deck.pages.json"),
        "file": sha(out / "图片版.pptx"),
        "render": sha(render) if render.is_file() else None,
    }
    write(out / "delivery.json", manifest)
    return {
        **result,
        "receipt": str((out / "delivery.json").resolve()),
        "deliver_image_deck": False,
        "can_deliver": False,
        "next": "用 workflow 核对整套成图、记录和放映结果。按用户已指定的交付要求继续，先不要发送图片版。",
    }


def inspect_deck(file):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    deck = Presentation(file)
    full = []
    for slide in deck.slides:
        if len(slide.shapes) == 1:
            frame = slide.shapes[0]
            if (
                frame.shape_type == MSO_SHAPE_TYPE.PICTURE
                and frame.left == 0
                and frame.top == 0
                and frame.width == deck.slide_width
                and frame.height == deck.slide_height
            ):
                full.append(frame.image.blob)
    return deck, full


def footer_layout(deck, spec):
    """Explain a repeated picture-and-caption layout without claiming to read pixels."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pro_words import statements

    height, width = deck.slide_height, deck.slide_width
    results = []
    for number, (slide, page) in enumerate(zip(deck.slides, spec["slides"]), 1):
        if page.get("role") in {"cover", "agenda", "section", "closing", "end"}:
            continue
        images = [
            s
            for s in slide.shapes
            if s.shape_type == MSO_SHAPE_TYPE.PICTURE
            and s.height >= 0.70 * height
            and s.width >= 0.80 * width
        ]
        labels = [s for s in slide.shapes if s.has_text_frame and s.text.strip()]
        if not images or not 1 <= len(labels) <= 3:
            continue
        y = min(s.top for s in labels)
        if y < 0.72 * height:
            continue
        rows = []
        for shape in labels:
            for p in shape.text_frame.paragraphs:
                # A short run ending in a wide gap is a caption tag.
                runs = list(p.runs)
                if (
                    len(runs) > 1
                    and len(runs[0].text.strip()) <= 8
                    and re.search(r"\s{2,}$", runs[0].text)
                ):
                    runs = runs[1:]
                rows.append(
                    {
                        "id": str(len(rows)),
                        "text": "".join(r.text for r in runs),
                        "role": "body",
                    }
                )
        results.append(
            {
                "page": number,
                "picture_height_pct": round(
                    max(s.height for s in images) / height * 100, 1
                ),
                "text_start_pct": round(y / height * 100, 1),
                "textboxes": len(labels),
                "footer_body_units": sum(n for _, _, n in statements(rows)),
            }
        )
    if len(results) < 3 or len(results) * 2 <= len(spec["slides"]):
        return None
    return {
        "pages": results,
        "mean_footer_units": round(
            sum(p["footer_body_units"] for p in results) / len(results), 1
        ),
        "scope": "仅统计图外文本框里的有效陈述。图片里的文字需要逐页读图核对。",
        "advice": f"{len(results)} 页反复使用大图和底部图注。先对照原文检查图内正文，缺段时把依据和解释排进整页，避免在画面下方另挂两行小字。",
    }


def delivery(draft, jobs, review, file):
    from pro_images import check_jobs, verify_answers
    from pro_visual import PLAN_VERSION

    deck, bitmaps = inspect_deck(file)
    spec = get(draft)
    expected = len(spec["slides"])
    info = {
        "deck_pages": len(deck.slides),
        "full_page_images": len(bitmaps),
        "expected_pages": expected,
        "can_deliver": False,
        "ok": False,
        "network_calls": 0,
    }
    folder = file.resolve().parent
    if expected != len(deck.slides) or len(bitmaps) != expected:
        footer = footer_layout(deck, spec)
        return {
            **info,
            **({"footer_layout": footer} if footer else {}),
            "step": "missing_page_images",
            "next": (footer["advice"] if footer else "")
            + "这份文件没有完整的逐页图片。矢量程序或缩略图不能代替 Slidemuse PPT 实际生图和核对。请回到首个未完成步骤。",
        }
    if not jobs or not review or not (folder / "delivery.json").is_file():
        return {
            **info,
            "step": "missing_checks",
            "next": "请提供 prepare 任务目录、整套 image-check 核对目录与 images 输出的图片版文件。",
        }
    state = get(folder / "delivery.json")
    report = check_jobs(draft, jobs)
    actual = get(review / "actual.json")
    answers = get(review / "review.json")
    keys = [p["id"] for p in report["slides"]]
    pages_file = folder / "image-deck.pages.json"
    if (
        state.get("kind") != "slidemuse-image-deck-v1"
        or state.get("draft") != report["draft_id"]
        or state.get("file") != sha(file)
        or state.get("jobs") != sha(jobs / "job.json")
        or state.get("audit") != sha(review / "actual.json")
        or state.get("answers") != sha(review / "review.json")
        or state.get("pages") != sha(pages_file)
        or actual["jobs"] != state["jobs"]
        or actual["draft_id"] != state["draft"]
        or actual.get("visual_version") != PLAN_VERSION
        or [p["id"] for p in actual["pages"]] != keys
        or actual.get("blocking")
    ):
        raise ValueError("交付文件、逐页审核或图片清单已更改。请先核对当前整套版本。")
    from skill_review import verify_design

    verify_design(report, actual)
    verify_answers(actual, answers)
    manifest = get(pages_file)["slides"]
    if [p["id"] for p in manifest] != keys:
        raise ValueError("图片版的页码或顺序发生变化。")
    for page, payload in zip(manifest, bitmaps, strict=True):
        path = child(folder, page["image_file"])
        if (
            sha(path) != page["image_sha256"]
            or path.read_bytes() != payload
            or page.get("image_status") != "approved"
        ):
            raise ValueError("图片版与已核对整页图不一致。")
    if not state["render"]:
        return {
            **info,
            "step": "candidate_only",
            "can_share_candidate": True,
            "next": "仅能标明为尚未放映核对的候选稿。请完成实际渲染再交正式版。",
        }
    render = get(folder / "render.json")
    if (
        sha(folder / "render.json") != state["render"]
        or render["pptx_sha256"] != state["file"]
        or len(render["pages"]) != expected
        or any(r["major_drift"] or r["mean_abs_rgb"] > 6 for r in render["pages"])
    ):
        raise ValueError("放映记录缺失或与交付文件不符。")
    return {
        **info,
        "ok": True,
        "can_deliver": True,
        "step": "image_deck_verified",
        "design_review": actual["design_review"],
        "image_deck": str(file.resolve()),
        "rendered": True,
        "next": "整页图已核对。按本轮交付要求继续。",
    }


def workflow(a):
    from skill_handoff import decision, finish, preferences

    if getattr(a, "advance", False):
        if getattr(a, "editable_asked", False):
            raise ValueError("登记已发出的询问时请去掉 --advance。")
        reply, _ = preferences(a)
        if reply is not None and not decision(reply, False):
            raise ValueError("推进新稿时只能记录明确交付要求。收到问题请先答疑。")
    report = _workflow(a)
    fyai = report.get("welcome", {}).get("fyai")
    # Do not interrupt drafting, review of existing images, or delivery for a missing Key.
    if (
        fyai
        and fyai["needs_key"]
        and report["step"]
        in {
            "preview_estimate",
            "pilot_estimate",
            "batch_estimate",
            "compare_styles",
            "prepare_pilot",
            "produce_pages",
        }
    ):
        report.update(
            step="configure_fyai",
            next=fyai["next"],
            next_args=[],
            ready_for_images=False,
        )
    return finish(a, report)


def _workflow(a):
    from skill_provider import welcome

    if getattr(a, "work", None):
        from skill_steps import advance, guide

        return advance(a) if getattr(a, "advance", False) else guide(a)
    if getattr(a, "advance", False):
        raise ValueError("本地推进需要 --work 指明唯一任务目录。")
    if getattr(a, "images", None):
        raise ValueError(
            "用 workflow --work 指定任务目录后，再用 --images 指定实际成图目录。"
        )
    start = {"ok": True, "can_deliver": False, "network_calls": 0}
    if a.deck:
        if not a.draft:
            raise ValueError("交付核对需要确认稿。")
        return delivery(a.draft, a.jobs, a.review, a.deck)
    intro = welcome("draw")
    start["welcome"] = intro
    if not a.draft:
        return {
            **start,
            "step": "draft",
            "next": "按授权选题和写逐页稿。使用 workflow --work 本轮新稿目录 查看下一步，已有逐页稿时先查内容和真实画风选择。",
        }
    if a.jobs:
        from skill_queue import queue

        state = queue(a.draft, a.jobs)
        return {
            **start,
            **state,
            "step": "prepare_pilot"
            if state.get("stage") == "pilot"
            else ("produce_pages" if state["continue_with"] else "review_all"),
        }
    report = inspect_draft(a.draft, a.gallery)
    view = {
        k: report[k]
        for k in (
            "step",
            "next",
            "content_confirmed",
            "style_confirmed",
            "visual_plans_ready",
            "ready_for_images",
            "density_review",
        )
    }
    if report["step"] in {"compare_styles", "prepare"} and intro["ask"]:
        view.update(
            step="choose_provider",
            next=report["density_review"].get("advice", "")
            + "请先按 welcome.options 确认生图工具。若用户已有选择，沿用原决定。",
        )
    return {**start, **view, "pages": len(report["slides"])}
