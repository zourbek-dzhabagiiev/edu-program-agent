"""Оформление документа: лист A4, поля, шрифты, колонтитул с номером страницы, вид таблиц."""
from __future__ import annotations

import re
from typing import List

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

INK = RGBColor(0x17, 0x1F, 0x2D)
MUTED = RGBColor(0x5F, 0x68, 0x76)
FONT = "Times New Roman"
TEXT_WIDTH_MM = 165
NUMBER = re.compile(r"^-?\d+([.,]\d+)?$")


def _set_font(style, size: int, bold: bool) -> None:
    style.font.name, style.font.size, style.font.bold = FONT, Pt(size), bold
    style.font.color.rgb = INK
    fonts = style.element.rPr.rFonts
    # ссылки на шрифт темы перекрывают заданный шрифт, поэтому их убираем
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn(f"w:{attr}"), None)
    fonts.set(qn("w:cs"), FONT)


def _page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)


def setup_document(doc) -> None:
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin, section.right_margin = Mm(30), Mm(15)
    section.top_margin, section.bottom_margin = Mm(20), Mm(20)
    section.different_first_page_header_footer = True
    _page_number(section.footer.paragraphs[0])
    _set_font(doc.styles["Normal"], 12, False)
    for name, size in (("Heading 1", 14), ("Heading 2", 13), ("Heading 3", 12)):
        _set_font(doc.styles[name], size, True)
        fmt = doc.styles[name].paragraph_format
        fmt.space_before, fmt.space_after, fmt.keep_with_next = Pt(14), Pt(6), True


def _border(tag: str, size: int, color: str = "171F2D"):
    el = OxmlElement(f"w:{tag}")
    for key, value in (("val", "single" if size else "nil"), ("sz", str(size)), ("color", color)):
        el.set(qn(f"w:{key}"), value)
    return el


def _borders(table) -> None:
    """Только горизонтальные линии: тёмные сверху, снизу и под шапкой, светлые между строками."""
    box = OxmlElement("w:tblBorders")
    for tag, size, color in (("top", 12, "171F2D"), ("left", 0, "auto"), ("bottom", 12, "171F2D"), ("right", 0, "auto"),
                             ("insideH", 4, "D5DAE0"), ("insideV", 0, "auto")):
        box.append(_border(tag, size, color))
    # Word проверяет порядок элементов в tblPr, поэтому не append
    table._tbl.tblPr.insert_element_before(box, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")
    for cell in table.rows[0].cells:
        edges = OxmlElement("w:tcBorders")
        edges.append(_border("bottom", 12))
        cell._tc.get_or_add_tcPr().append(edges)


def _column_widths(rows: List[List[str]]) -> List[int]:
    weights = []
    for column in zip(*rows):
        longest_word = max((len(w) for text in column for w in text.split()), default=1)
        weights.append(max(longest_word, max(len(text) for text in column) ** 0.5 * 3, 4))
    return [Mm(TEXT_WIDTH_MM * w / sum(weights)) for w in weights]


def style_table(table, rows: List[List[str]]) -> None:
    """rows: тексты всех строк вместе с шапкой."""
    _borders(table)
    repeat = OxmlElement("w:tblHeader")
    table.rows[0]._tr.get_or_add_trPr().append(repeat)
    widths = _column_widths(rows)
    numeric = [all(NUMBER.match(r[i]) for r in rows[1:] if r[i]) and any(r[i] for r in rows[1:]) for i in range(len(widths))]
    table.autofit = False
    for col, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        col.set(qn("w:w"), str(int(width / 635)))
    for n, row in enumerate(table.rows):
        total = n > 0 and rows[n][0].startswith("Итого")
        for i, cell in enumerate(row.cells):
            cell.width = widths[i]
            for p in cell.paragraphs:
                if numeric[i] and i:
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for r in p.runs:
                    r.font.size = Pt(10.5)
                    r.bold = n == 0 or total or None
