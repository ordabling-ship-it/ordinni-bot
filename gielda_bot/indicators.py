"""Wskaźniki skopiowane z backtestu (strategies.py).

Nie zmieniaj wzorów. RSI i ATR używają wygładzania Wildera (ewm alpha=1/n),
tak jak silnik, który wyliczył expectancy +0,055R.
"""

from __future__ import annotations

import pandas as pd

from gielda_bot.config import ATR_LENGTH


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length).mean()


def atr(frame: pd.DataFrame, length: int = ATR_LENGTH) -> pd.Series:
    prev_close = frame["Close"].shift()
    true_range = pd.concat(
        [
            frame["High"] - frame["Low"],
            (frame["High"] - prev_close).abs(),
            (frame["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / length, adjust=False).mean()


def rsi(series: pd.Series, length: int) -> pd.Series:
    delta = series.diff()
    gains = delta.clip(lower=0).ewm(alpha=1 / length, adjust=False).mean()
    losses = (-delta.clip(upper=0)).ewm(alpha=1 / length, adjust=False).mean()
    return 100 - 100 / (1 + gains / losses)
