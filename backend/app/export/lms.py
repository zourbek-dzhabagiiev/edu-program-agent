"""Выгрузка вопросов для LMS: GIFT, Moodle XML, CSV. Берутся вопросы из assessment.json."""
from __future__ import annotations

import csv
import re
from io import StringIO
from typing import Any, Dict, Iterator, List, Tuple
from xml.etree import ElementTree as ET

from app.pipeline.extras import final_test_questions

LETTERS = "ABCD"
GIFT_SPECIAL = re.compile(r"([~=#{}:\\])")


FINAL = "Итоговый тест"


def _questions(kit: Dict[str, Any], titles: Dict[str, str]) -> Iterator[Tuple[str, Dict[str, Any]]]:
    """Вопросы по модулям, затем копии вопросов итогового теста в отдельной категории."""
    for m in kit.get("modules", []):
        name = titles.get(m["moduleId"], m["moduleId"])
        for q in m.get("questions", []):
            yield name, q
    for q in final_test_questions(kit):
        yield FINAL, q


def _gift_escape(s: str) -> str:
    """Спецсимволы GIFT экранируются, переводы строк идут как \\n, чтобы отступы кода сохранились."""
    lines = [GIFT_SPECIAL.sub(r"\\\1", line.rstrip()) for line in s.strip().splitlines()]
    return "\\n".join(lines)


def to_gift(kit: Dict[str, Any], titles: Dict[str, str]) -> str:
    out: List[str] = []
    current = None
    for module, q in _questions(kit, titles):
        if module != current:
            current = module
            out.append(f"$CATEGORY: {module}\n")
        out.append(f"// результат {q['outcomeId']}, сложность {q['difficulty']}")
        if q.get("review"):
            out.append(f"// ТРЕБУЕТ ПРОВЕРКИ: {' '.join(q['review'].split())}")
        out.append(f"::{_gift_escape(q['id'])}::{_gift_escape(q['text'])} {{")
        for i, o in enumerate(q["options"]):
            out.append(f"{'=' if i == q['answer'] else '~'}{_gift_escape(o)}")
        out.append("}\n")
    return "\n".join(out)


def to_moodle_xml(kit: Dict[str, Any], titles: Dict[str, str]) -> str:
    root = ET.Element("quiz")

    def text_el(parent, tag, value, fmt=None):
        el = ET.SubElement(parent, tag)
        if fmt:
            el.set("format", fmt)
        ET.SubElement(el, "text").text = value
        return el

    current = None
    for module, q in _questions(kit, titles):
        if module != current:
            current = module
            cat = ET.SubElement(ET.SubElement(root, "question", type="category"), "category")
            ET.SubElement(cat, "text").text = f"$course$/top/{module}"
        node = ET.SubElement(root, "question", type="multichoice")
        text_el(node, "name", q["id"])
        text_el(node, "questiontext", q["text"], "plain_text")
        text_el(node, "generalfeedback", f"Результат: {q['outcomeId']}" + (f". ТРЕБУЕТ ПРОВЕРКИ: {q['review']}" if q.get("review") else ""), "plain_text")
        ET.SubElement(node, "defaultgrade").text = "1"
        ET.SubElement(node, "single").text = "true"
        ET.SubElement(node, "shuffleanswers").text = "1"
        ET.SubElement(node, "answernumbering").text = "abc"
        for i, o in enumerate(q["options"]):
            ans = ET.SubElement(node, "answer", fraction="100" if i == q["answer"] else "0", format="plain_text")
            ET.SubElement(ans, "text").text = o
            ET.SubElement(ET.SubElement(ans, "feedback"), "text")
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def to_csv(kit: Dict[str, Any], titles: Dict[str, str]) -> str:
    buf = StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["module", "id", "question", *LETTERS, "correct", "outcome", "difficulty", "review"])
    for module, q in _questions(kit, titles):
        w.writerow([module, q["id"], q["text"], *q["options"], LETTERS[q["answer"]], q["outcomeId"], q["difficulty"], q.get("review", "")])
    return buf.getvalue()


FORMATS = {
    "gift": (to_gift, "text/plain", "gift.txt"),
    "moodle-xml": (to_moodle_xml, "application/xml", "moodle.xml"),
    "csv": (to_csv, "text/csv", "tests.csv"),
}
