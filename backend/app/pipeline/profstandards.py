"""Профстандарты и трудовые функции: кандидаты выбирает код (без модели), модель только указывает код из списка,
код проверяет пару «стандарт + функция» и удаляет всё, чего в списке нет."""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Any, Dict, List, Optional, Sequence

from app.models import Request, Skeleton
from app.templates.registry import all_profstandards, get_template, is_valid_on

REFERENCE = "reference"
REGISTRY = "registry"
MAX_CANDIDATES = 3
MAX_FUNCTIONS_PER_COMPETENCY = 4
MAX_FUNCTIONS = 250  # всего функций в подсказке модели: больше раздувает запрос
NOT_FOUND_NOTE = "Подходящий профстандарт в справочнике не найден, укажите сами — не подтверждён."
NO_FUNCTION_NOTE = "Подходящая трудовая функция не найдена, укажите сами — не подтверждён."


def requires_profstandards(request: Request) -> bool:
    return bool(get_template(request.template)["requiresProfStandards"])


def _tokens(text: str) -> List[str]:
    return re.findall(r"[\w+#]+", text.lower().replace("ё", "е"))


def stems(text: str) -> set:
    return {w[:5] for w in re.findall(r"[а-яa-z0-9+#]{4,}", text.lower().replace("ё", "е"))}


def _stem_ok(token: str, stem: str, loose: bool) -> bool:
    """Основа слова: от четырёх букв подходит любое слово с таким началом, короткая только слово целиком
    (в многословной фразе короткая основа тоже работает как начало слова)."""
    return token.startswith(stem) if len(stem) >= 4 or (loose and len(stem) >= 3) else token == stem


def _matches(keyword: str, tokens: Sequence[str]) -> bool:
    """Ключ из одного слова это основа слова. Ключ из нескольких слов: слова идут по порядку, между ними не больше двух других."""
    words = keyword.lower().replace("ё", "е").split()
    if not words:
        return False
    loose = len(words) > 1
    for i, tok in enumerate(tokens):
        if not _stem_ok(tok, words[0], loose):
            continue
        pos, ok = i, True
        for w in words[1:]:
            nxt = next((j for j in range(pos + 1, min(pos + 4, len(tokens))) if _stem_ok(tokens[j], w, loose)), None)
            if nxt is None:
                ok = False
                break
            pos = nxt
        if ok:
            return True
    return False


def _request_text(request: Request) -> str:
    parts = [request.topic, request.audience, *request.required_topics, *request.extra_requirements, *request.reference_topics]
    return " ".join(p for p in parts if p)


def _functions(record: Dict[str, Any]) -> List[Dict[str, str]]:
    return [{"code": f["code"], "title": f["title"], "otf": f.get("otf") or f["code"][0]} for f in record["laborFunctions"]]


def _from_registry(record: Dict[str, Any]) -> Dict[str, Any]:
    return {"source": REGISTRY, "code": record["code"], "title": record["title"], "order": record["order"],
            "validUntil": record.get("validUntil"), "checkedAt": record["checkedAt"], "registryUrl": record["source"],
            "functions": _functions(record)}


def _from_reference(ref: Any) -> Dict[str, Any]:
    """ref: Reference или его описание (to_meta), сохранённое в проекте."""
    get = (lambda k, d="": getattr(ref, k, d)) if not isinstance(ref, dict) else (lambda k, d="": ref.get(k, d))
    functions = get("labor_functions", None) if not isinstance(ref, dict) else ref.get("laborFunctions")
    code = get("standard_code", "") if not isinstance(ref, dict) else ref.get("standardCode", "")
    title = get("standard_title", "") if not isinstance(ref, dict) else ref.get("standardTitle", "")
    name = get("name", "")
    return {"source": REFERENCE, "code": code, "title": title or f"Профстандарт {code}", "order": f"файл «{name}»",
            "fileName": name, "functions": [dict(f) for f in functions or []]}


def select_candidates(request: Request, references: Optional[Sequence[Any]] = None, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Стандарты, из которых модель может выбрать функции. Только для шаблона с профстандартами.
    1) есть приложенный профстандарт с функциями: кандидаты только из него; 2) иначе до трёх стандартов справочника,
    действующих на дату запроса, по совпадению ключевых слов; 3) ничего не подошло: пусто."""
    if not requires_profstandards(request):
        return []
    from_files = []
    for ref in references or []:
        cand = _from_reference(ref)
        if cand["functions"] and cand["code"]:
            from_files.append(cand)
    if from_files:
        return _cap(from_files)
    day = today or date.today()
    text = _request_text(request)
    tokens = _tokens(text)
    scored = []
    for i, rec in enumerate(all_profstandards()):
        if not is_valid_on(rec, day):
            continue
        score = sum(len(kw.split()) for kw in rec.get("keywords", []) if _matches(kw, tokens))
        if score:
            scored.append((-score, i, rec))
    scored.sort(key=lambda x: (x[0], x[1]))
    return _cap([_from_registry(rec) for _, _, rec in scored[:MAX_CANDIDATES]])


def _cap(cands: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    total = 0
    for c in cands:
        if out and total + len(c["functions"]) > MAX_FUNCTIONS:
            continue
        out.append(c)
        total += len(c["functions"])
    return out


def candidates_block(candidates: Sequence[Dict[str, Any]]) -> str:
    """Блок для сообщения модели; пустой, если кандидатов нет (тогда модель не получает ни кодов, ни повода их придумывать)."""
    if not candidates:
        return ""
    lines = ["Профстандарты и трудовые функции (выбирай только из списка, коды не придумывай; "
             "для каждой компетенции укажи standard и не больше четырёх самых близких laborFunctions или оставь поля пустыми):"]
    for c in candidates:
        lines.append(f"Стандарт {c['code']} «{c['title']}» ({c['order']})")
        lines += [f"  {f['code']} {f['title']}" for f in c["functions"]]
    return "\n".join(lines)


def rank_functions(codes: Sequence[str], titles: Dict[str, str], title: str, outcome_texts: Sequence[str],
                   pool: Sequence[str]) -> List[str]:
    """Коды из codes по близости к компетенции. Слово весит тем меньше, чем в большей доле функций стандарта оно
    встречается (шаблонные «созданию», «сопровождению» не считаются), название компетенции весит вдвое больше результатов.
    Функции без совпавших значимых слов не возвращаются."""
    docs = {k: stems(titles.get(k, "")) for k in pool}
    n = max(len(docs), 1)
    df: Dict[str, int] = {}
    for st in docs.values():
        for w in st:
            df[w] = df.get(w, 0) + 1
    want: Dict[str, float] = {}
    for w in stems(" ".join(outcome_texts)):
        want[w] = 1.0
    for w in stems(title):
        want[w] = 2.0
    def weight(w: str) -> float:
        share = df.get(w, 0) / n
        return 0.0 if share > 0.3 else math.log(1 + 1 / max(share, 1 / n))
    scored = [(sum(v * weight(w) for w, v in want.items() if w in docs.get(k, ())), -i, k) for i, k in enumerate(codes)]
    scored.sort(reverse=True)
    return [k for sc, _, k in scored if sc > 0]


def _find(candidates: Sequence[Dict[str, Any]], code: str) -> Optional[Dict[str, Any]]:
    return next((c for c in candidates if c["code"] == code), None)


def verify_competencies(sk: Skeleton, request: Request) -> List[str]:
    """Оставляет в компетенциях только пары «стандарт + функция» из списка кандидатов. Возвращает пометки для методиста."""
    notes: List[str] = []
    candidates = request.profstandard_candidates if requires_profstandards(request) else []
    emptied: List[str] = []
    for c in sk.competencies:
        had = bool(c.standard or c.labor_functions)
        cand = _find(candidates, (c.standard or "").strip())
        if cand is None:
            if c.standard or c.labor_functions:
                if candidates:
                    notes.append(f"Для компетенции {c.id} указан стандарт «{c.standard or '—'}», которого нет в списке, он удалён.")
                else:
                    notes.append(f"Профстандарт для компетенции {c.id} удалён: проверенного списка для этой программы нет.")
            c.standard, c.labor_functions, c.labor_functions_source = "", [], ""
            if had and candidates:
                emptied.append(c.id)
            continue
        known = {f["code"] for f in cand["functions"]}
        kept, seen, unknown = [], set(), []
        for code in c.labor_functions:
            code = str(code).strip()
            if code in known and code not in seen:
                kept.append(code)
                seen.add(code)
            elif code not in seen:
                seen.add(code)
                unknown.append(code)
        if len(unknown) <= 3:
            notes.extend(f"Код {code} отсутствует в справочнике и удалён (компетенция {c.id})." for code in unknown)
        elif unknown:
            notes.append(f"Из компетенции {c.id} удалено {len(unknown)} кодов, которых нет в справочнике (например {', '.join(unknown[:3])}).")
        if len(kept) > MAX_FUNCTIONS_PER_COMPETENCY:
            titles = {f["code"]: f["title"] for f in cand["functions"]}
            texts = [o.text for o in sk.outcomes if o.id in c.outcome_ids]
            top = rank_functions(kept, titles, c.title, texts, list(titles))[:MAX_FUNCTIONS_PER_COMPETENCY]
            notes.append(f"У компетенции {c.id} было указано {len(kept)} трудовых функций, оставлены самые близкие по названию: {len(top)}. Выберите нужные.")
            kept = top
        c.labor_functions = kept
        if kept:
            c.labor_functions_source = cand["source"]
        else:
            c.standard, c.labor_functions_source = "", ""
            emptied.append(c.id)
    if requires_profstandards(request):
        if not candidates:
            notes.append(NOT_FOUND_NOTE)
        elif emptied:
            notes.append(f"{NO_FUNCTION_NOTE} Компетенции: " + ", ".join(sorted(set(emptied))) + ".")
        elif not any(c.labor_functions for c in sk.competencies):
            notes.append(NO_FUNCTION_NOTE)
    return notes


def function_title(candidates_or_code: Any, standard: str, code: str) -> str:
    """Название функции по списку кандидатов (запрос) для вывода в документе."""
    for c in candidates_or_code or []:
        if c["code"] == standard:
            for f in c["functions"]:
                if f["code"] == code:
                    return f["title"]
    return ""
