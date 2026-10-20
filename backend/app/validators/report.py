"""Отчёт самопроверки: всё считает код по сохранённому каркасу и оценочным материалам, модель не участвует.
Структура повторяет шесть общих требований чек-листа (часы, разделы, результаты и оценочные средства,
источники, реквизиты, выгрузка)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.models import Request, Skeleton
from app.normative import CONFIRMED, normative_items
from app.pipeline.extras import calendar_plan, requirement_status
from app.pipeline.lectures import lecture_topics, lectures_coverage
from app.templates.registry import default_template_id, get_template
from app.templates.sections import section_status

from .competency_map import build_competency_map
from .lectures import check_lectures
from .language import check_language
from .originality import check_originality, collect_items
from .requisites import check_requisites, find_unverified_mentions
from .skeleton import check_for_request

STATUS_ORDER = {"ok": 0, "todo": 1, "warn": 2, "error": 3}


def _item(number: int, title: str, status: str, message: str, details: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"number": number, "title": title, "status": status, "message": message, "details": details or {}}


def _lectures_item(sk: Skeleton, lectures: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    cover = lectures_coverage(sk, lectures)
    modules = []
    for r in lectures or []:
        if not r.get("lectures"):
            continue
        specs = lecture_topics(sk, r["moduleId"])
        errors = check_lectures({"lectures": r["lectures"]}, specs) if specs else ["В каркасе у модуля нет лекционных часов"]
        modules.append({"moduleId": r["moduleId"], "topics": len(r["lectures"]),
                        "slides": sum(len(l["slides"]) for l in r["lectures"]), "errors": errors})
    details = {"ready": cover["ready"], "missing": cover["missing"], "modules": modules}
    if not cover["ready"] and not cover["missing"]:
        return _item(7, "Планы лекций и слайды", "ok", "В каркасе нет тем с лекционными часами, планы лекций не нужны.", details)
    if not cover["ready"]:
        return _item(7, "Планы лекций и слайды", "todo", "Планы лекций и слайды ещё не созданы.", details)
    if any(m["errors"] for m in modules):
        return _item(7, "Планы лекций и слайды", "warn",
                     "В планах лекций есть замечания проверки: минуты, число слайдов или раскрытие результатов. Подробности в данных проекта.", details)
    if cover["missing"]:
        return _item(7, "Планы лекций и слайды", "warn",
                     f"Готовы модули: {', '.join(cover['ready'])}. Не созданы: {', '.join(cover['missing'])}. Минуты сходятся, результаты тем раскрыты.", details)
    return _item(7, "Планы лекций и слайды", "ok", "Минуты лекций сходятся с часами каркаса, каждый результат темы раскрыт на слайдах.", details)


def _references_item(meta: List[Dict[str, Any]]) -> Dict[str, Any]:
    chars = sum(m.get("chars", 0) for m in meta)
    warnings = [f"{m['name']}: {w}" for m in meta for w in m.get("warnings", [])]
    mismatches = [x for m in meta for x in m.get("mismatches", [])]
    details = {"files": [{"name": m["name"], "kind": m.get("kind", ""), "chars": m.get("chars", 0), "pages": m.get("pages")} for m in meta],
               "warnings": warnings, "mismatches": mismatches, "notTransferred": bool(mismatches)}
    base = f"Прочитано файлов: {len(meta)}, знаков: {chars}."
    if mismatches:
        return _item(8, "Материалы методиста", "warn",
                     base + " В файлах найдены расхождения часов, в каркас они не перенесены: часы посчитаны заново. " + " ".join(mismatches), details)
    if warnings:
        return _item(8, "Материалы методиста", "warn", base + " " + " ".join(warnings), details)
    return _item(8, "Материалы методиста", "ok", base + " Часы из файлов в каркас не переносились: их считает программа.", details)


def _originality_item(sk: Skeleton, kit: Optional[Dict[str, Any]], lectures: Optional[List[Dict[str, Any]]],
                      reference_prints: List[List[str]]) -> Dict[str, Any]:
    res = check_originality(collect_items(sk, kit, lectures), reference_prints)
    flagged = [{"id": r["id"], "share": r["share"], "status": r["status"], "fragments": r["fragments"]}
               for r in res["items"] if r["status"] != "ok"]
    details = {"checked": res["checked"], "errors": res["errors"], "warnings": res["warnings"], "flagged": flagged,
               "fragments": res["fragments"], "total": len(res["items"])}
    return _item(9, "Нет дословного копирования материалов методиста", res["status"], res["message"], details)


def _summary(checklist: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {s: sum(1 for i in checklist if i["status"] == s) for s in ("ok", "todo", "warn", "error")}
    return {"total": len(checklist), **counts}


def _to_confirm(kit: Optional[Dict[str, Any]], refs: List[Dict[str, Any]], has_literature: bool = False,
                mentions: Optional[List[Dict[str, str]]] = None) -> List[Dict[str, Any]]:
    """Что методист должен подтвердить сам: сомнения в ключах, акты и профстандарты, реквизиты, литература."""
    out: List[Dict[str, Any]] = []
    if kit:
        doubts = [q["id"] for m in kit.get("modules", []) for q in m.get("questions", []) if q.get("review")]
        removed = [q for m in kit.get("modules", []) for q in m.get("quarantined", [])]
        quarantined = [q["id"] for q in removed if q.get("excludedBy") != "methodist"]
        excluded = [q["id"] for q in removed if q.get("excludedBy") == "methodist"]
        unreviewed = [m["moduleId"] for m in kit.get("modules", []) if m.get("questions") and not m.get("reviewed", False)]
        if doubts:
            out.append({"kind": "keys", "text": f"Проверьте ключи вопросов с сомнением: {len(doubts)}.", "items": doubts})
        if quarantined:
            out.append({"kind": "quarantined", "text": f"Вопросы, исключённые из комплекта из-за сомнения в ключе: {len(quarantined)}. "
                        "Верните их, только проверив сами.", "items": quarantined})
        if excluded:
            out.append({"kind": "excluded", "text": f"Вы исключили вопросов: {len(excluded)}. Проверьте, что результаты по-прежнему проверяются двумя средствами.",
                        "items": excluded})
        if unreviewed:
            out.append({"kind": "unreviewed", "text": "Ключи модулей без второй проверки подтвердите сами: " + ", ".join(unreviewed) + ".",
                        "items": unreviewed})
        if kit.get("attestation"):
            out.append({"kind": "threshold", "text": "Задайте порог зачёта: агент его не придумывает.", "items": []})
    pending = [r for r in refs if r["status"] != CONFIRMED]
    if pending:
        out.append({"kind": "sources", "text": f"Проверьте по первоисточнику акты и профстандарты, помеченные «не подтверждён»: {len(pending)}.",
                    "items": [r["title"] for r in pending]})
    if mentions:
        out.append({"kind": "mentions", "text": f"Проверьте упоминания актов, стандартов и ссылок в тексте комплекта: {len(mentions)}.",
                    "items": sorted({m["id"] for m in mentions})})
    chosen = [r for r in refs if r.get("kind") == "profstandard" and r.get("origin") == "registry"]
    if chosen:
        out.append({"kind": "profstandard", "text": "Проверьте, что выбранный профстандарт подходит программе и действует на дату утверждения.",
                    "items": [r["title"] for r in chosen]})
    out.append({"kind": "requisites", "text": "Впишите реквизиты приказа, ФИО преподавателей и подписи: агент их не заполняет.", "items": []})
    out.append({"kind": "literature", "items": [],
                "text": ("Проверьте литературу: ссылки проверены только на открытие страницы, книги не подтверждены." if has_literature
                         else "Добавьте литературу и проверьте, что каждый источник существует.")})
    return out


def build_report(run: Dict[str, Any], kit: Optional[Dict[str, Any]], lectures: Optional[List[Dict[str, Any]]] = None,
                 reference_prints: Optional[List[List[str]]] = None) -> Dict[str, Any]:
    sk = Skeleton.from_dict(run["skeleton"])
    req = Request.from_dict(run["request"])
    template = req.template or default_template_id()

    checks = check_for_request(sk, req)
    errors = [i for i in checks.issues if i.severity == "error"]
    warns = [i for i in checks.issues if i.severity == "warn"]
    hours_item = _item(
        1, "Часы сходятся на всех уровнях",
        "error" if errors else ("warn" if warns else "ok"),
        (f"Ошибок часов: {len(errors)}." if errors else f"Сумма {checks.sum:g} ч из запрошенных {checks.requested:g} ч, аттестация включена."),
        {"sum": checks.sum, "requested": checks.requested, "contact": checks.contact, "practice": checks.practice,
         "modules": checks.modules, "issues": [i.to_dict() for i in checks.issues]},
    )

    cover = lectures_coverage(sk, lectures)
    lectures_state = "none" if not cover["ready"] else ("partial" if cover["missing"] else "full")
    literature = (kit or {}).get("literature") or {}
    has_lit = bool(literature.get("web") or literature.get("books"))
    refs = normative_items(template, sk, req, run.get("references"))
    sections = section_status(template, bool(kit and kit.get("attestation")), lectures_state,
                              bool((kit or {}).get("workprograms")), has_lit, basis_ok=all(r["status"] == CONFIRMED for r in refs),
                              calendar_built=calendar_plan(sk, req)["mode"] != "sequence",
                              has_annotation=bool(((kit or {}).get("context") or {}).get("annotation")),
                              has_competencies=bool(sk.competencies), has_kit=kit is not None)
    filled = [s for s in sections if s["status"] == "filled"]
    missing = [s for s in sections if s["status"] in ("empty", "partial", "unconfirmed")]
    sections_item = _item(
        2, "Обязательные разделы шаблона заполнены",
        "ok" if not missing else "warn",
        f"Заполнено {len(filled)} из {len(sections)} разделов; остальные в документе помечены для методиста.",
        {"template": template, "sections": sections},
    )

    topics_per_outcome = {o.id: [t.id for m in sk.modules for t in m.topics if o.id in t.outcome_ids] for o in sk.outcomes}
    no_topic = [o for o, ts in topics_per_outcome.items() if not ts]
    topics_no_outcome = [t.id for m in sk.modules for t in m.topics if not t.outcome_ids]
    details: Dict[str, Any] = {"topicsPerOutcome": topics_per_outcome, "outcomesWithoutTopic": no_topic,
                               "topicsWithoutOutcome": topics_no_outcome}
    if no_topic:
        status, message = "error", "Результаты без темы: " + ", ".join(no_topic) + "."
        if kit is not None:
            details.update({"assessmentPerOutcome": kit.get("coverage", {}), "uncoveredByAssessment": kit.get("uncovered", [])})
    elif kit is None:
        status, message = "todo", "Оценочные материалы ещё не созданы: проверка «минимум два средства на результат» не выполнена."
    else:
        summary = kit.get("summary") or {}
        details.update({"assessmentPerOutcome": kit.get("coverage", {}), "uncoveredByAssessment": kit.get("uncovered", []),
                        "summary": summary, "budgetExceeded": kit.get("budgetExceeded", False),
                        "extras": {"workprograms": len((kit.get("workprograms") or {}).get("modules") or []), "literature": has_lit,
                                   "errors": kit.get("extrasErrors", [])}})
        if no_topic or kit.get("uncovered") or summary.get("modulesWithErrors"):
            status = "error"
            message = "Есть результаты без темы или с менее чем двумя оценочными средствами, либо модули с ошибками."
        elif summary.get("keyDoubts") or summary.get("quarantined") or summary.get("unreviewedModules"):
            status = "warn"
            message = (f"Покрытие полное, но сомнений в ключах: {summary.get('keyDoubts', 0)}, "
                       f"вопросов выведено из комплекта: {summary.get('quarantined', 0)}, "
                       f"модулей без второго прохода: {len(summary.get('unreviewedModules', []))}. Ключи подтверждает методист.")
        else:
            status, message = "ok", "Каждый результат раскрыт темой и проверяется минимум двумя средствами. Ключи подтверждает методист."
        review_failed = [m["moduleId"] for m in kit.get("modules", []) if m.get("reviewError")]
        if review_failed:
            details["reviewFailedModules"] = review_failed
            message += " Вторая проверка ключей не выполнена в модулях: " + ", ".join(review_failed) + "."
    cmap = build_competency_map(sk, kit, lectures, req.profstandard_candidates)
    details["competencyMap"] = cmap
    message = f"Компетенций: {cmap['summary']['competencies']}, результатов: {cmap['summary']['outcomes']}. " + message
    outcomes_item = _item(3, "Результаты обучения раскрыты и проверяются минимум двумя средствами", status, message, details)

    web = literature.get("web") or []
    books = literature.get("books") or []
    items = list(refs)
    items += [{"title": f"{w['title']} ({w['url']})", "status": w["status"], "note": w.get("note", ""), "kind": "web"} for w in web]
    items += [{"title": ", ".join(x for x in (b["author"], b["title"], b.get("year", ""), b.get("publisher", "")) if x),
               "status": "unconfirmed", "note": b.get("note", ""), "kind": "book"} for b in books]
    text_items = collect_items(sk, kit, lectures, include_code=False)
    mentions = find_unverified_mentions(text_items, [w["url"] for w in web if w["status"] == "confirmed"])
    confirmed = sum(1 for i in items if i["status"] == "confirmed")
    acts = refs
    acts_ok = sum(1 for r in acts if r["status"] == CONFIRMED)
    links_ok = sum(1 for w in web if w["status"] == "confirmed")
    parts = []
    if acts:
        parts.append(f"Акты и профстандарты: {len(acts)}, подтверждено по первоисточнику или справочнику: {acts_ok}"
                     + ("; остальное помечено «не подтверждён»." if acts_ok < len(acts) else "."))
    if has_lit:
        parts.append(f"Ссылок на документацию: {len(web)}, открываются при проверке: {links_ok}. Книг: {len(books)}, все «не подтверждён»: проверьте наличие изданий.")
    else:
        parts.append("Агент не подбирает литературу: раздел литературы пуст и помечен для методиста.")
    if mentions:
        parts.append(f"В тексте комплекта упомянуты акты, стандарты или ссылки, которых нет в подтверждённом списке: {len(mentions)}. "
                     "Проверьте или уберите.")
    message = " ".join(parts)
    sources_ok = has_lit and len(items) == confirmed and not mentions
    sources_item = _item(4, "Источники, акты и профстандарты существуют, неподтверждённое помечено", "ok" if sources_ok else "warn", message,
                         {"confirmed": confirmed, "unconfirmed": len(items) - confirmed, "items": items, "mentions": mentions})

    people = check_requisites(text_items)
    if people["status"] == "ok":
        requisites_item = _item(5, "Реквизиты, ФИО и подписи пустые", "ok",
                                f"Проверено {people['checked']} элементов: ФИО и подписи не найдены. "
                                "Реквизиты приказа, ФИО преподавателей и подписи в документе оставлены пустыми.", people)
    else:
        sample = "; ".join(f"{f['fragment']} ({f['id']})" for f in people["found"][:3])
        requisites_item = _item(5, "Реквизиты, ФИО и подписи пустые", "warn",
                                f"Похоже на ФИО или подпись: {sample}. Проверьте, не попали ли в текст реальные люди.", people)
    language = check_language(text_items)

    formats = ["docx", "json"] + (["gift", "moodle-xml", "csv"] if kit is not None else []) + (["pptx"] if cover["ready"] else [])
    if language["flagged"]:
        names = ", ".join(f["id"] for f in language["flagged"][:3])
        export_item = _item(6, "Выгрузка в .docx и JSON, всё на русском", "warn",
                            f"Не на русском: {len(language['flagged'])} элементов ({names}). Доступные форматы: " + ", ".join(formats) + ".",
                            {"formats": formats, "notDone": [] if cover["ready"] else ["pptx"], "language": language})
    else:
        export_item = _item(6, "Выгрузка в .docx и JSON, всё на русском", "ok",
                            "Доступные форматы: " + ", ".join(formats) + f". Тексты на русском: проверено {language['checked']} элементов.",
                            {"formats": formats, "notDone": [] if cover["ready"] else ["pptx"], "language": language})

    checklist = [hours_item, sections_item, outcomes_item, sources_item, requisites_item, export_item, _lectures_item(sk, lectures)]
    if run.get("references"):
        checklist.append(_references_item(run["references"]))
        checklist.append(_originality_item(sk, kit, lectures, reference_prints or []))
    worst = max(checklist, key=lambda i: STATUS_ORDER[i["status"]])["status"]
    return {
        "verdict": worst,
        "summary": _summary(checklist),
        "toConfirm": _to_confirm(kit, refs, has_lit, mentions),
        "checklist": checklist,
        "requirements": requirement_status(req, kit, cover, sk),
        "assumptions": run.get("assumptions", []),
        "knownIssues": list(run.get("errors") or []) + list(run.get("notes") or []),
        "generation": {"attempts": run.get("attempts"), "usage": run.get("usage")},
    }
