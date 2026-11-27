"""Nadzór w trakcie sesji i krótki odczyt po zamknięciu.

Poranny cron (execute) składa wejścia przed otwarciem. Ta faza jest osobna:
ma sprawdzić, czy stop naprawdę leży na giełdzie, gdy sesja już trwa.
Nie otwiera nowych pozycji. Nie kasuje listy GIELDA_KILL_SWITCH.
"""

from __future__ import annotations

from datetime import date, timedelta

from gielda_bot.broker import BrokerError
from gielda_bot.config import STRATEGY_NAME, UNIVERSE
from gielda_bot.orders import flatten_long
from gielda_bot.runner import SessionReport, _load
from gielda_bot.safety import SafetyError, redact, validate_stop_sell
from gielda_bot.schedule import hours_from_calendar, stop_check_window
from gielda_bot.state import make_stop_id, reconstruct
from gielda_bot.timeutil import et_date, parse_time


def run_supervise(broker, settings) -> SessionReport:
    secrets = settings.secrets
    try:
        clock = broker.get_clock()
        now = parse_time(clock["timestamp"])
        today = et_date(now)
        calendar = broker.get_calendar(
            (today - timedelta(days=10)).isoformat(),
            (today + timedelta(days=5)).isoformat(),
        )
    except (BrokerError, KeyError, TypeError, ValueError) as exc:
        text = redact(f"Nadzór GIELDA — nie odczytałem zegara.\nBłąd: {exc}", secrets)
        return SessionReport(text=text, exit_code=1, blocked_reasons=["api"])

    sessions = sorted({row["date"] for row in calendar})
    if today.isoformat() not in sessions:
        return SessionReport(
            text=(
                f"Nadzór GIELDA — {STRATEGY_NAME}\n"
                f"Data: {today.isoformat()}. Giełda w USA zamknięta. Stopów nie ruszam."
            ),
            exit_code=0,
        )
    if not bool(clock.get("is_open")):
        return SessionReport(
            text=(
                f"Nadzór GIELDA — {STRATEGY_NAME}\n"
                f"Data: {today.isoformat()}. Sesja jeszcze nie trwa albo już się skończyła.\n"
                "Wejścia składa tylko poranny cron. Tutaj nic nie wysyłam."
            ),
            exit_code=0,
        )

    hours = hours_from_calendar(calendar, today)
    opened = parse_time(clock.get("next_open"))
    # Gdy sesja już trwa, next_open wskazuje kolejny dzień. Otwarcie bierzemy z kalendarza.
    if hours is not None:
        from gielda_bot.schedule import combine_session

        opened = combine_session(today, hours.open_local).astimezone(now.tzinfo)
    due = stop_check_window(now, opened)
    try:
        orders = broker.get_orders() or []
        positions = broker.get_positions() or []
        account = broker.get_account()
    except (BrokerError, AttributeError) as exc:
        return SessionReport(
            text=redact(f"Nadzór GIELDA — błąd odczytu konta.\nBłąd: {exc}", secrets),
            exit_code=1,
            blocked_reasons=["api"],
        )
    recon = reconstruct(orders)
    lines = [
        f"Nadzór GIELDA — {STRATEGY_NAME}",
        f"Data: {today.isoformat()}. Sesja trwa.",
        "Kontrola stopu 15–40 min po otwarciu: " + ("tak, to jest to okno." if due else "nie, ale i tak sprawdzam stopy."),
        f"Pozycje tej strategii: {len(recon.open_lots)}.",
    ]
    problems: list[str] = []
    api_qty = {}
    for position in positions:
        symbol = position.get("symbol") or ""
        if symbol:
            api_qty[symbol] = position.get("qty")
    for lot in recon.open_lots:
        stop = recon.stops.get(lot.symbol)
        if stop is not None and stop.qty >= lot.qty and stop.stop_price > 0:
            lines.append(
                f"{lot.symbol}: stop potwierdzony, {stop.qty} szt. przy {stop.stop_price:.2f}."
            )
            continue
        problems.append(lot.symbol)
        if settings.dry_run:
            lines.append(
                f"DRY-RUN: {lot.symbol} nie ma stopu na całą pozycję. "
                "Nic nie wysyłam. Po otwarciu, w oknie 15–40 min, paper by zamknął pozycję albo dołożył stop."
            )
            continue
        if due:
            state, _response = flatten_long(broker, lot.symbol, today, "stop")
            if state == "flat":
                lines.append(
                    f"{lot.symbol}: stop nie pokrywał pozycji w oknie po otwarciu. Zamknąłem pozycję i sprawdziłem, że nie została krótka."
                )
            else:
                lines.append(
                    f"{lot.symbol}: nie potwierdziłem zamknięcia (stan {state}). Nowe wejścia zablokowane. Stop, jeśli jeszcze jest, zostaje."
                )
            continue
        if stop is not None and stop.qty < lot.qty:
            lines.append(
                f"{lot.symbol}: stop obejmuje {stop.qty} szt., a pozycja ma {lot.qty}. "
                "Przed oknem 15–40 min nie dokładam drugiego zlecenia."
            )
            continue
        placed = _place_protective_stop(broker, lot, today, lines, secrets)
        if not placed:
            problems.append(lot.symbol)
    naked_api = [symbol for symbol in api_qty if symbol in UNIVERSE and symbol not in {lot.symbol for lot in recon.open_lots}]
    if naked_api:
        lines.append("Na koncie są sztuki spoza zleceń bota: " + ", ".join(sorted(naked_api)) + ".")
        problems.extend(naked_api)
    if problems:
        lines.append(
            "HANDEL NOWYMI POZYCJAMI: zablokowany do wyjaśnienia brakującego stopu. "
            "Kapitał na koncie (odczyt): "
            + str(account.get("equity"))
        )
        return SessionReport(text=redact("\n".join(lines), secrets), exit_code=1, blocked_reasons=["stop"])
    lines.append("Nowe wejścia: ta faza ich nie składa. Stopy wyglądają na pokryte.")
    return SessionReport(text=redact("\n".join(lines), secrets), exit_code=0)


def run_post_close(broker, settings) -> SessionReport:
    """Odczyt po sesji bez zleceń. Pełny raport liczbowy dochodzi w osobnej fazie raportu."""
    secrets = settings.secrets
    try:
        clock = broker.get_clock()
        now = parse_time(clock["timestamp"])
        today = et_date(now)
        calendar = broker.get_calendar(
            (today - timedelta(days=120)).isoformat(),
            (today + timedelta(days=10)).isoformat(),
        )
        sessions = sorted({date.fromisoformat(row["date"]) for row in calendar})
        hours = hours_from_calendar(calendar, today)
        snap = _load(
            broker,
            settings,
            today,
            now,
            parse_time(clock.get("next_open")),
            False,
            sessions,
            hours.open_local.strftime("%H:%M") if hours else "09:30",
            hours.close_local.strftime("%H:%M") if hours else "16:00",
        )
    except (BrokerError, KeyError, TypeError, ValueError) as exc:
        return SessionReport(
            text=redact(f"Raport GIELDA — nie odczytałem konta.\nBłąd: {exc}", secrets),
            exit_code=1,
            blocked_reasons=["api"],
        )
    lines = [
        f"Raport po sesji — {STRATEGY_NAME}",
        f"Data: {today.isoformat()} (czas Nowego Jorku).",
        "Ta faza niczego nie kupuje i niczego nie sprzedaje.",
        f"Kapitał: {snap.equity:.2f} USD. Gotówka: {snap.cash:.2f} USD.",
        f"Pozycje bota: {len(snap.recon.open_lots)}.",
    ]
    for lot in snap.recon.open_lots:
        stop = snap.recon.stops.get(lot.symbol)
        if stop is None:
            lines.append(f"{lot.symbol}: {lot.qty} szt., BRAK potwierdzonego stopu.")
        else:
            lines.append(f"{lot.symbol}: {lot.qty} szt., stop {stop.stop_price:.2f} na {stop.qty} szt.")
    if snap.problems:
        lines.append("Rozjazd: " + " | ".join(snap.problems))
    if snap.stale_bars:
        lines.append("Niepełne świece: " + ", ".join(snap.stale_bars))
    lines.append(_numeric_report(broker, settings, snap, secrets))
    return SessionReport(
        text=redact("\n".join(lines), secrets),
        exit_code=1 if snap.problems or snap.stale_bars else 0,
        blocked_reasons=list(snap.problems),
    )


def _numeric_report(broker, settings, snap, secrets: list[str]) -> str:
    """Dokleja raport policzony z liczb. Błąd raportu nie rusza stopów."""
    import os

    from gielda_bot.reports import render_session, write_report_files

    try:
        previous = snap.points[-2][1] if len(snap.points) >= 2 else None
        unrealized = 0.0
        positions = []
        for lot in snap.recon.open_lots:
            stop = snap.recon.stops.get(lot.symbol)
            positions.append(
                {
                    "symbol": lot.symbol,
                    "qty": lot.qty,
                    "entry": lot.entry,
                    "stop_ok": stop is not None and stop.qty >= lot.qty and stop.stop_price > 0,
                }
            )
            mark = lot.entry
            quote = snap.quotes.get(lot.symbol)
            if quote is not None and quote.mid == quote.mid:
                mark = quote.mid
            unrealized += (mark - lot.entry) * lot.qty
        peak = snap.flow_peak or snap.peak or snap.equity
        card = render_session(
            session=snap.today,
            equity=snap.equity,
            cash=snap.cash,
            previous_equity=previous,
            closed=[trade for trade in snap.recon.closed if trade.exit_time and True],
            unrealized=unrealized,
            peak=peak or snap.equity,
            open_positions=positions,
            skipped=list(snap.stale_bars),
            errors=list(snap.problems),
            rejects=0,
            slippage_note="Poślizg w teście to 0,03% na stronę. Na paperze widać go w cenie wykonania, nie w osobnym polu Alpaca.",
            reconcile="czysto" if not snap.problems else "rozjazd — nowe wejścia zablokowane",
        )
        folder = os.environ.get("GIELDA_REPORT_DIR")
        if folder:
            write_report_files(card, folder, f"sesja-{snap.today.isoformat()}")
        if getattr(settings, "database_url", None):
            from gielda_bot.store import Store

            store = Store(settings.database_url)
            store.migrate()
            store.save_report("session", snap.today.isoformat(), card.markdown, card.html)
        return card.markdown
    except Exception as exc:
        from gielda_bot.safety import redact

        return redact(f"Raport liczbowy się nie policzył: {exc.__class__.__name__}", secrets)


def _place_protective_stop(broker, lot, today, lines: list[str], secrets: list[str]) -> bool:
    from gielda_bot.journal import price_text

    if lot.stop0 <= 0 or lot.stop0 >= lot.entry:
        lines.append(f"{lot.symbol}: nie znam bezpiecznego stopu początkowego. Nic nie wysyłam.")
        return False
    payload = {
        "symbol": lot.symbol,
        "qty": str(lot.qty),
        "side": "sell",
        "type": "stop",
        "time_in_force": "gtc",
        "stop_price": price_text(lot.stop0),
        "client_order_id": make_stop_id(lot.symbol, today, "sup"),
    }
    try:
        validate_stop_sell(payload)
        broker.submit_order(payload)
    except (BrokerError, SafetyError, TypeError, ValueError) as exc:
        lines.append(redact(f"{lot.symbol}: nie udało się dołożyć stopu ({exc}).", secrets))
        return False
    lines.append(f"{lot.symbol}: dołożyłem brakujący stop {payload['stop_price']}.")
    return True
