"""Raporty liczone z danych, nie z opisu. Liczby powstają w kodzie.

1R to ilość razy odległość od wejścia do pierwszego stopu.
R to zysk po kosztach podzielony przez to początkowe ryzyko.
Przesunięcie stopu nie zmienia mianownika.

Porównanie z testem historycznym jest tylko informacją.
Parametrów strategii ten plik nie zmienia.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date

from gielda_bot.config import STRATEGY_NAME, STRATEGY_VERSION

# Liczby z README. Nie są wynikiem tego uruchomienia.
OOS_AVG_R = 0.037
FULL_SAMPLE_AVG_R = 0.055


@dataclass
class ReportCard:
    markdown: str
    html: str
    avg_r: float | None
    closed: int


def initial_risk(entry: float, stop: float, qty: float) -> float:
    return abs(entry - stop) * abs(qty)


def result_r(pnl: float, entry: float, stop: float, qty: float) -> float:
    risk = initial_risk(entry, stop, qty)
    if risk <= 0:
        return 0.0
    return pnl / risk


def _stats(trades: list) -> dict:
    if not trades:
        return {
            "n": 0,
            "win_rate": None,
            "avg_r": None,
            "sum_r": 0.0,
            "profit_factor": None,
            "avg_win": None,
            "avg_loss": None,
            "streak": 0,
            "pnl": 0.0,
        }
    rs = [trade.result_r for trade in trades]
    wins = [trade for trade in trades if trade.result_r > 0]
    losses = [trade for trade in trades if trade.result_r < 0]
    gross_win = sum(trade.pnl for trade in wins)
    gross_loss = abs(sum(trade.pnl for trade in losses))
    streak = longest = 0
    for trade in trades:
        if trade.result_r < 0:
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0
    return {
        "n": len(trades),
        "win_rate": len(wins) / len(trades),
        "avg_r": sum(rs) / len(rs),
        "sum_r": sum(rs),
        "profit_factor": None if gross_loss == 0 else gross_win / gross_loss,
        "avg_win": None if not wins else sum(trade.result_r for trade in wins) / len(wins),
        "avg_loss": None if not losses else sum(trade.result_r for trade in losses) / len(losses),
        "streak": longest,
        "pnl": sum(trade.pnl for trade in trades),
    }


def time_under_water(points: list[tuple[date, float]]) -> int:
    """Ile sesji kapitał był poniżej swojego szczytu, licząc do końca serii."""
    peak = None
    underwater = 0
    for _day, equity in points:
        if equity <= 0:
            continue
        peak = equity if peak is None else max(peak, equity)
        if equity < peak - 1e-9:
            underwater += 1
    return underwater


def current_drawdown(equity: float, peak: float) -> float:
    if peak <= 0:
        return 0.0
    return max(0.0, (peak - equity) / peak)


def shadow_symbols(frames: dict) -> list[str]:
    """Sygnały na ostatniej zamkniętej świecy. Ta sama funkcja co bot, bez zleceń."""
    from gielda_bot.strategy import compute_mr_rsi2

    found = []
    for symbol, frame in frames.items():
        if frame is None or len(frame) < 200:
            continue
        signal = compute_mr_rsi2(frame)
        row = signal.iloc[-1]
        if int(row["sig"]) == 1:
            found.append(symbol)
    return sorted(found)


def shadow_diff(signaled: list[str], traded: list[str]) -> str:
    signaled_set = set(signaled)
    traded_set = set(traded)
    only_signal = sorted(signaled_set - traded_set)
    only_trade = sorted(traded_set - signaled_set)
    if not only_signal and not only_trade:
        return "Sygnał i wykonanie są zgodne."
    parts = []
    if only_signal:
        parts.append("Sygnał był, a zlecenia nie było: " + ", ".join(only_signal) + ".")
    if only_trade:
        parts.append("Zlecenie było bez sygnału na ostatniej świecy: " + ", ".join(only_trade) + ".")
    return " ".join(parts)


def render_session(
    *,
    session: date,
    equity: float,
    cash: float,
    previous_equity: float | None,
    closed: list,
    unrealized: float,
    peak: float,
    open_positions: list[dict],
    skipped: list[str],
    errors: list[str],
    rejects: int,
    slippage_note: str,
    reconcile: str,
) -> ReportCard:
    stats = _stats(closed)
    if previous_equity and previous_equity > 0:
        pnl = equity - previous_equity
        pnl_pct = pnl / previous_equity * 100
    else:
        pnl = None
        pnl_pct = None
    dd = current_drawdown(equity, peak)
    lines = [
        f"# Raport sesji {session.isoformat()} — {STRATEGY_NAME}",
        "",
        f"Wersja strategii: {STRATEGY_VERSION}. To konto paper.",
        "",
        f"- Kapitał: {equity:.2f} USD",
        f"- Gotówka: {cash:.2f} USD",
        (
            f"- Wynik dnia: {pnl:+.2f} USD ({pnl_pct:+.2f}%)"
            if pnl is not None
            else "- Wynik dnia: brak poprzedniego zamknięcia"
        ),
        f"- Zrealizowane R zamkniętych dziś: {stats['sum_r']:+.3f} (N={stats['n']})",
        f"- Niezrealizowany wynik, osobno: {unrealized:+.2f} USD",
        f"- Obsunięcie teraz: {dd * 100:.2f}% | szczyt: {peak:.2f} USD",
        f"- Zamknięte: {stats['n']}",
        (
            f"- Skuteczność: {stats['win_rate'] * 100:.1f}% | średnie R: {stats['avg_r']:+.3f}"
            if stats["n"]
            else "- Skuteczność: brak zamknięć"
        ),
        f"- Odrzucenia zleceń: {rejects}",
        f"- Uzgodnienie z brokerem: {reconcile}",
        f"- Poślizg: {slippage_note}",
        "",
        "## Otwarte pozycje",
    ]
    if not open_positions:
        lines.append("Brak.")
    for position in open_positions:
        flag = "stop potwierdzony" if position.get("stop_ok") else "BRAK potwierdzonego stopu"
        lines.append(
            f"- {position['symbol']}: {position['qty']} szt., wejście {position['entry']:.2f}, {flag}"
        )
    lines.append("")
    lines.append("## Pominięte sygnały")
    lines.extend(f"- {item}" for item in skipped) if skipped else lines.append("Brak.")
    lines.append("")
    lines.append("## Błędy")
    lines.extend(f"- {item}" for item in errors) if errors else lines.append("Brak.")
    markdown = "\n".join(lines)
    return ReportCard(markdown=markdown, html=_html(markdown), avg_r=stats["avg_r"], closed=stats["n"])


def render_weekly(
    *,
    week_label: str,
    closed: list,
    points: list[tuple[date, float]],
    per_symbol: dict[str, list],
    signaled: list[str],
    traded: list[str],
    costs_note: str,
    reliability_note: str,
) -> ReportCard:
    stats = _stats(closed)
    all_stats = stats
    peak = 0.0
    worst = 0.0
    running_peak = 0.0
    for _day, equity in points:
        if equity <= 0:
            continue
        running_peak = equity if running_peak <= 0 else max(running_peak, equity)
        if running_peak:
            worst = max(worst, (running_peak - equity) / running_peak)
            peak = running_peak
    pf = "brak" if all_stats["profit_factor"] is None else f"{all_stats['profit_factor']:.2f}"
    wr = "brak" if all_stats["win_rate"] is None else f"{all_stats['win_rate'] * 100:.1f}% (N={all_stats['n']})"
    avg = "brak" if all_stats["avg_r"] is None else f"{all_stats['avg_r']:+.3f}"
    lines = [
        f"# Raport tygodnia {week_label} — {STRATEGY_NAME}",
        "",
        f"- Suma R: {all_stats['sum_r']:+.3f}",
        f"- Średnie R: {avg}",
        f"- Skuteczność: {wr}",
        f"- Profit factor: {pf}",
        (
            f"- Średni zysk: {all_stats['avg_win']:+.3f} R | średnia strata: {all_stats['avg_loss']:+.3f} R"
            if all_stats["avg_win"] is not None and all_stats["avg_loss"] is not None
            else "- Średni zysk i strata: za mało zamknięć"
        ),
        f"- Najdłuższa seria strat: {all_stats['streak']}",
        f"- Największe obsunięcie w oknie: {worst * 100:.2f}%",
        f"- Sesje pod wodą: {time_under_water(points)}",
        "",
        "## ETF-y",
    ]
    if not per_symbol:
        lines.append("Brak zamknięć w podziale na ETF.")
    for symbol, trades in sorted(per_symbol.items()):
        item = _stats(trades)
        lines.append(f"- {symbol}: N={item['n']}, suma R {item['sum_r']:+.3f}")
    paper = "brak zamknięć" if all_stats["avg_r"] is None else f"{all_stats['avg_r']:+.3f} R"
    lines.extend(
        [
            "",
            "## Koszty, poślizg, niezawodność",
            f"- {costs_note}",
            f"- {reliability_note}",
            "",
            "## Porównanie z testem, którego bot nie używał do budowy reguł",
            f"- Ostatnie 12 miesięcy testu: {OOS_AVG_R:+.3f} R. Cała próba: {FULL_SAMPLE_AVG_R:+.3f} R.",
            f"- Paper w tym raporcie: {paper}.",
            "- To nie jest powód, żeby zmieniać parametry. Progi gotowości są opisane osobno i nie są obniżane po wyniku.",
            "",
            "## Cień strategii",
            shadow_diff(signaled, traded),
            "Cień liczy ten sam RSI(2) na tych samych zamkniętych świecach. Różnica sygnału to co innego niż różnica wykonania (odrzucone albo niewysłane zlecenie).",
        ]
    )
    markdown = "\n".join(lines)
    return ReportCard(markdown=markdown, html=_html(markdown), avg_r=all_stats["avg_r"], closed=all_stats["n"])


def _html(markdown: str) -> str:
    body = "".join(f"<p>{html.escape(line)}</p>" if line else "<br>" for line in markdown.splitlines())
    return (
        "<!DOCTYPE html><html lang=\"pl\"><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(STRATEGY_NAME)}</title></head><body>{body}</body></html>"
    )


def write_report_files(card: ReportCard, directory, stem: str) -> tuple[str, str]:
    from pathlib import Path

    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    md = folder / f"{stem}.md"
    page = folder / f"{stem}.html"
    md.write_text(card.markdown, encoding="utf-8")
    page.write_text(card.html, encoding="utf-8")
    return str(md), str(page)
