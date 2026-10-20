from __future__ import annotations

from app.textsafe import ascii_token, clean_name, clean_text, too_long, xml_safe


def test_clean_text_controls_and_breaks():
    assert clean_text("а\x0bб\x00в\r\nг") == "а\nбв\nг"
    assert clean_text("  a\tb \x0c") == "a b"


def test_clean_text_without_strip_keeps_edges():
    assert clean_text(" a\x0b", strip=False) == " a\n"


def test_clean_name_path_and_length():
    assert clean_name("../../etc/pas\x00swd.txt") == "passwd.txt"
    name = clean_name("а" * 300 + ".docx")
    assert len(name) == 120 and name.endswith(".docx")
    assert clean_name('<>:"|?*') == "файл"


def test_xml_safe_recursive():
    data = {"a": ["x\x0by", {"b": "\x01z"}], "n": 3}
    assert xml_safe(data) == {"a": ["x\ny", {"b": "z"}], "n": 3}


def test_ascii_token_and_too_long():
    assert ascii_token("Модуль 1") == "_______1"
    assert ascii_token("") == "part"
    assert too_long("ab", 5, "Поле") is None
    assert "длиннее 5" in too_long("abcdef", 5, "Поле")
