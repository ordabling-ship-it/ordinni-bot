"""Stan bota odtwarzany ze zleceń Alpaca (client_order_id), nie z dysku Rendera.

Wejście:  g2aE-SYMBOL-RRRRMMDD-STOPWCENTACH-RYZYKOWCENTACH
Wyjście:  g2aX-SYMBOL-RRRRMMDD-POWOD
Stop:     g2aS-SYMBOL-RRRRMMDD-POWOD   (gdy trzeba dobić brakujący stop)

Dziecko OTO (stop Alpaca) nie ma naszego id — czytamy je z pola legs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from gielda_bot.config import LOSS_STREAK_TRADES, LOSS_STREAK_TRIGGER
from gielda_bot.timeutil import et_date, parse_time

OPEN_ORDER_STATUSES = {
    "new",
    "accepted",
    "pending_new",
    "accepted_for_bidding",
    "held",
    "pending_replace",
    "pending_cancel",
    "partially_filled",
    "stopped",
}

ENTRY_PREFIX = "g2aE-"
EXIT_PREFIX = "g2aX-"
STOP_PREFIX = "g2aS-"


@dataclass
class OpenLot:
    symbol: str
    qty: int
    entry: float
    stop0: float
    risk_usd: float
    entry_date: date
    entry_time: datetime
    order_id: str


@dataclass
class ClosedTrade:
    symbol: str
    direction: str
    entry_time: datetime
    exit_time: datetime
    entry: float
    exit: float
    stop0: float
    qty: int
    risk_usd: float
    pnl: float
    result_r: float
    reason: str


@dataclass
class WorkingStop:
    order_id: str
    symbol: str
    stop_price: float
    qty: int


@dataclass
class Reconstruction:
    open_lots: list[OpenLot] = field(default_factory=list)
    closed: list[ClosedTrade] = field(default_factory=list)
    pending_entry_symbols: set[str] = field(default_factory=set)
    pending_entry_order_ids: list[str] = field(default_factory=list)
    pending_exit_symbols: set[str] = field(default_factory=set)
    stops: dict[str, WorkingStop] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    loss_streak: int = 0
    reduced_left: int = 0
    our_order_ids: set[str] = field(default_factory=set)
    leg_ids: set[str] = field(default_factory=set)


def stable_entry_id(symbol: str, session: date) -> str:
    """Numer wejścia, który dwa równoległe crony wyliczą tak samo.

    Sam symbol, dzień sesji i strategia. Bez ceny stopu i bez ryzyka w centach,
    bo te liczby potrafią się różnić o grosz między startami i wtedy Alpaca
    przyjmuje dwa zlecenia.
    """
    cid = f"{ENTRY_PREFIX}{symbol}-{session.strftime('%Y%m%d')}"
    if len(cid) > 128:
        raise ValueError("client_order_id jest za długi")
    return cid


def make_entry_id(symbol: str, session: date, stop: float, risk_usd: float) -> str:
    """Stary numer, z ceną stopu i ryzykiem. Zostaje tylko do odczytu historii.

    Nowe zlecenia używają stable_entry_id. Tego formatu nie wysyłamy drugi raz.
    """
    cid = (
        f"{ENTRY_PREFIX}{symbol}-{session.strftime('%Y%m%d')}-"
        f"{int(round(stop * 100))}-{int(round(risk_usd * 100))}"
    )
    if len(cid) > 128:
        raise ValueError("client_order_id jest za długi")
    return cid


def make_exit_id(symbol: str, session: date, reason: str) -> str:
    short = {
        "signal_exit": "sig",
        "time": "time",
        "stop_be": "be",
        "dd_kill": "kill",
        "flatten": "flat",
    }.get(reason, reason[:6])
    return f"{EXIT_PREFIX}{symbol}-{session.strftime('%Y%m%d')}-{short}"


def make_stop_id(symbol: str, session: date, reason: str) -> str:
    return f"{STOP_PREFIX}{symbol}-{session.strftime('%Y%m%d')}-{reason[:6]}"


def parse_entry_id(client_order_id: str) -> tuple[str, date, float | None, float | None] | None:
    """Nowy numer ma 3 części. Stary (5 części) nadal da się przeczytać."""
    if not client_order_id or not client_order_id.startswith(ENTRY_PREFIX):
        return None
    parts = client_order_id.split("-")
    if len(parts) == 3:
        _, symbol, day = parts
        try:
            session = datetime.strptime(day, "%Y%m%d").date()
        except ValueError:
            return None
        if not symbol.isalpha():
            return None
        return symbol, session, None, None
    if len(parts) != 5:
        return None
    _, symbol, day, stop_cents, risk_cents = parts
    try:
        session = datetime.strptime(day, "%Y%m%d").date()
        stop = int(stop_cents) / 100.0
        risk = int(risk_cents) / 100.0
    except ValueError:
        return None
    if stop <= 0 or risk < 0 or not symbol.isalpha():
        return None
    return symbol, session, stop, risk


def parse_exit_reason(client_order_id: str) -> str | None:
    if not client_order_id or not client_order_id.startswith(EXIT_PREFIX):
        return None
    parts = client_order_id.split("-")
    if len(parts) != 4:
        return None
    code = parts[3]
    return {
        "sig": "signal_exit",
        "time": "time",
        "be": "stop_be",
        "kill": "dd_kill",
        "flat": "flatten",
    }.get(code, code)


def replay_risk_state(
    entry_times: list[datetime],
    closes: list[tuple[datetime, float]],
) -> tuple[int, int]:
    """Odtwarza licznik strat i obniżone ryzyko tak, jak pętla w engine.py.

    Wejście zmniejsza reduced_left. Zamknięcie ze stratą podbija serię;
    trzecia strata ustawia 5 kolejnych wejść na pół ryzyka i zeruje serię.
    Zysk zeruje serię, ale nie przerywa już rozpoczętej obniżki.
    """
    events: list[tuple[datetime, int, float]] = []
    for moment in entry_times:
        events.append((moment, 0, 0.0))  # 0 = najpierw wejście, gdy czas się zgadza
    for moment, pnl in closes:
        events.append((moment, 1, pnl))
    events.sort(key=lambda item: (item[0], item[1]))
    loss_streak = 0
    reduced_left = 0
    for _moment, kind, pnl in events:
        if kind == 0:
            if reduced_left > 0:
                reduced_left -= 1
        elif pnl < 0:
            loss_streak += 1
            if loss_streak >= LOSS_STREAK_TRIGGER:
                reduced_left = LOSS_STREAK_TRADES
                loss_streak = 0
        else:
            loss_streak = 0
    return loss_streak, reduced_left


def _f(value, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _whole(value) -> int | None:
    number = _f(value, default=float("nan"))
    if number != number:
        return None
    rounded = int(round(number))
    if abs(number - rounded) > 1e-6:
        return None
    return rounded


def _is_open(status: str | None) -> bool:
    return (status or "") in OPEN_ORDER_STATUSES


def reconstruct(orders: list[dict]) -> Reconstruction:
    """Złóż otwarte sztuki, zamknięcia i serię strat ze zleceń oznaczonych g2a*."""
    result = Reconstruction()
    sells: list[dict] = []
    lots: list[dict] = []

    for order in orders:
        order_id = str(order.get("id") or "")
        cid = order.get("client_order_id") or ""
        if cid.startswith((ENTRY_PREFIX, EXIT_PREFIX, STOP_PREFIX)):
            result.our_order_ids.add(order_id)
        for leg in order.get("legs") or []:
            if leg.get("id"):
                result.leg_ids.add(str(leg["id"]))

        if cid.startswith(ENTRY_PREFIX):
            parsed = parse_entry_id(cid)
            if parsed is None:
                result.problems.append(f"Nieczytelne zlecenie wejścia {cid}.")
                continue
            symbol, _session, stop0, risk_usd = parsed
            filled = _whole(order.get("filled_qty")) or 0
            status = order.get("status") or ""
            if stop0 is None:
                for leg in order.get("legs") or []:
                    if leg.get("stop_price"):
                        stop0 = _f(leg.get("stop_price"))
                        break
            if filled > 0 and order.get("filled_avg_price"):
                when = parse_time(order.get("filled_at") or order.get("submitted_at"))
                entry_px = _f(order.get("filled_avg_price"))
                if risk_usd is None:
                    risk_usd = max(entry_px - (stop0 or entry_px), 0) * filled
                if stop0 is None:
                    result.problems.append(
                        f"Wejście {symbol} nie ma zapamiętanego stopu początkowego."
                    )
                    stop0 = entry_px
                lots.append(
                    {
                        "symbol": symbol,
                        "qty_left": filled,
                        "original_qty": filled,
                        "entry": entry_px,
                        "stop0": stop0,
                        "risk_usd": risk_usd,
                        "entry_time": when,
                        "order_id": order_id,
                        "realized": 0.0,
                        "exit_qty": 0,
                        "exit_notional": 0.0,
                        "exit_time": None,
                        "reason": "stop",
                    }
                )
            elif _is_open(status) and filled == 0:
                result.pending_entry_symbols.add(symbol)
                if order_id:
                    result.pending_entry_order_ids.append(order_id)
            for leg in order.get("legs") or []:
                _absorb_sell_leg(result, sells, symbol, leg, entry_price=_f(order.get("filled_avg_price")))

        elif cid.startswith(EXIT_PREFIX) or cid.startswith(STOP_PREFIX):
            _absorb_own_sell(result, sells, order)

    lots.sort(key=lambda lot: lot["entry_time"])
    sells.sort(key=lambda sell: sell["time"])
    for sell in sells:
        remaining = sell["qty"]
        for lot in lots:
            if lot["symbol"] != sell["symbol"] or lot["qty_left"] <= 0 or remaining <= 0:
                continue
            take = min(lot["qty_left"], remaining)
            lot["qty_left"] -= take
            lot["realized"] += (sell["price"] - lot["entry"]) * take
            lot["exit_qty"] += take
            lot["exit_notional"] += sell["price"] * take
            lot["exit_time"] = sell["time"]
            lot["reason"] = sell["reason"]
            remaining -= take
        if remaining > 0:
            result.problems.append(
                f"Sprzedaż {sell['symbol']} ({remaining} szt.) nie pasuje do naszych wejść."
            )

    entry_times: list[datetime] = []
    closes: list[tuple[datetime, float]] = []
    for lot in lots:
        entry_times.append(lot["entry_time"])
        if lot["qty_left"] > 0:
            if lot["exit_qty"] > 0:
                result.problems.append(f"Pozycja {lot['symbol']} jest częściowo zamknięta — stan niejednoznaczny.")
            result.open_lots.append(
                OpenLot(
                    symbol=lot["symbol"],
                    qty=int(lot["qty_left"]),
                    entry=lot["entry"],
                    stop0=lot["stop0"],
                    risk_usd=lot["risk_usd"],
                    entry_date=et_date(lot["entry_time"]),
                    entry_time=lot["entry_time"],
                    order_id=lot["order_id"],
                )
            )
        elif lot["exit_qty"] > 0 and lot["exit_time"] is not None:
            pnl = lot["realized"]
            risk = lot["risk_usd"] if lot["risk_usd"] > 0 else max(lot["entry"] - lot["stop0"], 0) * lot["original_qty"]
            result_r = pnl / risk if risk > 0 else 0.0
            exit_price = lot["exit_notional"] / lot["exit_qty"]
            closed = ClosedTrade(
                symbol=lot["symbol"],
                direction="long",
                entry_time=lot["entry_time"],
                exit_time=lot["exit_time"],
                entry=lot["entry"],
                exit=exit_price,
                stop0=lot["stop0"],
                qty=int(lot["original_qty"]),
                risk_usd=risk,
                pnl=pnl,
                result_r=result_r,
                reason=lot["reason"],
            )
            result.closed.append(closed)
            closes.append((closed.exit_time, closed.pnl))

    # Dwa wejścia w ten sam ETF naraz = uśrednianie, którego nie robimy.
    seen: set[str] = set()
    for lot in result.open_lots:
        if lot.symbol in seen:
            result.problems.append(f"Więcej niż jedna otwarta sztuka {lot.symbol} (zakaz uśredniania).")
        seen.add(lot.symbol)

    result.loss_streak, result.reduced_left = replay_risk_state(entry_times, closes)
    return result


def foreign_open_orders(orders: list[dict], recon: Reconstruction) -> list[str]:
    """Otwarte zlecenia, których ten bot nie złożył."""
    found = []
    known = recon.our_order_ids | recon.leg_ids
    for order in orders:
        if not _is_open(order.get("status")):
            continue
        if str(order.get("id") or "") in known:
            continue
        cid = order.get("client_order_id") or ""
        if cid.startswith((ENTRY_PREFIX, EXIT_PREFIX, STOP_PREFIX)):
            continue
        found.append(f"{order.get('symbol')} {order.get('side')} {order.get('id')}")
    return found


def _absorb_sell_leg(result: Reconstruction, sells: list[dict], symbol: str, leg: dict, entry_price: float) -> None:
    if leg.get("id"):
        result.leg_ids.add(str(leg["id"]))
    status = leg.get("status") or ""
    filled = _whole(leg.get("filled_qty")) or 0
    if filled > 0 and leg.get("filled_avg_price"):
        stop_px = _f(leg.get("stop_price"), default=float("nan"))
        reason = "stop_be" if stop_px == stop_px and entry_price and stop_px >= entry_price else "stop"
        sells.append(
            {
                "symbol": symbol,
                "qty": filled,
                "price": _f(leg.get("filled_avg_price")),
                "time": parse_time(leg.get("filled_at") or leg.get("submitted_at")),
                "reason": reason,
            }
        )
    if _is_open(status) and leg.get("type") in ("stop", "stop_limit") and leg.get("stop_price"):
        _keep_tighter_stop(result, symbol, str(leg.get("id")), _f(leg.get("stop_price")), _whole(leg.get("qty")) or filled)


def _absorb_own_sell(result: Reconstruction, sells: list[dict], order: dict) -> None:
    symbol = order.get("symbol") or ""
    cid = order.get("client_order_id") or ""
    status = order.get("status") or ""
    filled = _whole(order.get("filled_qty")) or 0
    if filled > 0 and order.get("filled_avg_price"):
        reason = parse_exit_reason(cid) or ("stop" if cid.startswith(STOP_PREFIX) else "signal_exit")
        sells.append(
            {
                "symbol": symbol,
                "qty": filled,
                "price": _f(order.get("filled_avg_price")),
                "time": parse_time(order.get("filled_at") or order.get("submitted_at")),
                "reason": reason,
            }
        )
    elif _is_open(status) and cid.startswith(EXIT_PREFIX):
        result.pending_exit_symbols.add(symbol)
    if cid.startswith(STOP_PREFIX) and _is_open(status) and order.get("stop_price"):
        _keep_tighter_stop(
            result,
            symbol,
            str(order.get("id")),
            _f(order.get("stop_price")),
            _whole(order.get("qty")) or filled,
        )


def _keep_tighter_stop(result: Reconstruction, symbol: str, order_id: str, stop: float, qty: int) -> None:
    """Z dwóch stopów zostaw wyższy (bliżej rynku dla longa) — nigdy nie luzuj."""
    current = result.stops.get(symbol)
    if current is None or stop > current.stop_price:
        result.stops[symbol] = WorkingStop(order_id=order_id, symbol=symbol, stop_price=stop, qty=qty)

