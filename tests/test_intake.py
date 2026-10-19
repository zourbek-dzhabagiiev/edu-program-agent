

def test_weeks_in_text_requires_named_term():
    from app.pipeline.intake import _weeks_in_text
    assert not _weeks_in_text("Всего 16 часов, заниматься очно два раза в неделю по 2 часа.")
    assert _weeks_in_text("Учимся очно-заочно, срок 4 недели.")
    assert _weeks_in_text("в течение двух недель".replace("двух недель", "две недели"))
    assert _weeks_in_text("Срок обучения: 6 нед.")
    assert _weeks_in_text("недель: 4")
