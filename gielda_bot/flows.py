"""Wpłaty i wypłaty nie są wynikiem strategii.

Szczyt do wyłącznika 10% liczymy z kapitału po odjęciu przepływów.
Wypłata nie udaje straty. Wpłata nie podnosi szczytu.
"""

from __future__ import annotations

from datetime import date, datetime

FLOW_TYPES = {"CSD", "CSW", "JNLC", "JNLS", "TRANS"}


def _day(value) -> date | None:
    if not value:
        return None
    text = str(value)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def flows_by_session(activities: list[dict]) -> dict[date, float]:
    """Suma zewnętrznych przepływów na dzień. Wpłata dodatnia, wypłata ujemna."""
    totals: dict[date, float] = {}
    for activity in activities or []:
        kind = str(activity.get("activity_type") or "").upper()
        if kind not in FLOW_TYPES:
            continue
        day = _day(activity.get("date") or activity.get("transaction_time"))
        if day is None:
            continue
        try:
            amount = float(activity.get("net_amount"))
        except (TypeError, ValueError):
            continue
        totals[day] = totals.get(day, 0.0) + amount
    return totals


def flow_adjusted_equity(points: list[tuple[date, float]], flows: dict[date, float]) -> tuple[float | None, float | None]:
    """Ostatni kapitał oczyszczony z przepływów i szczyt tej serii."""
    series = [(day, equity) for day, equity in points if equity == equity and equity > 0]
    if not series:
        return None, None
    synthetic = series[0][1]
    peak = synthetic
    previous = series[0][1]
    for day, equity in series[1:]:
        synthetic += equity - previous - flows.get(day, 0.0)
        peak = max(peak, synthetic)
        previous = equity
    return synthetic, peak


def parse_when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
