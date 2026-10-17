from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional

from .errors import BudgetExceeded

MSK = timezone(timedelta(hours=3))


def _today_msk() -> str:
    return datetime.now(MSK).date().isoformat()


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


@dataclass
class UsageRecord:
    step: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_rub: float
    cached: bool


class UsageTracker:
    """Расход одного проекта: пишется в usage.json после каждого вызова."""

    def __init__(self, path: Optional[Path] = None):
        self.path = path
        self.records: List[UsageRecord] = []
        self._lock = threading.Lock()

    def add(self, record: UsageRecord) -> None:
        with self._lock:
            self.records.append(record)
            if self.path is not None:
                _write_json(self.path, self.summary())

    def summary(self) -> dict:
        by_step: dict = {}
        for r in self.records:
            s = by_step.setdefault(r.step, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_rub": 0.0})
            s["calls"] += 1
            s["prompt_tokens"] += r.prompt_tokens
            s["completion_tokens"] += r.completion_tokens
            s["cost_rub"] = round(s["cost_rub"] + r.cost_rub, 6)
        return {
            "total": {
                "calls": len(self.records),
                "cached_calls": sum(1 for r in self.records if r.cached),
                "prompt_tokens": sum(r.prompt_tokens for r in self.records),
                "completion_tokens": sum(r.completion_tokens for r in self.records),
                "cost_rub": round(sum(r.cost_rub for r in self.records), 6),
            },
            "by_step": by_step,
            "calls": [asdict(r) for r in self.records],
        }


class DailyBudget:
    """Дневные траты команды. Останавливает вызовы до исчерпания лимита шлюза, чтобы прогон не оборвался посреди шага."""

    def __init__(
        self,
        path: Path,
        limit_rub: float = 100.0,
        stop_ratio: float = 0.8,
        today: Callable[[], str] = _today_msk,
    ):
        self.path = path
        self.limit_rub = limit_rub
        self.stop_ratio = stop_ratio
        self._today = today
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            data = {}
        if data.get("date") != self._today():
            data = {"date": self._today(), "spent_rub": 0.0}
        return data

    def spent(self) -> float:
        with self._lock:
            return self._load()["spent_rub"]

    def check(self) -> None:
        spent = self.spent()
        if spent >= self.limit_rub * self.stop_ratio:
            raise BudgetExceeded(
                f"Потрачено {spent:.2f} ₽ из порога {self.limit_rub * self.stop_ratio:.2f} ₽ (лимит {self.limit_rub:.0f} ₽ в день)"
            )

    def add(self, cost: float) -> None:
        with self._lock:
            data = self._load()
            data["spent_rub"] = round(data["spent_rub"] + cost, 6)
            _write_json(self.path, data)
