"""Запись файлов проекта: атомарная замена и блокировка на путь (поток и процесс).

Блокировки файлов: fcntl на Linux и macOS, msvcrt на Windows. Служба работает одним процессом uvicorn,
несколько процессов не поддерживаются. Основная платформа: Linux (сервер, контейнер)."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator

from app.logs import log

try:
    import fcntl
except ImportError:  # pragma: no cover  Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:
    msvcrt = None  # type: ignore[assignment]

_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _path_lock(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """Исключительная блокировка на путь: для потоков процесса и для других процессов (flock на <path>.lock).
    Не вкладывать locked() для одного и того же пути: flock на втором дескрипторе в том же процессе зависнет."""
    with _path_lock(path):
        if fcntl is None and msvcrt is None:
            yield
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.parent / (path.name + ".lock"), "a+b") as f:
            _lock_file(f)
            try:
                yield
            finally:
                _unlock_file(f)


def _lock_file(f) -> None:
    if fcntl is not None:
        fcntl.flock(f, fcntl.LOCK_EX)
    else:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)


def _unlock_file(f) -> None:
    if fcntl is not None:
        fcntl.flock(f, fcntl.LOCK_UN)
    else:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def quarantine(path: Path, reason: str) -> Path:
    """Повреждённый файл не затирается: он откладывается рядом под новым именем."""
    new = path.with_name(f"{path.name}.corrupt-{time.strftime('%Y%m%d%H%M%S')}")
    try:
        os.replace(path, new)
    except FileNotFoundError:
        return new
    log.error("Файл %s повреждён (%s), отложен как %s", path, reason, new)
    return new


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
