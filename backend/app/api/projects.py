"""Проекты по шагам для интерфейса: конечный автомат в форме frontend/src/domain/types.ts (Project).
Долгие шаги идут в фоновых потоках, интерфейс опрашивает GET /projects/{id}, пока running=true.
Состояние лежит в data/projects/{id}/project.json; request.json и run.json совместимы с /run, выгрузки и отчёт работают одинаково."""
from __future__ import annotations

import re
import shutil
import threading
import time
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional

from app.api.access import OWNER_FILE
from app.api.messages import budget_failure, gateway_failure, internal_failure
from app.api.regenerate import RegenerateMixin
from app.ingest import Reference
from app.config import get_settings
from app.llm import BudgetExceeded, Deadline, LLMClient, LLMError, StepTimeout
from app.logs import log
from app.models import Request, Skeleton
from app.pipeline.assessment import build_assessment
from app.pipeline.lectures import build_lectures, lecture_topics
from app.pipeline.context import build_context
from app.pipeline.literature import build_literature
from app.pipeline.workprogram import build_workprograms, refresh_workprogram
from app.models.request import ASKABLE_FIELDS
from app.pipeline.intake import MAX_VOLUME, QUESTIONS, apply_answers, build_questions, parse_request
from app.pipeline.run import DEFAULTS, references_meta
from app.normative import standards_view
from app.pipeline.profstandards import select_candidates
from app.pipeline.skeleton import build_skeleton
from app.provenance import apply_methodist_edits
from app.storage.files import atomic_write_text
from app.textsafe import clean_text
from app.storage.projects import CorruptFile, ProjectStore
from app.templates.registry import default_template_id
from app.validators import check_for_constraints, check_for_request, errors_of
from app.validators.patch import validate_skeleton_payload
from app.validators.report import build_report

MODULE_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")
SOURCE_RE = re.compile(r"src-(\d{1,3}|lit)")
DECISIONS = ("verified", "keep", "exclude")


class ProjectError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _volume_over_limit(raw: Any) -> bool:
    words = str(raw or "").split()
    digits = "".join(ch for ch in words[0] if ch.isdecimal()) if words else ""
    return bool(digits) and int(digits) > MAX_VOLUME


def _title(req: Request, text: str) -> str:
    return req.topic or (text.strip()[:60] or "Без названия")


def _params(req: Request) -> Dict[str, Any]:
    return {"volume": int(req.volume) if req.volume else 0, "form": req.form, "attestation": req.attestation,
            "audience": req.audience, "entryLevel": req.entry_level}


def _constraints(req: Request) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if req.min_practice_hours:
        out["minPracticeHours"] = req.min_practice_hours
    if req.attestation_hours:
        out["attestationHours"] = req.attestation_hours
    if req.self_study_only:
        out["selfStudyOnly"] = True
    for key, value in (("durationWeeks", req.duration_weeks), ("sessionsPerWeek", req.sessions_per_week), ("sessionHours", req.session_hours)):
        if value:
            out[key] = value
    return out


def frontend_report(full: Dict[str, Any], kit: Dict[str, Any], sk: Skeleton, template: str) -> Dict[str, Any]:
    """Отчёт в форме, которую ждёт экран проверки. Полный отчёт самопроверки лежит рядом в fullReport."""
    by_number = {i["number"]: i for i in full["checklist"]}
    items = by_number[4]["details"]["items"]
    sources = [{"id": f"src-{n}", "title": it["title"], "status": it["status"],
                "note": it.get("note") or "Агент не подтверждает акты: проверьте по первоисточнику."} for n, it in enumerate(items, 1)]
    if not any(it.get("kind") in ("web", "book") for it in items):
        sources.append({"id": "src-lit", "title": "Литература и интернет-ресурсы",
                        "note": "Литература не подобрана: раздел пуст и помечен для методиста.", "status": "missing"})
    cover = kit.get("coverage", {})
    covered = sum(1 for o in sk.outcomes if cover.get(o.id, 0) >= 2)
    sections = by_number[2]["details"]["sections"]
    return {"sources": sources, "assessmentCoverage": {"covered": covered, "total": len(sk.outcomes)},
            "templateSections": {"template": template, "filled": all(s["status"] == "filled" for s in sections)},
            "competencyMap": by_number[3]["details"].get("competencyMap"), "fullReport": full}


class ProjectService(RegenerateMixin):
    """Состояние проектов и фоновые шаги.
    Блокировки проекта живут в процессе: служба работает одним процессом uvicorn, несколько воркеров не поддерживаются."""

    def __init__(self, store: ProjectStore, make_client: Callable[[str, str], LLMClient], background: bool = True):
        self.store = store
        self.make_client = make_client
        self.background = background
        self._locks: Dict[str, threading.RLock] = {}
        self._guard = threading.Lock()
        self._active: set = set()
        self._heavy = threading.BoundedSemaphore(get_settings().max_heavy_steps)
        self.watchdog_errors = 0
        self.watchdog_last_sweep: Optional[float] = None
        self._watchdog_thread: Optional[threading.Thread] = None
        if background:
            self._watchdog_thread = threading.Thread(target=self._watchdog, name="watchdog", daemon=True)
            self._watchdog_thread.start()

    def _watchdog_once(self, passes: int) -> None:
        try:
            self.sweep()
            self.watchdog_last_sweep = time.time()
        except Exception:  # noqa: BLE001  сторож не должен падать
            self.watchdog_errors += 1
            log.exception("Сторож шагов: обход не выполнен")
        if passes % max(1, 3600 // get_settings().watchdog_period_s) == 0:
            try:
                self.purge_expired()
            except Exception:  # noqa: BLE001
                log.exception("Очистка по сроку хранения не выполнена")

    def _watchdog(self) -> None:
        passes = 0
        while True:
            time.sleep(get_settings().watchdog_period_s)
            passes += 1
            self._watchdog_once(passes)

    def _busy(self, pid: str) -> bool:
        with self._guard:
            return any(k == pid or k.startswith((pid + ":", pid + "#")) for k in self._active)

    def purge_expired(self, now: Optional[float] = None) -> Dict[str, int]:
        """Удаляет то, у чего вышел срок хранения: тексты материалов, проекты (если срок задан), кэш ответов."""
        st = get_settings()
        now = time.time() if now is None else now
        counts = {"texts": 0, "projects": 0, "cache": 0}
        root = self.store.root
        if root.is_dir():
            text_limit = now - st.reference_text_ttl_hours * 3600
            for txt in root.glob("*/references/*.txt"):
                if txt.stat().st_mtime < text_limit:
                    txt.unlink(missing_ok=True)
                    counts["texts"] += 1
            if st.data_retention_days > 0:
                project_limit = now - st.data_retention_days * 86400
                for d in root.iterdir():
                    if not d.is_dir() or not self.store.valid_id(d.name) or self._busy(d.name):
                        continue
                    newest = max((f.stat().st_mtime for f in d.rglob("*") if f.is_file()), default=d.stat().st_mtime)
                    if newest < project_limit:
                        with self._lock(d.name):
                            shutil.rmtree(d, ignore_errors=True)
                        with self._guard:
                            self._locks.pop(d.name, None)
                        counts["projects"] += 1
        cache = root.parent / "llm_cache"
        if cache.is_dir():
            cache_limit = now - st.llm_cache_ttl_hours * 3600
            for f in cache.glob("*.json"):
                if f.stat().st_mtime < cache_limit:
                    f.unlink(missing_ok=True)
                    counts["cache"] += 1
        if any(counts.values()):
            log.info("Удалено по сроку хранения: тексты материалов %d, проекты %d, кэш %d",
                     counts["texts"], counts["projects"], counts["cache"])
        return counts

    def delete(self, pid: str) -> None:
        if not self.store.valid_id(pid) or not (self.store.root / pid).is_dir():
            raise ProjectError(404, "Проект не найден")
        p = self.store.read(pid, "project.json") or {}
        lectures_running = any(st.get("status") == "running" for st in (p.get("lectures") or {}).values())
        if p.get("running") or (p.get("regen") or {}).get("status") == "running" or lectures_running or self._busy(pid):
            raise ProjectError(409, "Сейчас идёт работа над программой, дождитесь окончания")
        with self._lock(pid):
            shutil.rmtree(self.store.root / pid)
        with self._guard:
            self._locks.pop(pid, None)

    def sweep(self) -> None:
        """Переводит в «ошибку» шаги, у которых срок вышел больше минуты назад: поток мог зависнуть внутри вызова модели."""
        now = time.time() * 1000
        grace = get_settings().watchdog_grace_s * 1000
        with self._guard:
            keys = list(self._active)
        for key in keys:
            pid, _, module_id = key.partition(":")
            try:
                p = self._load(pid)
            except ProjectError:
                continue
            if module_id:
                st = (p.get("lectures") or {}).get(module_id) or {}
                if st.get("status") == "running" and st.get("deadline") and now > st["deadline"] + grace:
                    self._lecture_state(pid, module_id, {"status": "error", "error": "Лекции не уложились во время и остановлены. Создайте их ещё раз."})
            elif p.get("running") and p.get("deadline") and now > p["deadline"] + grace:
                self._fail(pid, "Шаг не уложился во время и остановлен. Готовая часть сохранена, можно повторить.")

    def claim(self, key: str) -> bool:
        """Помечает работу как идущую; False, если с таким ключом уже что-то выполняется."""
        with self._guard:
            if key in self._active:
                return False
            self._active.add(key)
            return True

    def release(self, key: str) -> None:
        with self._guard:
            self._active.discard(key)

    @contextmanager
    def heavy_slot(self, pid: Optional[str] = None, module_id: Optional[str] = None, timeout: float = 0) -> Iterator[None]:
        """Не больше MAX_HEAVY_STEPS тяжёлых шагов сразу. Ожидающий шаг виден как queued, срок отсчитывается с выхода из очереди."""
        waited = not self._heavy.acquire(blocking=False)
        if waited:
            self._mark_queued(pid, module_id, True, 0)
            self._heavy.acquire()
            self._mark_queued(pid, module_id, False, timeout)
        try:
            yield
        finally:
            self._heavy.release()

    def _mark_queued(self, pid: Optional[str], module_id: Optional[str], queued: bool, timeout: float) -> None:
        if not pid:
            return
        now = time.time()

        def change(p: Dict[str, Any]) -> None:
            if module_id:
                st = (p.get("lectures") or {}).get(module_id)
                if st is not None:
                    st["queued"] = queued
                    if not queued and timeout:
                        st["deadline"] = int((now + timeout) * 1000)
                return
            p["queued"] = queued
            if not queued and timeout and p.get("running"):
                p["startedAt"], p["deadline"] = int(now * 1000), int((now + timeout) * 1000)

        try:
            self._update(pid, change)
        except ProjectError:
            log.info("Проект %s удалён, пока шаг ждал очереди", pid)

    def _lock(self, pid: str) -> threading.RLock:
        with self._guard:
            return self._locks.setdefault(pid, threading.RLock())

    def _load(self, pid: str) -> Dict[str, Any]:
        if not self.store.valid_id(pid):
            raise ProjectError(404, "Проект не найден")
        p = self.store.read(pid, "project.json")
        if p is None:
            raise ProjectError(404, "Проект не найден")
        return p

    def _update(self, pid: str, change: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        with self._lock(pid):
            p = self._load(pid)
            change(p)
            p["version"] = int(p.get("version") or 0) + 1
            self.store.write(pid, "project.json", p)
            return p

    def _spawn(self, pid: str, fn: Callable[[], None]) -> None:
        def runner() -> None:
            try:
                fn()
            except BudgetExceeded as e:
                self._fail(pid, budget_failure())
            except StepTimeout as e:
                self._fail(pid, str(e))
            except LLMError as e:
                self._fail(pid, gateway_failure(e, "step"))
            except ProjectError as e:
                self._fail(pid, e.message)
            except Exception as e:  # noqa: BLE001  шаг не должен оставить проект в состоянии «выполняется»
                self._fail(pid, internal_failure(e, "step"))
            finally:
                self.release(pid)

        with self._guard:
            self._active.add(pid)
        if self.background:
            threading.Thread(target=runner, daemon=True).start()
        else:
            runner()

    def _fail(self, pid: str, message: str) -> None:
        def change(p: Dict[str, Any]) -> None:
            p["running"], p["nextStage"], p["runningUntil"], p["error"] = False, None, 0, message
            p["queued"] = False
            p["progress"] = None

        self._update(pid, change)

    def _progress(self, pid: str, done: int, total: int, kind: str) -> None:
        if kind == "module":
            label = f"Тесты и задания: {done} из {total} модулей"
        elif kind == "lectures":
            label = "Лекции и слайды первого модуля"
        else:
            label = "Рабочие программы и литература"
        try:
            self._update(pid, lambda p: p.update({"progress": {"done": done, "total": total, "label": label}}))
        except ProjectError:
            pass

    @staticmethod
    def _record_step(p: Dict[str, Any], step: str, label: str, client: LLMClient, started: float) -> None:
        """Прибавляет расход клиента к итогам проекта и записывает шаг: время, вызовы, токены, рубли."""
        t = client.usage.summary()["total"]
        u = p["usage"]
        u["tokensIn"] += t["prompt_tokens"]
        u["tokensOut"] += t["completion_tokens"]
        u["rub"] = round(u["rub"] + t["cost_rub"], 4)
        p.setdefault("steps", []).append({
            "step": step, "label": label, "startedAt": int(started * 1000), "seconds": round(max(0.0, time.time() - started), 1),
            "calls": t["calls"], "tokensIn": t["prompt_tokens"], "tokensOut": t["completion_tokens"], "rub": round(t["cost_rub"], 4)})

    @staticmethod
    def _milestone(p: Dict[str, Any], name: str) -> None:
        p.setdefault("milestones", {})[name] = int(time.time() * 1000)

    def _running(self, p: Dict[str, Any], next_stage: str, seconds: float, timeout: float) -> None:
        now = time.time()
        p["running"], p["nextStage"], p["runningUntil"], p["error"] = True, next_stage, int((now + seconds) * 1000), None
        p["startedAt"], p["deadline"] = int(now * 1000), int((now + timeout) * 1000)

    @staticmethod
    def _armed(client: LLMClient, seconds: float, label: str) -> Deadline:
        client.deadline = Deadline(seconds, label)
        return client.deadline

    # --- чтение ---------------------------------------------------------------------------------

    def get(self, pid: str) -> Dict[str, Any]:
        p = self._load(pid)
        if p["running"] and pid not in self._active:
            self._fail(pid, "Шаг прерван: сервис перезапускался. Повторите действие.")
            p = self._load(pid)
        if (p.get("regen") or {}).get("status") == "running" and f"{pid}#regen" not in self._active:
            self._update(pid, lambda q: q["regen"].update({"status": "error", "error": "Шаг прерван: сервис перезапускался. Повторите действие."}))
            p = self._load(pid)
        for mid, st in (p.get("lectures") or {}).items():
            if st["status"] == "running" and f"{pid}:{mid}" not in self._active:
                self._lecture_state(pid, mid, {"status": "error", "error": "Шаг прерван: сервис перезапускался. Создайте лекции ещё раз."})
                p = self._load(pid)
        return p

    def list(self) -> List[Dict[str, Any]]:
        items = []
        for pid in self.store.ids_with("project.json"):
            try:
                items.append(self.get(pid))
            except (CorruptFile, ProjectError) as e:
                log.error("Проект %s пропущен в списке: %s", pid, e)
        return sorted(items, key=lambda p: p["createdAt"], reverse=True)

    def checks(self, pid: str) -> Optional[Dict[str, Any]]:
        p = self.get(pid)
        if not p["skeleton"]:
            return None
        return check_for_constraints(Skeleton.from_dict(p["skeleton"]), p["params"]["volume"], p["constraints"]).to_dict()

    # --- шаги -----------------------------------------------------------------------------------

    def _save_references(self, pid: str, refs: List[Reference]) -> List[Dict[str, Any]]:
        """Исходные файлы не хранятся. Извлечённый текст references/<n>.txt живёт до конца приёма запроса,
        для проверки копирования остаётся отпечаток references/<n>.fp.json."""
        meta = references_meta(refs)
        if refs:
            folder = self.store.references_dir(pid)
            for n, r in enumerate(refs, 1):
                atomic_write_text(folder / f"{n}.txt", r.text)
            self.store.write_reference_prints(pid, [r.text for r in refs])
        self.store.write(pid, "references.json", meta)
        return meta

    def _load_references(self, pid: str) -> List[Reference]:
        meta = self.store.read(pid, "references.json") or []
        refs: List[Reference] = []
        for n, m in enumerate(meta, 1):
            path = self.store.root / pid / "references" / f"{n}.txt"
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
            refs.append(Reference(name=m["name"], kind=m.get("kind", ""), text=text, pages=m.get("pages"),
                                  warnings=list(m.get("warnings", [])), standards=list(m.get("standards", []))))
        return refs

    def create(self, text: str, references: List[Reference], owner: Optional[str] = None) -> Dict[str, Any]:
        text = clean_text(text)
        if not text:
            raise ProjectError(422, "Пустой запрос")
        limit = get_settings().max_request_chars
        if len(text) > limit:
            raise ProjectError(413, f"Запрос длиннее {limit} знаков: сократите текст, подробности приложите файлом.")
        max_files = get_settings().max_reference_files
        if len(references) > max_files:
            raise ProjectError(413, f"Можно приложить не больше {max_files} файлов.")
        pid = self.store.new_id()
        if owner:
            self.store.write(pid, OWNER_FILE, {"owner": owner})
        meta = self._save_references(pid, references)
        p = {"id": pid, "title": text[:60], "createdAt": int(time.time() * 1000), "scenario": "",
             "requestText": text, "references": meta, "paramSources": {}, "paramNotes": [], "template": None, "templateReason": "",
             "params": {"volume": 0, "form": "", "attestation": "", "audience": "", "entryLevel": ""},
             "constraints": {}, "questions": [], "answers": {}, "clarifySkipped": False, "skeleton": None,
             "knownIssues": [], "stage": "request", "running": False, "runningUntil": 0, "nextStage": None,
             "report": None, "usage": {"tokensIn": 0, "tokensOut": 0, "rub": 0}, "steps": [], "milestones": {}, "error": None,
             "version": 1, "progress": None}
        self._running(p, "clarify", 5, get_settings().step_timeout_intake)
        self.store.write(pid, "project.json", p)
        self._spawn(pid, lambda: self._do_intake(pid, text))
        return self._load(pid)

    def _do_intake(self, pid: str, text: str) -> None:
        started = time.time()
        client = self.make_client(pid, "intake")
        self._armed(client, get_settings().step_timeout_intake, "Приём запроса")
        refs = self._load_references(pid)
        req = parse_request(client, text, refs)
        self.store.write(pid, "request.json", {"text": text, **req.to_dict()})

        def change(p: Dict[str, Any]) -> None:
            names = ", ".join(r.name for r in refs)
            p.update({"paramSources": {f: names for f in req.param_sources}, "title": _title(req, text), "template": req.template, "templateReason": req.template_reason,
                      "params": _params(req), "constraints": _constraints(req), "paramNotes": req.parse_notes,
                      "questions": build_questions(req), "stage": "clarify", "running": False,
                      "nextStage": None, "runningUntil": 0})
            self._record_step(p, "intake", "Приём запроса", client, started)

        self._update(pid, change)
        if refs:
            self.store.delete_reference_texts(pid)
            meta = self.store.read(pid, "references.json") or []
            self.store.write(pid, "references.json", [{**m, "textStored": False} for m in meta])

    @staticmethod
    def _clean_answers(raw: Dict[str, Any]) -> Dict[str, str]:
        """Только поля из ASKABLE_FIELDS, значения очищены и не длиннее MAX_ANSWER_CHARS."""
        limit = get_settings().max_answer_chars
        out: Dict[str, str] = {}
        for key, value in raw.items():
            if key not in ASKABLE_FIELDS or not isinstance(value, str):
                continue
            value = clean_text(value)
            if len(value) > limit:
                raise ProjectError(422, f"Ответ на вопрос «{QUESTIONS[key]['label']}» длиннее {limit} знаков")
            out[key] = value
        return out

    def submit_answers(self, pid: str, params: Dict[str, Any], answers: Dict[str, str], skip: bool) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "clarify" or p["running"]:
            raise ProjectError(409, "Сейчас нельзя отвечать на вопросы")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        assumptions: List[Dict[str, Any]] = []
        answers = self._clean_answers(answers)
        merged = dict(answers)
        if skip:
            for q in p["questions"]:
                merged.setdefault(q["id"], "")
                if not merged[q["id"]].strip():
                    merged[q["id"]] = DEFAULTS[q["id"]]
                    assumptions.append({"field": q["id"], "question": q["label"], "value": DEFAULTS[q["id"]],
                                        "note": "Вопрос пропущен, принято по умолчанию. Проверьте."})
        else:
            merged.update(self._clean_answers({k: str(v) for k, v in params.items() if v not in (None, "")}))
        req = apply_answers(req, merged)
        if _volume_over_limit(merged.get("volume")):
            raise ProjectError(422, f"Объём больше {MAX_VOLUME} часов не поддерживается: проверьте число")
        if not req.volume:
            raise ProjectError(422, "Не указан объём программы в часах")
        if req.template is None:
            req.template, req.template_reason = default_template_id(), "Тип программы не указан, принят шаблон повышения квалификации."
        self.store.write(pid, "request.json", {"text": p["requestText"], **req.to_dict()})
        self.store.write(pid, "assumptions.json", assumptions)

        def change(q: Dict[str, Any]) -> None:
            q.update({"template": req.template, "templateReason": req.template_reason or q["templateReason"],
                      "params": _params(req), "constraints": _constraints(req), "answers": answers,
                      "clarifySkipped": skip, "stage": "skeleton"})
            self._running(q, "approve", 30, get_settings().step_timeout_skeleton)

        self._update(pid, change)
        self._spawn(pid, lambda: self._do_skeleton(pid, req, assumptions))
        return self._load(pid)

    def _do_skeleton(self, pid: str, req: Request, assumptions: List[Dict[str, Any]]) -> None:
        started = time.time()
        client = self.make_client(pid, "skeleton")
        self._armed(client, get_settings().step_timeout_skeleton, "Построение каркаса")
        req.profstandard_candidates = select_candidates(req, self.store.read(pid, "references.json") or [])
        result = build_skeleton(client, req)
        if result.value is None:
            raise ProjectError(500, "Агент не смог составить каркас: ответ не удалось разобрать. Повторите шаг.")
        sk = result.value
        self.store.write(pid, "skeleton.json", sk.to_dict())
        self.store.write(pid, "skeleton_agent.json", sk.to_dict())
        self.store.write(pid, "run.json", {
            "request": req.to_dict(), "assumptions": assumptions, "ok": result.ok, "attempts": result.attempts,
            "notes": result.notes, "errors": result.errors, "skeleton": sk.to_dict(),
            "checks": check_for_request(sk, req).to_dict(), "projectId": pid,
            "references": self.store.read(pid, "references.json") or []})

        def change(p: Dict[str, Any]) -> None:
            p.update({"skeleton": sk.to_dict(), "stage": "approve", "running": False, "nextStage": None, "runningUntil": 0,
                      "profstandards": standards_view(sk, req)})
            self._record_step(p, "skeleton", "Каркас", client, started)
            self._milestone(p, "skeletonReadyAt")

        self._update(pid, change)

    def patch_skeleton(self, pid: str, skeleton: Dict[str, Any]) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] not in ("approve",) or p["running"]:
            raise ProjectError(409, "Каркас сейчас нельзя править")
        problem = validate_skeleton_payload(skeleton)
        if problem:
            raise ProjectError(422, problem)
        try:
            sk = Skeleton.from_dict(skeleton)
        except KeyError as e:
            raise ProjectError(422, f"В каркасе не хватает поля «{e.args[0]}»")
        except (TypeError, ValueError, AttributeError):
            raise ProjectError(422, "Каркас не удалось прочитать: проверьте, что все поля заполнены")
        with self._lock(pid):
            if p.get("skeleton"):
                apply_methodist_edits(Skeleton.from_dict(p["skeleton"]), sk)
            self.store.write(pid, "skeleton.json", sk.to_dict())
            run = self.store.read(pid, "run.json") or {}
            run["skeleton"] = sk.to_dict()
            self.store.write(pid, "run.json", run)
            project = self._update(pid, lambda q: q.update({"skeleton": sk.to_dict()}))
        return {"project": project, "checks": self.checks(pid)}

    def reset_skeleton(self, pid: str) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "approve" or p["running"]:
            raise ProjectError(409, "Каркас сейчас нельзя вернуть к варианту агента")
        original = self.store.read(pid, "skeleton_agent.json")
        if not original:
            raise ProjectError(404, "Вариант агента не сохранён")
        with self._lock(pid):
            self.store.write(pid, "skeleton.json", original)
            run = self.store.read(pid, "run.json") or {}
            run["skeleton"] = original
            self.store.write(pid, "run.json", run)
            project = self._update(pid, lambda q: q.update({"skeleton": original}))
        return {"project": project, "checks": self.checks(pid)}

    def approve(self, pid: str, accept_issues: bool) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "approve" or p["running"] or not p["skeleton"]:
            raise ProjectError(409, "Каркас сейчас нельзя утвердить")
        sk = Skeleton.from_dict(p["skeleton"])
        errors = errors_of(check_for_constraints(sk, p["params"]["volume"], p["constraints"]))
        if errors and not accept_issues:
            raise ProjectError(409, "Есть ошибки: подтвердите, что принимаете их")

        def change(q: Dict[str, Any]) -> None:
            q["knownIssues"] = [i.to_dict() for i in errors]
            self._milestone(q, "approvedAt")
            q["stage"] = "kit"
            self._running(q, "check", 120, self._kit_timeout())

        self._update(pid, change)
        self._spawn(pid, lambda: self._do_kit(pid, sk))
        return self._load(pid)

    @staticmethod
    def _kit_timeout() -> float:
        st = get_settings()
        return st.step_timeout_kit + st.step_timeout_lectures

    def _do_kit(self, pid: str, sk: Skeleton) -> None:
        with self.heavy_slot(pid, timeout=self._kit_timeout()):
            self._do_kit_slot(pid, sk)

    def _do_kit_slot(self, pid: str, sk: Skeleton) -> None:
        started = time.time()
        client = self.make_client(pid, "kit")
        deadline = self._armed(client, get_settings().step_timeout_kit, "Создание тестов и заданий")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        self._progress(pid, 0, len(sk.modules), "module")
        kit = build_assessment(client, sk, req, on_progress=lambda done, total: self._progress(pid, done, total, "module"))
        with self._lock(pid):
            self.store.write(pid, "assessment.json", kit)
        self._update(pid, lambda p: self._record_step(p, "kit", "Тесты и задания", client, started))
        if kit.get("timedOut"):
            raise StepTimeout(deadline.message())
        first = next((m.id for m in sk.modules if lecture_topics(sk, m.id)), None)
        if first:
            self._progress(pid, 0, 1, "lectures")
            # сбой лекций не роняет комплект: ошибка видна у модуля, остальное сохраняется
            self._run_lectures(pid, sk, req, first)
        self._add_extras(pid, sk, req, kit, deadline)
        run = self.store.read(pid, "run.json") or {}
        full = build_report(run, kit, self.store.read_lectures(pid), self.store.read_reference_prints(pid))
        self.store.write(pid, "report.json", full)

        def change(p: Dict[str, Any]) -> None:
            p["report"] = frontend_report(full, kit, sk, req.template or default_template_id())
            p.update({"stage": "check", "running": False, "queued": False, "nextStage": None, "runningUntil": 0, "progress": None})
            self._milestone(p, "kitReadyAt")
            p["milestones"].pop("checkedAt", None)

        self._update(pid, change)

    def _add_extras(self, pid: str, sk: Skeleton, req: Request, kit: Dict[str, Any], kit_deadline: Deadline) -> None:
        """Рабочие программы модулей, литература, аннотация и оборудование. Сбой или остановка по времени не роняют комплект: раздел остаётся пустым для методиста."""
        if not get_settings().extras_enabled:
            return
        started = time.time()
        client = self.make_client(pid, "extras")
        self._armed(client, max(1.0, kit_deadline.until - started), "Рабочие программы и литература")
        errors: List[Dict[str, str]] = []
        parts = (
            ("workprograms", "Рабочие программы", lambda: build_workprograms(client, sk, req, kit, self.store.read_lectures(pid))),
            ("literature", "Литература", lambda: build_literature(client, sk, req)),
            ("context", "Аннотация и оборудование", lambda: build_context(client, sk, req)),
        )
        for index, (part, title, build) in enumerate(parts):
            self._progress(pid, index, len(parts), "extras")
            try:
                kit[part] = build()
                if kit[part] is None:
                    errors.append({"part": part, "message": f"{title} не собраны: текст не прошёл проверку. Раздел остался для методиста."})
            except BudgetExceeded:
                errors.append({"part": part, "message": f"{title} не собраны: исчерпан дневной лимит. Комплект сохранён, раздел остался для методиста."})
            except StepTimeout:
                errors.append({"part": part, "message": f"{title} не собраны: не уложились во время. Комплект сохранён, раздел остался для методиста."})
            except Exception as e:  # noqa: BLE001
                errors.append({"part": part, "message": internal_failure(e, f"extras:{part}")})
        if errors:
            kit["extrasErrors"] = errors
        with self._lock(pid):
            self.store.write(pid, "assessment.json", kit)
        self._update(pid, lambda p: self._record_step(p, "extras", "Рабочие программы и литература", client, started))

    # --- лекции ---------------------------------------------------------------------------------

    def _lecture_state(self, pid: str, module_id: str, state: Dict[str, Any]) -> None:
        def change(p: Dict[str, Any]) -> None:
            p.setdefault("lectures", {})[module_id] = state

        self._update(pid, change)

    def _run_lectures(self, pid: str, sk: Skeleton, req: Request, module_id: str) -> None:
        """Создаёт лекции модуля и записывает итог в проект. Ошибки не пробрасываются: они становятся состоянием модуля."""
        started = time.time()
        client = self.make_client(pid, f"lectures_{module_id}")
        self._armed(client, get_settings().step_timeout_lectures, "Создание лекций")
        number = next((i for i, m in enumerate(sk.modules, 1) if m.id == module_id), 0)
        label = f"Лекции модуля {number}"
        try:
            result = build_lectures(client, sk, req, module_id)
        except BudgetExceeded as e:
            self._lecture_state(pid, module_id, {"status": "error", "error": budget_failure()})
            return
        except StepTimeout as e:
            self._lecture_state(pid, module_id, {"status": "error", "error": str(e)})
            return
        except LLMError as e:
            self._lecture_state(pid, module_id, {"status": "error", "error": gateway_failure(e, "lectures")})
            return
        except Exception as e:  # noqa: BLE001
            self._lecture_state(pid, module_id, {"status": "error", "error": internal_failure(e, "lectures")})
            return
        result["usage"] = client.usage.summary()["total"]
        if result["lectures"]:
            with self._lock(pid):
                self.store.write(pid, f"lectures_{module_id}.json", result)
                kit = self.store.read(pid, "assessment.json")
                if kit and kit.get("workprograms"):
                    refresh_workprogram(kit["workprograms"], module_id, None, result)
                    self.store.write(pid, "assessment.json", kit)
        state = {"status": "done" if result["lectures"] else "error", "ok": result["ok"], "topics": len(result["lectures"]),
                 "slides": sum(len(l["slides"]) for l in result["lectures"]),
                 "error": None if result["ok"] else "; ".join(result["errors"][:3])}

        def change(p: Dict[str, Any]) -> None:
            p.setdefault("lectures", {})[module_id] = state
            self._record_step(p, f"lectures:{module_id}", label, client, started)

        self._update(pid, change)

    def create_lectures(self, pid: str, module_id: str) -> Dict[str, Any]:
        p = self.get(pid)
        if not MODULE_RE.fullmatch(module_id or ""):
            raise ProjectError(422, "Неверный идентификатор модуля")
        if p["stage"] not in ("check", "export") or p["running"] or not p["skeleton"]:
            raise ProjectError(409, "Лекции можно создавать, когда комплект готов")
        sk = Skeleton.from_dict(p["skeleton"])
        if not any(m.id == module_id for m in sk.modules):
            raise ProjectError(404, "Модуль не найден")
        if not lecture_topics(sk, module_id):
            raise ProjectError(422, "В темах этого модуля нет лекционных часов, планы лекций не нужны")
        key = f"{pid}:{module_id}"
        if not self.claim(key):
            raise ProjectError(409, "Лекции этого модуля уже создаются, дождитесь окончания")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        self._lecture_state(pid, module_id, {"status": "running", "error": None,
                                             "deadline": int((time.time() + get_settings().step_timeout_lectures) * 1000)})

        def job() -> None:
            try:
                with self.heavy_slot(pid, module_id, get_settings().step_timeout_lectures):
                    self._run_lectures(pid, sk, req, module_id)
                self._refresh_report(pid, sk, req)
            except Exception as e:  # noqa: BLE001
                self._lecture_state(pid, module_id, {"status": "error", "error": internal_failure(e, "create_lectures")})
            finally:
                self.release(key)

        if self.background:
            threading.Thread(target=job, daemon=True).start()
        else:
            job()
        return self._load(pid)

    def _refresh_report(self, pid: str, sk: Skeleton, req: Request) -> None:
        """Отчёт зависит от лекций: после нового модуля пересобираем его и обновляем сводку на экране проверки."""
        kit = self.store.read(pid, "assessment.json")
        run = self.store.read(pid, "run.json")
        if kit is None or run is None:
            return
        full = build_report(run, kit, self.store.read_lectures(pid), self.store.read_reference_prints(pid))
        self.store.write(pid, "report.json", full)

        def change(p: Dict[str, Any]) -> None:
            old = p.get("report") or {}
            report = frontend_report(full, kit, sk, req.template or default_template_id())
            report["sources"] = old.get("sources", report["sources"])  # решения методиста по источникам не теряются
            p["report"] = report

        self._update(pid, change)

    def retry(self, pid: str) -> Dict[str, Any]:
        """Повторяет упавший шаг: состояние проекта остаётся на этапе, где произошёл сбой."""
        p = self.get(pid)
        if p["running"] or not p.get("error"):
            raise ProjectError(409, "Повторять нечего: шаг не упал")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        if p["stage"] == "request":
            self._update(pid, lambda q: self._running(q, "clarify", 5, get_settings().step_timeout_intake))
            self._spawn(pid, lambda: self._do_intake(pid, p["requestText"]))
        elif p["stage"] == "skeleton":
            assumptions = self.store.read(pid, "assumptions.json") or []
            self._update(pid, lambda q: self._running(q, "approve", 30, get_settings().step_timeout_skeleton))
            self._spawn(pid, lambda: self._do_skeleton(pid, req, assumptions))
        elif p["stage"] == "kit" and p["skeleton"]:
            sk = Skeleton.from_dict(p["skeleton"])
            self._update(pid, lambda q: self._running(q, "check", 120, self._kit_timeout()))
            self._spawn(pid, lambda: self._do_kit(pid, sk))
        else:
            raise ProjectError(409, "Этот шаг нельзя повторить")
        return self._load(pid)

    def finish_check(self, pid: str) -> Dict[str, Any]:
        p = self.get(pid)
        if p["stage"] != "check" or p["running"]:
            raise ProjectError(409, "Проверка сейчас не ждёт решения")
        def change(q: Dict[str, Any]) -> None:
            q["stage"] = "export"
            self._milestone(q, "checkedAt")

        return self._update(pid, change)

    def set_source_decision(self, pid: str, source_id: str, decision: Optional[str]) -> Dict[str, Any]:
        if decision is not None and decision not in DECISIONS:
            raise ProjectError(422, "Неизвестное решение")
        if not SOURCE_RE.fullmatch(source_id or ""):
            raise ProjectError(404, "Источник не найден")

        def change(p: Dict[str, Any]) -> None:
            src = next((s for s in (p["report"] or {}).get("sources", []) if s["id"] == source_id), None)
            if src is None:
                raise ProjectError(404, "Источник не найден")
            if decision:
                src["decision"] = decision
            else:
                src.pop("decision", None)

        return self._update(pid, change)
