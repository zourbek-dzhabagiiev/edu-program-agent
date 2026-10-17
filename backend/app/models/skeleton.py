"""Каркас программы. JSON-ключи в camelCase совпадают с фронтендом (frontend/src/domain/types.ts)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

OUTCOME_KINDS = ("knowledge", "ability", "skill")


@dataclass
class Hours:
    lec: float = 0
    pr: float = 0
    lab: float = 0
    srs: float = 0

    @property
    def total(self) -> float:
        return self.lec + self.pr + self.lab + self.srs

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Hours":
        return cls(**{k: d.get(k, 0) for k in ("lec", "pr", "lab", "srs")})

    def to_dict(self) -> Dict[str, Any]:
        return {"lec": self.lec, "pr": self.pr, "lab": self.lab, "srs": self.srs}


@dataclass
class Outcome:
    id: str
    kind: str
    text: str

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Outcome":
        return cls(id=d["id"], kind=d["kind"], text=d["text"])

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "text": self.text}


@dataclass
class Topic:
    id: str
    title: str
    hours: Hours
    outcome_ids: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Topic":
        return cls(
            id=d["id"],
            title=d.get("title", ""),
            hours=Hours.from_dict(d.get("hours", {})),
            outcome_ids=list(d.get("outcomeIds", [])),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "title": self.title, "hours": self.hours.to_dict(), "outcomeIds": self.outcome_ids}


@dataclass
class Module:
    id: str
    title: str
    planned_hours: float
    topics: List[Topic] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Module":
        return cls(
            id=d["id"],
            title=d.get("title", ""),
            planned_hours=d.get("plannedHours", 0),
            topics=[Topic.from_dict(t) for t in d.get("topics", [])],
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "plannedHours": self.planned_hours,
            "topics": [t.to_dict() for t in self.topics],
        }


@dataclass
class Attestation:
    form: str = ""
    hours: float = 0


@dataclass
class Skeleton:
    goal: str
    outcomes: List[Outcome]
    modules: List[Module]
    attestation: Attestation

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Skeleton":
        att = d.get("attestation", {})
        return cls(
            goal=d.get("goal", ""),
            outcomes=[Outcome.from_dict(o) for o in d.get("outcomes", [])],
            modules=[Module.from_dict(m) for m in d.get("modules", [])],
            attestation=Attestation(form=att.get("form", ""), hours=att.get("hours", 0)),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal": self.goal,
            "outcomes": [o.to_dict() for o in self.outcomes],
            "modules": [m.to_dict() for m in self.modules],
            "attestation": {"form": self.attestation.form, "hours": self.attestation.hours},
        }
