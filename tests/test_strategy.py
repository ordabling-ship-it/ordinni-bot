"""Sygnał 2a ma być tym samym wzorem co mr_rsi2 w backteście."""

import numpy as np
import pandas as pd
import pytest

from gielda_bot.indicators import atr, rsi, sma
from gielda_bot.strategy import compute_mr_rsi2


def _dip_frame(rows: int = 230) -> pd.DataFrame:
    close = 100 + np.arange(rows) * 0.15
    close[-2] = close[-3] * 0.97
    close[-1] = close[-2] * 0.97
    opened = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "Open": opened,
            "High": np.maximum(opened, close) * 1.005,
            "Low": np.minimum(opened, close) * 0.995,
            "Close": close,
        }
    )


def test_indicators_match_the_backtest_formulas():
    frame = _dip_frame()
    close = frame["Close"]
    manual_rsi = 100 - 100 / (
        1
        + close.diff().clip(lower=0).ewm(alpha=1 / 2, adjust=False).mean()
        / (-close.diff().clip(upper=0)).ewm(alpha=1 / 2, adjust=False).mean()
    )
    pd.testing.assert_series_equal(rsi(close, 2), manual_rsi)
    pd.testing.assert_series_equal(sma(close, 5), close.rolling(5).mean())
    prev = close.shift()
    true_range = pd.concat(
        [frame.High - frame.Low, (frame.High - prev).abs(), (frame.Low - prev).abs()],
        axis=1,
    ).max(axis=1)
    pd.testing.assert_series_equal(atr(frame, 14), true_range.ewm(alpha=1 / 14, adjust=False).mean())


def test_mr_rsi2_is_long_only_and_fires_on_a_dip_above_sma200():
    signal = compute_mr_rsi2(_dip_frame())
    last = signal.iloc[-1]
    assert int(last["sig"]) == 1
    assert last["stop"] < last["Close"]
    assert last["stop"] == pytest_approx_stop(last)
    assert bool(last["exit_long"]) is False or last["Close"] > last["sma_exit"]
    # Brak sygnału krótkiego: kolumna sig ma tylko 0 i 1.
    assert set(np.unique(signal["sig"])) <= {0, 1}
    # Przed rozgrzaniem SMA200 nie ma wejścia.
    assert int(signal["sig"].iloc[50]) == 0


def pytest_approx_stop(row) -> float:
    return float(row["Close"] - 2.5 * row["atr"])


def test_stop_is_two_and_a_half_atr():
    signal = compute_mr_rsi2(_dip_frame())
    last = signal.iloc[-1]
    assert last["stop"] == pytest.approx(last["Close"] - 2.5 * last["atr"])
    assert last["score"] == pytest.approx(100 - last["rsi2"])
    assert last["rsi2"] < 10
    assert last["Close"] > signal["Close"].rolling(200).mean().iloc[-1]
