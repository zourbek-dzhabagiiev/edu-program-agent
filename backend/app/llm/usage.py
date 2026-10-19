from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ..storage.files import atomic_write_json, locked
from .errors import BudgetExceeded

MSK = timezone(timedelta(hours=3))


def _today_msk() -> str:
    return datetime.now(MSK).date().isoformat()


@dataclass
class UsageRecord:
    step: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_rub: float
    cached: bool


def _summarize(rows: List[dict]) -> dict:
    by_step: dict = {}
    for r in rows:
        s = by_step.setdefault(r["step"], {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_rub": 0.0})
        s["calls"] += 1
        s["prompt_tokens"] += r["prompt_tokens"]
        s["completion_tokens"] += r["completion_tokens"]
        s["cost_rub"] = round(s["cost_rub"] + r["cost_rub"], 6)
    return {
        "total": {
            "calls": len(rows),
            "cached_calls": sum(1 for r in rows if r["cached"]),
            "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
            "completion_tokens": sum(r["completion_tokens"] for r in rows),
            "cost_rub": round(sum(r["cost_rub"] for r in rows), 6),
        },
        "by_step": by_step,
    }


class UsageTracker:
    """Расход одного клиента (сессии). Если задан путь, вызовы дописываются в общий журнал проекта usage.json:
    несколько сессий пишут в один файл под блокировкой и не затирают друг друга."""

    def __init__(self, path: Optional[Path] = None, session: str = ""):
        self.path = path
        self.session = session
        self.records: List[UsageRecord] = []
        self._lock = threading.Lock()

    def add(self, record: UsageRecord) -> None:
        with self._lock:
            self.records.append(record)
            if self.path is not None:
                with locked(self.path):
                    calls = self._read_calls(self.path)
                    calls.append({**asdict(record), "session": self.session, "at": int(time.time() * 1000)})
                    atomic_write_json(self.path, self._file_body(calls))

    @staticmethod
    def _read_calls(path: Path) -> List[dict]:
        try:
            calls = json.loads(path.read_text(encoding="utf-8")).get("calls")
        except (FileNotFoundError, ValueError, AttributeError):
            return []
        return calls if isinstance(calls, list) else []

    @staticmethod
    def _file_body(calls: List[dict]) -> dict:
        body = _summarize(calls)
        by_session: dict = {}
        for c in calls:
            s = by_session.setdefault(c.get("session", ""), {"calls": 0, "cost_rub": 0.0})
            s["calls"] += 1
            s["cost_rub"] = round(s["cost_rub"] + c["cost_rub"], 6)
        body["by_session"] = by_session
        body["calls"] = calls
        return body

    @staticmethod
    def read_file(path: Path) -> dict:
        """Сводка всего журнала проекта (все сессии)."""
        with locked(path):
            return UsageTracker._file_body(UsageTracker._read_calls(path))

    def summary(self) -> dict:
        body = _summarize([asdict(r) for r in self.records])
        body["calls"] = [asdict(r) for r in self.records]
        return body


class DailyBudget:
    """Дневные траты команды. Останавливает вызовы до исчерпания лимита шлюза, чтобы прогон не оборвался посреди шага."""

    def __init__(
        self,
        path: Path,
        limit_rub: float = 100.0,
        stop_ratio: float = 0.95,
        today: Callable[[], str] = _today_msk,
    ):
        self.path = path
        self.limit_rub = limit_rub
        self.stop_ratio = stop_ratio
        self._today = today
        
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            data = {}
        if data.get("date") != self._today():
            data = {"date": self._today(), "spent_rub": 0.0}
        return data

    def spent(self) -> float:
        with locked(self.path):
            return self._load()["spent_rub"]

    def check(self) -> None:
        spent = self.spent()
        if spent >= self.limit_rub * self.stop_ratio:
            raise BudgetExceeded(
                f"Потрачено {spent:.2f} ₽ из порога {self.limit_rub * self.stop_ratio:.2f} ₽ (лимит {self.limit_rub:.0f} ₽ в день)"
            )

    def add(self, cost: float) -> None:
        with locked(self.path):
            data = self._load()
            data["spent_rub"] = round(data["spent_rub"] + cost, 6)
            atomic_write_json(self.path, data)
