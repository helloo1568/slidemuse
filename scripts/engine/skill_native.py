"""PowerPoint-native text orientation, math, line ends and deterministic verification."""

from lxml import etree as ET
from pptx.oxml.xmlchemy import OxmlElement
from skill_equations import NS, formula_xml

M = "{" + NS["m"] + "}"
A14 = "{" + NS["a14"] + "}"


def _tree(xml):
    return ET.fromstring(xml.encode("utf8"))


def math_nodes(obj):
    return obj._element.findall(".//" + M + "oMath")


def details(obj):
    return ["".join(n.itertext()) for n in math_nodes(obj)]


def edit_equation(obj):
    for node in math_nodes(obj):
        for term in node.iter(M + "t"):
            if term.text:
                term.text = "7" if term.text != "7" else "8"
                return
    raise ValueError("无可试改的公式项")


def apply_text(obj, e):
    body = obj.text_frame._txBody
    if e.get("vertical"):
        if e.get("rotation") or e.get("formula") or e.get("text_warp"):
            raise ValueError(e["id"] + " 竖排不能同时旋转、弯曲或用作公式")
        body.bodyPr.set("vert", "eaVert")
    if not e.get("formula"):
        return
    if e.get("spans") or e.get("soft_breaks"):
        raise ValueError("公式须独占一个文本框")
    try:
        math = _tree(formula_xml(e["text"]))
    except ValueError:
        return  # Unsupported expressions retain the editable source and are reported.
    para = body.xpath("./a:p")[0]
    for r in para.xpath("./a:r|./a:br"):
        para.remove(r)
    run = ET.Element(A14 + "m", nsmap={"a14": NS["a14"], "m": NS["m"]})
    run.append(math)
    last = para.xpath("./a:endParaRPr")
    if last:
        last[0].addprevious(run)
    else:
        para.append(run)
    for font in para.xpath("./a:pPr/a:defRPr/a:latin"):
        font.set("typeface", "Cambria Math")


def validate_text(obj, e, expected, errors, warnings, label):
    if "brush_glyphs" in e:
        for p in obj.text_frame.paragraphs:
            for script in ("latin", "ea"):
                defaults = p._p.xpath(f"./a:pPr/a:defRPr/a:{script}/@typeface")
                overrides = p._p.xpath(f"./a:r/a:rPr/a:{script}/@typeface")
                if defaults != [e["font"]] or any(f != e["font"] for f in overrides):
                    errors.append(label + " 书法文本框的字体被替换")
                    break
    vertical = obj.text_frame._txBody.bodyPr.get("vert") == "eaVert"
    if vertical != bool(e.get("vertical")):
        errors.append(label + " 竖排方向有变动")
    if e.get("formula"):
        try:
            math = _tree(formula_xml(e["text"]))
        except ValueError:
            warnings.append(label + " 公式语法暂不支持，原文保留为可编辑文字")
        else:
            found = math_nodes(obj)

            def canonical(n):
                return (
                    n.tag,
                    tuple(sorted(n.attrib.items())),
                    n.text,
                    tuple(map(canonical, n)),
                )

            if len(found) != 1 or canonical(found[0]) != canonical(math) or obj.text:
                errors.append(label + " 公式结构或字符有变化")
            return
    if obj.text != expected or math_nodes(obj):
        errors.append(label + " 文字与原稿不同")
    elif e.get("spans") and e.get("source") in {"pro-ocr-line", "pro-paragraph"}:
        check_spans(obj, e, errors, label)


def check_spans(obj, e, errors, label):
    """Use logical character offsets. A PowerPoint soft break isn't a character in the source."""
    spans = e["spans"]
    total = 0
    for index, paragraph in enumerate(obj.text_frame.paragraphs):
        total += int(index > 0)
        for run in paragraph.runs:
            begin = total
            total += len(run.text)
            for span in spans:
                if begin >= span["end"] or total <= span["start"]:
                    continue
                good = True
                if "bold" in span:
                    good &= run.font.bold == span["bold"]
                if "color" in span:
                    rgb = run._r.xpath("./a:rPr/a:solidFill/a:srgbClr")
                    good &= (
                        len(rgb) == 1
                        and rgb[0].get("val", "").upper()
                        == span["color"].lstrip("#").upper()
                    )
                if "tracking_pt" in span:
                    spc = run._r.xpath("./a:rPr/@spc")
                    good &= len(spc) == 1 and int(spc[0]) == round(
                        100 * span["tracking_pt"]
                    )
                if not good:
                    errors.append(
                        label + " 局部强调或字距与实测样式不同 " + run.text[:24]
                    )
                    return


def apply_ends(obj, ends, sizes=None):
    line = obj._element.spPr.get_or_add_ln()
    for i, (name, end) in enumerate(zip(("headEnd", "tailEnd"), ends)):
        for old in line.xpath("./a:" + name):
            line.remove(old)
        if end == "none":
            continue
        el = OxmlElement("a:" + name)
        el.set("type", end)
        if end == "triangle":
            width, length = sizes[i] if sizes else ("lg", "lg")
            el.set("w", width)
            el.set("len", length)
        line.append(el)


def sizes_match(obj, element):
    for i, name in enumerate(("headEnd", "tailEnd")):
        if element["ends"][i] != "triangle":
            continue
        xml = obj._element.xpath("./p:spPr/a:ln/a:" + name)
        if (
            not xml
            or [xml[0].get(k, "med") for k in ("w", "len")] != element["end_sizes"][i]
        ):
            return False
    return True


def read_ends(obj):
    return [
        next(
            (
                el.get("type", "none")
                for el in obj._element.xpath("./p:spPr/a:ln/a:" + name)
            ),
            "none",
        )
        for name in ("headEnd", "tailEnd")
    ]
