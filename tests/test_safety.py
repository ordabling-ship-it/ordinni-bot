"""Twarde wymagania: tylko paper, żadnych sekretów w tekście, każde kupno ma stop."""

from datetime import date

import pytest

from gielda_bot.broker import AlpacaPaperClient, BrokerError
from gielda_bot.safety import (
    PaperEndpointError,
    SafetyError,
    assert_paper_base,
    data_path_allowed,
    order_confirms_stop,
    redact,
    risk_fraction,
    trading_path_allowed,
    validate_entry_order,
    validate_exit_sell,
)
from gielda_bot.settings import Settings, load_settings
from gielda_bot.state import make_entry_id, parse_entry_id


PAPER = "https://paper-api.alpaca.markets"


def test_paper_url_accepted_and_live_rejected():
    assert assert_paper_base(PAPER) == PAPER
    assert assert_paper_base(PAPER + "/") == PAPER
    for bad in (
        "",
        "https://api.alpaca.markets",
        "https://api.alpaca.markets/",
        "https://broker-api.alpaca.markets",
        "http://paper-api.alpaca.markets",
        "https://paper-api.alpaca.markets.evil.com",
        "https://user:pass@paper-api.alpaca.markets",
        "https://paper-api.alpaca.markets/v2/account",
        "https://paper-api.alpaca.markets?x=1",
        "https://live.alpaca.markets",
    ):
        with pytest.raises(PaperEndpointError):
            assert_paper_base(bad)


def test_missing_keys_and_default_dry_run():
    with pytest.raises(Exception):
        load_settings({"ALPACA_BASE_URL": PAPER})
    settings = load_settings(
        {
            "ALPACA_BASE_URL": PAPER,
            "ALPACA_API_KEY_ID": "KEYID",
            "ALPACA_API_SECRET_KEY": "SECRET",
        }
    )
    assert settings.dry_run is True
    assert settings.kill_switch is False
    assert "KEYID" not in repr(settings)
    assert "SECRET" not in repr(settings)
    trading = load_settings(
        {
            "ALPACA_BASE_URL": PAPER,
            "ALPACA_API_KEY_ID": "KEYID",
            "ALPACA_API_SECRET_KEY": "SECRET",
            "DRY_RUN": "0",
            "KILL_SWITCH": "1",
        }
    )
    assert trading.dry_run is False
    assert trading.kill_switch is True


def test_live_client_does_not_touch_network():
    class Boom:
        def request(self, *args, **kwargs):
            raise AssertionError("nie wolno wołać sieci przy złym adresie")

    settings = Settings(PAPER, "KEYID", "SECRET", True, False, False, "iex")
    settings.base_url = "https://api.alpaca.markets"
    with pytest.raises(PaperEndpointError):
        AlpacaPaperClient(settings, session=Boom())


def test_trading_allowlist_blocks_transfers_and_account_settings():
    assert trading_path_allowed("GET", "/v2/account")
    assert trading_path_allowed("GET", "/v2/account/portfolio/history")
    assert trading_path_allowed("GET", "/v2/clock")
    assert trading_path_allowed("GET", "/v2/calendar")
    assert trading_path_allowed("GET", "/v2/positions")
    assert trading_path_allowed("GET", "/v2/orders")
    assert trading_path_allowed("POST", "/v2/orders")
    assert trading_path_allowed("DELETE", "/v2/orders/abc")
    assert trading_path_allowed("PATCH", "/v2/orders/abc")
    assert trading_path_allowed("POST", "/v2/watchlists")
    assert not trading_path_allowed("PATCH", "/v2/account/configurations")
    assert not trading_path_allowed("GET", "/v2/account/configurations")
    assert not trading_path_allowed("POST", "/v2/transfers")
    assert not trading_path_allowed("POST", "/v2/ach_relationships")
    assert not trading_path_allowed("POST", "/v2/journals")
    assert not trading_path_allowed("DELETE", "/v2/positions")
    assert not trading_path_allowed("DELETE", "/v2/positions/SPY")
    assert not trading_path_allowed("PATCH", "/v2/account")
    assert data_path_allowed("GET", "/v2/stocks/bars")
    assert data_path_allowed("GET", "/v2/stocks/quotes/latest")
    assert not data_path_allowed("POST", "/v2/stocks/bars")
    assert not data_path_allowed("GET", "/v2/stocks/trades")


def test_client_refuses_forbidden_path_before_http():
    class Boom:
        def request(self, *args, **kwargs):
            raise AssertionError("sieć")

    client = AlpacaPaperClient(
        Settings(PAPER, "KEYID", "SECRET", True, False, False, "iex"),
        session=Boom(),
    )
    with pytest.raises(BrokerError):
        client._trading("POST", "/v2/transfers")
    with pytest.raises(BrokerError):
        client._trading("PATCH", "/v2/account/configurations")
    assert "KEYID" not in repr(client)


def test_account_request_stays_on_paper_and_hides_keys_from_errors():
    seen = {}

    class Sess:
        def request(self, method, url, **kwargs):
            seen["method"] = method
            seen["url"] = url
            seen["redirects"] = kwargs.get("allow_redirects")
            seen["headers"] = kwargs.get("headers")

            class Response:
                status_code = 401
                text = "odrzucono KEYID oraz SECRET"
                content = b"{}"

                def json(self):
                    return {}

            return Response()

    client = AlpacaPaperClient(
        Settings(PAPER, "KEYID", "SECRET", True, False, False, "iex"),
        session=Sess(),
    )
    with pytest.raises(BrokerError) as caught:
        client.get_account()
    assert seen["url"] == PAPER + "/v2/account"
    assert seen["redirects"] is False
    assert seen["headers"]["APCA-API-KEY-ID"] == "KEYID"
    assert "KEYID" not in str(caught.value)
    assert "SECRET" not in str(caught.value)
    assert "***" in str(caught.value)


def test_buy_without_stop_is_rejected_and_risk_cannot_grow():
    with pytest.raises(SafetyError):
        validate_entry_order(
            {"side": "buy", "type": "market", "time_in_force": "gtc", "qty": "1", "order_class": "oto"},
            100,
        )
    with pytest.raises(SafetyError):
        validate_entry_order(
            {
                "side": "buy",
                "type": "market",
                "time_in_force": "gtc",
                "qty": "1",
                "order_class": "simple",
                "stop_loss": {"stop_price": "90"},
            },
            100,
        )
    validate_entry_order(
        {
            "side": "buy",
            "type": "market",
            "time_in_force": "gtc",
            "qty": "1",
            "order_class": "oto",
            "stop_loss": {"stop_price": "90"},
        },
        100,
    )
    validate_exit_sell({"side": "sell", "type": "market", "qty": "1"})
    assert risk_fraction(0) == pytest.approx(0.0025)
    assert risk_fraction(3) == pytest.approx(0.00125)
    assert order_confirms_stop({"order_class": "oto", "legs": [{"type": "stop"}]})
    assert not order_confirms_stop({"order_class": "simple", "type": "market"})
    cid = make_entry_id("SPY", date(2026, 11, 23), 438.2, 250)
    assert parse_entry_id(cid) == ("SPY", date(2026, 11, 23), 438.2, 250.0)
    assert redact("klucz KEYID w logu", ["KEYID"]) == "klucz *** w logu"
