import json
import os

import pytest
from io import BytesIO
from pathlib import Path

from docx import Document

from app.export.docx import build_docx
from app.llm import LLMClient
from fakes import FakeBackend
from app.pipeline.lectures import build_lectures

from test_assessment import skeleton
from test_lectures import good_reply as lectures_reply
from test_lectures import lecture_topics
from test_literature import kit_with_extras

GOLDEN = Path(__file__).parent / "fixtures" / "docx_snapshot.json"


def body_snapshot(data: bytes):
    """Абзацы и таблицы документа в порядке следования."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(BytesIO(data))
    out = []
    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            p = Paragraph(el, doc)
            out.append(["p", p.style.name, p.text])
        elif el.tag.endswith("}tbl"):
            t = Table(el, doc)
            out.append(["t", [[c.text for c in r.cells] for r in t.rows]])
    return out


def project(template):
    sk, req = skeleton()
    req.template = template
    kit = kit_with_extras(sk, req)
    specs = lecture_topics(sk, "m1")
    res = build_lectures(LLMClient(FakeBackend([lectures_reply(specs)])), sk, req, "m1")
    res["moduleId"] = "m1"
    return sk, req, kit, [res]


def snapshots():
    out = {}
    for template in ("dpp_pk", "dop"):
        sk, req, kit, lectures = project(template)
        out[template] = body_snapshot(build_docx(sk, req, kit, lectures))
        out[template + "_bare"] = body_snapshot(build_docx(sk, req))
    return out


def test_docx_text_is_unchanged():
    got = json.loads(json.dumps(snapshots(), ensure_ascii=False))
    if os.environ.get("UPDATE_DOCX_GOLDEN"):
        GOLDEN.write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
    assert GOLDEN.exists(), "нет эталонного снимка"
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_section_keys_match_writers():
    from app.export.docx.sections import SECTION_WRITERS
    from app.templates.registry import SECTION_KEYS, TemplateError, all_templates, validate_template

    assert set(SECTION_WRITERS) == set(SECTION_KEYS)
    for t in all_templates():
        assert {s["key"] for s in t["sections"] if s["key"]} <= set(SECTION_KEYS)
    bad = {**all_templates()[0], "sections": [{"number": "1", "title": "Раздел", "key": "nonsense"}]}
    with pytest.raises(TemplateError, match="неизвестный ключ"):
        validate_template(bad, "bad.json")
    ok = {**all_templates()[0], "sections": all_templates()[0]["sections"] + [{"number": "99", "title": "Раздел", "key": None}]}
    assert validate_template(ok, "ok.json")


def blank_ctx(template="dpp_pk", kit=None, **extra):
    from app.export.docx.context import DocContext

    sk, req = skeleton()
    req.template = template
    return DocContext(Document(), sk, req, template, kit, **extra)


def texts(ctx):
    return "\n".join(p.text for p in ctx.doc.paragraphs) + "\n" + "\n".join(c.text for t in ctx.doc.tables for r in t.rows for c in r.cells)


def test_write_attestation_without_kit_and_with_kit():
    from app.export.docx.sections import write_attestation

    ctx = blank_ctx()
    assert write_attestation(ctx) is True
    assert "Критерии оценивания и оценочные материалы не сформированы" in texts(ctx)
    assert not ctx.doc.tables

    sk, req = skeleton()
    kit = kit_with_extras(sk, req)
    ctx = blank_ctx(kit=kit)
    assert write_attestation(ctx) is True
    heads = [[c.text for c in t.rows[0].cells] for t in ctx.doc.tables]
    assert ["Компетенция / результат", "Темы", "Вопросы", "Задания", "Итог"] in heads or ["Результат", "Формулировка", "Вопросов", "Заданий", "Проверяется двумя средствами"] in heads
    assert "Критерии итоговой аттестации не сформированы" in texts(ctx) or "Критерии итоговой аттестации" in texts(ctx)


def test_write_basis_shows_confirmed_and_unconfirmed_status():
    from app.export.docx import sections
    from app.export.docx.sections import write_basis

    items = [{"title": "Закон", "status": "confirmed", "source": "https://x", "checkedAt": "01.01.2027", "note": ""},
             {"title": "Приказ", "status": "unconfirmed", "requisitesBlank": True}]
    orig = sections.normative_items
    sections.normative_items = lambda *a, **k: items
    try:
        ctx = blank_ctx()
        write_basis(ctx)
        out = texts(ctx)
        assert "подтверждён, сверено 01.01.2027" in out and "не подтверждён" in out and "Часть актов" in out
        assert "____________" in out
        ctx = blank_ctx()
        sections.normative_items = lambda *a, **k: items[:1]
        write_basis(ctx)
        assert "сверены с первоисточниками" in texts(ctx)
    finally:
        sections.normative_items = orig


def test_no_function_in_docx_package_is_longer_than_40_lines():
    import ast

    pkg = Path(__file__).parent.parent / "backend" / "app" / "export" / "docx"
    long = []
    for path in sorted(pkg.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno - node.lineno + 1 > 40:
                long.append(f"{path.name}:{node.name}")
    assert not long, long
