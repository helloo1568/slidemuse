"""Build a true four-image handoff and bind the choice to the rendered assets."""

from __future__ import annotations

import base64
import html
import re
import tempfile
import unicodedata
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, ImageStat
from pro_common import check_state, child, digest, file_state, fresh, get, sha, write


def thumb(src):
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if min(im.size) < 240 or abs(im.width / im.height - 16 / 9) > 0.09:
            raise ValueError(f"{src.name} 需要清晰、横向的 16∶9 总览")
        small = im.resize((96, 54), Image.Resampling.LANCZOS)
        if max(ImageStat.Stat(small).stddev) < 5:
            raise ValueError(f"{src.name} 接近纯色，无法查看设计")
        return small


def inspect_options(inputs, cache):
    """Compare the text backing the actual preview choices, before labels or numbering."""
    from pro_ocr import cached
    from pro_space import observed_rhythm

    pages = []
    for n, source in enumerate(inputs, 1):
        with Image.open(source) as im:
            size = ImageOps.exif_transpose(im).size
        pages.append({"id": f"{n:02}", "size": size, "lines": cached(source, cache)})
    result = observed_rhythm(pages)
    if result["advice"]:
        result["advice"] = [
            "多套预览都把正文放在一侧。若用户没有固定版式，应让不同方案展示不同的图文关系，对照同组代表页的标题和关键内容。"
        ]
    if result["measured"] < 3:
        result["advice"].append(
            "可识别的长文不足，需直接比较各方案的主体、构图和阅读顺序。"
        )
    return result


def gallery(
    inputs,
    names,
    out,
    title="四套风格预览",
    *,
    check_layout=False,
    cache=None,
    grid=None,
    boxes=None,
):
    from build_style_overview import compare_styles
    from skill_sheets import load_plan, make_card

    out = fresh(out)
    inputs = [Path(i).resolve() for i in inputs]
    if len(inputs) != 4 or len(names) != 4 or len({s.strip() for s in names}) != 4:
        raise ValueError("请提供四张不同的风格图和四个不同的名字")
    plan, measured = load_plan(inputs, names, grid, boxes)
    order = (
        "各套按相同顺序展示第 "
        + "、".join(str(slot["page"]) for slot in plan["slots"] if slot)
        + " 页"
    )
    seen, samples = [], []
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "gallery"
        stage.mkdir()
        cards = []
        blocks = []
        for i, (source, name) in enumerate(zip(inputs, names, strict=True), 1):
            if not name.strip() or len(name) > 32 or len(name.splitlines()) != 1:
                raise ValueError("请用一个简短的风格名")
            name = name.strip()
            card, jpeg, sample = make_card(source, i, name, stage, plan, measured, temp)
            cards.append(card)
            samples.append(sample)
            mini = thumb(source)
            if any(
                max(ImageStat.Stat(ImageChops.difference(mini, b)).mean) < 2.0
                for b in seen
            ):
                raise ValueError(f"第 {i} 套与另一套画面重复，请检查原图")
            seen.append(mini)
            tag = html.escape(name, quote=True)
            encoded = base64.b64encode(jpeg.getvalue()).decode("ascii")
            blocks.append(
                f'<button class="look" data-i="{i}" aria-label="放大 {i:02} {tag}">'
                f'<span class="cap"><span><b>{i:02}</b>{tag}</span><span>放大查看</span></span>'
                f'<img alt="{i:02} {tag}" src="data:image/jpeg;base64,{encoded}"></button>'
            )
        compare_styles([stage / c["image"] for c in cards], stage / "四套风格.png")
        template = (
            Path(__file__).resolve().parents[1] / "data" / "pro_gallery.html"
        ).read_text("utf8")
        (stage / "放大查看.html").write_text(
            template.replace("<!--ORDER-->", order)
            .replace("<!--TITLE-->", html.escape(title[:72]))
            .replace("<!--CARDS-->", "".join(blocks)),
            encoding="utf8",
        )
        packet = {
            "version": 2,
            "plan": plan,
            "cards": cards,
            "files": file_state(stage, list(stage.iterdir())),
        }
        from skill_review import compare_previews

        packet["style_review"] = compare_previews(stage, cards, plan)
        if check_layout:
            packet["observed_layout"] = inspect_options(
                samples, cache or Path(temp) / "ocr"
            )
            from skill_sheets import review_columns

            review_columns(packet, stage, cache or Path(temp) / "ocr")
        write(stage / "preview.json", packet)
        stage.rename(out)
    return handoff(out)


def packet(folder):
    folder = Path(folder)
    data = get(folder / "preview.json")
    check_state(folder, data["files"])
    expected = {"四套风格.png", "放大查看.html", *(f"{i:02}.png" for i in range(1, 5))}
    from skill_sheets import check_gallery

    check_gallery(data)
    expected.update(f"raw-{i:02}.png" for i in range(1, 5))
    if set(data["files"]) != expected or len(data["cards"]) != 4:
        raise ValueError("预览不完整，请重新生成")
    for n, card in enumerate(data["cards"], 1):
        if card["number"] != n or card["image"] != f"{n:02}.png":
            raise ValueError("风格图顺序与编号不一致")
        with Image.open(folder / card["image"]) as im:
            if im.info.get("slidemuse_style_name") != card["name"] or im.info.get(
                "slidemuse_style_option"
            ) != str(n):
                raise ValueError("图上编号与名称不符")
    return data


def handoff(folder):
    folder = Path(folder).resolve()
    data = packet(folder)
    from skill_sheets import receipt

    imgs = [str(folder / c["image"]) for c in data["cards"]]
    return {
        "preview_id": digest(data),
        "status": "awaiting_display",
        "style_review": data.get("style_review", {}),
        **receipt(data["plan"]),
        "allow_choice": False,
        "present_files": {
            "files": [
                str(folder / "四套风格.png"),
                *imgs,
                str(folder / "放大查看.html"),
            ]
        },
        "fallback_images": imgs,
        **(
            {"observed_layout": data["observed_layout"]}
            if "observed_layout" in data
            else {}
        ),
        "next": "先发送首张 PNG 和独立大图，附离线放大页。若附件未显示，逐图补发。不能直接弹出文字选项。",
    }


def valid_display(method, locator):
    allowed = {"attached_png", "inline_four", "user_saw_images", "opened_gallery"}
    if method not in allowed or not isinstance(locator, str) or not locator.strip():
        return False
    item = unicodedata.normalize("NFKC", locator).strip().casefold()
    if item in {
        "true",
        "false",
        "ok",
        "pass",
        "saved",
        "generated",
        "unknown",
        "null",
        "none",
        "已发送",
        "已生成",
        "已保存",
        "成功",
        "已展示",
        "待定",
    }:
        return False
    if re.search(
        r"(?:file:|[a-z]:[\\/]|^[/\\]|^\.\.?[\\/])|\.(?:png|jpe?g|html?)$|看不[到见清]|(?:没(?:有)?|未|无法)(?:看[到见清]?|显示|打开|收[到]?|发[送]?|加载|预览)|打不开|没图|不显示|失败|仅生成|仅保存|(?:打开|保存|生成)成功|^[{}$<>]|[?？]",
        item,
    ):
        return False
    if method in {"user_saw_images", "opened_gallery"}:
        return bool(
            re.search(
                r"看(?:到|见|清|完|过)(?:了|图|预览|这|四|4|全部|完整)|(?:图|网页|预览|页面).{0,5}(?:已打开|打开了|显示了|已显示|都能看)|i (?:can see|saw|have seen)",
                item,
            )
        )
    # The host may supply an opaque ID. A local filename or a success message
    # alone is not a handoff to an actual chat message or image attachment.
    return bool(re.search(r"[a-z0-9][a-z0-9_.:/\-]{3,}", item))


def record(folder, preview_id, method, locator):
    folder = Path(folder).resolve()
    data = packet(folder)
    if preview_id != digest(data):
        raise ValueError("预览已经换过，请重新展示本轮图片")
    if not valid_display(method, locator):
        raise ValueError(
            "缺少实际图片交付凭据。生成、保存、打开请求和文字菜单都不能代替展示"
        )
    receipt = {"preview_id": preview_id, "via": method, "receipt": locator.strip()}
    write(folder / "display.json", receipt)
    return {
        "status": "display_recorded",
        "allow_choice": True,
        "prompt": "看完图片，直接回复喜欢的编号或名称即可。",
        "preview_id": preview_id,
    }


def explicit(reply, number, cards):
    phrase = unicodedata.normalize("NFKC", reply).strip().casefold()
    if re.search(
        r"给我发|再发|补发|发给|发来|没有图|未见图|[吗呢么][。!]*$|如何|怎么|为什么|哪[一张个套种]|没加载|我想看",
        phrase,
    ):
        return False
    if re.search(
        r"看不[清见到]|(?:没(?:有)?|未|无法)(?:看|显|收|打开|加载)|不[要选喜是用]|重[发来做]|换一|都行|随便|[?？]|还没|未显示|没图|打不开|再看|放大|能不能|看一下|没法看|还想看|没有看到|只(?:有|看到|显示)|一共|发我|看第|等一等|先别",
        phrase,
    ):
        return False
    phrase = re.sub(
        r"(?<!第)(?:这|全部)?(?:四|4)套(?:的)?(?:六|6)宫格(?:预览|方案|风格|图片)?",
        "",
        phrase,
    )
    phrase = re.sub(r"(?<!\d)(?:3\s*[x×*]\s*2|2\s*[x×*]\s*2)(?!\d)", "", phrase)
    phrase = re.sub(
        r"(?:第\s*)?(?:\d+|[一二三四五六七八九十百]+)\s*(?:页|格|行|列)", "", phrase
    )
    picks = {c["number"] for c in cards if c["name"].casefold() in phrase}
    clean = re.sub(
        r"(?<!第)(?:这|在|看到了?|看完了?|收到了?)?(?:四|4)(?:套|个|种|张)(?:风格|预览|方案|选项|图片|图)?(?:里|中|都|全部|已|[，,。 ])",
        "",
        phrase,
    )
    if re.fullmatch(
        r"(?:我|已经|都|全|刚才|刚|图片|图|预览|方案|风格|看到了?|看见了?|看完了?|收到|能看|了|有|[，,。!\s]|[1-4一二三四][张套种个])+",
        phrase,
    ) and re.search(r"看|收|有", phrase):
        return False
    for c in cards:
        clean = clean.replace(c["name"].casefold(), "")
    for m in re.finditer(r"(?<!\d)0?([1-4一二三四壹贰叁肆])(?!\d)", clean):
        if m[1] in "一二三四" and m.end() < len(clean) and clean[m.end()] in "下些点样":
            continue
        picks.add("1234一二三四壹贰叁肆".index(m[1]) % 4 + 1)
    if picks != {number}:
        return False
    # A count, a page number or a request for another preview is not a choice.
    token = r"(?:0?[1-4]|[一二三四壹贰叁肆])"
    name = re.escape(cards[number - 1]["name"].casefold())
    short = (
        r"(?:(?:风格|方案|编号|图片|图|第)?\s*"
        + token
        + r"(?:号|套|张|种|个)?\s*(?:"
        + name
        + r")?|"
        + name
        + r")"
    )
    return bool(
        re.search(
            r"我?选|喜欢|确定|采用|倾向|就用|就要|决定|中意|按第|用第|想要|就第|比较好|最好|更好",
            phrase,
        )
        or re.fullmatch(
            r"(?:.*[，,。!]\s*)?"
            + short
            + r"(?:风格|方案)?(?:吧|就好|即可|可以|好)?[。!]*",
            phrase,
        )
    )


def select(folder, number, reply, slot=None, rect=None):
    folder = Path(folder).resolve()
    data = packet(folder)
    if not (folder / "display.json").is_file():
        raise ValueError("本次四套图尚无展示记录，先发图片")
    shown = get(folder / "display.json")
    if shown.get("preview_id") != digest(data) or not valid_display(
        shown.get("via"), shown.get("receipt")
    ):
        raise ValueError("展示记录与图片不一致，请重新发图")
    if type(number) is not int or not 1 <= number <= 4 or not reply.strip():
        raise ValueError("需要用户的明确选择")
    if not explicit(reply, number, data["cards"]):
        raise ValueError("回复与选择不符或尚未看图。请按实际回复确定唯一一套")
    card = data["cards"][number - 1]
    from skill_sheets import explicit_slot, reference

    slot = explicit_slot(reply, slot)
    choice = {
        **card,
        "reference": reference(folder, data, card, slot, rect),
        "visual_spec": data["plan"]["options"][number - 1]["look"],
        "preview_id": digest(data),
        "display_sha256": sha(folder / "display.json"),
        "reply": reply,
    }
    write(folder / "choice.json", choice)
    ref = choice["reference"]
    from skill_design import selected_style

    return {
        **choice,
        "overview": str(child(folder, card["image"])),
        "image": str(child(folder, ref["file"])),
        "sha256": ref["sha256"],
        "style": selected_style(child(folder, ref["file"]), card, data["plan"]),
    }


def chosen(path):
    folder = Path(path).resolve()
    data = packet(folder)
    reply = get(folder / "choice.json")
    n = reply.get("number")
    shown = get(folder / "display.json")
    if not valid_display(shown.get("via"), shown.get("receipt")):
        raise ValueError("需要有效的展示凭据")
    if (
        type(n) is not int
        or not 1 <= n <= 4
        or reply.get("preview_id") != digest(data)
        or reply.get("display_sha256") != sha(folder / "display.json")
        or get(folder / "display.json").get("preview_id") != digest(data)
        or any(reply.get(k) != v for k, v in data["cards"][n - 1].items())
        or not reply.get("reply")
        or not explicit(reply["reply"], n, data["cards"])
    ):
        raise ValueError("选择对应的图或回执已变化，请重新展示")
    from skill_sheets import active_selection

    return active_selection(folder, data, reply)
