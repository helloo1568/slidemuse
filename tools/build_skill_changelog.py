"""从版本日志生成 PDF。只读核对同目录的安装 ZIP。"""

import os
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from reportlab.lib.pagesizes import A4
from reportlab.lib.textsplit import wordSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/技能更新日志.md"
DELIVERY = ROOT / "dist"
OUTPUT = DELIVERY / "04 Slidemuse PPT 技能更新日志.pdf"
WIDTH, HEIGHT = A4
LEFT, RIGHT = 48, WIDTH - 48
RED, INK, GREY, RULE = "#9b1d2e", "#171a1f", "#68605a", "#e6e0d6"
SIZE, LEADING = 12, 19


def read_notes(source, folder):
    entries = []
    for section in re.split(r"(?m)^## ", source.read_text(encoding="utf-8-sig"))[1:]:
        header, *items = section.strip().split("\n- ")
        version, day, title = header.strip().split(" · ", 2)
        if not re.fullmatch(r"\d+\.\d+\.\d+", version) or not title or not items:
            raise ValueError(f"更新记录缺少版本、标题或具体改动：{header}")
        if any(not item.strip() or "\n" in item.strip() for item in items):
            raise ValueError(f"{version} 的每项改动请单独写成一行列表")
        if entries and tuple(map(int, version.split("."))) >= tuple(
            map(int, entries[-1][0].split("."))
        ):
            raise ValueError(f"版本重复或未按新到旧排列：{version}")
        entries.append((version, date.fromisoformat(day), title, items))
    if not entries:
        raise ValueError("请先填写技能更新日志")
    expected = f"Slidemuse PPT-{entries[0][0]}.zip"
    packages = [p.name for p in folder.glob("*.zip") if p.is_file()]
    if packages != [expected]:
        raise ValueError(
            f"日志首条对应 {expected}，发货目录实际有 {packages}，请核对后再生成"
        )
    return entries


def wrap(item):
    # 尽量在句末或逗号处换行，不把标点或一两个字单独留在行首。
    width = RIGHT - LEFT - 15
    lines = []
    while pdfmetrics.stringWidth(item, "body", SIZE) > width:
        first = wordSplit(item, width - SIZE, "body", SIZE)[0][1]
        end = min(len(first), len(item) - 8)
        cut = max(first.rfind(p, end // 2, end) for p in "。，")
        if cut >= 0:
            end = cut + 1
        while item[end] in "，。、”？！）" or item[end - 1] in "“（":
            end -= 1
        lines.append(item[:end].rstrip())
        item = item[end:].lstrip()
    return lines + [item]


def paginate(entries):
    pages = [[]]
    used = 0
    for version, day, title, items in entries:
        groups = [wrap(item) for item in items]
        height = 25 + LEADING * sum(map(len, groups)) + 4 * (len(groups) - 1)
        if (
            height > 640
            or pdfmetrics.stringWidth(title, "heading", 14) > RIGHT - LEFT - 166
        ):
            raise ValueError(f"{version} 的标题或内容过长，请精简后重新生成")
        if len(pages[-1]) == 5 or used + height > 640:
            pages.append([])
            used = 0
        pages[-1].append((version, day, title, groups, height))
        used += height + 25
    if len(pages) > 1:
        while len(pages[-2]) > len(pages[-1]) + 1:
            if sum(row[-1] + 25 for row in pages[-1]) + pages[-2][-1][-1] > 640:
                break
            pages[-1].insert(0, pages[-2].pop())
    return pages


def render(path, entries):
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    pdfmetrics.registerFont(
        TTFont("body", os.getenv("SLIDEMUSE_PDF_FONT", str(fonts / "msyh.ttc")))
    )
    pdfmetrics.registerFont(
        TTFont("heading", os.getenv("SLIDEMUSE_PDF_BOLD", str(fonts / "msyhbd.ttc")))
    )
    pages = paginate(entries)
    pdf = Canvas(str(path), pagesize=A4, lang="zh-CN")
    pdf.setTitle("Slidemuse PPT 技能更新日志")
    pdf.setAuthor("Slidemuse PPT")

    def label(x, y, value, size, color=INK, font="body", right=False):
        pdf.setFillColor(color)
        pdf.setFont(font, size)
        draw = pdf.drawRightString if right else pdf.drawString
        draw(x, HEIGHT - y, value)

    def rule(y):
        pdf.setStrokeColor(RULE)
        pdf.setLineWidth(0.65)
        pdf.line(LEFT, HEIGHT - y, RIGHT, HEIGHT - y)

    for number, page in enumerate(pages, 1):
        label(LEFT, 52, "SLIDEMUSE PPT", 9, RED, "heading")
        label(RIGHT, 52, "04   版本记录", 9, GREY, right=True)
        rule(62)
        label(LEFT, 98, "技能更新日志", 23, INK, "heading")
        scope = (
            f"当前版本   {page[0][0]}"
            if number == 1
            else f"{page[0][0]}   至   {page[-1][0]}"
        )
        label(RIGHT, 97, scope, 11, RED, "heading", right=True)
        gap = min(53, (640 - sum(row[-1] for row in page)) / max(1, len(page) - 1))
        y = 137
        for index, (version, day, title, groups, height) in enumerate(page):
            if index:
                rule(y - gap / 2 - 10)
            pdf.bookmarkPage(version, fit="FitH", top=HEIGHT - y + 23)
            pdf.addOutlineEntry(f"{version}  {title}", version)
            label(LEFT, y, version, 14, RED, "heading")
            label(LEFT + 74, y, title, 14, INK, "heading")
            label(RIGHT, y, day.isoformat(), 10, GREY, right=True)
            line_y = y + 25
            for lines in groups:
                pdf.setFillColor(RED)
                pdf.circle(LEFT + 4, HEIGHT - line_y + 4, 1.8, fill=1, stroke=0)
                for line in lines:
                    label(LEFT + 15, line_y, line, SIZE, "#282d33")
                    line_y += LEADING
                line_y += 4
            y += height + gap
        rule(782)
        label(LEFT, 799, "Slidemuse PPT   ·   日期为各版本的打包日期", 9, GREY)
        label(RIGHT, 799, f"第 {number} 页 / 共 {len(pages)} 页", 9, GREY, right=True)
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    notes = read_notes(SOURCE, DELIVERY)
    with TemporaryDirectory(dir=ROOT, prefix="changelog-") as temp:
        draft = Path(temp) / OUTPUT.name
        render(draft, notes)
        draft.replace(OUTPUT)
    print(f"{OUTPUT}  共 {len(notes)} 个版本，最新为 {notes[0][0]}")
