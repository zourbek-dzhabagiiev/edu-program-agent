"""Проверки каркаса. Все числа считает код: строка темы, сумма тем против плана модуля,
модули и аттестация против запрошенного объёма. Образец АЦР эталоном не служит."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.models import Skeleton


@dataclass
class Issue:
    code: str
    severity: str  # "error" | "warn"
    message: str
    module_id: Optional[str] = None
    topic_id: Optional[str] = None
    field: Optional[str] = None  # "total" | "row"

    def to_dict(self) -> Dict[str, Any]:
        where = {k: v for k, v in (("moduleId", self.module_id), ("topicId", self.topic_id), ("field", self.field)) if v}
        return {"code": self.code, "severity": self.severity, "message": self.message, "where": where}


@dataclass
class Checks:
    issues: List[Issue] = field(default_factory=list)
    modules: Dict[str, float] = field(default_factory=dict)
    sum: float = 0
    requested: float = 0
    contact: float = 0
    practice: float = 0
    covered: int = 0
    total_outcomes: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issues": [i.to_dict() for i in self.issues],
            "totals": {
                "modules": self.modules,
                "sum": self.sum,
                "requested": self.requested,
                "contact": self.contact,
                "practice": self.practice,
            },
            "coverage": {"covered": self.covered, "total": self.total_outcomes},
        }


def _short(title: str) -> str:
    return re.sub(r"^Модуль\s*\d+\.\s*", "", title)


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def check_skeleton(
    skeleton: Skeleton, requested: float, min_practice_hours: Optional[float] = None
) -> Checks:
    c = Checks(requested=requested, total_outcomes=len(skeleton.outcomes))
    add = c.issues.append

    seen: set = set()
    for o in skeleton.outcomes:
        if o.id in seen:
            add(Issue("ref.duplicate-id", "error", f"Результат с идентификатором {o.id} повторяется."))
        seen.add(o.id)
    known = set(seen)

    for m in skeleton.modules:
        total = sum(t.hours.total for t in m.topics)
        c.modules[m.id] = total
        c.sum += total
        for t in m.topics:
            h = t.hours
            c.contact += h.lec + h.pr + h.lab
            c.practice += h.pr + h.lab
            name = t.title or "без названия"
            if min(h.lec, h.pr, h.lab, h.srs) < 0:
                add(Issue("hours.negative", "error", f"У темы «{name}» часы не могут быть отрицательными.", m.id, t.id, "row"))
            if h.total == 0:
                add(Issue("hours.empty-topic", "error", f"У темы «{name}» нет часов.", m.id, t.id, "row"))
            for oid in t.outcome_ids:
                if oid not in known:
                    add(Issue("ref.unknown-outcome", "error", f"Тема «{name}» ссылается на несуществующий результат {oid}.", m.id, t.id))
        if total != m.planned_hours:
            add(
                Issue(
                    "hours.module",
                    "error",
                    f"Темы модуля «{_short(m.title)}» дают {_num(total)} ч вместо {_num(m.planned_hours)} ч по плану модуля.",
                    m.id,
                    field="total",
                )
            )

    c.sum += skeleton.attestation.hours
    if c.sum != requested:
        add(Issue("hours.total", "error", f"Модули и аттестация вместе дают {_num(c.sum)} ч при запрошенных {_num(requested)} ч.", field="total"))

    if min_practice_hours is not None and c.practice < min_practice_hours:
        add(
            Issue(
                "constraint.practice",
                "error",
                f"Практики и лабораторные дают {_num(c.practice)} ч, по запросу нужно не меньше {_num(min_practice_hours)} ч.",
                field="total",
            )
        )

    used = {oid for m in skeleton.modules for t in m.topics for oid in t.outcome_ids}
    for o in skeleton.outcomes:
        if o.id in used:
            c.covered += 1
        else:
            add(Issue("coverage.outcome", "error", f"Результат {o.id} «{o.text}» не раскрыт ни в одной теме."))
    for m in skeleton.modules:
        for t in m.topics:
            if not t.outcome_ids:
                add(Issue("coverage.topic", "warn", f"Тема «{t.title or 'без названия'}» не связана ни с одним результатом.", m.id, t.id))
    return c


def errors_of(checks: Checks) -> List[Issue]:
    return [i for i in checks.issues if i.severity == "error"]


def error_messages(checks: Checks) -> List[str]:
    """Для generate_validated: список ошибок возвращается модели."""
    return [i.message for i in errors_of(checks)]
