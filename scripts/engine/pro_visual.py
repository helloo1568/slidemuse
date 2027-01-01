"""Bind complete on-slide copy and the illustrated relationships to the same page."""

from __future__ import annotations

import json
import math
import re
from difflib import SequenceMatcher

from pro_common import clean_word, digest, norm, safe_id
from pro_plan import instructions
from pro_words import guidance

PLAN_VERSION = 3

GRAMMAR = {
    "process": "沿同一人、物或信号的变化画出路径。把动作发生的位置、交接和结果画清楚。线路只表示先后，除非文案给出实际时长。",
    "comparison": "用同一视角或对齐的行列让差别直接可见。比较对象、单位、分母就近对应。没有可比尺度时不要用面积、条长或图标数量暗示比例。",
    "structure": "用整体与局部、剖面或放大细节，展示各部分在哪里、怎样连接、怎样分工。引线要落到对应部件。",
    "mechanism": "展示触发条件、实际作用位置和可观察结果。让前后变化在图上看得出来。不要把假设画成已验证的因果。",
    "spatial": "交代真实的相对位置、连通关系或流向。可以用概念示意，不能编造地理边界、线路、地点或距离。",
    "timeline": "每个时间点对应一个不同的状态或动作。区分目标与实绩，未给出数值变化时不用上升曲线或等距刻度暗示速度。",
    "evidence": "主证据清晰可辨，再用局部细节或对照解释它如何支持结论。保留原件，禁止编造实验结果、截图、图表和现场照片。",
    "overview": "把主题、范围或章节落实在一幅有具体联系的画面里。标题是阅读起点，主体能交代内容，保留呼吸空间。",
    "closing": "用同一视觉线索把开始和结果联系起来，以一个清晰的收束画面结束，保留简练文字。",
    "typography": "用户指定纯文字。只用字形、字号和对齐表达层次，不另外配图。",
}
SCHEMATIC = {
    "process",
    "comparison",
    "structure",
    "mechanism",
    "spatial",
    "timeline",
    "evidence",
}
# These are prompts for a style or a layout. They give no information about what is depicted.
VAGUE = re.compile(
    r"^(?:参考|沿用|保持|按照|遵循|延续|使用)?(?:原来|上一页|本页|既定|统一|原有|原图|模板|原|指定|参考图)?(?:的)?"
    r"(?:主视觉|风格|画面|布局|主题|配色|构图|插画|背景|内容|效果|图案|数字|文字|数据|大图|大标题|大数字|装饰|简约|科技感|留白|一致|不变|为主|即可|位置|图标|图文|说明|卡片|丰富|突出|图示|图表|配图|高清|海报|展示|相关|通用|好看|精美|排版|元素|和|与|信息密度|加强|提高|高|图|或|一张|一幅|一个|若干|多个|对应|增加|放置|绘制|[0-9一二三四五六七八九十])+$"
)


def _specific(text, field):
    from pro_content import draw_sources

    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"visual_plan 的 {field} 不能为空")
    if draw_sources(text) or re.search(
        r"(?:https?://|file://|[a-zA-Z]:[\\/]|source_refs|speaker_notes)",
        text,
        re.IGNORECASE,
    ):
        raise ValueError(
            f"{field} 只写可画的对象与关系。内部出处、文件和备注留在工作记录"
        )
    return text.strip()


def _plain(value):
    return re.sub(r"[\W_]+", "", norm(value))


def _same(a, b):
    a, b = _plain(a), _plain(b)
    return a == b or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.93


def plan_for(raw, slide):
    """Parts describe independent things the reader can learn, not rectangles on the slide."""
    requested = raw.get("visual_plan")
    if requested is None:
        # The initial copy review and older saved drafts may lack a plan.
        # They cannot be sent silently to the new image generator.
        return None
    if not isinstance(requested, dict) or set(requested) != {
        "kind",
        "relation",
        "parts",
    }:
        raise ValueError("visual_plan 请填写 kind、relation 和 parts")
    kind = requested["kind"]
    if not isinstance(kind, str) or kind not in GRAMMAR:
        raise ValueError("未知图示类型，请选 " + " / ".join(GRAMMAR))
    compact = slide["brief"]
    if kind == "typography":
        request = raw.get("density", {}).get("user_request", "")
        if not compact or not re.search(
            r"纯文[字本]|只[要放留用].{0,5}(?:文字|字|标题)|不要配图|不配图|仅文字|text[ -]only|without (?:any )?(?:images|pictures)",
            request,
            re.IGNORECASE,
        ):
            raise ValueError("仅用户明确要求纯文字的简页才使用 typography")
    if not compact and kind not in SCHEMATIC:
        raise ValueError("正文要表达具体关系，不能套用封面或结束页")
    relation = _specific(requested["relation"], "relation")
    items = {item["id"]: item for item in slide["items"]}
    visible = [clean_word(t["text"]) for t in slide["items"]]
    if (
        len(_plain(relation)) < 6
        or VAGUE.fullmatch(_plain(relation))
        or clean_word(relation) in visible
    ):
        raise ValueError(
            "relation 请指明读者能从哪些图形之间的联系看出什么，不能重复标题或风格"
        )
    parts = requested["parts"]
    if not isinstance(parts, list) or len(parts) < (1 if compact else 2):
        raise ValueError(
            "逐页列出图上要看见的内容。正文至少有两个可区分的观察点，可以在同一张图里"
        )
    checked = []
    used_refs, identifiers = set(), set()
    substantive = set()
    for part in parts:
        if not isinstance(part, dict) or set(part) != {"id", "at", "draw", "refs"}:
            raise ValueError("每个图示观察点都需要 id、at、draw、refs")
        key = safe_id(part["id"])
        if key.casefold() in identifiers:
            raise ValueError("图示观察点编号重复 " + key)
        identifiers.add(key.casefold())
        at = _specific(part["at"], key + ".at")
        draw = _specific(part["draw"], key + ".draw")
        if (
            len(_plain(draw)) < 4
            or VAGUE.fullmatch(_plain(draw))
            or clean_word(draw) in visible
            or _same(draw, relation)
            or any(_same(draw, p["draw"]) for p in checked)
        ):
            raise ValueError(
                key
                + " 要写出不同的实物、动作、可比较的形态或证据细节，不能只列样式、抄文案或重复上一项"
            )
        refs = part["refs"]
        if (
            not isinstance(refs, list)
            or not refs
            or not all(isinstance(v, str) and v in items for v in refs)
        ):
            raise ValueError(
                key + " 的 refs 应指向本页的上屏文字编号，不能引用备注或内部记录"
            )
        if len(refs) != len(set(refs)) or any(
            items[v]["role"] == "source" for v in refs
        ):
            raise ValueError(key + " 的 refs 有重复项或指向了来源")
        semantic = {
            v for v in refs if items[v]["role"] not in {"source", "unit", "title"}
        }
        if not semantic and not compact:
            raise ValueError(
                key + " 需要对应具体的正文信息，数字的单位或标题不能单独作为图示依据"
            )
        substantive.update(semantic)
        used_refs.update(refs)
        checked.append({"id": key, "at": at, "draw": draw, "refs": list(refs)})
    if not compact and len({norm(items[k]["text"]) for k in substantive}) < 2:
        raise ValueError("正文观察点不能全部复述同一条信息。请区分证据、细节或比较对象")
    if (
        not compact
        and slide["proof_ids"]
        and not used_refs.intersection(slide["proof_ids"])
    ):
        raise ValueError("图示没有承载本页证据。请把实际证据与对应对象相连")
    return {"kind": kind, "relation": relation, "parts": checked}


def key_for(plan):
    return tuple(sorted(_plain(p["draw"]) for p in plan["parts"]))


def material_links(page, plan):
    """A figure belongs to a specific observation. Never infer content from the style example."""
    links = page.get("visual_materials", [])
    if not isinstance(links, list):
        raise ValueError("visual_materials 应是图件列表")  # noqa: TRY004 - report all draft errors together
    points = {p["id"] for p in plan["parts"]}
    result = []
    for item in links:
        if not isinstance(item, dict) or set(item) != {"part", "image", "focus"}:
            raise ValueError("每份本页参考图需要 part、image 和 focus")
        part, image = item["part"], item["image"]
        if (
            not isinstance(part, str)
            or part not in points
            or plan["kind"] == "typography"
        ):
            raise ValueError("参考图必须对应本页实际画出的观察点")
        if not isinstance(image, str) or not image.strip():
            raise ValueError("参考图需提供相对于稿件目录的图片文件名")
        focus = _specific(item["focus"], "focus")
        if len(_plain(focus)) < 4 or VAGUE.fullmatch(_plain(focus)):
            raise ValueError("focus 请写出参考图上需要准确保留的结构、细节或尺度")
        if any(r["part"] == part and r["image"] == image for r in result):
            raise ValueError("同一原图与同一观察点只需关联一次")
        result.append({"part": part, "image": image, "focus": focus})
    return result


def bind_materials(slide, root):
    from PIL import Image
    from pro_common import child, sha

    bound = []
    for record in slide.get("visual_materials", []):
        path = child(root, record["image"])
        if not path.is_file() or path.suffix.lower() not in (
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
        ):
            raise ValueError(
                slide["id"] + " 参考图必须是稿件目录内的 PNG、JPEG 或 WebP 图片"
            )
        with Image.open(path) as im:
            if (
                im.format not in ("PNG", "JPEG", "WEBP")
                or getattr(im, "n_frames", 1) != 1
            ):
                raise ValueError("参考图需为静态图片")
            im.verify()
        bound.append({**record, "image": str(path), "sha256": sha(path)})
    return bound


def prompt_for(slide, look, brief, show_sources=False):
    """Bind approved strings to their referents. Private notes and internal IDs never enter the prompt."""
    from skill_composition import page_art, style_words

    layout = slide.get("layout", {})
    from skill_people import scenery, subject_rule

    request = slide.get("people_request", "")
    look = scenery(look, "沿用指定的色彩、字体和材质")
    if not request:
        brief = scenery(brief)
    plan = page_art(slide["visual_plan"], layout)
    from skill_composition import reference_art
    from skill_reference import clean_look, wording

    look = clean_look(look, layout)
    if layout.get("reference_mode") == "layout":
        look = reference_art(look, style=True)
    elif layout and (
        not layout.get("fixed") or layout.get("reference_mode") == "recompose"
    ):
        look = style_words(look)
    if request_note := wording(layout):
        look += "\n" + request_note
    values = {t["id"]: t["text"] for t in slide["items"]}
    header = [
        "生成一张完整横版 16:9 幻灯片图片，画幅 2048×1152。整幅平面、正面满版、边缘清晰。只画当前一页。",
        subject_rule(request, slide.get("reference_person")),
        "美术风格",
        look.strip(),
        "本页如何读图",
        (
            layout["design"]["focus"]
            if layout
            and layout.get("reference_mode") != "layout"
            and layout.get("panel", {}).get("family")
            else GRAMMAR[plan["kind"]]
        ),
        plan["relation"],
    ]
    if brief:
        from skill_review import scene_brief

        scene = scene_brief(brief, layout)
        if scene and scene != plan["relation"]:
            header.append(scene)
    if guidance(slide):
        header.append(guidance(slide))
    if slide.get("layout"):
        header.append(instructions(slide))
    if slide.get("visual_first"):
        header.append(
            "图示承担解释，短标签要紧靠实物或测量区间。通过动作、结构或统一尺度让人直接读出标题的判断。不要自行补上一段解释或再画一张数据卡。"
        )
    if slide.get("visual_materials"):
        header.append(
            "以下是随本页提供的内容参考图，按输入顺序编号。只取指定细节，图中的题注、图号、水印、标志、原文和其他数据不要印到成图。风格参考如有则排在内容图之后。"
        )
        for n, item in enumerate(slide["visual_materials"], 1):
            loc = next(
                part["at"] for part in plan["parts"] if part["id"] == item["part"]
            )
            header.append(f"参考图 {n} 用在{loc}，保留{item['focus']}")
    detailed = slide.get("text_density", {}).get("mode") == "report"
    if detailed:
        sequence = [
            str(n)
            for n, row in enumerate(slide["items"], 1)
            if row["role"] == "subheading"
        ]
        if sequence:
            header.append(
                "以下原文按空行分段。第"
                + "、".join(sequence)
                + "段用小标题字重，紧邻后面的正文。段号和排版说明都不印。"
            )
        header.append(
            "先排原文，再配图。仅印下面的原文，每段完整出现一次。"
            "首段用主标题字号，各组按指定位置排印，组内保持原文顺序。不要加栏目名、前缀或序号。"
        )
    else:
        header.append(
            "构图与印字位置。只印引号内的原文，引号本身不印。每句只在指定位置出现一次。"
        )
    routed = set()

    def group(refs):
        return " ".join(json.dumps(values[r], ensure_ascii=False) for r in refs)

    if not detailed and "_title" in values:
        header.append("主标题　" + group(["_title"]))
        routed.add("_title")
    if detailed:
        # Prefixes such as 导读 and 正文 can leak onto the artwork.
        header.append("\n" + "\n\n".join(row["text"] for row in slide["items"]) + "\n")
        routed.update(values)
        header.append(
            "以上原文结束。以下说明仅用于画插图，不印字。插图与上述正文紧邻，勿遮挡文字。"
        )
    for part in plan["parts"]:
        fresh = [r for r in part["refs"] if r not in routed]
        attached = (
            ""
            if detailed
            else (
                "　就近排印 " + group(fresh)
                if fresh
                else "　与前述文字相连，不重复排字。"
            )
        )
        header.append(part["at"] + "　" + part["draw"] + attached)
        routed.update(part["refs"])
    for item in slide["items"]:
        if item["id"] not in routed:
            placement = {
                "claim": "主结论",
                "reason": "读图结论",
                "boundary": "适用范围",
                "action": "建议",
                "source": "获准署名",
                "evidence": "读图依据",
            }.get(item["role"], "补充文字")
            header.append(placement + "　" + group([item["id"]]))
    if detailed:
        header.append(
            "插图解释文字中的具体对象和变化，给正文保留整齐的段落空间。需要压缩时先缩减装饰，不能省略文字。"
        )
    elif not slide["brief"]:
        header.append(
            "让图本身承担解释。遮住文字仍能从主体的动作、相对位置或形态看出主要关系。用一个连贯构图组织细节。避免占满画面的风景、装饰图标、无关光效、重复卡片和单列数字海报。"
        )
    header.append(
        "层级清晰，投影可读。标注贴近对象且不遮挡关键细节。准确保留字词、数字、小数点、单位和标点。只使用指定文字，勿印布局指令、参考图内容、页眉、页码、水印或额外脚注。不要虚构刻度、数值、标识或趋势。"
    )
    if layout and layout.get("navigation"):
        header[-1] = header[-1].replace("页眉、页码", "未指定的页眉、页码")
    if show_sources:
        header.append("署名只限逐字清单中批准的内容。")
    return "\n".join(header)


def _match_refs(slide, lines):
    """Suggest nearby labels, keeping ambiguities. They are never treated as proof of a drawing."""
    text = {e["id"]: clean_word(e["text"]) for e in slide["items"]}
    anchors = {}
    for part in slide["visual_plan"]["parts"]:
        ids = []
        for row in lines:
            s = clean_word(row["text"])
            if len(s) < 2:
                continue
            if any(
                len(text[k]) >= 2 and (text[k] in s or s in text[k])
                for k in part["refs"]
            ):
                ids.append(row["id"])
        anchors[part["id"]] = ids
    return anchors


def diagram_edges(image, lines):
    """Find visible transitions outside detected words, never infer the meaning of a diagram from this."""
    import cv2
    import numpy as np

    width, height = image.size
    rw, rh = 960, round(960 * height / width)
    rgb = cv2.resize(
        np.asarray(image.convert("RGB")), (rw, rh), interpolation=cv2.INTER_AREA
    )
    # Include colour-only transitions, e.g. similar lightness fills in a comparison.
    edges = cv2.Canny(cv2.GaussianBlur(rgb, (3, 3), 0), 22, 62)
    for line in lines:
        x, y, w, h = line["ocr_box_px"]
        x0, y0 = max(0, int(x * rw / width) - 3), max(0, int(y * rh / height) - 3)
        x1, y1 = (
            math.ceil((x + w) * rw / width) + 3,
            math.ceil((y + h) * rh / height) + 3,
        )
        edges[y0:y1, x0:x1] = 0
    return edges


def compare_art(page, image, history):
    """Warn on reused illustrations behind new words. Compare only shared, unmasked pixels."""
    import cv2
    import numpy as np

    w, h = 128, 72
    rgb = cv2.resize(
        np.asarray(image.convert("RGB")), (w, h), interpolation=cv2.INTER_AREA
    )
    free = np.ones((h, w), dtype=bool)
    for line in page["observed"]:
        x, y, width, height = line["ocr_box_px"]
        left = max(0, int(w * x / image.width) - 1)
        top = max(0, int(h * y / image.height) - 1)
        right = math.ceil(w * (x + width) / image.width) + 1
        bottom = math.ceil(h * (y + height) / image.height) + 1
        free[top:bottom, left:right] = False
    # Avoid confusing a common white canvas, a brand border or flat fill with shared art.
    edge = cv2.Canny(rgb, 22, 62) > 0
    for other, prior, other_free, other_edge in history:
        match = page["sha256"] == other["sha256"]
        if not match:
            both = free & other_free
            detailed = both & (edge | other_edge)
            if both.sum() < w * h * 0.28 or detailed.sum() < 90:
                continue
            delta = cv2.absdiff(rgb, prior).max(axis=2)
            match = (
                float(delta[both].mean()) < 4.0
                and float((delta[detailed] > 14).mean()) < 0.10
            )
        if match:
            page.setdefault("similar_pages", []).append(other["id"])
            other.setdefault("similar_pages", []).append(page["id"])
    history.append((page, rgb, free, edge))


def art_notice(page):
    if not page.get("similar_pages"):
        return []
    return [
        "与 "
        + "、".join(page["similar_pages"])
        + " 遮字后的画面相似。请比较主体的变化，说明是否有意沿用，或重画本页"
    ]


def image_signals(slide, image, lines):
    """Dense type, visual texture and a multi-part explanation are different observations."""
    import numpy as np

    plan = slide["visual_plan"]
    edges = diagram_edges(image, lines)
    cells = [
        [int(np.count_nonzero(cell)) for cell in np.array_split(row, 16, axis=1)]
        for row in np.array_split(edges, 9, axis=0)
    ]
    small = [
        a["id"]
        for a in lines
        if len(clean_word(a["text"])) > 2
        and a.get("confidence", 0) >= 0.85
        and a["ocr_box_px"][3] * 960 / image.width < 12
    ]
    from skill_design import observe

    appearance = observe(slide, image, lines)
    reasons = list(appearance["attention"])
    if not slide["brief"] and sum(n >= 12 for row in cells for n in row) < 6:
        reasons.append(
            "遮住文字后仅少数区域有明显图形。检查是否只有标题、装饰或孤立大数字"
        )
    if small:
        reasons.append(
            "在宽 960 像素预览中部分字框低于 12 像素。复核正文和图注能否读清"
        )
    return {
        "plan_id": digest(plan),
        "appearance": appearance,
        "kind": plan["kind"],
        "points": [p["id"] for p in plan["parts"]],
        "label_candidates": _match_refs(slide, lines),
        "small_text_ids": small,
        "edge_grid": cells,
        "attention": reasons,
    }


def empty_observation(signal):
    return {
        "legible": False,
        "relationship": "",
        "points": [{"id": key, "box_pct": [], "seen": ""} for key in signal["points"]],
        "attention_notes": "",
    }


def _box_pct(raw):
    if (
        not isinstance(raw, list)
        or len(raw) != 4
        or not all(type(v) in (float, int) and math.isfinite(v) for v in raw)
    ):
        raise ValueError("请在实际图上给出 box_pct，依次为左、上、宽、高的百分数")
    x, y, w, h = raw
    if min(x, y) < 0 or min(w, h) <= 0 or x + w > 100.00001 or y + h > 100.00001:
        raise ValueError("图示核对区域越界或为空，请按实际图上百分数填写")
    return x, y, x + w, y + h


def _overlap(a, b):
    x, y, r, bottom = a
    l, t, u, v = b
    inter = max(0, min(r, u) - max(x, l)) * max(0, min(bottom, v) - max(y, t))
    return inter / ((r - x) * (bottom - y) + (u - l) * (v - t) - inter)


def _observed(text):
    return (
        isinstance(text, str)
        and len(clean_word(text)) >= 6
        and not re.fullmatch(
            r"(?:通过|清晰|没有问题|均可读|符合要求|有关系|没问题|全部|正常|一致|正确|核对|无误|已检查|看得清|ok|pass)+",
            _plain(text),
            re.IGNORECASE,
        )
    )


def verify_visual(page, review, slide=None, image=None):
    """Require location-specific, human-readable observations and a link between them."""
    label = page["id"]
    signal = page.get("visual")
    if not signal or (slide and signal.get("plan_id") != digest(slide["visual_plan"])):
        raise ValueError(label + " 缺少当前图示计划的成图检查，请重新运行 image-check")
    obs = review.get("visual")
    if (
        not isinstance(obs, dict)
        or obs.get("legible") is not True
        or not _observed(obs.get("relationship"))
    ):
        raise ValueError(
            label + " 请在展示尺寸检查可读性，说明从实际画面能读出什么关系"
        )
    if (
        signal["attention"]
        or page.get("similar_pages")
        or page.get("design_attention")
        or page.get("space", {}).get("attention")
    ) and not _observed(obs.get("attention_notes")):
        raise ValueError(
            label
            + " 请针对疏密、对比度、小字、图形不足或画面重复的提示查看实际画面，必要时重新生图"
        )
    points = obs.get("points")
    if (
        not isinstance(points, list)
        or not all(isinstance(v, dict) for v in points)
        or [p.get("id") for p in points] != signal["points"]
    ):
        raise ValueError(label + " 请逐项核对所有图示观察点及其顺序")
    plan = slide["visual_plan"] if slide else None
    if plan and _same(obs["relationship"], plan["relation"]):
        raise ValueError(label + " 请记录实际看到的关系，不能照抄生图指令")
    edges = None
    if image is not None:
        if (
            not slide
            or image.size != tuple(page["size"])
            or image_signals(slide, image, page["observed"]) != signal
        ):
            raise ValueError(label + " 画面或图示检查结果有变化，请重新核对")
        if plan["kind"] != "typography":
            edges = diagram_edges(image, page["observed"])
    boxes = []
    seen = [obs["relationship"]]
    if slide:
        seen.extend(e["text"] for e in slide["items"])
        seen.extend(p["draw"] for p in plan["parts"])
    for part in points:
        hint = label + "/" + part["id"]
        text = part.get("seen")
        if not _observed(text) or any(_same(t, text) for t in seen):
            raise ValueError(
                hint + " 需写此处独有的实际图形、位置或动作，不能抄文案或计划"
            )
        seen.append(text)
        try:
            rect = _box_pct(part.get("box_pct"))
        except ValueError as exc:
            raise ValueError(hint + " " + str(exc)) from exc
        if any(_overlap(rect, p) > 0.86 for p in boxes):
            raise ValueError(hint + " 重复使用同一区域，请分别指出实际对象或局部细节")
        boxes.append(rect)
        if edges is not None:
            h, w = edges.shape[:2]
            x, y, r, b = rect
            crop = edges[
                int(h * y / 100) : math.ceil(h * b / 100),
                int(w * x / 100) : math.ceil(w * r / 100),
            ]
            if not crop.size or int((crop > 0).sum()) < 10:
                raise ValueError(
                    hint
                    + " 所标区域遮去文字后未见足够图形。请检查缺图、标错区域或误读，修正后重检"
                )


def review_sheet(target, images, report, rows, before=None, observations=None, start=0):
    """Produce a local, offline contact sheet. Text hiding is a reversible viewer overlay."""
    import base64
    from pathlib import Path

    from pro_common import child, sha
    from pro_space import observed_rhythm
    from pro_words import BODY, CHINESE

    def frame(folder, page):
        path = child(folder, page["file"])
        if sha(path) != page["sha256"]:
            raise ValueError("核对图与识别记录不一致 " + page["id"])
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        w, h = page["size"]
        boxes = []
        for row in page["observed"]:
            l, t, b, d = row["ocr_box_px"]
            boxes.append(
                [round(100 * v / s, 3) for v, s in zip([l, t, b, d], [w, h, w, h])]
            )
        return {
            "img": f"data:{mime};base64,"
            + base64.b64encode(path.read_bytes()).decode("ascii"),
            "boxes": boxes,
        }

    from skill_queue import pinpoint

    items = {s["id"]: s for s in report["slides"]}
    compare = before is not None and observations is not None
    pages = []
    for page in rows:
        key = page["id"]
        slide = items[key]
        plan = slide["visual_plan"]
        parts = [{"name": p["at"], "text": p["draw"]} for p in plan["parts"]]
        entry = {
            "key": key,
            "title": slide["items"][0]["text"],
            "paragraphs": [
                [item["role"], item["text"]]
                for item in slide["items"]
                if item["role"] in BODY | {"subheading"}
            ],
            "han": sum(
                len(CHINESE.findall(item["text"]))
                for item in slide["items"]
                if item["role"] in BODY
            ),
            "audit": page.get("text_audit"),
            "spots": pinpoint(page) if page.get("difference") else [],
            "space": page.get("space"),
            "type": slide.get("layout", {}).get("headline"),
            "current": frame(images, page),
            "points": parts,
            "message": plan["relation"],
            "attention": page["visual"]["attention"]
            + page.get("space", {}).get("attention", [])
            + art_notice(page),
        }
        entry["attention"] = list(
            dict.fromkeys(entry["attention"] + page.get("design_attention", []))
        )
        if not compare and observations and key in observations:
            entry["message"] = (
                "已沿用本页核对记录。" + observations[key]["visual"]["relationship"]
            )
        if compare:
            previous, index = before
            answer = observations[key]["visual"]
            entry.update(
                previous=frame(previous, index[key]),
                message=answer["relationship"],
                attention=[],
            )
            for part, record in zip(parts, answer["points"], strict=True):
                part.update(text=record["seen"], box=record["box_pct"])
        pages.append(entry)
    info = json.dumps(
        {
            "compare": compare,
            "pages": pages,
            "start": start,
            "layout_alerts": [] if compare else observed_rhythm(rows)["advice"],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", r"\u003c")
    template = (
        Path(__file__).resolve().parents[1] / "data" / "pro_visual.html"
    ).read_text("utf8")
    Path(target).write_text(template.replace("/*VISUAL*/null", info), encoding="utf8")
