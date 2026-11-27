"""Jedno uruchomienie: wczorajsze zamknięcie → zlecenia na dzisiejsze otwarcie.

Backtest liczy sygnał na zamknięciu dnia t i wchodzi po cenie open dnia t+1.
Cron 13:20 UTC wpada zawsze przed 9:30 w Nowym Jorku (latem ~10 minut, zimą ~70).
Alpaca nie pozwala doczepić stopu do zlecenia „na otwarcie” (opg), więc wejście jest
rynkowym OTO ze stopem i czasem gtc: złożone przy zamkniętym rynku czeka na otwarcie
i uzbraja stop w chwili wykonania.

Przesunięcie stopu na próg rentowności dzieje się na następnym uruchomieniu, bo bota
nie ma w trakcie sesji. Świeca, która i dotknęła +1R, i wróciła na próg, jest zamykana
na kolejnym otwarciu (w teście historycznym zamykała się tego samego dnia).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from gielda_bot.broker import BrokerError
from gielda_bot.flows import flow_adjusted_equity, flows_by_session
from gielda_bot.config import (
    PREOPEN_WINDOW,
    QUOTE_MAX_AGE,
    STRATEGY_NAME,
    UNIVERSE,
)
from gielda_bot.journal import (
    JOURNAL_HEADER,
    journal_line,
    price_text,
    reward_risk_ratio,
    weekly_summary,
)
from gielda_bot.market import Quote, completed_bars, frame_dates, history_points
from gielda_bot.orders import cancel_confirmed, describe_failure, submit_once
from gielda_bot.risk import SizeDecision
from gielda_bot.risk import (
    breakeven_decision,
    correlation_blocks,
    daily_loss_blocks,
    drawdown_killed,
    expectancy_shutoff,
    estimated_fill,
    clamp_to_stricter_caps,
    open_risk_usd,
    pending_risk_reserve,
    size_long,
    tighten_stop,
    time_exit_due,
    weekly_loss_blocks,
)
from gielda_bot.safety import (
    order_confirms_stop,
    redact,
    validate_entry_order,
    validate_exit_sell,
    validate_stop_sell,
)
from gielda_bot.settings import Settings
from gielda_bot.store import SessionBridge
from gielda_bot.state import (
    OpenLot,
    Reconstruction,
    foreign_open_orders,
    make_exit_id,
    make_stop_id,
    reconstruct,
    stable_entry_id,
)
from gielda_bot.schedule import describe_cron_1320, hours_from_calendar
from gielda_bot.strategy import compute_mr_rsi2
from gielda_bot.timeutil import et_date, parse_time


@dataclass
class SessionReport:
    text: str
    exit_code: int
    killed: bool = False
    blocked_reasons: list[str] = field(default_factory=list)
    run_id: str = ""


@dataclass
class _Snapshot:
    today: date
    now: datetime
    next_open: datetime
    window_ok: bool
    sessions: list[date]
    prev_session: date | None
    equity: float
    cash: float
    long_mv: float
    short_mv: float
    positions: list[dict]
    recon: Reconstruction
    points: list[tuple[date, float]]
    frames: dict[str, pd.DataFrame]
    quotes: dict[str, Quote]
    kill_flag: bool
    problems: list[str]
    stale_bars: list[str]
    stale_quotes: list[str]
    history_problem: str | None
    peak: float | None
    official_equity: float | None
    session_open: str
    session_close: str
    extra_blocks: list[str] = field(default_factory=list)
    synthetic_equity: float | None = None
    flow_peak: float | None = None
    external_flow: float = 0.0


@dataclass
class _Order:
    payload: dict
    kind: str
    reference: float | None = None
    risk_usd: float | None = None


@dataclass
class _Plan:
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    journal: list[str] = field(default_factory=list)
    cancels: list[str] = field(default_factory=list)
    replacements: list[tuple[str, str]] = field(default_factory=list)
    orders: list[_Order] = field(default_factory=list)
    create_kill_flag: bool = False
    killed: bool = False
    abnormal: bool = False
    block_entries: bool = False


def run_session(broker, settings: Settings, phase: str = "execute", run_id: str | None = None) -> SessionReport:
    secrets = settings.secrets
    run_id = run_id or uuid.uuid4().hex

    def finish(text: str, code: int, **kwargs) -> SessionReport:
        return SessionReport(text=text, exit_code=code, run_id=run_id, **kwargs)

    try:
        clock = broker.get_clock()
        now = parse_time(clock["timestamp"])
        today = et_date(now)
        calendar = broker.get_calendar(
            (today - timedelta(days=120)).isoformat(),
            (today + timedelta(days=10)).isoformat(),
        )
    except (BrokerError, KeyError, TypeError, ValueError) as exc:
        text = redact(
            "GIELDA papier — nie udało się odczytać zegara albo kalendarza.\n"
            f"Błąd: {exc}\nNowe wejścia wstrzymane. Żadne zlecenie nie wyszło.",
            secrets,
        )
        return finish(text, 1, blocked_reasons=["api"])

    sessions = sorted({date.fromisoformat(row["date"]) for row in calendar})
    hours = hours_from_calendar(calendar, today)
    session_open = hours.open_local.strftime("%H:%M") if hours else "09:30"
    session_close = hours.close_local.strftime("%H:%M") if hours else "16:00"
    if today not in sessions:
        text = (
            f"GIELDA papier — {STRATEGY_NAME}\n"
            f"Data: {today.isoformat()}.\n"
            "Dziś giełda w USA jest zamknięta (święto albo weekend). Bot nic nie robi.\n"
            "Istniejące stop-lossy na Alpaca zostają i dalej chronią pozycje."
        )
        return finish(redact(text, secrets), 0)

    next_open = parse_time(clock["next_open"])
    window_ok = (not bool(clock.get("is_open"))) and timedelta(0) < (next_open - now) <= PREOPEN_WINDOW
    bridge = SessionBridge.open(settings, phase, run_id=run_id)
    try:
        try:
            snap = _load(
                broker,
                settings,
                today,
                now,
                next_open,
                window_ok,
                sessions,
                session_open,
                session_close,
            )
        except BrokerError as exc:
            text = redact(
                f"GIELDA papier — {STRATEGY_NAME}\n"
                f"Data sesji: {today.isoformat()}.\n"
                f"Błąd API: {exc}\n"
                "Nowe wejścia wstrzymane. Żadne zlecenie nie wyszło.",
                secrets,
            )
            return finish(text, 1, blocked_reasons=["api"])

        _apply_flows(broker, snap, secrets)
        snap.extra_blocks.extend(bridge.problems)
        if bridge.locked:
            try:
                orders = broker.get_orders() or []
            except BrokerError as exc:
                snap.extra_blocks.append(redact(f"Nie uzgodniłem bazy z brokerem: {exc}", secrets))
            else:
                snap.extra_blocks.extend(bridge.reconcile(snap.recon.open_lots, orders))
            clean = not snap.problems and not snap.extra_blocks
            if clean:
                bridge.store.release_expired(snap.today.isoformat())
            snap.extra_blocks.extend(bridge.store.active_lock_reasons(snap.today.isoformat()))
        if phase == "prep":
            plan = _prep_plan(snap)
            text = _render(snap, settings, plan)
            report = finish(
                redact(text, secrets),
                1 if plan.abnormal else 0,
                blocked_reasons=list(plan.reasons),
            )
            bridge.finish(snap, plan, report.exit_code)
            return report
        plan = _build_plan(snap, settings)
        # Znacznik 10% zapisujemy nawet poza oknem. Zlecenia tylko w oknie przed otwarciem
        # i tylko w fazie execute, żeby raport i przygotowanie danych niczego nie wysłały.
        allow_orders = snap.window_ok and phase == "execute"
        exec_errors = _execute(broker, settings, plan, allow_orders=allow_orders, bridge=bridge, snap=snap)
        if exec_errors:
            plan.abnormal = True
            plan.reasons.extend(exec_errors)
        text = _render(snap, settings, plan)
        report = finish(
            redact(text, secrets),
            1 if plan.abnormal else 0,
            killed=plan.killed,
            blocked_reasons=list(plan.reasons),
        )
        _persist_locks(bridge, snap, plan)
        bridge.finish(snap, plan, report.exit_code)
        return report
    finally:
        bridge.close()


def _apply_flows(broker, snap: _Snapshot, secrets: list[str]) -> None:
    getter = getattr(broker, "get_activities", None)
    if getter is None:
        return
    try:
        activities = getter() or []
    except BrokerError as exc:
        snap.extra_blocks.append(
            redact(
                "Nie odczytałem wpłat i wypłat, więc nie ufam obsunięciu od szczytu. Nowe wejścia wstrzymane. "
                f"{exc}",
                secrets,
            )
        )
        return
    flows = flows_by_session(activities)
    synthetic, peak = flow_adjusted_equity(snap.points, flows)
    snap.synthetic_equity = synthetic
    snap.flow_peak = peak
    snap.external_flow = float(sum(flows.values()))


def _persist_locks(bridge, snap: _Snapshot, plan: _Plan) -> None:
    if bridge is None or not getattr(bridge, "locked", False) or bridge.store is None:
        return
    reasons = " ".join(plan.reasons)
    if "Dzienna strata" in reasons:
        future = [day for day in snap.sessions if day > snap.today]
        expires = (future[0] if future else snap.today + timedelta(days=1)).isoformat()
        bridge.store.set_lock("daily_loss", "Dzienna strata 2%.", manual=False, expires_on=expires)
    if "Tygodniowa strata" in reasons:
        monday = snap.today + timedelta(days=(7 - snap.today.weekday()))
        bridge.store.set_lock("weekly_loss", "Tygodniowa strata 5%.", manual=False, expires_on=monday.isoformat())
    if "Obsunięcie" in reasons or "GIELDA_KILL_SWITCH" in reasons:
        bridge.store.set_lock(
            "dd_kill",
            "Obsunięcie 10% albo wyłącznik na koncie. Zdjęcie tylko ręcznie.",
            manual=True,
        )
    if "nieznany" in reasons or "Rozjazd bazy" in reasons:
        bridge.store.set_lock("critical", "Awaria krytyczna. Zdjęcie tylko ręcznie.", manual=True)


def _load(
    broker,
    settings,
    today,
    now,
    next_open,
    window_ok,
    sessions,
    session_open="09:30",
    session_close="16:00",
) -> _Snapshot:
    account = broker.get_account()
    positions = broker.get_positions() or []
    orders = broker.get_orders() or []
    history = history_points(broker.get_portfolio_history() or {})
    watchlists = broker.list_watchlists() or []
    frames = broker.daily_bars(
        list(UNIVERSE),
        (today - timedelta(days=420)).isoformat(),
        today.isoformat(),
    )
    quotes = broker.latest_quotes(list(UNIVERSE))
    previous = [day for day in sessions if day < today]
    prev = previous[-1] if previous else None
    recon = reconstruct(orders)
    problems = _consistency(account, positions, recon, orders)
    stale_bars = _stale_bars(frames, today, prev)
    stale_quotes = [
        symbol
        for symbol in UNIVERSE
        if symbol not in quotes or not _quote_usable(quotes[symbol], now, prev)
    ]
    peak, official, official_date = _peak(history, today)
    history_problem = None
    if official is None or official_date is None:
        history_problem = "Brak historii kapitału — nie da się sprawdzić obsunięcia od szczytu."
    elif prev is not None and official_date != prev:
        history_problem = (
            f"Historia kapitału kończy się {official_date.isoformat()}, "
            f"a ostatnia sesja to {prev.isoformat()}."
        )
    from gielda_bot.config import KILL_WATCHLIST

    watchlist_on = any(item.get("name") == KILL_WATCHLIST for item in watchlists)
    return _Snapshot(
        today=today,
        now=now,
        next_open=next_open,
        window_ok=window_ok,
        sessions=sessions,
        prev_session=prev,
        equity=_f(account.get("equity")),
        cash=_f(account.get("cash")),
        long_mv=_f(account.get("long_market_value")),
        short_mv=_f(account.get("short_market_value")),
        positions=positions,
        recon=recon,
        points=history,
        frames=frames,
        quotes=quotes,
        kill_flag=watchlist_on,
        problems=problems,
        stale_bars=stale_bars,
        stale_quotes=stale_quotes,
        history_problem=history_problem,
        peak=peak,
        official_equity=official,
        session_open=session_open,
        session_close=session_close,
    )


def _prep_plan(snap: _Snapshot) -> _Plan:
    """Faza danych: świeżość świec i kwotowań. Zero zleceń."""
    plan = _Plan(block_entries=True)
    plan.notes.append("Faza danych: sprawdzam świece i kwotowania. Zlecenia nie wychodzą.")
    if snap.stale_bars:
        plan.abnormal = True
        plan.reasons.append(
            "Świece dzienne nie obejmują ostatniej sesji albo mają zerowy obrót ("
            + ", ".join(snap.stale_bars)
            + ")."
        )
    if snap.stale_quotes and snap.window_ok:
        plan.abnormal = True
        plan.reasons.append("Kwotowania są nieświeże (" + ", ".join(snap.stale_quotes) + ").")
    elif snap.stale_quotes:
        plan.notes.append(
            "Kwotowania są starsze niż poprzednia sesja (" + ", ".join(snap.stale_quotes) + "). Poza oknem i tak nic nie wysyłam."
        )
    if snap.history_problem:
        plan.abnormal = True
        plan.reasons.append(snap.history_problem)
    if snap.extra_blocks:
        plan.abnormal = True
        plan.reasons.extend(snap.extra_blocks)
    if snap.session_close < "16:00":
        plan.notes.append(f"Dziś sesja skrócona, zamknięcie o {snap.session_close} czasu Nowego Jorku.")
    return plan


def _build_plan(snap: _Snapshot, settings: Settings) -> _Plan:
    plan = _Plan()
    block_entries = False
    if snap.problems:
        block_entries = True
        plan.abnormal = True
        plan.reasons.extend(snap.problems)
    if snap.stale_bars:
        block_entries = True
        plan.abnormal = True
        plan.reasons.append(
            "Świece dzienne są niepełne albo mają zerowy obrót ("
            + ", ".join(snap.stale_bars)
            + "). Nowe wejścia wstrzymane."
        )
    if snap.stale_quotes:
        block_entries = True
        if snap.window_ok:
            plan.abnormal = True
            plan.reasons.append(
                "Kwotowania są nieświeże (" + ", ".join(snap.stale_quotes) + "). Nowe wejścia wstrzymane."
            )
        else:
            plan.notes.append(
                "Kwotowania są starsze niż poprzednia sesja ("
                + ", ".join(snap.stale_quotes)
                + "). Poza oknem i tak nic nie wysyłam."
            )
    if snap.history_problem:
        block_entries = True
        plan.abnormal = True
        plan.reasons.append(snap.history_problem)
    if snap.equity <= 0:
        block_entries = True
        plan.abnormal = True
        plan.reasons.append("Kapitał konta jest nieczytelny albo wynosi zero.")
    if snap.extra_blocks:
        block_entries = True
        plan.abnormal = True
        plan.reasons.extend(snap.extra_blocks)

    dd_equity = snap.synthetic_equity if snap.synthetic_equity is not None else snap.official_equity
    dd_peak = snap.flow_peak if snap.flow_peak is not None else snap.peak
    dd_hit = (
        snap.history_problem is None
        and dd_peak is not None
        and dd_equity is not None
        and drawdown_killed(dd_equity, dd_peak)
    )
    # KILL_SWITCH w środowisku tylko wstrzymuje nowe wejścia (pozycje zostają pod stopem).
    # Znacznik na koncie i próg 10% zamykają pozycje, bo tak działa wyłącznik z zasad.
    force_exit: str | None = None
    if settings.kill_switch:
        block_entries = True
        plan.reasons.append("KILL_SWITCH=1 — nowe wejścia wyłączone ręcznie.")
    if snap.kill_flag:
        block_entries = True
        force_exit = "dd_kill"
        plan.reasons.append("Wyłącznik GIELDA_KILL_SWITCH jest włączony — bot nie otwiera nowych pozycji.")
    if dd_hit:
        block_entries = True
        force_exit = "dd_kill"
        plan.create_kill_flag = not snap.kill_flag
        plan.abnormal = True
        plan.reasons.append(
            "Obsunięcie od szczytu osiągnęło 10%. Nowe wejścia wyłączone na stałe. Zgłoś to Michałowi."
        )
    if settings.flatten:
        block_entries = True
        force_exit = force_exit or "flatten"
        plan.reasons.append("FLATTEN=1 — zamykam pozycje tej strategii i nie otwieram nowych.")
    plan.killed = force_exit == "dd_kill" or settings.kill_switch or snap.kill_flag
    if expectancy_shutoff([trade.result_r for trade in snap.recon.closed]):
        block_entries = True
        mean_r = sum(trade.result_r for trade in snap.recon.closed) / len(snap.recon.closed)
        plan.reasons.append(
            f"Po {len(snap.recon.closed)} transakcjach expectancy wynosi {mean_r:+.3f} R. "
            "Zasady: po 50 transakcjach ze średnią ≤ 0 strategia jest wyłączona."
        )
    if snap.history_problem is None and daily_loss_blocks(snap.points, snap.today):
        block_entries = True
        plan.reasons.append("Dzienna strata osiągnęła 2% — dziś bez nowych wejść.")
    if snap.history_problem is None and weekly_loss_blocks(snap.points, snap.today):
        block_entries = True
        plan.reasons.append("Tygodniowa strata osiągnęła 5% — do końca tygodnia bez nowych wejść.")

    plan.block_entries = block_entries
    # Anulowanie wiszącego kupna tylko przy limicie straty, wyłączniku albo rozjeździe.
    # Samo nieświeże kwotowanie kupna nie zdejmuje: za chwilę kwotowanie może wrócić.
    breach = any(
        phrase in reason
        for reason in plan.reasons
        for phrase in ("strata", "Obsunięcie", "KILL_SWITCH", "GIELDA_KILL_SWITCH", "FLATTEN", "Rozjazd", "blokad")
    )
    if breach and not snap.problems:
        for order_id in snap.recon.pending_entry_order_ids:
            if order_id not in plan.cancels:
                plan.cancels.append(order_id)
                plan.notes.append("Anuluję niezrealizowane wejście, bo nowe wejścia są wstrzymane.")
    # Przy rozjeździe stanu nie ruszamy zleceń: łatwo zdjąć jedyny stop albo sprzedać cudzą pozycję.
    manageable = not snap.problems and snap.prev_session is not None
    enriched = _enriched(snap)
    _journal_closed(plan, snap)
    if not snap.window_ok:
        # Poza oknem nie ma czego wysłać. To nie jest awaria: ręczny start w nocy
        # albo powtórka crona nie mogą kończyć się kodem 1. Prawdziwe problemy
        # (rozjazd, brak świecy, błąd API) zostają przy abnormal=True.
        plan.notes.append("Poza oknem przed otwarciem — żadne zlecenie nie wyszło.")
        for lot in snap.recon.open_lots:
            _journal_open(plan, snap, lot, enriched)
        return plan
    if manageable:
        _manage_open(plan, snap, enriched, force_exit=force_exit)
    if not block_entries and manageable and not snap.stale_bars and not snap.stale_quotes:
        _plan_entries(plan, snap, enriched)
    elif block_entries:
        plan.notes.append("Nowe wejścia: wstrzymane.")
    return plan


def _manage_open(plan: _Plan, snap: _Snapshot, enriched: dict, force_exit: str | None) -> None:
    assert snap.prev_session is not None
    for lot in snap.recon.open_lots:
        if lot.symbol in snap.recon.pending_exit_symbols:
            plan.notes.append(f"{lot.symbol}: wyjście jest już zlecone, nie dubluję.")
            _journal_open(plan, snap, lot, enriched)
            continue
        quote = _fresh(snap, lot.symbol)
        reason = _exit_reason(snap, lot, enriched, force_exit=force_exit)
        if reason is not None:
            if quote is None:
                plan.notes.append(f"{lot.symbol}: mam powód wyjścia ({reason}), ale kwotowanie jest nieświeże — stop zostaje.")
                _journal_open(plan, snap, lot, enriched)
                continue
            _queue_exit(plan, snap, lot, reason, quote.mid, enriched)
            continue
        if snap.stale_bars:
            _journal_open(plan, snap, lot, enriched)
            continue
        decision = _be(lot, enriched, snap.prev_session)
        working = snap.recon.stops.get(lot.symbol)
        if decision.action == "exit" and decision.stop is not None:
            if quote is None:
                plan.notes.append(f"{lot.symbol}: świeca wróciła na próg rentowności, ale brak świeżego kwotowania.")
            else:
                _queue_exit(plan, snap, lot, "stop_be", quote.mid, enriched)
            continue
        target = None
        if decision.action == "move" and decision.stop is not None:
            target = float(price_text(decision.stop))
        elif working is None:
            target = float(price_text(lot.stop0))
        if target is None:
            _journal_open(plan, snap, lot, enriched)
            continue
        if quote is None:
            plan.notes.append(f"{lot.symbol}: nie ruszam stopu bez świeżego kwotowania.")
            _journal_open(plan, snap, lot, enriched)
            continue
        if target >= quote.mid:
            # Cena jest już za stopem — na otwarciu i tak wypadniemy. Bez tego Alpaca odrzuci stop.
            _queue_exit(plan, snap, lot, "stop", quote.mid, enriched)
            continue
        current = working.stop_price if working else None
        tightened = tighten_stop(current, target)
        if working and tightened is not None:
            plan.replacements.append((working.order_id, price_text(tightened)))
            plan.notes.append(f"{lot.symbol}: przesuwam stop na {price_text(tightened)} (tylko w stronę mniejszej straty).")
        elif working is None and (current is None or tightened is not None):
            payload = {
                "symbol": lot.symbol,
                "qty": str(lot.qty),
                "side": "sell",
                "type": "stop",
                "time_in_force": "gtc",
                "stop_price": price_text(target if current is None else tightened),
                "client_order_id": make_stop_id(lot.symbol, snap.today, "prot"),
            }
            validate_stop_sell(payload)
            plan.orders.append(_Order(payload=payload, kind="stop"))
            plan.notes.append(f"{lot.symbol}: pozycja nie miała stopu — dokładam stop {payload['stop_price']}.")
        _journal_open(plan, snap, lot, enriched)


def _plan_entries(plan: _Plan, snap: _Snapshot, enriched: dict) -> None:
    held = [lot.symbol for lot in snap.recon.open_lots]
    returns = _returns(enriched)
    virtual_count = len(snap.recon.open_lots)
    virtual_risk = 0.0
    virtual_gross = 0.0
    for lot in snap.recon.open_lots:
        mark = _mark(snap, lot.symbol, enriched)
        virtual_gross += lot.qty * mark
        stop_now = snap.recon.stops[lot.symbol].stop_price if lot.symbol in snap.recon.stops else lot.stop0
        virtual_risk += open_risk_usd(lot.entry, stop_now, lot.qty)
    virtual_risk += pending_risk_reserve(len(snap.recon.pending_entry_symbols), snap.equity)
    reduced = snap.recon.reduced_left
    candidates = _candidates(enriched)
    if not candidates:
        plan.notes.append("Brak sygnałów RSI(2) na dzisiejsze otwarcie.")
        return
    for cand in candidates:
        if cand["symbol"] in held or cand["symbol"] in snap.recon.pending_entry_symbols:
            plan.notes.append(f"{cand['symbol']}: już mamy pozycję albo zlecenie — bez dokładania.")
            continue
        quote = _fresh(snap, cand["symbol"])
        if quote is None:
            plan.notes.append(f"{cand['symbol']}: sygnał jest, ale kwotowanie nieświeże.")
            continue
        stop_px = float(price_text(cand["stop"]))
        if quote.mid <= stop_px:
            plan.notes.append(f"{cand['symbol']}: cena jest już za stopem (luka) — pomijam.")
            continue
        if correlation_blocks(cand["symbol"], held, returns):
            plan.notes.append(f"{cand['symbol']}: za dużo skorelowanych pozycji (próg 0,7) — pomijam.")
            continue
        decision = size_long(
            equity=snap.equity,
            price=quote.mid,
            stop=stop_px,
            reduced_left=reduced,
            open_count=virtual_count,
            open_risk_usd=virtual_risk,
            gross_notional=virtual_gross,
        )
        if decision.blocked or decision.qty < 1:
            plan.notes.append(f"{cand['symbol']}: odrzucone przez limit ({decision.blocked}).")
            continue
        qty = clamp_to_stricter_caps(
            decision.qty,
            decision.dist,
            decision.est_fill,
            snap.equity,
            virtual_risk,
            virtual_gross,
        )
        if qty < 1:
            plan.notes.append(
                f"{cand['symbol']}: odrzucone przez ostrzejszy limit (1% ryzyka łącznie albo brak dźwigni)."
            )
            continue
        if qty < decision.qty:
            decision = SizeDecision(
                qty=qty,
                risk_usd=decision.dist * qty,
                risk_frac=decision.risk_frac,
                est_fill=decision.est_fill,
                dist=decision.dist,
            )
        payload = {
            "symbol": cand["symbol"],
            "qty": str(decision.qty),
            "side": "buy",
            "type": "market",
            "time_in_force": "gtc",
            "order_class": "oto",
            "stop_loss": {"stop_price": price_text(stop_px)},
            "client_order_id": stable_entry_id(cand["symbol"], snap.today),
        }
        validate_entry_order(payload, quote.mid)
        plan.orders.append(_Order(payload=payload, kind="entry", reference=quote.mid, risk_usd=decision.risk_usd))
        plan.journal.append(
            journal_line(
                snap.today,
                cand["symbol"],
                "long",
                "entry",
                decision.est_fill,
                stop_px,
                cand["sma_exit"],
                reward_risk_ratio(decision.est_fill, stop_px, cand["sma_exit"]),
                decision.qty,
                decision.risk_usd,
                decision.risk_usd / snap.equity * 100,
                None,
            )
        )
        plan.notes.append(
            f"{cand['symbol']}: wejście long, {decision.qty} szt., stop {price_text(stop_px)}, "
            f"ryzyko {decision.risk_usd:.2f} USD."
        )
        held.append(cand["symbol"])
        virtual_count += 1
        virtual_risk += decision.risk_usd
        virtual_gross += decision.qty * estimated_fill(quote.mid)
        if reduced > 0:
            reduced -= 1


def _remember_intent(bridge, planned: _Order, snap: _Snapshot) -> None:
    """Zapisz numer zlecenia, zanim poleci na giełdę. Drugi start trafi w ten sam wiersz."""
    if bridge is None or not getattr(bridge, "locked", False) or bridge.store is None:
        return
    payload = planned.payload
    client_order_id = str(payload.get("client_order_id") or "")
    if not client_order_id:
        return
    stop = None
    if payload.get("stop_loss"):
        stop = float(payload["stop_loss"]["stop_price"])
    elif payload.get("stop_price"):
        stop = float(payload["stop_price"])
    bridge.store.record_intent(
        run_uid=bridge.run_uid,
        client_order_id=client_order_id,
        symbol=str(payload.get("symbol") or ""),
        session_date=snap.today.isoformat(),
        kind=planned.kind,
        side=str(payload.get("side") or ""),
        qty=int(payload.get("qty") or 0),
        stop_price=stop,
        initial_risk_usd=planned.risk_usd,
        status="pending",
    )
    bridge.store.mark_intent(client_order_id, "sent")


def _execute(broker, settings: Settings, plan: _Plan, allow_orders: bool = True, bridge=None, snap=None) -> list[str]:
    errors: list[str] = []
    if plan.create_kill_flag:
        if settings.dry_run:
            plan.notes.append("DRY-RUN: utworzyłbym listę GIELDA_KILL_SWITCH i nie zdejmę jej sam.")
        else:
            try:
                broker.create_kill_switch()
                plan.notes.append("Zapisano wyłącznik GIELDA_KILL_SWITCH na koncie paper.")
            except BrokerError as exc:
                errors.append(f"Nie udało się zapisać wyłącznika: {exc}")
    if not allow_orders:
        return errors
    for order_id in plan.cancels:
        if settings.dry_run:
            plan.notes.append(f"DRY-RUN: anulowałbym zlecenie {order_id}.")
            continue
        try:
            confirmed = cancel_confirmed(broker, order_id)
        except BrokerError as exc:
            errors.append(f"Nie anulowałem zlecenia ochronnego: {exc}")
            return errors
        if not confirmed:
            errors.append(
                "Nie potwierdziłem zdjęcia stopu. Nie sprzedaję, żeby późniejszy stop nie otworzył krótkiej pozycji."
            )
            return errors
    for order_id, stop_price in plan.replacements:
        if settings.dry_run:
            plan.notes.append(f"DRY-RUN: przesunąłbym stop {order_id} na {stop_price}.")
            continue
        try:
            broker.replace_stop(order_id, stop_price)
        except BrokerError as exc:
            errors.append(f"Nie przesunąłem stopu: {exc}")
            plan.block_entries = True
    entries_blocked = plan.block_entries or bool(errors)
    for planned in plan.orders:
        if settings.dry_run:
            plan.notes.append("DRY-RUN: " + _describe(planned.payload))
            continue
        if planned.kind == "entry" and entries_blocked:
            plan.notes.append(f"{planned.payload['symbol']}: wejście cofnięte po wcześniejszym błędzie.")
            continue
        if snap is not None:
            _remember_intent(bridge, planned, snap)
        response, state = submit_once(broker, planned.payload)
        if state != "accepted":
            message = describe_failure(str(planned.payload.get("symbol") or ""), state, settings.secrets)
            errors.append(message)
            entries_blocked = True
            symbol = str(planned.payload.get("symbol") or "")
            if state == "unknown":
                plan.reasons.append(f"{symbol}: stan zlecenia nieznany, symbol zablokowany.")
            if bridge is not None and getattr(bridge, "locked", False) and planned.payload.get("client_order_id"):
                bridge.store.mark_intent(str(planned.payload["client_order_id"]), "unknown" if state == "unknown" else "rejected")
            if planned.kind != "entry":
                return errors
            continue
        if bridge is not None and getattr(bridge, "locked", False) and response is not None:
            bridge.store.mark_intent(
                str(planned.payload.get("client_order_id") or ""),
                "accepted",
                str(response.get("id") or ""),
            )
        if planned.kind == "entry" and not order_confirms_stop(response):
            order_id = response.get("id")
            if order_id:
                try:
                    broker.cancel_order(str(order_id))
                except BrokerError as exc:
                    errors.append(f"Wejście bez stopu i nie udało się go anulować: {exc}")
                    return errors
            errors.append(f"{planned.payload.get('symbol')}: giełda przyjęła kupno bez stopu — anulowane.")
            entries_blocked = True
    return errors


def _render(snap: _Snapshot, settings: Settings, plan: _Plan) -> str:
    mode = (
        "Tryb: DRY-RUN (żadne zlecenie nie idzie na giełdę)."
        if settings.dry_run
        else "Tryb: PAPER (zlecenia idą wyłącznie na konto demo Alpaca)."
    )
    minutes = int((snap.next_open - snap.now).total_seconds() // 60)
    peak = snap.peak if snap.peak is not None else snap.equity
    official = snap.official_equity if snap.official_equity is not None else snap.equity
    dd = (peak - official) / peak * 100 if peak else 0.0
    lines = [
        f"GIELDA papier — {STRATEGY_NAME}",
        f"Data sesji: {snap.today.isoformat()} (czas Nowego Jorku)",
        mode,
        f"Otwarcie za {minutes} min. Okno przed otwarciem: {'tak' if snap.window_ok else 'nie'}.",
        f"Sesja {snap.session_open}–{snap.session_close} czasu Nowego Jorku"
        + (" (dzień skrócony)." if snap.session_close < "16:00" else "."),
        describe_cron_1320(snap.now),
        f"Kapitał teraz: {snap.equity:.2f} USD | ostatnie zamknięcie: {official:.2f} | szczyt: {peak:.2f} | obsunięcie: {dd:.2f}%",
        (
            "Stan: baza danych. Broker jest źródłem prawdy, a lista GIELDA_KILL_SWITCH na Alpaca zostaje."
            if getattr(settings, "database_url", None)
            else "Stan: tryb bez bazy (broker-only). Pozycje i wyłącznik czytam z Alpaca. "
            "Nowe wejścia działają, ale nie ma trwałej historii ani blokady dwóch cronów."
        ),
        f"Pozycje bota: {len(snap.recon.open_lots)} | seria strat: {snap.recon.loss_streak} | "
        f"obniżone ryzyko jeszcze przez: {snap.recon.reduced_left} wejść",
        "Nowe wejścia: wstrzymane." if plan.block_entries else "Nowe wejścia: dozwolone.",
    ]
    if plan.reasons:
        lines.append("--- Uwagi ---")
        lines.extend(f"- {reason}" for reason in plan.reasons)
    if plan.notes:
        lines.append("--- Czynności ---")
        lines.extend(f"- {note}" for note in plan.notes)
    lines.append("=== DZIENNIK ===")
    lines.append(JOURNAL_HEADER)
    lines.extend(plan.journal or ["(brak wierszy w tym uruchomieniu)"])
    week = None
    if snap.prev_session is not None:
        iso = snap.prev_session.isocalendar()
        week = (iso[0], iso[1])
    lines.append("=== TYDZIEŃ ===")
    lines.append(weekly_summary(snap.recon.closed, snap.points, week))
    lines.append(
        "Przypomnienie: to konto PAPER. Bot nie przelewa pieniędzy i nie zmienia ustawień konta. "
        "Wyłączenie: KILL_SWITCH=1 albo wstrzymanie crona na Renderze (szczegóły w README). "
        "Stop na giełdzie nie gwarantuje ceny. Przy luce sprzedaż może być gorsza niż poziom stopu."
    )
    return "\n".join(lines)


def _consistency(account: dict, positions: list[dict], recon: Reconstruction, orders: list[dict]) -> list[str]:
    from gielda_bot.config import EQUITY_MISMATCH_ABS, EQUITY_MISMATCH_TOLERANCE

    problems = list(recon.problems)
    equity = _f(account.get("equity"))
    cash = _f(account.get("cash"))
    long_mv = _f(account.get("long_market_value"))
    short_mv = _f(account.get("short_market_value"))
    if equity > 0 and abs((cash + long_mv - short_mv) - equity) > max(EQUITY_MISMATCH_ABS, EQUITY_MISMATCH_TOLERANCE * equity):
        problems.append(
            f"Rozjazd salda: equity={equity:.2f}, gotówka+pozycje={cash + long_mv - short_mv:.2f}."
        )
    if short_mv > 0.01:
        problems.append("Na koncie jest krótka pozycja. Ta strategia nie sprzedaje krótko.")
    api_qty: dict[str, int] = {}
    for position in positions:
        symbol = position.get("symbol") or ""
        whole = _whole(position.get("qty"))
        if whole is None:
            problems.append(f"Pozycja {symbol} ma ułamkową ilość — bot liczy tylko całe akcje.")
            continue
        if whole:
            api_qty[symbol] = whole
    expected: dict[str, int] = {}
    for lot in recon.open_lots:
        expected[lot.symbol] = expected.get(lot.symbol, 0) + lot.qty
    for symbol, qty in sorted(expected.items()):
        if api_qty.get(symbol, 0) != qty:
            problems.append(f"Pozycja {symbol}: API={api_qty.get(symbol, 0)} szt., zlecenia bota={qty} szt.")
    for symbol, qty in sorted(api_qty.items()):
        if expected.get(symbol, 0) != qty and symbol not in expected:
            problems.append(f"Pozycja {symbol} ({qty} szt.) nie pochodzi ze zleceń tego bota.")
    foreign = foreign_open_orders(orders, recon)
    if foreign:
        problems.append("Na koncie jest obce otwarte zlecenie: " + "; ".join(foreign) + ".")
    return problems


def _volume_missing_or_zero(frame: pd.DataFrame) -> bool:
    """Świeca bez obrotu nie jest zamknięciem, na którym wolno liczyć sygnał.

    Brak kolumny Volume zostawiamy w spokoju: stare ramki testowe i ręcznie
    złożone serie jej nie mają. Świece z Alpaca zawsze ją dostają (pole ``v``).
    Zero albo puste ``v`` blokuje ten symbol.
    """
    if "Volume" not in frame.columns:
        return False
    volume = frame["Volume"].iloc[-1]
    if volume != volume:
        return True
    return float(volume) <= 0


def _stale_bars(frames: dict, today: date, prev: date | None) -> list[str]:
    if prev is None:
        return list(UNIVERSE)
    stale = []
    for symbol in UNIVERSE:
        frame = frames.get(symbol)
        if frame is None or len(frame) == 0:
            stale.append(symbol)
            continue
        done = completed_bars(frame, today)
        if done.empty or frame_dates(done)[-1] != prev or _volume_missing_or_zero(done):
            stale.append(symbol)
    return stale


def _enriched(snap: _Snapshot) -> dict[str, pd.DataFrame]:
    ready = {}
    if snap.prev_session is None:
        return ready
    for symbol, frame in snap.frames.items():
        if frame is None or len(frame) == 0:
            continue
        done = completed_bars(frame, snap.today)
        if done.empty:
            continue
        ready[symbol] = compute_mr_rsi2(done)
    return ready


def _candidates(enriched: dict[str, pd.DataFrame]) -> list[dict]:
    found = []
    for symbol in UNIVERSE:
        frame = enriched.get(symbol)
        if frame is None or frame.empty:
            continue
        row = frame.iloc[-1]
        stop = float(row["stop"])
        if int(row["sig"]) == 1 and stop == stop:
            found.append(
                {
                    "symbol": symbol,
                    "stop": stop,
                    "score": float(row["score"]) if row["score"] == row["score"] else -1e9,
                    "sma_exit": float(row["sma_exit"]) if row["sma_exit"] == row["sma_exit"] else None,
                }
            )
    found.sort(key=lambda item: (-item["score"], item["symbol"]))
    return found


def _exit_reason(snap: _Snapshot, lot: OpenLot, enriched: dict, force_exit: str | None) -> str | None:
    if force_exit:
        return force_exit
    if snap.prev_session is None:
        return None
    if time_exit_due(lot.entry_date, snap.today, snap.sessions):
        return "time"
    if snap.stale_bars:
        return None
    frame = enriched.get(lot.symbol)
    if frame is not None and not frame.empty and lot.entry_date <= snap.prev_session:
        if bool(frame.iloc[-1]["exit_long"]):
            return "signal_exit"
    return None


def _be(lot: OpenLot, enriched: dict, prev: date):
    frame = enriched.get(lot.symbol)
    if frame is None or frame.empty:
        return breakeven_decision([], [], lot.entry, lot.stop0)
    highs, lows = [], []
    for day, high, low in zip(frame_dates(frame), frame["High"], frame["Low"]):
        if lot.entry_date <= day <= prev:
            highs.append(float(high))
            lows.append(float(low))
    return breakeven_decision(highs, lows, lot.entry, lot.stop0)


def _queue_exit(plan: _Plan, snap: _Snapshot, lot: OpenLot, reason: str, price: float, enriched: dict) -> None:
    working = snap.recon.stops.get(lot.symbol)
    if working and working.order_id not in plan.cancels:
        plan.cancels.append(working.order_id)
    payload = {
        "symbol": lot.symbol,
        "qty": str(lot.qty),
        "side": "sell",
        "type": "market",
        "time_in_force": "gtc",
        "client_order_id": make_exit_id(lot.symbol, snap.today, reason),
    }
    validate_exit_sell(payload)
    plan.orders.append(_Order(payload=payload, kind="exit"))
    sma = None
    frame = enriched.get(lot.symbol)
    if frame is not None and not frame.empty and frame.iloc[-1]["sma_exit"] == frame.iloc[-1]["sma_exit"]:
        sma = float(frame.iloc[-1]["sma_exit"])
    plan.journal.append(
        journal_line(
            snap.today,
            lot.symbol,
            "long",
            reason,
            lot.entry,
            working.stop_price if working else lot.stop0,
            sma,
            reward_risk_ratio(lot.entry, lot.stop0, sma),
            lot.qty,
            lot.risk_usd,
            (lot.risk_usd / snap.equity * 100) if snap.equity else None,
            None,
        )
    )
    plan.notes.append(f"{lot.symbol}: wyjście na otwarciu, powód {reason}, {lot.qty} szt.")


def _journal_open(plan: _Plan, snap: _Snapshot, lot: OpenLot, enriched: dict) -> None:
    mark = _mark(snap, lot.symbol, enriched)
    result_r = None
    if lot.risk_usd > 0:
        result_r = (mark - lot.entry) * lot.qty / lot.risk_usd
    sma = None
    frame = enriched.get(lot.symbol)
    if frame is not None and not frame.empty and frame.iloc[-1]["sma_exit"] == frame.iloc[-1]["sma_exit"]:
        sma = float(frame.iloc[-1]["sma_exit"])
    stop = snap.recon.stops[lot.symbol].stop_price if lot.symbol in snap.recon.stops else lot.stop0
    plan.journal.append(
        journal_line(
            snap.today,
            lot.symbol,
            "long",
            "open",
            lot.entry,
            stop,
            sma,
            reward_risk_ratio(lot.entry, lot.stop0, sma),
            lot.qty,
            lot.risk_usd,
            (lot.risk_usd / snap.equity * 100) if snap.equity else None,
            result_r,
        )
    )


def _journal_closed(plan: _Plan, snap: _Snapshot) -> None:
    if snap.prev_session is None:
        return
    for trade in snap.recon.closed:
        if et_date(trade.exit_time) != snap.prev_session:
            continue
        plan.journal.append(
            journal_line(
                et_date(trade.exit_time),
                trade.symbol,
                trade.direction,
                trade.reason,
                trade.entry,
                trade.stop0,
                None,
                None,
                trade.qty,
                trade.risk_usd,
                (trade.risk_usd / snap.equity * 100) if snap.equity else None,
                trade.result_r,
            )
        )


def _returns(enriched: dict[str, pd.DataFrame]) -> pd.DataFrame:
    columns = {}
    for symbol, frame in enriched.items():
        columns[symbol] = frame["Close"].pct_change()
    if not columns:
        return pd.DataFrame()
    return pd.DataFrame(columns).dropna(how="all")


def _quote_usable(quote: Quote, now: datetime, previous_session: date | None) -> bool:
    """Przed otwarciem: kwotowanie z poprzedniej sesji albo nowsze. W sesji: 45 minut."""
    if previous_session is not None and quote.usable_before_open(now, previous_session):
        return True
    return quote.fresh(now, QUOTE_MAX_AGE)


def _fresh(snap: _Snapshot, symbol: str) -> Quote | None:
    quote = snap.quotes.get(symbol)
    if quote is None or not _quote_usable(quote, snap.now, snap.prev_session):
        return None
    return quote


def _mark(snap: _Snapshot, symbol: str, enriched: dict) -> float:
    quote = _fresh(snap, symbol)
    if quote is not None:
        return quote.mid
    frame = enriched.get(symbol)
    if frame is not None and not frame.empty:
        return float(frame["Close"].iloc[-1])
    return 0.0


def _peak(points: list[tuple[date, float]], today: date) -> tuple[float | None, float | None, date | None]:
    done = [(day, equity) for day, equity in points if day < today and equity > 0]
    if not done:
        return None, None, None
    return max(equity for _, equity in done), done[-1][1], done[-1][0]


def _describe(payload: dict) -> str:
    stop = ""
    if payload.get("stop_loss"):
        stop = f" stop {payload['stop_loss']['stop_price']}"
    elif payload.get("stop_price"):
        stop = f" stop {payload['stop_price']}"
    return f"{payload.get('side')} {payload.get('qty')} {payload.get('symbol')} ({payload.get('type')}{stop})"


def _f(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _whole(value) -> int | None:
    number = _f(value) if value not in (None, "") else float("nan")
    if number != number:
        return None
    rounded = int(round(number))
    if abs(number - rounded) > 1e-6:
        return None
    return rounded
