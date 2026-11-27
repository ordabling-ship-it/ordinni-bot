"""Reguły GPW 1b: sygnał, stop, filtr 4*ATR, częściowa realizacja, SMA200, luka."""

import json
from datetime import date, timedelta
from pathlib import Path

from gielda_bot.gpw_sim import (
    GPW_1B,
    PARTIAL_FRACTION,
    build_signal_frame,
    chandelier_stop,
    initial_stop,
    simulate,
    stop_too_wide,
    trend_ok,
    wig_symbols,
)


def _days(count: int, start: date = date(2018, 1, 2)) -> list[date]:
    found = []
    day = start
    while len(found) < count:
        if day.weekday() < 5:
            found.append(day)
        day += timedelta(days=1)
    return found


def _uptrend(days: list[date], slope: float = 0.2) -> list[dict]:
    bars = []
    for index, day in enumerate(days):
        close = 100 + index * slope
        bars.append(
            {
                "date": day.isoformat(),
                "open": close - 0.05,
                "high": close + 0.4,
                "low": close - 0.4,
                "close": close,
                "adjusted_close": close,
                "volume": 100_000,
            }
        )
    return bars


def test_stop_formula_width_filter_and_trend():
    assert initial_stop(100, 2, 97) == min(97 - 0.2 * 2, 100 - 1.5 * 2)
    assert stop_too_wide(100, 90, 2)
    assert not stop_too_wide(100, 94, 2)
    assert trend_ok(110, 105, 100)
    assert not trend_ok(110, 99, 100)
    assert chandelier_stop(120, 2) == 114
    assert PARTIAL_FRACTION == 0.5
    assert "brak limitu czasu" in GPW_1B.label.lower() or "Brak limitu" in GPW_1B.label


def test_breakout_uses_prior_20_highs_and_drops_a_wide_stop():
    days = _days(260)
    bars = _uptrend(days)
    prior = bars[-2]["high"]
    bars[-1]["close"] = prior + 0.3
    bars[-1]["high"] = bars[-1]["close"] + 0.2
    bars[-1]["low"] = bars[-1]["close"] - 0.4
    bars[-1]["open"] = prior
    bars[-1]["adjusted_close"] = bars[-1]["close"]
    frame = build_signal_frame(bars)
    last = frame.iloc[-1]
    assert float(last["prior_high"]) == max(row["high"] for row in bars[-21:-1])
    assert int(last["sig"]) == 1
    assert float(last["stop_adj"]) == initial_stop(float(last["adj_close"]), float(last["atr"]), float(last["low10"]))
    bars[-1]["low"] = 80
    wide = build_signal_frame(bars).iloc[-1]
    assert bool(wide["wide"]) is True
    assert int(wide["sig"]) == 0


def test_partial_moves_stop_to_breakeven_then_the_trail_only_rises():
    days = _days(300)
    bars = _uptrend(days[:260])
    bars[-1].update(close=152.3, high=152.5, low=151.6, open=151.8, adjusted_close=152.3)
    bars.append(
        {
            "date": days[260].isoformat(),
            "open": 152.3,
            "high": 152.6,
            "low": 151.5,
            "close": 152.4,
            "adjusted_close": 152.4,
            "volume": 100_000,
        }
    )
    bars.append(
        {
            "date": days[261].isoformat(),
            "open": 152.4,
            "high": 156.5,
            "low": 151.8,
            "close": 156.0,
            "adjusted_close": 156.0,
            "volume": 100_000,
        }
    )
    price = 156.0
    for day in days[262:290]:
        price += 0.5
        bars.append(
            {
                "date": day.isoformat(),
                "open": price - 0.2,
                "high": price + 0.3,
                "low": price - 0.4,
                "close": price,
                "adjusted_close": price,
                "volume": 100_000,
            }
        )
    universe = {day.isoformat(): {"TEST"} for day in days}
    held = simulate({"TEST": bars}, rules=GPW_1B, sessions=days[:290], universe=universe)
    partials = [trade for trade in held["trades"] if trade["reason"] == "partial"]
    assert partials
    assert held["open"]
    position = held["open"][0]
    assert position["trail_on"] is True
    assert position["stop"] > position["entry"]
    assert position["stop"] > position["initial_stop"]
    assert partials[0]["qty"] == int((partials[0]["qty"] + position["qty"]) * PARTIAL_FRACTION)
    trail = position["stop"]
    bars.append(
        {
            "date": days[290].isoformat(),
            "open": trail + 1,
            "high": trail + 1,
            "low": trail - 0.5,
            "close": trail - 0.2,
            "adjusted_close": trail - 0.2,
            "volume": 100_000,
        }
    )
    closed = simulate({"TEST": bars}, rules=GPW_1B, sessions=days[:291], universe=universe)
    assert any(trade["reason"] == "trail" for trade in closed["trades"])
    trail_trade = next(trade for trade in closed["trades"] if trade["reason"] == "trail")
    assert trail_trade["exit"] < trail
    assert trail_trade["stop"] == position["initial_stop"]


def test_sma200_exit_is_the_next_open_and_a_near_stop_is_skipped():
    days = _days(263)
    bars = []
    for index, day in enumerate(days[:260]):
        close = 100.0 if index < 180 else 100 + (index - 180) * 0.03
        span = 0.2 if index < 240 else 1.5
        bars.append(
            {
                "date": day.isoformat(),
                "open": close,
                "high": close + span / 2,
                "low": close - span / 2,
                "close": close,
                "adjusted_close": close,
                "volume": 100_000,
            }
        )
    previous = bars[-2]
    signal = bars[-1]
    signal.update(
        close=previous["high"] + 0.2,
        open=previous["close"],
        high=previous["high"] + 0.4,
        low=99.0,
        adjusted_close=previous["high"] + 0.2,
    )
    entry_day, sma_day, exit_day = days[260], days[261], days[262]
    bars.append(
        {
            "date": entry_day.isoformat(),
            "open": signal["close"],
            "high": signal["close"] + 0.3,
            "low": signal["close"] - 0.2,
            "close": signal["close"],
            "adjusted_close": signal["close"],
            "volume": 100_000,
        }
    )
    bars.append(
        {
            "date": sma_day.isoformat(),
            "open": 101,
            "high": 101.2,
            "low": 99.2,
            "close": 100.0,
            "adjusted_close": 100.0,
            "volume": 100_000,
        }
    )
    bars.append(
        {
            "date": exit_day.isoformat(),
            "open": 100.0,
            "high": 100.4,
            "low": 99.5,
            "close": 99.8,
            "adjusted_close": 99.8,
            "volume": 100_000,
        }
    )
    universe = {day.isoformat(): {"TEST"} for day in days}
    result = simulate({"TEST": bars}, rules=GPW_1B, sessions=days, universe=universe)
    assert [trade["reason"] for trade in result["trades"]] == ["sma200"]
    assert result["trades"][0]["date"] == exit_day.isoformat()

    signal_frame = build_signal_frame(bars)
    signal_row = signal_frame[signal_frame["date"] == signal["date"]].iloc[0]
    stop_raw = float(signal_row["stop_adj"]) * (float(signal_row["close"]) / float(signal_row["adj_close"]))
    gap = [dict(row) for row in bars]
    for row in gap:
        if row["date"] == entry_day.isoformat():
            row["open"] = stop_raw / 0.995
    skipped = simulate({"TEST": gap}, rules=GPW_1B, sessions=days, universe=universe)
    assert skipped["trades"] == []
    assert skipped["open"] == []
    assert any("blisko" in note or "luka" in note for note in skipped["notes"])


def test_higher_126_day_move_gets_the_only_slot_and_fixture_is_not_the_real_index():
    days = _days(261)
    steep = _uptrend(days[:260], slope=0.2)
    flat = _uptrend(days[:260], slope=0.05)
    for bars in (steep, flat):
        prior = bars[-2]["high"]
        bars[-1].update(close=prior + 0.3, high=prior + 0.5, low=prior - 0.2, open=prior, adjusted_close=prior + 0.3)
        bars.append(
            {
                "date": days[260].isoformat(),
                "open": bars[-1]["close"],
                "high": bars[-1]["close"] + 0.2,
                "low": bars[-1]["close"] - 0.2,
                "close": bars[-1]["close"],
                "adjusted_close": bars[-1]["close"],
                "volume": 100_000,
            }
        )
    universe = {day.isoformat(): {"AAA", "BBB"} for day in days}
    result = simulate(
        {"AAA": steep, "BBB": flat},
        rules=GPW_1B,
        sessions=days,
        universe=universe,
        max_positions=1,
    )
    assert result["open"]
    assert result["open"][0]["symbol"] == "AAA"
    payload = json.loads(Path("tests/fixtures/gpw_universe.json").read_text(encoding="utf-8"))
    assert "TESTOWE" in payload["label"]
    assert wig_symbols([{"Code": "PKN", "Index": "WIG20"}, {"Code": "AAA"}]) == ["PKN"]
    assert wig_symbols([{"Code": "AAA", "Name": "cokolwiek"}]) is None
