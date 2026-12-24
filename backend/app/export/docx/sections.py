"""Разделы документа: по одной функции на ключ раздела шаблона. Функция пишет раздел и возвращает True, если он заполнен."""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

from app.normative import CONFIRMED, normative_items
from app.pipeline.extras import calendar_plan, calendar_rows
from app.pipeline.lectures import lectures_coverage
from app.templates.registry import get_template
from app.templates.sections import template_sections

from .context import DocContext
from .tables import (EMPTY, UNCONFIRMED, competency_table, coverage_table, map_table, num, pending, plan_rows,
                     table)

KIND_TITLES = {"knowledge": "Знания", "ability": "Умения", "skill": "Навыки"}
# Как в учебном плане образца программы (ДПП, 248 ч)
PLAN_HEADER = ["Раздел", "Трудоёмкость, всего (час.)", "ЛК", "ПР", "ЛБ", "СРС (час.)", "Форма контроля"]


def write_goal(ctx: DocContext) -> bool:
    ctx.doc.add_paragraph(ctx.sk.goal)
    return True


def write_audience(ctx: DocContext) -> bool:
    ctx.doc.add_paragraph(f"Категория обучающихся: {ctx.req.audience or 'не указана'}.")
    if ctx.req.entry_level:
        ctx.doc.add_paragraph(f"Входной уровень: {ctx.req.entry_level}.")
    return True


def write_form(ctx: DocContext) -> bool:
    ctx.doc.add_paragraph(ctx.req.form or "не указана")
    return True


def write_volume(ctx: DocContext) -> bool:
    ctx.doc.add_paragraph(f"Объём программы: {num(ctx.req.volume or 0)} ч, включая итоговую аттестацию.")
    return True


def _has_section(ctx: DocContext, key: str) -> bool:
    return any(k == key for _, _, k in template_sections(ctx.template))


def write_outcomes(ctx: DocContext) -> bool:
    if ctx.sk.competencies and not _has_section(ctx, "competencies"):
        competency_table(ctx.doc, ctx.sk, ctx.template, ctx.req)
        return True
    for kind, title in KIND_TITLES.items():
        items = [o for o in ctx.sk.outcomes if o.kind == kind]
        if items:
            ctx.doc.add_paragraph(title).runs[0].bold = True
            for o in items:
                ctx.doc.add_paragraph(f"{o.id}. {o.text}", style="List Bullet")
    return True


def write_competencies(ctx: DocContext) -> bool:
    if not ctx.sk.competencies:
        return False
    competency_table(ctx.doc, ctx.sk, ctx.template, ctx.req)
    return True


def write_annotation(ctx: DocContext) -> bool:
    text = ((ctx.kit or {}).get("context") or {}).get("annotation")
    if not text:
        return False
    for part in [p.strip() for p in text.split("\n") if p.strip()]:
        ctx.doc.add_paragraph(part)
    pending(ctx.doc, "[Текст составлен агентом: проверьте его перед утверждением.]")
    return True


def _software(ctx: DocContext) -> List[Dict[str, str]]:
    return ((ctx.kit or {}).get("context") or {}).get("software") or []


def write_equipment(ctx: DocContext) -> bool:
    form = (ctx.req.form or "").lower()
    face = bool(re.search(r"(?<!за)очн", form))
    distance = "дистанц" in form or "заочн" in form
    if not face and not distance:
        face = distance = True
    if face:
        ctx.doc.add_paragraph("Учебная аудитория с компьютером для каждого слушателя, проектор или интерактивная панель, доступ в интернет.")
    if distance:
        ctx.doc.add_paragraph("Для дистанционной части: система дистанционного обучения и сервис видеосвязи, "
                              "компьютер слушателя с доступом в интернет.")
    software = _software(ctx)
    if software:
        ctx.doc.add_paragraph().add_run("Программное обеспечение").bold = True
        table(ctx.doc, ["Программное обеспечение", "Назначение"], [[s["name"], s["purpose"]] for s in software])
        pending(ctx.doc, "[Перечень предложен агентом: проверьте доступность и лицензии.]")
    else:
        ctx.doc.add_paragraph("Перечень программного обеспечения уточняет методист.")
    return True


def write_organization(ctx: DocContext) -> bool:
    sk, req, doc = ctx.sk, ctx.req, ctx.doc
    parts = [sum(getattr(t.hours, k) for m in sk.modules for t in m.topics) for k in ("lec", "pr", "lab", "srs")]
    lec, pr, lab, srs = parts
    total = sum(parts) + sk.attestation.hours
    doc.add_paragraph(f"Форма обучения: {req.form or 'не указана'}.")
    share = f" Доля практических и лабораторных занятий: {round((pr + lab) / total * 100)}%." if total else ""
    doc.add_paragraph(f"Объём программы {num(total)} ч: лекции {num(lec)} ч, практические занятия {num(pr)} ч, лабораторные {num(lab)} ч, "
                      f"самостоятельная работа {num(srs)} ч, итоговая аттестация {num(sk.attestation.hours)} ч.{share}")
    plan = calendar_plan(sk, req)
    if plan["mode"] == "sessions":
        doc.add_paragraph(f"Расписание: {len(plan['sessions'])} занятий по {num(req.session_hours)} ч, {req.sessions_per_week} раз в неделю, "
                          f"{len(plan['weeks'])} недель.")
    doc.add_paragraph(f"Итоговая аттестация: {sk.attestation.form}, {num(sk.attestation.hours)} ч.")
    if "дистанц" in (req.form or "").lower():
        doc.add_paragraph("Обучение с применением дистанционных технологий.")
    return True


def write_resources(ctx: DocContext) -> bool:
    kit, doc = ctx.kit, ctx.doc
    if not kit:
        pending(doc, "[Учебно-методические материалы ещё не созданы агентом.]")
        return False
    items: List[str] = []
    programs = (kit.get("workprograms") or {}).get("modules") or []
    if programs:
        items.append(f"Рабочие программы модулей: {len(programs)}.")
    modules = {m.id: n for n, m in enumerate(ctx.sk.modules, 1)}
    slides = sorted(modules[r["moduleId"]] for r in ctx.lectures or [] if r.get("lectures") and r.get("moduleId") in modules)
    if slides:
        items.append("Планы лекций и слайды: модули " + ", ".join(str(n) for n in slides) + ".")
    questions = sum(len(m.get("questions", [])) for m in kit.get("modules", []))
    if questions:
        items.append(f"Тестовые вопросы с ключами: {questions}; выгрузка в форматах GIFT, Moodle XML и CSV.")
    tasks = sum(len(m.get("tasks", [])) for m in kit.get("modules", []))
    if tasks:
        items.append(f"Практические задания с критериями оценивания: {tasks}.")
    if kit.get("finalTest"):
        items.append(f"Итоговый тест: {kit['finalTest']['size']} вопросов.")
    for item in items:
        doc.add_paragraph(item, style="List Bullet")
    software = _software(ctx)
    if software:
        doc.add_paragraph().add_run("Программное обеспечение").bold = True
        table(doc, ["Программное обеспечение", "Назначение"], [[s["name"], s["purpose"]] for s in software])
    doc.add_paragraph("Литература и интернет-ресурсы: раздел 3.3.")
    return bool(items)


def write_plan(ctx: DocContext) -> bool:
    table(ctx.doc, PLAN_HEADER, plan_rows(ctx.sk, False))
    return True


def write_thematic(ctx: DocContext) -> bool:
    table(ctx.doc, ["Модуль / тема"] + PLAN_HEADER[1:], plan_rows(ctx.sk, True))
    return True


def _attestation_criteria(ctx: DocContext, kit: Dict[str, Any]) -> None:
    att = kit.get("attestation")
    if not att:
        pending(ctx.doc, "[Критерии итоговой аттестации не сформированы: составьте их сами.]")
        return
    ctx.doc.add_paragraph().add_run("Критерии итоговой аттестации").bold = True
    table(ctx.doc, ["Критерий", "Баллы", "Результаты"], [[c["text"], str(c["points"]), ", ".join(c["outcomeIds"])] for c in att["criteria"]]
          + [["Итого", str(sum(c["points"] for c in att["criteria"])), ""]])
    pending(ctx.doc, "[Порог зачёта не задан агентом: его устанавливает методист.]")


def write_attestation(ctx: DocContext) -> bool:
    doc, kit = ctx.doc, ctx.kit
    doc.add_paragraph(f"Форма итоговой аттестации: {ctx.sk.attestation.form}; {num(ctx.sk.attestation.hours)} ч.")
    if not kit:
        pending(doc, "[Критерии оценивания и оценочные материалы не сформированы агентом]")
        return True
    doc.add_paragraph("Каждый результат обучения проверяется тестовыми вопросами и заданиями семинаров (приложение).")
    if ctx.sk.competencies:
        map_table(doc, ctx.sk, kit, ctx.lectures, ctx.req.profstandard_candidates)
    else:
        coverage_table(doc, ctx.sk, kit)
    _attestation_criteria(ctx, kit)
    final = kit.get("finalTest")
    if final:
        doc.add_paragraph(f"Итоговый тест: {final['size']} вопросов из {final['requested']} запрошенных (приложение).")
    if kit.get("uncovered"):
        pending(doc, "[Результаты с недостаточным числом оценочных средств: " + ", ".join(kit["uncovered"]) + "]")
    return True


def _status_text(item: Dict[str, Any]) -> str:
    if item["status"] == CONFIRMED:
        when = f", сверено {item['checkedAt']}" if item.get("checkedAt") else ""
        return item.get("note") or f"подтверждён{when}"
    return UNCONFIRMED


def basis_rows(items: List[Dict[str, Any]]) -> List[List[str]]:
    rows = []
    for i in items:
        title = i["title"]
        if i.get("functions"):
            title += "\nТрудовые функции: " + "; ".join(f"{f['code']} «{f['title']}»" if f["title"] else f["code"] for f in i["functions"])
            title += "\nКомпетенции: " + ", ".join(i["competencies"])
        rows.append([title, i.get("source") or (EMPTY if i.get("requisitesBlank") else ""), _status_text(i)])
    return rows


def write_basis(ctx: DocContext) -> bool:
    items = normative_items(ctx.template, ctx.sk, ctx.req, ctx.references)
    if all(i["status"] == CONFIRMED for i in items):
        ctx.doc.add_paragraph("Акты и профессиональные стандарты сверены с первоисточниками, даты сверки указаны в таблице. "
                              "Действие каждого документа на дату утверждения программы проверьте ещё раз.")
    else:
        ctx.doc.add_paragraph("Часть актов и профессиональных стандартов агент подтвердить не смог: они помечены «не подтверждён». "
                              "Укажите действующие акты и проверьте их по первоисточнику.")
    table(ctx.doc, ["Документ", "Источник / реквизиты", "Статус"], basis_rows(items))
    return True


def write_document(ctx: DocContext) -> bool:
    ctx.doc.add_paragraph(get_template(ctx.template)["documentNote"])
    return True


def write_staff(ctx: DocContext) -> bool:
    table(ctx.doc, ["ФИО преподавателя", "Должность", "Раздел программы"], [[EMPTY, EMPTY, EMPTY]])
    return True


def write_calendar(ctx: DocContext) -> bool:
    plan = calendar_plan(ctx.sk, ctx.req)
    if plan["mode"] == "sequence":
        table(ctx.doc, ["№", "Модуль / тема", "Часы", "Нарастающим итогом", "Неделя, даты"],
              [[str(i), f"{r['module']}: {r['topic']}", num(r["hours"]), num(r["cumulative"]), ""] for i, r in enumerate(calendar_rows(ctx.sk), 1)])
        pending(ctx.doc, "[Последовательность построена по каркасу. Недели и даты занятий задаёт методист.]")
        return True

    def hours(c):
        return num(c["hours"]) + (f" (+ СРС {num(c['srs'])})" if c["srs"] else "")

    if plan["mode"] == "sessions":
        rows = [[str(s["week"]), str(s["n"]), "; ".join(s["topics"]), hours(s)] for s in plan["sessions"]]
    else:
        rows = [[str(w["week"]), "", "; ".join(w["topics"]), hours(w)] for w in plan["weeks"]]
    table(ctx.doc, ["Неделя", "Занятие", "Темы", "Часы"], rows)
    if plan["note"]:
        pending(ctx.doc, f"[{plan['note']}]")
    pending(ctx.doc, "[График построен по числам из запроса. Даты занятий задаёт методист.]")
    return True


def _work_program(doc, n: int, m: Dict[str, Any]) -> None:
    h = m["hours"]
    doc.add_paragraph().add_run(f"Рабочая программа модуля {n}. {m['title']}").bold = True
    if m["goal"]:
        doc.add_paragraph(f"Цель модуля. {m['goal']}")
    for o in m["outcomes"]:
        doc.add_paragraph(f"{o['id']}. {o['text']}", style="List Bullet")
    doc.add_paragraph(f"Объём модуля: {num(h['total'])} ч (лекции {num(h['lec'])}, практики {num(h['pr'])}, "
                      f"лабораторные {num(h['lab'])}, самостоятельная работа {num(h['srs'])}).")
    table(doc, ["Тема", "Всего, ч", "Содержание"], [[t["title"], num(sum(t["hours"].values())), t["summary"] or EMPTY] for t in m["topics"]])
    a = m["assessment"]
    doc.add_paragraph(f"Оценочные средства: тестовых вопросов {a['questions']}; задания: " + ("; ".join(t["title"] for t in a["tasks"]) or "нет") + ".")
    pending(doc, "[Краткое содержание тем составлено агентом: проверьте его перед утверждением.]")
    for e in m["errors"]:
        pending(doc, f"[{e}]")


def _lecture_plans(ctx: DocContext) -> bool:
    """План лекций каждого модуля: таблица «Этап, мин, содержание» на тему. True, если планы есть для всех модулей с лекциями."""
    doc, sk = ctx.doc, ctx.sk
    by_module = {r["moduleId"]: r for r in ctx.lectures or [] if r.get("lectures")}
    if not by_module:
        return False
    for n, m in enumerate(sk.modules, 1):
        r = by_module.get(m.id)
        if not r:
            continue
        doc.add_paragraph().add_run(f"План лекций модуля {n}. {m.title}").bold = True
        for lec in r["lectures"]:
            doc.add_paragraph(f"{lec['title']} ({lec['minutes']} мин)")
            table(doc, ["Этап", "Мин", "Содержание"], [[p["stage"], str(p["minutes"]), p["content"]] for p in lec["plan"]])
    cover = lectures_coverage(sk, ctx.lectures)
    if cover["missing"]:
        pending(doc, "[Планы лекций не созданы для модулей: " + ", ".join(cover["missing"]) + "]")
        return False
    pending(doc, "[Слайды лекций выгружаются отдельным файлом .pptx. Содержание составлено агентом, проверьте его перед занятием.]")
    return True


def write_methods(ctx: DocContext) -> bool:
    for n, m in enumerate(((ctx.kit or {}).get("workprograms") or {}).get("modules", []), 1):
        _work_program(ctx.doc, n, m)
    return _lecture_plans(ctx)


def write_literature(ctx: DocContext) -> bool:
    """Литература с пометками проверки. Всегда возвращает False: наличие изданий и содержание страниц подтверждает методист."""
    doc, lit = ctx.doc, (ctx.kit or {}).get("literature")
    web, books = (lit or {}).get("web") or [], (lit or {}).get("books") or []
    if not web and not books:
        pending(doc, "[Источники не подобраны агентом. Любой добавленный источник требует проверки существования.]")
        return False
    if web:
        doc.add_paragraph().add_run("Интернет-ресурсы и документация").bold = True
        table(doc, ["Источник", "Ссылка", "Статус"], [[w["title"], w["url"], w["note"]] for w in web])
    if books:
        doc.add_paragraph().add_run("Книги").bold = True
        for b in books:
            doc.add_paragraph(", ".join(x for x in (b["author"], b["title"], b.get("year", ""), b.get("publisher", "")) if x)
                              + ". " + UNCONFIRMED, style="List Number")
    pending(doc, "[Литературу предложил агент. Ссылки проверены только на открытие страницы, книги не подтверждены: проверьте каждый источник.]")
    return False


SECTION_WRITERS: Dict[str, Callable[[DocContext], bool]] = {
    "goal": write_goal, "audience": write_audience, "form": write_form, "volume": write_volume,
    "outcomes": write_outcomes, "plan": write_plan, "thematic": write_thematic, "attestation": write_attestation,
    "basis": write_basis, "document": write_document, "staff": write_staff, "calendar": write_calendar,
    "methods": write_methods, "literature": write_literature, "annotation": write_annotation,
    "competencies": write_competencies, "equipment": write_equipment, "organization": write_organization,
    "resources": write_resources,
}


GROUP_TITLES = {"1": "Общая характеристика программы", "2": "Содержание программы",
                "3": "Организационно-педагогические условия реализации программы"}


def write_sections(ctx: DocContext) -> List[str]:
    """Пишет разделы шаблона по порядку. Возвращает названия разделов, которые методисту нужно заполнить."""
    missing: List[str] = []
    current = ""
    for number, title, key in template_sections(ctx.template):
        group = str(number).split(".")[0]
        if group != current and group in GROUP_TITLES:
            heading = ctx.doc.add_heading(f"{group}. {GROUP_TITLES[group]}", level=1)
            # титульный лист остаётся отдельной страницей
            heading.paragraph_format.page_break_before = not current
            current = group
        ctx.doc.add_heading(f"{number}. {title}", level=2)
        done = SECTION_WRITERS[key](ctx) if key else False
        if not done:
            if key != "literature":
                pending(ctx.doc)
            missing.append(f"{number} {title}")
    return missing
