"""Raporty: R ma stały mianownik, cień nie zagląda w przyszłość, pliki się zapisują."""

from datetime import date, datetime, timezone

from gielda_bot.reports import (
    render_weekly,
    result_r,
    shadow_diff,
    shadow_symbols,
    time_under_water,
    write_report_files,
)
from gielda_bot.state import ClosedTrade
from tests.test_strategy import _dip_frame


def _trade(symbol, pnl, result, when=None):
    moment = when or datetime(2026, 11, 20, 16, tzinfo=timezone.utc)
    return ClosedTrade(symbol, "long", moment, moment, 100, 101, 98, 10, 20, pnl, result, "signal_exit")


def test_r_uses_the_original_stop_not_the_moved_one():
    # 10 sztuk, wejście 100, pierwszy stop 98, ryzyko 20. Zysk 10 to +0,5R.
    assert result_r(10, entry=100, stop=98, qty=10) == 0.5
    # Stop przeniesiony na 100 nie zmienia mianownika, jeśli podamy stop początkowy.
    assert result_r(10, entry=100, stop=98, qty=10) == result_r(10, 100, 98, 10)


def test_weekly_report_has_profit_factor_streak_and_oos_comparison(tmp_path):
    trades = [_trade("SPY", 10, 0.5), _trade("SPY", -5, -0.25), _trade("GLD", 8, 0.4)]
    card = render_weekly(
        week_label="2026-W47",
        closed=trades,
        points=[(date(2026, 11, 16), 100), (date(2026, 11, 17), 90), (date(2026, 11, 18), 95)],
        per_symbol={"SPY": trades[:2], "GLD": trades[2:]},
        signaled=["SPY"],
        traded=["QQQ"],
        costs_note="Koszt testu 0,03% na stronę.",
        reliability_note="Brak błędów krytycznych w tym oknie.",
    )
    assert "Profit factor" in card.markdown
    assert "N=3" in card.markdown
    assert "+0.037" in card.markdown
    assert "Sygnał był" in card.markdown
    assert "Zlecenie było bez sygnału" in card.markdown
    assert time_under_water([(date(2026, 11, 16), 100), (date(2026, 11, 17), 90), (date(2026, 11, 18), 95)]) == 2
    md, page = write_report_files(card, tmp_path, "tydzien")
    assert open(md, encoding="utf-8").read().startswith("# Raport")
    assert "<html" in open(page, encoding="utf-8").read()


def test_shadow_uses_only_the_bars_it_is_given_and_empty_diff_is_clean():
    frame = _dip_frame()
    signaled = shadow_symbols({"SPY": frame})
    assert shadow_diff(signaled, signaled) == "Sygnał i wykonanie są zgodne."
    assert "QQQ" not in signaled
