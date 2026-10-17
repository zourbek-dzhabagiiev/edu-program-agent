import csv
from io import StringIO
from xml.etree import ElementTree as ET

from app.export.lms import to_csv, to_gift, to_moodle_xml

KIT = {"modules": [{"moduleId": "m1", "questions": [
    {"id": "m1-q1", "text": "Что делает a=b?", "options": ["Присваивает {b}", "Сравнивает", "Удаляет", "Печатает ~"],
     "answer": 0, "outcomeId": "Зн1", "difficulty": "basic"}], "tasks": []}]}
TITLES = {"m1": "Модуль 1. Основы"}


def test_gift_escapes_and_marks_key():
    g = to_gift(KIT, TITLES)
    assert "$CATEGORY: Модуль 1. Основы" in g and "=Присваивает \\{b\\}" in g
    assert "~Печатает \\~" in g and "Что делает a\\=b?" in g and g.count("=") >= 1


def test_moodle_xml_is_valid_with_one_correct_answer():
    root = ET.fromstring(to_moodle_xml(KIT, TITLES))
    q = root.findall("question[@type='multichoice']")[0]
    fr = [a.get("fraction") for a in q.findall("answer")]
    assert fr == ["100", "0", "0", "0"] and q.find("questiontext/text").text == "Что делает a=b?"
    assert root.find("question[@type='category']/category/text").text == "$course$/top/Модуль 1. Основы"


def test_csv_roundtrip():
    rows = list(csv.reader(StringIO(to_csv(KIT, TITLES))))
    assert rows[0][:3] == ["module", "id", "question"] and rows[1][7] == "A" and rows[1][8] == "Зн1"


def test_review_flag_is_visible_in_all_formats():
    kit = {"modules": [{"moduleId": "m1", "tasks": [], "questions": [dict(KIT["modules"][0]["questions"][0], review="верны два варианта")]}]}
    assert "// ТРЕБУЕТ ПРОВЕРКИ: верны два варианта" in to_gift(kit, TITLES)
    assert "ТРЕБУЕТ ПРОВЕРКИ: верны два варианта" in to_moodle_xml(kit, TITLES)
    assert list(csv.reader(StringIO(to_csv(kit, TITLES))))[1][-1] == "верны два варианта"


def test_gift_keeps_code_line_breaks_and_indent():
    kit = {"modules": [{"moduleId": "m1", "tasks": [], "questions": [dict(
        KIT["modules"][0]["questions"][0], text="Что выведет?\n\nx = 10\nif x > 5:\n    print('a')", options=["1\n2", "3", "4", "5"], answer=0)]}]}
    g = to_gift(kit, TITLES)
    assert "Что выведет?\\n\\nx \\= 10\\nif x > 5\\:\\n    print('a')" in g
    assert "=1\\n2" in g
