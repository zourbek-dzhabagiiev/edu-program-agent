"""Проекты по шагам для интерфейса: конечный автомат в форме frontend/src/domain/types.ts (Project).
Долгие шаги идут в фоновых потоках, интерфейс опрашивает GET /projects/{id}, пока running=true.
Состояние лежит в data/projects/{id}/project.json; request.json и run.json совместимы с /run, выгрузки и отчёт работают одинаково."""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from app.llm import BudgetExceeded, LLMClient, LLMError
from app.models import Request, Skeleton
from app.pipeline.assessment import build_assessment
from app.pipeline.intake import apply_answers, build_questions, parse_request
from app.pipeline.run import DEFAULTS
from app.pipeline.skeleton import build_skeleton
from app.storage.projects import ProjectStore
from app.validators import check_skeleton, errors_of
from app.validators.report import build_report

ID_RE = re.compile(r"[0-9a-f]{8}")
DECISIONS = ("verified", "keep", "exclude")


class ProjectError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _title(req: Request, text: str) -> str:
    return req.topic or (text.strip()[:60] or "Без названия")


def _params(req: Request) -> Dict[str, Any]:
    return {"volume": int(req.volume) if req.volume else 0, "form": req.form, "attestation": req.attestation,
            "audience": req.audience, "entryLevel": req.entry_level}


def _constraints(req: Request) -> Dict[str, Any]:
    return {"minPracticeHours": req.min_practice_hours} if req.min_practice_hours else {}


def frontend_report(full: Dict[str, Any], kit: Dict[str, Any], sk: Skeleton, template: str) -> Dict[str, Any]:
    """Отчёт в форме, которую ждёт экран проверки. Полный отчёт самопроверки лежит рядом в fullReport."""
    by_number = {i["number"]: i for i in full["checklist"]}
    sources = [{"id": f"src-{n}", "title": it["title"], "note": "Агент не подтверждает акты: проверьте по первоисточнику.",
                "status": "unconfirmed"} for n, it in enumerate(by_number[4]["details"]["items"], 1)]
    sources.append({"id": "src-lit", "title": "Литература и интернет-ресурсы",
                    "note": "Агент литературу не подбирает: раздел пуст и помечен для методиста.", "status": "missing"})
    cover = kit.get("coverage", {})
    covered = sum(1 for o in sk.outcomes if cover.get(o.id, 0) >= 2)
    sections = by_number[2]["details"]["sections"]
    return {"sources": sources, "assessmentCoverage": {"covered": covered, "total": len(sk.outcomes)},
            "templateSections": {"template": template, "filled": all(s["status"] == "filled" for s in sections)},
            "fullReport": full}


class ProjectService:
    def __init__(self, store: ProjectStore, make_client: Callable[[str, str], LLMClient], background: bool = True):
        self.store = store
        self.make_client = make_client
        self.background = background
        self._locks: Dict[str, threading.RLock] = {}
        self._guard = threading.Lock()
        self._active: set = set()

    def _lock(self, pid: str) -> threading.RLock:
        with self._guard:
            return self._locks.setdefault(pid, threading.RLock())

    def _load(self, pid: str) -> Dict[str, Any]:
        if not ID_RE.fullmatch(pid):
            raise ProjectError(404, "Проект не найден")
        p = self.store.read(pid, "project.json")
        if p is None:
            raise ProjectError(404, "Проект не найден")
        return p

    def _update(self, pid: str, change: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        with self._lock(pid):
            p = self._load(pid)
            change(p)
            self.store.write(pid, "project.json", p)
            return p

    def _spawn(self, pid: str, fn: Callable[[], None]) -> None:
        def runner() -> None:
            try:
                fn()
            except BudgetExceeded as e:
                self._fail(pid, f"Дневной лимит модели исчерпан: {e}")
            except LLMError as e:
                self._fail(pid, f"Ошибка обращения к модели: {e}")
            except Exception as e:  # noqa: BLE001  шаг не должен оставить проект в состоянии «выполняется»
                self._fail(pid, f"Шаг не выполнен: {e!r}")
            finally:
                self._active.discard(pid)

        self._active.add(pid)
        if self.background:
            threading.Thread(target=runner, daemon=True).start()
        else:
            runner()

    def _fail(self, pid: str, message: str) -> None:
        def change(p: Dict[str, Any]) -> None:
            p["running"], p["nextStage"], p["runningUntil"], p["error"] = False, None, 0, message

        self._update(pid, change)

    @staticmethod
    def _add_usage(p: Dict[str, Any], client: LLMClient) -> None:
        t = client.usage.summary()["total"]
        u = p["usage"]
        u["tokensIn"] += t["prompt_tokens"]
        u["tokensOut"] += t["completion_tokens"]
        u["rub"] = round(u["rub"] + t["cost_rub"], 4)

    def _running(self, p: Dict[str, Any], next_stage: str, seconds: float) -> None:
        p["running"], p["nextStage"], p["runningUntil"], p["error"] = True, next_stage, int((time.time() + seconds) * 1000), None

    # --- чтение ---------------------------------------------------------------------------------

    def get(self, pid: str) -> Dict[str, Any]:
        p = self._load(pid)
        if p["running"] and pid not in self._active:
            self._fail(pid, "Шаг прерван: сервис перезапускался. Повторите действие.")
            p = self._load(pid)
        return p

    def list(self) -> List[Dict[str, Any]]:
        items = [self.get(pid) for pid in self.store.ids_with("project.json")]
        return sorted(items, key=lambda p: p["createdAt"], reverse=True)

    def checks(self, pid: str) -> Optional[Dict[str, Any]]:
        p = self.get(pid)
        if not p["skeleton"]:
            return None
        return check_skeleton(Skeleton.from_dict(p["skeleton"]), p["params"]["volume"],
                              p["constraints"].get("minPracticeHours")).to_dict()

    # --- шаги -----------------------------------------------------------------------------------

    def create(self, text: str, references: List[str]) -> Dict[str, Any]:
        if not text.strip():
            raise ProjectError(422, "Пустой запрос")
        pid = self.store.new_id()
        p = {"id": pid, "title": text.strip()[:60], "createdAt": int(time.time() * 1000), "scenario": "",
             "requestText": text, "references": references, "template": None, "templateReason": "",
             "params": {"volume": 0, "form": "", "attestation": "", "audience": "", "entryLevel": ""},
             "constraints": {}, "questions": [], "answers": {}, "clarifySkipped": False, "skeleton": None,
             "knownIssues": [], "stage": "request", "running": False, "runningUntil": 0, "nextStage": None,
             "report": None, "usage": {"tokensIn": 0, "tokensOut": 0, "rub": 0}, "error": None}
        self._running(p, "clarify", 5)
        self.store.write(pid, "project.json", p)
        self._spawn(pid, lambda: self._do_intake(pid, text))
        return self._load(pid)

    def _do_intake(self, pid: str, text: str) -> None:
        client = self.make_client(pid, "usage_intake")
        req = parse_request(client, text)
        self.store.write(pid, "request.json", {"text": text, **req.to_dict()})

        def change(p: Dict[str, Any]) -> None:
            p.update({"title": _title(req, text), "template": req.template, "templateReason": req.template_reason,
                      "params": _params(req), "constraints": _constraints(req),
                      "questions": build_questions(req), "stage": "clarify", "running": False,
                      "nextStage": None, "runningUntil": 0})
            self._add_usage(p, client)

        self._update(pid, change)

    def submit_answers(self, pid: str, params: Dict[str, Any], answers: Dict[str, str], skip: bool) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "clarify" or p["running"]:
            raise ProjectError(409, "Сейчас нельзя отвечать на вопросы")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        assumptions: List[Dict[str, Any]] = []
        merged = {k: str(v) for k, v in answers.items() if isinstance(v, str)}
        if skip:
            for q in p["questions"]:
                merged.setdefault(q["id"], "")
                if not merged[q["id"]].strip():
                    merged[q["id"]] = DEFAULTS[q["id"]]
                    assumptions.append({"field": q["id"], "question": q["label"], "value": DEFAULTS[q["id"]],
                                        "note": "Вопрос пропущен, принято по умолчанию. Проверьте."})
        else:
            merged.update({k: str(v) for k, v in params.items() if v not in (None, "")})
        req = apply_answers(req, merged)
        if not req.volume:
            raise ProjectError(422, "Не указан объём программы в часах")
        if req.template is None:
            req.template, req.template_reason = "dpp_pk", "Тип программы не указан, принят шаблон повышения квалификации."
        self.store.write(pid, "request.json", {"text": p["requestText"], **req.to_dict()})
        self.store.write(pid, "assumptions.json", assumptions)

        def change(q: Dict[str, Any]) -> None:
            q.update({"template": req.template, "templateReason": req.template_reason or q["templateReason"],
                      "params": _params(req), "constraints": _constraints(req), "answers": answers,
                      "clarifySkipped": skip, "stage": "skeleton"})
            self._running(q, "approve", 30)

        self._update(pid, change)
        self._spawn(pid, lambda: self._do_skeleton(pid, req, assumptions))
        return self._load(pid)

    def _do_skeleton(self, pid: str, req: Request, assumptions: List[Dict[str, Any]]) -> None:
        client = self.make_client(pid, "usage_skeleton")
        result = build_skeleton(client, req)
        if result.value is None:
            raise ProjectError(500, "Модель не вернула разбираемый каркас: " + "; ".join(result.errors))
        sk = result.value
        self.store.write(pid, "skeleton.json", sk.to_dict())
        self.store.write(pid, "run.json", {
            "request": req.to_dict(), "assumptions": assumptions, "ok": result.ok, "attempts": result.attempts,
            "notes": result.notes, "errors": result.errors, "skeleton": sk.to_dict(),
            "checks": check_skeleton(sk, req.volume, req.min_practice_hours).to_dict(), "projectId": pid})

        def change(p: Dict[str, Any]) -> None:
            p.update({"skeleton": sk.to_dict(), "stage": "approve", "running": False, "nextStage": None, "runningUntil": 0})
            self._add_usage(p, client)

        self._update(pid, change)

    def patch_skeleton(self, pid: str, skeleton: Dict[str, Any]) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] not in ("approve",) or p["running"]:
            raise ProjectError(409, "Каркас сейчас нельзя править")
        try:
            sk = Skeleton.from_dict(skeleton)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise ProjectError(422, f"Неверная структура каркаса: {e!r}")
        self.store.write(pid, "skeleton.json", sk.to_dict())
        run = self.store.read(pid, "run.json") or {}
        run["skeleton"] = sk.to_dict()
        self.store.write(pid, "run.json", run)
        project = self._update(pid, lambda q: q.update({"skeleton": sk.to_dict()}))
        return {"project": project, "checks": self.checks(pid)}

    def approve(self, pid: str, accept_issues: bool) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "approve" or p["running"] or not p["skeleton"]:
            raise ProjectError(409, "Каркас сейчас нельзя утвердить")
        sk = Skeleton.from_dict(p["skeleton"])
        errors = errors_of(check_skeleton(sk, p["params"]["volume"], p["constraints"].get("minPracticeHours")))
        if errors and not accept_issues:
            raise ProjectError(409, "Есть ошибки: подтвердите, что принимаете их")

        def change(q: Dict[str, Any]) -> None:
            q["knownIssues"] = [i.to_dict() for i in errors]
            q["stage"] = "kit"
            self._running(q, "check", 120)

        self._update(pid, change)
        self._spawn(pid, lambda: self._do_kit(pid, sk))
        return self._load(pid)

    def _do_kit(self, pid: str, sk: Skeleton) -> None:
        client = self.make_client(pid, "usage_kit")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        kit = build_assessment(client, sk, req)
        self.store.write(pid, "assessment.json", kit)
        run = self.store.read(pid, "run.json") or {}
        full = build_report(run, kit)
        self.store.write(pid, "report.json", full)

        def change(p: Dict[str, Any]) -> None:
            p["report"] = frontend_report(full, kit, sk, req.template or "dpp_pk")
            p.update({"stage": "check", "running": False, "nextStage": None, "runningUntil": 0})
            self._add_usage(p, client)

        self._update(pid, change)

    def retry(self, pid: str) -> Dict[str, Any]:
        """Повторяет упавший шаг: состояние проекта остаётся на этапе, где произошёл сбой."""
        p = self.get(pid)
        if p["running"] or not p.get("error"):
            raise ProjectError(409, "Повторять нечего: шаг не упал")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        if p["stage"] == "request":
            self._update(pid, lambda q: self._running(q, "clarify", 5))
            self._spawn(pid, lambda: self._do_intake(pid, p["requestText"]))
        elif p["stage"] == "skeleton":
            assumptions = self.store.read(pid, "assumptions.json") or []
            self._update(pid, lambda q: self._running(q, "approve", 30))
            self._spawn(pid, lambda: self._do_skeleton(pid, req, assumptions))
        elif p["stage"] == "kit" and p["skeleton"]:
            sk = Skeleton.from_dict(p["skeleton"])
            self._update(pid, lambda q: self._running(q, "check", 120))
            self._spawn(pid, lambda: self._do_kit(pid, sk))
        else:
            raise ProjectError(409, "Этот шаг нельзя повторить")
        return self._load(pid)

    def finish_check(self, pid: str) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "check" or p["running"]:
            raise ProjectError(409, "Проверка сейчас не ждёт решения")
        return self._update(pid, lambda q: q.update({"stage": "export"}))

    def set_source_decision(self, pid: str, source_id: str, decision: Optional[str]) -> Dict[str, Any]:
        if decision is not None and decision not in DECISIONS:
            raise ProjectError(422, "Неизвестное решение")

        def change(p: Dict[str, Any]) -> None:
            src = next((s for s in (p["report"] or {}).get("sources", []) if s["id"] == source_id), None)
            if src is None:
                raise ProjectError(404, "Источник не найден")
            if decision:
                src["decision"] = decision
            else:
                src.pop("decision", None)

        return self._update(pid, change)
