"""Проверки оценочных материалов модуля: структура вопросов и заданий, привязка к результатам, покрытие.
Число оценочных средств на результат считает код."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List

from app.config import get_settings
from app.textsafe import clean_text, too_long

DIFFICULTIES = ("basic", "medium", "advanced")
JUNK_OPTIONS = {"answer", "ответ", "option", "вариант", "правильный ответ", "верный ответ", "все перечисленное",
                "все вышеперечисленное", "все из перечисленного", "ничего из перечисленного", "ни один из перечисленных"}
JUNK_PATTERN = re.compile(r"^(вариант|option|ответ)\s*[a-dа-г1-4]?$")


ONE_LINE_CODE = re.compile(r";[ \t]*(if|for|while|else|elif|def|print|return)\b|:[ \t]*print\([^)\n]*\)[ \t]*;?[ \t]*else\b")
NUMBERED_OPTION = re.compile(r"^\s*\d+\s*[.)]\s")


def well_formed_question(q: Any, valid: set) -> bool:
    """Вопрос пригоден для сборки: есть все поля, 4 разных варианта, ключ в диапазоне, результат из модуля."""
    if not isinstance(q, dict):
        return False
    opts = q.get("options")
    ans = q.get("answer")
    return bool(
        (q.get("text") or "").strip()
        and isinstance(opts, list) and len(opts) == 4 and all(str(o).strip() for o in opts)
        and len({str(o).strip() for o in opts}) == 4
        and isinstance(ans, int) and not isinstance(ans, bool) and 0 <= ans < 4
        and q.get("outcomeId") in valid and q.get("difficulty") in DIFFICULTIES
    )


MAX_QUESTION_TEXT, MAX_OPTION = 1000, 300
MAX_TASK_TITLE, MAX_TASK_DESCRIPTION, MAX_MATERIALS, MAX_CRITERION = 300, 4000, 2000, 500


def _clean_in_place(obj: Any) -> None:
    """Строки правки очищаются на месте: вызывающий код дальше берёт уже чистые значения."""
    items = obj.items() if isinstance(obj, dict) else enumerate(obj) if isinstance(obj, list) else ()
    for key, value in list(items):
        if isinstance(value, str):
            obj[key] = clean_text(value)
        else:
            _clean_in_place(value)


def question_edit_errors(q: Any, valid: set) -> List[str]:
    """Проверка вопроса, который методист правит вручную; тексты для интерфейса."""
    if not isinstance(q, dict):
        return ["Нет данных вопроса"]
    _clean_in_place(q)
    errors: List[str] = []
    if not str(q.get("text") or "").strip():
        errors.append("Напишите условие вопроса")
    elif too_long(q["text"], MAX_QUESTION_TEXT, "Условие вопроса"):
        errors.append(too_long(q["text"], MAX_QUESTION_TEXT, "Условие вопроса"))
    opts = q.get("options")
    if not isinstance(opts, list) or len(opts) != 4 or not all(isinstance(o, str) and o.strip() for o in opts):
        errors.append("Нужно ровно четыре непустых варианта ответа")
    elif len({o.strip() for o in opts}) != 4:
        errors.append("Варианты ответа не должны повторяться")
    elif any(len(o) > MAX_OPTION for o in opts):
        errors.append(too_long(max(opts, key=len), MAX_OPTION, "Вариант ответа"))
    ans = q.get("answer")
    if not isinstance(ans, int) or isinstance(ans, bool) or not 0 <= ans < 4:
        errors.append("Отметьте верный вариант")
    if q.get("outcomeId") not in valid:
        errors.append("Выберите результат обучения из результатов модуля")
    if q.get("difficulty") not in DIFFICULTIES:
        errors.append("Выберите сложность: базовый, средний или повышенный")
    return errors


def task_edit_errors(t: Any, valid: set) -> List[str]:
    """Проверка задания, которое методист правит вручную."""
    if not isinstance(t, dict):
        return ["Нет данных задания"]
    _clean_in_place(t)
    errors: List[str] = []
    if not str(t.get("title") or "").strip():
        errors.append("Напишите название задания")
    elif too_long(t["title"], MAX_TASK_TITLE, "Название задания"):
        errors.append(too_long(t["title"], MAX_TASK_TITLE, "Название задания"))
    if not str(t.get("description") or "").strip():
        errors.append("Напишите условие задания")
    elif too_long(t["description"], MAX_TASK_DESCRIPTION, "Условие задания"):
        errors.append(too_long(t["description"], MAX_TASK_DESCRIPTION, "Условие задания"))
    if isinstance(t.get("materials"), str) and too_long(t["materials"], MAX_MATERIALS, "Материалы задания"):
        errors.append(too_long(t["materials"], MAX_MATERIALS, "Материалы задания"))
    crit = t.get("criteria")
    if not isinstance(crit, list) or not 3 <= len(crit) <= 5:
        errors.append("Нужно от трёх до пяти критериев")
    else:
        for c in crit:
            if not isinstance(c, dict) or not str(c.get("text") or "").strip():
                errors.append("Каждый критерий должен быть заполнен")
                break
        if any(isinstance(c, dict) and len(str(c.get("text") or "")) > MAX_CRITERION for c in crit):
            errors.append(f"Критерий длиннее {MAX_CRITERION} знаков: сократите текст")
        for c in crit:
            w = c.get("weight") if isinstance(c, dict) else None
            if not isinstance(w, int) or isinstance(w, bool) or not 1 <= w <= 5:
                errors.append("Вес критерия: целое число от 1 до 5")
                break
    oids = t.get("outcomeIds")
    if not isinstance(oids, list) or not oids or any(o not in valid for o in oids):
        errors.append("Выберите хотя бы один результат обучения из результатов модуля")
    return errors


WORD = re.compile(r"[\w']+", re.UNICODE)


def _tokens(text: str) -> set:
    return {w for w in WORD.findall(text.lower())}


CODE_LIKE = re.compile(r"[\d\-+*/=<>\[\]{}%_#\\|&^~@$]")
CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)


def _same_meaning(a: str, b: str) -> bool:
    """Варианты совпадают, если после снятия регистра, знаков и пояснений в скобках остаётся одно и то же.
    В вариантах с цифрами и знаками операций («1» и «-1», «1-2-3» и «1 2 3») знаки значимы: сравнивается только текст без учёта регистра и пробелов.
    В вариантах без кириллицы («Aa» и «aa», «True» и «true») это значения кода: значим и регистр."""
    def norm(x: str) -> str:
        latin = not CYRILLIC.search(x)
        if CODE_LIKE.search(x):
            return "".join(x.split()) if latin else "".join(x.lower().split())
        if latin:
            return " ".join(x.strip().rstrip(".").split())
        x = re.sub(r"\s*\([^)]*\)", "", x.lower()).strip()
        return " ".join(re.sub(r"[^\w]+", " ", x).split()) or x
    return bool(norm(a)) and norm(a) == norm(b)


def _junk(option: str) -> bool:
    o = " ".join(option.lower().strip(" .").split())
    return o in JUNK_OPTIONS or bool(JUNK_PATTERN.match(o))


def check_module_assessment(data: Dict[str, Any], outcome_ids: List[str], needs_task: bool, max_tasks: int = 3) -> List[str]:
    errors: List[str] = []
    valid = set(outcome_ids)
    questions = data.get("questions") or []
    tasks = data.get("tasks") or []
    seen_texts = set()
    count: Counter = Counter()

    for i, q in enumerate(questions, 1):
        where = f"Вопрос {i}"
        text = (q.get("text") or "").strip()
        opts = [str(o).strip() for o in (q.get("options") or [])]
        if not text:
            errors.append(f"{where}: пустая формулировка")
        elif text in seen_texts:
            errors.append(f"{where}: повторяет другой вопрос")
        seen_texts.add(text)
        if len(opts) != 4 or not all(opts) or len(set(opts)) != 4:
            errors.append(f"{where}: нужно ровно 4 непустых разных варианта")
        if ONE_LINE_CODE.search(text):
            errors.append(f"{where}: код в условии записан в одну строку через «;»: перепиши его в несколько строк с отступами")
        for x in range(len(opts)):
            for y in range(x + 1, len(opts)):
                if opts[x] and opts[y] and _same_meaning(opts[x], opts[y]):
                    errors.append(f"{where}: варианты «{opts[x]}» и «{opts[y]}» совпадают по смыслу")
        if any(NUMBERED_OPTION.match(o) for o in opts):
            errors.append(f"{where}: варианты не нумеруются, номер или букву добавит система")
        if any(_junk(o) for o in opts):
            errors.append(f"{where}: в вариантах служебное или шаблонное слово (answer, ответ, вариант, «все перечисленное»)")
        ans = q.get("answer")
        if not isinstance(ans, int) or isinstance(ans, bool) or not 0 <= ans < 4:
            errors.append(f"{where}: answer должен быть целым числом от 0 до 3")
        if q.get("outcomeId") not in valid:
            errors.append(f"{where}: outcomeId «{q.get('outcomeId')}» не из результатов модуля ({', '.join(outcome_ids)})")
        else:
            count[q["outcomeId"]] += 1
        if q.get("difficulty") not in DIFFICULTIES:
            errors.append(f"{where}: difficulty должен быть basic, medium или advanced")

    token_sets = [(_tokens(str(q.get("text") or "")), i) for i, q in enumerate(questions, 1)]
    for a in range(len(token_sets)):
        for b in range(a + 1, len(token_sets)):
            ta, tb = token_sets[a][0], token_sets[b][0]
            if len(ta) >= 5 and len(ta | tb) and len(ta & tb) / len(ta | tb) >= get_settings().similar_threshold:
                errors.append(f"Вопрос {b + 1} почти повторяет вопрос {a + 1}: замените его вопросом о другом")
    for i, t in enumerate(tasks, 1):
        where = f"Задание {i}"
        if not (t.get("title") or "").strip() or not (t.get("description") or "").strip():
            errors.append(f"{where}: нужны название и описание")
        crit = t.get("criteria") or []
        if not 3 <= len(crit) <= 5 or not all((c.get("text") or "").strip() for c in crit):
            errors.append(f"{where}: нужно 3–5 непустых критериев")
        oids = t.get("outcomeIds") or []
        if not oids or any(o not in valid for o in oids):
            errors.append(f"{where}: outcomeIds должен быть непустым списком из результатов модуля")
        for o in set(oids) & valid:
            count[o] += 1
    if needs_task and not tasks:
        errors.append("В модуле есть практика: нужно хотя бы одно задание семинара")
    if len(tasks) > max_tasks:
        errors.append(f"Заданий не больше {max_tasks} на этот модуль (по часам практики)")
    if len(questions) >= 4 and len({q.get("difficulty") for q in questions}) < 2:
        errors.append("Все вопросы одной сложности: нужны минимум два уровня (basic, medium, advanced)")
    for o in outcome_ids:
        if count[o] < get_settings().min_items_per_outcome:
            errors.append(f"Результат {o} проверяется {count[o]} средствами, нужно не меньше {get_settings().min_items_per_outcome} (вопросы и задания)")
    return errors


def outcome_coverage(kit: Dict[str, Any], outcome_ids: List[str]) -> Dict[str, int]:
    """Сколько оценочных средств (вопросов и заданий) проверяет каждый результат по всему комплекту."""
    count: Counter = Counter({o: 0 for o in outcome_ids})
    for m in kit.get("modules", []):
        for q in m.get("questions", []):
            count[q["outcomeId"]] += 1
        for t in m.get("tasks", []):
            for o in set(t.get("outcomeIds", [])):
                count[o] += 1
    return dict(count)


def missing_items(data: Dict[str, Any], outcome_ids: List[str]) -> Dict[str, int]:
    """Сколько оценочных средств не хватает каждому результату модуля до минимума."""
    count: Counter = Counter()
    for q in data.get("questions") or []:
        count[q.get("outcomeId")] += 1
    for t in data.get("tasks") or []:
        for o in set(t.get("outcomeIds") or []):
            count[o] += 1
    need = get_settings().min_items_per_outcome
    return {o: need - count[o] for o in outcome_ids if count[o] < need}
