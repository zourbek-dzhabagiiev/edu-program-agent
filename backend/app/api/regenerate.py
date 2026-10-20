"""Точечная перегенерация и откат одной части комплекта: тесты модуля, одно задание, лекции модуля.
Остальные части не меняются. Прежняя версия лежит в history/<вид>_<id>_<n>.json."""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Dict, Optional

from app.api.messages import budget_failure, gateway_failure, internal_failure
from app.config import get_settings
from app.llm import BudgetExceeded, LLMError, StepTimeout
from app.models import Request, Skeleton
from app.pipeline.assessment import _module_outcomes, _task_entry, assemble_kit, build_module_assessment, build_task
from app.pipeline.comment import MAX_COMMENT
from app.pipeline.lectures import build_lectures, lecture_topics
from app.pipeline.workprogram import refresh_workprogram
from app.storage.files import atomic_write_json
from app.textsafe import clean_text
from app.validators.assessment import question_edit_errors, task_edit_errors

KINDS = ("module_tests", "task", "lectures")
_ID = r"[A-Za-z0-9_-]{1,40}"
PART_ID = {"module_tests": _ID, "lectures": _ID, "task": _ID + r"-z\d{1,3}", "question": _ID + r"-q\d{1,3}"}


def valid_part(kind: str, tid: str) -> bool:
    return kind in PART_ID and isinstance(tid, str) and re.fullmatch(PART_ID[kind], tid) is not None

REVERT_KINDS = KINDS + ("question",)
QUESTION_FIELDS = ("text", "options", "answer", "outcomeId", "difficulty")
MODULE_TEST_KEYS = ("questions", "quarantined", "reviewed", "flagged", "errors", "attempts", "repaired")


class RegenerateMixin:
    """Подмешивается в ProjectService; использует его store, _update, claim, heavy_slot и т. д."""

    # --- поиск и замена части ----------------------------------------------------------------

    @staticmethod
    def _module_id(kind: str, tid: str) -> str:
        if kind == "task":
            return tid.rsplit("-z", 1)[0]
        if kind == "question":
            return tid.rsplit("-q", 1)[0]
        return tid

    @staticmethod
    def _find_question(m: Dict[str, Any], tid: str):
        for where in ("questions", "quarantined"):
            for x in m.get(where, []):
                if x["id"] == tid:
                    return where, x
        return None, None

    def _part(self, pid: str, kit: Optional[Dict[str, Any]], kind: str, tid: str) -> Dict[str, Any]:
        from app.api.projects import ProjectError
        if kind in ("module_tests", "task", "question"):
            if not kit:
                raise ProjectError(404, "Тесты и задания ещё не созданы")
            mid = self._module_id(kind, tid)
            m = next((x for x in kit["modules"] if x["moduleId"] == mid), None)
            if m is None:
                raise ProjectError(404, "Часть комплекта не найдена")
            if kind == "module_tests":
                return {k: m[k] for k in MODULE_TEST_KEYS if k in m}
            if kind == "question":
                _, found = self._find_question(m, tid)
                if found is None:
                    raise ProjectError(404, "Вопрос не найден")
                return found
            t = next((x for x in m["tasks"] if x["id"] == tid), None)
            if t is None:
                raise ProjectError(404, "Задание не найдено")
            return t
        data = self.store.read(pid, f"lectures_{tid}.json")
        if data is None:
            raise ProjectError(404, "Лекции этого модуля ещё не созданы")
        return data

    def _history_dir(self, pid: str):
        d = self.store.dir(pid) / "history"
        d.mkdir(mode=0o700, exist_ok=True)
        return d

    def _save_history(self, pid: str, kind: str, tid: str, part: Dict[str, Any]) -> int:
        d = self._history_dir(pid)
        prefix = f"{kind}_{tid}_"
        with self._lock(pid):
            used = [int(f.stem[len(prefix):]) for f in d.glob(f"{prefix}*.json") if f.stem[len(prefix):].isdigit()]
            n = max(used, default=0) + 1
            atomic_write_json(d / f"{prefix}{n}.json", {"kind": kind, "id": tid, "part": part, "at": int(time.time() * 1000)})
        return n

    def _swap(self, pid: str, sk: Skeleton, req: Request, kind: str, tid: str, new: Dict[str, Any], op: str, comment: str = "",
              usage_client=None, started: float = 0.0) -> None:
        with self._lock(pid):
            old = self._part(pid, self.store.read(pid, "assessment.json"), kind, tid)
            version = self._save_history(pid, kind, tid, old)
            state: Optional[Dict[str, Any]] = None
            if kind == "lectures":
                self.store.write(pid, f"lectures_{tid}.json", new)
                kit = self.store.read(pid, "assessment.json")
                if kit and "workprograms" in kit:
                    refresh_workprogram(kit["workprograms"], tid, None, new)
                    self.store.write(pid, "assessment.json", kit)
                state = {"status": "done", "ok": new.get("ok", True), "topics": len(new["lectures"]),
                         "slides": sum(len(l["slides"]) for l in new["lectures"]),
                         "error": None if new.get("ok", True) else "; ".join(new.get("errors", [])[:3])}
            else:
                kit = self.store.read(pid, "assessment.json")
                m = next(x for x in kit["modules"] if x["moduleId"] == self._module_id(kind, tid))
                if kind == "module_tests":
                    for k in MODULE_TEST_KEYS:
                        m.pop(k, None)
                    m.update(new)
                elif kind == "question":
                    for where in ("questions", "quarantined"):
                        m[where] = [x for x in m.get(where, []) if x["id"] != tid]
                    dest = "quarantined" if new.get("excludedBy") else "questions"
                    m.setdefault(dest, []).append(new)
                    m[dest].sort(key=lambda x: int(re.search(r"(\d+)$", x["id"]).group(1)))
                else:
                    m["tasks"] = [new if t["id"] == tid else t for t in m["tasks"]]
                extras = {k: kit[k] for k in ("workprograms", "literature", "extrasErrors") if k in kit}
                kit = assemble_kit(sk, req, kit["modules"], kit.get("attestation"))
                kit.update(extras)
                refresh_workprogram(kit.get("workprograms"), m["moduleId"], m)
                self.store.write(pid, "assessment.json", kit)
        def change(p: Dict[str, Any]) -> None:
            if state is not None:
                p.setdefault("lectures", {})[tid] = state
            p.setdefault("edits", []).append({"op": op, "kind": kind, "id": tid, "comment": comment, "version": version,
                                              "at": int(time.time() * 1000)})
            p["regen"] = None
            if usage_client is not None:
                self._record_step(p, "regen", "Переделка части", usage_client, started)

        self._update(pid, change)
        self._refresh_report(pid, sk, req)

    @staticmethod
    def _regen_keys(pid: str, kind: str, tid: str) -> list:
        return [f"{pid}#regen"] + ([f"{pid}:{tid}"] if kind == "lectures" else [])

    def _claim_all(self, keys: list) -> bool:
        taken = []
        for k in keys:
            if not self.claim(k):
                for t in taken:
                    self.release(t)
                return False
            taken.append(k)
        return True

    def _regen_state(self, pid: str, state: Optional[Dict[str, Any]]) -> None:
        self._update(pid, lambda p: p.update({"regen": state}))

    # --- публичные операции ------------------------------------------------------------------

    def edit_item(self, pid: str, kind: str, tid: str, action: str, value: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Ручная правка вопроса или задания без обращения к модели."""
        from app.api.projects import ProjectError
        if kind not in ("question", "task"):
            raise ProjectError(422, "Эту часть вручную править нельзя")
        if not valid_part(kind, tid):
            raise ProjectError(422, "Неверный идентификатор части")
        p = self.get(pid)
        if action not in ("edit", "exclude", "restore") or (kind == "task" and action != "edit"):
            raise ProjectError(422, "Такого действия нет")
        if p["stage"] not in ("check", "export") or p["running"] or not p["skeleton"]:
            raise ProjectError(409, "Часть можно править, когда комплект готов")
        sk = Skeleton.from_dict(p["skeleton"])
        key = f"{pid}#regen"
        if not self.claim(key):
            raise ProjectError(409, "Сейчас идёт другая правка, дождитесь окончания")
        try:
            kit = self.store.read(pid, "assessment.json")
            old = self._part(pid, kit, kind, tid)
            m = next(x for x in sk.modules if x.id == self._module_id(kind, tid))
            valid = set(_module_outcomes(m, {o.id for o in sk.outcomes}))
            if kind == "task":
                new = self._manual_task(old, value, valid, m)
            else:
                where, _ = self._find_question(next(x for x in kit["modules"] if x["moduleId"] == m.id), tid)
                new = self._manual_question(old, where == "quarantined", action, value, valid)
            req = Request.from_dict(self.store.read(pid, "request.json") or {})
            self._swap(pid, sk, req, kind, tid, new, "manual")
        finally:
            self.release(key)
        return self._load(pid)

    @staticmethod
    def _manual_question(old: Dict[str, Any], removed: bool, action: str, value: Optional[Dict[str, Any]], valid: set) -> Dict[str, Any]:
        from app.api.projects import ProjectError
        if action == "exclude":
            if removed:
                raise ProjectError(422, "Вопрос уже исключён из комплекта")
            return {**old, "excludedBy": "methodist"}
        if action == "restore":
            if not removed:
                raise ProjectError(422, "Вопрос уже в комплекте")
            fields = {k: old.get(k) for k in QUESTION_FIELDS}
            errors = question_edit_errors(fields, valid)
            if errors:
                raise ProjectError(422, "Вопрос нельзя вернуть: " + "; ".join(errors) + ". Сначала исправьте его.")
            return {k: v for k, v in old.items() if k not in ("review", "excludedBy")} | {"provenance": "methodist"}
        if removed:
            raise ProjectError(422, "Вопрос исключён из комплекта. Сначала верните его.")
        errors = question_edit_errors(value, valid)
        if errors:
            raise ProjectError(422, "; ".join(errors))
        text = value["text"].strip()
        return {"id": old["id"], "text": text, "options": [o.strip() for o in value["options"]], "answer": value["answer"],
                "outcomeId": value["outcomeId"], "difficulty": value["difficulty"], "provenance": "methodist"}

    @staticmethod
    def _manual_task(old: Dict[str, Any], value: Optional[Dict[str, Any]], valid: set, m) -> Dict[str, Any]:
        from app.api.projects import ProjectError
        errors = task_edit_errors(value, valid)
        if errors:
            raise ProjectError(422, "; ".join(errors))
        new = _task_entry(old["id"], {**value, "topicIds": old.get("topicIds", [])}, {t.id for t in m.topics})
        new["provenance"] = "methodist"
        return new

    def regenerate(self, pid: str, kind: str, tid: str, comment: str) -> Dict[str, Any]:
        from app.api.projects import ProjectError
        if kind not in KINDS:
            raise ProjectError(422, "Эту часть переделать нельзя. Каркас после утверждения не меняется: для другого каркаса создайте новый проект.")
        if not valid_part(kind, tid):
            raise ProjectError(422, "Неверный идентификатор части")
        p = self.get(pid)
        comment = clean_text(comment or "")
        if len(comment) > MAX_COMMENT:
            raise ProjectError(422, f"Замечание длиннее {MAX_COMMENT} знаков")
        if p["stage"] not in ("check", "export") or p["running"] or not p["skeleton"]:
            raise ProjectError(409, "Часть можно переделать, когда комплект готов")
        if (p.get("regen") or {}).get("status") == "running":
            raise ProjectError(409, "Другая часть уже переделывается, дождитесь окончания")
        sk = Skeleton.from_dict(p["skeleton"])
        self._part(pid, self.store.read(pid, "assessment.json"), kind, tid)
        if kind == "lectures" and not lecture_topics(sk, tid):
            raise ProjectError(404, "У модуля нет лекционных часов")
        keys = self._regen_keys(pid, kind, tid)
        if not self._claim_all(keys):
            raise ProjectError(409, "Сейчас идёт другая правка этой части, дождитесь окончания")
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        timeout = get_settings().step_timeout_lectures if kind == "lectures" else get_settings().step_timeout_kit
        self._regen_state(pid, {"kind": kind, "id": tid, "status": "running", "error": None,
                                "deadline": int((time.time() + timeout) * 1000)})

        def job() -> None:
            try:
                with self.heavy_slot():
                    started = time.time()
                    client = self.make_client(pid, f"regen_{kind}_{tid}")
                    self._armed(client, timeout, "Переделка части комплекта")
                    new = self._generate(client, sk, req, kind, tid, comment, self._part(pid, self.store.read(pid, "assessment.json"), kind, tid))
                    if new is None:
                        self._update(pid, lambda q: (q.update({"regen": {"kind": kind, "id": tid, "status": "error",
                                     "error": "Агент не смог составить годную замену. Прежняя версия сохранена."}}), self._record_step(q, "regen", "Переделка части", client, started)))
                        return
                    self._swap(pid, sk, req, kind, tid, new, "regenerate", comment, client, started)
            except BudgetExceeded as e:
                self._regen_state(pid, {"kind": kind, "id": tid, "status": "error", "error": budget_failure()})
            except StepTimeout as e:
                self._regen_state(pid, {"kind": kind, "id": tid, "status": "error", "error": str(e)})
            except LLMError as e:
                self._regen_state(pid, {"kind": kind, "id": tid, "status": "error", "error": gateway_failure(e, "regenerate")})
            except Exception as e:  # noqa: BLE001
                self._regen_state(pid, {"kind": kind, "id": tid, "status": "error", "error": internal_failure(e, "regenerate")})
            finally:
                for k in keys:
                    self.release(k)

        if self.background:
            threading.Thread(target=job, daemon=True).start()
        else:
            job()
        return self._load(pid)

    def _generate(self, client, sk: Skeleton, req: Request, kind: str, tid: str, comment: str,
                  old: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if kind == "lectures":
            res = build_lectures(client, sk, req, tid, comment=comment)
            if not res["lectures"]:
                return None
            res["usage"] = client.usage.summary()["total"]
            return res
        mid = tid.rsplit("-z", 1)[0] if kind == "task" else tid
        m = next(x for x in sk.modules if x.id == mid)
        if kind == "task":
            return build_task(client, sk, m, req, old, comment)
        res = build_module_assessment(client, sk, m, req, comment=comment)
        if not res.get("questions"):
            return None
        return {k: res[k] for k in MODULE_TEST_KEYS if k in res}

    def revert(self, pid: str, kind: str, tid: str, version: int) -> Dict[str, Any]:
        from app.api.projects import ProjectError
        if (kind not in REVERT_KINDS or not valid_part(kind, tid) or isinstance(version, bool)
                or not isinstance(version, int) or version < 1):
            raise ProjectError(404, "Прежняя версия не найдена")
        p = self.get(pid)
        if p["stage"] not in ("check", "export") or p["running"] or (p.get("regen") or {}).get("status") == "running":
            raise ProjectError(409, "Сейчас вернуть прежнюю версию нельзя")
        path = self.store.dir(pid) / "history" / f"{kind}_{tid}_{version}.json"
        if not path.is_file():
            raise ProjectError(404, "Прежняя версия не найдена")
        saved = json.loads(path.read_text(encoding="utf-8"))["part"]
        sk = Skeleton.from_dict(p["skeleton"])
        req = Request.from_dict(self.store.read(pid, "request.json") or {})
        keys = self._regen_keys(pid, kind, tid)
        if not self._claim_all(keys):
            raise ProjectError(409, "Сейчас идёт другая правка этой части, дождитесь окончания")
        try:
            self._swap(pid, sk, req, kind, tid, saved, "revert")
        finally:
            for k in keys:
                self.release(k)
        return self._load(pid)
