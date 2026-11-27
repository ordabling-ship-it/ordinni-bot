"""Lista gotowości do rozmowy o prawdziwych pieniądzach. Nic nie włącza.

Progi są polityką. Nie obniża się ich po obejrzeniu wyniku.
Brak liczby = punkt niezaliczony (BRAK DANYCH), nie „uznajemy, że przeszło”.
"""

from __future__ import annotations

# Te liczby nie pochodzą z dopasowania do paperu. Zmiana wymaga świadomej decyzji właściciela.
POLICY = {
    "min_paper_months": 6,
    "min_closed_trades": 200,
    "min_avg_r": 0.0,
    "min_profit_factor": 1.2,
    "max_drawdown": 0.05,
    "max_symbol_share": 0.40,
    "max_trade_share": 0.15,
    "min_timely_checks": 0.995,
    "clean_sessions": 60,
}


def _fail(name: str, detail: str) -> dict:
    return {"name": name, "passed": False, "detail": detail}


def _ok(name: str, detail: str) -> dict:
    return {"name": name, "passed": True, "detail": detail}


def evaluate(metrics: dict) -> dict:
    """metrics to słownik liczb z paperu i z testu OOS. Brak klucza = niezaliczone."""
    checks = []

    def need(key):
        if key not in metrics or metrics[key] is None:
            checks.append(_fail(key, "BRAK DANYCH"))
            return None
        return metrics[key]

    months = need("paper_months")
    if months is not None:
        checks.append(
            _ok("paper_months", f"{months} mies.")
            if months >= POLICY["min_paper_months"]
            else _fail("paper_months", f"{months} mies., próg {POLICY['min_paper_months']}")
        )
    trades = need("closed_trades")
    if trades is not None:
        checks.append(
            _ok("closed_trades", str(trades))
            if trades >= POLICY["min_closed_trades"]
            else _fail("closed_trades", f"{trades}, próg {POLICY['min_closed_trades']}")
        )
    for label, key in (("paper_avg_r", "paper_avg_r"), ("oos_avg_r", "oos_avg_r")):
        value = need(key)
        if value is not None:
            checks.append(
                _ok(label, f"{value:+.3f}")
                if value > POLICY["min_avg_r"]
                else _fail(label, f"{value:+.3f}, próg > {POLICY['min_avg_r']}")
            )
    for label, key in (("paper_pf", "paper_profit_factor"), ("oos_pf", "oos_profit_factor")):
        value = need(key)
        if value is not None:
            checks.append(
                _ok(label, f"{value:.2f}")
                if value >= POLICY["min_profit_factor"]
                else _fail(label, f"{value:.2f}, próg {POLICY['min_profit_factor']}")
            )
    share = need("max_symbol_share")
    if share is not None:
        checks.append(
            _ok("symbol_share", f"{share:.0%}")
            if share <= POLICY["max_symbol_share"]
            else _fail("symbol_share", f"{share:.0%} przy progu {POLICY['max_symbol_share']:.0%}")
        )
    trade_share = need("max_trade_share")
    if trade_share is not None:
        checks.append(
            _ok("trade_share", f"{trade_share:.0%}")
            if trade_share <= POLICY["max_trade_share"]
            else _fail("trade_share", f"{trade_share:.0%} przy progu {POLICY['max_trade_share']:.0%}")
        )
    stressed = need("avg_r_at_2x_cost")
    if stressed is not None:
        checks.append(
            _ok("two_x_cost", f"{stressed:+.3f}")
            if stressed > POLICY["min_avg_r"]
            else _fail("two_x_cost", f"{stressed:+.3f}")
        )
    dd = need("max_drawdown")
    if dd is not None:
        checks.append(
            _ok("drawdown", f"{dd:.1%}")
            if dd < POLICY["max_drawdown"]
            else _fail("drawdown", f"{dd:.1%}, próg < {POLICY['max_drawdown']:.0%}")
        )
    clean = need("clean_sessions_60")
    if clean is not None:
        checks.append(
            _ok("clean_sessions", "tak" if clean else "nie")
            if clean
            else _fail("clean_sessions", "w ostatnich 60 sesjach był błąd krytyczny, dubel albo ekspozycja poza limitem")
        )
    timely = need("timely_check_rate")
    if timely is not None:
        checks.append(
            _ok("timely_checks", f"{timely:.1%}")
            if timely >= POLICY["min_timely_checks"]
            else _fail("timely_checks", f"{timely:.1%}, próg {POLICY['min_timely_checks']:.1%}")
        )
    failures = need("failure_tests_passed")
    if failures is not None:
        checks.append(_ok("failure_tests", "tak") if failures else _fail("failure_tests", "testy awarii nie są zielone"))
    passed = all(item["passed"] for item in checks) and len(checks) > 0
    return {
        "passed": passed,
        "live_trading_enabled": False,
        "pilot_risk_if_owner_decides": 0.0005,
        "checks": checks,
        "policy": dict(POLICY),
    }
