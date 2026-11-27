"""Symulator GPW 1b. Osobny portfel w PLN. Nie wysyła nic do Alpaca.

Reguły są z backtestu trend(entry='breakout') i TREND_MGMT.
W tym repozytorium nie ma pliku engine.py. Częściowa realizacja przy +1R
to 50% sztuk (PARTIAL_FRACTION). Tak podaje polecenie; silnika, który
mógłby powiedzieć inaczej, tu nie ma.

Nie ma limitu czasu trzymania (zgodnie z backtestem).

Sygnał, średnie, ATR i stop liczone są na serii adjusted.
Kupno i sprzedaż idą po cenie raw następnej sesji.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from datetime import date

import pandas as pd

from gielda_bot.config import (
    MAX_POSITIONS,
    RISK_FRACTION,
    STRICT_MAX_GROSS,
    STRICT_MAX_OPEN_RISK,
)
from gielda_bot.eodhd_client import bars_are_stale
from gielda_bot.indicators import atr as wilder_atr
from gielda_bot.indicators import sma
from gielda_bot.risk import daily_loss_blocks, drawdown_killed, weekly_loss_blocks

COMMISSION = 0.0044
SLIPPAGE_BASE = 0.0010
SLIPPAGE_STRESS = 0.0025
PARTICIPATION = 0.10

ATR_LENGTH = 14
SMA_FAST = 50
SMA_SLOW = 200
BREAKOUT_BARS = 20
STOP_BARS = 10
STOP_ATR_PAD = 0.2
STOP_ATR_MULT = 1.5
MAX_STOP_ATR = 4.0
SCORE_BARS = 126
PARTIAL_R = 1.0
BE_R = 1.0
PARTIAL_FRACTION = 0.5
CHANDELIER_BARS = 22
CHANDELIER_ATR = 3.0


@dataclass(frozen=True)
class GpwRules:
    stop_pct: float | None
    max_hold: int | None
    exit_mode: str | None
    label: str

    def explicit(self) -> bool:
        if self.exit_mode == "breakout_1b":
            return True
        return (
            self.stop_pct is not None
            and 0 < self.stop_pct < 0.5
            and self.max_hold is not None
            and self.max_hold > 0
            and self.exit_mode == "stop_or_time_only"
        )


BLOCKED_RULES = GpwRules(
    None,
    None,
    None,
    "Brak jawnego stopu, wyjścia i maksymalnego czasu trzymania w repozytorium. "
    "Symulator GPW nie otwiera pozycji.",
)

TEST_RULES = GpwRules(
    0.08,
    10,
    "stop_or_time_only",
    "REGUŁY TESTOWE — stary szkic, nie strategia 1b",
)

GPW_1B = GpwRules(
    None,
    None,
    "breakout_1b",
    "1b breakout20 + TREND_MGMT. Brak limitu czasu (zgodnie z backtestem). "
    "Częściowa realizacja 50%, bo pliku engine.py w repozytorium nie ma.",
)


def wig_symbols(rows: list[dict]) -> list[str] | None:
    """Skład WIG20 i mWIG40 tylko wtedy, gdy API samo poda indeks.

    Sama lista giełdy WAR nie mówi, kto jest w indeksie. Wtedy zwracamy None
    i nie dopisujemy tickerów z pamięci.
    """
    found = []
    for row in rows:
        index_name = str(row.get("Index") or row.get("index") or "")
        code = str(row.get("Code") or row.get("code") or "").strip()
        if index_name in {"WIG20", "mWIG40"} and code:
            found.append(code)
    return found or None


def rules_from_env(env: dict | None = None) -> GpwRules:
    """Strategia 1b jest zamrożona w kodzie. Zmienne GPW_STOP_PCT jej nie luzują."""
    return GPW_1B


def _day(row: dict) -> str:
    return str(row.get("date") or "")[:10]


def _num(row: dict, *names: str) -> float | None:
    for name in names:
        if row.get(name) in (None, ""):
            continue
        try:
            value = float(row[name])
        except (TypeError, ValueError):
            continue
        if value == value:
            return value
    return None


def breakout_signal(adjusted_close: float, prior_highs: list[float]) -> bool:
    if len(prior_highs) < 20 or adjusted_close != adjusted_close:
        return False
    return adjusted_close > max(prior_highs[-20:])


def initial_stop(close: float, atr_value: float, lowest_low_10: float) -> float:
    """min( najniższy low z 10 sesji włącznie z t minus 0,2*ATR , close - 1,5*ATR )."""
    return min(lowest_low_10 - STOP_ATR_PAD * atr_value, close - STOP_ATR_MULT * atr_value)


def stop_too_wide(close: float, stop: float, atr_value: float) -> bool:
    """Sygnał odpada, gdy odległość do stopu jest większa niż 4*ATR."""
    if atr_value <= 0 or stop != stop:
        return True
    return (close - stop) > MAX_STOP_ATR * atr_value


def trend_ok(close: float, sma_fast: float, sma_slow: float) -> bool:
    if sma_fast != sma_fast or sma_slow != sma_slow:
        return False
    return close > sma_slow and sma_fast > sma_slow


def chandelier_stop(highest_close_22: float, atr_value: float) -> float:
    return highest_close_22 - CHANDELIER_ATR * atr_value


def build_signal_frame(bars: list[dict]) -> pd.DataFrame:
    """Wskaźniki 1b na serii adjusted. Brak adjusted_close = pusta ramka."""
    rows = []
    for row in sorted(bars, key=_day):
        close = _num(row, "close", "Close")
        high = _num(row, "high", "High")
        low = _num(row, "low", "Low")
        opened = _num(row, "open", "Open")
        adj_close = _num(row, "adjusted_close", "adjusted")
        if close is None or high is None or low is None or opened is None or adj_close is None or close == 0:
            continue
        scale = adj_close / close
        adj_high = _num(row, "adjusted_high")
        adj_low = _num(row, "adjusted_low")
        if adj_high is None:
            adj_high = high * scale
        if adj_low is None:
            adj_low = low * scale
        rows.append(
            {
                "date": _day(row),
                "open": opened,
                "high": high,
                "low": low,
                "close": close,
                "adj_close": adj_close,
                "adj_high": adj_high,
                "adj_low": adj_low,
                "volume": _num(row, "volume", "Volume") or 0.0,
            }
        )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    ohlc = pd.DataFrame({"High": frame["adj_high"], "Low": frame["adj_low"], "Close": frame["adj_close"]})
    frame["atr"] = wilder_atr(ohlc, ATR_LENGTH).to_numpy()
    frame["sma50"] = sma(frame["adj_close"], SMA_FAST).to_numpy()
    frame["sma200"] = sma(frame["adj_close"], SMA_SLOW).to_numpy()
    frame["prior_high"] = frame["adj_high"].rolling(BREAKOUT_BARS).max().shift(1)
    frame["low10"] = frame["adj_low"].rolling(STOP_BARS).min()
    frame["stop_adj"] = [
        initial_stop(c, a, lo) if a == a and lo == lo else float("nan")
        for c, a, lo in zip(frame["adj_close"], frame["atr"], frame["low10"])
    ]
    frame["wide"] = [
        stop_too_wide(c, s, a) if a == a and s == s else True
        for c, s, a in zip(frame["adj_close"], frame["stop_adj"], frame["atr"])
    ]
    frame["score"] = (frame["adj_close"] / frame["adj_close"].shift(SCORE_BARS) - 1.0).abs()
    frame["sig"] = [
        int(
            trend_ok(c, fast, slow)
            and prior == prior
            and c > prior
            and not wide
        )
        for c, fast, slow, prior, wide in zip(
            frame["adj_close"], frame["sma50"], frame["sma200"], frame["prior_high"], frame["wide"]
        )
    ]
    return frame


def _to_raw(level_adj: float, raw_close: float, adj_close: float) -> float:
    if adj_close == 0:
        return level_adj
    return level_adj * (raw_close / adj_close)


def _sell_shares(cash: float, position: dict, qty: int, raw_price: float, slip: float, reason: str, day: str):
    fill = raw_price * (1 - slip)
    proceeds = fill * qty
    commission = COMMISSION * proceeds
    share_cost = position["cost"] * (qty / position["qty"])
    position["cost"] -= share_cost
    position["qty"] -= qty
    pnl = proceeds - commission - share_cost
    risk = qty * position["risk_per_share"]
    cash += proceeds - commission
    trade = {
        "symbol": position["symbol"],
        "entry": position["entry"],
        "exit": fill,
        "qty": qty,
        "pnl": pnl,
        "r": pnl / risk if risk else 0.0,
        "reason": reason,
        "risk_pln": risk,
        "date": day,
        "stop": position["initial_stop"],
    }
    return cash, trade


def _simulate_1b(
    bars_by_symbol: dict[str, list[dict]],
    *,
    sessions: list[date],
    universe: dict[str, set[str]] | None,
    equity: float,
    stress: bool,
    required_session: str | None,
    max_positions: int,
) -> dict:
    if universe is None:
        return {
            "trades": [],
            "blocked": "Brak historycznego uniwersum (WIG20 i płynny mWIG40). Nie zgaduję składu indeksu.",
            "equity": equity,
            "currency": "PLN",
            "rules": GPW_1B.label,
        }
    slip = SLIPPAGE_STRESS if stress else SLIPPAGE_BASE
    frames: dict[str, pd.DataFrame] = {}
    notes: list[str] = []
    for symbol, rows in bars_by_symbol.items():
        if rows and not any(_num(row, "adjusted_close", "adjusted") is not None for row in rows):
            notes.append(f"{symbol}: brak serii adjusted. Sygnał na tym symbolu zablokowany.")
            continue
        frame = build_signal_frame(rows)
        if frame.empty:
            notes.append(f"{symbol}: brak serii adjusted. Sygnał na tym symbolu zablokowany.")
            continue
        frames[symbol] = frame.set_index("date", drop=False)

    cash = float(equity)
    positions: dict[str, dict] = {}
    trades: list[dict] = []
    equity_points: list[tuple[date, float]] = []
    peak = equity
    halt = False

    def marked(price_of) -> float:
        total = cash
        for pos in positions.values():
            total += pos["qty"] * price_of(pos)
        return total

    for session in sessions:
        day = session.isoformat()
        if required_session and day == required_session:
            latest = []
            for frame in frames.values():
                latest.extend({"date": d} for d in frame.index)
            if bars_are_stale(latest, required_session):
                notes.append("Dane są nieświeże. Tego dnia nie ma nowych wejść ani udawanych wyjść.")
                break
        if equity_points:
            peak = max(peak, equity_points[-1][1])
            if drawdown_killed(equity_points[-1][1], peak):
                halt = True
            if daily_loss_blocks(equity_points, session) or weekly_loss_blocks(equity_points, session):
                block_entries = True
            else:
                block_entries = halt
        else:
            block_entries = False

        # Najpierw wyjścia zaplanowane na otwarcie i stopy w trakcie świecy.
        for symbol, frame in list(frames.items()):
            if day not in frame.index:
                continue
            row = frame.loc[day]
            pos = positions.get(symbol)
            if pos is None:
                continue
            if row["volume"] <= 0 or row["open"] != row["open"]:
                notes.append(f"{symbol}: zawieszenie albo brak obrotu. Nie ma fillu.")
                continue
            if pos.get("exit_next") and not halt:
                raw_exit = float(row["open"])
                reason = pos["exit_next"]
                if raw_exit <= pos["stop"]:
                    raw_exit = min(raw_exit, pos["stop"])
                    reason = "stop"
                cash, trade = _sell_shares(cash, pos, int(pos["qty"]), raw_exit, slip, reason, day)
                trades.append(trade)
                del positions[symbol]
                continue
            if halt:
                cash, trade = _sell_shares(cash, pos, int(pos["qty"]), float(row["open"]), slip, "dd_kill", day)
                trades.append(trade)
                del positions[symbol]
                continue
            raw_open = float(row["open"])
            raw_low = float(row["low"])
            raw_high = float(row["high"])
            stop_hit = raw_low <= pos["stop"]
            target = pos["entry"] + PARTIAL_R * pos["risk_per_share"]
            target_hit = (not pos["partial_done"]) and raw_high >= target
            if stop_hit and target_hit:
                cash, trade = _sell_shares(
                    cash, pos, int(pos["qty"]), min(raw_open, pos["stop"]), slip, "stop", day
                )
                trades.append(trade)
                del positions[symbol]
                continue
            if stop_hit:
                cash, trade = _sell_shares(
                    cash, pos, int(pos["qty"]), min(raw_open, pos["stop"]), slip, "stop" if not pos["trail_on"] else "trail", day
                )
                trades.append(trade)
                del positions[symbol]
                continue
            if target_hit:
                part = int(pos["qty"] * PARTIAL_FRACTION)
                if part >= 1:
                    cash, trade = _sell_shares(cash, pos, part, target if raw_open < target else raw_open, slip, "partial", day)
                    trades.append(trade)
                pos["stop"] = max(pos["stop"], pos["entry"])
                pos["partial_done"] = True
                pos["trail_on"] = True
                if pos["qty"] <= 0:
                    del positions[symbol]
                    continue
            # Koniec świecy: SMA200 i chandelier obowiązują od następnej sesji.
            if float(row["adj_close"]) < float(row["sma200"]) if row["sma200"] == row["sma200"] else False:
                pos["exit_next"] = "sma200"
            if pos.get("trail_on") and row["atr"] == row["atr"]:
                window = frame.loc[:day].tail(CHANDELIER_BARS)
                trail_adj = chandelier_stop(float(window["adj_close"].max()), float(row["atr"]))
                trail_raw = _to_raw(trail_adj, float(row["close"]), float(row["adj_close"]))
                pos["stop"] = max(pos["stop"], trail_raw)

        if not block_entries and not halt:
            candidates = []
            for symbol, frame in frames.items():
                if symbol in positions or day not in frame.index:
                    continue
                loc = frame.index.get_loc(day)
                if isinstance(loc, slice) or loc == 0:
                    continue
                signal = frame.iloc[loc - 1]
                if int(signal["sig"]) != 1:
                    continue
                if symbol not in universe.get(str(signal["date"])[:10], set()):
                    continue
                row = frame.loc[day]
                if row["volume"] <= 0:
                    continue
                stop_raw = _to_raw(float(signal["stop_adj"]), float(signal["close"]), float(signal["adj_close"]))
                raw_open = float(row["open"])
                if raw_open <= stop_raw or (raw_open - stop_raw) / raw_open < 0.01:
                    notes.append(f"{symbol}: otwarcie za blisko stopu albo luka. Pomijam.")
                    continue
                fill = raw_open * (1 + slip)
                distance = fill - stop_raw
                book = marked(lambda pos, price=raw_open: price)
                if distance <= 0 or distance > book * RISK_FRACTION:
                    notes.append(f"{symbol}: jedna sztuka nie mieści się w ryzyku. Pomijam.")
                    continue
                score = float(signal["score"]) if signal["score"] == signal["score"] else -1.0
                candidates.append((score, symbol, fill, stop_raw, distance, float(row["volume"]), book))
            candidates.sort(key=lambda item: (-item[0], item[1]))
            for score, symbol, fill, stop_raw, distance, volume, book in candidates:
                if len(positions) >= max_positions:
                    notes.append(f"{symbol}: brak miejsca (limit {max_positions}). Wyższy score wchodzi pierwszy.")
                    continue
                open_risk = sum(max(0.0, p["entry"] - p["stop"]) * p["qty"] for p in positions.values())
                gross = sum(p["qty"] * fill for p in positions.values())
                room_risk = STRICT_MAX_OPEN_RISK * book - open_risk
                room_gross = STRICT_MAX_GROSS * book - gross
                qty = math.floor(min(book * RISK_FRACTION / distance, volume * PARTICIPATION, room_risk / distance, room_gross / fill))
                if qty < 1:
                    notes.append(f"{symbol}: limit ryzyka, dźwigni albo obrotu. Pomijam.")
                    continue
                cost = fill * qty
                commission = COMMISSION * cost
                if cost + commission > cash:
                    qty = math.floor(cash / (fill * (1 + COMMISSION)))
                if qty < 1:
                    continue
                cost = fill * qty
                commission = COMMISSION * cost
                cash -= cost + commission
                positions[symbol] = {
                    "symbol": symbol,
                    "qty": qty,
                    "entry": fill,
                    "stop": stop_raw,
                    "initial_stop": stop_raw,
                    "risk_per_share": distance,
                    "cost": cost + commission,
                    "partial_done": False,
                    "trail_on": False,
                    "exit_next": None,
                    "score": score,
                }

        def _close_price(pos: dict) -> float:
            frame = frames[pos["symbol"]]
            if day in frame.index:
                return float(frame.loc[day]["close"])
            return pos["entry"]

        equity_now = marked(_close_price)
        equity_points.append((session, equity_now))
        if drawdown_killed(equity_now, max(peak, equity_now)):
            halt = True

    return {
        "trades": trades,
        "open": list(positions.values()),
        "blocked": None,
        "notes": notes,
        "equity": equity_points[-1][1] if equity_points else equity,
        "cash": cash,
        "currency": "PLN",
        "rules": GPW_1B.label,
        "halted": halt,
    }


def simulate(
    bars_by_symbol: dict[str, list[dict]],
    *,
    rules: GpwRules = GPW_1B,
    sessions: list[date],
    universe: dict[str, set[str]] | None,
    equity: float = 100_000.0,
    stress: bool = False,
    required_session: str | None = None,
    max_positions: int = MAX_POSITIONS,
) -> dict:
    """Strategia 1b albo, świadomie, stary szkic testowy. Brak reguł = zero transakcji."""
    if rules.exit_mode == "breakout_1b":
        return _simulate_1b(
            bars_by_symbol,
            sessions=sessions,
            universe=universe,
            equity=equity,
            stress=stress,
            required_session=required_session,
            max_positions=max_positions,
        )
    if not rules.explicit():
        return {"trades": [], "blocked": rules.label, "equity": equity, "currency": "PLN", "rules": rules.label}
    return _simulate_legacy(
        bars_by_symbol,
        rules=rules,
        sessions=sessions,
        universe=universe,
        equity=equity,
        stress=stress,
        required_session=required_session,
    )


def _simulate_legacy(
    bars_by_symbol: dict[str, list[dict]],
    *,
    rules: GpwRules,
    sessions: list[date],
    universe: dict[str, set[str]] | None,
    equity: float = 100_000.0,
    stress: bool = False,
    required_session: str | None = None,
) -> dict:
    """Stary szkic ze stałym procentem stopu. Zostaje tylko dla testów tamtego szkicu."""
    if not rules.explicit():
        return {"trades": [], "blocked": rules.label, "equity": equity, "currency": "PLN"}
    if universe is None:
        return {
            "trades": [],
            "blocked": "Brak historycznego uniwersum (survivorship). Nie otwieram pozycji GPW.",
            "equity": equity,
            "currency": "PLN",
        }
    session_text = [day.isoformat() for day in sessions]
    slip = SLIPPAGE_STRESS if stress else SLIPPAGE_BASE
    cash = equity
    positions: dict[str, dict] = {}
    trades: list[dict] = []
    notes: list[str] = []

    ordered = {symbol: sorted(rows, key=_day) for symbol, rows in bars_by_symbol.items()}
    for symbol, rows in ordered.items():
        if rows and not any(_num(row, "adjusted_close", "adjusted") is not None for row in rows):
            notes.append(f"{symbol}: brak serii adjusted. Sygnał na tym symbolu zablokowany.")

    for index, session in enumerate(session_text):
        if required_session and session == required_session:
            latest = []
            for rows in ordered.values():
                latest.extend(rows)
            if bars_are_stale(latest, required_session):
                notes.append("Dane są nieświeże. Tego dnia nie ma nowych wejść ani udawanych wyjść.")
                break
        for symbol, rows in ordered.items():
            today = next((row for row in rows if _day(row) == session), None)
            if today is None:
                continue
            position = positions.get(symbol)
            volume = _num(today, "volume", "Volume") or 0.0
            raw_open = _num(today, "open", "Open")
            raw_low = _num(today, "low", "Low")
            raw_close = _num(today, "close", "Close")
            if position is not None:
                split = _num(today, "split")
                if split and split > 0 and split != 1:
                    position["qty"] *= split
                    position["stop"] /= split
                dividend = _num(today, "dividend")
                if dividend:
                    cash += position["qty"] * dividend
                if volume <= 0 or raw_open is None:
                    notes.append(f"{symbol}: zawieszenie albo brak obrotu. Nie ma fillu.")
                    continue
                held = index - position["entry_index"]
                stop_hit = raw_low is not None and raw_low <= position["stop"]
                timed = held >= rules.max_hold
                if stop_hit or timed or today.get("delisted"):
                    # Luka albo jednoczesny stop i czas: bierzemy gorszą cenę (niższą przy długiej).
                    raw_exit = raw_open
                    if stop_hit:
                        raw_exit = min(raw_open, position["stop"])
                    if today.get("delisted") and raw_close is not None:
                        raw_exit = min(raw_exit, raw_close)
                    fill = raw_exit * (1 - slip)
                    proceeds = fill * position["qty"]
                    commission = COMMISSION * proceeds
                    cash += proceeds - commission
                    pnl = proceeds - commission - position["cost"]
                    trades.append(
                        {
                            "symbol": symbol,
                            "entry": position["entry"],
                            "exit": fill,
                            "qty": position["qty"],
                            "pnl": pnl,
                            "r": pnl / position["risk_pln"] if position["risk_pln"] else 0.0,
                            "reason": "stop" if stop_hit else ("delist" if today.get("delisted") else "time"),
                            "risk_pln": position["risk_pln"],
                        }
                    )
                    del positions[symbol]
                    continue
            if symbol in positions:
                continue
            if raw_open is None or volume <= 0:
                continue
            history = [row for row in rows if _day(row) < session]
            if len(history) < 21:
                continue
            signal_row = history[-1]
            signal_close = _num(signal_row, "adjusted_close", "adjusted")
            if signal_close is None:
                continue
            prior_highs = []
            for row in history[:-1]:
                high = _num(row, "adjusted_high", "high", "High")
                if high is None:
                    high = _num(row, "adjusted_close", "adjusted")
                if high is not None:
                    prior_highs.append(high)
            if not breakout_signal(signal_close, prior_highs):
                continue
            if symbol not in universe.get(_day(signal_row), set()):
                continue
            stop = raw_open * (1 - rules.stop_pct)
            if raw_open <= stop or (raw_open - stop) / raw_open < 0.01:
                notes.append(f"{symbol}: otwarcie za blisko stopu. Pomijam.")
                continue
            fill = raw_open * (1 + slip)
            distance = fill - stop
            budget = cash * RISK_FRACTION
            if distance <= 0 or distance > budget:
                notes.append(f"{symbol}: jedna sztuka nie mieści się w ryzyku. Pomijam.")
                continue
            qty = int(min((budget // distance), volume * PARTICIPATION))
            if qty < 1:
                notes.append(f"{symbol}: obrót nie wystarcza na jedną sztukę w limicie udziału. Pomijam.")
                continue
            cost = fill * qty
            commission = COMMISSION * cost
            if cost + commission > cash:
                continue
            cash -= cost + commission
            positions[symbol] = {
                "qty": float(qty),
                "entry": fill,
                "stop": stop,
                "cost": cost + commission,
                "risk_pln": distance * qty,
                "entry_index": index,
            }
    marked = cash
    for position in positions.values():
        marked += position["entry"] * position["qty"]
    return {
        "trades": trades,
        "open": list(positions),
        "blocked": None,
        "notes": notes,
        "equity": marked,
        "cash": cash,
        "currency": "PLN",
        "rules": rules.label,
    }


def render_report(result: dict) -> str:
    lines = [
        "# Symulacja GPW (osobny portfel, PLN)",
        "",
        "To nie jest portfel USA i nie idzie na Alpaca.",
        f"Waluta: {result.get('currency', 'PLN')}.",
        f"Reguły: {result.get('rules') or result.get('blocked')}",
    ]
    if result.get("blocked"):
        lines.append("Nowe pozycje: zablokowane.")
        lines.append(result["blocked"])
        return "\n".join(lines)
    trades = result.get("trades") or []
    pnl = sum(trade["pnl"] for trade in trades)
    lines.append(f"Zamknięte transakcje: {len(trades)}")
    lines.append(f"Wynik zamkniętych: {pnl:.2f} PLN")
    if trades:
        wins = [trade for trade in trades if trade["r"] > 0]
        lines.append(f"Skuteczność: {len(wins) / len(trades) * 100:.1f}% (N={len(trades)})")
        lines.append(f"Suma R: {sum(trade['r'] for trade in trades):+.3f}")
    lines.append(f"Gotówka: {result.get('cash', 0):.2f} PLN")
    for note in result.get("notes") or []:
        lines.append(f"- {note}")
    return "\n".join(lines)


def run_cli() -> int:
    key = (os.environ.get("EODHD_API_KEY") or "").strip()
    if not key:
        print(
            render_report(
                {
                    "blocked": (
                        "Brak EODHD_API_KEY. Reguły 1b są już w kodzie, ale bez klucza nie pobieram GPW "
                        "i nie wymyślam świec. EODHD to dane, nie broker."
                    ),
                    "currency": "PLN",
                    "rules": GPW_1B.label,
                }
            )
        )
        return 2
    print(GPW_1B.label)
    print("Klucz jest. Symulacja ruszy, gdy probe_gpw.py zapisze świeże świece i skład WIG20 oraz płynnego mWIG40. Nie zgaduję tickerów.")
    return 0
