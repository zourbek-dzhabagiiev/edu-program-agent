"""Единый журнал службы: тот же, что у uvicorn, поэтому записи попадают в journald."""
from __future__ import annotations

import logging
import threading

log = logging.getLogger("uvicorn.error")


def install_thread_hook() -> None:
    """Исключение, вылетевшее из фонового потока, попадает в журнал, а не пропадает молча."""
    def hook(args: threading.ExceptHookArgs) -> None:
        log.error("Необработанная ошибка в потоке %s", args.thread.name if args.thread else "?",
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    threading.excepthook = hook
