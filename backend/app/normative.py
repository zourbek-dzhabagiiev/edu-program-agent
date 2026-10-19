"""Нормативная база программы: акты шаблона со статусами и профстандарты, выбранные для компетенций.
Один источник для отчёта, документа и статусов разделов, чтобы они не расходились."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from app.models import Request, Skeleton
from app.templates.registry import get_template

CONFIRMED = "confirmed"
UNCONFIRMED = "unconfirmed"
SOURCE_LABELS = {"reference": "взят из приложенного файла", "registry": "подтверждён по справочнику"}


def used_standards(sk: Skeleton, request: Request) -> List[Dict[str, Any]]:
    """Стандарты, чьи трудовые функции выбраны для компетенций: кандидат запроса, компетенции и функции с названиями."""
    out: List[Dict[str, Any]] = []
    for cand in request.profstandard_candidates:
        titles = {f["code"]: f["title"] for f in cand["functions"]}
        comps = [c for c in sk.competencies if c.standard == cand["code"] and c.labor_functions]
        if not comps:
            continue
        codes: List[str] = []
        for c in comps:
            codes += [x for x in c.labor_functions if x not in codes]
        out.append({"candidate": cand, "competencies": [c.id for c in comps],
                    "functions": [{"code": x, "title": titles.get(x, "")} for x in codes]})
    return out


def standard_status(cand: Dict[str, Any]) -> str:
    """Подтверждён: перечень взят из приложенного файла или из справочника, сверенного по первоисточнику."""
    return CONFIRMED if cand["source"] in SOURCE_LABELS else UNCONFIRMED


def standard_note(cand: Dict[str, Any]) -> str:
    if cand["source"] == "reference":
        return f"{SOURCE_LABELS['reference']} «{cand.get('fileName', '')}»"
    return f"{SOURCE_LABELS['registry']} (сверено {cand.get('checkedAt', '')})"


def function_label(cand: Dict[str, Any], code: str) -> str:
    title = next((f["title"] for f in cand["functions"] if f["code"] == code), "")
    return f"{code} «{title}»" if title else code


def competency_standard(sk_comp: Any, request: Request) -> Dict[str, Any]:
    """Профстандарт компетенции для вывода: пустой словарь, если не выбран."""
    cand = next((c for c in request.profstandard_candidates if c["code"] == sk_comp.standard), None)
    if cand is None or not sk_comp.labor_functions:
        return {}
    return {"candidate": cand, "status": standard_status(cand), "note": standard_note(cand),
            "functions": [function_label(cand, x) for x in sk_comp.labor_functions]}


def normative_items(template_id: Optional[str], sk: Skeleton, request: Request,
                    references: Optional[Sequence[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Строки раздела «Нормативная база»: акты шаблона, затем профстандарты (для шаблона с профстандартами)."""
    template = get_template(template_id)
    items: List[Dict[str, Any]] = []
    placeholder = None
    for r in template["normativeBase"]:
        if r.get("kind") == "profstandard":
            placeholder = r
            continue
        items.append({"title": r["title"], "status": r.get("status", UNCONFIRMED), "kind": "normative",
                      "source": r.get("source", ""), "checkedAt": r.get("checkedAt", "")})
    used = used_standards(sk, request) if template["requiresProfStandards"] else []
    for u in used:
        c = u["candidate"]
        items.append({"title": f"Профессиональный стандарт {c['code']} «{c['title']}» ({c['order']})",
                      "status": standard_status(c), "kind": "profstandard", "note": standard_note(c),
                      "source": c.get("registryUrl", ""), "checkedAt": c.get("checkedAt", ""),
                      "competencies": u["competencies"], "functions": u["functions"], "origin": c["source"]})
    if placeholder is not None and not used:
        items.append({"title": placeholder["title"], "status": placeholder.get("status", UNCONFIRMED), "kind": "profstandard",
                      "requisitesBlank": bool(placeholder.get("requisitesBlank")), "source": "", "checkedAt": ""})
    taken = {u["candidate"]["code"] for u in used}
    for m in references or []:
        for code in m.get("standards", []):
            if code not in taken:
                items.append({"title": f"Профстандарт {code} (назван в файле «{m['name']}»)", "status": UNCONFIRMED,
                              "kind": "profstandard", "origin": "reference", "source": "", "checkedAt": ""})
                taken.add(code)
    return items


def basis_filled(items: Sequence[Dict[str, Any]]) -> bool:
    """Раздел основания разработки заполнен, если все строки подтверждены."""
    return bool(items) and all(i["status"] == CONFIRMED for i in items)


def standards_view(sk: Skeleton, request: Request) -> List[Dict[str, Any]]:
    """Краткое описание выбранных стандартов для экрана: без полных перечней функций."""
    out = []
    for u in used_standards(sk, request):
        c = u["candidate"]
        out.append({"code": c["code"], "title": c["title"], "order": c["order"], "source": c["source"],
                    "fileName": c.get("fileName", ""), "status": standard_status(c), "note": standard_note(c),
                    "competencies": u["competencies"], "functions": u["functions"]})
    return out
