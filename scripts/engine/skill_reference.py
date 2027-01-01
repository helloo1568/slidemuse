"""Carry the user's design decisions without granting approval or reusing page text."""

from __future__ import annotations

import io
import math
import re
from pathlib import Path

from pro_common import child, sha

# Questions about length alone leave earlier design choices intact. A question
# that includes a new palette, a waiver or a choice must be resolved separately.
_LENGTH = re.compile(
    r"(?:(?:这(?:个|套|份)?|ppt|幻灯片|一共|总共|最多|最少|大概|请问|还能|还|你|帮我|给我|那|那就|能否|可以|可不可以|"
    r"能不能|是否|能|扩(?:充|展)?到?|加到|做成?|制作|改成?|调整到|增加到|页数|为|到|不超过|大约)*"
    r"[一二三四五六七八九十百零两\d]+(?:至|-|到)?[一二三四五六七八九十百零两\d]*页(?:的?ppt|左右)?"
    r"(?:可以|能做|行不行|行|可不可以|合适|够|好|怎么样|会不会太多|会不会太少)?[吗呢么]?"
    r"|(?:最多|最少|大概|一共|这套|这个|ppt|可以|还|能|做成?)*(?:多少|几)页[呢吗]?)\??"
)
_LAYOUT = re.compile(
    r"(?:仿照|模仿|仿制|最小改动|最少改动|尽量不动|按照?|照着|参照|借用|保留|沿用|照搬|复用|套用|保持|需要|要这个|要这种|固定|用这).{0,18}"
    r"(?:排版|版式|模板|布局|构图|图文位置|分栏)|(?:版式|排版|布局)(?:风格|用途)?(?:相近|类似|一致|不变|照旧|照原)|"
    r"仿版|(?:match|keep|follow|copy).{0,12}(?:layout|template)",
    re.IGNORECASE,
)
_RECOMPOSE = re.compile(
    r"(?:重新|重做|重排|重构|换个|换一个|改变|另做|另起|调整|打破|不要沿用|别照搬|不照搬|不要照抄|不要照搬|重设).{0,9}"
    r"(?:构图|位置|布局|排版|版式|图文分区)|(?:构图|布局|版式).{0,6}(?:重新|重做|重排|换掉|打散|不要雷同)|"
    r"重新设计版面|重新安排图文|重构版面|借鉴.{0,8}(?:照搬|抄袭|照抄)|(?:new|change|different|redesign).{0,8}(?:layout|composition)",
    re.IGNORECASE,
)
_STYLE = re.compile(
    r"(?:只|仅|单独)(?:是|需|要)?(?:借鉴|参考|借用|保留|沿用|学|看).{0,8}(?:画风|风格|配色|笔触|质感|字体)|"
    r"版式自由|(?:style|palette) only",
    re.IGNORECASE,
)
_REFERENCE = re.compile(
    r"参考图|参考页|参考拼图|来图|这个版式|这个风格|样图|样稿|范例|这张图|这张|如图|同款|照着做|仿照|模仿(?:这个|这张|这套|这份)(?=$|图|风格|模板|版式|设计|ppt|课件)|沿用原稿|模板|"
    r"类似的?(?:ppt|幻灯片)|风格(?:和?用途)?(?:相近|类似|相同)|reference",
    re.IGNORECASE,
)
_NEGATE = re.compile(
    r"(?:不保留|不仿(?:版|照)|不照着|不沿用|不模仿|不按|不再|不要|不用|不想|不许|不准|不可|不必|避免|拒绝|别|禁止|不采用|不需要|不使用|去掉|取消|换掉|排除|不得|禁用|舍弃|勿用|跳过|省略|\b(?:avoid|without|no|not|never)\b)",
    re.IGNORECASE,
)


def without_length_questions(text):
    pieces = re.split(r"([,。;!?\n])", text)
    kept = []
    for pos in range(0, len(pieces), 2):
        value = pieces[pos]
        mark = pieces[pos + 1] if pos + 1 < len(pieces) else ""
        if (
            value
            and len(value) < 64
            and _LENGTH.fullmatch(value + ("?" if mark == "?" else ""))
        ):
            continue
        kept.append(value + mark)
    return "".join(kept).strip(",。;!")


def explicit_reference(text):
    return any(
        not _NEGATE.search(clause)
        and (
            _LAYOUT.search(clause)
            or _REFERENCE.search(clause)
            or _STYLE.search(clause)
            or _RECOMPOSE.search(clause)
        )
        for clause in re.split("[，,；;。!！\n]", text)
    )


def positive_style(text):
    """Prevent forbidden colors and materials from seeding the suggested palette."""
    if not _NEGATE.search(text):
        return text
    return "。".join(
        s
        for s in re.split(r"[,，;；。\n]|改用|改成|换成|而是|但是", text)
        if s and not _NEGATE.search(s)
    )


def requested_layout(text):
    return any(
        not _NEGATE.search(clause) and _LAYOUT.search(clause)
        for clause in re.split("[，,；;。!！\n]", text)
    )


def updates(style):
    values = style.get("updates", [])
    if not isinstance(values, list) or not all(
        isinstance(x, str) and x.strip() for x in values
    ):
        raise ValueError("style.updates 按先后顺序记录用户每次修改画风或构图的原话")
    return values


def scope(style):
    if not isinstance(style, dict):
        return "style"
    declared = style.get("reference_mode")
    if declared is not None and declared not in ("style", "layout", "recompose"):
        raise ValueError("style.reference_mode 可选 style、layout 或 recompose")
    if style.get("decision") == "selected" and not style.get("reference"):
        return "style"  # A chosen grid cell commits its look, not a page template.
    auth = str(style.get("authorization", ""))
    if (
        declared == "layout"
        and not requested_layout(auth)
        and not any(requested_layout(v) for v in updates(style))
    ):
        raise ValueError(
            "按版式仿制须记录用户明确要保留版式或模板的原话。只参考画风时用 style。"
        )
    mode = declared or ("layout" if requested_layout(auth) else "style")
    for index, value in enumerate([auth, *updates(style)]):
        if _STYLE.search(value) and not re.search(
            r"重新(?:设计|构图|排版|布局)|重做构图|重排图文", value
        ):
            mode = "style"
        elif _RECOMPOSE.search(value) and not re.search(
            r"(?:不要|不用|无需|不必|别)(?:重新|重做|重排|更换|调整|改变)(?:构图|版式|位置|排版|布局)",
            value,
        ):
            mode = "recompose"
        elif re.search(
            r"(?:不要|不用|别|不)(?:保留|沿用|仿照|套用|照着|照原图)(?:原来|原有|原|参考图|的)*(?:布局|版式|构图|排版)|(?:不要|不用|不)仿版",
            value,
        ):
            mode = "style"
        elif index and requested_layout(value):
            mode = "layout"
    return mode


_FEATURE = re.compile(
    r"色|黑底|白底|彩|艳|光|花|字|体$|水墨|手绘|质感|笔触|纸纹|图文|标题|边条|条纹|纹样|装饰|图案|描边|主体|线框|插画|渐变|字体|构图|布局|排版|左文|右文|竖题|#[a-f\d]{6}",
    re.IGNORECASE,
)
_DIRECT = re.compile(
    r"(?P<keep>不要去掉|不要删除|别去掉|保留|沿用|延续|维持|保持|改用|改为|换成)|(?P<avoid>不要再用|不要保留|不要用|不要|不用|不再用|不保留|禁用|去掉|避免|禁止|去除|舍弃|别用)|(?P<rework>重做|重排|重新设计|重新安排|重新绘制|重构)"
)
_GENERIC = re.compile(
    r"^(?:原有|原来|原|之前|这个|那个|参考图的?)?(?:配色|画风|风格|字体|原样|原图|版式|布局|排版|构图|装饰|画面|样式|版式用途|内容|设计)(?:不变|照旧)?$"
)


def _directives(text):
    """Read explicit local directives. Never infer an instruction from a depicted object."""
    if re.search(
        r"[？?]|要不要|能否|是否|可以吗|怎么样",
        without_length_questions(text.replace("，", ",").replace("？", "?")),
    ):
        return
    for clause in re.split(r"[，,。；;！!\n]|但是|不过|而是|同时|然后", text):
        matches = list(_DIRECT.finditer(clause))
        for i, m in enumerate(matches):
            if re.search(r"不|别|禁止|避免|无需|拒绝", clause[: m.start()][-2:]):
                continue
            raw = clause[
                m.end() : matches[i + 1].start() if i + 1 < len(matches) else None
            ]
            for x in re.split(r"[、]|以及|还有|和(?!.{0,3}谐)|与(?!.{0,3}众不同)", raw):
                value = re.sub(
                    r"^(?:参考图中?的?|原有的?|一下|这套的)|(?:不变|即可|吧|就行|但|并|且)$",
                    "",
                    x.strip(" ：:「」“”"),
                )
                if (
                    not 1 < len(value) <= 40
                    or _GENERIC.fullmatch(value)
                    or not _FEATURE.search(value)
                    or re.search(
                        "人物|人像|女孩|照片原件|用户|仿照|文案|标题原文|文字内容|页数|正文|水印以外|重新构图|重做构图",
                        value,
                    )
                ):
                    continue
                yield m.lastgroup, value


def _key(text):
    return (
        re.sub(
            r"(?:配色|颜色|色调|字样|粗体|粗|大字|字体|标题|字|的|色|[，、。,.！! ]|使用|采用|原有)",
            "",
            text,
        ).lower()
        or text
    )


def preferences(style):
    if not isinstance(style, dict):
        return {}
    result = {}
    for key in ("keep", "avoid", "rework"):
        values = style.get(key, [])
        if not isinstance(values, list) or not all(
            isinstance(v, str) and v.strip() for v in values
        ):
            raise ValueError(f"style.{key} 请写成短语列表")
        if values:
            result[key] = list(dict.fromkeys(v.strip() for v in values))
    for value in [str(style.get("authorization", "")), *updates(style)]:
        for target, phrase in _directives(value):
            for key, entries in result.items():
                if target != key and "rework" not in (target, key):
                    entries[:] = [x for x in entries if _key(x) != _key(phrase)]
            entries = result.setdefault(target, [])
            if phrase not in entries:
                entries.append(phrase)
    if set(result.get("keep", ())) & set(result.get("avoid", ())):
        raise ValueError("同一项同时被列为保留和禁止，请按用户最新决定核对。")
    return {k: v for k, v in result.items() if v}


def clean_look(look, layout):
    """Remove a stale instruction as a unit, without flipping a veto to approval."""
    rules = layout.get("art_requests") or {}
    if not rules:
        return look
    kept = []
    for part in re.split(r"[，,；;。\n]|但是|改用|改成|而是", look):
        if not part.strip():
            continue
        conflict = "keep" if _NEGATE.search(part) else "avoid"
        if any(_key(term) in _key(part) for term in rules.get(conflict, [])):
            continue
        kept.append(part)
    return "，".join(kept)


def has_reference(style):
    return isinstance(style, dict) and (
        style.get("decision") == "locked-reference"
        or (style.get("decision") == "selected" and bool(style.get("reference")))
    )


def design_key(spec):
    style = spec.get("style") or {}
    if not isinstance(style, dict):
        return {}
    data = {
        k: style[k]
        for k in (
            "keep",
            "avoid",
            "rework",
            "updates",
            "reference_mode",
            "reference_pages",
            "selected_art",
        )
        if style.get(k)
    }
    if has_reference(style):
        data.update(
            reference=style.get("reference"),
            authorization=style.get("authorization", ""),
        )
    return data


def confirmed_look(look, layout):
    keep = (layout.get("art_requests") or {}).get("keep", [])
    if not keep and not layout.get("art_requests"):
        return look
    base = clean_look(look, layout)
    return "。".join(
        [base, *[("标题使用" if re.search(r"字|体$", t) else "") + t for t in keep]]
    )


def preview_refs(style, pages, root, materials, routes):
    """Preview the actual matching panels. Bind the same files again at choice verification."""
    if not has_reference(style):
        return
    ids = [m["sha256"] for m in materials]
    source = child(root, style.get("reference", ""))
    template = {"image": str(source), "sha256": sha(source)}
    for slide, route in zip(pages, routes, strict=True):
        frame = binding(
            template,
            style,
            slide,
            root,
            child(root, ".slidemuse-reference"),
            write="preview",
        )
        for ref in (frame, frame.get("selected_art")):
            if not ref:
                continue
            if ref["sha256"] not in ids:
                ids.append(ref["sha256"])
                materials.append(ref)
            match = scope(style) == "layout" and ref is frame
            label = "只按本页分区仿版" if match else "只取画风，重新安排画面"
            route.append(
                "附件图 "
                + str(ids.index(ref["sha256"]) + 1)
                + " "
                + label
                + "，不得带入原文字。"
            )


def purpose(slide):
    title = slide.get("title") or next(
        (v["text"] for v in slide.get("items", []) if v["id"] == "_title"), ""
    )
    if slide.get("role") not in {"cover", "agenda", "closing"} and re.match(
        r"^\s*(?:前言|引言|序言|序章|开篇|写在前面|序(?=$|[\s·｜|:：—、])|prologue\b|preface\b)",
        title,
        re.IGNORECASE,
    ):
        return "preface"
    return slide.get("role", "content")


def _box(raw, key):
    if not (
        isinstance(raw, list)
        and len(raw) == 4
        and all(
            type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 1 for v in raw
        )
        and min(raw[2:]) > 0
        and raw[0] + raw[2] <= 1.00000001
        and raw[1] + raw[3] <= 1.00000001
    ):
        raise ValueError(key + " 依次填写左、上、宽、高占比，不可超出原图")


def frame_for(style, slide, *, appearance=False):
    if (
        not isinstance(style, dict)
        or style.get("decision") == "selected"
        and not has_reference(style)
    ):
        return {}
    mode = scope(style)
    if mode != "layout" and not appearance:
        return {}
    frames = style.get("reference_pages", {})
    if not isinstance(frames, dict):
        raise ValueError("style.reference_pages 用页码编号或页面用途对应参考图")  # noqa: TRY004 - invalid JSON field, reported as a validation error
    if not frames:
        if mode == "layout" and has_reference(style):
            from skill_people import stated_subject

            if stated_subject(style, slide):
                return {"person": "subject"}
        return {}
    if not has_reference(style):
        raise ValueError("按参考图逐页对应时请提供 locked-reference 和实际参考图。")
    key = purpose(slide)
    keys = (slide["id"], key, "default")
    if mode != "layout":
        keys += ("cover",)
    chosen = next((k for k in keys if k in frames), None)
    if chosen is None:
        return {}
    entry = frames[chosen]
    allowed = {
        "image",
        "crop",
        "layout",
        "art_side",
        "composition",
        "person",
        "source_sha256",
        "title_box",
    }
    if not isinstance(entry, dict) or set(entry) - allowed:
        raise ValueError(
            slide["id"] + " 参考页须记录图片、实际分区与标题方向，请核对字段"
        )
    if "image" in entry and not (
        isinstance(entry["image"], str) and entry["image"].strip()
    ):
        raise ValueError("参考页 image 须为任务内的相对路径")
    for k in ("crop", "title_box"):
        if k in entry:
            _box(entry[k], slide["id"] + " " + k)
    if "source_sha256" in entry and not re.fullmatch(
        "[a-f0-9]{64}", str(entry["source_sha256"])
    ):
        raise ValueError(slide["id"] + " 参考原图记录无效，请重新量取。")
    if not isinstance(entry.get("layout", ""), str):
        raise ValueError("参考页 layout 用文字说明图文分区、标题方向与留白")  # noqa: TRY004 - invalid JSON field, reported as a validation error
    return entry


def preflight(spec, report, draft):
    """Return one actionable stop; the host identifies references and groups unresolved choices."""
    style = spec.get("style") or {}
    if not has_reference(style):
        return {}
    root = Path(draft).resolve().parent
    source = child(root, style.get("reference", ""))
    if not source.is_file():
        raise ValueError("请先核对任务内的参考原图。")
    mode = scope(style)
    checks = {}
    sheets = {}
    measure, ask, photo = [], [], []
    frames = style.get("reference_pages") or {}
    for slide in report["slides"]:
        key = slide["id"]
        frame = frame_for(style, slide, appearance=True)
        original = child(root, frame.get("image", style["reference"]))
        if not original.is_file():
            raise ValueError(key + " 的参考页不存在，请核对任务内的原图。")
        stamp = frame.get("source_sha256")
        if stamp:
            if original not in checks:
                checks[original] = sha(original)
            if stamp != checks[original]:
                raise ValueError(key + " 量取后原图有变化，请重新核对对应页与裁片。")
        if mode == "layout":
            if not frame.get("crop") and original not in sheets:
                from skill_reference_map import open_page, panels

                im = open_page(original)
                sheets[original] = (
                    not 1.27 <= im.width / im.height <= 2.45 or len(panels(im)) > 1
                )
            if (
                (frames and not frame.get("layout", "").strip())
                or not frame.get("crop")
                and sheets[original]
            ):
                measure.append({"id": key, "purpose": purpose(slide)})
        if slide.get("reference_person") == "ask":
            ask.append(key)
        if slide.get("reference_person") == "original" and not slide.get(
            "visual_materials"
        ):
            photo.append(key)
    if measure:
        return {
            "step": "map_reference",
            "reference": str(source),
            "pages": measure,
            "next": "由助手执行 reference-map 并查看实际裁片。按页面用途补 reference_pages，核对主图、题字方向和人物，不向用户索要内部字段。",
        }
    if ask:
        return {
            "step": "ask_reference_people",
            "pages": ask,
            "next": "参考图里的人物是画面主体。这几页要保留人物，还是换成符合主题的物件？默认换成物件。"
            " 只合并问一次。将原话写入相关页 people_reply，已决定的页不再问。",
        }
    if photo:
        return {
            "step": "check_reference_photo",
            "pages": photo,
            "next": "保留实拍人物请核对指定照片原件并关联 visual_materials。若缺少原件，请说“原照片发给我即可”。不可照画人脸。",
        }
    return {}


def require_ready(spec, report, draft):
    todo = preflight(spec, report, draft)
    if todo:
        raise ValueError(todo["step"] + " " + todo["next"])


def apply(spec, page, slide, config):
    """Measure explicit reference placements. Never lock a location from an auto-written brief."""
    from pro_compose import check_settings, reject_sides

    style = spec.get("style") or {}
    if not isinstance(style, dict):
        return {}, ""
    mode = scope(style)
    choices = preferences(style)
    auth = str(style.get("authorization", ""))
    frame = frame_for(style, slide)
    note = {}
    if mode != "style":
        note["reference_mode"] = mode
    if choices:
        note["art_requests"] = choices
    if has_reference(style):
        note["reference_purpose"] = purpose(slide)
        if style.get("decision") == "selected" or style.get("selected_art"):
            note["selected_art"] = True
    if mode == "layout":
        for k in ("composition", "art_side"):
            if k in frame:
                config[k] = frame[k]
        from skill_people import frame_words

        decision = slide.get("reference_person")
        if decision:
            note["reference_person"] = decision
        note["reference_layout"] = frame_words(
            frame.get("layout", "").strip(), decision
        )
        if frame.get("title_box"):
            note["reference_title_box"] = frame["title_box"]
    elif mode == "recompose" and not config.get("authorization"):
        config.update(art_side="auto", composition="auto")
        if has_reference(style) and (
            axis := source_axis(frame_for(style, slide, appearance=True))
        ):
            note["prior_axis"] = axis
        auth = ""
    if reject_sides("。".join(["不要" + v for v in choices.get("avoid", [])])):
        config["avoid_side"] = True
    check_settings(config)
    return note, auth


def wording(layout):
    from skill_people import scenery

    mode = layout.get("reference_mode")
    requests = layout.get("art_requests") or {}
    notes = []
    if mode == "layout":
        notes.append(
            "本页沿用同用途参考页的主次、图文分区、题字方向、装饰轮廓与留白。只替换为本页原文和对应物象，不带入样图文字、店名、水印或展示外框。"
        )
        if layout.get("reference_layout"):
            notes.append("参考页分区要求为“" + layout["reference_layout"] + "”。")
    elif mode == "recompose":
        notes.append(
            "保持原有画风和本页用途，重新构图。重新安排主次、图文位置、取景与装饰，不能仅替换文字或主体。"
        )
    if layout.get("reference_purpose") and mode != "layout":
        notes.append(
            "参考附件只取画风，图文位置和主体造型另拟。不得照搬原题、商标、水印或展示外框。"
        )
    for k, label in (
        ("keep", "必须保留"),
        ("avoid", "不得使用"),
        ("rework", "重新设计"),
    ):
        values = [scenery(s) if k != "avoid" else s for s in requests.get(k, [])]
        if any(values):
            notes.append(label + "“" + "、".join(v for v in values if v) + "”。")
    if layout.get("selected_art"):
        notes.append("最后两张附件依次为本页参考和选定画风的单格实图。单格仅用于画风。")
    if notes:
        notes.append("以上要求不印在页面上。")
    return "".join(notes)


def source_axis(frame):
    """Identify the old reading direction only to avoid repeating or mirroring it."""
    desc = frame.get("layout", "")
    box = frame.get("title_box")
    if ("左" in desc and "右" in desc) or re.search(
        r"横向并列|左右|[两二三四]列|双栏", desc
    ):
        return "across"
    if ("上" in desc and "下" in desc) or re.search(r"上下|[两二三四]行", desc):
        return "stack"
    if box and not 0.36 <= box[0] + 0.5 * box[2] <= 0.64:
        return "across"
    if re.search(r"居中|正中|中央|对称", desc):
        return "center"
    return ""


def fresh_axis(layout):
    axis = layout.get("prior_axis")
    purpose = layout.get("reference_purpose")
    if axis == "across":
        if purpose == "cover":
            return (
                "新封面改走纵向阅读，主标题在上方居中，按实际字数断行，主体重心落在页面中轴的中下部，"
                "从中心向两侧舒展，短副题利用下方空隙。不要左右分置主图和题字。"
            )
        if purpose == "section-divider":
            return (
                "新章页用一道贯穿全幅的主物轮廓围出中心留白，章名和短文叠放在轮廓内的干净底色上。"
                "不沿用两边分栏的形式。"
            )
        if purpose == "agenda":
            return "目录改为依次向下阅读，条目顺序明确，插图与每项交错呼应，不做等宽并列栏。"
    if axis == "center":
        return "改用不对称的流动轮廓与错位题字，不能将主物放在正中的对称画框里。"
    if axis == "stack":
        return "把图文沿着画面主物的起伏穿插组织，留整块干净的字区，不能简单地把原图上下两块互换。"
    return ""


def title_override(headline, notes):
    for term in reversed((notes.get("art_requests") or {}).get("keep", [])):
        if (
            "渐变" in term
            and re.search(r"标题|字|体$", term)
            and headline.get("effect") == "gradient"
        ):
            headline["effect_name"] = "沿用指定的" + term
            break


def new_composition(layout):
    """For a structural page let its own illustration lead without an inherited template."""
    from skill_pairing import instructions

    purpose = layout.get("reference_purpose")
    cue = {
        "cover": "题名醒目。将新主题的独特物象和题字设计成同一个视觉中心，利用轮廓留白排副题。",
        "agenda": "每一项独立可读，按条目顺序安排有联系的图与标题，检查数量，区分层级。",
        "preface": "引言先读完，环境或物件从文字边缘自然过渡。原段落的顺序不能打乱。",
        "section-divider": "先读章名，再读本章信息。用本章独有的形态组织留白，换掉封面的主次和装饰组合。",
        "closing": "收住主题，呼应开场的色彩，另选物象与题字的关系，留足余白。",
    }
    if purpose not in cue or layout.get("fixed"):
        return ""
    head = layout["headline"]
    return (
        cue[purpose]
        + fresh_axis(layout)
        + "沿用已定的标题笔形和配色。"
        + head["effect_name"]
        + "。"
        + instructions(layout, concise=True)
        + "图文围绕本页物象组织，不照搬参考页或简单左右翻转。"
    )


def template_instructions(layout):
    from skill_pairing import instructions

    family = layout["headline"]["local_name"]
    return (
        f"按本页参考保留版式。题字沿用参考页的笔形与方向，字形可参考{family}。按实际字数调整字距和文字框。"
        "按原文逐项核对，正文和图注就近对应，不挤压文字。"
        + instructions(layout, concise=True)
    )


def binding(reference, style, slide, root, jobs, *, write=False):
    """A contact sheet is not a page. Reproduce every crop when checking a job."""
    if has_reference(style) and (
        style.get("decision") == "selected" or style.get("selected_art")
    ):
        if style.get("decision") == "selected" and write != "preview":
            tile = {k: reference[k] for k in ("image", "sha256")}
        elif style.get("selected_art"):
            item = style["selected_art"]
            path = child(root, item["image"])
            if sha(path) != item["sha256"]:
                raise ValueError("原来选定的单格已改变，请重新核对实际选择。")
            tile = {"image": str(path), "sha256": item["sha256"]}
        else:
            tile = None
        if tile:
            source = child(root, style["reference"])
            reference = dict(
                reference, image=str(source), sha256=sha(source), selected_art=tile
            )
    frame = frame_for(style, slide, appearance=True)
    if not frame or not (
        frame.get("image") or frame.get("crop") or frame.get("source_sha256")
    ):
        return reference
    from hashlib import sha256

    from PIL import Image, ImageOps

    image = child(root, frame.get("image", style.get("reference", "")))
    payload = image.read_bytes()
    if (
        frame.get("source_sha256")
        and frame["source_sha256"] != sha256(payload).hexdigest()
    ):
        raise ValueError(slide["id"] + " 原参考图已变化，请重新核对。")
    with Image.open(io.BytesIO(payload)) as original:
        if (
            original.format not in {"PNG", "JPEG", "WEBP"}
            or getattr(original, "n_frames", 1) != 1
        ):
            raise ValueError("参考图须为单张 PNG、JPEG 或 WEBP")
        original.load()
        crop = frame.get("crop")
        if not crop:
            return dict(reference, image=str(image), sha256=sha256(payload).hexdigest())
        im = ImageOps.exif_transpose(original)
        x, y, w, h = crop
        box = (
            round(im.width * x),
            round(im.height * y),
            round(im.width * (x + w)),
            round(im.height * (y + h)),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError("参考图裁片为空，请核对画窗范围")
        stream = io.BytesIO()
        cut = im.crop(box).convert("RGBA" if "A" in im.getbands() else "RGB")
        cut.info.clear()
        cut.save(stream, format="PNG", compress_level=2)
    file = child(jobs, "reference-" + slide["id"] + ".png")
    digest = sha256(stream.getvalue()).hexdigest()
    if write == "preview":
        jobs.mkdir(exist_ok=True)
        file = child(jobs, digest + ".png")
        if not file.exists():
            with file.open("xb") as dst:
                dst.write(stream.getvalue())
        if sha(file) != digest:
            raise ValueError("预览参考裁片已变化，请保留原件后重新量取。")
    elif write:
        with file.open("xb") as dst:
            dst.write(stream.getvalue())
    elif not file.is_file() or sha(file) != digest:
        raise ValueError(slide["id"] + " 的参考图裁片已变化，请重新核对")
    return dict(
        reference,
        image=str(file),
        sha256=digest,
        source_sha256=sha256(payload).hexdigest(),
        crop=crop,
    )


def inherit(a):
    """Transfer a confirmed art direction to a sibling draft. No page or approval is copied."""
    import json

    from pro_common import get, norm
    from skill_workflow import QUESTION, selection_ready, style_decided

    previous, new = get(a.source), get(a.draft)
    style = previous.get("style")
    reply = a.reply.strip()
    if not reply or QUESTION.search(without_length_questions(norm(reply))):
        raise ValueError("请记录明确的扩页或改稿要求，提问不会改稿。")
    fresh_style = new.get("style")
    changed = bool(fresh_style and fresh_style != style)
    proposal = re.sub(
        r"(?:不(?:想|要|用|必|再)?|无需|别)(?:再)?(?:换|更换|切换)(?:原有|原)?(?:风格|画风)",
        "不变",
        reply,
    )
    switch = bool(
        re.search(
            r"(?:换个?|换成|改用|改成|改为|更换|换为|切换到).{0,18}(?:画风|风格|配色|色调|水墨|手绘|插画|摄影|极简|风|参考图)|重新指定",
            positive_style(proposal),
        )
    )
    if switch:
        if not (
            changed
            and isinstance(fresh_style, dict)
            and fresh_style.get("decision") in {"specified", "locked-reference"}
            and str(fresh_style.get("authorization", "")).strip() == reply
            and style_decided(fresh_style)
            and str(fresh_style.get("visual_spec", "")).strip()
            and not fresh_style.get("updates")
            and not re.search(r"重选|先看|稍后|再选|换个风格$|换个画风$", reply)
        ):
            raise ValueError(
                "请按用户明确指定的新画风另写 style、visual_spec 和 authorization。若只要求重选，请先展示真实预览。"
            )
        style = dict(fresh_style)
    elif changed or re.search(
        r"换个?画风|换个?风格|重选|另选|重新选|"
        r"(?:不要|不再|不必|不用|别|不)(?:再)?(?:沿用|保留|参考|延续|照着)(?:原来|原有|原|之前|旧|这个|的)*(?:画风|风格|参考图)|"
        r"先.{0,5}看.{0,4}(?:风格|预览|六宫格)",
        proposal,
    ):
        raise ValueError(
            "新稿有不同的画风或仍待决定，请先核对用户新要求，保留两个版本。"
        )
    elif not re.search(
        r"延续|沿用|保持|保留|不变|照旧|不换|沿袭|新增|扩到|扩充|扩展|扩页|加到|重新构图|重做构图|借鉴|继续用",
        proposal,
    ):
        raise ValueError("请记录明确要求沿用、扩页或重新构图的原话。提问不会改稿。")
    if not isinstance(style, dict) or not str(style.get("visual_spec", "")).strip():
        raise ValueError("原稿没有可供沿用的画风说明。")
    target = Path(a.out).resolve()
    root = Path(a.draft).resolve().parent
    if target.parent != root or target.suffix.lower() != ".json":
        raise ValueError(
            "请将新副本存为新稿同目录下的另一份 JSON，保留原有图件相对路径。"
        )
    if not isinstance(new.get("slides"), list) or not new["slides"]:
        raise ValueError("请先写出新增或修改后的逐页正文与图示。")
    if style.get("decision") == "selected":
        from pro_content import validate
        from pro_gallery import chosen

        if not a.gallery or not selection_ready(
            previous, validate(previous), a.source, a.gallery
        ):
            raise ValueError("请用原选择目录核对已经展示并选中的真实单格。")
        selected = chosen(a.gallery)
        ref = Path(selected["image"]).resolve()
        if not ref.is_relative_to(root) or sha(ref) != selected["sha256"]:
            raise ValueError("请让新稿与原风格目录在同一任务内，核对原来的单格图。")
        if has_reference(style):
            style = dict(
                style,
                decision="locked-reference",
                selected_art={
                    "image": ref.relative_to(root).as_posix(),
                    "sha256": selected["sha256"],
                },
            )
        else:
            style = dict(
                style,
                decision="locked-reference",
                reference=ref.relative_to(root).as_posix(),
                authorization="沿用用户已选的参考图。" + reply,
                reference_mode="style",
            )
            style.pop("reference_pages", None)
        for key in ("option", "choice"):
            style.pop(key, None)
    elif not style_decided(style):
        raise ValueError("原稿画风尚未确定，不能替用户做选择。")
    elif style.get("decision") == "locked-reference":
        if not switch and Path(a.source).resolve().parent != root:
            raise ValueError("沿用参考图时请把新稿放在原稿同目录，防止同名图片混用。")
        if not child(root, style.get("reference", "")).is_file():
            raise ValueError("原稿引用的参考图已移动。")
    if not switch:
        style = dict(style, updates=[*updates(style), reply])
    if not style_decided(style):
        raise ValueError("这条改稿要求涉及新的风格决定，请按原话单独核对。")
    mode = scope(style)
    requests = preferences(style)
    new["style"] = style
    if not switch and mode == "layout" and has_reference(style):
        from skill_people import page_choices

        old = {p.get("id"): p for p in previous["slides"] if p.get("id")}
        for page in new["slides"]:
            prior = old.get(page.get("id"), {})
            if (
                "people_reply" not in prior
                or "people_request" in page
                or "people_request" in new
                or page.get("people_reply", prior["people_reply"])
                != prior["people_reply"]
            ):
                continue
            # Reuse a page answer only on an unchanged page. A newer decision takes precedence.
            if dict(page, people_reply=prior["people_reply"]) == prior:
                page["people_reply"] = prior["people_reply"]
                for answer, part in page_choices(reply, page):
                    page["people_reply"] = part
    if new["slides"] != previous.get("slides") and (
        new.get("content_authorization") == previous.get("content_authorization")
    ):
        new.pop("content_approved", None)
        new.pop("content_authorization", None)
    with target.open("x", encoding="utf8", newline="\n") as f:
        json.dump(new, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return {
        "ok": True,
        "draft": str(target),
        "reference_mode": mode,
        "pages": len(new["slides"]),
        "requests": requests,
        "style_changed": switch,
        "can_deliver": False,
        "image_calls": 0,
        "next": "核对新增页的内容授权及配图。先比较封面和章节页的实际效果，再继续其余页。",
    }
