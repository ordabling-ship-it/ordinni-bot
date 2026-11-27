"""Twarde blokady: tylko paper, żadnych przelewów, żadnych kluczy w logu.

Każde zlecenie kupna musi nieść stop. Ryzyko procentowe nie może urosnąć
powyżej 0,25% — to odcina martyngał i „dokładanie po stracie”.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from gielda_bot.config import LIVE_TRADING_HOSTS, PAPER_BASE_URL, RISK_FRACTION


class BotError(Exception):
    """Błąd, który właściciel ma zobaczyć w logu Rendera (bez sekretów)."""


class ConfigError(BotError):
    """Zła konfiguracja: bot w ogóle nie startuje."""


class PaperEndpointError(ConfigError):
    """Adres API nie jest papierowym endpointem Alpaca."""


class SafetyError(BotError):
    """Żądanie złamałoby zasadę bezpieczeństwa."""


def assert_paper_base(url: str) -> str:
    """Zwraca kanoniczny adres paper albo rzuca wyjątek, zanim poleci jakikolwiek request.

    Akceptowany jest wyłącznie https://paper-api.alpaca.markets bez ścieżki,
    portu, użytkownika w URL i bez przekierowania na inny host.
    """
    raw = (url or "").strip()
    if not raw:
        raise PaperEndpointError(
            "Brak ALPACA_BASE_URL. Bot działa tylko z adresem "
            "https://paper-api.alpaca.markets."
        )
    parts = urlparse(raw)
    host = (parts.hostname or "").lower()
    if host in LIVE_TRADING_HOSTS or (host.endswith("alpaca.markets") and host != "paper-api.alpaca.markets"):
        raise PaperEndpointError(
            "Odmowa startu: to nie jest konto paper. Bot nie wywołuje API rzeczywistego."
        )
    if host != "paper-api.alpaca.markets" or parts.scheme != "https":
        raise PaperEndpointError(
            "Odmowa startu: dozwolony jest wyłącznie https://paper-api.alpaca.markets."
        )
    if parts.username or parts.password or parts.port not in (None, 443):
        raise PaperEndpointError("Odmowa startu: adres API wygląda nietypowo.")
    if parts.path not in ("", "/") or parts.query or parts.params or parts.fragment:
        raise PaperEndpointError("Odmowa startu: adres API nie może mieć ścieżki ani parametrów.")
    return PAPER_BASE_URL


def redact(text: str, secrets: list[str]) -> str:
    """Wycina sekrety z tekstu, który może trafić do logu."""
    cleaned = text
    for secret in secrets:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "***")
    cleaned = re.sub(
        r"(api_token|apikey|api_key|access_token|password|secret)=([^&\s]+)",
        r"\1=***",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"bot\d+:[A-Za-z0-9_-]+", "bot***", cleaned)
    return cleaned


def trading_path_allowed(method: str, path: str) -> bool:
    """Biała lista ścieżek konta paper.

    Nie ma tu przelewów, powiązań ACH, dzienników (journal) ani zmiany
    ustawień konta (/v2/account/configurations).
    """
    method = method.upper()
    path = path.split("?", 1)[0].rstrip("/") or "/"
    if method == "GET" and path == "/v2/account":
        return True
    if method == "GET" and path == "/v2/account/portfolio/history":
        return True
    if method == "GET" and path == "/v2/account/activities":
        return True
    if method == "GET" and path in ("/v2/clock", "/v2/calendar"):
        return True
    if method == "GET" and (path == "/v2/positions" or path.startswith("/v2/positions/")):
        return True
    if method == "GET" and (
        path == "/v2/orders"
        or path == "/v2/orders:by_client_order_id"
        or path.startswith("/v2/orders/")
    ):
        return True
    if method == "POST" and path == "/v2/orders":
        return True
    # Anulowanie i przesunięcie stopu. Nie wolno kasować pozycji hurtowo.
    if method in ("DELETE", "PATCH") and path.startswith("/v2/orders/"):
        return True
    if method == "GET" and (path == "/v2/watchlists" or path.startswith("/v2/watchlists/")):
        return True
    # Jedyny zapis poza zleceniami: znacznik wyłącznika na liście obserwowanych.
    if method == "POST" and path == "/v2/watchlists":
        return True
    return False


def data_path_allowed(method: str, path: str) -> bool:
    """Dane rynkowe są tylko do odczytu (świece i ostatnie kwotowanie)."""
    method = method.upper()
    path = path.split("?", 1)[0].rstrip("/") or "/"
    return method == "GET" and path in ("/v2/stocks/bars", "/v2/stocks/quotes/latest")


def risk_fraction(reduced_left: int) -> float:
    """0,25% albo połowa tego po serii strat. Nigdy więcej niż 0,25%."""
    if reduced_left > 0:
        frac = RISK_FRACTION * 0.5
    else:
        frac = RISK_FRACTION
    if frac > RISK_FRACTION + 1e-12:
        raise SafetyError("Ryzyko przekroczyłoby 0,25% kapitału. Zlecenie odrzucone.")
    return frac


def assert_risk_not_increased(frac: float) -> None:
    if frac > RISK_FRACTION + 1e-12:
        raise SafetyError("Zakaz zwiększania ryzyka (martyngał / dokładanie po stracie).")


def validate_entry_order(payload: dict, reference_price: float) -> None:
    """Kupno musi być zleceniem OTO lub bracket z stopem poniżej ceny."""
    if payload.get("side") != "buy":
        raise SafetyError("Strategia 2a składa tylko zlecenia kupna (bez krótkiej sprzedaży).")
    if payload.get("order_class") not in ("oto", "bracket"):
        raise SafetyError("Wejście musi być zleceniem OTO/bracket, żeby stop powstał razem z pozycją.")
    stop = (payload.get("stop_loss") or {}).get("stop_price")
    if stop is None:
        raise SafetyError("Zlecenie kupna bez stop-loss jest zakazane.")
    try:
        stop_px = float(stop)
        qty = int(payload.get("qty"))
    except (TypeError, ValueError) as exc:
        raise SafetyError("Zlecenie kupna ma nieczytelną ilość albo stop.") from exc
    if qty < 1:
        raise SafetyError("Ilość akcji musi być dodatnią liczbą całkowitą (bez ułamków).")
    if stop_px <= 0 or stop_px >= reference_price:
        raise SafetyError("Stop long musi leżeć poniżej ceny wejścia.")
    if payload.get("extended_hours"):
        raise SafetyError("Strategia gra tylko sesję regularną, bez extended hours.")
    if payload.get("type") != "market":
        raise SafetyError("Wejście 2a jest zleceniem rynkowym czekającym na otwarcie.")
    if payload.get("time_in_force") != "gtc":
        # Alpaca nie pozwala dołożyć stopu do zlecenia „opg”. GTC złożone przed
        # otwarciem czeka na najbliższe otwarcie i uzbraja stop w chwili fillu.
        raise SafetyError("Wejście ze stopem musi mieć time_in_force=gtc.")


def validate_stop_sell(payload: dict) -> None:
    """Osobny stop chroniący już otwartą długą pozycję (nie nowe kupno)."""
    if payload.get("side") != "sell" or payload.get("type") != "stop":
        raise SafetyError("Zlecenie ochronne musi być stopem sprzedaży.")
    if payload.get("stop_price") is None:
        raise SafetyError("Stop sprzedaży nie ma ceny.")
    if int(payload.get("qty") or 0) < 1:
        raise SafetyError("Stop sprzedaży ma złą ilość.")


def validate_exit_sell(payload: dict) -> None:
    """Zamknięcie długiej pozycji. To nie jest nowe wejście i nie otwiera shorta."""
    if payload.get("side") != "sell" or payload.get("type") != "market":
        raise SafetyError("Wyjście musi być rynkową sprzedażą posiadanych sztuk.")
    if payload.get("order_class"):
        raise SafetyError("Wyjście nie może otwierać nowej grupy zleceń.")
    if int(payload.get("qty") or 0) < 1:
        raise SafetyError("Wyjście ma złą ilość.")


def order_confirms_stop(response: dict) -> bool:
    """Czy odpowiedź Alpaca pokazuje, że wejście naprawdę ma stop."""
    if response.get("order_class") not in ("oto", "bracket"):
        return False
    legs = response.get("legs") or []
    if any(leg.get("type") in ("stop", "stop_limit") for leg in legs):
        return True
    echoed = response.get("stop_loss") or {}
    return bool(echoed.get("stop_price")) and not legs
