"""Dziennik transakcji i raport sesji. Tekst idzie na stdout, czyli do logów Rendera."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from gielda_bot.config import STRATEGY_NAME
from gielda_bot.state import ClosedTrade
from gielda_bot.timeutil import et_date

JOURNAL_HEADER = (
    "date,instrument,direction,reason,entry,SL,TP,RR,qty,risk_USD,risk_pct,result_R"
)

# Jedna rzecz do poprawy, zgodnie z prośbą o tygodniowy przegląd. Nie podnosimy ryzyka sami.
WEEKLY_NOTE = (
    "Poprawka: nie zwiększaj ryzyka powyżej 0,25% na transakcję. "
    "Ostatnie 12 miesięcy testu dały tylko +0,037R, a zasady pozwalają iść do 0,5% "
    "dopiero po 50 transakcjach na papierze z dodatnią expectancy, obsunięciu poniżej 6% "
    "i nowym szczycie kapitału."
)


def price_text(value: float) -> str:
    quantized = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{quantized:.2f}"


def journal_line(
    when: date,
    instrument: str,
    direction: str,
    reason: str,
    entry: float | None,
    stop: float | None,
    take_profit: float | None,
    reward_risk: float | None,
    qty: int | None,
    risk_usd: float | None,
    risk_pct: float | None,
    result_r: float | None,
) -> str:
    """Jeden wiersz dziennika. Puste pole oznacza „jeszcze nie wiadomo” (np. wynik otwartej pozycji)."""

    def num(value: float | None, digits: int) -> str:
        if value is None or value != value:
            return ""
        return f"{value:.{digits}f}"

    columns = [
        when.isoformat(),
        instrument,
        direction,
        reason,
        price_text(entry) if entry is not None and entry == entry else "",
        price_text(stop) if stop is not None and stop == stop else "",
        price_text(take_profit) if take_profit is not None and take_profit == take_profit else "",
        num(reward_risk, 3),
        "" if qty is None else str(qty),
        num(risk_usd, 2),
        num(risk_pct, 3),
        num(result_r, 3),
    ]
    return ",".join(columns)


def reward_risk_ratio(entry: float, stop: float, target: float | None) -> float | None:
    """Odległość do SMA5 podzielona przez odległość do stopu. To nie jest zlecenie take-profit."""
    if target is None or target != target:
        return None
    dist = entry - stop
    if dist <= 0:
        return None
    return (target - entry) / dist


def weekly_summary(
    closed: list[ClosedTrade],
    equity_points: list[tuple[date, float]],
    week: tuple[int, int] | None,
) -> str:
    """Podsumowanie tygodnia ISO: liczba transakcji, skuteczność, średnie R, expectancy, maxDD.

    `week` to (rok, numer tygodnia). None = wszystkie zamknięcia, które dostaliśmy.
    """
    chosen = []
    for trade in closed:
        if week is None or _week(et_date(trade.exit_time)) == week:
            chosen.append(trade)
    lines = [f"Podsumowanie tygodnia — {STRATEGY_NAME}"]
    if week is not None:
        lines.append(f"Tydzień ISO: {week[0]}-W{week[1]:02d}")
    lines.append(f"Liczba transakcji: {len(chosen)}")
    if not chosen:
        lines.append("Brak zamkniętych transakcji w tym tygodniu.")
        lines.append("Wynik strategii: brak nowych danych.")
        lines.append(_maxdd_line(equity_points, week))
        lines.append(WEEKLY_NOTE)
        return "\n".join(lines)
    wins = [trade for trade in chosen if trade.result_r > 0]
    avg_r = sum(trade.result_r for trade in chosen) / len(chosen)
    pnl = sum(trade.pnl for trade in chosen)
    lines.append(f"Skuteczność (WR): {len(wins) / len(chosen) * 100:.1f}%")
    lines.append(f"Średnie R: {avg_r:+.3f}")
    lines.append(f"Expectancy: {avg_r:+.3f} R")
    lines.append(f"Wynik strategii: {pnl:+.2f} USD")
    lines.append(_maxdd_line(equity_points, week))
    lines.append(WEEKLY_NOTE)
    return "\n".join(lines)


def _week(day: date) -> tuple[int, int]:
    iso = day.isocalendar()
    return (iso[0], iso[1])


def _maxdd_line(points: list[tuple[date, float]], week: tuple[int, int] | None) -> str:
    chosen = [eq for day, eq in points if eq > 0 and (week is None or _week(day) == week)]
    if len(chosen) < 2:
        return "MaxDD w tym oknie: brak wystarczającej historii kapitału."
    peak = chosen[0]
    worst = 0.0
    for equity in chosen:
        peak = max(peak, equity)
        if peak > 0:
            worst = min(worst, equity / peak - 1)
    return f"MaxDD w tym oknie: {-worst * 100:.2f}%"
