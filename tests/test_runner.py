"""Sesja dzienna na podmienionym API: żadnych prawdziwych kluczy, żadnej sieci."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from gielda_bot.broker import BrokerError
from gielda_bot.config import KILL_WATCHLIST, UNIVERSE
from gielda_bot.journal import JOURNAL_HEADER, weekly_summary
from gielda_bot.main import main
from gielda_bot.market import Quote, history_points
from gielda_bot.runner import run_session
from gielda_bot.settings import Settings
from gielda_bot.state import ClosedTrade, make_entry_id, make_exit_id, stable_entry_id
from gielda_bot.timeutil import parse_time, session_date

TODAY = date(2026, 11, 23)
PREV = date(2026, 11, 20)
NOW = "2026-11-23T13:20:00Z"
PAPER = "https://paper-api.alpaca.markets"


def settings(**overrides) -> Settings:
    values = dict(
        base_url=PAPER,
        api_key_id="KEYID",
        api_secret="SECRET",
        dry_run=False,
        kill_switch=False,
        flatten=False,
        data_feed="iex",
    )
    values.update(overrides)
    return Settings(**values)


def _weekdays_ending(end: date, count: int) -> list[date]:
    found = []
    day = end
    while len(found) < count:
        if day.weekday() < 5:
            found.append(day)
        day -= timedelta(days=1)
    return sorted(found)


def _dip_prices(count: int) -> np.ndarray:
    close = 100 + np.arange(count) * 0.15
    close[-2] = close[-3] * 0.97
    close[-1] = close[-2] * 0.97
    return close


def _frame(days: list[date]) -> pd.DataFrame:
    close = _dip_prices(len(days))
    opened = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "Open": opened,
            "High": np.maximum(opened, close) * 1.005,
            "Low": np.minimum(opened, close) * 0.995,
            "Close": close,
        },
        index=pd.DatetimeIndex(pd.to_datetime(days)),
    )


def _stamp(day: date) -> int:
    # 21:00 UTC jest tego samego dnia kalendarzowego w Nowym Jorku (lato i zima).
    return int(datetime(day.year, day.month, day.day, 21, 0, tzinfo=timezone.utc).timestamp())


class FakeBroker:
    def __init__(self):
        days = _weekdays_ending(PREV, 260)
        self.frames = {symbol: _frame(days) for symbol in UNIVERSE}
        self.clock = {
            "timestamp": NOW,
            "is_open": False,
            "next_open": "2026-11-23T14:30:00Z",
            "next_close": "2026-11-23T21:00:00Z",
        }
        future = _weekdays_ending(TODAY + timedelta(days=10), 8)
        self.calendar = [{"date": day.isoformat(), "open": "09:30", "close": "16:00"} for day in sorted(set(days) | set(future) | {TODAY})]
        self.account = {
            "equity": "100000",
            "last_equity": "100000",
            "cash": "100000",
            "long_market_value": "0",
            "short_market_value": "0",
        }
        self.positions = []
        self.orders = []
        history_days = days[-15:]
        self.history = {"timestamp": [_stamp(day) for day in history_days], "equity": [100000.0] * len(history_days)}
        quote_time = parse_time("2026-11-23T13:19:00Z")
        self.quotes = {}
        for symbol, frame in self.frames.items():
            last = float(frame["Close"].iloc[-1])
            self.quotes[symbol] = Quote(bid=last - 0.05, ask=last + 0.05, time=quote_time)
        self.watchlists = []
        self.submitted = []
        self.cancelled = []
        self.replaced = []
        self.created = []
        self.fail_on = None
        self.naked = False
        self.fail_message = "awaria"

    def _maybe_fail(self, name: str):
        if self.fail_on == name:
            raise BrokerError(self.fail_message)

    def get_clock(self):
        self._maybe_fail("get_clock")
        return self.clock

    def get_calendar(self, start, end):
        self._maybe_fail("get_calendar")
        return self.calendar

    def get_account(self):
        self._maybe_fail("get_account")
        return self.account

    def get_positions(self):
        self._maybe_fail("get_positions")
        return self.positions

    def get_orders(self):
        self._maybe_fail("get_orders")
        return self.orders

    def get_portfolio_history(self):
        self._maybe_fail("get_portfolio_history")
        return self.history

    def list_watchlists(self):
        return self.watchlists

    def create_kill_switch(self):
        self.created.append(KILL_WATCHLIST)
        return {"name": KILL_WATCHLIST}

    def daily_bars(self, symbols, start, end):
        self._maybe_fail("daily_bars")
        return {symbol: self.frames[symbol] for symbol in symbols}

    def latest_quotes(self, symbols):
        self._maybe_fail("latest_quotes")
        return {symbol: self.quotes[symbol] for symbol in symbols}

    def submit_order(self, payload):
        self.submitted.append(payload)
        if self.naked:
            return {"id": f"naked-{len(self.submitted)}", "order_class": "simple", "status": "accepted"}
        legs = []
        if payload.get("order_class") in ("oto", "bracket"):
            legs = [
                {
                    "id": f"leg-{len(self.submitted)}",
                    "type": "stop",
                    "side": "sell",
                    "stop_price": payload["stop_loss"]["stop_price"],
                    "status": "held",
                }
            ]
        return {
            "id": f"id-{len(self.submitted)}",
            "order_class": payload.get("order_class"),
            "legs": legs,
            "status": "accepted",
        }

    def cancel_order(self, order_id):
        self.cancelled.append(order_id)
        for order in self.orders:
            if str(order.get("id")) == str(order_id):
                order["status"] = "canceled"
            for leg in order.get("legs") or []:
                if str(leg.get("id")) == str(order_id):
                    leg["status"] = "canceled"

    def replace_stop(self, order_id, stop_price):
        self.replaced.append((order_id, stop_price))
        return {"id": order_id, "stop_price": stop_price}


def _hold(broker: FakeBroker, symbol: str, qty: int, entry: float, stop: float):
    """Dokłada spójną długą pozycję, którą bot sam otworzył wczoraj."""
    broker.orders.append(
        {
            "id": f"entry-{symbol}",
            "client_order_id": make_entry_id(symbol, PREV, stop, 250),
            "symbol": symbol,
            "side": "buy",
            "status": "filled",
            "qty": str(qty),
            "filled_qty": str(qty),
            "filled_avg_price": f"{entry:.2f}",
            "filled_at": "2026-11-20T14:30:00Z",
            "submitted_at": "2026-11-20T13:20:00Z",
            "legs": [
                {
                    "id": f"stop-{symbol}",
                    "type": "stop",
                    "side": "sell",
                    "status": "new",
                    "stop_price": f"{stop:.2f}",
                    "qty": str(qty),
                    "filled_qty": "0",
                }
            ],
        }
    )
    broker.positions.append(
        {"symbol": symbol, "qty": str(qty), "avg_entry_price": f"{entry:.2f}", "side": "long"}
    )


def test_happy_path_submits_oto_buys_with_stops_and_journal(capsys):
    broker = FakeBroker()
    report = run_session(broker, settings())
    buys = [order for order in broker.submitted if order["side"] == "buy"]
    assert report.exit_code == 0
    assert buys, report.text
    assert len(buys) <= 2  # trzeci ETF odpada przez korelację > 0,7
    symbols = [order["symbol"] for order in buys]
    assert symbols == sorted(symbols)
    assert len(symbols) == len(set(symbols))
    for order in buys:
        assert order["order_class"] == "oto"
        assert order["time_in_force"] == "gtc"
        assert order["type"] == "market"
        assert int(order["qty"]) >= 1
        stop = float(order["stop_loss"]["stop_price"])
        assert stop > 0
        assert order["client_order_id"] == stable_entry_id(order["symbol"], TODAY)
    for line in report.text.splitlines():
        if line.startswith(TODAY.isoformat()) and ",entry," in line:
            risk = float(line.split(",")[9])
            assert risk <= 100_000 * 0.0025 + 0.02
    assert not [order for order in broker.submitted if order["side"] == "sell"]
    assert JOURNAL_HEADER in report.text
    assert "date,instrument,direction,reason,entry,SL,TP,RR,qty,risk_USD,risk_pct,result_R" in report.text
    printed = capsys.readouterr()
    assert printed.out == ""


def pytest_approx(value):
    return value


def test_dry_run_logs_orders_without_submitting():
    broker = FakeBroker()
    report = run_session(broker, settings(dry_run=True))
    assert broker.submitted == []
    assert broker.created == []
    assert "DRY-RUN" in report.text
    assert "wejście long" in report.text
    assert report.exit_code == 0


def test_stale_quotes_block_every_entry():
    broker = FakeBroker()
    stale = parse_time("2026-11-18T21:00:00Z")
    for symbol in list(broker.quotes):
        quote = broker.quotes[symbol]
        broker.quotes[symbol] = Quote(quote.bid, quote.ask, stale)
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "nieświeże" in report.text
    assert report.exit_code == 1


def test_api_error_blocks_entries_and_redacts_secret():
    broker = FakeBroker()
    broker.fail_on = "get_account"
    broker.fail_message = "awaria SUPERSECRETKEY99"
    report = run_session(broker, settings(api_key_id="SUPERSECRETKEY99", api_secret="INNYSEKRET99"))
    assert broker.submitted == []
    assert report.exit_code == 1
    assert "SUPERSECRETKEY99" not in report.text
    assert "INNYSEKRET99" not in report.text
    assert "Błąd API" in report.text


def test_position_mismatch_blocks_entries():
    broker = FakeBroker()
    broker.positions = [{"symbol": "SPY", "qty": "5", "avg_entry_price": "400", "side": "long"}]
    broker.account = {
        "equity": "100000",
        "cash": "98000",
        "long_market_value": "2000",
        "short_market_value": "0",
    }
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "nie pochodzi ze zleceń tego bota" in report.text
    assert report.exit_code == 1


def test_balance_mismatch_blocks_entries():
    broker = FakeBroker()
    broker.account["cash"] = "50000"  # equity zostaje 100000, więc rachunek się nie zgadza
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "Rozjazd salda" in report.text
    assert report.exit_code == 1


def test_no_averaging_down_into_an_open_symbol():
    broker = FakeBroker()
    last = float(broker.frames["DIA"]["Close"].iloc[-1])
    qty = 10
    _hold(broker, "DIA", qty, last, last - 5)
    market_value = qty * last
    broker.account = {
        "equity": "100000",
        "cash": str(100000 - market_value),
        "long_market_value": str(market_value),
        "short_market_value": "0",
    }
    report = run_session(broker, settings())
    buys = [order["symbol"] for order in broker.submitted if order["side"] == "buy"]
    assert "DIA" not in buys
    assert "już mamy pozycję" in report.text
    assert report.exit_code == 0


def test_kill_switch_flattens_and_persists_and_blocks_entries():
    broker = FakeBroker()
    _hold(broker, "SPY", 100, 450, 430)
    broker.account = {
        "equity": "89000",
        "cash": "55000",
        "long_market_value": "34000",
        "short_market_value": "0",
    }
    broker.quotes["SPY"] = Quote(339.9, 340.1, parse_time("2026-11-23T13:19:00Z"))
    days = _weekdays_ending(PREV, 15)
    equities = [100000.0] * (len(days) - 1) + [89000.0]
    broker.history = {"timestamp": [_stamp(day) for day in days], "equity": equities}
    report = run_session(broker, settings())
    sells = [order for order in broker.submitted if order["side"] == "sell"]
    buys = [order for order in broker.submitted if order["side"] == "buy"]
    assert broker.created == [KILL_WATCHLIST]
    assert broker.cancelled == ["stop-SPY"]
    assert len(sells) == 1
    assert sells[0]["qty"] == "100"
    assert sells[0]["client_order_id"].startswith("g2aX-SPY-")
    assert buys == []
    assert "10%" in report.text
    assert report.killed is True
    assert report.exit_code == 1


def test_existing_kill_flag_blocks_even_after_equity_recovers():
    broker = FakeBroker()
    broker.watchlists = [{"name": KILL_WATCHLIST, "symbols": ["SPY"]}]
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert broker.created == []
    assert "GIELDA_KILL_SWITCH" in report.text
    assert report.exit_code == 0


def test_manual_kill_switch_does_not_flatten_or_grow_size():
    broker = FakeBroker()
    last = float(broker.frames["DIA"]["Close"].iloc[-1])
    _hold(broker, "DIA", 10, last, last - 5)
    market_value = 10 * last
    broker.account = {
        "equity": "100000",
        "cash": str(100000 - market_value),
        "long_market_value": str(market_value),
        "short_market_value": "0",
    }
    report = run_session(broker, settings(kill_switch=True))
    assert broker.submitted == []
    assert "KILL_SWITCH=1" in report.text
    assert report.exit_code == 0


def test_daily_loss_blocks_entries_without_failing_the_run():
    broker = FakeBroker()
    days = _weekdays_ending(PREV, 15)
    equities = [100000.0] * (len(days) - 1) + [97000.0]
    broker.history = {"timestamp": [_stamp(day) for day in days], "equity": equities}
    broker.account = {
        "equity": "97000",
        "cash": "97000",
        "long_market_value": "0",
        "short_market_value": "0",
    }
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "Dzienna strata" in report.text
    assert report.exit_code == 0


def test_holiday_and_outside_window_do_not_trade():
    holiday = FakeBroker()
    holiday.calendar = [row for row in holiday.calendar if row["date"] != TODAY.isoformat()]
    holiday_report = run_session(holiday, settings())
    assert holiday.submitted == []
    assert holiday_report.exit_code == 0
    assert "zamknięta" in holiday_report.text

    late = FakeBroker()
    late.clock["next_open"] = "2026-11-23T18:00:00Z"
    late_report = run_session(late, settings())
    assert late.submitted == []
    assert late_report.exit_code == 0
    assert "Poza oknem" in late_report.text


def test_entry_without_stop_in_the_response_is_cancelled():
    broker = FakeBroker()
    broker.naked = True
    report = run_session(broker, settings())
    assert broker.cancelled
    assert report.exit_code == 1
    assert "bez stopu" in report.text
    assert all(order["order_class"] == "oto" for order in broker.submitted if order["side"] == "buy")


def test_weekly_summary_has_the_required_stats():
    moment = datetime(2026, 11, 20, 16, 0, tzinfo=timezone.utc)
    trades = [
        ClosedTrade("SPY", "long", moment, moment, 100, 101, 98, 10, 20, 10, 0.5, "signal_exit"),
        ClosedTrade("GLD", "long", moment, moment, 100, 99, 98, 10, 20, -10, -0.5, "stop"),
    ]
    iso = date(2026, 11, 20).isocalendar()
    text = weekly_summary(
        trades,
        [(date(2026, 11, 18), 100000), (date(2026, 11, 20), 100000)],
        (iso[0], iso[1]),
    )
    assert "Liczba transakcji: 2" in text
    assert "Skuteczność" in text
    assert "Expectancy" in text
    assert "MaxDD" in text
    assert "Poprawka:" in text
    assert "2a MR RSI(2)" in text


def test_midnight_utc_history_keeps_the_session_date():
    stamp = int(datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc).timestamp())
    points = history_points({"timestamp": [stamp], "equity": [100000]})
    assert points == [(date(2026, 11, 20), 100000.0)]
    assert session_date(parse_time("2026-11-20T05:00:00Z")) == date(2026, 11, 20)


def test_negative_expectancy_after_fifty_trades_blocks_new_entries():
    broker = FakeBroker()
    for index in range(50):
        day = date(2024, 1, 2) + timedelta(days=index)
        broker.orders.append(
            {
                "id": f"e{index}",
                "client_order_id": make_entry_id("SPY", day, 90, 100),
                "symbol": "SPY",
                "side": "buy",
                "status": "filled",
                "qty": "1",
                "filled_qty": "1",
                "filled_avg_price": "100",
                "filled_at": f"{day.isoformat()}T14:30:00Z",
                "submitted_at": f"{day.isoformat()}T13:20:00Z",
                "legs": [],
            }
        )
        broker.orders.append(
            {
                "id": f"x{index}",
                "client_order_id": make_exit_id("SPY", day, "stop"),
                "symbol": "SPY",
                "side": "sell",
                "status": "filled",
                "qty": "1",
                "filled_qty": "1",
                "filled_avg_price": "99",
                "filled_at": f"{day.isoformat()}T18:00:00Z",
                "submitted_at": f"{day.isoformat()}T18:00:00Z",
            }
        )
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "strategia jest wyłączona" in report.text
    assert report.exit_code == 0


def test_main_refuses_live_endpoint(capsys):
    code = main(
        environ={
            "ALPACA_BASE_URL": "https://api.alpaca.markets",
            "ALPACA_API_KEY_ID": "KEYID",
            "ALPACA_API_SECRET_KEY": "SECRET",
        }
    )
    assert code == 2
    assert "SECRET" not in capsys.readouterr().out


def test_main_dry_run_with_fake_broker(capsys):
    code = main(
        environ={
            "ALPACA_BASE_URL": PAPER,
            "ALPACA_API_KEY_ID": "KEYID",
            "ALPACA_API_SECRET_KEY": "SECRET",
            "DRY_RUN": "1",
        },
        broker_factory=lambda _settings: FakeBroker(),
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "DRY-RUN" in output
    assert "KEYID" not in output
    assert "SECRET" not in output
    logged = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    assert logged and logged[-1]["run_id"]
    assert logged[-1]["event"] == "finished"
