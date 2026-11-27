"""Sygnał 2a: mean reversion RSI(2) na ETF, tylko long.

Odpowiednik strategies.mr_rsi2(..., fx=False):
- wejście, gdy close > SMA200 i RSI(2) < 10 (liczone na zamknięciu dnia t),
- stop = close - 2,5 * ATR(14),
- wyjście sygnałowe, gdy close > SMA5 (realizacja na otwarciu t+1),
- ranking: im niższy RSI, tym wyższy priorytet (score = 100 - RSI).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from gielda_bot.config import ATR_STOP_MULT, RSI_ENTRY, RSI_LENGTH, SMA_EXIT, SMA_TREND
from gielda_bot.indicators import atr, rsi, sma


def compute_mr_rsi2(frame: pd.DataFrame) -> pd.DataFrame:
    """Dokleja kolumny sig, stop, score, exit_long. Nie zagląda w przyszłe świece."""
    out = frame.copy()
    close = out["Close"]
    out["atr"] = atr(out)
    trend = sma(close, SMA_TREND)
    rsi2 = rsi(close, RSI_LENGTH)
    exit_avg = sma(close, SMA_EXIT)
    long_signal = (close > trend) & (rsi2 < RSI_ENTRY)
    out["sig"] = np.where(long_signal, 1, 0)
    out["stop"] = np.where(long_signal, close - ATR_STOP_MULT * out["atr"], np.nan)
    out["score"] = np.where(long_signal, 100 - rsi2, rsi2)
    out["exit_long"] = close > exit_avg
    out["sma_exit"] = exit_avg
    out["rsi2"] = rsi2
    return out
