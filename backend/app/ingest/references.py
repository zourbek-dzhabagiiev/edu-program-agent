"""Приём референсов методиста: .docx, .pdf, .txt, .md. Сканы не распознаются, исходные файлы не сохраняются."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.textsafe import clean_name, clean_text

MIN_CHARS_PER_PAGE = 200
KINDS = ("docx", "pdf", "txt", "md")
KEYWORDS = ("час", "модул", "тема", "аттестац", "профстандарт", "трудов", "аудитор", "форма обучения")
TOTAL_RE = re.compile(r"^\s*(итого|всего)\b", re.I)
GROUP_RE = re.compile(r"^\s*(модуль|раздел)\b", re.I)
ATTEST_RE = re.compile(r"^\s*(итоговая\s+)?аттестац|^\s*(зачёт|зачет|экзамен|защита)\b", re.I)
STANDARD_RE = re.compile(r"(?<![\d.])\d{2}\.\d{3}(?![\d.])")
# Коды трудовых функций встречаются и с кириллическими буквами («А/01.6»), поэтому в разборе буквы приводятся к латинице.
CYR_TO_LAT = str.maketrans("АВСЕНКМРТХ", "ABCEHKMPTX")
FUNCTION_RE = re.compile(r"(?<![\w/])([A-ZАВСЕНКМРТХ])/(\d{2})\.(\d)(?!\d)")
DETAIL_RE = re.compile(r"Наименование\s*\|?\s*(.{3,250}?)\s*\|?\s*Код\s*\|?\s*([A-ZАВСЕНКМРТХ]/\d{2}\.\d)(?!\d)")
NOT_A_TITLE = {"код", "наименование", "уровень квалификации", "уровень (подуровень) квалификации"}
MAX_FUNCTIONS = 400
CELL_SEP = " | "


class ReferenceRejected(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class UnsupportedReference(ReferenceRejected):
    def __init__(self, message: str):
        super().__init__(415, message)


class TooLargeReference(ReferenceRejected):
    def __init__(self, message: str):
        super().__init__(413, message)


@dataclass
class Reference:
    name: str
    kind: str
    text: str
    pages: Optional[int] = None
    warnings: List[str] = field(default_factory=list)
    standards: List[str] = field(default_factory=list)
    standard_code: str = ""
    standard_title: str = ""
    labor_functions: List[Dict[str, str]] = field(default_factory=list)

    @property
    def chars(self) -> int:
        return len(self.text)

    def to_meta(self) -> Dict[str, Any]:
        """Описание файла для проекта: без текста."""
        meta = {"name": self.name, "kind": self.kind, "chars": self.chars, "pages": self.pages,
                "warnings": list(self.warnings), "standards": list(self.standards)}
        if self.labor_functions:
            meta.update({"standardCode": self.standard_code, "standardTitle": self.standard_title,
                         "laborFunctions": [dict(f) for f in self.labor_functions]})
        return meta


def _kind(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext == "doc":
        raise UnsupportedReference(f"Файл «{name}»: старый формат .doc не поддерживается, сохраните его как .docx.")
    if ext not in KINDS:
        raise UnsupportedReference(f"Файл «{name}»: формат не поддерживается. Подходят .docx, .pdf, .txt и .md.")
    return ext


def _docx_text(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells: List[str] = []
            for c in row.cells:
                t = " ".join(c.text.split())
                if not cells or cells[-1] != t:
                    cells.append(t)
            if any(cells):
                lines.append(CELL_SEP.join(cells))
    return "\n".join(lines)


def _pdf_text(name: str, data: bytes):
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    n = len(reader.pages)
    max_pages = get_settings().max_pdf_pages
    if n > max_pages:
        raise TooLargeReference(f"Файл «{name}»: {n} страниц, можно не больше {max_pages}.")
    pages = [(p.extract_text() or "").strip() for p in reader.pages]
    return "\n".join(t for t in pages if t), n


def _plain_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace")


def extract_text(name: str, data: bytes) -> Reference:
    name = clean_name(name)
    max_mb = get_settings().max_reference_mb
    if len(data) > max_mb * 1024 * 1024:
        raise TooLargeReference(f"Файл «{name}» больше {max_mb} МБ.")
    kind = _kind(name)
    pages: Optional[int] = None
    warnings: List[str] = []
    try:
        if kind == "docx":
            text = _docx_text(data)
        elif kind == "pdf":
            text, pages = _pdf_text(name, data)
            if pages and len(text) < MIN_CHARS_PER_PAGE * pages:
                warnings.append("Похоже на скан: текст не извлечён, распознавание не поддерживается.")
        else:
            text = _plain_text(data)
    except ReferenceRejected:
        raise
    except Exception:
        raise UnsupportedReference(f"Файл «{name}»: не удалось прочитать, возможно, он повреждён.")
    if not text.strip() and not warnings:
        warnings.append("В файле не нашлось текста.")
    text = clean_text(text)
    ref = Reference(name=name, kind=kind, text=text, pages=pages, warnings=warnings, standards=_standards(text))
    _fill_standard(ref)
    return ref


def _standards(text: str) -> List[str]:
    found: List[str] = []
    for line in text.splitlines():
        low = line.lower()
        if "профстандарт" in low or "профессиональн" in low:
            for code in STANDARD_RE.findall(line):
                if code not in found:
                    found.append(code)
    return found


def _clean_title(raw: str) -> str:
    t = re.sub(r"^\s*\d+\s+", "", " ".join(raw.replace("|", " ").split()))
    return t.strip(" .;:")


def _good_title(t: str) -> bool:
    return len(t) >= 4 and t.lower() not in NOT_A_TITLE and not re.fullmatch(r"[\d\s\-–.]+", t)


def labor_functions(text: str) -> List[Dict[str, str]]:
    """Трудовые функции профстандарта из текста: [{"code": "A/01.6", "title": "...", "otf": "A"}].
    Название берётся из подробного раздела («Наименование … Код …»), если его нет, из строки функциональной карты."""
    titles: Dict[str, str] = {}
    order: List[str] = []

    def see(code: str, title: str) -> None:
        if code not in order and len(order) < MAX_FUNCTIONS:
            order.append(code)
        if _good_title(title) and code not in titles:
            titles[code] = title

    lines = text.splitlines()
    for m in DETAIL_RE.finditer(" ".join(text.split())):
        see(m.group(2).translate(CYR_TO_LAT), _clean_title(m.group(1)))
    for i, line in enumerate(lines):
        for m in FUNCTION_RE.finditer(line):
            code = m.group(0).translate(CYR_TO_LAT)
            if code in titles:
                continue
            before = line[: m.start()]
            if CELL_SEP.strip() in before:
                cells = [c.strip() for c in before.split("|") if c.strip()]
                title = _clean_title(cells[-1]) if cells else ""
            else:
                title = _clean_title(before)
            if not _good_title(title) and not before.strip() and i:
                title = _clean_title(lines[i - 1])
            see(code, title if _good_title(title) and not FUNCTION_RE.search(title) else "")
    return [{"code": c, "title": titles.get(c, ""), "otf": c[0]} for c in order if titles.get(c)]


def standard_info(text: str) -> Dict[str, str]:
    """Код и название профстандарта из заголовка файла; пусто, если файл на стандарт не похож."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    head = lines[:120]
    code = next((m.group(0) for ln in head for m in STANDARD_RE.finditer(ln) if "приказ" not in ln.lower()), "")
    title = ""
    for i, ln in enumerate(lines[:30]):
        if ln.upper().startswith("ПРОФЕССИОНАЛЬНЫЙ СТАНДАРТ") and i + 1 < len(lines):
            title = " ".join(lines[i + 1].split())[:200]
            break
    return {"code": code, "title": title}


def _fill_standard(ref: Reference) -> None:
    found = labor_functions(ref.text)
    if not found:
        return
    info = standard_info(ref.text)
    ref.labor_functions = found
    ref.standard_code, ref.standard_title = info["code"], info["title"]
    if not ref.standard_code:
        ref.warnings.append("В файле найдены трудовые функции, но код профстандарта не определён: укажите стандарт сами.")


def _digest_one(ref: Reference, limit: int) -> str:
    lines = [ln.strip() for ln in ref.text.splitlines() if ln.strip()]
    picked: List[int] = list(range(min(3, len(lines))))
    for i, ln in enumerate(lines):
        if any(k in ln.lower() for k in KEYWORDS):
            picked.extend(j for j in (i - 1, i, i + 1) if 0 <= j < len(lines))
    out = [f"Файл «{ref.name}»:"]
    seen = set()
    for i in picked:
        if i not in seen:
            seen.add(i)
            out.append(lines[i][:300])
    return "\n".join(out)[:limit]


def digest(refs: List[Reference], limit: int = 6000) -> str:
    """Выжимка для модели: начало каждого файла и строки с ключевыми словами; всего не больше limit знаков."""
    refs = [r for r in refs if r.text.strip()]
    if not refs:
        return ""
    share = max(200, limit // len(refs))
    return "\n\n".join(_digest_one(r, share) for r in refs)[:limit]


def _num(cell: str) -> Optional[float]:
    c = cell.strip().replace(",", ".")
    return float(c) if re.fullmatch(r"\d+(\.\d+)?", c) else None


def _rows(block: List[str]):
    out = []
    for ln in block:
        cells = [c.strip() for c in ln.split(CELL_SEP.strip())]
        out.append((cells[0], [_num(c) for c in cells[1:]]))
    return out


def _compare(items: List[List[Optional[float]]], total: List[Optional[float]], label: str, name: str) -> List[str]:
    found: List[str] = []
    for c, t in enumerate(total):
        col = [row[c] if c < len(row) else None for row in items]
        if t is None or not col or any(v is None for v in col):
            continue
        s = sum(col)  # type: ignore[arg-type]
        if abs(s - t) > 0.01:
            found.append(f"В файле {name}: сумма тем {s:g} ≠ итог {t:g} (строка «{label[:60]}», столбец {c + 2}).")
    return found


def _block_mismatches(rows, name: str) -> List[str]:
    found: List[str] = []
    top: List[int] = []
    kids: Dict[int, List[int]] = {}
    group: Optional[int] = None
    for i, (lab, _) in enumerate(rows):
        if TOTAL_RE.match(lab):
            group = None
        elif GROUP_RE.match(lab):
            group = i
            top.append(i)
            kids[i] = []
        elif ATTEST_RE.match(lab) or group is None:
            group = None
            top.append(i)
        else:
            kids[group].append(i)
    for g, ids in kids.items():
        if ids:
            found += _compare([rows[k][1] for k in ids], rows[g][1], rows[g][0], name)
    for i, (lab, nums) in enumerate(rows):
        if TOTAL_RE.match(lab):
            before = [k for k in top if k < i]
            if before:
                found += _compare([rows[k][1] for k in before], nums, lab, name)
    return found


def hours_mismatches(ref: Reference) -> List[str]:
    """Эвристика по таблицам: сумма строк модуля и общий итог сверяются с их строками «Итого». Нераспознанное молчит."""
    blocks: List[List[str]] = []
    cur: List[str] = []
    for ln in ref.text.splitlines():
        if CELL_SEP in ln:
            cur.append(ln)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)

    found: List[str] = []
    for block in blocks:
        rows = [r for r in _rows(block) if any(v is not None for v in r[1]) or TOTAL_RE.match(r[0])]
        found += _block_mismatches(rows, ref.name)
    return found


def from_text(name: str, text: str) -> Reference:
    """Референс, переданный готовым текстом (например, в теле /run)."""
    name, text = clean_name(name), clean_text(text)
    max_mb = get_settings().max_reference_mb
    if len(text.encode("utf-8")) > max_mb * 1024 * 1024:
        raise TooLargeReference(f"Текст «{name}» больше {max_mb} МБ.")
    ref = Reference(name=name, kind="txt", text=text, warnings=[] if text.strip() else ["В файле не нашлось текста."],
                    standards=_standards(text))
    _fill_standard(ref)
    return ref


TOPIC_RE = re.compile(r"^\s*(тема|модуль|раздел)\s*[\d.]+[.:)]?\s*", re.I)


def topic_titles(refs: List[Reference], limit: int = 30) -> List[str]:
    """Заголовки тем и модулей из референсов без часов и номеров: ориентир для каркаса, не источник часов."""
    out: List[str] = []
    for r in refs:
        for ln in r.text.splitlines():
            if not TOPIC_RE.match(ln):
                continue
            cells = [c.strip() for c in ln.split("|")]
            title = TOPIC_RE.sub("", cells[0]).strip(" .:;")
            if len(title) >= 4 and title not in out:
                out.append(title[:150])
    return out[:limit]
