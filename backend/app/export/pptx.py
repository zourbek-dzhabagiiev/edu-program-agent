"""Выгрузка слайдов одного модуля в .pptx. Тёмные обложки и разделители, белые рабочие слайды, без картинок.
Заметки докладчика лежат в notes слайда, план лекции с минутами в заметках разделителя темы."""
from __future__ import annotations

import math
from io import BytesIO
from typing import Any, Dict, Optional

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from app.models import Request, Skeleton
from app.textsafe import xml_safe

INK = RGBColor(0x17, 0x1F, 0x2D)
MUTED = RGBColor(0x5B, 0x64, 0x72)
SOFT = RGBColor(0xF1, 0xF3, 0xF5)
LINE = RGBColor(0xD5, 0xDA, 0xE0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ON_DARK = RGBColor(0xD5, 0xDA, 0xE0)
ON_DARK_MUTED = RGBColor(0xAA, 0xB2, 0xBF)
ACCENT = RGBColor(0xE8, 0xA8, 0x3A)
INK_SOFT = RGBColor(0x2A, 0x34, 0x47)
FONT, CODE_FONT = "Arial", "Courier New"
WIDTH, HEIGHT = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.7)
BODY_W = WIDTH - 2 * MARGIN
WARNING = "Черновик агента. Проверьте содержание перед занятием"
KIND_LABEL = {"summary": "Итоги", "question": "Вопрос для обсуждения"}


def _text(slide, left, top, width, height, text: str, size: int, bold: bool = False, color: RGBColor = INK,
          font: Optional[str] = None, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = line
        r.font.size, r.font.bold = Pt(size), bold
        r.font.color.rgb = color
        r.font.name = font or FONT
    return box


def _rect(slide, left, top, width, height, color: RGBColor, shape=MSO_SHAPE.RECTANGLE):
    box = slide.shapes.add_shape(shape, left, top, width, height)
    box.fill.solid()
    box.fill.fore_color.rgb = color
    box.line.fill.background()
    box.shadow.inherit = False
    return box


def _new_slide(prs, dark: bool = False):
    """Пустой слайд с номером в правом нижнем углу."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    if dark:
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = INK
    box = _text(slide, WIDTH - Inches(1.5), HEIGHT - Inches(0.6), Inches(0.9), Inches(0.4), str(len(prs.slides)), 12,
                color=ON_DARK_MUTED if dark else MUTED, align=PP_ALIGN.RIGHT)
    # поле вместо обычного текста: номер остаётся верным после перестановки слайдов
    run = box.text_frame.paragraphs[0].runs[0]._r
    field = run.makeelement(qn("a:fld"), {"id": "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}", "type": "slidenum"})
    for child in list(run):
        field.append(child)
    run.getparent().replace(run, field)
    return slide


def _notes(slide, text: str) -> None:
    if text.strip():
        slide.notes_slide.notes_text_frame.text = text


def _fit(texts, large: int, width: int, height: int) -> int:
    """Наибольший кегль, при котором каждый текст помещается в блок width x height. Тексты приходят от модели
    и бывают втрое длиннее обычного. Средняя ширина знака Arial около 0,55 кегля, строка занимает 1,2 кегля."""
    w, h = (width - Inches(0.2)) / Pt(1), (height - Inches(0.1)) / Pt(1)
    for size in range(large, 11, -1):
        per_line = max(1, int(w / (0.55 * size)))
        if all(sum(math.ceil(max(len(x), 1) / per_line) for x in t.split("\n")) * 1.2 * size <= h for t in texts):
            return size
    return 11


def _dot(slide, left, top, size, text: str, fill: RGBColor = ACCENT, color: RGBColor = INK) -> None:
    _rect(slide, left, top, size, size, fill, MSO_SHAPE.OVAL)
    _text(slide, left, top, size, size, text, max(12, int(size / Pt(1) * 0.42)), True, color,
          align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


def _check(slide, left, top, size) -> None:
    """Галочка в кружке фигурой: знака ✓ нет в Arial."""
    _rect(slide, left, top, size, size, ACCENT, MSO_SHAPE.OVAL)
    pts = [(.24, .52), (.33, .43), (.44, .54), (.68, .31), (.77, .40), (.44, .72)]
    path = slide.shapes.build_freeform(left + int(size * pts[0][0]), top + int(size * pts[0][1]), scale=1.0)
    path.add_line_segments([(left + int(size * x), top + int(size * y)) for x, y in pts[1:]], close=True)
    tick = path.convert_to_shape()
    tick.fill.solid()
    tick.fill.fore_color.rgb = INK
    tick.line.fill.background()
    tick.shadow.inherit = False


def _rows(slide, left, top, width, height, items, large: int, color: RGBColor = INK, checked: bool = False) -> None:
    """Пункты строками: кружок с номером (или галочкой) и текст по центру строки."""
    step = min(int(height / max(len(items), 1)), Inches(1.25))
    dot = min(Inches(0.5), int(step * 0.7))
    size = _fit(items, large, width - dot - Inches(0.25), step)
    for i, item in enumerate(items):
        y = top + step * i
        if checked:
            _check(slide, left, y + int((step - dot) / 2), dot)
        else:
            _dot(slide, left, y + int((step - dot) / 2), dot, str(i + 1))
        _text(slide, left + dot + Inches(0.25), y, width - dot - Inches(0.25), step, item, size, color=color,
              anchor=MSO_ANCHOR.MIDDLE)


def _title_size(title: str, large: int) -> int:
    return large if len(title) <= 60 else large - 8


def _cover(prs, course: str, title: str, lines, notes: str) -> None:
    s = _new_slide(prs, dark=True)
    _text(s, MARGIN, Inches(0.9), BODY_W, Inches(0.5), course, 16, color=ON_DARK_MUTED)
    _text(s, MARGIN, Inches(1.6), BODY_W, Inches(2.8), title, _title_size(title, 48), True, WHITE, anchor=MSO_ANCHOR.BOTTOM)
    for i, line in enumerate(lines):
        _text(s, MARGIN, Inches(4.8 + 0.6 * i), BODY_W, Inches(0.5), line, 20 if i == 0 else 16,
              color=ON_DARK if i == 0 else ON_DARK_MUTED)
    _notes(s, notes)


def _heading(slide, title: str, label: str = "") -> None:
    if label:
        _text(slide, MARGIN, Inches(0.3), BODY_W, Inches(0.35), label, 14, color=MUTED)
    _text(slide, MARGIN, Inches(0.65), BODY_W, Inches(1.3), title, _title_size(title, 36), True)


def _plan_slide(prs, plan) -> None:
    """Полоса времени: ширина отрезка пропорциональна минутам этапа, ниже расшифровка."""
    s = _new_slide(prs)
    _heading(s, "План лекции")
    total = sum(p["minutes"] for p in plan) or 1
    left, gap = MARGIN, Pt(3)
    for i, p in enumerate(plan):
        width = int(BODY_W * p["minutes"] / total)
        if width <= gap:
            continue
        fill, color = (ACCENT, INK) if i % 2 else (INK, WHITE)
        _rect(s, left, Inches(1.75), width - gap, Inches(0.7), fill)
        _text(s, left, Inches(1.75), width - gap, Inches(0.7), str(i + 1), 18, True, color,
              align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        left += width
    step = min(Inches(0.75), int(Inches(4.0) / max(len(plan), 1)))
    for i, p in enumerate(plan):
        y = Inches(2.75) + step * i
        _dot(s, MARGIN, y + int((step - Inches(0.4)) / 2), Inches(0.4), str(i + 1), SOFT)
        _text(s, MARGIN + Inches(0.65), y, BODY_W - Inches(2.4), step, p["stage"], 18, anchor=MSO_ANCHOR.MIDDLE)
        _text(s, WIDTH - MARGIN - Inches(1.6), y, Inches(1.6), step, f"{p['minutes']} мин", 18, True,
              align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)


def _question_slide(prs, sl) -> None:
    s = _new_slide(prs, dark=True)
    _dot(s, MARGIN, Inches(1.2), Inches(1.6), "?")
    left = MARGIN + Inches(2.2)
    width = WIDTH - MARGIN - left
    _text(s, left, Inches(1.2), width, Inches(0.4), KIND_LABEL["question"], 16, color=ON_DARK_MUTED)
    _text(s, left, Inches(1.75), width, Inches(2.6), sl["title"], _title_size(sl["title"], 40), True, WHITE)
    if sl["bullets"]:
        _rect(s, left, Inches(4.7), width, Inches(1.8), INK_SOFT, MSO_SHAPE.ROUNDED_RECTANGLE)
        joined = "\n".join(sl["bullets"])
        _text(s, left + Inches(0.3), Inches(4.7), width - Inches(0.6), Inches(1.8), joined,
              _fit([joined], 20, width - Inches(0.6), Inches(1.8)), color=ON_DARK, anchor=MSO_ANCHOR.MIDDLE)
    _notes(s, sl["notes"])


def _cards(s, bullets) -> None:
    """Пронумерованные карточки: до трёх в ряд, четыре и больше в две или три колонки."""
    n = len(bullets)
    cols = n if n <= 3 else 2 if n == 4 else 3
    rows = (n + cols - 1) // cols
    gap, top = Inches(0.3), Inches(2.2)
    width = int((BODY_W - gap * (cols - 1)) / cols)
    height = int((Inches(4.5) - gap * (rows - 1)) / rows)
    side = rows > 1 and cols == 2
    text_w = width - Inches(1.25 if side else 0.4)
    text_h = height - Inches(0.3 if side else 1.1)
    size = _fit(bullets, 22 if cols < 3 else 20, text_w, text_h)
    for i, b in enumerate(bullets):
        x = MARGIN + (width + gap) * (i % cols)
        y = top + (height + gap) * (i // cols)
        _rect(s, x, y, width, height, SOFT)
        _dot(s, x + Inches(0.25), y + Inches(0.25), Inches(0.55), str(i + 1))
        if side:
            _text(s, x + Inches(1.05), y + Inches(0.15), text_w, text_h, b, size, anchor=MSO_ANCHOR.MIDDLE)
        else:
            _text(s, x + Inches(0.2), y + Inches(1.0), text_w, text_h, b, size)


def _split_slide(s, sl) -> None:
    """Тёмная половина с заголовком, справа пункты строками."""
    panel = Inches(5.2)
    _rect(s, 0, 0, panel, HEIGHT, INK)
    longest = max(len(w) for w in sl["title"].split() or [""])
    _text(s, MARGIN, Inches(0.8), panel - MARGIN - Inches(0.3), HEIGHT - Inches(1.6), sl["title"],
          32 if longest > 11 or len(sl["title"]) > 45 else 40, True, WHITE, anchor=MSO_ANCHOR.MIDDLE)
    left = panel + Inches(0.6)
    _rows(s, left, Inches(0.8), WIDTH - left - MARGIN, Inches(5.9), sl["bullets"], 22)


def _steps_slide(s, sl) -> None:
    """Цепочка шагов на общей линии."""
    n = len(sl["bullets"])
    width = int(BODY_W / n)
    dot, y = Inches(0.9), Inches(2.8)
    _rect(s, MARGIN + int(width / 2), y + int(dot / 2) - Pt(1), width * (n - 1), Pt(2), LINE)
    for i, b in enumerate(sl["bullets"]):
        x = MARGIN + width * i
        _dot(s, x + int((width - dot) / 2), y, dot, str(i + 1), INK if i % 2 == 0 else ACCENT, WHITE if i % 2 == 0 else INK)
        _text(s, x + Inches(0.1), y + Inches(1.2), width - Inches(0.2), Inches(2.6), b, _fit(sl["bullets"], 20, width - Inches(0.2), Inches(2.6)),
              align=PP_ALIGN.CENTER)


def _code_slide(s, sl) -> None:
    lines = sl["code"].split("\n")
    bullets = sl["bullets"]
    longest = max(len(x) for x in lines)
    beside = len(bullets) > 1 and longest <= 58
    top = Inches(2.2)
    if beside:
        width, height = Inches(7.9), Inches(4.5)
    else:
        width, height = BODY_W, Inches(3.3) if bullets else Inches(4.5)
    _rect(s, MARGIN, top, width, height, INK)
    for i in range(3):
        _rect(s, MARGIN + Inches(0.25 + 0.25 * i), top + Inches(0.2), Inches(0.13), Inches(0.13),
              ACCENT if i == 0 else INK_SOFT, MSO_SHAPE.OVAL)
    # ширина знака Courier равна 0,6 кегля, строка занимает 1,2 кегля
    size = int(min(20, (width - Inches(0.6)) / Pt(1) / (0.6 * max(longest, 1)),
                   (height - Inches(0.7)) / Pt(1) / (1.2 * len(lines))))
    _text(s, MARGIN + Inches(0.2), top + Inches(0.5), width - Inches(0.4), height - Inches(0.6), sl["code"], max(10, size),
          color=WHITE, font=CODE_FONT, anchor=MSO_ANCHOR.MIDDLE)
    if not bullets:
        return
    if beside:
        left = MARGIN + width + Inches(0.3)
        _rows(s, left, top, WIDTH - left - MARGIN, height, bullets, 18)
    else:
        top += height + Inches(0.15)
        joined, room = "\n".join(bullets), HEIGHT - top - Inches(0.6)
        _text(s, MARGIN, top, BODY_W, room, joined, _fit([joined], 20, BODY_W, room))


def _content_slide(prs, sl, variant: int) -> None:
    if sl["kind"] == "title":
        _cover(prs, "", sl["title"], sl["bullets"], sl["notes"])
        return
    if sl["kind"] == "question":
        _question_slide(prs, sl)
        return
    s = _new_slide(prs)
    bullets = sl["bullets"]
    short = max((len(b) for b in bullets), default=0) <= 90
    layout = variant % 3
    if sl["kind"] == "code" and sl["code"].strip():
        _heading(s, sl["title"])
        _code_slide(s, sl)
    elif sl["kind"] == "summary":
        _heading(s, sl["title"], KIND_LABEL["summary"])
        _rect(s, MARGIN, Inches(2.2), BODY_W, Inches(4.5), SOFT, MSO_SHAPE.RECTANGLE)
        _rows(s, MARGIN + Inches(0.4), Inches(2.35), BODY_W - Inches(0.8), Inches(4.2), bullets, 24, checked=True)
    elif not bullets:
        _heading(s, sl["title"])
    elif layout == 1:
        _split_slide(s, sl)
    elif layout == 2 and 3 <= len(bullets) <= 5 and short:
        _heading(s, sl["title"])
        _steps_slide(s, sl)
    else:
        _heading(s, sl["title"])
        _cards(s, bullets)
    _notes(s, sl["notes"])


def build_pptx(sk: Skeleton, req: Request, module_result: Dict[str, Any]) -> bytes:
    sk, req = Skeleton.from_dict(xml_safe(sk.to_dict())), Request.from_dict(xml_safe(req.to_dict()))
    module_result = xml_safe(module_result)
    prs = Presentation()
    prs.slide_width, prs.slide_height = WIDTH, HEIGHT

    module = next((m for m in sk.modules if m.id == module_result["moduleId"]), None)
    module_title = (module.title if module else module_result.get("moduleTitle")) or module_result["moduleId"]
    module_hours = sum(t.hours.total for t in module.topics) if module else 0

    _cover(prs, req.topic or "Образовательная программа", module_title, [f"Объём модуля: {module_hours:g} ч"],
           "Титульный слайд модуля. Сформирован агентом по утверждённому каркасу.")

    for lec in module_result["lectures"]:
        lines = [f"Лекция: {lec['minutes']} мин"]
        if lec["outcomeIds"]:
            lines.append("Результаты обучения: " + ", ".join(lec["outcomeIds"]))
        plan = "\n".join(f"{p['stage']} ({p['minutes']} мин): {p['content']}" for p in lec["plan"])
        _cover(prs, module_title, lec["title"], lines, "План лекции:\n" + plan)
        _plan_slide(prs, lec["plan"])
        variant = 0
        for sl in lec["slides"]:
            _content_slide(prs, sl, variant)
            variant += sl["kind"] == "content"

    s = _new_slide(prs, dark=True)
    _text(s, MARGIN, Inches(2.8), BODY_W, Inches(1.5), WARNING, 30, True, WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    _notes(s, "Слайды составлены агентом без проверки специалистом. Факты, примеры и код проверяет методист.")

    buf = BytesIO()
    prs.save(buf)
    return buf.getvalue()
