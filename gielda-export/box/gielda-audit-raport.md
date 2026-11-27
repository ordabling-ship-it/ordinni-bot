# GIELDA: audyt bota paper (tylko odczyt)

Stan na 23.11.2026, czas polski. Sprawdzona wersja: gałąź `main`, commit `d292b7a`. Niczego nie zmieniałem: bez commitów, bez nowych gałęzi, bez pushy.

## 0. Najważniejsze w skrócie

- **Kluczy w repozytorium nie ma.** Sprawdziłem pliki i całą historię (2 commity), na dwa sposoby: programem gitleaks 8.21.2 i własnym wyszukiwaniem wzorców kluczy Alpaca (`PK…`, `AK…`, `SECRET=…`). Wynik: 0 trafień. Plików `.env` w repozytorium też nie ma.
- **Testy przechodzą: 36 z 36** (`python -m pytest`, Python 3.12, numpy 2.1.3, pandas 2.2.3, requests 2.32.3). Drobna uwaga: samo polecenie `pytest`, bez `python -m`, kończy się błędem „nie znaleziono modułu”. README podaje poprawne polecenie, ale warto to naprawić jedną linijką w `pytest.ini`.
- Bot jest już dość ostrożny. Każde kupno ma stop po stronie brokera, a przy rozjeździe salda bot blokuje wejścia. Wyłącznik 10% zapisuje się na koncie Alpaca. Głównych braków jest pięć: ponowień przy chwilowych błędach API, alertów, trwałego dziennika, sprawdzania stopu tego samego dnia po kupnie i odporności na dwa uruchomienia crona naraz.

## (a) Gdzie co jest

| Co | Plik i funkcja |
|---|---|
| Plik startowy (cron uruchamia `python -m gielda_bot`) | [gielda_bot/__main__.py](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/__main__.py), który woła [main.py: `main()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/main.py#L11). Ten z kolei woła [runner.py: `run_session()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/runner.py#L125) |
| Harmonogram i zmienne Render | [render.yaml](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/render.yaml) |
| Parametry strategii i limity (0,25%, −2%, −5%, −10%) | [gielda_bot/config.py](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/config.py) |
| Odczyt zmiennych środowiskowych (klucze, DRY_RUN, KILL_SWITCH, FLATTEN) | [settings.py: `load_settings()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/settings.py#L44) |
| Budowa zlecenia kupna (OTO ze stopem) | [runner.py: `_plan_entries()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/runner.py#L394) |
| Wysyłka zleceń, anulowanie, przesuwanie stopu | [runner.py: `_execute()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/runner.py#L477), które woła [broker.py: `submit_order()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/broker.py#L94), `cancel_order()` (L97) i `replace_stop()` (L100) |
| Jedyne miejsce połączenia z Alpaca | [broker.py: `_request()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/broker.py#L149) (tylko adres paper, bez przekierowań, limit czasu 30 s) |
| Odtwarzanie stanu i identyfikatory zleceń | [state.py: `reconstruct()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/state.py#L199) i [`make_entry_id()`](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/state.py#L85) |
| Bezpieczniki (tylko paper, lista dozwolonych operacji, stop obowiązkowy) | [gielda_bot/safety.py](https://github.com/ordabling-ship-it/gielda-paper-bot/blob/main/gielda_bot/safety.py) |

Uwaga: `render.yaml` podaje region `oregon`, a usługa została założona ręcznie przez przeglądarkę. Na działanie to nie wpływa, ale plik i rzeczywistość mogą się różnić.

## (b) Jak bot działa dziś, krok po kroku

1. Render uruchamia bota w dni robocze o 13:20 UTC. Bot czyta zmienne i od razu odmawia startu, jeśli adres API nie jest adresem konta paper.
2. Pobiera z Alpaca zegar i kalendarz giełdy. Gdy giełda jest zamknięta (święto albo weekend), kończy pracę i nic nie robi.
3. Sprawdza, czy do otwarcia zostało od 0 do 90 minut. Jeśli nie, nie wysyła żadnego zlecenia.
4. Pobiera z Alpaca saldo, pozycje, wszystkie zlecenia, historię kapitału, listy obserwowanych, świece dzienne z ok. 420 dni i świeże kwotowania 9 ETF-ów.
5. Odtwarza swój stan wyłącznie z historii zleceń na Alpaca, po identyfikatorach `g2aE-/g2aX-/g2aS-`. Z dysku Rendera nic nie czyta.
6. Porównuje: saldo z gotówką i pozycjami, pozycje na koncie z pozycjami ze swoich zleceń, a do tego szuka obcych zleceń. Każda rozbieżność blokuje wejścia i niczego nie zmienia na koncie.
7. Sprawdza limity: 10% od szczytu (wtedy zamyka pozycje i zakłada na koncie znacznik `GIELDA_KILL_SWITCH`), −2% wczoraj, −5% w tym tygodniu, `KILL_SWITCH`, `FLATTEN` oraz wynik po 50 transakcjach.
8. Prowadzi otwarte pozycje: wyjście po sygnale, po czasie albo na progu rentowności. Stop przesuwa tylko w górę, a brakujący stop dokłada.
9. Szuka nowych sygnałów RSI(2) na wczorajszej zamkniętej świecy. Rozmiar liczy z ryzyka 0,25% i sprawdza korelację oraz limity portfela.
10. Wysyła zlecenia. Przy `DRY_RUN=1` tylko je opisuje. Jeśli odpowiedź Alpaca nie pokazuje stopu przy kupnie, zlecenie anuluje.
11. Wypisuje raport i dziennik do logu Rendera. Wynik `0` oznacza, że wszystko jest w porządku, a `1` lub `2`, że trzeba zajrzeć do logu.

## (c) Siedem obszarów: co jest, czego brakuje, ryzyko

**1. Rekoncyliacja, brak duplikatów, stop u brokera**
- **Co jest:** porównanie salda (próg 0,5% albo 1 USD) i pozycji, wykrywanie obcych zleceń i blokada wejść. Kupno idzie jako OTO z doczepionym stopem, sprawdzanym w odpowiedzi od Alpaca. Bot nie dokłada do symbolu, który już trzyma albo ma w zleceniach. Jeśli pozycja nie ma stopu, rano go dokłada.
- **Czego brakuje:**
  - Identyfikator kupna zawiera kwotę ryzyka w centach. Przy dwóch uruchomieniach naraz ryzyko może wyjść inne o grosze, więc i identyfikator będzie inny, a Alpaca nie odrzuci duplikatu.
  - Nie ma sprawdzenia po zakupie tego samego dnia. Kupno realizuje się na otwarciu, a bot sprawdza stop dopiero następnego ranka.
  - Rekoncyliacja porównuje Alpaca z Alpaca, bo nie ma osobnego dziennika bota.
- **Ryzyko:** średnie. Przy podwójnym starcie crona może powstać druga pozycja. Jeśli Alpaca odrzuci nogę stop po zakupie, pozycja może stać bez stopu przez całą sesję.

**2. Trwały stan wyłącznika i limitów**
- **Co jest:** obsunięcie i limity liczone z historii kapitału Alpaca, czyli z oficjalnego equity. Wyłącznik 10% to lista obserwowanych `GIELDA_KILL_SWITCH` na koncie: bot jej nigdy nie kasuje, zdejmuje się ją tylko ręcznie. Dysk Rendera nie jest potrzebny.
- **Ocena:** **dla konta paper to wystarcza**, bo stan trzyma broker, który i tak jest źródłem prawdy. Baza danych byłaby drugim źródłem, które może się z nim rozjechać.
- **Czego brakuje:** historii decyzji, czyli dlaczego bot zrobił to, co zrobił (to obszar 5). Bot też nie kontroluje, że lista-wyłącznik wciąż istnieje, gdy ktoś ją przypadkiem skasuje. Za to szczyt kapitału jest liczony od nowa, więc obsunięcie i tak wróci.
- **Ryzyko:** niskie. Postgres nie jest potrzebny do samego wyłącznika. Ma sens dopiero jako trwały dziennik.

**3. Kalendarz, zegar, świece, godzina**
- **Co jest:** zegar i kalendarz Alpaca (święta), okno 90 minut przed otwarciem i wyłącznie świece zamknięte przed dzisiejszą sesją. Gdy brakuje wczorajszej świecy albo kwotowanie jest starsze niż 45 minut, bot nie wchodzi.
- **Godzina, sprawdzone:** NYSE otwiera się o 9:30 czasu nowojorskiego. Latem (EDT, UTC−4) to 13:30 UTC, więc start o 13:20 UTC wypada 10 minut przed otwarciem. Zimą (EST, UTC−5) otwarcie jest o 14:30 UTC, czyli 70 minut po starcie. Dziś, 23.11, obowiązuje czas zimowy, więc 70 minut. Skrócone sesje nie przeszkadzają, bo bot działa przed otwarciem.
- **Typ zlecenia przy otwarciu:** rynkowe, ważne do odwołania (`gtc`), w klasie OTO ze stopem. Wykona się na pierwszej transakcji po otwarciu, a nie w aukcji otwarcia, bo Alpaca nie pozwala dołączyć stopu do zlecenia `opg`.
- **Czego brakuje:** sprawdzenia wolumenu (zerowy wolumen nie blokuje). Latem jest tylko 10 minut zapasu, więc jeśli Render opóźni start, dzień przepada. To bezpieczne, ale bez alertu nikt się nie dowie.
- **Ryzyko:** niskie do średniego. Darmowe dane IEX mogą dawać trochę inne świece niż backtest.

**4. Odporność na błędy API**
- **Co jest:** limit czasu 30 s, każdy błąd zatrzymuje wejścia, klucze są wycinane z komunikatów, a przekierowania są blokowane.
- **Czego brakuje:**
  - Nie ma ponowień ani rozróżnienia 429 (za dużo zapytań), 4xx (nasz błąd) i 5xx (awaria Alpaca). Jedna chwilowa czkawka sieci oznacza stracony dzień.
  - Gdy przy wysyłce zlecenia skończy się czas oczekiwania, bot nie sprawdza, czy zlecenie jednak doszło. Nie pyta Alpaca o nie po identyfikatorze.
- **Ryzyko:** średnie. Głównie chodzi o utracone dni i niejasny stan po błędzie wysyłki.

**5. Logowanie**
- **Co jest:** czytelny raport po polsku i tabela dziennika w logu Rendera, bez kluczy.
- **Czego brakuje:** zapisów w formacie JSON i trwałego miejsca na nie. Render przechowuje logi tylko przez ograniczony czas (zależy od planu; do potwierdzenia), więc historia decyzji przepadnie.
- **Ryzyko:** średnie. Bez historii nie da się porównać wyników z backtestem ani wyjaśnić błędu sprzed miesiąca.

**6. Monitoring i alerty**
- **Co jest:** tylko kod wyjścia 1 lub 2 i status „failed” w panelu Rendera.
- **Czego brakuje:** sygnału „bot żyje” (dead-man's switch), który alarmuje, gdy cron się nie uruchomi, oraz powiadomień na Telegram lub e-mail.
- **Ryzyko:** **wysokie.** Dziś o każdym problemie dowiesz się tylko wtedy, gdy sam zajrzysz do logów.

**7. Testy i instrukcja awaryjna**
- **Co jest:** 36 testów, w tym tryb DRY_RUN, wyłącznik 10% (zamyka pozycje, zostawia znacznik i działa nawet po odrobieniu strat), dzienny limit −2%, odmowa API rzeczywistego, brak stopu, nieświeże ceny i rozjazd salda.
- **Czego brakuje:** pełnego testu całego przebiegu dla tygodniowego limitu −5% (dziś jest tylko test funkcji). Brakuje też testów ponowień i alertów oraz instrukcji „co robić przy alarmie X”. README opisuje tylko wyłączanie bota.
- **Ryzyko:** niskie.

## (d) Plan: małe kroki, jeden commit na zadanie, gałąź `bezpieczenstwo-paper`

Każdy krok cofa się poleceniem `git revert <commit>`. Na Render trafia dopiero po scaleniu z `main`, a scalenie wymaga Twojej zgody. Każdy krok sprawdza się poleceniem `python -m pytest`, a po wdrożeniu jednym uruchomieniem z `DRY_RUN=1`. Logika sygnałów i limity ryzyka zostają bez zmian.

1. **Poprawka testów** (`pytest.ini`, dodanie `pythonpath = .`). Dzięki temu samo `pytest` działa i każdy może łatwo uruchomić testy.
2. **Jednoznaczny identyfikator kupna i ochrona przed podwójnym startem.** Identyfikator składa się z daty, symbolu i strategii, a ryzyko zapisujemy osobno, żeby Alpaca sama odrzuciła duplikat. Test: dwa uruchomienia na niby-koncie dają jedno zlecenie.
3. **Sprawdzenie stopu po zakupie.** Krótkie, drugie uruchomienie crona ok. 15–30 minut po otwarciu sprawdza, czy każda pozycja ma stop. Jeśli nie ma, dokłada go, a gdy to się nie uda, zamyka pozycję. Bez tego pozycja może być bez ochrony przez cały dzień. Test: symulacja pozycji bez stopu.
4. **Ponowienia przy błędach API.** Do 3 prób z rosnącą przerwą przy 429 i 5xx, bez ponawiania przy 4xx. Przed ponowieniem wysyłki bot pyta Alpaca o zlecenie po tym samym identyfikatorze. Test: atrapa API zwraca 503, potem 200, i wychodzi jedno zlecenie.
5. **Brak handlu przy dziurawych danych.** Świeca z zerowym wolumenem albo bez ceny blokuje wejścia w danym dniu, bo sygnał z niepełnych danych jest niewiarygodny. Test na takiej świecy.
6. **Alerty i sygnał „żyję”.** Ping do Healthchecks.io po udanym przebiegu, a komunikat na Telegram lub e-mail przy: błędzie API, rozjeździe salda, braku stopu, wyłączniku, odrzuconym zleceniu i ominiętym oknie. Adresy trafiają wyłącznie do zmiennych Rendera. Test z atrapą wysyłki.
7. **Dziennik JSON.** Jeden wiersz JSON na decyzję: sygnał, RSI, cena, rozmiar, powód odrzucenia i odpowiedź API (bez kluczy). Na początek idzie do logu, a do bazy dopiero po Twojej decyzji (pytanie 2). Test: każdy wiersz da się odczytać jako JSON i nie zawiera kluczy.
8. **Testy limitów i instrukcja awaryjna.** Pełne testy przebiegu dla −2%, −5% i −10% (bot ma się zatrzymać) oraz plik `RUNBOOK.md` po polsku: co robić przy każdym alarmie.
9. **Lista zmiennych dla Rendera i instrukcja wdrożenia.** Same nazwy, bez wartości, na przykład `HEALTHCHECK_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` albo `ALERT_EMAIL_*`, oraz kroki wdrożenia.

## (e) Pytania, na które tylko Ty możesz odpowiedzieć

1. **Alerty:** Telegram (najszybszy; trzeba założyć bota w @BotFather i podać ID czatu przez zmienne Rendera) czy e-mail (wtedy na jaki adres i przez jaką usługę wysyłki)?
2. **Baza na Renderze:** płacić za Render Postgres (najmniejszy płatny plan to ok. 6–7 USD miesięcznie, do potwierdzenia w cenniku; darmowa baza wygasa po ok. 30 dniach)? Moja rada: na razie nie. Stan i tak trzyma Alpaca, a dziennik JSON może zacząć od logów.
3. **Healthchecks.io:** czy założysz darmowe konto i wkleisz adres pingu w zmienne Rendera, czy mam to zrobić ja przez przeglądarkę na mojej skrzynce?
4. **Drugie uruchomienie crona po otwarciu (krok 3):** zgadzasz się? To drugi cron, więc mały dodatkowy koszt na Renderze.
5. **Kiedy `DRY_RUN=0`:** przed tymi zmianami (bot jest już dziś ostrożny) czy dopiero po krokach 2–6?
6. **Dane SIP (płatne) czy IEX (darmowe)?** IEX może dawać nieco inne świece niż backtest.
