"""Klient Alpaca ograniczony do konta paper i do odczytu danych rynkowych.

Nie potrafi wysłać przelewu, zmienić ustawień konta ani zawołać api.alpaca.markets.
Klucze idą wyłącznie w nagłówkach i nie są dopisywane do wyjątków.
"""

from __future__ import annotations

import random
import time

import requests

from gielda_bot.config import DATA_BASE_URL, KILL_WATCHLIST, PAPER_BASE_URL
from gielda_bot.market import Quote, bars_to_frame, quote_from_alpaca
from gielda_bot.safety import BotError, data_path_allowed, redact, trading_path_allowed
from gielda_bot.settings import Settings


class BrokerError(BotError):
    """Błąd sieci albo odpowiedź Alpaca. Tekst jest już oczyszczony z kluczy.

    kind:
    - auth: 401/403, bez ponawiania
    - rejected: inny 4xx (walidacja), bez ponawiania
    - rate: 429, kilka prób
    - server: 5xx, kilka prób
    - timeout / network: kilka prób, potem stan nieznany
    """

    def __init__(self, message: str, *, kind: str = "other", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


class AlpacaPaperClient:
    def __init__(self, settings: Settings, session: requests.Session | None = None):
        # assert_paper_base już przeszło w load_settings; powtarzamy, żeby klient
        # nie dał się zbudować z innym adresem nawet bez load_settings.
        from gielda_bot.safety import assert_paper_base

        self._base = assert_paper_base(settings.base_url)
        self._key = settings.api_key_id
        self._secret = settings.api_secret
        self._feed = settings.data_feed
        self._http = session or requests.Session()
        self._secrets = settings.secrets
        self._sleep = time.sleep
        self._max_attempts = 4
        self._rng = random.Random()

    def __repr__(self) -> str:
        return f"AlpacaPaperClient(base={PAPER_BASE_URL})"

    def get_clock(self) -> dict:
        return self._trading("GET", "/v2/clock")

    def get_calendar(self, start: str, end: str) -> list:
        return self._trading("GET", "/v2/calendar", params={"start": start, "end": end})

    def get_account(self) -> dict:
        return self._trading("GET", "/v2/account")

    def get_positions(self) -> list:
        return self._trading("GET", "/v2/positions")

    def get_activities(self) -> list:
        """Wpłaty i wypłaty. Wynik strategii ich nie zawiera. Klucz zostaje w nagłówku."""
        payload = self._trading(
            "GET",
            "/v2/account/activities",
            params={"activity_types": "CSD,CSW,JNLC,JNLS,TRANS", "page_size": 100, "direction": "desc"},
        )
        return payload or []

    def get_portfolio_history(self) -> dict:
        return self._trading(
            "GET",
            "/v2/account/portfolio/history",
            params={"period": "all", "timeframe": "1D", "intraday_reporting": "market_hours"},
        )

    def get_orders(self) -> list:
        """Wszystkie zlecenia, z nogami OTO/bracket zagnieżdżonymi w `legs`."""
        orders: list[dict] = []
        seen: set[str] = set()
        until = None
        for _ in range(20):
            params = {"status": "all", "limit": 500, "nested": "true", "direction": "desc"}
            if until:
                params["until"] = until
            batch = self._trading("GET", "/v2/orders", params=params)
            if not isinstance(batch, list) or not batch:
                break
            fresh = 0
            for order in batch:
                order_id = str(order.get("id") or "")
                if order_id and order_id in seen:
                    continue
                seen.add(order_id)
                orders.append(order)
                fresh += 1
            if len(batch) < 500 or fresh == 0:
                break
            until = batch[-1].get("submitted_at")
            if not until:
                break
        return orders

    def list_watchlists(self) -> list:
        return self._trading("GET", "/v2/watchlists")

    def create_kill_switch(self) -> dict:
        """Jedyny zapis poza zleceniami: trwały znacznik wyłączenia. Bot go nie usuwa."""
        return self._trading(
            "POST",
            "/v2/watchlists",
            json_body={"name": KILL_WATCHLIST, "symbols": ["SPY"]},
        )

    def submit_order(self, payload: dict) -> dict:
        return self._trading("POST", "/v2/orders", json_body=payload)

    def get_order_by_client_id(self, client_order_id: str) -> dict | None:
        """Szukaj zlecenia po naszym numerze, zanim wyślesz je drugi raz."""
        try:
            return self._trading(
                "GET",
                "/v2/orders:by_client_order_id",
                params={"client_order_id": client_order_id},
            )
        except BrokerError as exc:
            if exc.status == 404:
                return None
            raise

    def cancel_order(self, order_id: str) -> None:
        self._trading("DELETE", f"/v2/orders/{order_id}")

    def replace_stop(self, order_id: str, stop_price: str) -> dict:
        return self._trading("PATCH", f"/v2/orders/{order_id}", json_body={"stop_price": stop_price})

    def daily_bars(self, symbols: list[str], start: str, end: str) -> dict:
        rows: dict[str, list] = {symbol: [] for symbol in symbols}
        token = None
        for _ in range(10):
            params = {
                "symbols": ",".join(symbols),
                "timeframe": "1Day",
                "start": start,
                "end": end,
                "limit": 10000,
                "adjustment": "all",
                "feed": self._feed,
            }
            if token:
                params["page_token"] = token
            payload = self._data("GET", "/v2/stocks/bars", params=params)
            for symbol, bars in (payload.get("bars") or {}).items():
                rows.setdefault(symbol, []).extend(bars)
            token = payload.get("next_page_token")
            if not token:
                break
        return {symbol: bars_to_frame(bars) for symbol, bars in rows.items()}

    def latest_quotes(self, symbols: list[str]) -> dict[str, Quote]:
        payload = self._data(
            "GET",
            "/v2/stocks/quotes/latest",
            params={"symbols": ",".join(symbols), "feed": self._feed},
        )
        quotes: dict[str, Quote] = {}
        for symbol, body in (payload.get("quotes") or {}).items():
            quote = quote_from_alpaca(body)
            if quote is not None:
                quotes[symbol] = quote
        return quotes

    def _trading(self, method: str, path: str, params: dict | None = None, json_body: dict | None = None):
        if not trading_path_allowed(method, path):
            raise BrokerError(f"Zablokowane wywołanie {method} {path}.")
        return self._request(method, f"{self._base}{path}", params=params, json_body=json_body)

    def _data(self, method: str, path: str, params: dict | None = None):
        if not data_path_allowed(method, path):
            raise BrokerError(f"Zablokowane wywołanie danych {method} {path}.")
        return self._request(method, f"{DATA_BASE_URL}{path}", params=params, json_body=None)

    def _delay(self, attempt: int, retry_after: str | None) -> float:
        """Ograniczone czekanie z lekkim rozrzutem. Nie rośnie bez końca."""
        if retry_after:
            try:
                return min(4.0, max(0.0, float(retry_after))) + self._rng.uniform(0, 0.05)
            except ValueError:
                pass
        return min(2.0, 0.25 * (2**attempt)) + self._rng.uniform(0, 0.05)

    def _request(self, method: str, url: str, params: dict | None, json_body: dict | None):
        # Adres składamy sami z dwóch stałych hostów. Przekierowań nie śledzimy,
        # żeby paper-api nie przeniosło nas na API rzeczywiste.
        host_ok = url.startswith(PAPER_BASE_URL + "/") or url.startswith(DATA_BASE_URL + "/")
        if not host_ok:
            raise BrokerError("Zablokowany adres spoza paper i danych rynkowych.")
        path = url.split("?", 1)[0].replace(PAPER_BASE_URL, "").replace(DATA_BASE_URL, "")
        last: BrokerError | None = None
        for attempt in range(self._max_attempts):
            try:
                response = self._http.request(
                    method,
                    url,
                    headers={
                        "APCA-API-KEY-ID": self._key,
                        "APCA-API-SECRET-KEY": self._secret,
                    },
                    params=params,
                    json=json_body,
                    timeout=30,
                    allow_redirects=False,
                )
            except requests.Timeout:
                last = BrokerError(
                    redact(f"Przekroczony czas przy {method} {path}.", self._secrets),
                    kind="timeout",
                )
            except requests.RequestException as exc:
                last = BrokerError(
                    redact(
                        f"Błąd sieci przy {method} {path}: {exc.__class__.__name__}",
                        self._secrets,
                    ),
                    kind="network",
                )
            else:
                if response.status_code in (301, 302, 303, 307, 308):
                    raise BrokerError(f"Odmowa przekierowania przy {method}.", kind="rejected")
                if response.status_code == 429 or response.status_code >= 500:
                    body = redact((response.text or "")[:300], self._secrets)
                    kind = "rate" if response.status_code == 429 else "server"
                    last = BrokerError(
                        f"API {method} {path} zwróciło {response.status_code}: {body}",
                        kind=kind,
                        status=response.status_code,
                    )
                    if attempt + 1 < self._max_attempts:
                        header = getattr(response, "headers", {}) or {}
                        self._sleep(self._delay(attempt, header.get("Retry-After")))
                        continue
                    raise last
                if response.status_code >= 400:
                    body = redact((response.text or "")[:300], self._secrets)
                    kind = "auth" if response.status_code in (401, 403) else "rejected"
                    raise BrokerError(
                        f"API {method} {path} zwróciło {response.status_code}: {body}",
                        kind=kind,
                        status=response.status_code,
                    )
                if response.status_code == 204 or not response.content:
                    return None
                try:
                    return response.json()
                except ValueError as exc:
                    raise BrokerError(f"Nieczytelna odpowiedź API przy {method}.", kind="rejected") from exc
            if attempt + 1 >= self._max_attempts:
                raise last  # type: ignore[misc]
            self._sleep(self._delay(attempt, None))
        raise last or BrokerError(f"Nieudane wywołanie {method} {path}.", kind="network")
