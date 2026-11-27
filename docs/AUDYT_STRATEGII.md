# Audyt strategii i harmonogramu

Ten opis jest dla właściciela. Wynika z kodu, który jest w tym repozytorium (`gielda_bot`, README) oraz ze skrótu w README. Plików `ZASADY.md`, `results.md` i silnika `engine.py` **w tym repozytorium nie ma**. Nie dopisuję reguł, których tu nie widać. Jeśli jakiejś reguły brakuje, bot nie wymyśla jej sam: przy danych GPW brak jawnego wyjścia, stopu i maksymalnego czasu trzymania **blokuje nowe symulowane wejścia**.

## Co bot robi na ETF-ach w USA

Strategia nazywa się **2a, powrót do średniej RSI(2)**, tylko kupno (bez krótkiej sprzedaży).

Lista ETF-ów, dokładnie ta z kodu: SPY, QQQ, IWM, DIA, GLD, TLT, XLK, XLF, XLE.

| Pytanie | Odpowiedź z kodu |
|---|---|
| Która świeca | Ostatnia **zamknięta** świeca dzienna. Dziś, dopóki sesja nie jest zamknięta, nie wchodzi do rachunku. |
| Kiedy powstaje sygnał | Na zamknięciu dnia. RSI(2) i średnie liczone są z tych zamkniętych świec. RSI używa wygładzania Wildera, tak jak test historyczny. |
| Warunek kupna | Cena zamknięcia jest nad średnią z 200 dni **oraz** RSI(2) spadło poniżej 10. |
| Kiedy wchodzi | Na otwarciu **następnej** sesji, nie na zamknięciu dnia sygnału. |
| Typ zlecenia | Rynkowe, ważne do odwołania (GTC), z dołączonym stopem (klasa OTO). To nie jest zlecenie „tylko na otwarcie” (opg). Alpaca nie pozwala doczepić stopu do opg. Złożone przy zamkniętym rynku czeka na najbliższe otwarcie i wtedy uzbraja stop. |
| Stop na starcie | Zamknięcie dnia sygnału minus 2,5 raza ATR(14). |
| Wyjście | Zamknięcie nad średnią z 5 dni (sprzedaż na kolejnym otwarciu), albo po 10 pełnych sesjach, albo gdy zadziała stop. |
| Po zysku 1R | Stop wędruje na próg rentowności (z zapasem 0,03% na stronę). Bot widzi to dopiero następnego ranka, bo cron jest raz dziennie. Świeca, która i doszła do 1R, i wróciła na próg, jest zamykana na kolejnym otwarciu. |
| Ile naraz | Najwyżej 8 pozycji. Jeden ETF najwyżej 25% kapitału. Suma ryzyka otwartych pozycji najwyżej 3% kapitału (tak jest w obecnym kodzie). Wszystko naraz najwyżej 150% kapitału (to jest w kodzie; nowy, ostrzejszy limit 100% dochodzi osobno, bo ma nie być dźwigni). |
| Korelacja | Nie dokłada trzeciego ETF-a, gdy dwa już otwarte chodzą z nim prawie tak samo (korelacja powyżej 0,7, okno 60 dni). |
| Kolejność sygnałów | Najpierw te najbardziej wyprzedane (niższy RSI). |
| Seria strat | Po 3 stratach z rzędu ryzyko spada do połowy (0,125%) na 5 kolejnych wejść. Nigdy nie rośnie powyżej 0,25%. |
| Strata dnia | 2% lub więcej na zamkniętym dniu: następnego ranka bez nowych wejść. |
| Strata tygodnia | 5% od początku tygodnia: bez nowych wejść do końca tego tygodnia. |
| Obsunięcie 10% | Zamknięcie pozycji tej strategii i trwałe wyłączenie. Znacznik to lista `GIELDA_KILL_SWITCH` na koncie paper. Bot jej sam nie kasuje. |
| 50 transakcji na minusie | Średnie R ≤ 0 po 50 zamknięciach wyłącza strategię. |
| Świeżość | Przed otwarciem liczy się wczorajsza świeca dzienna (musi być, z obrotem). Kwotowanie może być z tej poprzedniej sesji albo z pre-marketu — darmowy IEX o 8:20 zimą często nie ma druku z ostatnich 45 minut. Kwotowanie sprzed dwóch sesji blokuje wejścia. Szczegóły: `docs/KWOTOWANIA.md`. |
| Dokładanie | Zakazane, dopóki ten ETF jest otwarty albo ma już zlecenie. |
| Ułamki | Zakazane. Tylko całe sztuki. |
| Koszt w teście | 0,03% na stronę, wliczone w wielkość pozycji. |

Czego kod **nie** mówi, więc tego nie dopisuję jako faktu: osobnego zlecenia take-profit nie ma. Kolumna TP w dzienniku to poziom średniej z 5 dni, nie zlecenie.

## Godzina 13:20 UTC

Render liczy cron w UTC. Harmonogram porannego crona zostaje `20 13 * * 1-5`.

- Latem (EDT, UTC−4) 13:20 UTC to **9:20** w Nowym Jorku, około **10 minut** przed otwarciem o 9:30.
- Zimą (EST, UTC−5) 13:20 UTC to **8:20** w Nowym Jorku, około **70 minut** przed otwarciem.

W obu porach roku giełda jest zamknięta, a wczorajsza świeca jest już zamknięta. Bot **nie** zostawia zlecenia opg. Zostawia zlecenie rynkowe GTC ze stopem, które Alpaca trzyma do otwarcia.

Święta biorą się z kalendarza Alpaca, nie z zgadywania. Weekendy cron w ogóle nie startuje. Dzień skrócony (zamknięcie wcześniej niż 16:00 czasu Nowego Jorku, zwykle 13:00) nadal otwiera się o 9:30, więc poranne okno jest dobre. Bot pisze w raporcie, że dzień jest skrócony. Czas letni i zimowy liczy strefa `America/New_York`.

Jeśli ktoś uruchomi fazę execute, gdy do otwarcia jest więcej niż 90 minut albo giełda już otwarta, bot **nie wyśle** zlecenia. Inaczej kupiłby w złym momencie względem testu historycznego.

## Osobne fazy

| Polecenie | Po co | Czy składa zlecenia |
|---|---|---|
| `python -m gielda_bot` albo `python -m gielda_bot execute` | Poranny cron. Sygnał i zlecenia na otwarcie. | Tak, tylko w oknie przed otwarciem i tylko gdy `DRY_RUN` nie jest włączone. |
| `python -m gielda_bot prep` | Przygotowanie danych: czy świece i kwotowania są świeże. | Nie. |
| `python -m gielda_bot supervise` | W trakcie sesji sprawdza, czy każda pozycja ma stop. Najważniejsze okno to 15–40 minut po otwarciu. | Nie otwiera nowych pozycji. Może dołożyć brakujący stop, gdy `DRY_RUN` jest wyłączone. |
| `python -m gielda_bot report` | Odczyt po sesji: kapitał, gotówka, pozycje, czy stop jest. | Nie. |

Poranny cron na Renderze zostaje przy `python -m gielda_bot`. Dodatkowe fazy są przygotowane, ale **nie są włączone** jako płatne crony. Opis kosztów jest w raporcie wdrożenia.

## Czego ten audyt nie zmienia

Wzory RSI, ATR i średnich zostają. Lista ETF-ów zostaje. Limit 0,25% na transakcję zostaje. Bot dalej działa tylko na `https://paper-api.alpaca.markets`.
