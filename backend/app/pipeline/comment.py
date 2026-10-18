"""Замечание методиста при точечной перегенерации части комплекта."""
from __future__ import annotations

MAX_COMMENT = 1000


def comment_block(comment: str) -> str:
    text = " ".join((comment or "").split())[:MAX_COMMENT]
    return f"\n\nЧто исправить по замечанию методиста (учти в первую очередь, остальные правила сохраняются):\n{text}" if text else ""
