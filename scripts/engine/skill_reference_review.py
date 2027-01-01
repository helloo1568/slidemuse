"""Side by side inspection of each measured reference and actual generated page."""

from __future__ import annotations

from html import escape
from pathlib import Path

from pro_common import child, digest, get, norm, sha

LABELS = {"layout": "仿照版式", "recompose": "重新构图", "style": "只取画风"}
ROLES = {
    "cover": "封面",
    "agenda": "目录",
    "section-divider": "章页",
    "preface": "序言",
    "closing": "结尾",
    "content": "正文",
}
COMPARE = "参考对照.html"


def _measure(image):
    import cv2
    import numpy as np

    small = cv2.resize(np.asarray(image), (192, 108), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    h, s, v = (hsv[:, :, i] for i in range(3))
    vivid = (s >= 120) & (v >= 100)
    metrics = {
        "dark": v < 54,
        "vivid": vivid,
        "pink_violet": (h >= 122) & (h < 176) & (s >= 38) & (v >= 115),
    }
    return small.astype("int16"), {
        k: round(float(mask.mean()), 4) for k, mask in metrics.items()
    }


def _title(rows, title, size):
    from pro_common import clean_word

    key = clean_word(title)
    if not key:
        return None
    tokens = [(clean_word(row.get("text", "")), row["ocr_box_px"]) for row in rows]
    boxes = []
    # A spaced or vertical headline is often recognized one character at a time.
    for i, (value, box) in enumerate(tokens):
        if key in value:
            boxes = [box]
            break
        if not value or not key.startswith(value):
            continue
        parts = [box]
        for part, b in tokens[i + 1 : i + max(2, min(24, len(key)))]:
            value += part
            if not key.startswith(value):
                break
            parts.append(b)
            if value == key:
                boxes = parts
                break
        if boxes:
            break
    if not boxes:
        return None
    # OCR uses x,y,width,height (not opposite corners).
    return [
        round(
            (min(b[i] for b in boxes) + max(b[i] + b[i + 2] for b in boxes))
            / (2 * size[i]),
            4,
        )
        for i in (0, 1)
    ]


def observe(job, page, image, rows):
    """Diagnostics suggest what to examine. Only near-identical pixel reuse blocks re-composition."""
    layout = page.get("layout", {})
    if not layout.get("reference_purpose"):
        return None
    import numpy as np
    from skill_reference_map import open_page

    style = job["style"]
    source = Path(style["image"])
    if sha(source) != style["sha256"]:
        raise ValueError(page["id"] + " 参考图变化，请重新检查。")
    sample, colors = _measure(open_page(source))
    if sha(source) != style["sha256"]:
        raise ValueError(page["id"] + " 读图期间参考图有变化。")
    actual, palette = _measure(image)
    mode = layout.get("reference_mode", "style")
    title = next((item["text"] for item in page["items"] if item["id"] == "_title"), "")
    center = _title(rows, title, image.size)
    expected = layout.get("reference_title_box")
    notes = []
    same = ""
    difference = {}
    for label, src in (("direct", sample), ("mirror", sample[:, ::-1])):
        delta = np.abs(src - actual)
        difference[label] = round(float(delta.mean()), 3)
        if (
            mode == "recompose"
            and difference[label] <= 1.6
            and float(np.percentile(delta, 99)) <= 12
        ):
            same = label
    if same:
        notes.append("画面与参考页几乎相同或仅左右镜像。重新安排主体、文字和装饰。")
    if (
        expected
        and center
        and any(
            not expected[i] - 0.035
            <= center[i]
            <= expected[i] + expected[i + 2] + 0.035
            for i in (0, 1)
        )
    ):
        notes.append(
            "识别到的题名中心超出参考区。打开原图核对题字方向、位置与识别结果。"
        )
    if expected and not center:
        notes.append("未能定位完整标题。放大核对分写、竖题或艺术字。")
    for k, label in (
        ("dark", "深色背景"),
        ("vivid", "浓艳色块"),
        ("pink_violet", "粉紫色"),
    ):
        if colors[k] > 0.06 and palette[k] < colors[k] * 0.38:
            notes.append("新图的" + label + "明显减少，核对保留要求。")
    return {
        "mode": mode,
        "purpose": layout["reference_purpose"],
        "reference_sha256": style["sha256"],
        "layout": layout.get("reference_layout", ""),
        "person": page.get("reference_person", ""),
        "requests": layout.get("art_requests", {}),
        "title_box": expected,
        "title_center": center,
        "sample": colors,
        "actual": palette,
        "distance": difference,
        "duplicate": same,
        "attention": notes,
    }


def blank(row):
    target = row.get("reference_check")
    if not target or target["mode"] == "style":
        return {}
    fields = {"appearance": "", "composition": ""}
    if target["mode"] == "recompose":
        fields["change"] = ""
    if target["person"]:
        fields["person_visible"] = None
    return {"reference_observed": fields}


def check(row, reply):
    fields = blank(row)
    if not fields:
        return
    key = row["id"]
    expected = row["reference_check"]
    if expected["duplicate"]:
        raise ValueError(key + " 成图与参考图几乎相同或只有镜像变化，需重做构图。")
    notes = reply.get("reference_observed")
    if not isinstance(notes, dict) or reply.get("checked_style") is not True:
        raise ValueError(key + " 请对照实图记录 reference_observed，并核实画风。")
    seen = {norm(expected["layout"])}
    for name in fields["reference_observed"]:
        v = notes.get(name)
        if name == "person_visible":
            if v is not (expected["person"] in {"keep", "draw", "original"}):
                raise ValueError(key + " 成图中的主体与人物决定不符，请修图后重查。")
        elif not isinstance(v, str) or len(norm(v)) < 6 or norm(v) in seen:
            raise ValueError(
                key
                + " 请看实图，在 reference_observed."
                + name
                + " 记录具体所见，不可照抄计划。"
            )
        else:
            seen.add(norm(v))


def verify(job, page, image, row):
    if observe(job, page, image, row["observed"]) != row.get("reference_check"):
        raise ValueError(page["id"] + " 与实际参考图或成图不符，请重新做图像检查。")


def comparison(folder, jobs, images, rows, slides):
    cards = []
    for row in rows:
        rec = row.get("reference_check")
        if not rec:
            continue
        key = row["id"]
        title = next(
            (t["text"] for t in slides[key]["items"] if t["id"] == "_title"), key
        )
        job = get(child(jobs, key + ".json"))
        charts = []
        for label, p in (
            ("参考页", Path(job["style"]["image"])),
            ("本次成图", child(images, row["file"])),
        ):
            url = escape(p.resolve().as_uri(), quote=True)
            charts.append(
                f'<a href="{url}" target="_blank" rel="noopener"><span>{label}</span>'
                f'<img loading="lazy" src="{url}" alt="{label}"></a>'
            )
        prompts = []
        if rec["layout"]:
            prompts.append("版式　" + rec["layout"])
        for k, name in (("keep", "保留"), ("avoid", "不用"), ("rework", "重做")):
            if phrases := rec["requests"].get(k):
                prompts.append(name + "　" + "、".join(phrases))
        if rec["person"]:
            prompts.append(
                "人物　"
                + {
                    "keep": "保留原插画主体",
                    "replace": "改为非人物主体",
                    "original": "保留指定原照片",
                    "draw": "只画明确指定的人物",
                }[rec["person"]]
            )
        prompts.extend(rec["attention"])
        items = "".join(f"<li>{escape(t)}</li>" for t in prompts)
        purpose = ROLES.get(rec["purpose"], "图文页")
        cards.append(
            f"<section><small>{escape(key)}　{purpose}　/　{LABELS[rec['mode']]}</small>"
            f"<h2>{escape(title)}</h2><div>{''.join(charts)}</div><ul>{items}</ul></section>"
        )
    if not cards:
        return False
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>逐页参考对照</title><style>
body{margin:0;background:#f6f6f1;color:#242c29;font:16px/1.6 system-ui,sans-serif}main{margin:auto;max-width:1500px;padding:4vw}
header,section{padding:24px 0;border-bottom:1px solid #a9b5ae}h1,h2,p,ul{margin:0 0 .6em}
small,span{color:#226352;font-weight:650;letter-spacing:.05em}div{display:grid;gap:18px;grid-template-columns:1fr 1fr}
a{text-decoration:none;min-width:0}a:focus-visible{outline:3px solid #31735e}img{width:100%;display:block;aspect-ratio:16/9;object-fit:contain;background:#e7eae5;margin-top:6px}
ul{padding:12px 0 0 1.25em}code{overflow-wrap:anywhere}section{break-inside:avoid}@media(max-width:760px){div{grid-template-columns:1fr}}
</style><main><header><h1>逐页参考对照</h1><p>点图看原尺寸。先读正文，再看图示、题字、主次和留白。识别提示只帮你定位，画风由看图的人判断。</p>
<p>仿版或重构时，在 <code>review.json</code> 各页的 <code>reference_observed</code> 写清实图的配色和字形（appearance）、主次与位置（composition）。重构还要说明具体改法（change）。有主体选择时记录实际是否有人（person_visible）。符合要求后再勾选 checked_style。</p></header>"""
    (folder / COMPARE).write_text(
        html + "".join(cards) + "</main></html>", encoding="utf8"
    )
    return True


def _inspected(state, key, page):
    record = state["pages"][key]
    folder = Path(record["latest_review"])
    img = Path(record["last_image"])
    path = folder / "actual.json"
    data = get(path)
    if (
        data["jobs"] != state["job"]
        or sha(path) != record.get("reference_record")
        or not img.is_file()
    ):
        raise ValueError(key + " 核对图或记录有变化，请重新检查。")
    row = next(r for r in data["pages"] if r["id"] == key)
    if (
        row["sha256"] not in record["hashes"]
        or row["sha256"] != sha(img)
        or row.get("reference_check", {}).get("mode") != "recompose"
        or row["reference_check"]["purpose"] != page["layout"]["reference_purpose"]
    ):
        raise ValueError(key + " 核对图与本页的任务不一致。")
    if key in data["blocking"]:
        raise ValueError(key + " 实图有待修项，请修好后再扩页。")
    reply = get(folder / "review.json")
    if reply["observation_id"] != digest(data):
        raise ValueError(key + " 图像记录已更改。")
    answer = next(r for r in reply["pages"] if r["id"] == key)
    if any(answer.get(k) is not True for k in ("checked_words", "checked_meaning")):
        raise ValueError(key + " 请先读实图上的原文，核对图文含义。")
    check(row, answer)
    return answer["reference_observed"], row["sha256"]


def anchors(report, state, subset=None):
    """Hold batch expansion for comparison of actual newly composed representative pages."""
    pages = report["slides"]
    if len(pages) < 3:
        return
    roles = {}
    lookup = {}
    for page in pages:
        layout = page.get("layout") or {}
        if layout.get("reference_mode") == "recompose" and layout.get(
            "reference_purpose"
        ):
            roles.setdefault(layout["reference_purpose"], page["id"])
            lookup[page["id"]] = page
    if not roles:
        return
    keys = [roles[k] for k in ("cover", "section-divider") if k in roles]
    if not keys:
        return
    if len(keys) == 1 and "content" in roles:
        keys.append(roles["content"])
    seen = state.get("pages", {})
    missing = [k for k in keys if k not in seen]
    if missing:
        current = [k for k in missing if not subset or k in subset]
        if not current:
            raise ValueError(
                "扩页前请先出图核对 "
                + "、".join(missing)
                + "。如只需修已检查的单页，请明确指定修图。"
            )
        return {
            "stage": "reference_sample",
            "reference_pages": keys,
            "next_batch": current,
            "pilot": None,
            "next": "先出"
            + "、".join(current)
            + "，查看参考页与新图是否保留画风且重新安排了主体、图文与装饰。",
        }
    todo = []
    observations = []
    stamps = {}
    for key in keys:
        try:
            summary, stamps[key] = _inspected(state, key, lookup[key])
            if summary in observations:
                raise ValueError(key + " 请按本页实图分别记录观察结果。")
            observations.append(summary)
        except (ValueError, OSError, KeyError, StopIteration, TypeError) as exc:
            todo.append(
                {
                    "id": key,
                    "folder": seen[key].get("latest_review"),
                    "issue": str(exc) or "请核对本页成图和实图记录。",
                }
            )
    if todo:
        return {
            "stage": "reference_review",
            "reference_pages": keys,
            "reference_pending": todo,
            "next_batch": [],
            "pilot": None,
            "next": "先并排查看各目录的参考对照.html，核实实图的配色、字形、主体与图文位置。填写 review.json 的 reference_observed 和 checked_style，再扩页。",
        }
    # Never carry a supplied photo or an explicitly scoped illustration into unrelated pages.
    samples = [
        {"id": k, "image": seen[k]["last_image"], "sha256": stamps[k]}
        for k in keys
        if not any(
            lookup[k].get(a)
            for a in ("visual_materials", "people_request", "reference_person")
        )
    ]
    return {"reference_samples": samples} if samples else None


def render_input(job, decision):
    """Use inspected new artwork during expansion; keep the original on disk for comparison."""
    materials = list(job.get("visual_materials") or [])
    style = job.get("style") or {}
    prompt = job["prompt"]
    samples = decision.get("reference_samples") or []
    if (
        samples
        and job["id"] not in {s["id"] for s in samples}
        and job.get("layout", {}).get("reference_mode") == "recompose"
    ):
        chosen = samples[:1] if style.get("selected_art") else samples
        materials.extend(chosen)
        prompt += (
            "\n最后的画风参考来自本轮已核对的新稿。延续它的用色、笔触、题字和材质。"
            "只按当前页原文和说明重新画物件，不照搬参考中的栏目、标志、角标、装饰符号或图文位置。"
            "题名旁不添加装饰徽标。"
        )
    elif style.get("image"):
        materials.append(style)
    if tile := style.get("selected_art"):
        materials.append(tile)
    return dict(job, prompt=prompt), materials
