"""Ostrzejsze limity, przepływy pieniędzy i tygodniowa blokada na całej sesji."""

from datetime import date

from gielda_bot.flows import flow_adjusted_equity, flows_by_session
from gielda_bot.risk import clamp_to_stricter_caps, drawdown_killed
from gielda_bot.runner import run_session
from gielda_bot.unlock import run_unlock
from tests.test_runner import FakeBroker, _stamp, settings


def test_stricter_caps_only_reduce_size():
    # 0,25% jeszcze by weszło, ale 1% łącznie z już otwartym ryzykiem obcina.
    assert clamp_to_stricter_caps(24, dist=10, fill=400, equity=100_000, open_risk=900, gross=0) == 10
    # 150% brutto stary limit by puścił, 100% już nie.
    assert clamp_to_stricter_caps(10, dist=10, fill=400, equity=100_000, open_risk=0, gross=100_000) == 0
    assert clamp_to_stricter_caps(10, dist=10, fill=400, equity=100_000, open_risk=0, gross=90_000) == 10


def test_deposit_does_not_lift_the_peak_and_withdrawal_is_not_a_loss():
    points = [(date(2026, 11, 18), 100_000), (date(2026, 11, 19), 150_000), (date(2026, 11, 20), 140_000)]
    flows = flows_by_session(
        [
            {"activity_type": "CSD", "date": "2026-11-19", "net_amount": "50000"},
            {"activity_type": "CSW", "date": "2026-11-20", "net_amount": "-10000"},
        ]
    )
    synthetic, peak = flow_adjusted_equity(points, flows)
    # 19.11 wpłata 50k, więc wynik dnia = 0. 20.11 wypłata 10k i kapitał 140k, czyli wynik 0.
    assert synthetic == 100_000
    assert peak == 100_000
    assert not drawdown_killed(synthetic, peak)
    loss = flow_adjusted_equity(
        [(date(2026, 11, 18), 100_000), (date(2026, 11, 19), 89_000)],
        {},
    )
    assert drawdown_killed(loss[0], loss[1])


def test_weekly_five_percent_blocks_the_whole_session():
    broker = FakeBroker()
    broker.clock["timestamp"] = "2026-11-18T13:20:00Z"
    broker.clock["next_open"] = "2026-11-18T14:30:00Z"
    days = [date(2026, 11, 13), date(2026, 11, 16), date(2026, 11, 17)]
    broker.history = {"timestamp": [_stamp(day) for day in days], "equity": [100_000, 94_000, 97_000]}
    broker.account = {"equity": "97000", "cash": "97000", "long_market_value": "0", "short_market_value": "0"}
    fresh = __import__("gielda_bot.timeutil", fromlist=["parse_time"]).parse_time("2026-11-18T13:19:00Z")
    for symbol, quote in list(broker.quotes.items()):
        broker.quotes[symbol] = type(quote)(quote.bid, quote.ask, fresh)
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "Tygodniowa strata" in report.text
    assert report.exit_code == 0


def test_unlock_refuses_without_the_env_flag(monkeypatch):
    monkeypatch.delenv("GIELDA_UNLOCK_CRITICAL", raising=False)
    report = run_unlock(settings())
    assert report.exit_code == 2
    assert "GIELDA_KILL_SWITCH" in report.text
    assert "KEYID" not in report.text
