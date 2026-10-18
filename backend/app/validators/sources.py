"""Проверка литературы кодом: ссылка подтверждена, только если адрес публичный и открывается за 5 секунд.
Книги и всё, чего код проверить не может, остаются «не подтверждён»."""
from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

MAX_LINKS = 15
MAX_WEB, MAX_BOOKS = 10, 5
TIMEOUT_S = 5
BOOK_NOTE = "Не подтверждён: проверьте наличие издания."

Fetch = Callable[[str, float], int]


class _Blocked(Exception):
    pass


def _check_public(url: str) -> None:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise _Blocked("адрес не http/https")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as e:
        raise _Blocked("адрес не найден") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise _Blocked("адрес не публичный")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_status(url: str, timeout: float = TIMEOUT_S) -> int:
    """GET без чтения тела; возвращает код ответа. Закрытые и внутренние адреса не открываются."""
    _check_public(url)
    opener = urllib.request.build_opener(_SafeRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (course-agent link check)"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as e:
        return int(e.code)


def check_url(url: str, fetch: Optional[Fetch] = None, today: Optional[str] = None) -> Dict[str, str]:
    day = today or date.today().strftime("%d.%m.%Y")
    try:
        code = (fetch or http_status)(url, TIMEOUT_S)
    except _Blocked as e:
        return {"status": "unconfirmed", "note": f"Не подтверждён: {e}.", "checkedAt": day}
    except (OSError, ValueError):
        return {"status": "unconfirmed", "note": "Не подтверждён: ссылка не открылась за 5 секунд или недоступна.", "checkedAt": day}
    if 200 <= code < 400:
        return {"status": "confirmed", "note": f"Подтверждён: ссылка открывается ({day}). Содержание проверьте сами.", "checkedAt": day}
    return {"status": "unconfirmed", "note": f"Не подтверждён: сервер ответил кодом {code}.", "checkedAt": day}


def verify_links(web: List[Dict[str, Any]], fetch: Optional[Fetch] = None, today: Optional[str] = None) -> List[Dict[str, Any]]:
    """Проверяет не больше MAX_LINKS ссылок, остальные получают «не подтверждён» без запроса."""
    head, tail = web[:MAX_LINKS], web[MAX_LINKS:]
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda w: check_url(w["url"], fetch, today), head))
    out = [{**w, **r} for w, r in zip(head, results)]
    out += [{**w, "status": "unconfirmed", "note": "Не подтверждён: ссылка не проверялась (лимит проверок).", "checkedAt": ""} for w in tail]
    return out


def check_literature(data: Any) -> List[str]:
    """Структура ответа модели: до 10 ссылок и до 5 книг, адрес http/https, без повторов."""
    if not isinstance(data, dict):
        return ["ожидался объект с полями web и books"]
    errors: List[str] = []
    web, books = data.get("web"), data.get("books")
    if not isinstance(web, list) or not isinstance(books, list):
        return ["web и books должны быть списками"]
    if len(web) > MAX_WEB:
        errors.append(f"Ссылок не больше {MAX_WEB}, получено {len(web)}")
    if len(books) > MAX_BOOKS:
        errors.append(f"Книг не больше {MAX_BOOKS}, получено {len(books)}")
    seen = set()
    for i, w in enumerate(web, 1):
        if not isinstance(w, dict) or not str(w.get("title") or "").strip():
            errors.append(f"Ссылка {i}: нет названия")
            continue
        url = str(w.get("url") or "").strip()
        if urlparse(url).scheme not in ("http", "https") or not urlparse(url).hostname:
            errors.append(f"Ссылка {i}: url должен начинаться с http:// или https://")
        elif url.lower() in seen:
            errors.append(f"Ссылка {i}: повтор адреса")
        seen.add(url.lower())
    for i, b in enumerate(books, 1):
        if not isinstance(b, dict) or not str(b.get("title") or "").strip() or not str(b.get("author") or "").strip():
            errors.append(f"Книга {i}: нужны автор и название")
    return errors
