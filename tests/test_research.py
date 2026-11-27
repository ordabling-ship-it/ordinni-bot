"""Notatka analityczna nie ma dojścia do zleceń."""

from gielda_bot.research import build_note


def test_morning_note_marks_missing_data_and_forbids_orders():
    text = build_note("morning")
    assert "BRAK DANYCH" in text
    assert "nie składa zleceń" in text
    assert "morning-note" not in text or "Notatka poranna" in text


def test_unknown_note_is_rejected():
    try:
        build_note("kupuj")
    except ValueError as exc:
        assert "Nieznana" in str(exc)
    else:
        raise AssertionError("zła notatka powinna być odrzucona")
