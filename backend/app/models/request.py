"""Запрос методиста после разбора. JSON-ключи в camelCase, как Params и Constraints на фронтенде."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

TEMPLATES = ("dpp_pk", "dop")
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
    template: Optional[str] = None
    template_reason: str = ""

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
            template=d.get("template"),
            template_reason=d.get("templateReason", ""),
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
            "template": self.template,
            "templateReason": self.template_reason,
        }
