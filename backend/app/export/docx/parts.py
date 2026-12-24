"""Части документа вне разделов шаблона: титул, приложения, сведения о черновике, отчёт автопроверки."""
from __future__ import annotations

from typing import Any, Dict, List

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from app.normative import CONFIRMED, normative_items
from app.pipeline.extras import final_test_questions, requirement_status
from app.pipeline.lectures import lectures_coverage
from app.provenance import LABELS
from app.templates.registry import get_template

from .context import DocContext
from .tables import EMPTY, pending, table

STATUS_TEXT = {"ok": "пройден", "todo": "не выполнен", "warn": "есть замечания", "error": "ошибка"}


def write_title(ctx: DocContext) -> None:
    doc, tpl = ctx.doc, get_template(ctx.template)
    if tpl["approvalBlock"]:
        for line in ("УТВЕРЖДЕНО", f"Приказ № {EMPTY} от {EMPTY}", f"Руководитель: {EMPTY}  подпись: {EMPTY}"):
            doc.add_paragraph(line).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for line, bold, size, before in ((tpl["documentKind"], False, 14, 110), (f"«{ctx.req.topic}»", True, 18, 12)):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(12)
        r = p.add_run(line)
        r.bold, r.font.size = bold, Pt(size)
    p = doc.add_paragraph("Черновик, подготовленный агентом. Требует утверждения методистом.")
    p.runs[0].italic = True
    if tpl.get("normativePlacement") == "preamble":
        items = normative_items(ctx.template, ctx.sk, ctx.req, ctx.references)
        doc.add_paragraph("Программа разработана в соответствии с: " + "; ".join(i["title"] for i in items) + ".")
        if any(i["status"] != CONFIRMED for i in items):
            pending(doc, "[Часть актов не подтверждена агентом: проверьте их по первоисточнику.]")


def _question_block(doc, i: int, q: Dict[str, Any], tail: str) -> None:
    doc.add_paragraph(f"{i}. {q['text']}")
    for j, o in enumerate(q["options"]):
        doc.add_paragraph(f"{'ABCD'[j]}) {o}")
    doc.add_paragraph(f"Ключ: {'ABCD'[q['answer']]}. Результат {q['outcomeId']}{tail}.").runs[0].italic = True


def _write_final_test(doc, kit: Dict[str, Any]) -> None:
    final = kit.get("finalTest")
    if not final:
        return
    doc.add_heading(f"Итоговый тест ({final['size']} вопросов)", level=3)
    if final["shortage"]:
        pending(doc, f"[Запрошено {final['requested']} вопросов, прошедших проверку не хватило: собрано {final['size']}.]")
    for i, q in enumerate(final_test_questions(kit), 1):
        _question_block(doc, i, q, "")


def _write_task(doc, t: Dict[str, Any]) -> None:
    doc.add_paragraph().add_run(f"Задание {t['id']}. {t['title']}").bold = True
    doc.add_paragraph(t["description"])
    doc.add_paragraph("Раскрывает результаты: " + ", ".join(t["outcomeIds"]))
    if t.get("materials"):
        doc.add_paragraph("Материалы, которые подготовит преподаватель: " + t["materials"])
    if t.get("review"):
        pending(doc, f"[Требует проверки методистом: {t['review']}]")
    table(doc, ["Критерий", "Баллы"], [[c["text"], str(c["points"])] for c in t["criteria"]]
          + [["Итого", str(sum(c["points"] for c in t["criteria"]))]])


def _write_module_materials(doc, km: Dict[str, Any]) -> None:
    for e in km.get("errors", []):
        pending(doc, f"[Не устранено проверкой: {e}]")
    for q in km.get("quarantined", []):
        doc.add_paragraph().add_run(f"Исключено из комплекта проверкой: {q['id']}").bold = True
        doc.add_paragraph(q["text"])
        pending(doc, f"[Причина: {q['review']} Ключ: {'ABCD'[q['answer']]}. Верните вопрос, только проверив его сами.]")
    if km.get("questions") and not km.get("reviewed", True) and not km.get("errors"):
        pending(doc, "[Второй проход ИИ для этого модуля не отработал: ключи проверены только автором. Проверьте их сами.]")
    for t in km.get("tasks", []):
        _write_task(doc, t)
    if km.get("questions"):
        doc.add_paragraph().add_run("Тестовые вопросы").bold = True
    for i, q in enumerate(km.get("questions", []), 1):
        _question_block(doc, i, q, f", сложность: {q['difficulty']}")
        if q.get("review"):
            pending(doc, f"[Требует проверки методистом: {q['review']}]")


def write_appendices(ctx: DocContext) -> None:
    """Оценочные материалы и итоговый тест. Без комплекта ничего не пишет."""
    kit, doc = ctx.kit, ctx.doc
    if not kit:
        return
    doc.add_heading("Приложение. Оценочные материалы", level=1).paragraph_format.page_break_before = True
    pending(doc, "[Ключи и критерии составлены ИИ-агентом и проверены вторым проходом ИИ. Методист подтверждает ключи до использования: "
                 "особенно в вопросах с расчётом по коду.]")
    titles = {m.id: m.title for m in ctx.sk.modules}
    for km in kit.get("modules", []):
        doc.add_heading(titles.get(km["moduleId"], km["moduleId"]), level=3)
        _write_module_materials(doc, km)
    _write_final_test(doc, kit)


def write_draft_notes(ctx: DocContext, missing: List[str]) -> None:
    doc = ctx.doc
    doc.add_heading("Сведения о черновике", level=1).paragraph_format.page_break_before = True
    m = ctx.metrics
    if m and m["generation"]["calls"]:
        g = m["generation"]
        doc.add_paragraph(f"Черновик создан агентом за {max(1, round(g['seconds'] / 60))} мин, стоимость генерации {g['rub']:.2f} ₽ "
                          f"({g['tokensIn'] + g['tokensOut']} токенов, модели GigaChat в Cloud.ru).")
    unmet = [r for r in requirement_status(ctx.req, ctx.kit, lectures_coverage(ctx.sk, ctx.lectures), ctx.sk)
             if r["status"] in ("not_done", "todo", "partial", "manual")]
    if unmet:
        doc.add_paragraph("Пожелания запроса, требующие вашего внимания:")
        for r in unmet:
            doc.add_paragraph(f"{r['text']}: {r['note']}", style="List Bullet")
    if missing:
        doc.add_paragraph("Разделы, требующие заполнения:")
        for name in missing:
            doc.add_paragraph(name, style="List Bullet")


def write_report_appendix(ctx: DocContext) -> None:
    report, doc = ctx.report, ctx.doc
    if not report:
        return
    doc.add_heading("Приложение. Отчёт автопроверки", level=1).paragraph_format.page_break_before = True
    s = report["summary"]
    doc.add_paragraph(f"Пунктов проверки: {s['total']}. Пройдено: {s['ok']}. С замечаниями: {s['warn'] + s['todo']}. С ошибками: {s['error']}.")
    table(doc, ["Пункт", "Статус", "Пояснение"],
          [[f"{i['number']}. {i['title']}", STATUS_TEXT.get(i["status"], i["status"]), i["message"]] for i in report["checklist"]])
    doc.add_paragraph().add_run("Уровни доверия").bold = True
    for text in LABELS.values():
        doc.add_paragraph(text, style="List Bullet")
    doc.add_paragraph("Часы, минуты, баллы и покрытие результатов считает программа. Формулировки, вопросы и задания предлагает ИИ-агент, "
                      "проверяют их правила программы; ключи вопросов окончательно подтверждает методист.")
    doc.add_paragraph().add_run("Что подтвердить методисту").bold = True
    for c in report["toConfirm"]:
        doc.add_paragraph(c["text"], style="List Bullet")
