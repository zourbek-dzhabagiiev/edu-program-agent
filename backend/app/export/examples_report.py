"""Сводка по прогону открытых запросов: из ответов POST /run строит читаемый Markdown и отдельные JSON."""
from __future__ import annotations

import json
from typing import Any, Dict, List

KIND = {"knowledge": "знание", "ability": "умение", "skill": "навык"}
TEMPLATE = {"dpp_pk": "Повышение квалификации", "dop": "Общеразвивающая"}


def _n(x: Any) -> str:
    if x is None:
        return "—"
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def _summary_row(req: Dict[str, Any], res: Dict[str, Any]) -> str:
    if "error" in res or not res.get("checks"):
        return f"| {req['id']} | {req['title']} | сбой: {res.get('error') or res.get('message') or 'нет каркаса'} | | | | | | | |"
    t = res["checks"]["totals"]
    cov = res["checks"]["coverage"]
    r = res["request"]
    status = "сошёлся" if res["ok"] else "с ошибками"
    if res["notes"]:
        status += ", часы подправил код"
    return (
        f"| {req['id']} | {req['title']} | {TEMPLATE.get(r['template'], '—')} | {_n(t['sum'])} из {_n(t['requested'])} | "
        f"{_n(t['practice'])} | {cov['covered']}/{cov['total']} | {res['attempts']} | {res['seconds']:g} | "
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


def build_report(requests: List[Dict[str, Any]], results: Dict[str, Dict[str, Any]], limitations: str) -> str:
    out = [
        "# Примеры результатов на открытых запросах",
        "",
        "Каждый из пяти открытых запросов организаторов прогнан через `POST /run` на ВМ командой. "
        "Тексты запросов лежат в `requests.json`, полные ответы сервиса в `results/*.json`, сводка ниже. Формулировки запросов пересказаны своими словами, а результаты получены на исходных формулировках. "
        "Часы в таблицах посчитал код, не модель. Здесь показаны только автоматические проверки (часы, покрытие результатов). "
        "Проверку по полному эталонному чек-листу организаторов мы не заявляем: что агент пока не умеет, написано в конце.",
        "",
        "| № | Запрос | Шаблон | Часы (сумма из запрошенных) | Практика, ч | Покрытие результатов | Попыток модели | Время, с | Стоимость, ₽ | Итог |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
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
        elif "error" in res:
            out += ["", f"Сбой прогона: {res['error']}"]
    out += ["", "## Что агент пока не делает", "", limitations.strip(), ""]
    return "\n".join(out)


def split_results(results: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    return {rid: json.dumps(data, ensure_ascii=False, indent=2) for rid, data in results.items()}
