"""Limity z engine.py: wielkość pozycji, strata dnia i tygodnia, 10% DD, seria strat."""

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from gielda_bot.config import RISK_FRACTION
from gielda_bot.risk import (
    breakeven_decision,
    correlation_blocks,
    daily_loss_blocks,
    drawdown_killed,
    expectancy_shutoff,
    size_long,
    tighten_stop,
    time_exit_due,
    weekly_loss_blocks,
)
from gielda_bot.safety import SafetyError, assert_risk_not_increased
from gielda_bot.state import replay_risk_state


def test_size_matches_the_backtest_arithmetic():
    # equity 100_000, cena 400, poślizg 0,03%, stop 390 → dist 10,12, budżet 250, qty 24.
    decision = size_long(100_000, 400, 390, reduced_left=0, open_count=0, open_risk_usd=0, gross_notional=0)
    assert decision.blocked is None
    assert decision.est_fill == pytest.approx(400.12)
    assert decision.dist == pytest.approx(10.12)
    assert decision.qty == 24
    assert decision.risk_usd == pytest.approx(242.88)
    assert decision.risk_frac == pytest.approx(RISK_FRACTION)
    assert decision.risk_usd <= 100_000 * RISK_FRACTION + 1e-6


def test_gap_notional_gross_positions_and_open_risk():
    assert size_long(100_000, 100, 101, 0, 0, 0, 0).blocked == "gap"
    # Bardzo bliski stop robi duży wolumen, więc ucina go limit 25% kapitału.
    capped = size_long(100_000, 100, 99.9, 0, 0, 0, 0)
    assert capped.qty == math_floor_notional()
    assert capped.risk_usd <= 100_000 * RISK_FRACTION + 1e-6
    assert size_long(100_000, 400, 390, 0, 0, 0, gross_notional=145_000).blocked == "notional"
    assert size_long(100_000, 400, 390, 0, open_count=8, open_risk_usd=0, gross_notional=0).blocked == "max_pos"
    assert size_long(100_000, 400, 390, 0, 0, open_risk_usd=2900, gross_notional=0).blocked == "open_risk"


def math_floor_notional() -> int:
    fill = 100 * 1.0003
    return int(__import__("math").floor(0.25 * 100_000 / fill))


def test_stop_only_moves_toward_a_smaller_loss():
    assert tighten_stop(100, 101) == 101
    assert tighten_stop(100, 99) is None
    assert tighten_stop(None, 90) == 90
    with pytest.raises(SafetyError):
        assert_risk_not_increased(0.005)


def test_three_losses_halve_risk_for_five_entries_and_a_win_does_not_restore_it():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    closes = [(t0 + timedelta(days=i), -10.0) for i in range(3)]
    streak, reduced = replay_risk_state([], closes)
    assert streak == 0
    assert reduced == 5
    # Pięć kolejnych wejść zużywa obniżkę. Zysk w trakcie jej nie kasuje.
    entries = [t0 + timedelta(days=10 + i) for i in range(2)]
    win = (t0 + timedelta(days=12, hours=6), 5.0)
    later_entries = [t0 + timedelta(days=13 + i) for i in range(4)]
    streak, reduced = replay_risk_state(entries + later_entries, closes + [win])
    # 2 wejścia przed wygraną i 4 po niej = 6 wejść, a obniżka była na 5.
    # Szóste wejście jest już po wyczerpaniu obniżki, więc reduced_left wraca do 0.
    assert reduced == 0
    half = size_long(100_000, 400, 390, reduced_left=5, open_count=0, open_risk_usd=0, gross_notional=0)
    full = size_long(100_000, 400, 390, reduced_left=0, open_count=0, open_risk_usd=0, gross_notional=0)
    assert half.risk_frac == pytest.approx(RISK_FRACTION / 2)
    assert half.qty < full.qty
    assert half.risk_usd <= full.risk_usd


def test_fifty_nonpositive_trades_turn_the_strategy_off():
    assert not expectancy_shutoff([-1.0] * 49)
    assert expectancy_shutoff([-0.1] * 50)
    assert not expectancy_shutoff([0.2] * 50)
    assert expectancy_shutoff([0.2] * 49 + [-20.0])


def test_drawdown_daily_and_weekly_limits():
    assert drawdown_killed(90_000, 100_000)
    assert not drawdown_killed(90_001, 100_000)
    days = [date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20)]
    # 16 pon, 17 wt, 18 śr, 19 czw, 20 pt. Dziś poniedziałek 23.
    flat = list(zip(days, [100_000] * 5))
    assert not daily_loss_blocks(flat, date(2026, 11, 23))
    down = list(zip(days, [100_000, 100_000, 100_000, 100_000, 97_000]))
    assert daily_loss_blocks(down, date(2026, 11, 23))
    # Tydzień: piątek 13.11 = 100k (baza), pon 16.11 = 94k, wt 17.11 = 97k (odbicie).
    # Blokada zostaje do końca tygodnia, choć wtorek już nie jest 5% pod kreską.
    week = [
        (date(2026, 11, 13), 100_000),
        (date(2026, 11, 16), 94_000),
        (date(2026, 11, 17), 97_000),
    ]
    assert weekly_loss_blocks(week, date(2026, 11, 18))
    assert not weekly_loss_blocks(week, date(2026, 11, 23))


def test_time_exit_and_same_bar_breakeven():
    start = date(2026, 1, 5)
    sessions = []
    day = start
    while len(sessions) < 15:
        if day.weekday() < 5:
            sessions.append(day)
        day += timedelta(days=1)
    entry = sessions[0]
    assert not time_exit_due(entry, sessions[10], sessions)
    assert time_exit_due(entry, sessions[11], sessions)
    # Świeca dotyka +1R i wraca na próg → wyjście. Sama +1R → przesunięcie stopu.
    exit_now = breakeven_decision([120], [100], entry=110, stop0=100)
    assert exit_now.action == "exit"
    move = breakeven_decision([120], [111], entry=110, stop0=100)
    assert move.action == "move"
    assert move.stop is not None and move.stop > 110
    assert breakeven_decision([115], [105], entry=110, stop0=100).action == "hold"


def test_correlation_blocks_the_third_cluster_member():
    rng = np.random.default_rng(1)
    spy = rng.normal(0, 1, 80)
    frame = pd.DataFrame(
        {
            "SPY": spy,
            "QQQ": spy + rng.normal(0, 0.01, 80),
            "GLD": rng.normal(0, 1, 80),
        }
    )
    assert frame["SPY"].corr(frame["QQQ"]) > 0.7
    assert abs(frame["SPY"].corr(frame["GLD"])) < 0.7
    assert not correlation_blocks("QQQ", ["SPY"], frame)
    assert correlation_blocks("IWM", ["SPY", "QQQ"], frame.assign(IWM=spy))
    assert not correlation_blocks("GLD", ["SPY", "QQQ"], frame)
