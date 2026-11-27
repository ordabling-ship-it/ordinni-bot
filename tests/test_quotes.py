"""Świeżość kwotowania przed otwarciem: zima, lato i kwotowanie sprzed dwóch sesji."""

from datetime import date, datetime, timezone

from gielda_bot.market import Quote
from gielda_bot.runner import run_session
from tests.test_runner import FakeBroker, settings


def _quote(stamp: str) -> Quote:
    return Quote(100.0, 100.1, datetime.fromisoformat(stamp.replace("Z", "+00:00")))


def test_winter_0820_accepts_the_previous_close_and_summer_0920_accepts_premarket():
    # Wtorek 13 stycznia 2026, 13:20 UTC = 8:20 EST, 70 minut przed otwarciem.
    winter_now = datetime(2026, 1, 13, 13, 20, tzinfo=timezone.utc)
    monday_close = _quote("2026-01-12T21:00:00Z")
    assert monday_close.usable_before_open(winter_now, date(2026, 1, 12))
    friday_before = _quote("2026-01-09T21:00:00Z")
    assert not friday_before.usable_before_open(winter_now, date(2026, 1, 12))

    # Środa 15 lipca 2026, 13:20 UTC = 9:20 EDT, 10 minut przed otwarciem.
    summer_now = datetime(2026, 7, 15, 13, 20, tzinfo=timezone.utc)
    premarket = _quote("2026-07-15T13:00:00Z")
    assert premarket.usable_before_open(summer_now, date(2026, 7, 14))
    two_sessions_ago = _quote("2026-07-13T20:00:00Z")
    assert not two_sessions_ago.usable_before_open(summer_now, date(2026, 7, 14))


def test_winter_monday_open_uses_friday_close_but_two_sessions_ago_blocks():
    broker = FakeBroker()
    # 23 listopada 2026, 13:20 UTC = 8:20 EST. Poprzednia sesja to piątek 20 listopada.
    friday_close = datetime.fromisoformat("2026-11-20T21:00:00+00:00")
    for symbol, quote in list(broker.quotes.items()):
        broker.quotes[symbol] = Quote(quote.bid, quote.ask, friday_close)
    report = run_session(broker, settings())
    assert "nieświeże" not in report.text
    assert broker.submitted
    assert report.exit_code == 0
    assert report.run_id

    old = FakeBroker()
    wednesday = datetime.fromisoformat("2026-11-18T21:00:00+00:00")
    for symbol, quote in list(old.quotes.items()):
        old.quotes[symbol] = Quote(quote.bid, quote.ask, wednesday)
    blocked = run_session(old, settings())
    assert blocked.exit_code == 1
    assert old.submitted == []
    assert "nieświeże" in blocked.text


def test_outside_the_window_is_not_a_failure_even_if_the_quote_is_old():
    broker = FakeBroker()
    broker.clock["timestamp"] = "2026-11-23T05:18:00Z"
    broker.clock["next_open"] = "2026-11-23T14:30:00Z"
    old = datetime.fromisoformat("2026-11-18T21:00:00+00:00")
    for symbol, quote in list(broker.quotes.items()):
        broker.quotes[symbol] = Quote(quote.bid, quote.ask, old)
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert report.exit_code == 0
    assert "Poza oknem" in report.text

    broken = FakeBroker()
    broken.clock["timestamp"] = "2026-11-23T05:18:00Z"
    broken.clock["next_open"] = "2026-11-23T14:30:00Z"
    broken.account["cash"] = "10"
    mismatch = run_session(broken, settings())
    assert mismatch.exit_code == 1
    assert "Rozjazd" in mismatch.text
