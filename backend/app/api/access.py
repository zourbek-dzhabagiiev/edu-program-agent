"""Доступ к API: владелец проекта по cookie, необязательный токен, лимит запусков с одного адреса."""
from __future__ import annotations

import hmac
import re
import threading
import time
import uuid
from typing import Callable, Dict, List, Optional

from starlette.requests import Request

OWNER_COOKIE = "owner"
OWNER_MAX_AGE = 30 * 24 * 3600
OWNER_RE = re.compile(r"[0-9a-f]{32}")
OWNER_FILE = "owner.json"
MUTATING = {"POST", "PATCH", "PUT", "DELETE"}


def new_owner() -> str:
    return uuid.uuid4().hex


def valid_owner(value: Optional[str]) -> bool:
    return bool(value) and OWNER_RE.fullmatch(value) is not None


def is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"


def token_ok(request: Request, token: str) -> bool:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(value.strip().encode(), token.encode())


def client_address(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


class RateLimiter:
    """Скользящее окно: не больше limit отметок за window секунд на ключ. Состояние в памяти процесса."""

    def __init__(self, limit: int, window: float = 3600, clock: Callable[[], float] = time.time):
        self.limit, self.window, self._clock = limit, window, clock
        self._hits: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = self._clock()
        with self._lock:
            for k in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
                del self._hits[k]
            hits = [t for t in self._hits.get(key, []) if t > now - self.window]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True
