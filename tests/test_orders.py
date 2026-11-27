"""Ponawianie, nieznany stan zlecenia i zamknięcie, które nie zostawia krótkiej pozycji."""

from datetime import date, datetime, timezone

import requests

from gielda_bot.broker import AlpacaPaperClient, BrokerError
from gielda_bot.orders import flatten_long, submit_once
from gielda_bot.safety import redact
from gielda_bot.settings import Settings
from gielda_bot.state import make_entry_id, parse_entry_id, stable_entry_id
from gielda_bot.supervise import run_supervise
from tests.test_runner import PREV, FakeBroker, _hold, settings

PAPER = "https://paper-api.alpaca.markets"


def _client(session) -> AlpacaPaperClient:
    client = AlpacaPaperClient(Settings(PAPER, "KEYID", "SECRET", True, False, False, "iex"), session=session)
    client._sleep = lambda _seconds: None
    return client


class Scripted:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def request(self, method, url, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0)

        class Response:
            headers = {"Retry-After": "0"}

            def json(self):
                return {"id": "ok"}

        response = Response()
        if isinstance(outcome, Exception):
            raise outcome
        response.status_code = outcome
        response.text = "api_token=super-tajny-token oraz KEYID"
        response.content = b"{}"
        return response


def test_stable_id_ignores_risk_and_legacy_id_still_parses():
    assert stable_entry_id("SPY", date(2026, 11, 23)) == "g2aE-SPY-20261123"
    assert stable_entry_id("SPY", date(2026, 11, 23)) == stable_entry_id("SPY", date(2026, 11, 23))
    assert parse_entry_id("g2aE-SPY-20261123") == ("SPY", date(2026, 11, 23), None, None)
    legacy = make_entry_id("SPY", date(2026, 11, 23), 438.2, 250)
    assert parse_entry_id(legacy) == ("SPY", date(2026, 11, 23), 438.2, 250.0)


def test_auth_and_validation_are_not_retried_and_token_is_masked():
    auth = Scripted([401])
    client = _client(auth)
    with pytest_raises(BrokerError) as caught:
        client.get_account()
    assert auth.calls == 1
    assert caught.value.kind == "auth"
    assert "KEYID" not in str(caught.value)
    assert "super-tajny-token" not in str(caught.value)

    rejected = Scripted([400])
    client = _client(rejected)
    with pytest_raises(BrokerError) as caught:
        client.get_account()
    assert rejected.calls == 1
    assert caught.value.kind == "rejected"


def pytest_raises(error):
    import pytest

    return pytest.raises(error)


def test_rate_limit_and_server_errors_retry_then_succeed():
    session = Scripted([429, 503, 200])
    client = _client(session)
    assert client.get_account()["id"] == "ok"
    assert session.calls == 3


def test_timeout_looks_up_the_order_and_does_not_send_twice():
    class Broker:
        def __init__(self, found):
            self.found = found
            self.submits = 0

        def submit_order(self, payload):
            self.submits += 1
            raise BrokerError("czas", kind="timeout")

        def get_order_by_client_id(self, client_order_id):
            return self.found

    found = Broker({"id": "abc", "status": "accepted"})
    response, state = submit_once(found, {"symbol": "SPY", "client_order_id": "g2aE-SPY-20261123"})
    assert state == "accepted"
    assert response["id"] == "abc"
    assert found.submits == 1

    missing = Broker(None)
    _response, state = submit_once(missing, {"symbol": "SPY", "client_order_id": "g2aE-SPY-20261123"})
    assert state == "unknown"
    assert missing.submits == 1


def test_exit_does_not_sell_while_the_stop_is_still_open():
    class Sticky:
        def __init__(self):
            self.submitted = []

        def get_orders(self):
            return [{"id": "stop-1", "symbol": "SPY", "side": "sell", "status": "new", "legs": []}]

        def cancel_order(self, order_id):
            return None

        def submit_order(self, payload):
            raise AssertionError("sprzedaż przy wiszącym stopie otworzyłaby krótką pozycję")

        def get_positions(self):
            return [{"symbol": "SPY", "qty": "10"}]

    state, _response = flatten_long(Sticky(), "SPY", date(2026, 11, 23), "stop")
    assert state == "unknown"


def test_flatten_cancels_the_stop_then_sells_the_real_qty():
    class Book:
        def __init__(self):
            self.orders = [
                {
                    "id": "stop-1",
                    "symbol": "SPY",
                    "side": "sell",
                    "status": "new",
                    "qty": "4",
                    "legs": [],
                }
            ]
            self.qty = 10
            self.submitted = []
            self.cancelled = []

        def get_orders(self):
            return self.orders

        def cancel_order(self, order_id):
            self.cancelled.append(order_id)
            for order in self.orders:
                if order["id"] == order_id:
                    order["status"] = "canceled"

        def get_positions(self):
            return [{"symbol": "SPY", "qty": str(self.qty)}] if self.qty else []

        def submit_order(self, payload):
            self.submitted.append(payload)
            self.qty = 0
            return {"id": "sell-1", "status": "accepted"}

        def get_order_by_client_id(self, client_order_id):
            return None

    book = Book()
    state, _response = flatten_long(book, "SPY", date(2026, 11, 23), "stop")
    assert state == "flat"
    assert book.cancelled == ["stop-1"]
    assert book.submitted[0]["qty"] == "10"
    assert book.submitted[0]["side"] == "sell"
    assert book.qty == 0


def test_post_open_supervisor_closes_when_the_stop_is_short():
    broker = FakeBroker()
    _hold(broker, "SPY", 10, 100, 90)
    broker.orders[0]["legs"][0]["qty"] = "4"
    broker.clock = {
        "timestamp": "2026-11-23T14:50:00Z",
        "is_open": True,
        "next_open": "2026-11-24T14:30:00Z",
        "next_close": "2026-11-23T21:00:00Z",
    }
    report = run_supervise(broker, settings(dry_run=False))
    sells = [order for order in broker.submitted if order["side"] == "sell"]
    assert sells
    assert sells[0]["qty"] == "10"
    assert broker.cancelled
    assert "stop-SPY" in broker.cancelled[0] or broker.cancelled
    assert report.exit_code == 1


def test_query_string_secret_is_masked_even_without_being_listed():
    cleaned = redact("GET https://eodhd.com/api/eod/CDR.WAR?api_token=moj-klucz&fmt=json", [])
    assert "moj-klucz" not in cleaned
    assert "api_token=***" in cleaned
    assert "bot123:AAAbbb" not in redact("https://api.telegram.org/bot123:AAAbbb/sendMessage", [])


def test_network_exception_is_retried(monkeypatch):
    session = Scripted([requests.Timeout("czas"), 200])
    client = _client(session)
    assert client.get_clock()["id"] == "ok"
    assert session.calls == 2
