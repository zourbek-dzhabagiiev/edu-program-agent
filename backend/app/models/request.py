"""Запрос методиста после разбора. JSON-ключи в camelCase, как Params и Constraints на фронтенде."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Поля, которые можно спросить у методиста, в порядке важности.
ASKABLE_FIELDS = ("template", "volume", "entryLevel", "attestation", "form", "audience")


@dataclass
class Request:
    topic: str = ""
    volume: Optional[float] = None
    audience: str = ""
    entry_level: str = ""
    form: str = ""
    attestation: str = ""
    min_practice_hours: Optional[float] = None
    attestation_hours: Optional[float] = None
    self_study_only: bool = False
    duration_weeks: Optional[int] = None
    sessions_per_week: Optional[int] = None
    session_hours: Optional[float] = None
    required_topics: List[str] = field(default_factory=list)
    extra_requirements: List[str] = field(default_factory=list)
    template: Optional[str] = None
    template_reason: str = ""
    param_sources: Dict[str, str] = field(default_factory=dict)  # поле -> "reference", если взято из файла методиста
    reference_topics: List[str] = field(default_factory=list)  # заголовки тем из референсов, только ориентир
    parse_notes: List[str] = field(default_factory=list)  # что код поправил при разборе запроса
    profstandard_candidates: List[Dict[str, Any]] = field(default_factory=list)  # стандарты с функциями, из которых выбирает модель

    @property
    def has_schedule(self) -> bool:
        return bool(self.duration_weeks or (self.session_hours and self.sessions_per_week))

    def missing(self) -> list:
        """Поля, которых нет в запросе, в порядке вопросов."""
        empty = {
            "template": self.template is None,
            "volume": not self.volume,
            "entryLevel": not self.entry_level,
            "attestation": not self.attestation,
            "form": not self.form,
            "audience": not self.audience,
        }
        return [f for f in ASKABLE_FIELDS if empty[f]]

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Request":
        return cls(
            topic=d.get("topic", ""),
            volume=d.get("volume"),
            audience=d.get("audience", ""),
            entry_level=d.get("entryLevel", ""),
            form=d.get("form", ""),
            attestation=d.get("attestation", ""),
            min_practice_hours=d.get("minPracticeHours"),
            attestation_hours=d.get("attestationHours"),
            self_study_only=bool(d.get("selfStudyOnly", False)),
            duration_weeks=d.get("durationWeeks"),
            sessions_per_week=d.get("sessionsPerWeek"),
            session_hours=d.get("sessionHours"),
            required_topics=list(d.get("requiredTopics", [])),
            extra_requirements=list(d.get("extraRequirements", [])),
            template=d.get("template"),
            template_reason=d.get("templateReason", ""),
            param_sources=dict(d.get("paramSources", {})),
            reference_topics=list(d.get("referenceTopics", [])),
            parse_notes=list(d.get("parseNotes", [])),
            profstandard_candidates=list(d.get("profstandardCandidates", [])),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "topic": self.topic,
            "volume": self.volume,
            "audience": self.audience,
            "entryLevel": self.entry_level,
            "form": self.form,
            "attestation": self.attestation,
            "minPracticeHours": self.min_practice_hours,
            "attestationHours": self.attestation_hours,
            "selfStudyOnly": self.self_study_only,
            "durationWeeks": self.duration_weeks,
            "sessionsPerWeek": self.sessions_per_week,
            "sessionHours": self.session_hours,
            "requiredTopics": self.required_topics,
            "extraRequirements": self.extra_requirements,
            "template": self.template,
            "templateReason": self.template_reason,
            "paramSources": self.param_sources,
            "referenceTopics": self.reference_topics,
            "parseNotes": self.parse_notes,
            "profstandardCandidates": self.profstandard_candidates,
        }
