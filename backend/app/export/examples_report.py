"""Сводка по прогону открытых запросов: из ответов POST /run строит читаемый Markdown и отдельные JSON."""
from __future__ import annotations

import json
from typing import Any, Dict, List

from app.templates.registry import all_templates

KIND = {"knowledge": "знание", "ability": "умение", "skill": "навык"}
TEMPLATE = {t["id"]: t["title"] for t in all_templates()}


def _n(x: Any) -> str:
    if x is None:
        return "—"
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


STATUS = {"ok": "выполнено", "todo": "не сделано", "warn": "проверьте", "error": "ошибка"}
REQ_STATUS = {"done": "сделано", "partial": "частично", "todo": "не сделано", "not_done": "не сделано", "manual": "вручную"}


def _kit_counts(res: Dict[str, Any]) -> tuple:
    """(вопросов, заданий, слайдов) или None, если комплекта в ответе нет."""
    kit = res.get("assessment")
    if not kit or kit.get("modules") is None:
        return None, None, None
    q = sum(len(m.get("questions", [])) for m in kit["modules"])
    t = sum(len(m.get("tasks", [])) for m in kit["modules"])
    lec = res.get("lectures") or {}
    slides = sum(len(l.get("slides", [])) for l in lec.get("lectures", [])) if lec.get("lectures") else None
    return q, t, slides


def _summary_row(req: Dict[str, Any], res: Dict[str, Any]) -> str:
    if "error" in res or not res.get("checks"):
        return f"| {req['id']} | {req['title']} | сбой: {res.get('error') or res.get('message') or 'нет каркаса'} | | | | | | | | | | | |"
    t = res["checks"]["totals"]
    cov = res["checks"]["coverage"]
    r = res["request"]
    status = "сошёлся" if res["ok"] else "с ошибками"
    if res["notes"]:
        status += ", часы подправил код"
    q, tasks, slides = _kit_counts(res)
    quality = (res.get("metrics") or {}).get("quality") or {}
    checks = f"{quality['checksOk']} из {quality['checksTotal']}" if quality.get("checksTotal") else "—"
    return (
        f"| {req['id']} | {req['title']} | {TEMPLATE.get(r['template'], '—')} | {_n(t['sum'])} из {_n(t['requested'])} | "
        f"{_n(t['practice'])} | {cov['covered']}/{cov['total']} | {len(res['skeleton'].get('competencies') or [])} | {_n(q)} | {_n(tasks)} | {_n(slides)} | {checks} | {res['attempts']} | {res['seconds']:g} | "
        f"{res['usage']['cost_rub']:.2f} | {status} |"
    )


def _skeleton_md(res: Dict[str, Any]) -> List[str]:
    sk = res["skeleton"]
    lines = ["", f"**Цель.** {sk['goal']}", "", "**Результаты обучения**", ""]
    lines += [f"- {o['id']} ({KIND.get(o['kind'], o['kind'])}): {o['text']}" for o in sk["outcomes"]]
    lines += ["", "| Модуль / тема | Лек | Пр | Лаб | СРС | Всего | Результаты |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for m in sk["modules"]:
        lines.append(f"| **{m['title']}** | | | | | **{_n(m['plannedHours'])}** | |")
        for t in m["topics"]:
            h = t["hours"]
            total = h["lec"] + h["pr"] + h["lab"] + h["srs"]
            lines.append(
                f"| {t['title']} | {_n(h['lec'])} | {_n(h['pr'])} | {_n(h['lab'])} | {_n(h['srs'])} | {_n(total)} | {', '.join(t['outcomeIds'])} |"
            )
    a = sk["attestation"]
    lines.append(f"| **Аттестация: {a['form']}** | | | | | **{_n(a['hours'])}** | |")
    return lines


def _selfcheck_md(rid: str, res: Dict[str, Any]) -> List[str]:
    rep = res.get("report")
    if not rep:
        return []
    out = ["", "### Отчёт самопроверки по чек-листу кейса", "", "| № | Пункт | Статус | Комментарий |", "| --- | --- | --- | --- |"]
    for i in rep["checklist"]:
        out.append(f"| {i['number']} | {i['title']} | {STATUS.get(i['status'], i['status'])} | {i['message'].replace('|', '/')} |")
    if rep.get("requirements"):
        out += ["", "**Пожелания из запроса:**", ""]
        out += [f"- {r.get('text', '')}: {REQ_STATUS.get(r.get('status'), r.get('status'))}. {r.get('note', '')}" for r in rep["requirements"]]
    if rep.get("toConfirm"):
        out += ["", "**Что должен подтвердить методист:**", ""]
        out += [f"- {c.get('title') or c.get('message') or c}" if isinstance(c, dict) else f"- {c}" for c in rep["toConfirm"]]
    if res.get("files"):
        out += ["", "**Файлы выгрузки** (`files/" + rid + "/`): " + ", ".join(f"`{k}`" for k, v in res["files"].items() if isinstance(v, int))]
        bad = [f"{k}: {v}" for k, v in res["files"].items() if not isinstance(v, int)]
        if bad:
            out.append("Не получены: " + "; ".join(bad))
    return out


def _sample_error_md(res: Dict[str, Any]) -> List[str]:
    t = (res.get("checks") or {}).get("totals")
    if not t:
        return []
    ok = abs(t["sum"] - t["requested"]) < 1e-9
    return ["", "**Ошибка образца (запрос 5).** " + (
        f"Итог {_n(t['sum'])} из {_n(t['requested'])} ч посчитан кодом по темам, а не взят из образца. " if ok else
        f"Итог {_n(t['sum'])} не равен запрошенным {_n(t['requested'])} ч. ")
        + "Образец с расхождением в этом прогоне не прикладывался, поэтому перенос ошибки проверен только тем, что сумма сходится по всем уровням."]


def build_report(requests: List[Dict[str, Any]], results: Dict[str, Dict[str, Any]], limitations: str) -> str:
    out = [
        "# Примеры результатов на открытых запросах",
        "",
        "Каждый из пяти открытых запросов организаторов прогнан через `POST /run` на ВМ командой. "
        "Тексты запросов лежат в `requests.json`, полные ответы сервиса в `results/*.json`, сводка ниже. Формулировки запросов пересказаны своими словами, а результаты получены на исходных формулировках. "
        "Часы в таблицах посчитал код, не модель. Здесь показаны только автоматические проверки (часы, покрытие результатов). "
        "Проверку по полному эталонному чек-листу организаторов мы не заявляем: что агент пока не умеет, написано в конце.",
        "",
        "| № | Запрос | Шаблон | Часы (сумма из запрошенных) | Практика, ч | Покрытие результатов | Компетенций | Вопросов | Заданий | Слайдов | Проверок пройдено | Попыток модели | Время, с | Стоимость, ₽ | Итог |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    out += [_summary_row(r, results.get(r["id"], {"error": "не прогнан"})) for r in requests]
    for r in requests:
        res = results.get(r["id"], {})
        out += ["", f"## {r['id']}. {r['title']}", "", f"> {r['text']}"]
        if r.get("answers"):
            out += ["", "Ответы методиста на уточняющие вопросы: " + "; ".join(f"{k}: {v}" for k, v in r["answers"].items())]
        if res.get("assumptions"):
            out += ["", "**Агент не нашёл этого в запросе и принял по умолчанию (методист должен проверить):**", ""]
            out += [f"- {a['question']} → «{a['value']}»" for a in res["assumptions"]]
        if res.get("notes"):
            out += [""] + [f"**Пометка:** {n}" for n in res["notes"]]
        warns = [i["message"] for i in (res.get("checks") or {}).get("issues", []) if i["severity"] == "warn"]
        if warns:
            out += ["", "**Предупреждения проверки (не блокируют, методист решает):**"] + [f"- {w}" for w in warns]
        if res.get("errors"):
            out += ["", "**Ошибки проверки:**"] + [f"- {e}" for e in res["errors"]]
        if res.get("skeleton"):
            out += _skeleton_md(res)
            if r["id"] == "05":
                out += _sample_error_md(res)
            out += _selfcheck_md(r["id"], res)
        elif "error" in res:
            out += ["", f"Сбой прогона: {res['error']}"]
    out += ["", "## Что агент пока не делает", "", limitations.strip(), ""]
    return "\n".join(out)


def split_results(results: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    return {rid: json.dumps(data, ensure_ascii=False, indent=2) for rid, data in results.items()}
