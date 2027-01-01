"""Remember the requested output. Start restoration only from verified page images."""

from __future__ import annotations

import re
from pathlib import Path

from pro_common import child, digest, get, norm, sha

QUESTION = "需要我把这份 PPT 转成可编辑版吗？"
DECLINE = re.compile(
    r"(?:不必|不需要|不想|不用|不要|无需|先别|别)(?:再|做|制作|帮我|给我|转|做成|转成|另外|另做|出|提供|生成){0,5}(?:可编辑|编辑版|转|转换|还原)"
    r"|(?:仅|只)(?:想要|需要|要|用|保留|需|留|做|发|给我|提供|交付)(?:这份|这个|一份|一套)?图片版"
    r"|图片版(?:就|已经|即|也)?(?:好|行|够|可以|够用|可了)"
    r"|(?:可编辑版|编辑版)(?:暂时|先)?(?:不必|不需要|不用|不要|无需)"
    r"|image(?:only|deckonly)|noeditable"
)
ACCEPT = re.compile(
    r"(?:需要|要|想要|给我|请|帮我|再|请帮我|直接|制作|做|转|导出|提供|生成|交付|还原|另存|加|出)(?:帮我|给我|也|再|一份|一个|一套|做|做成|制作|为|转|成|转成|这份|图片版|ppt|还原|提供|可以|能|的){0,10}可编辑"
    r"|(?:还原成|转成|转为|做成)(?:可以|能)(?:改字|修改|编辑)"
    r"|^(?:可编辑版?|编辑版|可编辑ppt)(?:也要|也需要|也做|也给我|就行|即可|吧)?$"
    r"|(?:make|need|want|convertto)(?:an)?editable"
)
PAIR = r"(?:图片版(?:和|与|、|及|以及)可编辑版|可编辑版(?:和|与|、|及|以及)图片版)"
LISTED = r"(?:图片版,可编辑版|可编辑版,图片版)"
EITHER = re.compile(
    r"图片版(?:或是?|或者|还是)可编辑版|可编辑版(?:或是?|或者|还是)图片版"
)
NOT_ONLY = re.compile(r"(?:不是|并非)(?:只|仅)(?:想要|要|需要)(?:图片版|可编辑版)")
REQUEST = r"(?:这次|最后)?(?:请|麻烦)?(?:我|帮我)?(?:就|只|仅|直接)?"
REQUEST_VERB = r"(?:给我|给|发我|发给我|要|需要|想要|做|出|交付|提供|生成|制作)"
ENDING = r"(?:就行|即可|就好|吧)?"
BOTH = re.compile(
    rf"(?:^|[,。;!]){REQUEST}(?:"
    rf"(?:把|{REQUEST_VERB})?(?:两种版本|两种|两份|两个版本|两版|{PAIR}|{LISTED}),?"
    r"(?:各(?:来|给我|发我|发给我|要|出|做|提供|交付)?[一1](?:份|套|版|个)"
    r"|都(?:要|需要|给我|发我|发给我|交付|提供)|一起(?:发|交付|发给我))"
    rf"|{REQUEST_VERB}(?:{PAIR}|{LISTED}也(?:要|需要|给我))){ENDING}(?=$|[,。;!])"
)
PAIR_HOLD = re.compile(
    r"先别|暂缓|暂时?[不别]|先不|不确定|还没|待定|稍后|等下|不转|不做|别转|别做|"
    r"不需要|不要|不用|不必|不想|别发|只(?:要|改|转|转换|保留)(?:文字|文本|字)"
)
EDITABLE_FILE = re.compile(
    rf"(?:^|[,。;!]){REQUEST}{REQUEST_VERB}?(?:一份|一个|一套)?"
    rf"(?:可以编辑|能编辑|可编辑)的?(?:pptx?(?:文件)?|演示文稿|版){ENDING}$"
)
SHORT_NO = re.compile(
    r"(?:暂时|暂|先|还是|那就)?(?:不用了?|不需要了?|不要了?|不了|不转了?|不用转了?|不必了?|算了|暂缓|不|no|n|图片版)"
)
SHORT_YES = re.compile(
    r"(?:好[的啊呀]?|要[的啊]?|需要|行|可以[的啊]?|请转|好[,。]?帮我转|好[,。]?转吧|帮我转一下|好[,。]?需要|是的?|嗯|转吧|转|继续|转一下|帮我转|麻烦转一下|确认转换|开始转换|yes|y|ok)"
)
EDITABLE = {"yes", "text_only", "both"}
CHOICES = EDITABLE | {"no"}
SKIP_HANDOFF = re.compile(
    r"(?:不要|不用|不需要|无需|不必|别)(?:再|在|中途|先|给我|向我|跟我|特意)*"
    r"(?:(?:另行|单独|交付|提供|发给我|发|给|生成|做|出|展示|看)*图片版|"
    r"(?:询问|问|确认是否转换)(?:我|是否需要可编辑版)?)"
    r"|图片版(?:不用|无需|不需要|不必|不要)(?:单独|另行|再|先)*(?:发|交付|提供|给我)?"
)


def decision(text, asked):
    from skill_workflow import QUESTION

    answer = norm(text).strip(".,!。～~")
    answer = re.sub(r"[,。]?(?:谢谢你?|多谢|麻烦了)$", "", answer)
    if (
        not answer
        or QUESTION.search(answer)
        or re.search(
            r"多长时间|要多长|需要多长|多长时长|多快|多大|影响不影响|能不|有何|如何|哪种|哪一个|价格|费用|"
            r"假如|如果|假设|要是|等我|考虑一下|再想想|还没决定|再决定|确定后|先缓缓|先等等|"
            r"只(?:是|是想|想|在)?问|想了解|有何区别|有什么区别|哪个版本|"
            r"[?？]|[吗呢么]$|能否|可否|是否|多少钱|收费|怎么|为什么|要多久|能不能|要不要|是不是|可不可以|可以不",
            answer,
        )
    ):
        return None
    # Read a paired request as a whole before interpreting "只要图片版".
    # A bare correction or an either/or question does not select an output.
    if EITHER.search(answer):
        return None
    paired = re.sub(r"[,。]?(?:不用|不必|无需|不要|别)(?:再|中途)?问我?$", "", answer)
    if NOT_ONLY.search(paired):
        tail = re.sub(rf"^我?{NOT_ONLY.pattern}[,。]?(?:而是|是)?", "", paired)
        return "both" if tail != paired and BOTH.fullmatch(tail) else None
    if BOTH.search(paired):
        return None if PAIR_HOLD.search(paired) else "both"
    if re.search(rf"{PAIR}|{LISTED}(?:各|都|一起)", paired):
        return None
    if re.search(
        r"(?:不是|并非)(?:想|需要|要|让你|叫你|请你|帮我|转成|做成|给我|做)*可编辑",
        answer,
    ):
        return (
            "no"
            if re.search(r"(?:只|仅)(?:想|要|看|用|保留|需要|发|给我)*图片", answer)
            else None
        )
    if re.search(r"不要只|不只是|不光|不仅|别只|不能只|不想只", answer):
        return None
    limited = re.search(
        r"(?:只|仅)(?:要|需|想|让|用|改|把|转|转换|能改|保留|修改|提取|编辑|做成|将){0,5}"
        r"(?:文字|文本|字)(?:部分|的部分)?(?:能改|可改|可编辑|可以编辑|能编辑|可以修改|能修改|能编辑的|就行|即可|就好|$|[,。])",
        answer,
    )
    if limited and not re.search(
        r"先别|不转|别转|别做|不要转|不用转|不需要转|不要做|不必转|不做|不想转", answer
    ):
        if re.search(
            r"(?:图片|图件|图表|表格|数据|图形|背景|流程图)(?:和文字|也|都|也要|都要|要|能|可以|需要|可)*(?:改|编辑|拆|替换|换)",
            answer,
        ):
            return None
        return "text_only"
    if re.fullmatch(
        r"(?:好[的啊]?[，,。]?|可以[,。]?|请|帮我|那就|给我|麻烦)?(?:只|仅)(?:要|想|需要|用|把|让|改|转|转换|还原|做|提取|保留|能改|能编辑|做成|给我|将){0,5}(?:文字|文本|字)(?:的部分|部分)?(?:能改|可改|可编辑|可以编辑|能编辑|改成可编辑|转为可编辑|转成可编辑|做成可编辑|可修改|能修改)?(?:版)?(?:就行|即可|就好|吧)?(?:[,。]?(?:图片|图|背景|底图)(?:保留|不变|别动|不动|不用改|不要动|不需要动))?",
        answer,
    ):
        return "text_only"
    # Declining an intermediate attachment or question does not decline editing.
    if re.search(r"可编辑|可以编辑|能编辑", answer):
        answer = SKIP_HANDOFF.sub("", answer).strip(",。")
    no = bool(DECLINE.search(answer))
    if no:
        return "no"
    if re.search(
        r"不想|不确定|不可以|不转|别做|不做|先别|不要|还没|等下|稍后|待定|等我|不用|不需要",
        answer,
    ):
        return "no" if asked and SHORT_NO.fullmatch(answer) else None
    if EDITABLE_FILE.search(answer) or ACCEPT.search(answer):
        if re.search(r"(?:保留|也要|还要|同时要|另发|再给我)图片版", answer):
            return "both"
        return "yes"
    if asked:
        if SHORT_YES.fullmatch(answer) or re.fullmatch(
            r"(?:好[的啊]?|可以|行)[,。]?(?:请)?帮我转(?:一下|吧)?", answer
        ):
            return "yes"
        if SHORT_NO.fullmatch(answer):
            return "no"
    return None


def task_settings(a, value=None, omit=None):
    """Keep only the two explicit choices for a draft, never the original message."""
    work = getattr(a, "work", None)
    draft = getattr(a, "draft", None)
    if not work and not draft:
        return {}
    root = Path(work).resolve() if work else Path(draft).resolve().parent
    key = digest(str(Path(draft or root / "draft.json").resolve()))
    path = child(root, f".slidemuse-ppt-output/{key}.json")

    def previous():
        if not path.is_file():
            return {}
        stored = get(path)
        if (
            not isinstance(stored, dict)
            or not stored
            or stored.get("choice") not in (*CHOICES, None)
            or "drop_notes" in stored
            and type(stored["drop_notes"]) is not bool
        ):
            raise ValueError("本轮交付要求记录无效，请核对任务目录。")
        return stored

    if value is None and omit is None:
        return previous()
    from filelock import FileLock
    from skill_image import journal

    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=10):
        data = previous()
        if value is not None:
            data["choice"] = value
        if omit is not None:
            data["drop_notes"] = omit
        journal(path, data)
    return data


def preferences(a):
    answer = getattr(a, "editable_reply", None)
    omit = getattr(a, "drop_notes", None)
    if answer:
        note = re.search(
            r"(?:^|[，,。；;\s])(去掉|删除|不要|不保留|保留|带上|不要去掉|保留原有)(?:演讲|演示|原有)?(备注|讲稿)(?:$|[，,。；;\s])",
            answer,
        )
        if note:
            requested = note[1] in {"去掉", "删除", "不要", "不保留"}
            if omit is not None and omit != requested:
                raise ValueError("备注保留要求不一致，请核对本次选择。")
            omit = requested
            answer = (answer[: note.start()] + "," + answer[note.end() :]).strip(
                " ，,。；;"
            ) or None
    return answer, omit


def finish(a, report):
    """A task preference can suppress delivery, but can never approve any page."""
    asked = bool(getattr(a, "editable_asked", False))
    answer, omit = preferences(a)
    previous = task_settings(a)
    requested = previous.get("choice")
    approved = report.get("can_deliver") and report.get("step") == "image_deck_verified"
    if not approved:
        if asked or (
            (answer is not None or omit is not None) and not getattr(a, "work", None)
        ):
            raise ValueError(
                "完整图片版还没有通过放映和整套核对。提前指定交付要求请使用 --work。"
            )
        if answer is not None:
            value = decision(answer, False)
            if not value:
                raise ValueError(
                    "请使用用户明确说出的交付要求，问题或简短应答不能代替选择。"
                )
            requested = task_settings(a, value, omit)["choice"]
        elif omit is not None:
            task_settings(a, omit=omit)
        if requested:
            report.update(
                output_choice=requested, deliver_image_deck=False, ask_editable=False
            )
            if requested in EDITABLE and report.get("step") == "candidate_only":
                report.update(
                    can_share_candidate=False,
                    next="图片版只供内部核对。完成整套放映核对后再按原图还原，不发送图片版候选稿。",
                )
        return report
    deck = Path(report["image_deck"]).resolve()
    directory = deck.parent
    fingerprint = sha(deck)
    path = child(directory, ".slidemuse-ppt-followup/" + fingerprint + ".json")
    current = {"deck": fingerprint, "asked": False, "choice": None}
    if path.is_file():
        current = get(path)
        if (
            current.get("deck") != fingerprint
            or current.get("choice") not in (*CHOICES, None)
            or type(current.get("asked")) is not bool
            or type(current.get("drop_notes", False)) is not bool
        ):
            raise ValueError("这份图片版的可编辑选项记录无效，请先核对版本。")
    if asked and (requested or current["choice"]):
        raise ValueError("本轮交付要求已明确，无须发送图片版询问。")
    if asked or answer is not None or omit is not None:
        from filelock import FileLock
        from skill_image import journal

        path.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(str(path) + ".lock", timeout=10):
            if path.is_file():
                current = get(path)
            if requested:
                current["choice"] = requested
            if asked:
                current["asked"] = True
            if answer is not None:
                value = decision(answer, current["asked"])
                if not value:
                    raise ValueError(
                        "没有读到对可编辑版的明确决定。先回答用户的问题或确认意愿，不开始转换。"
                    )
                current["choice"] = value
                if requested or (getattr(a, "work", None) and not current["asked"]):
                    task_settings(a, value, omit)
            if omit is not None:
                current["drop_notes"] = omit
                if answer is None or (not requested and current["asked"]):
                    task_settings(a, omit=omit)
            elif "drop_notes" in previous:
                current["drop_notes"] = previous["drop_notes"]
            journal(path, current)
    else:
        if requested:
            current["choice"] = requested
        if "drop_notes" in previous:
            current["drop_notes"] = previous["drop_notes"]
    info = {
        "asked": current["asked"],
        "choice": current["choice"],
        "question": None,
        "start_conversion": False,
        "wait_for_user": False,
    }
    if current["choice"] in EDITABLE:
        only_text = current["choice"] == "text_only"
        omit = current.get("drop_notes", False)
        project = directory / ("text-scan" if only_text else "editable-scan")
        spec_path = directory / "image-deck.pages.json"
        spec = get(spec_path) if spec_path.is_file() else {}
        keep = not omit and (
            spec.get("notes_requested") is True
            or "notes_requested" not in spec
            and current.get("drop_notes") is False
        )
        prior = None
        expected = [
            (s.get("speaker_notes") or "") if keep else ""
            for s in spec.get("slides", [])
        ]

        def same_project(folder):
            raw = folder / "inventory.json"
            if not raw.is_file():
                return not folder.exists()
            inventory = get(raw)
            return (
                inventory.get("spec_sha256") == sha(spec_path)
                and [r.get("notes", "") for r in inventory["pages"]] == expected
            )

        if spec and not same_project(project):
            if (project / "inventory.json").is_file() and (
                project / "decisions.json"
            ).is_file():
                prior = project
            project = project.with_name(
                project.name
                + "-"
                + ("notes-" if keep else "plain-")
                + sha(spec_path)[:10]
            )
            if not same_project(project):
                raise ValueError(
                    "已有扫描未完成或备注策略有变化，请另存扫描目录并沿用相符的校字记录"
                )
        info["keep_notes"] = keep
        info.update(
            action="continue_editable",
            start_conversion=True,
            scan_directory=str(project),
        )
        if not project.exists():
            info["scan_args"] = [
                "scan",
                str(directory / "pages"),
                str(project),
                "--spec",
                str(directory / "image-deck.pages.json"),
            ]
            if only_text:
                info["scan_args"].append("--text-only")
            if keep or omit:
                info["scan_args"].append("--keep-notes" if keep else "--drop-notes")
            if prior is not None:
                info["scan_args"].extend(["--reuse-scan", str(prior)])
            review = getattr(a, "review", None)
            if review:
                info["scan_args"].extend(["--review", str(review)])
            cache = directory.parent / "cache"
            if cache.is_dir():
                info["scan_args"].extend(["--cache", str(cache)])
        info["scope"] = "text_only" if only_text else "objects"
        info["object_plan"] = str(project / "object-plan.json")
        guidance = "用户已明确要可编辑版。沿用已核对的图片和画面设计，读取 object-plan.json。逐项拆文字、图件、流程和有依据的表图，再试改、放映和核对。只有文字能改时不能交作完整可编辑版。不重复问、不重新生图。"
        if only_text:
            guidance = "用户明确只需要改字。保留原图画面，使用文字可编辑版文件名，交付时说明图件与数据留在底图。"
        guidance += (
            "两版均已指定，待可编辑版核对通过后一起交付。"
            if current["choice"] == "both"
            else "图片版仅供内部核对。无需询问或发送图片版，试改和放映核对通过后只交付可编辑版。"
        )
    elif current["choice"] == "no":
        info.update(action="image_only")
        guidance = "用户只要图片版。交付已核对的图片版即可，不再询问或转换。"
    elif current["asked"]:
        info.update(action="wait_editable_reply", wait_for_user=True)
        guidance = "已发出可编辑版询问，等待用户答复，不重复提问或擅自转换。"
    else:
        info.update(action="ask_editable", question=QUESTION, wait_for_user=True)
        guidance = (
            "先发已通过的图片版 PPTX，在同一条交付消息末尾主动询问“"
            + QUESTION
            + "”收到肯定答复后再转换。"
        )
    send_image = info["action"] in {"ask_editable", "image_only"}
    return {
        **report,
        "image_deck_verified": True,
        "output_choice": current["choice"],
        "deliver_image_deck": send_image,
        "can_deliver": send_image,
        "step": "continue_editable" if info["start_conversion"] else report["step"],
        "ask_editable": info["action"] == "ask_editable",
        "editable": info,
        "next": guidance,
    }
