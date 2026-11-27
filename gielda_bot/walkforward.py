"""Walk-forward strategii 2a. Nie zmienia parametrów, które gra bot.

Okna: 36 miesięcy treningu, 6 miesięcy testu, krok 6 miesięcy.
Ostatnie 12 miesięcy danych to osobny test końcowy. Nie wybiera się na nim parametrów.

Parametr na okno wybierany jest tylko ze średniego R treningu.
Transakcja, której wypełnienie wypadłoby poza oknem, nie jest przenoszona do następnego okna.
Pozycja otwarta na końcu okna jest zamykana po cenie ostatniego zamknięcia w tym oknie
(to założenie analizy; żywy bot jej nie zamyka tylko dlatego, że skończyło się okno).

Wskaźnik na dniu t używa tylko danych do t. Sprawdza to test obcięcia serii.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from gielda_bot.config import ATR_STOP_MULT, MAX_BARS, RSI_ENTRY, SMA_EXIT, SMA_TREND
from gielda_bot.indicators import atr, rsi, sma

FROZEN = {"rsi_entry": RSI_ENTRY, "atr_mult": ATR_STOP_MULT}
NEIGHBORS = (
    {"rsi_entry": 8.0, "atr_mult": 2.5},
    {"rsi_entry": 10.0, "atr_mult": 2.5},
    {"rsi_entry": 12.0, "atr_mult": 2.5},
    {"rsi_entry": 10.0, "atr_mult": 2.0},
    {"rsi_entry": 10.0, "atr_mult": 3.0},
)


def add_months(day: date, months: int) -> date:
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    lengths = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(year, month, min(day.day, lengths[month - 1]))


def research_signal(frame: pd.DataFrame, rsi_entry: float, atr_mult: float) -> pd.DataFrame:
    """Kopia wzoru z strategy.py, z parametrem tylko do badań. Żywy bot jej nie woła."""
    out = frame.copy()
    close = out["Close"]
    out["atr"] = atr(out)
    long_signal = (close > sma(close, SMA_TREND)) & (rsi(close, 2) < rsi_entry)
    out["sig"] = np.where(long_signal, 1, 0)
    out["stop"] = np.where(long_signal, close - atr_mult * out["atr"], np.nan)
    out["exit_long"] = close > sma(close, SMA_EXIT)
    return out


def _dates(frame: pd.DataFrame) -> list[date]:
    found = []
    for stamp in frame.index:
        found.append(pd.Timestamp(stamp).date())
    return found


def simulate(
    frame: pd.DataFrame,
    *,
    rsi_entry: float,
    atr_mult: float,
    slippage: float,
    start: date,
    end: date,
) -> list[dict]:
    """Wejście na otwarciu po sygnale. Liczone są tylko wejścia z datą w [start, end]."""
    signal = research_signal(frame, rsi_entry, atr_mult)
    days = _dates(signal)
    trades: list[dict] = []
    position = None

    def _close(raw: float, exit_day: date, reason: str) -> None:
        nonlocal position
        if position is None or not (start <= position["entry_day"] <= end):
            position = None
            return
        exit_fill = raw * (1 - slippage)
        risk = position["entry_fill"] - position["stop"]
        pnl = exit_fill - position["entry_fill"]
        trades.append(
            {
                "entry_day": position["entry_day"],
                "exit_day": exit_day,
                "r": 0.0 if risk <= 0 else pnl / risk,
                "reason": reason,
            }
        )
        position = None

    for index in range(1, len(signal)):
        today = days[index]
        if today > end:
            if position is not None:
                previous_close = float(signal.iloc[index - 1]["Close"])
                _close(previous_close, days[index - 1], "boundary")
            break
        row = signal.iloc[index]
        previous = signal.iloc[index - 1]
        if position is not None:
            hold = index - position["index"]
            stopped = float(row["Open"]) <= position["stop"] or float(row["Low"]) <= position["stop"]
            exit_signal = bool(previous["exit_long"]) and days[index - 1] > position["entry_day"]
            timed = hold >= MAX_BARS
            window_ends = index + 1 >= len(days) or days[index + 1] > end
            if stopped or exit_signal or timed or window_ends:
                if stopped:
                    _close(min(float(row["Open"]), position["stop"]), today, "stop")
                elif window_ends and not (exit_signal or timed):
                    _close(float(row["Close"]), today, "boundary")
                else:
                    _close(float(row["Open"]), today, "time" if timed else "signal_exit")
        if position is None and bool(previous["sig"]) == 1 and start <= days[index - 1] <= end and today <= end:
            stop = float(previous["stop"])
            entry_fill = float(row["Open"]) * (1 + slippage)
            if stop == stop and stop < entry_fill:
                position = {"entry_day": today, "entry_fill": entry_fill, "stop": stop, "index": index}
    return trades


def average_r(trades: list[dict]) -> float | None:
    if not trades:
        return None
    return float(sum(trade["r"] for trade in trades) / len(trades))


def choose_on_train(frame: pd.DataFrame, start: date, end: date, slippage: float) -> dict:
    """Wybór wyłącznie po treningu. Remis rozstrzyga zamrożony parametr, nie test."""
    best = None
    best_score = None
    for params in NEIGHBORS:
        score = average_r(
            simulate(frame, rsi_entry=params["rsi_entry"], atr_mult=params["atr_mult"], slippage=slippage, start=start, end=end)
        )
        frozen = params == FROZEN
        rank = (-1e9 if score is None else score, 1 if frozen else 0)
        if best_score is None or rank > best_score:
            best = params
            best_score = rank
    return dict(best or FROZEN)


def iter_windows(dates: list[date], train_months: int = 36, test_months: int = 6, step_months: int = 6, holdout_months: int = 12):
    if not dates:
        return []
    holdout_start = add_months(dates[-1], -holdout_months)
    usable_end = holdout_start
    windows = []
    cursor = dates[0]
    while True:
        train_end = add_months(cursor, train_months)
        test_start = train_end
        test_end = add_months(test_start, test_months)
        if test_end > usable_end:
            break
        windows.append(
            {
                "train": (cursor, train_end),
                "test": (test_start, test_end),
            }
        )
        cursor = add_months(cursor, step_months)
        if cursor >= usable_end:
            break
    return windows


def holdout_range(dates: list[date], holdout_months: int = 12) -> tuple[date, date] | None:
    if not dates:
        return None
    return add_months(dates[-1], -holdout_months), dates[-1]


def run_walk_forward(frame: pd.DataFrame, slippage: float = 0.0003) -> dict:
    dates = _dates(frame)
    windows = iter_windows(dates)
    rows = []
    for window in windows:
        chosen = choose_on_train(frame, window["train"][0], window["train"][1], slippage)
        test_trades = simulate(
            frame,
            rsi_entry=chosen["rsi_entry"],
            atr_mult=chosen["atr_mult"],
            slippage=slippage,
            start=window["test"][0],
            end=window["test"][1],
        )
        stressed = simulate(
            frame,
            rsi_entry=chosen["rsi_entry"],
            atr_mult=chosen["atr_mult"],
            slippage=slippage * 2,
            start=window["test"][0],
            end=window["test"][1],
        )
        rows.append(
            {
                "train": window["train"],
                "test": window["test"],
                "params": chosen,
                "test_avg_r": average_r(test_trades),
                "test_avg_r_2x": average_r(stressed),
                "test_trades": len(test_trades),
            }
        )
    final = holdout_range(dates)
    final_trades = []
    if final is not None:
        final_trades = simulate(
            frame,
            rsi_entry=FROZEN["rsi_entry"],
            atr_mult=FROZEN["atr_mult"],
            slippage=slippage,
            start=final[0],
            end=final[1],
        )
    return {
        "windows": rows,
        "window_count": len(rows),
        "holdout": final,
        "holdout_avg_r": average_r(final_trades),
        "frozen": dict(FROZEN),
    }


def block_bootstrap_mean(daily_r: list[float], *, block: int = 5, draws: int = 400, seed: int = 7) -> dict:
    """Średnia R z bloków dni. Dni obok siebie zostają razem, bo ETF-y są skorelowane."""
    values = [float(item) for item in daily_r]
    if not values:
        return {"mean": None, "low": None, "high": None, "draws": 0}
    rng = np.random.default_rng(seed)
    width = max(1, min(block, len(values)))
    means = []
    for _ in range(draws):
        sample = []
        while len(sample) < len(values):
            start = int(rng.integers(0, len(values)))
            for offset in range(width):
                sample.append(values[(start + offset) % len(values)])
                if len(sample) >= len(values):
                    break
        means.append(float(np.mean(sample)))
    lows = float(np.percentile(means, 2.5))
    highs = float(np.percentile(means, 97.5))
    return {"mean": float(np.mean(values)), "low": lows, "high": highs, "draws": draws}
