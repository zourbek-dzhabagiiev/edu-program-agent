from app.validators.language import check_language, cyrillic_share, strip_technical

RU = "Слушатели учатся строить отчёты в pandas, вызывать df.groupby() и объединять таблицы. ```python\nimport pandas as pd\nfor row in df: print(row)\n```"
EN = "This course teaches students how to build reports with tables and charts using modern tools"


def one(text):
    return check_language([("Элемент", text)])


def test_russian_text_with_code_and_identifiers_is_ok():
    assert one(RU)["status"] == "ok"


def test_short_term_lists_are_not_flagged():
    for text in ("Основы Git: commit, branch, merge, rebase", "Kubernetes: Pods, Deployments, Services, Ingress",
                 "Анализ уязвимостей: SQL injection, XSS, CSRF"):
        assert one(text)["status"] == "ok"


def test_english_sentence_is_flagged():
    res = one(EN)
    assert res["status"] == "warn" and res["flagged"][0]["id"] == "Элемент" and res["flagged"][0]["sample"].startswith("This course")


def test_strip_technical_and_share():
    cleaned = strip_technical("см. https://example.org и `x = 1` файл my_file.py и getUserName")
    assert cleaned == "см. и файл и"
    assert cyrillic_share("Привет мир") == 1.0


def test_unfenced_python_code_in_question_is_not_flagged():
    from app.validators.language import check_language
    code = "Что будет выведено на экран? items = {'apple': 1, 'banana': 2, 'cherry': 3} for item in items: print(item, items[item]) total = len(items)"
    assert check_language([("m2-q3", code)])["status"] == "ok"
    english = "This is a plain English sentence that should still be flagged as not written in Russian at all by the checker"
    assert check_language([("x", english)])["status"] == "warn"
