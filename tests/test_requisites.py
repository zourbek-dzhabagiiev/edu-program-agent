from app.validators.requisites import check_requisites, find_unverified_mentions


def people(text):
    return check_requisites([("Задание", text)])["found"]


def mentions(text, urls=()):
    return [m["fragment"] for m in find_unverified_mentions([("Слайд", text)], urls)]


def test_names_and_signatures_found():
    assert people("Преподаватель Иванов И. И.")
    assert people("Подготовил И. И. Иванов")
    assert people("подпись: Петров")


def test_ordinary_text_not_flagged():
    for text in ("Подпись Оси на графике", "приказ ФСТЭК № 17", "дата операции 01.09.2025", "Модуль 1. Введение", "pandas 2.2"):
        assert people(text) == [], text


def test_unverified_mentions_found():
    assert "273-ФЗ" in mentions("согласно 273-ФЗ")
    assert any("Приказ № 15 от 01.09.2025" in m for m in mentions("Приказ № 15 от 01.09.2025 о порядке"))
    assert any(m.startswith("ГОСТ Р 7.0.5") for m in mentions("оформление по ГОСТ Р 7.0.5"))
    assert "06.001" in mentions("профстандарт 06.001 Программист")
    assert "https://other.example/a" in mentions("читайте https://other.example/a")


def test_confirmed_url_and_plain_numbers_pass():
    assert mentions("документация https://docs.python.org/3/", ["https://docs.python.org/3"]) == []
    assert mentions("версия 3.12 и 06.2025") == []
