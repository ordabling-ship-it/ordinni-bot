"""Wysyłka zleceń, która nie dubluje ich po przerwie i nie zostawia krótkiej pozycji.

Stop u brokera nie gwarantuje ceny. Przy luce sprzedaż może być wyraźnie gorsza
niż poziom stopu. Dlatego stop jest obowiązkowy, ale raport nie obiecuje fillu po cenie stopu.

Alpaca nie pozwala doczepić stopu do zlecenia „tylko na otwarcie” (opg).
Wejście jest więc rynkowym OTO (jedno zlecenie kupna i jedna noga stop).
Bracket (stop + limit take-profit) nie pasuje do tej strategii: nie ma stałego take-profit.
"""

from __future__ import annotations

from gielda_bot.broker import BrokerError
from gielda_bot.safety import redact
from gielda_bot.state import OPEN_ORDER_STATUSES, make_exit_id


def _open(status: str | None) -> bool:
    return (status or "") in OPEN_ORDER_STATUSES


def lookup_by_client_id(broker, client_order_id: str) -> dict | None:
    finder = getattr(broker, "get_order_by_client_id", None)
    if not finder or not client_order_id:
        return None
    try:
        return finder(client_order_id)
    except BrokerError:
        return None


def submit_once(broker, payload: dict) -> tuple[dict | None, str]:
    """Wyślij raz. Po czasie, 429 albo 5xx najpierw sprawdź, czy zlecenie już jest.

    Zwraca (odpowiedź, stan): accepted, rejected albo unknown.
    unknown oznacza: nie wysyłaj drugi raz, zablokuj symbol.
    401, 403 i 4xx walidacji nie są ponawiane w warstwie HTTP.
    """
    client_order_id = str(payload.get("client_order_id") or "")
    try:
        return broker.submit_order(payload) or {}, "accepted"
    except BrokerError as exc:
        if exc.kind in ("timeout", "network", "server", "rate") or exc.status in (409, 422):
            found = lookup_by_client_id(broker, client_order_id)
            if found:
                return found, "accepted"
            if exc.kind == "rejected" or exc.status in (400, 422):
                return None, "rejected"
            return None, "unknown"
        return None, "rejected"


def cancel_confirmed(broker, order_id: str) -> bool:
    """Anuluj i sprawdź, że zlecenie nie jest już otwarte. Inaczej nie sprzedawaj."""
    broker.cancel_order(order_id)
    try:
        orders = broker.get_orders() or []
    except BrokerError:
        return False
    for order in orders:
        if str(order.get("id") or "") == str(order_id) and _open(order.get("status")):
            return False
        for leg in order.get("legs") or []:
            if str(leg.get("id") or "") == str(order_id) and _open(leg.get("status")):
                return False
    return True


def position_qty(broker, symbol: str) -> int | None:
    try:
        positions = broker.get_positions() or []
    except BrokerError:
        return None
    for position in positions:
        if position.get("symbol") != symbol:
            continue
        try:
            number = float(position.get("qty"))
        except (TypeError, ValueError):
            return None
        whole = int(round(number))
        if abs(number - whole) > 1e-6:
            return None
        return whole
    return 0


def flatten_long(broker, symbol: str, session, reason: str) -> tuple[str, dict | None]:
    """Zamknij długą pozycję tak, żeby stop nie otworzył potem krótkiej.

    Najpierw zdejmuje otwarte sprzedaży (stop i wcześniejsze wyjście) i czeka,
    aż znikną z listy otwartych. Potem sprzedaje tyle, ile naprawdę jest na koncie,
    nie więcej. Jeśli po sprzedaży ilość jest ujemna albo nieznana, zwraca unknown
    i nie składa kolejnego zlecenia.
    """
    try:
        orders = broker.get_orders() or []
    except BrokerError:
        return "unknown", None
    for order in orders:
        if order.get("symbol") != symbol or not _open(order.get("status")):
            continue
        if (order.get("side") or "") != "sell":
            continue
        if not cancel_confirmed(broker, str(order.get("id"))):
            return "unknown", None
        for leg in order.get("legs") or []:
            if leg.get("symbol", symbol) == symbol and (leg.get("side") or "sell") == "sell" and _open(leg.get("status")):
                if not cancel_confirmed(broker, str(leg.get("id"))):
                    return "unknown", None
    # Nogi stopu bywają tylko wewnątrz zlecenia kupna.
    try:
        orders = broker.get_orders() or []
    except BrokerError:
        return "unknown", None
    for order in orders:
        if order.get("symbol") != symbol:
            continue
        for leg in order.get("legs") or []:
            if (leg.get("side") or "sell") == "sell" and _open(leg.get("status")):
                if not cancel_confirmed(broker, str(leg.get("id"))):
                    return "unknown", None
    qty = position_qty(broker, symbol)
    if qty is None:
        return "unknown", None
    if qty <= 0:
        return "flat", None
    payload = {
        "symbol": symbol,
        "qty": str(qty),
        "side": "sell",
        "type": "market",
        "time_in_force": "gtc",
        "client_order_id": make_exit_id(symbol, session, reason),
    }
    response, state = submit_once(broker, payload)
    if state == "unknown":
        return "unknown", response
    if state == "rejected":
        return "rejected", response
    after = position_qty(broker, symbol)
    if after is None or after < 0:
        return "unknown", response
    if after > 0:
        return "unknown", response
    return "flat", response


def describe_failure(symbol: str, state: str, secrets: list[str]) -> str:
    if state == "unknown":
        return redact(
            f"{symbol}: nie wiadomo, czy zlecenie doszło do brokera. "
            "Nie wysyłam go drugi raz. Ten symbol jest zablokowany.",
            secrets,
        )
    return redact(f"{symbol}: broker odrzucił zlecenie. Nie ponawiam automatycznie.", secrets)
