"""Reader-facing copy checks for detailed reports, from the draft to the painted slide."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from pro_common import clean_word

# Chinese prose at a typical reading density. English prose uses two units per word.
# Headlines, standalone metrics, legends, sources, questions and speaker notes do not count.
MIN_BODY_UNITS = 120
MIN_STATEMENTS = 3
BODY = {"body", "reason", "action", "claim", "evidence", "boundary"}
TOKEN = re.compile(
    r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]|[^\W\d_\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]+",
    re.UNICODE,
)
IDEOGRAPH = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")
CHINESE = re.compile(r"[\u3400-\u9fff]")
BREAK = re.compile(r"(?<=[。！？!?；;])|(?<!\d)\.(?=\s|$)|\n+")
# Match an affirmative instruction as a whole. A mention of "short text" in
# feedback, a negative or a question is not permission to drop paragraphs.
CLAUSES = re.compile(r"[,，。.!！;；\n]+")
PREFIX = re.compile(
    r"(?:请你?|麻烦你?|帮我|给我|我希望|我想要?|我要?|这次|本次|每一?页|这一?[页张]|本页|页面|"
    r"第[0-9一二三四五六七八九十]+页|把(?:每一?页|这页|本页|正文|文字|文案|内容)|"
    r"正文|文字|文案|内容|字数|尽量|用|采用|使用|做成?|改成?|写成?|要|来|一个|一份)"
)
VERSION_REQUEST = re.compile(r"(?:极简|精简|简短|简洁)版")
LOOK = re.compile(r"风格|版式|排版|视觉|画面|样式|设计|配色|插图|封面")
ITEM = (
    r"(?:这[个些]|[0-9一二两三四五六七八九十几]+[条个组项句]|关键|重点|核心|重要|主要|大|短){0,3}"
    r"(?:数字|数据|读数|指标|图示|大图|图表|关键词|关键字|短语|短句|要点|小?标题|标签|图标)"
)
ONLY_ITEMS = re.compile(
    rf"(?:只|仅)(?:需要?|要|留|写|保留|展示|显示|放|用|看|列出?|给|含|印){ITEM}"
    rf"(?:(?:和|与|及|、|加上?|\+){ITEM})*"
)
BRIEF_COPY = re.compile(
    r"(?:精简|压缩|简化|减少)(?:正文|文字|文案|内容|提纲|字数)(?:一下|一些|一点|点)?|"
    r"短(?:文案|文字|标签)|图多字少|少(?:写|放)?(?:些|一点|点)?(?:字|文字|文案)|"
    r"原文照排|照原文(?:排|放|写|保留)|原样保留(?:文字|正文|原文|文案)|"
    r"保持原[稿文]|(?:只要)?保留原文|不改(?:动)?原文|不要扩写|不加字"
)
MAX_COPY = re.compile(
    r"(?:不超过|控制在|限|最多|只写)(\d{1,3}|[一二两三四五六七八九十]{1,3})(个?字|个?词|句话?)(?:以内|左右)?"
)
SHORT_EN = re.compile(
    r"(?:please\s+)?(?:(?:give me|make|use|write|show|keep)\s+)?(?:an?\s+)?"
    r"(?:(?:minimal|concise|brief) (?:copy|text|version|bullets|outline)|short (?:labels|copy)|"
    r"labels? only|(?:the original text )?verbatim|it short|less text)(?: only)?",
    re.IGNORECASE,
)
VAGUE = re.compile(
    r"^(?:本页|该页|这一页|如图所示|具体见|参见|详见|请看|写出|下图|待补|优先使用|讲稿|备注|文字说明|请在|建议配图|画面中)|"
    r"(?:为.{0,10}高质量发展(?:贡献|提供)|具有(?:十分|非常)?重要(?:意义|作用)|持续赋能|意义重大|未来可期|占位文本|"
    r"在各方面均取得了?显著成效|lorem ipsum|placeholder (?:copy|text))",
    re.IGNORECASE,
)
REQUEST_LIMIT = re.compile(
    r"[?？]|[吗呢](?:[，。！,.!\s]|$)|为什么|怎么|难道|是不是|能不能|谁让|谁叫|"
    r"(?:字|内容|信息|数据)(?:这么|那么|太|很)少|(?:增加|提高|加大|提升).{0,6}(?:文字|信息|密度)|"
    r"详实|详细|详写|写得太短|多写|写全|写完整|(?:信息|文字|数据)密度(?:低|太低|不够)|"
    r"too (?:little|short)|detailed (?:copy|text)|\b(?:did i ask|why|how come)\b",
    re.IGNORECASE,
)


def explicit_short(value):
    """Require a direct instruction about wording, not a request for a visual style."""
    if not isinstance(value, str) or not value.strip():
        return False
    clauses = [
        c.strip()
        for c in CLAUSES.split(value)
        if not re.match(r"\s*(?:演讲稿|讲稿|备注|口播)", c)
    ]
    if REQUEST_LIMIT.search("，".join(clauses)):
        return False
    for clause in clauses:
        if SHORT_EN.fullmatch(clause.strip()):
            return True
        phrase = re.sub(r"\s+", "", clause)
        phrase = re.sub(r"(?:就好|即可|就行|吧)$", "", phrase)
        about_text = re.search(r"正文|文字|文案|字数|内容", phrase)
        for _ in range(8):
            if ONLY_ITEMS.fullmatch(phrase) or BRIEF_COPY.fullmatch(phrase):
                return True
            if about_text and re.fullmatch(
                r"(?:精简|压缩|简短|减少|少)(?:一下|一些|一点|点)?", phrase
            ):
                return True
            if VERSION_REQUEST.fullmatch(phrase) and not LOOK.search(value):
                return True
            limit = MAX_COPY.fullmatch(phrase)
            if limit:
                n, unit = limit.groups()
                if not n.isdecimal() or int(n) < (
                    MIN_BODY_UNITS // 2 if "词" in unit else MIN_BODY_UNITS
                ):
                    return True
            part = PREFIX.match(phrase)
            if not part:
                break
            phrase = phrase[part.end() :]
    return False


def policy(raw, structural):
    """Return the text profile and any policy errors. Structural exceptions stay separate."""
    if not isinstance(raw, dict):
        raise ValueError("density 要写成对象")  # noqa: TRY004
    mode = raw.get("mode", "report")
    if not isinstance(mode, str) or mode not in {
        "report",
        "detailed",
        "brief",
        "visual",
    }:
        return "report", ["文字密度模式需为 report、detailed、brief 或 visual"]
    if structural:
        return "structure", []
    if mode in {"brief", "visual"}:
        if explicit_short(raw.get("user_request")):
            return mode, []
        return "report", [
            "正文默认适中，保留完整结论和依据。只有用户明确要求短文、极简或保留原文时，才在 density.user_request 记录该要求并缩短正文"
        ]
    return "report", []


def units(text):
    value = TOKEN.findall(text)
    return sum(1 if IDEOGRAPH.fullmatch(s) else 2 for s in value)


def _similar(a, b):
    if a == b:
        return True
    if not a or not b or min(len(a), len(b)) / max(len(a), len(b)) < 0.78:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.88


def statements(items):
    """Retain distinct assertions in reading order, including a paragraph split across lines."""
    from skill_review import distinct_key

    seen = {}
    for item in items:
        if item["role"] not in BODY:
            continue
        # A manually wrapped paragraph still constitutes one statement.
        source = re.sub(r"(?<=[^\n。！？!?；;])\n(?=[^\n])", " ", item["text"].strip())
        for raw in BREAK.split(source):
            value = raw.strip()
            if not value or value.endswith(("?", "？")) or VAGUE.search(value):
                continue
            key = "".join(TOKEN.findall(value.casefold()))
            length = units(value)
            signature = distinct_key(value)
            group = seen.setdefault(signature, [])
            if (
                length < 12
                or len(set(key)) < 5
                or (
                    key in group
                    if signature[0]
                    else any(_similar(key, prev) for prev in group)
                )
            ):
                continue
            group.append(key)
            yield item["id"], value, length


def profile(body, mode, proof_ids, reason_ids, minimum=MIN_BODY_UNITS):
    from skill_density import GENRES, genre_profile

    if mode in GENRES:
        return genre_profile(body, mode)
    facts = list(statements(body))
    ids = list(dict.fromkeys(part[0] for part in facts))
    count = sum(n for _, _, n in facts)
    issues = []
    if mode == "report":
        if count < minimum or len(facts) < MIN_STATEMENTS:
            issues.append(
                f"可独立阅读的正文不足，目前 {count} 个正文计量单位、{len(facts)} 条不同陈述。"
                f"本页需有不少于 {minimum} 个有效正文单位和至少三条不同陈述。"
                "请在画面里写清具体事实、条件或比较、原因及实际影响。数字、标签、提问和备注不计入。"
            )
        if not set(ids).intersection(reason_ids):
            issues.append(
                "把结论的原因、影响、范围或可执行的做法写成读者能直接看到的完整说明"
            )
        evidence = set(ids).intersection(proof_ids)
        evidence.update(
            item["id"] for item in body if item["id"] in ids and item["role"] == "body"
        )
        if not evidence:
            issues.append(
                "请用完整陈述交代证据的对象、条件和含义，不能只放图表或孤立数字"
            )
        # One well formed paragraph can contain a fact and a separate explanation.
        elif not any(
            a != b for a in evidence for b in set(ids).intersection(reason_ids)
        ) and not any(
            sum(id_ == a for id_, _, _ in facts) >= 2
            for a in evidence & set(reason_ids)
        ):
            issues.append("依据和解释不能是同一句话，请再写清这些事实如何支持判断")
    return {
        "mode": mode,
        "body_units": count,
        "han_characters": sum(len(CHINESE.findall(s)) for _, s, _ in facts),
        "statements": len(facts),
        "body_ids": ids,
    }, issues


def guidance(slide):
    kind = slide.get("text_density", {}).get("mode")
    from skill_density import GENRE_NOTE

    if kind in GENRE_NOTE:
        return GENRE_NOTE[kind]
    if kind != "report":
        return ""
    return (
        "正文段落间留出清晰间隔。判断句只排一次，按指定位置排印，"
        "用带小标题的段落完整印出事实、条件、解释和结果。每段连续排完再换到下一栏，阅读顺序清楚。"
        "数字、单位与对应的句子一起排版。小标题紧跟所属段落，正文大小统一。"
        "严禁把段落改成短标签、提问、几个大数字或仅供口播的说明。"
        "不要缩小文字去迁就装饰。全部原文要能在图中逐句读到。"
    )


def _sentence_score(expected, joined, grams):
    text = clean_word(expected)
    if not text:
        return 1.0
    if any(text in rendered for rendered in joined):
        return 1.0
    # Local trigrams survive interleaved OCR lines from two columns. A page that merely
    # repeats a headline, isolated values or unrelated paragraphs cannot stand in for copy.
    tokens = {text[i : i + 3] for i in range(len(text) - 2)}
    if not tokens:
        return 0.0
    return len(tokens & grams) / len(tokens)


def _reading_orders(rows):
    """Keep OCR order and also read uninterrupted columns of aligned text."""
    yield "".join(clean_word(row["text"]) for row in rows)
    # OCR frequently emits headings for columns A, B and C, then A1, B1, C1...
    # Never reorder by matching the expected copy. Use only measured positions.
    lines = []
    for row in rows:
        rect = row.get("ocr_box_px")
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            return
        if not all(isinstance(p, (int, float)) for p in rect):
            return
        x, y, w, h = rect
        if w > 0 and h > 0:
            lines.append((x, y, w, h, clean_word(row["text"])))
    if len(lines) < 3:
        return
    columns = []
    for line in sorted(lines, key=lambda r: r[0]):
        if not columns or line[0] - columns[-1][0][0] > 0.65 * line[3]:
            columns.append([])
        columns[-1].append(line)
    if len(columns) < 2:
        return
    for column in columns:
        if len(column) < 2:
            continue
        run = []
        last = None
        for x, y, w, h, content in sorted(column, key=lambda r: r[1]):
            if last and y > last[0] + 3 * max(h, last[1]):
                if len(run) > 1:
                    yield "".join(run)
                run = []
            run.append(content)
            last = (y, h)
        if len(run) > 1:
            yield "".join(run)


def readback(slide, reads):
    profile_data = slide.get("text_density", {})
    from skill_density import GENRES

    genre = profile_data.get("mode") in GENRES
    if not genre and profile_data.get("mode") != "report":
        return None
    ids = set(profile_data["body_ids"])
    relevant = [row for row in slide["items"] if row["id"] in ids]
    expected = (
        [(r["id"], r["text"], units(r["text"])) for r in relevant]
        if genre
        else list(statements(relevant))
    )
    joined = [text for rows in reads for text in _reading_orders(rows)]
    grams = {s[i : i + 3] for s in joined for i in range(len(s) - 2)}
    missing = []
    score = 0.0
    for ident, sentence, amount in expected:
        found = _sentence_score(sentence, joined, grams)
        score += found * amount
        if found < (1 if genre else 0.62):
            missing.append(
                {"id": ident, "sentence": sentence, "coverage": round(found, 3)}
            )
    total = sum(length for _, _, length in expected)
    ratio = score / max(1, total)
    return {
        "body_units": total,
        "statements": len(expected),
        "coverage": round(ratio, 4),
        "missing": missing,
        **({"genre": profile_data["mode"]} if genre else {}),
        "blocked": bool(
            missing
            or ratio < 0.85
            or (
                not genre
                and total
                < profile_data.get("budget", {}).get("minimum", MIN_BODY_UNITS)
            )
        ),
    }
