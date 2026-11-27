# Raport wdrożenia — bezpieczeństwo bota papierowego

Ten raport jest dla właściciela. Bot dalej gra tylko na koncie demo (paper) w Alpaca. Prawdziwych pieniędzy nie rusza. Niczego nie kupowałem.

## Co jest zrobione i gdzie to leży

| Temat | Gdzie |
|---|---|
| Godziny, święta, czas letni, fazy dnia | `gielda_bot/schedule.py`, opis `docs/AUDYT_STRATEGII.md` |
| Zerowy obrót blokuje nowe kupno | `gielda_bot/market.py`, `gielda_bot/runner.py` |
| Baza (Postgres, w testach SQLite) | `gielda_bot/store.py` |
| Bez bazy bot działa po staremu i pisze „tryb bez bazy” | `gielda_bot/runner.py` |
| Numer zlecenia stały (dzień + ETF + strategia) | `gielda_bot/state.py` |
| Powtórka po awarii sieci, bez drugiego zlecenia w ciemno | `gielda_bot/broker.py`, `gielda_bot/orders.py`, opis `docs/ZLECENIA.md` |
| Sprawdzenie stopu po otwarciu | `python -m gielda_bot supervise` |
| Ostrzejsze limity: 1% ryzyka łącznie i brak dźwigni (100%) | `gielda_bot/risk.py`, opis `docs/RYZYKO.md` |
| Wpłaty i wypłaty nie liczą się jako zysk ani strata | `gielda_bot/flows.py` |
| Alerty Telegram i e-mail, puls Healthchecks | `gielda_bot/alerts.py` |
| Log w jednej linii JSON | `gielda_bot/logjson.py` |
| Kopia bazy | `scripts/backup_db.py`, `scripts/restore_db.py` |
| Raport sesji i tygodnia | `gielda_bot/reports.py` |
| Notatki analityczne, bez zleceń | `docs/ai-skills/` |
| Walk-forward i lista gotowości (nie włącza live) | `gielda_bot/walkforward.py`, `gielda_bot/readiness.py`, `docs/WALK_FORWARD.md` |
| Dane GPW (EODHD) | `gielda_bot/eodhd_client.py`, `scripts/probe_gpw.py` |
| Symulator GPW, osobno od USA | `gielda_bot/gpw_sim.py`, `docs/GPW.md` |
| Co zrobić przy alercie | `docs/RUNBOOK.md` |

Strategia RSI(2), lista ETF i 0,25% na transakcję są te same co wcześniej.

## Konflikt 150% i brak dźwigni

W starym kodzie cały portfel może mieć wartość do **150%** kapitału. Nowa zasada mówi: **bez dźwigni**, czyli najwyżej **100%**. Bot stosuje 100%. To jest ciaśniej. Starego 150% nie podnoszę i nie kasuję z kodu — nowe sprawdzenie jest drugie i tylko zmniejsza pozycję. Drugi nowy limit: ryzyko do stopów, razem z kupnami które jeszcze nie weszły, najwyżej **1%** kapitału. Stare 3% zostaje w kodzie, ale 1% jest sprawdzane dodatkowo.

## Testy

Polecenie (z katalogu repozytorium):

```text
python3 -m pytest --override-ini='addopts=' -q --tb=no
```

Wynik z tego wdrożenia:

```text
96 passed in 6.59s
```

Wcześniejsze 36 testów nadal wchodzi w tę liczbę. W `pytest.ini` jest `pythonpath = .`, więc zwykłe `pytest` z katalogu repozytorium też widzi pakiet.

Nie uruchamiałem bota na prawdziwym koncie Alpaca. Testy używają atrap.

## Świeżość kwotowań przed otwarciem

Poprawka po pierwszym ręcznym starcie na Renderze (05:18 UTC, długo przed otwarciem): sam fakt „poza oknem” nie jest błędem. Przed otwarciem nie wymagamy kwotowania z ostatnich 45 minut, bo darmowy IEX o 8:20 zimą często pokazuje wczorajsze zamknięcie. Wymagana zostaje wczorajsza świeca. Opis: `docs/KWOTOWANIA.md`. Po tej poprawce testy: `99 passed`.

## Alpaca jest tylko paper

Dozwolony adres zleceń to wyłącznie `https://paper-api.alpaca.markets`. Inny adres kończy start, zanim poleci jakiekolwiek zlecenie. W logu nie ma kluczy. Historia gita tego repozytorium nie zawiera prawdziwych kluczy (są tylko nazwy zmiennych i zaślepki w testach). Wartości kluczy tu nie podaję.

## GPW: prawdziwe dane czy testowe

**Teraz nie ma prawdziwych danych EODHD.** W środowisku nie było `EODHD_API_KEY`. Testy używają danych oznaczonych jako testowe (`tests/fixtures/gpw_sample.json`, `tests/fixtures/gpw_universe.json` oraz świece budowane w teście). To nie jest skład WIG20. Żywy cron GPW jest wyłączony. EODHD nie jest brokerem. Świeca dzienna nie jest kursem na żywo.

Reguły strategii 1b są już w kodzie (`docs/GPW.md`): breakout 20 sesji, filtr SMA50/SMA200, stop z 10 dołków i 1,5×ATR, odcięcie przy 4×ATR, połowa pozycji przy +1R, potem stop kroczący, wyjście pod SMA200. **Brak limitu czasu (zgodnie z backtestem).** Częściowa realizacja to 50%, bo pliku `engine.py` w repozytorium nie ma i polecenie mówi 50%. Lista indeksu przyjdzie z EODHD, gdy będzie klucz i pole indeksu. Bez tego bot nie zgaduje tickerów.

## Jak zatrzymać nowe transakcje jednym ruchem

Render → usługa `gielda-paper-bot` → Environment → `KILL_SWITCH` ustaw na `1` → zapisz.

Następne uruchomienie nic nie kupi. Stopy, które już leżą na Alpaca, zostają.

## Gdzie widać raport i alert

- Raport poranny: logi Rendera usługi `gielda-paper-bot` (tekst „GIELDA papier”).
- Raport liczbowy po sesji: komenda `python -m gielda_bot report`. Przy ustawionym `GIELDA_REPORT_DIR` powstają pliki Markdown i HTML. Przy `DATABASE_URL` zapisuje się też w bazie. Dysk Rendera jest tymczasowy — plik bez bazy zniknie po restarcie.
- Alert: tylko gdy ustawisz Telegram albo e-mail. Bez tokenów bot milczy i nie przerywa stopów. Ten sam alert nie idzie drugi raz przez 30 minut, jeśli jest baza.
- Puls „czy bot żyje”: Healthchecks.io, osobno od Rendera. Bez `HEALTHCHECKS_PING_URL` pulsu nie ma. Wtedy awaria Rendera gasi i bota, i alarm.

## Co sprawdzić po wdrożeniu (robi to asystent, nie ten program)

1. Zostaw `DRY_RUN` równe `1`.
2. Odpal ręcznie cron `gielda-paper-bot` albo poczekaj na 13:20 UTC w dzień sesji.
3. W logu ma być „GIELDA papier”, adres paper i zdanie o trybie bez bazy (dopóki nie ma `DATABASE_URL`).
4. Na koncie paper w Alpaca nie może przybyć zlecenia, póki `DRY_RUN` to `1`.
5. Dopiero gdy log jest czysty, ustaw `DRY_RUN` na `0`.
6. Nie twórz drugiej usługi z pliku, jeśli ta już działa w innym regionie niż Oregon. Plik ma `oregon`, a żywa usługa mogła powstać ręcznie gdzie indziej.

## Co jeszcze blokuje pełną automatyzację

- Baza Postgres nie jest kupiona. Bez `DATABASE_URL` nie ma trwałej historii, blokady dwóch cronów ani pamięci szczytu po wpłatach. Bot i tak działa w trybie „tylko broker” i czyta wyłącznik z listy `GIELDA_KILL_SWITCH` na Alpaca.
- Nie ma adresu Healthchecks, więc nie ma alarmu spoza Rendera.
- Nie ma tokenu Telegrama ani poczty, więc nie ma wiadomości na telefon.
- Nie ma klucza EODHD, więc GPW nie ma prawdziwych świec ani prawdziwego składu WIG20.
- Reguły 1b są w kodzie, ale cron GPW zostaje wyłączony, dopóki nie ma klucza.
- Dodatkowe crony (nadzór co 15 minut, raport po sesji, GPW) są tylko opisane w `render.paid.yaml` i są wyłączone.
- Stop na giełdzie nie gwarantuje ceny przy luce.
- Lista gotowości do prawdziwych pieniędzy nie jest zaliczona i ten program jej nie włącza. Ewentualny pilotaż 0,05% ryzyka to osobna decyzja właściciela.

## Koszty przygotowanej konfiguracji (nic z tego nie kupiłem)

| Rzecz | Cena, do sprawdzenia w dniu zakupu | Status |
|---|---|---|
| Obecny cron `gielda-paper-bot` | już istnieje, plan `0.5c-512mb`, płatne za czas działania | bez zmiany nazwy |
| Postgres `basic-256mb` | około 6 USD miesięcznie plus około 0,30 USD za GB dysku. Darmowa baza Rendera wygasa. | nie kupować, dopóki właściciel nie powie |
| Dodatkowy cron nadzoru | ten sam typ maszyny, płatne za sekundy, nie za cały miesiąc z góry | wyłączony w `render.paid.yaml` |
| EODHD, pakiet EOD Historical | około 19,99 USD miesięcznie na stronie eodhd.com/pricing. Darmowy próg to 20 zapytań dziennie i rok historii — starczy na jedną próbę pięciu spółek, nie na codzienny symulator. | nie kupować bez decyzji |
| Healthchecks.io | darmowy próg wystarczy na kilka adresów pulsu | konto zakłada właściciel |
| Telegram | darmowy | token z BotFather, nie wklejać do czatu |
| E-mail | istniejąca skrzynka (SMTP) albo Resend | nie zakładałem konta |

## Zmienne do wpisania na Renderze (same nazwy, bez wartości)

Już używane:

- `ALPACA_API_KEY_ID`
- `ALPACA_API_SECRET_KEY`
- `ALPACA_BASE_URL` (zostaw paper, jest w pliku)
- `ALPACA_DATA_FEED`
- `DRY_RUN`
- `KILL_SWITCH`
- `FLATTEN`

Nowe, opcjonalne. Puste = dana funkcja po prostu nie działa, bot papierowy rano nadal wstaje:

- `DATABASE_URL`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASSWORD`
- `ALERT_EMAIL_FROM`
- `ALERT_EMAIL_TO`
- `RESEND_API_KEY`
- `HEALTHCHECKS_PING_URL`
- `EODHD_API_KEY`
- `GIELDA_UNLOCK_CRITICAL` (zostaw `0`; `1` tylko na czas komendy zdjęcia blokady)
- `GIELDA_REPORT_DIR` (opcjonalny katalog plików raportu)

## Jak wdrożyć (robi asystent)

1. Zmerguj pull request do `main`. Nie wrzucaj zmian prosto na `main` z komputera.
2. Render: usługa `gielda-paper-bot` ma się zaktualizować z `main`. Nie zakładaj drugiej usługi o tej samej roli.
3. Nie zmieniaj nazwy crona. Zostaje `gielda-paper-bot`. Harmonogram zostaje `20 13 * * 1-5` (13:20 UTC).
4. `DRY_RUN` zostaw `1` przez pierwsze dni.
5. `KILL_SWITCH` i `FLATTEN` zostaw `0`, chyba że chcesz zatrzymać kupno.
6. `ALPACA_BASE_URL` zostaw `https://paper-api.alpaca.markets`.
7. Nowych zmiennych nie musisz wypełniać w pierwszym dniu. Dopisz je, gdy zdecydujesz się na bazę, alert albo GPW.
8. Pliku `render.paid.yaml` nie wgrywaj jako blueprintu, dopóki nie akceptujesz kosztów.
9. Po wdrożeniu przeczytaj log. Szukaj „GIELDA papier” i braku błędów API.
