"""Метрики проекта: время и стоимость генерации, работа методиста, качество черновика, оценка эффекта. Считает только код."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.models import Skeleton
from app.provenance import METHODIST, skeleton_provenances

BASIS = ("Оценка, не замер: ручная сборка {lo}–{hi} недель по постановке задачи, {h} ч в неделю. "
         "Время генерации и вашей работы в сервисе измерено.")
NOT_MEASURED = "Время вашей проверки ещё не измерено: оно добавится, когда вы перейдёте к выгрузке."


def _item(report: Optional[Dict[str, Any]], number: int) -> Dict[str, Any]:
    for i in (report or {}).get("checklist", []):
        if i.get("number") == number:
            return i.get("details") or {}
    return {}


def _minutes(start: Optional[int], end: Optional[int]) -> Optional[int]:
    if start is None or end is None or end < start:
        return None
    return round((end - start) / 60000)


def _generation(project: Optional[Dict[str, Any]], usage: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    steps: List[Dict[str, Any]] = list((project or {}).get("steps") or [])
    if steps:
        return {"seconds": round(sum(s["seconds"] for s in steps), 1), "rub": round(sum(s["rub"] for s in steps), 2),
                "tokensIn": sum(s["tokensIn"] for s in steps), "tokensOut": sum(s["tokensOut"] for s in steps),
                "calls": sum(s["calls"] for s in steps), "steps": steps}
    total = (usage or {}).get("total") or {}
    times = [c["at"] for c in (usage or {}).get("calls", []) if c.get("at")]
    seconds = round((usage or {}).get("seconds") or ((max(times) - min(times)) / 1000 if len(times) > 1 else 0.0), 1)
    return {"seconds": seconds, "rub": round(total.get("cost_rub", 0), 2), "tokensIn": total.get("prompt_tokens", 0),
            "tokensOut": total.get("completion_tokens", 0), "calls": total.get("calls", 0), "steps": []}


def _quality(report: Optional[Dict[str, Any]], kit: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    q: Dict[str, Any] = {k: None for k in (
        "checksOk", "checksTotal", "outcomesWithTopic", "outcomesWithEnoughMeans", "outcomesTotal", "keysConfirmed", "keysTotal",
        "quarantined", "sourcesConfirmed", "sourcesTotal", "sectionsFilled", "sectionsTotal", "toConfirm")}
    if report:
        summary = report.get("summary") or {}
        q["checksOk"], q["checksTotal"] = summary.get("ok"), summary.get("total")
        q["toConfirm"] = len(report.get("toConfirm") or [])
        sections = _item(report, 2).get("sections")
        if sections is not None:
            q["sectionsTotal"] = len(sections)
            q["sectionsFilled"] = sum(1 for s in sections if s["status"] == "filled")
        out = _item(report, 3)
        if "topicsPerOutcome" in out:
            q["outcomesTotal"] = len(out["topicsPerOutcome"])
            q["outcomesWithTopic"] = q["outcomesTotal"] - len(out.get("outcomesWithoutTopic", []))
            if "assessmentPerOutcome" in out:
                q["outcomesWithEnoughMeans"] = q["outcomesTotal"] - len(set(out.get("uncoveredByAssessment", [])) | set(out.get("outcomesWithoutTopic", [])))
        src = _item(report, 4)
        if "confirmed" in src:
            q["sourcesConfirmed"] = src["confirmed"]
            q["sourcesTotal"] = src["confirmed"] + src.get("unconfirmed", 0)
    if kit and kit.get("modules") is not None:
        questions = [x for m in kit["modules"] for x in m.get("questions", [])]
        q["keysTotal"] = len(questions)
        q["keysConfirmed"] = sum(1 for x in questions if x.get("provenance") in ("model_reviewed", METHODIST))
        q["quarantined"] = (kit.get("summary") or {}).get("quarantined", 0)
    return q


def build_metrics(project: Optional[Dict[str, Any]], report: Optional[Dict[str, Any]], kit: Optional[Dict[str, Any]] = None,
                  usage: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    st = get_settings()
    gen = _generation(project, usage)
    ms = (project or {}).get("milestones") or {}
    sk_min = _minutes(ms.get("skeletonReadyAt"), ms.get("approvedAt"))
    kit_min = _minutes(ms.get("kitReadyAt"), ms.get("checkedAt"))
    skeleton = (project or {}).get("skeleton")
    edits = (project or {}).get("edits") or []
    count = lambda op: sum(1 for e in edits if e.get("op") == op)
    edited = sum(1 for p in skeleton_provenances(Skeleton.from_dict(skeleton)) if p == METHODIST) if skeleton else 0

    measured = sk_min is not None and kit_min is not None
    agent_hours = gen["seconds"] / 3600 + ((sk_min + kit_min) / 60 if measured else 0)
    manual_min = st.baseline_weeks_min * st.work_hours_per_week
    manual_max = st.baseline_weeks_max * st.work_hours_per_week
    basis = BASIS.format(lo=st.baseline_weeks_min, hi=st.baseline_weeks_max, h=st.work_hours_per_week)
    return {
        "generation": gen,
        "methodist": {"skeletonMinutes": sk_min, "kitMinutes": kit_min,
                      "edits": {"skeleton": edited, "regenerated": count("regenerate"), "manual": count("manual"), "reverted": count("revert")}},
        "quality": _quality(report, kit),
        "effect": {"manualHoursMin": manual_min, "manualHoursMax": manual_max, "agentHours": round(agent_hours, 1),
                   "savedHoursMin": round(manual_min - agent_hours, 1), "savedHoursMax": round(manual_max - agent_hours, 1),
                   "methodistMeasured": measured, "basis": basis if measured else f"{NOT_MEASURED} {basis}"},
    }
