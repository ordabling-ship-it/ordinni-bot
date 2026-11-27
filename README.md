# Bot papierowy GIELDA

Ten program sam gra **na koncie demo (paper) w Alpaca** jedną strategię: **2a, powrót do średniej RSI(2) na ETF-ach**. Nie rusza prawdziwych pieniędzy. Nie trzeba umieć programować, żeby go uruchomić i wyłączyć.

Raz na dobę, w dni sesyjne, czyta wczorajszą świecę, liczy sygnał i — jeśli zasady na to pozwalają — zostawia zlecenie na dzisiejsze otwarcie giełdy w USA. Po każdym uruchomieniu wypisuje raport. Ten raport widać w logach Rendera.

Liczby z testu historycznego 2018–2026 (koszty wliczone): 535 transakcji, skuteczność 64,9%, expectancy **+0,055R**, największe obsunięcie 4,7%. Ostatnie 12 miesięcy, których bot „nie widział” przy budowie reguł: **+0,037R**. To jest jedyna strategia z tego przeglądu, która została na plusie także w tym okresie.

## Jak go wyłączyć

Wystarczy jedna z tych dróg. Nie trzeba niczego kasować w kodzie.

1. **Zatrzymać nowe wejścia, zostawić ochronę pozycji.**  
   Render → usługa `gielda-paper-bot` → **Environment** → `KILL_SWITCH` ustaw na `1` → zapisz.  
   Następnego ranka bot nic nie kupi. Stop-lossy, które już leżą na Alpaca, zostają i dalej chronią otwarte ETF-y.

2. **Wyłączyć bota całkowicie.**  
   Render → usługa `gielda-paper-bot` → **Suspend** (wstrzymaj).  
   Cron przestaje startować. Zlecenia stop, które już są na koncie paper, **nie znikają same**. Żeby je zdjąć, zrób to ręcznie w panelu Alpaca (Paper → Positions / Orders).

3. **Zamknąć to, co bot trzyma.**  
   Ustaw `FLATTEN` na `1` (i zostaw cron włączony). Najbliższego ranka bot sprzeda pozycje tej strategii na otwarciu i nie otworzy nowych.  
   Gdy pozycje znikną, **ustaw `FLATTEN` z powrotem na `0`**. Inaczej każdego kolejnego ranka bot będzie zamykał to, co ewentualnie jeszcze trzyma.

Dopóki `DRY_RUN` jest równe `1`, bot i tak tylko liczy i pisze w logu, czego by dotknął. Nic nie wysyła.

### Wyłącznik po dużej stracie

Gdy kapitał spadnie o **10% od swojego szczytu**, bot sam:

- zamyka pozycje tej strategii na najbliższym otwarciu,
- przestaje otwierać cokolwiek,
- zakłada na koncie paper listę obserwowanych o nazwie `GIELDA_KILL_SWITCH`,
- pisze w logu, że trzeba to zgłosić.

Tej listy **sam nie kasuje**. Nawet jeśli kapitał później wróci, bot nie wznowi gry, dopóki lista istnieje. Najpierw przeczytaj raport. Dopiero potem, jeśli świadomie chcesz grać dalej: w Alpaca (konto **Paper**) usuń listę `GIELDA_KILL_SWITCH` i zostaw `KILL_SWITCH` równe `0`.

## Co dokładnie gra

Tylko **kupno** (bez krótkiej sprzedaży) tych ETF-ów: SPY, QQQ, IWM, DIA, GLD, TLT, XLK, XLF, XLE.

Reguła jest ta sama co w teście historycznym:

- patrzy na **zamkniętą** świecę dzienną,
- kupuje, gdy cena jest nad średnią z 200 dni **i** RSI z 2 dni spadło poniżej 10 (mocny, krótki zjazd w trendzie wzrostowym),
- stop od razu: cena zamknięcia minus 2,5 raza ATR(14),
- wychodzi, gdy cena zamknie się nad średnią z 5 dni, albo po 10 sesjach, albo gdy zadziała stop,
- po ruchu o wielkość ryzyka (1R) stop wędruje na próg rentowności (z zapasem na koszt 0,03% na stronę).

Gdy tego samego ranka jest kilka sygnałów, pierwsze biorą te najbardziej „wyprzedane”. ETF-y, które chodzą prawie tak samo (korelacja powyżej 0,7), nie wchodzą wszystkie naraz: przy dwóch już podobnych bot odpuszcza kolejny.

Nie ma stałego zlecenia take-profit. W teście historycznym ta strategia zarabiała małe R (średni zysk około 0,41R) i to jest w porządku — zasady pozwalają zejść poniżej 1:1,5, gdy backtest to uzasadnia. Kolumna TP w dzienniku to poziom średniej z 5 dni, **nie** osobne zlecenie.

## Kiedy się uruchamia i dlaczego o tej godzinie

Backtest liczy sygnał na **zamknięciu dnia** i wchodzi po cenie **otwarcia następnego dnia**. Dlatego bot startuje **raz, przed otwarciem Nowego Jorku**, a nie po sesji i nie w jej trakcie.

Render liczy cron w UTC. Harmonogram to `20 13 * * 1-5`, czyli **13:20 UTC od poniedziałku do piątku**:

- latem (czas wschodni UTC−4) jest wtedy **9:20** w Nowym Jorku, około 10 minut przed otwarciem,
- zimą (UTC−5) jest wtedy **8:20**, około 70 minut przed otwarciem.

W obu porach roku giełda jest jeszcze zamknięta, a wczorajsza świeca dzienna jest już gotowa. Bot sprawdza kwotowanie, liczy wielkość pozycji i zostawia zlecenie rynkowe, które Alpaca trzyma do otwarcia. Stop powstaje razem z kupnem (zlecenie OTO). Alpaca nie pozwala doczepić stopu do zlecenia typu „tylko na otwarcie” (opg), więc używamy zlecenia ważnego do odwołania, złożonego przy zamkniętym rynku: wykonuje się na najbliższym otwarciu i w tej samej chwili uzbraja stop.

Święta giełdy w USA bot pomija. Pyta o nie kalendarz Alpaca, nie zgaduje. W weekend cron w ogóle nie startuje.

Jeśli ktoś uruchomi program o innej godzinie (giełda już otwarta albo do otwarcia zostały ponad 90 minut), bot **nic nie wyśle** i napisze, że jest poza oknem. Inaczej kupiłby w środku dnia, a test historyczny wchodzi na otwarciu.

## Co robi jednego ranka

1. Sprawdza, że adres API to dokładnie `https://paper-api.alpaca.markets`. Inny adres = koniec, bez ani jednego połączenia transakcyjnego.
2. Sprawdza zegar i kalendarz. Święto = krótki komunikat i wyjście.
3. Czyta kapitał, pozycje, zlecenia i historię kapitału z Alpaca. Stan (otwarte sztuki, seria strat, wyłącznik) składa z tego, co jest na koncie, po znacznikach w numerach zleceń `g2aE-…` / `g2aX-…`. Na dysku Rendera nic nie trzyma — cron i tak ma pusty dysk przy każdym starcie.
4. Porównuje „to, co wynika ze zleceń bota” z tym, co pokazuje konto. Rozjazd, błąd API albo nieświeże kwotowanie = **żadnych nowych kupien** i opis w raporcie.
5. Pilnuje otwartych pozycji: wyjście po średniej z 5 dni, wyjście po 10 sesjach, przesunięcie stopu po 1R, domknięcie brakującego stopu.
6. Jeśli wolno — składa nowe kupna ze stopem, od najwyższego priorytetu, aż skończy się limit pozycji albo ryzyka.
7. Wypisuje dziennik i krótkie podsumowanie tygodnia.

Drugie uruchomienie tego samego ranka nie dokłada drugiej pozycji w tym samym ETF: zlecenie z tego dnia już tam jest.

## Zabezpieczenia (siedzą w kodzie, nie w dobrej woli)

| Reguła | Wartość |
|---|---|
| Ryzyko jednej transakcji | 0,25% kapitału. Po 3 stratach z rzędu przez 5 kolejnych wejść spada do 0,125%. Nigdy nie rośnie. |
| Stop | Każde kupno jest OTO ze stopem. Jeśli giełda przyjmie kupno bez stopu, bot cofa to zlecenie. |
| Pozycje naraz | najwyżej 8 |
| Otwarte ryzyko naraz | najwyżej 3% kapitału (pozycja ze stopem na progu rentowności liczy się jako 0) |
| Jeden ETF | najwyżej 25% kapitału |
| Wszystko naraz | najwyżej 150% kapitału |
| Korelacja | nie dokłada, gdy już 2 otwarte pozycje są z nim skorelowane powyżej 0,7 |
| Strata dnia | 2% lub więcej na zamknięciu → następnego ranka bez nowych wejść |
| Strata tygodnia | 5% od początku tygodnia → bez nowych wejść do końca tego tygodnia |
| Obsunięcie od szczytu | 10% → zamknięcie i trwałe wyłączenie |
| 50 transakcji na minusie | średnia R ≤ 0 po 50 zamknięciach → strategia się wyłącza |
| Świeżość cen | kwotowanie starsze niż 45 minut albo wczorajsza świeca nie dotarła → bez nowych wejść |
| Dokładanie do stratnej pozycji | zakazane. Drugi raz tego samego ETF-a, dopóki pierwsza sztuka żyje, nie kupuje. |
| Ułamki akcji | nie. Tylko całe sztuki, jak w teście. |

Konto paper powinno być **puste i tylko dla tego bota**. Wpłata, wypłata albo ręczna transakcja zmienia kapitał i pozycje. Bot uzna to za rozjazd albo za fałszywy szczyt i przestanie otwierać nowe rzeczy. To jest celowe.

## Czego ten bot nie zrobi

- Nie zadzwoni na `https://api.alpaca.markets` (prawdziwe konto). Dane rynkowe czyta z osobnego, tylko-do-odczytu adresu danych Alpaca. Zlecenia idą wyłącznie na paper.
- Nie zrobi przelewu, nie podepnie konta bankowego, nie zmieni ustawień konta.
- Nie sprzeda krótko.
- Nie zwiększy stawki po stracie i nie uśredni stratnej pozycji.
- Nie zapisze klucza API w logu. Klucze są tylko w zmiennych środowiskowych Rendera.

Klucze wpisujesz w panelu Rendera. Nie wklejaj ich do czatu, do pliku w repozytorium ani do README.

## Jak to postawić na Renderze

### 1. Konto paper w Alpaca

1. Załóż konto na [alpaca.markets](https://alpaca.markets).
2. Wejdź w **Paper Trading**, nie w Live.
3. Wygeneruj klucze API paper: **Key** i **Secret**. Secret pokazuje się raz — skopiuj go od razu do menedżera haseł.
4. Zostaw to konto puste. Nie mieszaj na nim ręcznych zagrań.

### 2. Wdrożenie z tego repozytorium

W Renderze: **New → Blueprint** i wskaż to repozytorium. Plik `render.yaml` opisuje crona `gielda-paper-bot`.

Render zapyta o wartości z `sync: false`. Wpisz dokładnie tak:

| Zmienna | Co wpisać na start |
|---|---|
| `ALPACA_API_KEY_ID` | klucz paper (Key) |
| `ALPACA_API_SECRET_KEY` | sekret paper (Secret) |
| `DRY_RUN` | `1` |
| `KILL_SWITCH` | `0` |
| `FLATTEN` | `0` |

`ALPACA_BASE_URL` jest już wpisane jako `https://paper-api.alpaca.markets`. Nie zmieniaj tego. Inny adres bot odrzuci i nie wystartuje.

Plan maszyny to mały cron (`0.5c-512mb`). Region: Oregon. Godzina jest w pliku i jest w UTC, nie w czasie polskim.

### 3. Pierwsze dni tylko na sucho

Przy `DRY_RUN=1` każdego ranka (albo po ręcznym **Trigger Run** w dzień sesyjny, w oknie przed otwarciem) w logu zobaczysz sygnały i zdanie `DRY-RUN`. Zleceń na Alpaca nie będzie.

Gdy raport wygląda sensownie (jest data, kapitał, dziennik, brak błędów API), ustaw `DRY_RUN` na `0`. Od następnego uruchomienia bot może składać zlecenia **na paperze**.

Logi: Render → `gielda-paper-bot` → **Logs**. Szukaj bloku `GIELDA papier`.

## Jak czytać raport

Na górze jest data sesji nowojorskiej, tryb (DRY-RUN albo PAPER), kapitał, szczyt, obsunięcie i czy nowe wejścia są dozwolone.

Potem dziennik, jeden wiersz na zdarzenie:

```
date,instrument,direction,reason,entry,SL,TP,RR,qty,risk_USD,risk_pct,result_R
```

- `reason` — `entry` (nowe kupno), `open` (pozycja, która już żyje), `signal_exit` (średnia z 5 dni), `time` (minęło 10 sesji), `stop` / `stop_be` (stop albo próg rentowności), `dd_kill` (wyłącznik 10%).
- `TP` — poziom średniej z 5 dni. To nie jest zlecenie sprzedaży po tej cenie.
- `RR` — ile średnia z 5 dni jest oddalona od wejścia, w jednostkach ryzyka. Bywa małe albo ujemne. To opis, nie obietnica.
- `risk_pct` — procent kapitału. `0.250` oznacza 0,25%.
- `result_R` — wynik w jednostkach ryzyka. Przy nowym wejściu jest pusty. Przy pozycji `open` jest to wynik na tę chwilę. Po zamknięciu jest wynikiem końcowym.

Niżej jest podsumowanie tygodnia ostatniej zakończonej sesji: liczba transakcji, skuteczność, średnie R, expectancy, obsunięcie w tym oknie i jedna uwaga. Uwaga jest stała: **nie podnoś ryzyka powyżej 0,25%**, dopóki na papierze nie zbierze się 50 transakcji z dodatnią średnią, obsunięciem poniżej 6% i nowym szczytem. Bot sam stawki nie podniesie.

## Różnice wobec testu historycznego

Test oglądał cały dzień naraz i potrafił przesunąć stop na próg rentowności w trakcie tej samej świecy. Ten bot jest uruchamiany raz dziennie, więc:

- stop początkowy jest na giełdzie od chwili kupna,
- przesunięcie na próg rentowności dzieje się **następnego ranka**, gdy widać już całą wczorajszą świecę,
- jeśli ta świeca i doszła do +1R, i wróciła na próg, bot zamyka pozycję na kolejnym otwarciu (w teście zamknęłaby się tego samego dnia).

Wielkość pozycji liczy z kwotowania tuż przed otwarciem, z tym samym zapasem 0,03% co test, i zaokrągla w dół do całych sztuk. Prawdziwe otwarcie może być odrobinę inne. Luka, przez którą cena jest już za stopem, jest pomijana — tak samo jak w teście.

Domyślne dane to darmowy strumień IEX. Jeśli w logu często jest „kwotowania są nieświeże”, a masz płatne dane SIP, ustaw `ALPACA_DATA_FEED` na `sip`. Bez tego zostaw `iex`.

Wynik R na papierze liczy się z prawdziwych cen wykonania. W teście od każdej strony odejmowane było jeszcze 0,03% poślizgu, więc liczby nie będą kopią raportu co do grosza.

## Bezpieczeństwo po rozbudowie

Szczegóły po polsku, bez żargonu:

- `docs/RAPORT_WDROZENIA.md` — co doszło, testy, koszty, lista nazw zmiennych, jak wdrożyć
- `docs/RUNBOOK.md` — co zrobić przy każdym alercie
- `docs/RYZYKO.md` — limity, w tym ciaśniejsze 1% i brak dźwigni
- `docs/ZLECENIA.md` — numery zleceń i stopy
- `docs/GPW.md` — osobny symulator warszawski, wyłączony bez klucza danych

Nowe kupna zatrzymuje się tak samo jak wcześniej: `KILL_SWITCH` ustaw na `1`.

## Testy

Bez kluczy, na niby-koncie:

```bash
pip install -r requirements.txt pytest
python3 -m pytest
```

Testy sprawdzają między innymi: odmowę prawdziwego API, brak kluczy w komunikacie błędu, stop przy każdym kupnie, 0,25% ryzyka, brak dokładania do pozycji, blokadę przy nieświeżej cenie, błędzie API i rozjeździe salda, wyłącznik 10% oraz tryb `DRY_RUN`.
