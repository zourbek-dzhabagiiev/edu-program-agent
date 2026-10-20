"""Очистка входного текста: управляющие символы, имена файлов, строки для XML."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

INVALID_RE = re.compile("[\x00-\x08\x0e-\x1f\x7f￾￿\ud800-\udfff]")
_NAME_BAD_RE = re.compile(r'[<>:"|?*]')
NAME_LIMIT = 120


def clean_text(value: str, strip: bool = True) -> str:
    text = unicodedata.normalize("NFC", value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x0b", "\n").replace("\x0c", "\n")
    text = INVALID_RE.sub("", text).replace("\t", " ")
    return text.strip() if strip else text


def clean_name(value: str, default: str = "файл") -> str:
    name = re.split(r"[/\\]", clean_text(str(value)))[-1]
    name = _NAME_BAD_RE.sub("", re.sub(r"\s+", " ", name)).strip()
    if len(name) > NAME_LIMIT:
        dot = name.rfind(".")
        ext = name[dot:] if 0 < dot and len(name) - dot <= 10 else ""
        name = name[:NAME_LIMIT - len(ext)] + ext
    return name or default


def xml_safe(obj: Any) -> Any:
    if isinstance(obj, str):
        return clean_text(obj, strip=False)
    if isinstance(obj, dict):
        return {k: xml_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [xml_safe(v) for v in obj]
    return obj


def ascii_token(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", value)[:40] or "part"


def too_long(value: str, limit: int, label: str) -> Optional[str]:
    if len(value) > limit:
        return f"{label} длиннее {limit} знаков: сократите текст"
    return None
