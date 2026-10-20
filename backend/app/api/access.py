"""Доступ к API: подписанная cookie владельца проекта, необязательный ключ доступа, лимит запусков с одного адреса."""
from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional

from starlette.requests import Request

from app.storage.files import locked

log = logging.getLogger(__name__)

OWNER_COOKIE = "owner"
OWNER_MAX_AGE = 30 * 24 * 3600
OWNER_RE = re.compile(r"[0-9a-f]{32}")
OWNER_FILE = "owner.json"
ACCESS_COOKIE = "access"
ACCESS_MAX_AGE = 7 * 24 * 3600
SECRET_FILE = "secret_key"
SECRET_RE = re.compile(r"[0-9a-f]{64}")
GUARDED_PREFIXES = ("/projects", "/run")
API_PREFIXES = GUARDED_PREFIXES + ("/auth", "/health")


def secret_key(data_dir: Path, configured: str = "") -> bytes:
    """Ключ подписи cookie: из настройки SECRET_KEY, иначе из файла в папке данных (создаётся при первом запуске)."""
    if configured:
        return configured.encode()
    path = data_dir / SECRET_FILE
    with locked(path):
        try:
            text = path.read_text().strip()
        except OSError:
            text = ""
        if not SECRET_RE.fullmatch(text):
            if text:
                log.warning("Файл %s повреждён: создан новый ключ, прежние сессии станут недействительны.", path)
            text = secrets.token_hex(32)
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(text)
            os.chmod(path, 0o600)
    return text.encode()


def sign(value: str, key: bytes) -> str:
    return value + "." + hmac.new(key, value.encode(), "sha256").hexdigest()[:32]


def unsign(signed: Optional[str], key: bytes) -> Optional[str]:
    value, dot, mac = (signed or "").rpartition(".")
    if not dot:
        return None
    good = hmac.new(key, value.encode(), "sha256").hexdigest()[:32]
    return value if hmac.compare_digest(mac.encode(), good.encode()) else None


def make_access_cookie(key: bytes, now: Optional[float] = None) -> str:
    return sign(f"access:{int((now if now is not None else time.time()) + ACCESS_MAX_AGE)}", key)


def access_cookie_ok(value: Optional[str], key: bytes, now: Optional[float] = None) -> bool:
    inner = unsign(value, key)
    if not inner or not inner.startswith("access:"):
        return False
    try:
        return int(inner[7:]) > (now if now is not None else time.time())
    except ValueError:
        return False


def is_guarded(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in GUARDED_PREFIXES)


def is_api_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in API_PREFIXES)


def new_owner() -> str:
    return uuid.uuid4().hex


def valid_owner(value: Optional[str]) -> bool:
    return bool(value) and OWNER_RE.fullmatch(value) is not None


def is_https(request: Request, trust_proxy: bool = False) -> bool:
    if request.url.scheme == "https":
        return True
    return trust_proxy and request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"


def token_ok(request: Request, token: str) -> bool:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(value.strip().encode(), token.encode())


def client_address(request: Request, trust_proxy: bool = False) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if trust_proxy else ""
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
