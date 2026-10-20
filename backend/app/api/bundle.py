"""Данные проекта для выгрузок и отчётов, прочитанные один раз через ProjectStore."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException

from app.api.context import AppContext
from app.llm import UsageTracker
from app.metrics import build_metrics
from app.models import Skeleton
from app.validators.competency_map import build_competency_map
from app.validators.report import build_report


@dataclass
class ProjectBundle:
    pid: str
    run: Dict[str, Any]
    kit: Optional[Dict[str, Any]]
    lectures: List[Dict[str, Any]]
    reference_prints: List[List[str]]
    project: Optional[Dict[str, Any]]
    usage: Optional[Dict[str, Any]]
    _cache: Dict[str, Any] = field(default_factory=dict, repr=False)

    def _once(self, name: str, make: Callable[[], Any]) -> Any:
        if name not in self._cache:
            self._cache[name] = make()
        return self._cache[name]

    def report(self) -> Optional[Dict[str, Any]]:
        if not self.run.get("skeleton"):
            return None
        return self._once("report", lambda: build_report(self.run, self.kit, self.lectures, self.reference_prints))

    def competency_map(self) -> Optional[Dict[str, Any]]:
        if not self.run.get("skeleton"):
            return None
        return self._once("competency_map", lambda: build_competency_map(
            Skeleton.from_dict(self.run["skeleton"]), self.kit, self.lectures,
            (self.run.get("request") or {}).get("profstandardCandidates")))

    def metrics(self) -> Dict[str, Any]:
        return self._once("metrics", lambda: build_metrics(self.project, self.report(), self.kit, self.usage))


def load_bundle(ctx: AppContext, pid: str, need_skeleton: bool = True) -> ProjectBundle:
    store = ctx.store
    run = store.read(pid, "run.json") if store.valid_id(pid) else None
    if run is None:
        raise HTTPException(status_code=404, detail="Проект не найден")
    if need_skeleton and not run.get("skeleton"):
        raise HTTPException(status_code=409, detail="В проекте нет каркаса")
    usage_path = store.root / pid / "usage.json"
    return ProjectBundle(
        pid=pid,
        run=run,
        kit=store.read(pid, "assessment.json"),
        lectures=store.read_lectures(pid),
        reference_prints=store.read_reference_prints(pid),
        project=store.read(pid, "project.json"),
        usage=UsageTracker.read_file(usage_path) if usage_path.is_file() else None,
    )
