"""Pięć pierwszych spółek z listy WAR. Uruchom, gdy jest EODHD_API_KEY.

Skrypt nie zgaduje tickerów. Bierze początek listy zwróconej przez API.
Wynik porównania ze Stooq jest dopisywany tylko wtedy, gdy pobranie się uda.
Bez klucza kończy się komunikatem i kodem 2. Nic nie zmyśla.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from gielda_bot.eodhd_client import EodhdClient, EodhdError, bars_are_stale, missing_key_message
from gielda_bot.safety import redact


def summarize(client: EodhdClient, exchange: str = "WAR", sample: int = 5) -> dict:
    symbols = client.list_symbols(exchange, delisted=False)
    if not symbols:
        raise EodhdError("API nie zwróciło listy spółek WAR. Nie podstawiam własnej listy.")
    chosen = []
    for row in symbols:
        code = str(row.get("Code") or row.get("code") or "").strip()
        if not code:
            continue
        chosen.append(code)
        if len(chosen) >= sample:
            break
    if len(chosen) < sample:
        raise EodhdError(f"Lista WAR ma tylko {len(chosen)} kodów. Nie dopisuję braków z głowy.")
    fetched = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report = {"exchange": exchange, "fetched_at": fetched, "symbols": [], "note": "EODHD to dane EOD, nie broker."}
    for code in chosen:
        symbol = code if "." in code else f"{code}.{exchange}"
        bars = client.daily_bars(symbol)
        splits = client.splits(symbol)
        dividends = client.dividends(symbol)
        last = None
        for row in bars:
            day = str(row.get("date") or row.get("Date") or "")[:10]
            if day:
                last = day
        currencies = {str(row.get("Currency") or row.get("currency") or "") for row in bars}
        currencies.discard("")
        report["symbols"].append(
            {
                "symbol": symbol,
                "bars": len(bars),
                "last_bar": last or "BRAK DANYCH",
                "currency": ", ".join(sorted(currencies)) or "BRAK DANYCH",
                "has_volume": any(row.get("volume") not in (None, "") or row.get("Volume") not in (None, "") for row in bars),
                "splits": len(splits),
                "dividends": len(dividends),
                "adjusted_column": any("adjusted" in str(key).lower() for row in bars[:1] for key in row),
                "stale_vs_last_bar": bars_are_stale(bars, last) if last else True,
            }
        )
    return report


def main() -> int:
    client = EodhdClient.from_env()
    if client is None:
        print(missing_key_message())
        return 2
    try:
        report = summarize(client)
    except EodhdError as exc:
        print(redact(str(exc), [getattr(client, "_key", "")]))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Porównanie ze Stooq uruchom ręcznie na tych pięciu symbolach, gdy świece już są. Skrypt ich nie zgaduje.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
