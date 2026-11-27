"""Dane GPW z EODHD. To nie jest broker. Świeca dzienna nie jest kursem na żywo.

Klucz jest tylko w pamięci. W błędzie i w adresie zostaje zamaskowany.
Bez EODHD_API_KEY klient się nie buduje i nikt nie wymyśla świec.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from gielda_bot.safety import redact


class EodhdError(Exception):
    """Błąd danych. Tekst nie zawiera klucza."""


class _Quiet:
    def log(self, *args, **kwargs):
        return None

    def print(self, *args, **kwargs):
        return None


class EodhdClient:
    def __init__(self, api_key: str, official=None, pause_seconds: float = 0.25):
        key = (api_key or "").strip()
        if not key:
            raise EodhdError("Brak klucza EODHD.")
        self._key = key
        self._pause = pause_seconds
        self._last_call = 0.0
        if official is None:
            from eodhd import APIClient

            official = APIClient(key)
        console = getattr(official, "console", None)
        if console is not None:
            official.console = _Quiet()
        self._api = official

    @classmethod
    def from_env(cls, env: dict | None = None) -> "EodhdClient | None":
        source = os.environ if env is None else env
        key = (source.get("EODHD_API_KEY") or "").strip()
        if not key:
            return None
        return cls(key)

    def _guard(self, fn, *args, **kwargs):
        wait = self._pause - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()
        try:
            return fn(*args, **kwargs)
        except EodhdError:
            raise
        except Exception as exc:
            text = redact(str(exc), [self._key])
            lowered = text.lower()
            if any(mark in lowered for mark in ("402", "429", "quota", "limit", "too many")):
                raise EodhdError("Limit albo brak pakietu EODHD. Pobieranie zatrzymane.") from None
            raise EodhdError(redact(exc.__class__.__name__, [self._key])) from None

    def list_symbols(self, exchange: str = "WAR", *, delisted: bool = False) -> list[dict]:
        """Lista z API. Pusta odpowiedź nie jest zastępowana zgadywaniem tickerów."""
        frame = self._guard(self._api.get_exchange_symbols, exchange, delisted=delisted)
        return _records(frame)

    def daily_bars(self, symbol: str, start: str | None = None, end: str | None = None) -> list[dict]:
        frame = self._guard(
            self._api.get_eod_historical_stock_market_data,
            symbol,
            "d",
            start,
            end,
            None,
        )
        rows = _records(frame)
        fetched = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for row in rows:
            row["fetched_at"] = fetched
            row["symbol"] = symbol
        return rows

    def splits(self, symbol: str) -> list[dict]:
        payload = self._guard(self._api.get_historical_splits_data, symbol)
        return payload if isinstance(payload, list) else _records(payload)

    def dividends(self, symbol: str) -> list[dict]:
        payload = self._guard(self._api.get_historical_dividends_data, symbol)
        return payload if isinstance(payload, list) else _records(payload)

    def cached_daily(self, symbol: str, cache: Path, start: str | None = None) -> list[dict]:
        """Dopisuje nowe dni. Stary wiersz zostaje. Data świecy i czas pobrania są w pliku."""
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / f"{symbol.replace('/', '_')}.json"
        old: list[dict] = []
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8"))
        last = _last_date(old)
        begin = start
        if last is not None:
            begin = last
        fresh = self.daily_bars(symbol, start=begin)
        merged = _merge(old, fresh)
        path.write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
        return merged


def _records(frame) -> list[dict]:
    if frame is None:
        return []
    if isinstance(frame, list):
        return [dict(row) for row in frame]
    empty = getattr(frame, "empty", None)
    if empty is True or empty is None and not hasattr(frame, "to_dict"):
        return []
    data = frame.reset_index().to_dict(orient="records")
    cleaned = []
    for row in data:
        item = {}
        for key, value in row.items():
            if hasattr(value, "isoformat"):
                item[str(key)] = value.isoformat()
            else:
                item[str(key)] = value if value == value else None
        cleaned.append(item)
    return cleaned


def _last_date(rows: list[dict]) -> str | None:
    dates = []
    for row in rows:
        raw = row.get("date") or row.get("Date") or row.get("index")
        if raw:
            dates.append(str(raw)[:10])
    return max(dates) if dates else None


def _merge(old: list[dict], fresh: list[dict]) -> list[dict]:
    by_day = {}
    for row in old + fresh:
        day = str(row.get("date") or row.get("Date") or "")[:10]
        if day:
            by_day[day] = row
    return [by_day[day] for day in sorted(by_day)]


def bars_are_stale(rows: list[dict], last_closed_session: str) -> bool:
    """Dane z wczoraj nie wystarczą do wejścia na sesję, która już się zamknęła i nie doszła."""
    last = _last_date(rows)
    if last is None:
        return True
    return last < last_closed_session


def missing_key_message() -> str:
    return (
        "Brak EODHD_API_KEY. Integracja jest w kodzie, ale nie pobieram GPW i nie wymyślam świec.\n"
        "Żeby pójść dalej: załóż pakiet EOD Historical (około 19,99 USD miesięcznie, do potwierdzenia na eodhd.com/pricing), "
        "wklej klucz do zmiennej EODHD_API_KEY na Renderze i uruchom: python scripts/probe_gpw.py\n"
        "EODHD to dane na koniec dnia, nie broker i nie kurs na żywo."
    )
