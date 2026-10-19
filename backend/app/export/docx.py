"""Выгрузка черновика программы в .docx по разделам шаблона АЦР (приложение A спецификации).
Заполняется только то, что есть в каркасе и запросе. Остальные разделы остаются с явной пометкой.
Реквизиты, ФИО и подписи не заполняются."""
from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from app.metrics import build_metrics
from app.models import Request, Skeleton
from app.normative import CONFIRMED, competency_standard, normative_items
from app.pipeline.extras import calendar_rows, final_test_questions, requirement_status
from app.pipeline.lectures import lectures_coverage
from app.provenance import LABELS
from app.templates.registry import get_template
from app.templates.sections import template_sections
from app.validators.competency_map import build_competency_map
from app.validators.report import build_report

KIND_TITLES = {"knowledge": "Знания", "ability": "Умения", "skill": "Навыки"}
EMPTY = "____________"
PENDING = "[Не сформировано агентом: заполняется методистом или на следующем шаге]"
UNCONFIRMED = "не подтверждён"

def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _table(doc, header: List[str], rows: List[List[str]]) -> None:
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = h
        for r in cell.paragraphs[0].runs:
            r.bold = True
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v


def _pending(doc, note: str = PENDING) -> None:
    p = doc.add_paragraph()
    r = p.add_run(note)
    r.italic = True


def _plan_rows(sk: Skeleton, detailed: bool) -> List[List[str]]:
    rows: List[List[str]] = []
    for m in sk.modules:
        h = [sum(getattr(t.hours, k) for t in m.topics) for k in ("lec", "pr", "lab", "srs")]
        rows.append([m.title, _num(sum(h)), *[_num(x) for x in h], ""])
        if detailed:
            for t in m.topics:
                th = t.hours
                rows.append([f"    {t.title}", _num(th.total), _num(th.lec), _num(th.pr), _num(th.lab), _num(th.srs), ""])
    a = sk.attestation
    rows.append([f"Итоговая аттестация: {a.form}", _num(a.hours), "0", "0", "0", "0", a.form])
    total = sum(t.hours.total for m in sk.modules for t in m.topics) + a.hours
    parts = [sum(getattr(t.hours, k) for m in sk.modules for t in m.topics) for k in ("lec", "pr", "lab", "srs")]
    rows.append(["Итого", _num(total), *[_num(x) for x in parts], ""])
    return rows


def _function_cell(c, req: Request) -> str:
    """Профстандарт и трудовые функции компетенции с пометкой, откуда они взяты."""
    std = competency_standard(c, req)
    if std:
        cand = std["candidate"]
        status = "подтверждён" if std["status"] == CONFIRMED else UNCONFIRMED
        return (f"{cand['code']} «{cand['title']}»\nТрудовые функции: " + "; ".join(std["functions"]) + f"\n({status}: {std['note']})")
    if c.labor_function_note:
        return f"{c.labor_function_note} ({UNCONFIRMED})"
    return f"{EMPTY} (подходящая трудовая функция не найдена, указывает методист, {UNCONFIRMED})"


def _competency_table(doc, sk: Skeleton, template: str, req: Request) -> None:
    with_function = bool(get_template(template).get("requiresProfStandards"))
    header = ["Компетенция"] + (["Трудовая функция (код)"] if with_function else []) + ["Знания", "Умения", "Навыки"]
    kinds = {o.id: o for o in sk.outcomes}
    rows = []
    for c in sk.competencies:
        row = [f"{c.id}. {c.title}"]
        if with_function:
            row.append(_function_cell(c, req))
        for kind in ("knowledge", "ability", "skill"):
            row.append("\n".join(f"{oid}. {kinds[oid].text}" for oid in c.outcome_ids if oid in kinds and kinds[oid].kind == kind))
        rows.append(row)
    _table(doc, header, rows)


def _map_table(doc, sk: Skeleton, kit: Dict[str, Any], lectures: Optional[List[Dict[str, Any]]],
               candidates: Optional[List[Dict[str, Any]]] = None) -> None:
    cmap = build_competency_map(sk, kit, lectures, candidates)
    rows = []
    for c in cmap["competencies"]:
        rows.append([f"{c['id']}. {c['title']}", "", "", "", ""])
        for o in c["outcomes"]:
            rows.append([f"{o['id']}. {o['text']}", ", ".join(t["id"] for t in o["topics"]), ", ".join(o["questions"]),
                         ", ".join(str(x) for x in o["tasks"]),
                         "да" if o["status"] == "ok" else "НЕТ: " + "; ".join(o["problems"])])
    _table(doc, ["Компетенция / результат", "Темы", "Вопросы", "Задания", "Итог"], rows)


def _coverage_table(doc, sk: Skeleton, kit: Dict[str, Any]) -> None:
    q_count: Dict[str, int] = {}
    t_count: Dict[str, int] = {}
    for m in kit.get("modules", []):
        for q in m.get("questions", []):
            q_count[q["outcomeId"]] = q_count.get(q["outcomeId"], 0) + 1
        for t in m.get("tasks", []):
            for o in t.get("outcomeIds", []):
                t_count[o] = t_count.get(o, 0) + 1
    rows = []
    for o in sk.outcomes:
        q, t = q_count.get(o.id, 0), t_count.get(o.id, 0)
        rows.append([o.id, o.text, str(q), str(t), "да" if q + t >= 2 else "НЕТ: меньше двух средств"])
    _table(doc, ["Результат", "Формулировка", "Вопросов", "Заданий", "Проверяется двумя средствами"], rows)


def _final_test(doc, kit: Dict[str, Any]) -> None:
    final = kit.get("finalTest")
    if not final:
        return
    doc.add_heading(f"Итоговый тест ({final['size']} вопросов)", level=3)
    if final["shortage"]:
        _pending(doc, f"[Запрошено {final['requested']} вопросов, прошедших проверку не хватило: собрано {final['size']}.]")
    for i, q in enumerate(final_test_questions(kit), 1):
        doc.add_paragraph(f"{i}. {q['text']}")
        for j, o in enumerate(q["options"]):
            doc.add_paragraph(f"{'ABCD'[j]}) {o}")
        doc.add_paragraph(f"Ключ: {'ABCD'[q['answer']]}. Результат {q['outcomeId']}.").runs[0].italic = True


def _appendix(doc, sk: Skeleton, kit: Dict[str, Any]) -> None:
    doc.add_heading("Приложение. Оценочные материалы", level=2)
    _pending(doc, "[Ключи и критерии составлены ИИ-агентом и проверены вторым проходом ИИ. Методист подтверждает ключи до использования: "
                  "особенно в вопросах с расчётом по коду.]")
    titles = {m.id: m.title for m in sk.modules}
    for km in kit.get("modules", []):
        doc.add_heading(titles.get(km["moduleId"], km["moduleId"]), level=3)
        for e in km.get("errors", []):
            _pending(doc, f"[Не устранено проверкой: {e}]")
        for q in km.get("quarantined", []):
            doc.add_paragraph().add_run(f"Исключено из комплекта проверкой: {q['id']}").bold = True
            doc.add_paragraph(q["text"])
            _pending(doc, f"[Причина: {q['review']} Ключ: {'ABCD'[q['answer']]}. Верните вопрос, только проверив его сами.]")
        if km.get("questions") and not km.get("reviewed", True) and not km.get("errors"):
            _pending(doc, "[Второй проход ИИ для этого модуля не отработал: ключи проверены только автором. Проверьте их сами.]")
        for t in km.get("tasks", []):
            doc.add_paragraph().add_run(f"Задание {t['id']}. {t['title']}").bold = True
            doc.add_paragraph(t["description"])
            doc.add_paragraph("Раскрывает результаты: " + ", ".join(t["outcomeIds"]))
            if t.get("materials"):
                doc.add_paragraph("Материалы, которые подготовит преподаватель: " + t["materials"])
            if t.get("review"):
                _pending(doc, f"[Требует проверки методистом: {t['review']}]")
            _table(doc, ["Критерий", "Баллы"], [[c["text"], str(c["points"])] for c in t["criteria"]]
                   + [["Итого", str(sum(c["points"] for c in t["criteria"]))]])
        if km.get("questions"):
            doc.add_paragraph().add_run("Тестовые вопросы").bold = True
        for i, q in enumerate(km.get("questions", []), 1):
            doc.add_paragraph(f"{i}. {q['text']}")
            for j, o in enumerate(q["options"]):
                doc.add_paragraph(f"{'ABCD'[j]}) {o}")
            r = doc.add_paragraph(f"Ключ: {'ABCD'[q['answer']]}. Результат {q['outcomeId']}, сложность: {q['difficulty']}.").runs[0]
            r.italic = True
            if q.get("review"):
                _pending(doc, f"[Требует проверки методистом: {q['review']}]")


def _lecture_plans(doc, sk: Skeleton, lectures: Optional[List[Dict[str, Any]]]) -> bool:
    """План лекций каждого модуля: таблица «Этап, мин, содержание» на тему. True, если планы есть для всех модулей с лекциями."""
    by_module = {r["moduleId"]: r for r in lectures or [] if r.get("lectures")}
    if not by_module:
        return False
    for n, m in enumerate(sk.modules, 1):
        r = by_module.get(m.id)
        if not r:
            continue
        doc.add_paragraph().add_run(f"План лекций модуля {n}. {m.title}").bold = True
        for lec in r["lectures"]:
            doc.add_paragraph(f"{lec['title']} ({lec['minutes']} мин)")
            _table(doc, ["Этап", "Мин", "Содержание"], [[p["stage"], str(p["minutes"]), p["content"]] for p in lec["plan"]])
    cover = lectures_coverage(sk, lectures)
    if cover["missing"]:
        _pending(doc, "[Планы лекций не созданы для модулей: " + ", ".join(cover["missing"]) + "]")
        return False
    _pending(doc, "[Слайды лекций выгружаются отдельным файлом .pptx. Содержание составлено агентом, проверьте его перед занятием.]")
    return True


def _work_programs(doc, wp: Optional[Dict[str, Any]]) -> None:
    for n, m in enumerate((wp or {}).get("modules", []), 1):
        h = m["hours"]
        doc.add_paragraph().add_run(f"Рабочая программа модуля {n}. {m['title']}").bold = True
        if m["goal"]:
            doc.add_paragraph(f"Цель модуля. {m['goal']}")
        for o in m["outcomes"]:
            doc.add_paragraph(f"{o['id']}. {o['text']}", style="List Bullet")
        doc.add_paragraph(f"Объём модуля: {_num(h['total'])} ч (лекции {_num(h['lec'])}, практики {_num(h['pr'])}, "
                          f"лабораторные {_num(h['lab'])}, самостоятельная работа {_num(h['srs'])}).")
        _table(doc, ["Тема", "Всего, ч", "Содержание"],
               [[t["title"], _num(sum(t["hours"].values())), t["summary"] or EMPTY] for t in m["topics"]])
        a = m["assessment"]
        doc.add_paragraph(f"Оценочные средства: тестовых вопросов {a['questions']}; задания: "
                          + ("; ".join(t["title"] for t in a["tasks"]) or "нет") + ".")
        _pending(doc, "[Краткое содержание тем составлено агентом: проверьте его перед утверждением.]")
        for e in m["errors"]:
            _pending(doc, f"[{e}]")


def _literature(doc, lit: Optional[Dict[str, Any]]) -> bool:
    """Литература с пометками проверки. Всегда возвращает False: наличие изданий и содержание страниц подтверждает методист."""
    web, books = (lit or {}).get("web") or [], (lit or {}).get("books") or []
    if not web and not books:
        _pending(doc, "[Источники не подобраны агентом. Любой добавленный источник требует проверки существования.]")
        return False
    if web:
        doc.add_paragraph().add_run("Интернет-ресурсы и документация").bold = True
        _table(doc, ["Источник", "Ссылка", "Статус"], [[w["title"], w["url"], w["note"]] for w in web])
    if books:
        doc.add_paragraph().add_run("Книги").bold = True
        for b in books:
            doc.add_paragraph(", ".join(x for x in (b["author"], b["title"], b.get("year", ""), b.get("publisher", "")) if x)
                              + ". " + UNCONFIRMED, style="List Number")
    _pending(doc, "[Литературу предложил агент. Ссылки проверены только на открытие страницы, книги не подтверждены: проверьте каждый источник.]")
    return False


def _status_text(item: Dict[str, Any]) -> str:
    if item["status"] == CONFIRMED:
        when = f", сверено {item['checkedAt']}" if item.get("checkedAt") else ""
        return item.get("note") or f"подтверждён{when}"
    return UNCONFIRMED


def _basis(doc, items: List[Dict[str, Any]]) -> None:
    if all(i["status"] == CONFIRMED for i in items):
        doc.add_paragraph("Акты и профессиональные стандарты сверены с первоисточниками, даты сверки указаны в таблице. "
                          "Действие каждого документа на дату утверждения программы проверьте ещё раз.")
    else:
        doc.add_paragraph("Часть актов и профессиональных стандартов агент подтвердить не смог: они помечены «не подтверждён». "
                          "Укажите действующие акты и проверьте их по первоисточнику.")
    rows = []
    for i in items:
        title = i["title"]
        if i.get("functions"):
            title += "\nТрудовые функции: " + "; ".join(f"{f['code']} «{f['title']}»" if f["title"] else f["code"] for f in i["functions"])
            title += "\nКомпетенции: " + ", ".join(i["competencies"])
        rows.append([title, i.get("source") or (EMPTY if i.get("requisitesBlank") else ""), _status_text(i)])
    _table(doc, ["Документ", "Источник / реквизиты", "Статус"], rows)


def _section_body(doc, key, sk: Skeleton, req: Request, template: str, kit: Optional[Dict[str, Any]] = None,
                  lectures: Optional[List[Dict[str, Any]]] = None, references: Optional[List[Dict[str, Any]]] = None) -> bool:
    """Возвращает True, если раздел заполнен."""
    if key == "goal":
        doc.add_paragraph(sk.goal)
    elif key == "audience":
        doc.add_paragraph(f"Категория обучающихся: {req.audience or 'не указана'}.")
        if req.entry_level:
            doc.add_paragraph(f"Входной уровень: {req.entry_level}.")
    elif key == "form":
        doc.add_paragraph(req.form or "не указана")
    elif key == "volume":
        doc.add_paragraph(f"Объём программы: {_num(req.volume or 0)} ч, включая итоговую аттестацию.")
    elif key == "outcomes" and sk.competencies:
        _competency_table(doc, sk, template, req)
    elif key == "outcomes":
        for kind, title in KIND_TITLES.items():
            items = [o for o in sk.outcomes if o.kind == kind]
            if items:
                doc.add_paragraph(title).runs[0].bold = True
                for o in items:
                    doc.add_paragraph(f"{o.id}. {o.text}", style="List Bullet")
    elif key == "plan":
        _table(doc, ["Раздел", "Всего, ч", "Лекции", "Практики", "Лаборат.", "СРС", "Форма контроля"], _plan_rows(sk, False))
    elif key == "thematic":
        _table(doc, ["Модуль / тема", "Всего, ч", "Лекции", "Практики", "Лаборат.", "СРС", "Форма контроля"], _plan_rows(sk, True))
    elif key == "attestation":
        doc.add_paragraph(f"Форма итоговой аттестации: {sk.attestation.form}; {_num(sk.attestation.hours)} ч.")
        if not kit:
            _pending(doc, "[Критерии оценивания и оценочные материалы не сформированы агентом]")
            return True
        doc.add_paragraph("Каждый результат обучения проверяется тестовыми вопросами и заданиями семинаров (приложение).")
        if sk.competencies:
            _map_table(doc, sk, kit, lectures, req.profstandard_candidates)
        else:
            _coverage_table(doc, sk, kit)
        att = kit.get("attestation")
        if att:
            doc.add_paragraph().add_run("Критерии итоговой аттестации").bold = True
            _table(doc, ["Критерий", "Баллы", "Результаты"], [[c["text"], str(c["points"]), ", ".join(c["outcomeIds"])] for c in att["criteria"]]
                   + [["Итого", str(sum(c["points"] for c in att["criteria"])), ""]])
            _pending(doc, "[Порог зачёта не задан агентом: его устанавливает методист.]")
        else:
            _pending(doc, "[Критерии итоговой аттестации не сформированы: составьте их сами.]")
        final = kit.get("finalTest")
        if final:
            doc.add_paragraph(f"Итоговый тест: {final['size']} вопросов из {final['requested']} запрошенных (приложение).")
        if kit.get("uncovered"):
            _pending(doc, "[Результаты с недостаточным числом оценочных средств: " + ", ".join(kit["uncovered"]) + "]")
        return True
    elif key == "basis":
        _basis(doc, normative_items(template, sk, req, references))
    elif key == "document":
        doc.add_paragraph(get_template(template)["documentNote"])
    elif key == "staff":
        _table(doc, ["ФИО преподавателя", "Должность", "Раздел программы"], [[EMPTY, EMPTY, EMPTY]])
        return True
    elif key == "calendar":
        _table(doc, ["№", "Модуль / тема", "Часы", "Нарастающим итогом", "Неделя, даты"],
               [[str(i), f"{r['module']}: {r['topic']}", _num(r["hours"]), _num(r["cumulative"]), ""] for i, r in enumerate(calendar_rows(sk), 1)])
        _pending(doc, "[Последовательность построена по каркасу. Недели и даты занятий задаёт методист.]")
        return True
    elif key == "methods":
        _work_programs(doc, (kit or {}).get("workprograms"))
        return _lecture_plans(doc, sk, lectures)
    elif key == "literature":
        return _literature(doc, (kit or {}).get("literature"))
    return True


STATUS_TEXT = {"ok": "пройден", "todo": "не выполнен", "warn": "есть замечания", "error": "ошибка"}


def _report_appendix(doc, report: Dict[str, Any]) -> None:
    doc.add_heading("Приложение. Отчёт автопроверки", level=2)
    s = report["summary"]
    doc.add_paragraph(f"Пунктов проверки: {s['total']}. Пройдено: {s['ok']}. С замечаниями: {s['warn'] + s['todo']}. С ошибками: {s['error']}.")
    _table(doc, ["Пункт", "Статус", "Пояснение"],
           [[f"{i['number']}. {i['title']}", STATUS_TEXT.get(i["status"], i["status"]), i["message"]] for i in report["checklist"]])
    doc.add_paragraph().add_run("Уровни доверия").bold = True
    for text in LABELS.values():
        doc.add_paragraph(text, style="List Bullet")
    doc.add_paragraph("Часы, минуты, баллы и покрытие результатов считает программа. Формулировки, вопросы и задания предлагает ИИ-агент, "
                      "проверяют их правила программы; ключи вопросов окончательно подтверждает методист.")
    doc.add_paragraph().add_run("Что подтвердить методисту").bold = True
    for c in report["toConfirm"]:
        doc.add_paragraph(c["text"], style="List Bullet")


def build_docx(sk: Skeleton, req: Request, kit: Optional[Dict[str, Any]] = None,
               lectures: Optional[List[Dict[str, Any]]] = None, report: Optional[Dict[str, Any]] = None,
               references: Optional[List[Dict[str, Any]]] = None, metrics: Optional[Dict[str, Any]] = None) -> bytes:
    template = req.template or "dpp_pk"
    sections = template_sections(template)
    doc = Document()
    doc.styles["Normal"].font.name = "Times New Roman"
    doc.styles["Normal"].font.size = Pt(12)

    kind = get_template(template)["documentKind"]
    for line, bold in ((kind, False), (f"«{req.topic}»", True)):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(line)
        r.bold = bold
    if get_template(template)["approvalBlock"]:
        doc.add_paragraph("УТВЕРЖДЕНО")
        doc.add_paragraph(f"Приказ № {EMPTY} от {EMPTY}")
        doc.add_paragraph(f"Руководитель: {EMPTY}  подпись: {EMPTY}")
    p = doc.add_paragraph("Черновик, подготовленный агентом. Требует утверждения методистом.")
    p.runs[0].italic = True
    if get_template(template).get("normativePlacement") == "preamble":
        items = normative_items(template, sk, req, references)
        doc.add_paragraph("Программа разработана в соответствии с: " + "; ".join(i["title"] for i in items) + ".")
        if any(i["status"] != CONFIRMED for i in items):
            _pending(doc, "[Часть актов не подтверждена агентом: проверьте их по первоисточнику.]")

    missing: List[str] = []
    for num, title, key in sections:
        doc.add_heading(f"{num}. {title}", level=2)
        done = _section_body(doc, key, sk, req, template, kit, lectures, references) if key else False
        if not done:
            if key != "literature":
                _pending(doc)
            missing.append(f"{num} {title}")

    if kit:
        _appendix(doc, sk, kit)
        _final_test(doc, kit)

    doc.add_heading("Сведения о черновике", level=2)
    if metrics and metrics["generation"]["calls"]:
        g = metrics["generation"]
        doc.add_paragraph(f"Черновик создан агентом за {max(1, round(g['seconds'] / 60))} мин, стоимость генерации {g['rub']:.2f} ₽ "
                          f"({g['tokensIn'] + g['tokensOut']} токенов, модели GigaChat в Cloud.ru).")
    unmet = [r for r in requirement_status(req, kit, lectures_coverage(sk, lectures)) if r["status"] in ("not_done", "todo", "partial", "manual")]
    if unmet:
        doc.add_paragraph("Пожелания запроса, требующие вашего внимания:")
        for r in unmet:
            doc.add_paragraph(f"{r['text']}: {r['note']}", style="List Bullet")
    if missing:
        doc.add_paragraph("Разделы, требующие заполнения:")
        for m in missing:
            doc.add_paragraph(m, style="List Bullet")

    if report:
        _report_appendix(doc, report)

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_from_run(run: Dict[str, Any], kit: Optional[Dict[str, Any]] = None, lectures: Optional[List[Dict[str, Any]]] = None,
                   reference_texts: Optional[List[str]] = None, project: Optional[Dict[str, Any]] = None,
                   usage: Optional[Dict[str, Any]] = None) -> bytes:
    report = build_report(run, kit, lectures, reference_texts)
    metrics = build_metrics(project, report, kit, usage)
    return build_docx(Skeleton.from_dict(run["skeleton"]), Request.from_dict(run["request"]), kit, lectures, report, run.get("references"), metrics)
