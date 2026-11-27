"""EODHD bez klucza nic nie zmyśla, a błąd HTTP nie pokazuje tokenu."""

import json
from pathlib import Path

import pandas as pd

from gielda_bot.eodhd_client import EodhdClient, EodhdError, bars_are_stale, missing_key_message


class FakeApi:
    def __init__(self, boom=None):
        self.boom = boom

    def get_exchange_symbols(self, exchange, delisted=False):
        assert exchange == "WAR"
        return pd.DataFrame([{"Code": "AAA", "Currency": "PLN"}, {"Code": "BBB", "Currency": "PLN"}])

    def get_eod_historical_stock_market_data(self, symbol, period, start, end, order):
        if self.boom:
            raise self.boom
        return pd.DataFrame(
            [{"date": "2024-01-02", "open": 10, "high": 11, "low": 9, "close": 10, "volume": 100, "adjusted_close": 9}]
        )

    def get_historical_splits_data(self, symbol):
        return []

    def get_historical_dividends_data(self, symbol):
        return []


def test_missing_key_does_not_build_a_client_and_names_the_step():
    assert EodhdClient.from_env({}) is None
    text = missing_key_message()
    assert "EODHD_API_KEY" in text
    assert "nie wymyślam" in text


def test_symbol_list_comes_from_the_client_and_cache_is_incremental(tmp_path):
    client = EodhdClient("TAJNY-KLUCZ", official=FakeApi(), pause_seconds=0)
    codes = [row["Code"] for row in client.list_symbols("WAR")]
    assert codes == ["AAA", "BBB"]
    rows = client.cached_daily("AAA.WAR", Path(tmp_path))
    assert rows[0]["fetched_at"]
    assert rows[0]["date"].startswith("2024-01-02")
    again = client.cached_daily("AAA.WAR", Path(tmp_path))
    assert len(again) == 1
    assert bars_are_stale(rows, "2024-01-03")
    assert bars_are_stale(rows, "2024-01-02") is False


def test_quota_error_hides_the_key():
    boom = RuntimeError("https://eodhd.com/api/eod/AAA.WAR?api_token=TAJNY-KLUCZ 429 quota")
    client = EodhdClient("TAJNY-KLUCZ", official=FakeApi(boom=boom), pause_seconds=0)
    try:
        client.daily_bars("AAA.WAR")
    except EodhdError as exc:
        assert "TAJNY-KLUCZ" not in str(exc)
        assert "Limit" in str(exc)
    else:
        raise AssertionError("limit miał zatrzymać pobieranie")


def test_fixture_is_marked_as_test_data():
    payload = json.loads(Path("tests/fixtures/gpw_sample.json").read_text(encoding="utf-8"))
    assert "TESTOWE" in payload["label"]
    assert payload["bars"][1]["volume"] == 0
