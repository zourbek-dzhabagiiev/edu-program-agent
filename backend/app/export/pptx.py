"""Выгрузка слайдов одного модуля в .pptx. Белый фон, тёмный текст, шрифты по умолчанию, без картинок.
Заметки докладчика лежат в notes слайда, план лекции с минутами в заметках разделителя темы."""
from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, Optional

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from app.models import Request, Skeleton
from app.textsafe import xml_safe

INK = RGBColor(0x17, 0x1F, 0x2D)
MUTED = RGBColor(0x5B, 0x64, 0x72)
CODE_BG = RGBColor(0xF1, 0xF3, 0xF5)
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
        if font:
            r.font.name = font
    return box


def _bullets(slide, top, height, bullets, size: int) -> None:
    box = slide.shapes.add_textbox(MARGIN, top, BODY_W, height)
    tf = box.text_frame
    tf.word_wrap = True
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(8)
        r = p.add_run()
        r.text = "•  " + b
        r.font.size = Pt(size)
        r.font.color.rgb = INK


def _notes(slide, text: str) -> None:
    if text.strip():
        slide.notes_slide.notes_text_frame.text = text


def _bullet_size(bullets) -> int:
    chars = sum(len(b) for b in bullets)
    return 20 if chars <= 520 and len(bullets) <= 5 else 18 if chars <= 760 else 16


def build_pptx(sk: Skeleton, req: Request, module_result: Dict[str, Any]) -> bytes:
    sk, req = Skeleton.from_dict(xml_safe(sk.to_dict())), Request.from_dict(xml_safe(req.to_dict()))
    module_result = xml_safe(module_result)
    prs = Presentation()
    prs.slide_width, prs.slide_height = WIDTH, HEIGHT
    blank = prs.slide_layouts[6]

    module = next((m for m in sk.modules if m.id == module_result["moduleId"]), None)
    module_title = (module.title if module else module_result.get("moduleTitle")) or module_result["moduleId"]
    module_hours = sum(t.hours.total for t in module.topics) if module else 0

    s = prs.slides.add_slide(blank)
    _text(s, MARGIN, Inches(2.0), BODY_W, Inches(1.6), req.topic or "Образовательная программа", 36, True, anchor=MSO_ANCHOR.BOTTOM)
    _text(s, MARGIN, Inches(3.8), BODY_W, Inches(1.0), module_title, 26)
    _text(s, MARGIN, Inches(4.9), BODY_W, Inches(0.6), f"Объём модуля: {module_hours:g} ч", 18, color=MUTED)
    _notes(s, "Титульный слайд модуля. Сформирован агентом по утверждённому каркасу.")

    for lec in module_result["lectures"]:
        s = prs.slides.add_slide(blank)
        _text(s, MARGIN, Inches(1.8), BODY_W, Inches(1.8), lec["title"], 34, True, anchor=MSO_ANCHOR.BOTTOM)
        _text(s, MARGIN, Inches(3.8), BODY_W, Inches(0.6), f"Лекция: {lec['minutes']} мин", 20, color=MUTED)
        if lec["outcomeIds"]:
            _text(s, MARGIN, Inches(4.5), BODY_W, Inches(0.6), "Результаты обучения: " + ", ".join(lec["outcomeIds"]), 16, color=MUTED)
        plan = "\n".join(f"{p['stage']} ({p['minutes']} мин): {p['content']}" for p in lec["plan"])
        _notes(s, "План лекции:\n" + plan)

        for sl in lec["slides"]:
            s = prs.slides.add_slide(blank)
            if sl["kind"] == "title":
                _text(s, MARGIN, Inches(2.2), BODY_W, Inches(1.8), sl["title"], 34, True, anchor=MSO_ANCHOR.BOTTOM)
                if sl["bullets"]:
                    _text(s, MARGIN, Inches(4.2), BODY_W, Inches(2.0), "\n".join(sl["bullets"]), 20, color=MUTED)
            else:
                label = KIND_LABEL.get(sl["kind"])
                if label:
                    _text(s, MARGIN, Inches(0.35), BODY_W, Inches(0.4), label, 14, color=MUTED)
                _text(s, MARGIN, Inches(0.7), BODY_W, Inches(1.3), sl["title"], 28, True, anchor=MSO_ANCHOR.TOP)
                top = Inches(2.1)
                if sl["kind"] == "code" and sl["code"].strip():
                    box = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN, top, BODY_W, Inches(3.4))
                    box.fill.solid()
                    box.fill.fore_color.rgb = CODE_BG
                    box.line.fill.background()
                    box.shadow.inherit = False
                    _text(s, MARGIN + Inches(0.2), top + Inches(0.1), BODY_W - Inches(0.4), Inches(3.2), sl["code"], 14, font="Courier New")
                    top = top + Inches(3.6)
                    if sl["bullets"]:
                        _bullets(s, top, HEIGHT - top - Inches(0.4), sl["bullets"], 16)
                elif sl["bullets"]:
                    _bullets(s, top, HEIGHT - top - Inches(0.5), sl["bullets"], _bullet_size(sl["bullets"]))
            _notes(s, sl["notes"])

    s = prs.slides.add_slide(blank)
    _text(s, MARGIN, Inches(2.8), BODY_W, Inches(1.5), WARNING, 30, True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    _notes(s, "Слайды составлены агентом без проверки специалистом. Факты, примеры и код проверяет методист.")

    buf = BytesIO()
    prs.save(buf)
    return buf.getvalue()
