"""Всё, что нужно функциям сборки документа: сам документ и данные проекта."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.models import Request, Skeleton


@dataclass
class DocContext:
    doc: Any
    sk: Skeleton
    req: Request
    template: str
    kit: Optional[Dict[str, Any]] = None
    lectures: Optional[List[Dict[str, Any]]] = None
    report: Optional[Dict[str, Any]] = None
    references: Optional[List[Dict[str, Any]]] = None
    metrics: Optional[Dict[str, Any]] = None
