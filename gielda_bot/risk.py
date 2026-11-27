"""Wielkość pozycji i filtry ryzyka — ta sama matematyka co engine.py (część akcyjna).

Wolumen = floor( kapitał × %ryzyka / odległość stopu ). Całe akcje, bez ułamków.
Stop istniejącej pozycji wolno przesuwać tylko w stronę mniejszej straty.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import pandas as pd

from gielda_bot.config import (
    BE_R,
    CORR_THRESHOLD,
    CORR_WINDOW,
    DAILY_LOSS_LIMIT,
    DD_KILL,
    MAX_BARS,
    MAX_CORR_POSITIONS,
    MAX_GROSS,
    MAX_OPEN_RISK,
    MAX_POSITION_NOTIONAL,
    MAX_POSITIONS,
    RISK_FRACTION,
    SLIPPAGE,
    STRICT_MAX_GROSS,
    STRICT_MAX_OPEN_RISK,
    WEEKLY_LOSS_LIMIT,
)
from gielda_bot.safety import assert_risk_not_increased, risk_fraction


@dataclass(frozen=True)
class SizeDecision:
    qty: int
    risk_usd: float
    risk_frac: float
    est_fill: float
    dist: float
    blocked: str | None = None


def estimated_fill(price: float) -> float:
    """Cena fillu jak w silniku: open + 0,03% (dla long). Tu ceną jest kwotowanie przed otwarciem."""
    return price * (1 + SLIPPAGE)


def breakeven_stop(entry: float) -> float:
    """Próg rentowności z kosztami obu stron: entry + 2 × (entry × 0,03%)."""
    return entry + 2 * (entry * SLIPPAGE)


def size_long(
    equity: float,
    price: float,
    stop: float,
    reduced_left: int,
    open_count: int,
    open_risk_usd: float,
    gross_notional: float,
) -> SizeDecision:
    """Policz całe akcje albo powiedz, który limit odrzucił transakcję."""
    frac = risk_fraction(reduced_left)
    assert_risk_not_increased(frac)
    if equity <= 0 or price <= 0 or stop != stop:
        return SizeDecision(0, 0.0, frac, price, 0.0, "notional")
    fill = estimated_fill(price)
    dist = fill - stop
    # Luka przez stop (open <= stop) — silnik pomija takie wejście.
    if dist <= 0:
        return SizeDecision(0, 0.0, frac, fill, dist, "gap")
    budget = equity * frac
    qty = math.floor(budget / dist)
    max_by_name = math.floor(MAX_POSITION_NOTIONAL * equity / fill)
    if qty > max_by_name:
        qty = max_by_name
    if qty <= 0:
        return SizeDecision(0, 0.0, frac, fill, dist, "notional")
    if gross_notional + qty * fill > MAX_GROSS * equity:
        return SizeDecision(0, 0.0, frac, fill, dist, "notional")
    if open_count >= MAX_POSITIONS:
        return SizeDecision(0, 0.0, frac, fill, dist, "max_pos")
    this_risk = dist * qty
    if open_risk_usd + this_risk > MAX_OPEN_RISK * equity:
        return SizeDecision(0, 0.0, frac, fill, dist, "open_risk")
    # Po obcięciu ilości ryzyko nie może przekroczyć budżetu (brak dokładania).
    if this_risk > budget + 1e-6:
        raise AssertionError("wyliczone ryzyko jest większe niż budżet")
    return SizeDecision(qty, this_risk, frac, fill, dist, None)


def clamp_to_stricter_caps(
    qty: int,
    dist: float,
    fill: float,
    equity: float,
    open_risk: float,
    gross: float,
) -> int:
    """Obetnij ilość do 1% ryzyka łącznie i do 100% brutto. Nigdy nie zwiększa qty."""
    if qty < 1 or dist <= 0 or fill <= 0 or equity <= 0:
        return 0
    room_risk = STRICT_MAX_OPEN_RISK * equity - open_risk
    room_gross = STRICT_MAX_GROSS * equity - gross
    if room_risk <= 0 or room_gross <= 0:
        return 0
    capped = min(qty, math.floor(room_risk / dist), math.floor(room_gross / fill))
    return max(0, capped)


def pending_risk_reserve(pending_symbols: int, equity: float) -> float:
    """Nieznane ryzyko wiszącego wejścia liczymy jak pełne 0,25%. To tylko zmniejsza kolejne wejścia."""
    if pending_symbols <= 0 or equity <= 0:
        return 0.0
    return pending_symbols * equity * RISK_FRACTION


def open_risk_usd(entry: float, stop: float, qty: float) -> float:
    """Ryzyko pozycji. Po przesunięciu stopu na BE (stop >= entry) wychodzi 0, jak w silniku."""
    return max(0.0, (entry - stop) * qty)


def tighten_stop(current: float | None, proposed: float) -> float | None:
    """Nowy stop longa albo None, gdy propozycja nie zmniejsza straty.

    Brak bieżącego stopu nie uprawnia do ustawienia stopu dalej, niż planowaliśmy —
    pierwsza cena i tak przychodzi z sygnału. Tu tylko pilnujemy kierunku.
    """
    if current is None:
        return proposed
    if proposed > current + 1e-9:
        return proposed
    return None


def correlated_count(symbol: str, held: list[str], returns: pd.DataFrame) -> int:
    """Ile otwartych pozycji ma korelację dziennych zwrotów > 0,7 z kandydatem.

    Wszystkie pozycje tej strategii są długie, więc znak z silnika (+1) nic nie zmienia.
    Okno: ostatnie 60 zwrotów, bez patrzenia w dzień, którego jeszcze nie ma.
    """
    if symbol not in returns.columns or not held:
        return 0
    window = returns.tail(CORR_WINDOW)
    count = 0
    for other in held:
        if other == symbol or other not in returns.columns:
            continue
        pair = window[[symbol, other]].dropna()
        if len(pair) < 20:
            continue
        corr = float(pair[symbol].corr(pair[other]))
        if corr == corr and corr > CORR_THRESHOLD:
            count += 1
    return count


def correlation_blocks(symbol: str, held: list[str], returns: pd.DataFrame) -> bool:
    return correlated_count(symbol, held, returns) >= MAX_CORR_POSITIONS


def expectancy_shutoff(results: list[float]) -> bool:
    """ZASADY: po 50 transakcjach expectancy ≤ 0 → wyłącz strategię.

    Lista to wynik R zamkniętych transakcji, od najstarszej. Wyłączenie zostaje,
    bo nowych transakcji już nie dokładamy, więc średnia sama nie wróci powyżej zera.
    """
    if len(results) < 50:
        return False
    return sum(results) / len(results) <= 0


def drawdown_killed(equity: float, peak: float) -> bool:
    """True, gdy equity spadło do 90% szczytu lub niżej (próg silnika: <=)."""
    if peak <= 0 or equity != equity:
        return False
    return equity <= peak * (1 - DD_KILL)


def peak_and_official_equity(points: list[tuple[date, float]], today: date) -> tuple[float | None, float | None]:
    """Szczyt i ostatnie oficjalne zamknięcie ze świec dziennych historii konta (daty < dziś)."""
    done = [(d, eq) for d, eq in points if d < today and eq == eq and eq > 0]
    if not done:
        return None, None
    official = done[-1][1]
    peak = max(eq for _, eq in done)
    return peak, official


def daily_loss_blocks(points: list[tuple[date, float]], today: date) -> bool:
    """Wczorajsza sesja straciła ≥ 2% wobec poprzedniego zamknięcia → dziś bez wejść."""
    done = [(d, eq) for d, eq in points if d < today and eq > 0]
    if len(done) < 2:
        return False
    previous = done[-2][1]
    yesterday = done[-1][1]
    return yesterday <= previous * (1 - DAILY_LOSS_LIMIT)


def weekly_loss_blocks(points: list[tuple[date, float]], today: date) -> bool:
    """Gdy w tym tygodniu ISO któreś zamknięcie było ≤ 95% kapitału z początku tygodnia.

    Blokada trwa do końca tygodnia, nawet jeśli kapitał potem odrobi (tak robi silnik).
    Nowy tydzień ISO zdejmuje blokadę. Piątkowy sygnał może wejść w poniedziałek —
    tak samo jest w engine.py, bo poniedziałek to już inne iso-tygodnie.
    """
    done = [(d, eq) for d, eq in points if d < today and eq > 0]
    if len(done) < 2:
        return False

    def week(d: date) -> tuple[int, int]:
        iso = d.isocalendar()
        return (iso[0], iso[1])

    if week(done[-1][0]) != week(today):
        return False
    baseline = None
    for d, eq in done:
        if week(d) != week(today):
            baseline = eq
    if baseline is None:
        return False
    limit = baseline * (1 - WEEKLY_LOSS_LIMIT)
    return any(eq <= limit for d, eq in done if week(d) == week(today))


def completed_sessions_between(entry: date, today: date, sessions: list[date]) -> int:
    """Ile sesji jest ściśle po dniu wejścia i ściśle przed dzisiejszym otwarciem.

    W silniku bars dochodzi do max_bars na otwarciu, a exit_next rusza dopiero
    na kolejnym otwarciu. Dlatego wyjście czasowe jest należne, gdy takich
    sesji uzbierało się >= MAX_BARS.
    """
    return sum(1 for d in sessions if entry < d < today)


def time_exit_due(entry: date, today: date, sessions: list[date]) -> bool:
    return completed_sessions_between(entry, today, sessions) >= MAX_BARS


@dataclass(frozen=True)
class BreakevenDecision:
    action: str  # hold | move | exit
    stop: float | None = None


def breakeven_decision(
    highs: list[float],
    lows: list[float],
    entry: float,
    stop0: float,
) -> BreakevenDecision:
    """Pierwsza świeca, która dotknęła +1R.

    Jeśli ta sama świeca wróciła do progu rentowności, silnik zamyka na BE
    (u nas: zlecenie sprzedaży na najbliższe otwarcie, bo cron jest raz dziennie).
    Jeśli tylko dotknęła 1R, stop wędruje na BE i zostaje tam.
    """
    if stop0 >= entry:
        return BreakevenDecision("hold")
    dist = (entry - stop0) * BE_R
    one_r = entry + dist
    be = breakeven_stop(entry)
    for high, low in zip(highs, lows):
        if high != high or low != low:
            continue
        if high >= one_r:
            if low <= be:
                return BreakevenDecision("exit", be)
            return BreakevenDecision("move", be)
    return BreakevenDecision("hold")
