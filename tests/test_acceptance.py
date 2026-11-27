"""Lista odbioru. Wszystko na atrapach, bez kluczy i bez sieci."""

from datetime import date, timedelta

from gielda_bot.broker import BrokerError
from gielda_bot.eodhd_client import EodhdError, bars_are_stale
from gielda_bot.indicators import rsi
from gielda_bot.orders import flatten_long, submit_once
from gielda_bot.reports import result_r
from gielda_bot.risk import daily_loss_blocks, drawdown_killed, weekly_loss_blocks
from gielda_bot.safety import redact
from gielda_bot.schedule import describe_cron_1320, hours_from_calendar
from gielda_bot.state import stable_entry_id
from datetime import datetime, timezone

import pandas as pd

from tests.test_orders import Scripted, _client
from tests.test_runner import FakeBroker, settings
from gielda_bot.runner import run_session


def test_acceptance_same_id_timeout_and_no_second_send():
    assert stable_entry_id("SPY", date(2026, 11, 23)) == stable_entry_id("SPY", date(2026, 11, 23))

    class Broker:
        def __init__(self):
            self.submits = 0

        def submit_order(self, payload):
            self.submits += 1
            raise BrokerError("czas", kind="timeout")

        def get_order_by_client_id(self, client_order_id):
            return {"id": "juz-jest", "status": "accepted", "client_order_id": client_order_id}

    broker = Broker()
    response, state = submit_once(broker, {"symbol": "SPY", "client_order_id": stable_entry_id("SPY", date(2026, 11, 23))})
    assert state == "accepted" and response["id"] == "juz-jest" and broker.submits == 1


def test_acceptance_rate_limit_retries_and_auth_does_not():
    limited = Scripted([429, 200])
    client = _client(limited)
    assert client.get_clock()["id"] == "ok"
    assert limited.calls == 2
    denied = Scripted([401])
    client = _client(denied)
    try:
        client.get_account()
    except BrokerError as exc:
        assert exc.kind == "auth"
    assert denied.calls == 1


def test_acceptance_exit_while_stop_is_open_does_not_sell():
    class Sticky:
        def get_orders(self):
            return [{"id": "s", "symbol": "SPY", "side": "sell", "status": "new", "qty": "4", "legs": []}]

        def cancel_order(self, order_id):
            return None

        def submit_order(self, payload):
            raise AssertionError("wiszący stop")

        def get_positions(self):
            return [{"symbol": "SPY", "qty": "10"}]

    assert flatten_long(Sticky(), "SPY", date(2026, 11, 23), "stop")[0] == "unknown"


def test_acceptance_loss_limits_and_drawdown():
    assert daily_loss_blocks([(date(2026, 11, 19), 100), (date(2026, 11, 20), 97)], date(2026, 11, 23))
    assert not daily_loss_blocks([(date(2026, 11, 19), 100), (date(2026, 11, 20), 99)], date(2026, 11, 23))
    week = [(date(2026, 11, 13), 100), (date(2026, 11, 16), 94), (date(2026, 11, 17), 97)]
    assert weekly_loss_blocks(week, date(2026, 11, 18))
    assert drawdown_killed(90_000, 100_000)
    assert not drawdown_killed(95_000, 100_000)


def test_acceptance_holiday_dst_and_half_day():
    broker = FakeBroker()
    broker.calendar = [row for row in broker.calendar if row["date"] != "2026-11-23"]
    report = run_session(broker, settings())
    assert broker.submitted == [] and "zamknięta" in report.text
    summer = datetime(2026, 7, 15, 13, 20, tzinfo=timezone.utc)
    winter = datetime(2026, 11, 23, 13, 20, tzinfo=timezone.utc)
    assert "10 minut" in describe_cron_1320(summer)
    assert "70 minut" in describe_cron_1320(winter)
    half = hours_from_calendar([{"date": "2026-11-27", "open": "09:30", "close": "13:00"}], date(2026, 11, 27))
    assert half.half_day


def test_acceptance_stale_mismatch_secret_quota_and_r(tmp_path):
    broker = FakeBroker()
    broker.account["cash"] = "10"
    report = run_session(broker, settings())
    assert "Rozjazd" in report.text and broker.submitted == []
    assert bars_are_stale([], "2026-11-20")
    masked = redact("api_token=TAJNY&x=1", [])
    assert "TAJNY" not in masked
    assert result_r(10, 100, 98, 10) == 0.5
    frame = pd.Series([float(value) for value in range(30)])
    full = rsi(frame, 2)
    cut = rsi(frame.iloc[:10], 2)
    pd.testing.assert_series_equal(full.iloc[:10], cut)
    from gielda_bot.backup import dump_database, restore_database
    from gielda_bot.store import Store

    url = f"sqlite:///{tmp_path / 'a.sqlite'}"
    store = Store(url)
    store.migrate()
    store.add_signal("r", "SPY", "2026-11-23", False, "acceptance")
    payload = dump_database(url)
    restore_database(url, {key: [] for key in payload})
    restore_database(url, payload)
    from sqlalchemy import select
    from gielda_bot.store import SignalRow

    with store.session() as db:
        assert db.scalars(select(SignalRow)).one().skip_reason == "acceptance"


def test_acceptance_bad_symbol_and_quota_do_not_leak_the_key():
    class Boom:
        def get_eod_historical_stock_market_data(self, *args, **kwargs):
            raise RuntimeError("symbol ZLY.WAR api_token=TAJNY-KLUCZ 429")

        def get_exchange_symbols(self, *args, **kwargs):
            raise RuntimeError("brak")

        def get_historical_splits_data(self, *args, **kwargs):
            return []

        def get_historical_dividends_data(self, *args, **kwargs):
            return []

    from gielda_bot.eodhd_client import EodhdClient

    client = EodhdClient("TAJNY-KLUCZ", official=Boom(), pause_seconds=0)
    try:
        client.daily_bars("ZLY.WAR")
    except EodhdError as exc:
        assert "TAJNY-KLUCZ" not in str(exc)
    else:
        raise AssertionError("zły symbol albo limit miał się wyłożyć")
