"""Шаг «Литература»: модель предлагает официальную документацию со ссылками и книги, код проверяет, открываются ли ссылки.
Книги и всё непроверенное остаётся «не подтверждён»."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.llm import PRO, LLMClient, parse_json
from app.models import Request, Skeleton
from app.skills.loader import load_skill
from app.validators.sources import BOOK_NOTE, Fetch, MAX_BOOKS, MAX_WEB, check_literature, verify_links

from .assessment import _clean
from .retry import generate_validated


def _brief(sk: Skeleton, request: Request) -> str:
    topics = [t.title for m in sk.modules for t in m.topics]
    return "\n".join([f"Программа: {request.topic}", f"Цель: {sk.goal}",
                      f"Слушатели: {request.audience or 'не указано'}; входной уровень: {request.entry_level or 'не указано'}",
                      "Темы программы: " + "; ".join(topics)])


def build_literature(client: LLMClient, sk: Skeleton, request: Request, fetch: Optional[Fetch] = None,
                     today: Optional[str] = None, max_attempts: int = 3) -> Dict[str, Any]:
    brief = _brief(sk, request)
    state = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += "\n\nПрошлый ответ:\n" + state["text"] + "\n\nИсправь ошибки и верни JSON целиком:\n- " + "\n- ".join(errors)
        reply = client.complete([{"role": "system", "content": load_skill("literature").body}, {"role": "user", "content": user}],
                                step="literature", model=PRO, max_tokens=get_settings().max_tokens_literature, temperature=0.2, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        if not isinstance(data, dict):
            raise ValueError("ожидался объект с полями web и books")
        return data

    res = generate_validated(generate, parse, check_literature, max_attempts)
    if res.value is None:
        return {"web": [], "books": [], "ok": False, "errors": res.errors or ["Модель не вернула разбираемый ответ"]}
    data = res.value
    web = [{"title": _clean(str(w["title"])).strip(), "url": str(w["url"]).strip(), "provenance": "model"}
           for w in (data.get("web") or []) if isinstance(w, dict) and w.get("title") and w.get("url")][:MAX_WEB]
    books = [{"author": _clean(str(b["author"])).strip(), "title": _clean(str(b["title"])).strip(),
              "year": str(b.get("year") or "").strip(), "publisher": _clean(str(b.get("publisher") or "")).strip(),
              "status": "unconfirmed", "note": BOOK_NOTE, "provenance": "model"}
             for b in (data.get("books") or []) if isinstance(b, dict) and b.get("title") and b.get("author")][:MAX_BOOKS]
    checked = verify_links(web, fetch, today)
    return {"web": checked, "books": books, "ok": res.ok, "errors": res.errors,
            "confirmed": sum(1 for w in checked if w["status"] == "confirmed")}
