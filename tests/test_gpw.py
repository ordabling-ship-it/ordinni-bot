"""Symulator GPW nie dotyka Alpaca i nie handluje bez jawnych reguł."""

from datetime import date, timedelta
from pathlib import Path

from gielda_bot.gpw_sim import BLOCKED_RULES, TEST_RULES, render_report, simulate


def _days(count: int):
    found = []
    day = date(2024, 1, 2)
    while len(found) < count:
        if day.weekday() < 5:
            found.append(day)
        day += timedelta(days=1)
    return found


def _bar(day, close, *, high=None, low=None, opened=None, volume=10_000, adjusted=None):
    opened = close if opened is None else opened
    return {
        "date": day.isoformat(),
        "open": opened,
        "high": high if high is not None else max(opened, close) + 0.2,
        "low": low if low is not None else min(opened, close) - 0.2,
        "close": close,
        "adjusted_close": close if adjusted is None else adjusted,
        "adjusted_high": (high if high is not None else max(opened, close) + 0.2),
        "volume": volume,
    }


def test_without_explicit_exit_rules_nothing_is_opened():
    result = simulate({"TEST": []}, rules=BLOCKED_RULES, sessions=[], universe={})
    assert result["trades"] == []
    assert "nie otwiera" in result["blocked"]
    text = render_report(result)
    assert "GPW" in text and "Alpaca" in text


def test_breakout_fills_next_session_and_gap_is_worse_than_the_stop():
    days = _days(23)
    bars = [_bar(day, 10) for day in days[:20]]
    bars.append(_bar(days[20], 12, high=12.2, low=11.5, opened=10))
    bars.append(_bar(days[21], 12, high=12.4, low=11.5, opened=12))
    bars.append(_bar(days[22], 8, high=9, low=8, opened=9))
    universe = {day.isoformat(): {"TEST"} for day in days}
    result = simulate(
        {"TEST": bars},
        rules=TEST_RULES,
        sessions=days,
        universe=universe,
        equity=100_000,
    )
    assert result["blocked"] is None
    assert result["trades"]
    trade = result["trades"][0]
    assert trade["reason"] == "stop"
    assert trade["exit"] < 11.04
    assert trade["risk_pln"] > 0
    assert "REGUŁY TESTOWE" in result["rules"]
    source = Path("gielda_bot/gpw_sim.py").read_text(encoding="utf-8")
    assert "submit_order" not in source
    assert "AlpacaPaperClient" not in source


def test_zero_volume_and_missing_adjusted_do_not_invent_a_fill():
    days = _days(23)
    bars = [_bar(day, 10, volume=0) for day in days]
    bars[20]["adjusted_close"] = 12
    universe = {day.isoformat(): {"TEST"} for day in days}
    quiet = simulate({"TEST": bars}, rules=TEST_RULES, sessions=days, universe=universe)
    assert quiet["trades"] == []
    naked = [{key: value for key, value in row.items() if key != "adjusted_close"} for row in bars]
    for row in naked:
        row["volume"] = 10_000
    blocked = simulate({"TEST": naked}, rules=TEST_RULES, sessions=days, universe=universe)
    assert blocked["trades"] == []
    assert any("adjusted" in note for note in blocked["notes"])
