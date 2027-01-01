"""Local-only measurement of OOXML slides. Never load a presentation in an application.
No slide text or pictures are written. Paths stay in the private working directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import zipfile
from collections import Counter
from pathlib import Path
from statistics import median

from lxml import etree as ET

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
CJK = re.compile(r"[\u3400-\u9fff]")
FILLER = re.compile(
    r"此处|这里添加|请输入|请在|单击|添加(?:标题|文字|内容|文本)|填写(?:标题|内容)|替换为|模板|lorem ipsum|your (?:title|content|text)|click to|add your|sample text",
    re.IGNORECASE,
)
PART = re.compile(r"ppt/slides/slide(\d+)\.xml$")
PARSER = ET.XMLParser(
    resolve_entities=False,
    load_dtd=False,
    no_network=True,
    recover=False,
    huge_tree=False,
)


def xml(z, name):
    if z.getinfo(name).file_size > 30 * 1024 * 1024:
        raise ValueError("large part")
    return ET.fromstring(z.read(name), PARSER)


def number(row, key, default=0):
    try:
        return float(row.get(key, default))
    except (ValueError, TypeError, AttributeError):
        return float(default)


def remap(node, transform):
    prop = node.find(P + "grpSpPr/" + A + "xfrm")
    if prop is None:
        return transform
    offset, extent = prop.find(A + "off"), prop.find(A + "ext")
    origin, source = prop.find(A + "chOff"), prop.find(A + "chExt")
    sx, sy, tx, ty = transform
    if not number(source, "cx") or not number(source, "cy"):
        return transform
    mx = number(extent, "cx") / number(source, "cx") * sx
    my = number(extent, "cy") / number(source, "cy") * sy
    return (
        mx,
        my,
        tx + sx * number(offset, "x") - mx * number(origin, "x"),
        ty + sy * number(offset, "y") - my * number(origin, "y"),
    )


def geometry(node, transform):
    p = node.find(P + "spPr/" + A + "xfrm")
    if p is None:
        p = node.find(P + "xfrm")
    if p is None:
        return None
    xy, dim = p.find(A + "off"), p.find(A + "ext")
    sx, sy, tx, ty = transform
    x = number(xy, "x") * sx + tx
    y = number(xy, "y") * sy + ty
    right = min(1, x + number(dim, "cx") * sx)
    bottom = min(1, y + number(dim, "cy") * sy)
    x, y = max(0, x), max(0, y)
    if x >= right or y >= bottom:
        return None
    return x, y, right - x, bottom - y


def walk(tree, trans):
    for e in tree:
        if e.tag == P + "grpSp":
            yield from walk(e, remap(e, trans))
        elif e.tag in (P + "sp", P + "pic", P + "graphicFrame", P + "cxnSp"):
            yield e, geometry(e, trans)


def summary(z, path, width, height):
    item = xml(z, path)
    tree = item.find(P + "cSld/" + P + "spTree")
    if tree is None:
        raise ValueError("missing tree")
    text = []
    pics = []
    fonts = Counter()
    title_face = Counter()
    titles = []
    filler = 0
    raw = 0
    wordart = 0
    chart = 0
    table = 0
    multilevel = 0
    has_groups = tree.find(P + "grpSp") is not None
    for shape, box in walk(tree, (1 / width, 1 / height, 0, 0)):
        if shape.tag == P + "pic":
            if box is not None:
                pics.append(box)
            continue
        if shape.tag == P + "graphicFrame":
            chart += int(
                shape.find(
                    ".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
                )
                is not None
            )
            table += int(shape.find(".//" + A + "tbl") is not None)
            continue
        frame = shape.find(P + "txBody")
        if frame is None:
            continue
        txt = "".join(t.text or "" for t in frame.iter(A + "t"))
        han = len(CJK.findall(txt))
        if not txt.strip():
            continue
        raw += han
        if FILLER.search(txt):
            filler += 1
            continue
        is_title = any(
            t.get("type", "") in {"title", "ctrTitle"} for t in shape.iter(P + "ph")
        )
        pts = []
        local = Counter()
        seen_style = False
        for prop in frame.iter(A + "rPr", A + "defRPr", A + "endParaRPr"):
            if prop.tag != A + "endParaRPr":
                size = number(prop, "sz") / 100
                if 4 <= size <= 200:
                    pts.append(size)
            face = prop.find(A + "ea")
            if face is None and not han:
                face = prop.find(A + "latin")
            if face is not None:
                name = face.get("typeface", "").strip()
                if name and not name.startswith("+") and len(name) < 80:
                    local[name] += 1
            if not seen_style and any(
                prop.find(A + k) is not None
                for k in ["gradFill", "ln", "effectLst", "blipFill"]
            ):
                seen_style = True
        if is_title or (
            box is not None
            and box[1] < 0.175
            and han < 45
            and max(pts, default=0) >= 25
        ):
            title_face.update(local)
            titles.append(max(pts, default=0))
            role = "title"
        elif han >= 12:
            fonts.update(local)
            role = "body"
        else:
            role = "other"
        if any(t.get("prst") != "textNoShape" for t in frame.iter(A + "prstTxWarp")):
            wordart += 1
        if seen_style:
            multilevel += 1
        text.append((role, han, box, median(pts) if pts else None))
    body = [p for p in text if p[0] == "body"]
    coverage = sum(1 for p in body if p[2] is not None)
    sizes = [p[3] for p in body if p[3] is not None]
    big = [p for p in pics if 0.035 <= p[2] * p[3] < 0.84]
    full_image = any(p[2] * p[3] >= 0.84 for p in pics)
    cluster = "none"
    if big:
        leader = max(big, key=lambda b: b[2] * b[3])
        x, y, w, h = leader
        cx = x + w / 2
        cy = y + h / 2
        if w >= 0.70 and h <= 0.52:
            cluster = (
                "横图居上" if cy < 0.38 else "横图居下" if cy > 0.62 else "横图居中"
            )
        elif (
            len(big) >= 2
            and max(p[0] + p[2] / 2 for p in big) - min(p[0] + p[2] / 2 for p in big)
            > 0.31
        ):
            cluster = "横向多图"
        elif max(p[0] + p[2] / 2 for p in big) <= 0.40:
            cluster = "图在左侧"
        elif min(p[0] + p[2] / 2 for p in big) >= 0.60:
            cluster = "图在右侧"
        elif 0.35 <= cx <= 0.65:
            cluster = "中心主图"
        else:
            cluster = "其他分布"
    if full_image and raw < 12:
        cluster = "整图页"
    return {
        "han": raw,
        "body": sum(p[1] for p in body),
        "paragraphs": len(body),
        "geometry": coverage,
        "copy": len(text),
        "placeholders": filler,
        "title_pt": round(max(titles, default=0), 1),
        "body_pt": round(median(sizes), 1) if sizes else None,
        "photos": len(big),
        "full": full_image,
        "groups": has_groups,
        "charts": chart,
        "tables": table,
        "wordart": wordart,
        "rich": multilevel,
        "position": cluster,
        "body_family": fonts.most_common(1)[0][0] if fonts else None,
        "title_family": title_face.most_common(1)[0][0] if title_face else None,
    }


def run(root, out):
    if not root.is_dir():
        raise NotADirectoryError(root)
    out.mkdir(exist_ok=True, parents=True)
    record = out / "本地测量.jsonl"
    known = {}
    done = set()
    start = time.time()
    if record.exists():
        for line in record.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("pages"):
                known[row["key"]] = row["id"]
            done.add((row["path"], row["stamp"]))
    n = len(done)
    with record.open("a", encoding="utf-8") as f:
        for path, dirs, files in os.walk(root):
            dirs[:] = sorted(
                d
                for d in dirs
                if not (Path(path) / d).is_symlink()
                and not getattr(Path(path) / d, "is_junction", lambda: False)()
            )
            for filename in sorted(files):
                if not filename.lower().endswith(".pptx") or filename.startswith("~$"):
                    continue
                p = Path(path) / filename
                if p.is_symlink():
                    continue
                rel = p.relative_to(root)
                stamp = p.stat().st_mtime_ns
                if (str(rel), stamp) in done:
                    continue
                n += 1
                tag = rel.parts[0] if len(rel.parts) > 1 else "根目录"
                row = {"id": n, "path": str(rel), "group": tag, "stamp": stamp}
                try:
                    with zipfile.ZipFile(p, "r") as z:
                        slides = [name for name in z.namelist() if PART.fullmatch(name)]
                        if not slides or len(slides) > 5000:
                            raise ValueError("slide count")
                        doc = xml(z, "ppt/presentation.xml")
                        dim = doc.find(P + "sldSz")
                        width = max(number(dim, "cx", 12192000), 1)
                        height = max(number(dim, "cy", 6858000), 1)
                        rels = {
                            r.get("Id"): r.get("Target", "")
                            for r in xml(z, "ppt/_rels/presentation.xml.rels")
                        }
                        order = []
                        for item in doc.iter(P + "sldId"):
                            dest = rels.get(item.get(R + "id"), "").lstrip("/")
                            dest = dest if dest.startswith("ppt/") else "ppt/" + dest
                            if PART.fullmatch(dest) and dest in z.NameToInfo:
                                order.append(dest)
                        if order:
                            slides = order
                        body = repr(
                            [(z.getinfo(s).CRC, z.getinfo(s).file_size) for s in slides]
                        )
                        key = hashlib.sha256(
                            (str((width, height)) + body).encode()
                        ).hexdigest()
                        row.update(key=key, total=len(slides))
                        if key in known:
                            row["duplicate"] = known[key]
                        else:
                            pages = []
                            for s in slides:
                                try:
                                    info = summary(z, s, width, height)
                                except Exception as error:  # noqa: BLE001 - isolate individual broken slides
                                    info = {"error": type(error).__name__}
                                pages.append(info)
                            row.update(pages=pages, ratio=round(width / height, 3))
                            known[key] = n
                except Exception as error:  # noqa: BLE001 - log unreadable decks and keep the inventory
                    row["error"] = type(error).__name__
                f.write(
                    json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
                )
                if n % 50 == 0:
                    f.flush()
                    print(n, len(known), round(time.time() - start, 2), flush=True)
    print("done", n, len(known), round(time.time() - start, 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    run(a.root, a.out)
