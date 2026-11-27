# GIELDA – paczka do oceny (stan na 23.11.2026, ok. 08:15 czasu warszawskiego)

Prośba: oceń krytycznie ten system handlu automatycznego (tylko konto PAPER/demo). Wskaż błędy, ryzyka, luki w testach i co wdrożyć dalej (także jakie skille/narzędzia).

## Zawartość
- `repo/` – kod bota z GitHuba (ordabling-ship-it/gielda-paper-bot, main, commit 3bcacc2): Python, 99 testów, CI GitHub Actions, docs (RAPORT_WDROZENIA.md, RUNBOOK.md, GPW.md, KWOTOWANIA.md), render.yaml / render.paid.yaml.
- `box/gielda/ZASADY.md` – zasady v2 (ryzyko 0,25%/transakcję, max 1% otwartego ryzyka, kill switch 10% DD, odrzucenie strategii gdy oczekiwana wartość ≤ 0 lub max DD > 15%, backtest ≥ 2 lata z kosztami).
- `box/gielda/backtest/` – silnik backtestu, wyniki (results*.md/csv), transakcje, symulator GPW (strategia 1b breakout20). Surowe dane cenowe i środowisko Python pominięte.
- `box/gielda/plany`, `dziennik.csv`, `raporty_godzinowe.csv` – plany i dzienniki.
- `box/gielda-audit-raport.md` – wcześniejszy audyt.

## Wdrożenie (bez sekretów)
- Render cron `gielda-paper-bot`, harmonogram 20 13 * * 1-5 UTC (14:20 Warszawa), plan 0.5c-512mb, Auto-Deploy z main.
- DRY_RUN=0 od 23.11 08:06 (zlecenia na Alpaca PAPER), KILL_SWITCH=0, FLATTEN=0, klucze Alpaca paper ustawione na Renderze (nie w paczce). Bot odrzuca adres inny niż paper.
- Brak bazy danych (tryb broker-only), brak płatnego EODHD (GPW tylko symulator bez realnych danych), alerty (Healthchecks/Telegram) nieskonfigurowane.
- Strategia USA: 2a RSI(2) na ETF-ach, zlecenia GTC market OTO ze stopem po stronie brokera, idempotentne client_order_id.

## Automatyzacje asystenta (poza botem)
- Co godzinę 9–22 (dni robocze): raport stanu konta paper.
- ok. 13:45: przegląd rynku z internetu przed sesją (tylko rekomendacje).
- ok. 22:30: analiza dnia po zamknięciu USA.
- W toku: backtest strategii z internetu (kopiowanie 13F, transakcji kongresmenów, momentum ETF) – do bota tylko po zgodzie właściciela.

## Otwarte decyzje
Kanał alertów, Postgres (~6 $/mies.), EODHD (~20 $/mies.), dodatkowe crony, feed IEX vs SIP. Właściciel chciał min. 1000 USD zysku dziennie (~1%/dzień przy 100k) – asystent nie zmienił limitów; prośba o ocenę realności.
