"""Walk-forward nie zagląda w przyszłość i nie obniża progów."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from gielda_bot.indicators import rsi
from gielda_bot.readiness import POLICY, evaluate
from gielda_bot.strategy import compute_mr_rsi2
from gielda_bot.walkforward import (
    FROZEN,
    block_bootstrap_mean,
    holdout_range,
    iter_windows,
    research_signal,
    run_walk_forward,
)


def _business_days(start: date, count: int) -> list[date]:
    found = []
    day = start
    while len(found) < count:
        if day.weekday() < 5:
            found.append(day)
        day += timedelta(days=1)
    return found


def _frame(days: list[date]) -> pd.DataFrame:
    rng = np.random.default_rng(4)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, len(days))))
    opened = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "Open": opened,
            "High": np.maximum(opened, close) * 1.01,
            "Low": np.minimum(opened, close) * 0.99,
            "Close": close,
        },
        index=pd.DatetimeIndex(pd.to_datetime(days)),
    )


def test_frozen_research_signal_matches_the_live_formula():
    frame = _frame(_business_days(date(2018, 1, 2), 260))
    live = compute_mr_rsi2(frame)
    research = research_signal(frame, FROZEN["rsi_entry"], FROZEN["atr_mult"])
    pd.testing.assert_series_equal(live["sig"], research["sig"], check_names=False)


def test_indicator_does_not_use_future_bars():
    frame = _frame(_business_days(date(2018, 1, 2), 300))
    full = rsi(frame["Close"], 2)
    cut = rsi(frame["Close"].iloc[:120], 2)
    pd.testing.assert_series_equal(full.iloc[:120], cut)


def test_windows_leave_the_last_year_untouched_and_need_six_tests():
    days = _business_days(date(2016, 1, 4), 2600)
    windows = iter_windows(days)
    assert len(windows) >= 6
    holdout = holdout_range(days)
    assert holdout is not None
    for window in windows:
        assert window["test"][1] <= holdout[0]
        assert window["train"][1] <= window["test"][0]
    result = run_walk_forward(_frame(days))
    assert result["window_count"] >= 6
    assert result["holdout"][0] == holdout[0]
    for row in result["windows"]:
        assert row["params"]["rsi_entry"] in (8.0, 10.0, 12.0)
        assert row["test"][0] >= holdout[0] or row["test"][1] <= holdout[0]


def test_block_bootstrap_is_tight_when_every_day_is_the_same():
    stats = block_bootstrap_mean([0.1] * 30, block=5, draws=50, seed=1)
    assert stats["mean"] == pytest.approx(0.1)
    assert stats["low"] == pytest.approx(0.1)
    assert stats["high"] == pytest.approx(0.1)


def test_readiness_fails_closed_and_does_not_change_policy():
    before = dict(POLICY)
    result = evaluate(
        {
            "paper_months": 1,
            "closed_trades": 10,
            "paper_avg_r": 0.2,
            "oos_avg_r": 0.2,
            "paper_profit_factor": 2,
            "oos_profit_factor": 2,
            "max_symbol_share": 0.1,
            "max_trade_share": 0.05,
            "avg_r_at_2x_cost": 0.05,
            "max_drawdown": 0.01,
            "clean_sessions_60": True,
            "timely_check_rate": 1,
            "failure_tests_passed": True,
        }
    )
    assert result["passed"] is False
    assert result["live_trading_enabled"] is False
    assert result["pilot_risk_if_owner_decides"] == 0.0005
    assert POLICY == before
    missing = evaluate({})
    assert missing["passed"] is False
    assert any(item["detail"] == "BRAK DANYCH" for item in missing["checks"])
