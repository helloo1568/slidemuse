"""Link existing shapes to chapter slides identified by their current titles."""

from __future__ import annotations

import unicodedata

from lxml import etree as ET
from pptx.oxml.ns import qn
from pro_probe import key, shapes
from skill_package import REF, add_link, dump, rels, resolve, xml


def clean(text):
    if not isinstance(text, str) or not text.strip():
        return ""
    return (
        "".join(unicodedata.normalize("NFKC", text).split())
        .casefold()
        .replace("’", "'")
        .replace("‘", "'")
    )


def prop(obj):
    found = obj._element.xpath("./*/p:cNvPr")
    if len(found) != 1:
        raise ValueError(f"{key(obj)} 缺少唯一的对象信息")
    return found[0]


def current(obj, path, refs, paths):
    link = prop(obj).find(qn("a:hlinkClick"))
    if link is None:
        return None
    ident = link.get(qn("r:id"))
    if link.get("action") == "ppaction://hlinksldjump":
        for node in refs:
            if (
                node.get("Id") == ident
                and node.get("Type") == REF + "slide"
                and node.get("TargetMode") != "External"
            ):
                target = resolve(path, node.get("Target"))
                return paths.index(target) + 1 if target in paths else "invalid"
    return "other"


def one(slide, ident):
    matches = [s for s in shapes(slide.shapes) if key(s) == ident]
    if len(matches) != 1:
        raise ValueError(f"对象 {ident} 未找到或重名，请先按实际对象名核对")
    return matches[0]


def _keys(values, required=False):
    if (
        not isinstance(values, list)
        or (required and not values)
        or not all(isinstance(k, str) and k.strip() for k in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError("请给出不重复的目录或返回对象名列表")
    return values


def _title_fragments(slide, title):
    """Match adjacent title pieces on one horizontal line in reading order."""
    items = sorted(
        [
            s
            for s in slide.shapes
            if s.has_text_frame
            and s.text.strip()
            and not s.rotation
            and s.height
            and s.width
        ],
        key=lambda s: s.left,
    )
    possible = []
    for i, first in enumerate(items):
        if not title.startswith(clean(first.text)) or len(clean(first.text)) < 2:
            continue
        value = clean(first.text)
        names = [key(first)]
        prev = first
        for item in items[i + 1 :]:
            h = min(prev.height, item.height)
            if (
                abs((prev.top + prev.height / 2) - (item.top + item.height / 2))
                > 0.45 * h
            ):
                continue
            if (
                item.left - prev.left - prev.width > 1.6 * h
                or item.left - prev.left - prev.width < -0.7 * h
                or max(prev.height, item.height) > 1.65 * h
                or len(names) >= 5
            ):
                break
            value += clean(item.text)
            names.append(key(item))
            if value == title:
                possible.append(tuple(names))
                break
            if not title.startswith(value):
                break
            prev = item
    return possible


def plan(deck, config):
    if not isinstance(config, dict) or set(config) - {
        "index",
        "chapters",
        "back",
        "replace_existing",
        "index_title",
        "returns",
    }:
        raise ValueError("请给出目录页及要跳转的实际章节")
    by_title = {}
    for n, sl in enumerate(deck.slides, 1):
        for s in shapes(sl.shapes):
            if s.has_text_frame and s.text.strip():
                by_title.setdefault(clean(s.text), set()).add(n)
    idx = config.get("index")
    if "index_title" in config:
        pages = by_title.get(clean(config["index_title"]), set())
        if len(pages) != 1:
            raise ValueError("请核对目录标题，须唯一匹配")
        if idx is not None and idx not in pages:
            raise ValueError("目录页码和标题不一致")
        idx = next(iter(pages))
    if type(idx) is not int or not 1 <= idx <= len(deck.slides):
        raise ValueError("目录页码无效")
    back = _keys(config.get("back", []))
    chapters = config.get("chapters")
    if chapters is None:
        chapters = []
        for item in shapes(deck.slides[idx - 1].shapes):
            if not item.has_text_frame:
                continue
            normalized = clean(item.text)
            if (
                len(normalized) >= 2
                and len(by_title.get(normalized, set()) - {idx}) == 1
            ):
                chapters.append({"title": item.text, "entries": [key(item)]})
    if not isinstance(chapters, list) or not chapters:
        raise ValueError("未能从目录匹配实际章节，请按标题列出 chapters")
    links = {}

    def add(n, name, target):
        if (n, name) in links and links[n, name] != target:
            raise ValueError(f"第 {n} 页 {name} 被指定了多个目标")
        one(deck.slides[n - 1], name)
        links[n, name] = target

    for ch in chapters:
        if (
            not isinstance(ch, dict)
            or set(ch) - {"title", "entries", "back", "target_id"}
            or not isinstance(ch.get("title"), str)
            or not ch["title"].strip()
        ):
            raise ValueError("每一章按目标页实际标题填写 title 和目录入口 entries")
        title = clean(ch["title"])
        targets = by_title.get(title, set()) - {idx}
        if "target_id" in ch:
            targets = {
                n
                for n in targets
                if any(
                    s.has_text_frame
                    and key(s) == ch["target_id"]
                    and clean(s.text) == title
                    for s in shapes(deck.slides[n - 1].shapes)
                )
            }
        elif not targets:
            fragments = [
                n
                for n, sl in enumerate(deck.slides, 1)
                if n != idx
                for _ in _title_fragments(sl, title)
            ]
            if len(fragments) == 1:
                targets = set(fragments)
        if len(targets) != 1:
            raise ValueError(
                f"章节 {ch['title']} 未找到或有多个匹配，请核对目标页标题和 target_id"
            )
        target = next(iter(targets))
        default = [
            key(s)
            for s in shapes(deck.slides[idx - 1].shapes)
            if s.has_text_frame and clean(s.text) == title
        ]
        for name in _keys(ch.get("entries", default), True):
            add(idx, name, target)
        for name in _keys(ch.get("back", back)):
            add(target, name, idx)
    returns = config.get("returns", [])
    if not isinstance(returns, list):
        raise ValueError("返回入口应按页面列出")  # noqa: TRY004 - invalid JSON field, reported as a validation error
    for rule in returns:
        if (
            not isinstance(rule, dict)
            or set(rule) - {"pages", "entries", "target"}
            or not isinstance(rule.get("pages"), list)
            or not rule["pages"]
        ):
            raise ValueError(
                "返回入口应提供 pages 和 entries，可选 target 为 index 或 cover"
            )
        dest = rule.get("target", "index")
        if dest not in ("index", "cover"):
            raise ValueError("返回目标应为目录 index 或首页 cover")
        target = idx if dest == "index" else 1
        for n in rule["pages"]:
            if type(n) is not int or not 1 <= n <= len(deck.slides) or n == target:
                raise ValueError("请核对返回入口所在页，不能指向本页")
            for name in _keys(rule.get("entries"), True):
                add(n, name, target)
    return links


def apply(deck, config, archive, paths):
    if (
        not isinstance(config, dict)
        or type(config.get("replace_existing", False)) is not bool
    ):
        raise ValueError("replace_existing 只接受布尔值")
    links = plan(deck, config)
    tables = {}
    additions = {}
    changed = set()
    for (n, name), target in links.items():
        path = paths[n - 1]
        if n not in tables:
            tables[n] = xml(archive.read(rels(path)))
        table = tables[n]
        obj = one(deck.slides[n - 1], name)
        before = current(obj, path, table, paths)
        if before == target:
            continue
        if before is not None and not config.get("replace_existing"):
            raise ValueError(
                f"第 {n} 页 {name} 已有其他点击动作，请核对后单独指定是否覆盖"
            )
        ident = add_link(table, path, paths[target - 1], "slide")
        info = prop(obj)
        node = info.find(qn("a:hlinkClick"))
        if node is None:
            node = ET.Element(qn("a:hlinkClick"))
            info.insert(0, node)
        else:
            node.clear()
        node.set(qn("r:id"), ident)
        node.set("action", "ppaction://hlinksldjump")
        changed.add(n)
        additions[rels(path)] = dump(table)
    return links, changed, additions


def verify(deck, links, archive, paths):
    result = []
    tables = {}
    for (n, name), target in sorted(links.items()):
        path = paths[n - 1]
        if n not in tables:
            tables[n] = xml(archive.read(rels(path)))
        obj = one(deck.slides[n - 1], name)
        if current(obj, path, tables[n], paths) != target:
            raise ValueError(f"第 {n} 页 {name} 重开后目标页不符")
        result.append({"page": n, "id": name, "target": target})
    return result
