"""Проверки планов лекций и слайдов модуля. Тексты ошибок возвращаются модели при повторной попытке."""
from __future__ import annotations

from typing import Any, Dict, List

SLIDE_KINDS = ("title", "content", "code", "summary", "question")
MAX_TITLE, MAX_BULLETS, MAX_BULLET, MAX_CODE_LINES, MAX_CODE_WIDTH = 80, 6, 180, 15, 90


def check_lectures(data: Dict[str, Any], specs: List[Dict[str, Any]]) -> List[str]:
    """specs: темы модуля из lecture_topics (topicId, minutes, slides, outcomeIds)."""
    errors: List[str] = []
    lectures = data["lectures"]
    ids = [l.get("topicId") for l in lectures]
    for s in specs:
        if s["topicId"] not in ids:
            errors.append(f"Нет лекции для темы {s['topicId']}")
    known = {s["topicId"] for s in specs}
    for i in set(ids):
        if i not in known:
            errors.append(f"Лекция для неизвестной темы {i}: нужны только темы из задания")
        elif ids.count(i) > 1:
            errors.append(f"Тема {i} описана несколько раз")
    by_topic = {l.get("topicId"): l for l in lectures}
    for s in specs:
        l = by_topic.get(s["topicId"])
        if l is not None:
            errors += _check_one(l, s)
    return errors


def _check_one(l: Dict[str, Any], s: Dict[str, Any]) -> List[str]:
    tid = s["topicId"]
    errors: List[str] = []

    plan = l.get("plan")
    if not isinstance(plan, list) or not 3 <= len(plan) <= 6:
        errors.append(f"Тема {tid}: в плане должно быть от 3 до 6 этапов")
    else:
        for n, p in enumerate(plan, 1):
            if not isinstance(p, dict) or not str(p.get("stage") or "").strip():
                errors.append(f"Тема {tid}, этап {n}: пустое название этапа")
        try:
            total = sum(int(p.get("share") or 0) for p in plan)
        except (TypeError, ValueError):
            total = -1
            errors.append(f"Тема {tid}: доли этапов share должны быть целыми числами")
        if total >= 0 and not 99 <= total <= 101:
            errors.append(f"Тема {tid}: доли этапов дают {total}%, нужно 100")
        if all("minutes" in p for p in plan) and sum(p["minutes"] for p in plan) != s["minutes"]:
            errors.append(f"Тема {tid}: минуты этапов дают {sum(p['minutes'] for p in plan)}, нужно {s['minutes']}")

    slides = l.get("slides")
    if not isinstance(slides, list):
        return errors + [f"Тема {tid}: слайды должны быть списком"]
    if abs(len(slides) - s["slides"]) > 1:
        errors.append(f"Тема {tid}: слайдов {len(slides)}, нужно {s['slides']}")
    shown = set()
    for n, sl in enumerate(slides, 1):
        where = f"Тема {tid}, слайд {n}"
        if not isinstance(sl, dict):
            errors.append(f"{where}: слайд должен быть объектом")
            continue
        if sl.get("kind") not in SLIDE_KINDS:
            errors.append(f"{where}: kind должен быть одним из {', '.join(SLIDE_KINDS)}")
        title = str(sl.get("title") or "").strip()
        if not title:
            errors.append(f"{where}: пустой заголовок")
        elif len(title) > MAX_TITLE:
            errors.append(f"{where}: заголовок длиннее {MAX_TITLE} символов")
        bullets = sl.get("bullets") or []
        if not isinstance(bullets, list) or len(bullets) > MAX_BULLETS:
            errors.append(f"{where}: не больше {MAX_BULLETS} пунктов")
        elif any(len(str(b)) > MAX_BULLET for b in bullets):
            errors.append(f"{where}: пункт длиннее {MAX_BULLET} символов")
        code = str(sl.get("code") or "")
        if code.strip() and sl.get("kind") != "code":
            errors.append(f"{where}: код допустим только на слайде kind=code")
        if sl.get("kind") == "code" and not code.strip():
            errors.append(f"{where}: у слайда kind=code пустое поле code")
        if len(code.splitlines()) > MAX_CODE_LINES:
            errors.append(f"{where}: в коде больше {MAX_CODE_LINES} строк")
        if any(len(line) > MAX_CODE_WIDTH for line in code.splitlines()):
            errors.append(f"{where}: строка кода длиннее {MAX_CODE_WIDTH} символов, разбейте её")
        oids = sl.get("outcomeIds") or []
        if not isinstance(oids, list) or any(o not in s["outcomeIds"] for o in oids):
            errors.append(f"{where}: outcomeIds должен быть списком из {', '.join(s['outcomeIds']) or 'пустого набора'}")
        else:
            shown.update(oids)
    for o in s["outcomeIds"]:
        if o not in shown:
            errors.append(f"Тема {tid}: результат {o} не раскрыт ни одним слайдом")
    return errors
