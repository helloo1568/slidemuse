"""Answer per-text-box font coverage without sending content or fetching fonts."""

from __future__ import annotations

import re
from functools import lru_cache
from zipfile import ZipFile

from pro_common import sha


@lru_cache(maxsize=4)
def codepoints(family):
    from fontTools.ttLib import TTFont
    from skill_font_catalog import unpack

    with TTFont(unpack(family), lazy=True) as face:
        return frozenset(
            k for k, v in face.getBestCmap().items() if v and v != ".notdef"
        )


def matches(text):
    from skill_font_catalog import chinese
    from skill_font_cloud import can_cover, catalog

    codes = {ord(c) for c in text if not c.isspace()}
    return [family for family in chinese() if codes <= codepoints(family)] + [
        family for family in catalog() if can_cover(family, text)
    ]


def font_check(source):
    from skill_font_catalog import chinese
    from skill_font_cloud import catalog
    from skill_package import slide_paths, xml

    rows = []
    families = {**chinese(), **catalog()}
    with ZipFile(source) as archive:
        for i, path in enumerate(slide_paths(archive), 1):
            for element in xml(archive.read(path)).findall(".//{*}sp"):
                value = "".join(t.text or "" for t in element.findall(".//{*}t"))
                if not re.search(r"[\u3400-\u9fff\uf900-\ufaff]", value):
                    continue
                node = element.find(".//{*}cNvPr")
                fonts = matches(value)
                rows.append(
                    {
                        "page": i,
                        "id": node.get("name", "").split(" | ", 1)[0]
                        if node is not None
                        else "",
                        "count": len(fonts),
                        "bundled": [f for f in fonts if f in chinese()],
                        "fonts": fonts,
                    }
                )
    return {
        "file_sha256": sha(source),
        "text_boxes": len(rows),
        "boxes": rows,
        "labels": {f: v["label"] for f, v in families.items()},
        "network_calls": 0,
        "review": [
            {"page": r["page"], "id": r["id"]} for r in rows if not r["bundled"]
        ],
        "note": "按每个含中文的文字框核对随包与扩展字表。未计系统字体或文件原有嵌字，显示效果另看放映。",
    }
