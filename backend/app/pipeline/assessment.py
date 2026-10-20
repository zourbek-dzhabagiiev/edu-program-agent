"""Шаг «Оценочные материалы»: по каждому модулю вопросы с ключами и задания семинаров с критериями.
Модель пишет содержание, код проверяет структуру и покрытие, проставляет id, считает проценты критериев."""
from __future__ import annotations

import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.config import get_settings
from app.llm import PRO, REASONING, LLMClient, LLMError, StepStopped, StepTimeout, parse_json
from app.logs import log
from app.llm.errors import GatewayError, TruncatedResponse
from app.models import Module, Request, Skeleton
from app.provenance import stamp_kit
from app.skills.loader import load_skill
from app.validators.assessment import check_module_assessment, missing_items, outcome_coverage, well_formed_question

from .comment import comment_block
from .extras import build_final_test, final_test_size
from .retry import ValidatedResult, generate_validated
from .skeleton import apportion



_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(value: Any) -> str:
    """Убирает управляющие символы из текста модели: они ломают Moodle XML и .docx."""
    return _CTRL.sub("", str(value))


def max_tasks_for(m: Module) -> int:
    """Одно задание на каждые 2 ч практики модуля, от 1 до 3."""
    practice = sum(t.hours.pr + t.hours.lab for t in m.topics)
    return max(1, min(3, round(practice / 2)))


def _module_outcomes(m: Module, known: Optional[set] = None) -> List[str]:
    """Результаты тем модуля; id, которых нет в каркасе (допустимо при утверждении с ошибками), пропускаются."""
    seen: List[str] = []
    for t in m.topics:
        for o in t.outcome_ids:
            if o not in seen and (known is None or o in known):
                seen.append(o)
    return seen


def _brief(sk: Skeleton, m: Module, request: Request, outcome_ids: List[str], max_tasks: int, comment: str = "") -> str:
    texts = {o.id: o for o in sk.outcomes}
    lines = [
        f"Программа: {request.topic}",
        f"Слушатели: {request.audience or 'не указано'}; входной уровень: {request.entry_level or 'не указано'}",
        f"Модуль: {m.title}",
        "Темы модуля:",
    ]
    for t in m.topics:
        h = t.hours
        lines.append(f"- {t.id}. {t.title} (практика {h.pr + h.lab:g} ч)")
    lines.append(f"Заданий семинаров: не больше {max_tasks}")
    lines.append("Результаты обучения модуля:")
    for oid in outcome_ids:
        o = texts[oid]  # outcome_ids уже отфильтрованы по каркасу
        lines.append(f"- {o.id} ({o.kind}): {o.text}")
    return "\n".join(lines) + comment_block(comment)


def _task_ok(t: Any) -> bool:
    return bool(
        isinstance(t, dict) and str(t.get("title") or "").strip() and str(t.get("description") or "").strip()
        and isinstance(t.get("outcomeIds"), list) and t["outcomeIds"]
        and isinstance(t.get("criteria"), list) and t["criteria"]
        and all(isinstance(c, dict) and str(c.get("text") or "").strip() for c in t["criteria"])
    )


def _task_entry(task_id: str, t: Dict[str, Any], topic_ids: set, review: Optional[str] = None) -> Dict[str, Any]:
    weights = [max(1, int(c.get("weight") or 1)) for c in t["criteria"]]
    points = apportion(100, [float(w) for w in weights])
    return {"id": task_id, "title": _clean(t["title"]).strip(), "description": _clean(t["description"]).strip(),
            "topicIds": [x for x in t.get("topicIds", []) if x in topic_ids],
            **({"materials": " ".join(_clean(t["materials"]).split())} if str(t.get("materials") or "").strip() else {}),
            "outcomeIds": list(dict.fromkeys(t["outcomeIds"])),
            "criteria": [{"text": _clean(c["text"]).strip(), "weight": w, "points": p} for c, w, p in zip(t["criteria"], weights, points)],
            **({"review": review} if review else {})}


def build_task(client: LLMClient, sk: Skeleton, m: Module, request: Request, old: Dict[str, Any], comment: str,
               max_attempts: int = 2) -> Optional[Dict[str, Any]]:
    """Переделывает одно задание семинара: остальные части модуля не трогаются. None, если модель не справилась."""
    known = {o.id for o in sk.outcomes}
    outcome_ids = _module_outcomes(m, known)
    brief = _brief(sk, m, request, outcome_ids, 1)
    brief += ("\n\nПеределай одно задание. Прежняя версия:\n"
              f"{old['title']}. {old['description']}\nКритерии: " + "; ".join(c["text"] for c in old["criteria"])
              + f"\nРезультаты: {', '.join(old['outcomeIds'])}. Верни JSON: tasks с одним заданием, questions пустой список."
              + comment_block(comment))
    state = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += "\n\nПрошлый ответ:\n" + state["text"] + "\n\nИсправь ошибки и верни JSON целиком:\n- " + "\n- ".join(errors)
        reply = client.complete([{"role": "system", "content": load_skill("assessment").body}, {"role": "user", "content": user}],
                                step=f"task:{old['id']}", max_tokens=get_settings().max_tokens_task, temperature=0.3, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        tasks = data.get("tasks") if isinstance(data, dict) else None
        if not isinstance(tasks, list) or not tasks:
            raise ValueError("ожидался объект с одним заданием в tasks")
        return tasks[0]

    def validate(t: Dict[str, Any]) -> List[str]:
        if not _task_ok(t):
            return ["Задание неполное: нужны title, description, непустые outcomeIds и 3–5 критериев с text"]
        bad = [o for o in t["outcomeIds"] if o not in outcome_ids]
        return [f"Результаты вне модуля: {', '.join(bad)}"] if bad else []

    res = generate_validated(generate, parse, validate, max_attempts)
    if not res.ok or res.value is None:
        return None
    return _task_entry(old["id"], res.value, {t.id for t in m.topics})


def _finalize(m: Module, data: Dict[str, Any], flags: Dict[str, str], valid: set) -> Dict[str, Any]:
    questions = []
    for i, q in enumerate([q for q in data.get("questions", []) if well_formed_question(q, valid)], 1):
        opts = [_clean(o).strip() for o in q["options"]]
        right = opts[q["answer"]]
        random.Random(f"{m.id}-{i}").shuffle(opts)
        questions.append({"id": f"{m.id}-q{i}", "text": _clean(q["text"]).strip(), "options": opts,
                          "answer": opts.index(right), "outcomeId": q["outcomeId"], "difficulty": q["difficulty"],
                          **({"explanation": " ".join(_clean(q["solution"]).split())} if q.get("solution") else {}),
                          **({"review": flags[f"q{i}"]} if f"q{i}" in flags else {})})
    topic_ids = {t.id for t in m.topics}
    well_formed_tasks = [t for t in data.get("tasks", []) if _task_ok(t)]
    tasks = [_task_entry(f"{m.id}-z{i}", t, topic_ids, flags.get(f"z{i}")) for i, t in enumerate(well_formed_tasks, 1)]
    return {"moduleId": m.id, "questions": questions, "tasks": tasks}


def _quarantine(out: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Вопрос с сомнением в ключе выводится из комплекта, если у его результата остаётся минимум два других средства.
    Иначе остаётся с пометкой. Выведенные вопросы сохраняются для методиста."""
    removed: List[Dict[str, Any]] = []
    for q in [q for q in out["questions"] if q.get("review")]:
        others = sum(1 for x in out["questions"] if x is not q and x["outcomeId"] == q["outcomeId"])
        others += sum(1 for t in out["tasks"] if q["outcomeId"] in t["outcomeIds"])
        if others >= 2:
            out["questions"].remove(q)
            removed.append(q)
    return removed


class ReviewUnavailable(Exception):
    """Шлюз не ответил на вторую проверку ключей (в отличие от ответа, который не удалось разобрать)."""


def review_module(client: LLMClient, m: Module, data: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Второй проход: модель решает вопросы без ключей, код сверяет её ответ с ключом. Возвращает {метка: замечание}.
    data: уже перемешанные вопросы, буквы совпадают с тем, что увидит методист. Рецензент по умолчанию рассуждающая модель
    (LLM_REVIEW_MODEL=pro переключает на дешёвую Pro, но Pro плохо считает код). Окончательно ключи проверяет методист."""
    lines = [f"Модуль: {m.title}", "Темы: " + "; ".join(f"{t.id} {t.title}" for t in m.topics),
             f"Часы практики модуля: {sum(t.hours.pr + t.hours.lab for t in m.topics):g}", "", "Вопросы:"]
    for i, q in enumerate(data.get("questions", []), 1):
        opts = "\n".join(f"{'ABCD'[j]}) {o}" for j, o in enumerate(q["options"]))
        lines.append(f"q{i}. {q['text']}\n{opts}")
    lines.append("")
    lines.append("Задания:")
    for i, t in enumerate(data.get("tasks", []), 1):
        crit = "; ".join(c["text"] for c in t["criteria"])
        lines.append(f"z{i} [{', '.join(t['outcomeIds'])}] {t['title']}. {t['description']} Критерии: {crit}")
    reasoning = get_settings().review_uses_reasoning
    try:
        reply = client.complete([{"role": "system", "content": load_skill("review").body}, {"role": "user", "content": "\n".join(lines)}],
                                step=f"review:{m.id}", model=REASONING if reasoning else PRO,
                                max_tokens=get_settings().max_tokens_review_reasoning if reasoning else get_settings().max_tokens_review, temperature=0.0, json_mode=not reasoning)
    except StepStopped:
        raise
    except LLMError as e:
        log.warning("Вторая проверка ключей модуля %s не выполнена: %s", m.id, type(e).__name__)
        raise ReviewUnavailable() from e
    flags: Dict[str, str] = {}
    try:
        parsed = parse_json(reply.text)
        for x in parsed.get("answers", []):
            label, letter = str(x.get("id")).strip().lower(), str(x.get("letter", "")).strip().upper()
            idx = int(label[1:]) - 1 if label[:1] == "q" and label[1:].isdigit() else -1
            if not 0 <= idx < len(data.get("questions", [])):
                continue
            key = "ABCD"[data["questions"][idx]["answer"]]
            why = " ".join(str(x.get("solution", "")).split())
            if letter == "NONE":
                flags[label] = f"Рецензент не нашёл верного варианта (ключ {key}). Решение рецензента: {why}"
            elif letter == "SEVERAL":
                flags[label] = f"Рецензент считает верными несколько вариантов (ключ {key}). Решение рецензента: {why}"
            elif letter in tuple("ABCD") and letter != key:
                flags[label] = f"Рецензент решил иначе: ответ {letter}, ключ {key}. Решение рецензента: {why}"
        valid_tasks = {f"z{i}" for i in range(1, len(data.get("tasks", [])) + 1)}
        for x in parsed.get("problems", []):
            label = str(x.get("id") or "").strip().lower()
            if label in valid_tasks and x.get("problem"):
                flags.setdefault(label, str(x["problem"]))
    except (ValueError, AttributeError, KeyError, TypeError):
        return None
    return flags


def _top_up(client: LLMClient, m: Module, brief: str, outcome_ids: List[str], needs_task: bool, max_tasks: int,
            res: ValidatedResult) -> ValidatedResult:
    """Если не сошлось только покрытие результатов, просим модель дописать недостающие вопросы, а не переписывать всё."""
    data = res.value
    if not all(e.startswith("Результат ") for e in res.errors):
        return res
    need = missing_items(data, outcome_ids)
    if not need:
        return res
    ask = "; ".join(f"{o}: ещё {n} вопроса" if n > 1 else f"{o}: ещё 1 вопрос" for o, n in need.items())
    user = (brief + "\n\nВопросы и задания по остальным результатам уже готовы. Напиши ТОЛЬКО недостающие вопросы: " + ask
            + ". Верни JSON в том же формате, tasks пустой список.")
    try:
        reply = client.complete([{"role": "system", "content": load_skill("assessment").body}, {"role": "user", "content": user}],
                                step=f"assessment-topup:{m.id}", max_tokens=get_settings().max_tokens_topup, temperature=0.3, json_mode=True)
        extra = parse_json(reply.text)
        valid = set(outcome_ids)
        good = [q for q in (extra.get("questions") or []) if well_formed_question(q, valid)]
        merged = {"questions": list(data.get("questions") or []) + good, "tasks": data.get("tasks") or []}
        errors = check_module_assessment(merged, outcome_ids, needs_task, max_tasks)
    except StepStopped:
        raise
    except (LLMError, ValueError, AttributeError, TypeError) as e:
        log.warning("Дозапрос вопросов модуля %s не выполнен: %s", m.id, type(e).__name__)
        return res
    deficit_before = sum(missing_items(data, outcome_ids).values())
    deficit_after = sum(missing_items(merged, outcome_ids).values())
    if len(errors) >= len(res.errors) and deficit_after >= deficit_before:
        return res  # дозапрос не приблизил к цели; частичный прогресс (недобор стал меньше) принимается
    return ValidatedResult(merged, errors, res.attempts + 1, res.notes)


def _try_review(client: LLMClient, m: Module, data: Dict[str, Any]) -> Tuple[Optional[Dict[str, str]], bool]:
    """(замечания или None, шлюз_не_ответил)."""
    try:
        return review_module(client, m, data), False
    except ReviewUnavailable:
        return None, True


def build_module_assessment(client: LLMClient, sk: Skeleton, m: Module, request: Request, max_attempts: int = 3,
                            comment: str = "") -> Dict[str, Any]:
    known = {o.id for o in sk.outcomes}
    outcome_ids = _module_outcomes(m, known)
    if not outcome_ids:
        return {"moduleId": m.id, "questions": [], "tasks": [], "errors": ["У тем модуля нет результатов обучения, материалы не созданы"]}
    needs_task = any(t.hours.pr + t.hours.lab > 0 for t in m.topics)
    max_tasks = max_tasks_for(m)
    brief = _brief(sk, m, request, outcome_ids, max_tasks, comment)
    state = {"text": "", "seed": []}

    def generate(errors: List[str]) -> str:
        user = brief
        errors = errors or state["seed"]
        if errors:
            user += ("\n\nПрошлый ответ:\n" + state["text"]
                     + "\n\nПроверка нашла ошибки, исправь их и верни JSON целиком:\n- " + "\n- ".join(errors))
        reply = client.complete([{"role": "system", "content": load_skill("assessment").body}, {"role": "user", "content": user}],
                                step=f"assessment:{m.id}", max_tokens=get_settings().max_tokens_module, temperature=0.3, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        if not isinstance(data, dict):
            raise ValueError("ожидался JSON-объект")
        if isinstance(data.get("tasks"), list):
            data["tasks"] = data["tasks"][:max_tasks]
        return data

    def validate(data: Dict[str, Any]) -> List[str]:
        try:
            return check_module_assessment(data, outcome_ids, needs_task, max_tasks)
        except (AttributeError, TypeError) as e:
            return [f"неверная структура: {e!r}"]

    res = generate_validated(generate, parse, validate, 1)
    coverage_only = isinstance(res.value, dict) and res.errors and all(e.startswith("Результат ") for e in res.errors)
    if not res.ok and not coverage_only and max_attempts > 1:
        # структурные ошибки: модуль переписывается целиком с ошибками в подсказке
        state["seed"] = list(res.errors)
        first_attempts = res.attempts
        res = generate_validated(generate, parse, validate, max_attempts - 1)
        res.attempts += first_attempts
        state["seed"] = []
    if res.value is None:
        return {"moduleId": m.id, "questions": [], "tasks": [], "errors": res.errors}
    if not res.ok and isinstance(res.value, dict):
        # не хватает только покрытия: дописываем недостающие вопросы маленьким вызовом (до двух раз)
        for _ in range(2):
            res = _top_up(client, m, brief, outcome_ids, needs_task, max_tasks, res)
            if res.ok:
                break

    flags: Dict[str, str] = {}
    repaired = False
    reviewed = False
    review_error = False
    try:
        out = _finalize(m, res.value, {}, set(outcome_ids))
        if out["questions"]:
            # ключи проверяются и тогда, когда остались замечания по покрытию: они не отменяют второй проход
            first, down = _try_review(client, m, out)
            if first is None:
                time.sleep(RETRY_PAUSE_S)
                first, down = _try_review(client, m, out)
            reviewed = first is not None
            review_error = first is None and down
            flags = first or {}
            if res.ok and any(label.startswith("q") for label in flags):
                # дорогая перегенерация только при сомнении в ключе; замечания к заданиям остаются методисту
                state["seed"] = [f"{k}: {v}" for k, v in flags.items()]
                second = generate_validated(generate, parse, validate, 1)
                if second.ok:
                    out2 = _finalize(m, second.value, {}, set(outcome_ids))
                    again, _ = _try_review(client, m, out2)
                    if again is not None and len(again) <= len(flags):
                        res, out, flags, repaired = second, out2, again, True
                        res.attempts += 1
        for label, item in [(f"q{i}", q) for i, q in enumerate(out["questions"], 1)] + [(f"z{i}", t) for i, t in enumerate(out["tasks"], 1)]:
            if label in flags:
                item["review"] = flags[label]
        out["quarantined"] = _quarantine(out)
    except (KeyError, TypeError, ValueError, IndexError) as e:
        return {"moduleId": m.id, "questions": [], "tasks": [], "errors": res.errors + [f"неверная структура: {e!r}"]}
    out["errors"] = res.errors
    out["attempts"] = res.attempts
    out["repaired"] = repaired
    out["reviewed"] = reviewed
    if review_error:
        out["reviewError"] = "Вторая проверка ключей не выполнена: сервис генерации не ответил"
    out["flagged"] = len(flags)
    return out


def _quarantine_across_kit(modules: List[Dict[str, Any]]) -> None:
    """Вопрос с сомнением в ключе выводится и тогда, когда результат держат вопросы и задания других модулей."""
    count: Dict[str, int] = {}
    for m in modules:
        for q in m["questions"]:
            count[q["outcomeId"]] = count.get(q["outcomeId"], 0) + 1
        for t in m["tasks"]:
            for o in set(t["outcomeIds"]):
                count[o] = count.get(o, 0) + 1
    for m in modules:
        for q in [q for q in m["questions"] if q.get("review")]:
            if count.get(q["outcomeId"], 0) - 1 >= 2:
                m["questions"].remove(q)
                m.setdefault("quarantined", []).append(q)
                count[q["outcomeId"]] -= 1


_STOPPED_TEXT = "Не создан: исчерпан дневной бюджет, шаг остановлен"
_TIMEOUT_TEXT = "Не создан: шаг не уложился в отведённое время"


def _failed_module(m: Module, message: str) -> Dict[str, Any]:
    return {"moduleId": m.id, "questions": [], "tasks": [], "errors": [message], "reviewed": False, "flagged": 0}


def build_attestation(client: LLMClient, sk: Skeleton, request: Request) -> Optional[Dict[str, Any]]:
    """Критерии итоговой аттестации. Порог зачёта не придумывается: его задаёт методист."""
    ids = [o.id for o in sk.outcomes]
    lines = [f"Программа: {request.topic}", f"Слушатели: {request.audience or 'не указано'}",
             f"Форма аттестации: {sk.attestation.form or request.attestation or 'не указана'}; {sk.attestation.hours:g} ч",
             "Результаты обучения:"] + [f"- {o.id} ({o.kind}): {o.text}" for o in sk.outcomes]
    brief = "\n".join(lines)
    state = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += "\n\nПрошлый ответ:\n" + state["text"] + "\n\nИсправь ошибки и верни JSON целиком:\n- " + "\n- ".join(errors)
        reply = client.complete([{"role": "system", "content": load_skill("attestation").body}, {"role": "user", "content": user}],
                                step="attestation", max_tokens=get_settings().max_tokens_attestation, temperature=0.2, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        if not isinstance(data, dict) or not isinstance(data.get("criteria"), list):
            raise ValueError("ожидался объект с полем criteria")
        return data

    def validate(data: Dict[str, Any]) -> List[str]:
        crit = data["criteria"]
        errors: List[str] = []
        if not 3 <= len(crit) <= 6:
            errors.append("Нужно от 3 до 6 критериев")
        covered = set()
        for i, c in enumerate(crit, 1):
            if not isinstance(c, dict) or not str(c.get("text") or "").strip():
                errors.append(f"Критерий {i}: пустая формулировка")
                continue
            oids = c.get("outcomeIds")
            if not isinstance(oids, list) or not oids or any(o not in ids for o in oids):
                errors.append(f"Критерий {i}: outcomeIds должен быть непустым списком из {', '.join(ids)}")
            else:
                covered.update(oids)
        errors += [f"Результат {o} не проверяется ни одним критерием" for o in ids if o not in covered]
        return errors

    try:
        res = generate_validated(generate, parse, validate, 2)
    except StepStopped:
        raise
    except LLMError as e:
        log.warning("Критерии аттестации не созданы: %s", type(e).__name__)
        return None
    if res.value is None:
        return None
    good = [c for c in res.value["criteria"] if isinstance(c, dict) and str(c.get("text") or "").strip()
            and isinstance(c.get("outcomeIds"), list) and c["outcomeIds"] and all(o in ids for o in c["outcomeIds"])]
    if not good:
        return None
    points = apportion(100, [float(max(1, int(c.get("weight") or 1))) for c in good])
    return {"form": sk.attestation.form, "hours": sk.attestation.hours,
            "criteria": [{"text": _clean(c["text"]).strip(), "points": p, "outcomeIds": list(dict.fromkeys(c["outcomeIds"]))}
                         for c, p in zip(good, points)],
            "errors": res.errors}


def _warnings(modules: List[Dict[str, Any]], outcome_ids: List[str]) -> List[str]:
    total = sum(len(m["questions"]) for m in modules)
    if len(outcome_ids) < 3 or total < 6:
        return []
    counts = {o: sum(1 for m in modules for q in m["questions"] if q["outcomeId"] == o) for o in outcome_ids}
    top = max(counts, key=lambda o: counts[o])
    if counts[top] / total > 0.7:
        return [f"Больше 70 % вопросов проверяют один результат ({top}): {counts[top]} из {total}. Остальные результаты проверяются слабо."]
    return []


RETRY_PAUSE_S = 15
_SHORTER = "Прошлая попытка не уложилась в объём. Отвечай короче: тексты вопросов и заданий краткие, код не длиннее 8 строк."


def _module_with_retry(client: LLMClient, sk: Skeleton, m: Module, request: Request) -> Dict[str, Any]:
    """Один повтор модуля, если шлюз ответил ограничением частоты (429) или ответ оборвался по max_tokens."""
    try:
        return build_module_assessment(client, sk, m, request)
    except TruncatedResponse:
        return build_module_assessment(client, sk, m, request, comment=_SHORTER)
    except GatewayError as e:
        if "429" not in str(e):
            raise
        time.sleep(RETRY_PAUSE_S)
        return build_module_assessment(client, sk, m, request)


def build_assessment(client: LLMClient, sk: Skeleton, request: Request,
                     on_progress: Optional[Callable[[int, int], None]] = None) -> Dict[str, Any]:
    """Модули идут параллельно (ASSESSMENT_WORKERS, по умолчанию 3). Сбой модуля или исчерпание бюджета не отменяют
    уже оплаченные модули: они остаются в результате."""
    stop = threading.Event()
    timed_out = threading.Event()
    counter_lock = threading.Lock()
    finished = [0]

    def one(m: Module) -> Dict[str, Any]:
        try:
            return _one(m)
        finally:
            if on_progress:
                with counter_lock:
                    finished[0] += 1
                    try:
                        on_progress(finished[0], len(sk.modules))
                    except Exception:  # noqa: BLE001  прогресс не должен ронять сборку
                        log.warning("Не удалось записать прогресс комплекта")

    def _one(m: Module) -> Dict[str, Any]:
        if stop.is_set():
            return _failed_module(m, _STOPPED_TEXT)
        try:
            return _module_with_retry(client, sk, m, request)
        except StepTimeout:
            stop.set()
            timed_out.set()
            return _failed_module(m, _TIMEOUT_TEXT)
        except StepStopped:
            stop.set()
            return _failed_module(m, _STOPPED_TEXT)
        except LLMError as e:
            log.warning("Модуль %s не создан: %s", m.id, type(e).__name__)
            return _failed_module(m, "Модуль не создан: сервис генерации не ответил. Переделайте тесты этого модуля на экране комплекта.")

    workers = get_settings().assessment_workers
    if workers == 1 or len(sk.modules) <= 1:
        modules = [one(m) for m in sk.modules]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            modules = list(pool.map(one, sk.modules))

    attestation = None
    if not stop.is_set() and get_settings().attestation_enabled:
        try:
            attestation = build_attestation(client, sk, request)
        except StepTimeout:
            stop.set()
            timed_out.set()
        except StepStopped:
            stop.set()
    return assemble_kit(sk, request, modules, attestation, stop.is_set() and not timed_out.is_set(), timed_out.is_set())


def assemble_kit(sk: Skeleton, request: Request, modules: List[Dict[str, Any]], attestation: Optional[Dict[str, Any]],
                 budget_exceeded: bool = False, timed_out: bool = False) -> Dict[str, Any]:
    """Сводные данные комплекта (покрытие, итоговый тест, предупреждения) по готовым модулям. Вызывается и после точечной правки части."""
    _quarantine_across_kit(modules)
    outcome_ids = [o.id for o in sk.outcomes]
    kit: Dict[str, Any] = {"modules": modules}
    cover = outcome_coverage(kit, outcome_ids)
    kit["coverage"] = cover
    kit["uncovered"] = [o for o, n in cover.items() if n < 2]
    kit["flagged"] = sum(m.get("flagged", 0) for m in modules)
    kit["attestation"] = attestation
    size = final_test_size(request)
    kit["finalTest"] = build_final_test(modules, size, outcome_ids) if size else None
    kit["warnings"] = _warnings(modules, outcome_ids)
    kit["budgetExceeded"] = budget_exceeded
    kit["timedOut"] = timed_out
    kit["summary"] = {
        "questions": sum(len(m["questions"]) for m in modules),
        "tasks": sum(len(m["tasks"]) for m in modules),
        "flagged": kit["flagged"],
        "keyDoubts": sum(1 for m in modules for q in m["questions"] if q.get("review")),
        "taskRemarks": sum(1 for m in modules for t in m["tasks"] if t.get("review")),
        "quarantined": sum(len(m.get("quarantined", [])) for m in modules),
        "modulesWithErrors": [m["moduleId"] for m in modules if m["errors"]],
        "unreviewedModules": [m["moduleId"] for m in modules if m["questions"] and not m.get("reviewed", False)],
        "uncovered": kit["uncovered"],
        "attestationCriteria": bool(kit["attestation"]),
        "finalTest": kit["finalTest"],
    }
    kit["ok"] = not kit["uncovered"] and not any(m["errors"] for m in modules)
    stamp_kit(kit)
    return kit
