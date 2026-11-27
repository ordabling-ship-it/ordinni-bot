# Symulator GPW — strategia 1b

Osobny portfel w złotych. Start: 100 000 PLN. Nie wysyła zleceń do Alpaca. EODHD jest źródłem danych na koniec dnia, nie brokerem i nie kursem na żywo.

Reguły są przepisane z backtestu `trend(entry='breakout')` i `TREND_MGMT`. W tym repozytorium nie ma pliku `engine.py`. Częściowa realizacja to **50% sztuk**. Tak jest w poleceniu. Silnika, który mógłby podać inny ułamek, tu nie ma.

## Sygnał (tylko kupno)

Liczone na zamkniętej świecy, na serii **adjusted**. Kupno i sprzedaż idą po cenie **raw** następnej sesji, gdy sygnał już jest znany.

- ATR to 14 okresów, tak samo wygładzany jak w bocie USA (Wilder).
- Średnie: SMA50 i SMA200 z ceny zamknięcia.
- Filtr trendu: zamknięcie powyżej SMA200 **oraz** SMA50 powyżej SMA200.
- Wejście: zamknięcie dnia t jest wyższe niż najwyższy high z poprzednich 20 sesji, bez dnia t. To jest `High.rolling(20).max().shift(1)`.
- Stop początkowy: mniejsza z dwóch liczb — najniższy low z 10 sesji (razem z dniem t) minus 0,2×ATR, albo zamknięcie minus 1,5×ATR.
- Jeśli odległość od zamknięcia do tego stopu jest większa niż 4×ATR, sygnał odpada.
- Gdy nie ma miejsca na wszystkie sygnały, pierwszy wchodzi ten z większą wartością bezwzględną zmiany z 126 dni.

## Prowadzenie pozycji

- Przy +1R sprzedajemy 50% sztuk (w dół, do całych akcji; jedna sztuka się nie dzieli) i stop reszty idzie na cenę wejścia.
- Potem stop kroczący: najwyższe zamknięcie z 22 sesji minus 3×ATR. Stop może tylko iść w górę, nigdy w dół.
- Wyjście także wtedy, gdy zamknięcie spadnie pod SMA200. Sprzedaż jest na otwarciu **następnej** sesji.
- **Brak limitu czasu (zgodnie z backtestem).** Pozycja może trwać dłużej niż 10 sesji.

Jeśli w jednej świecy cena dotyka i stopu, i poziomu +1R, bierzemy stop na całość. Nie wiadomo, co było pierwsze, więc bierzemy gorszy wynik.

## Koszty, luka, ryzyko

Prowizja 0,44% wartości przy kupnie i przy sprzedaży. Poślizg 0,10% na stronę, w stresie 0,25%. Spreadu nie doliczamy drugi raz.

Jedna sztuka, której ryzyko nie mieści się w 0,25% kapitału, odpada. Otwarcie bliżej niż 1% od stopu też odpada (luka). Luka przez stop jest sprzedawana po gorszej cenie otwarcia, nie po poziomie stopu.

Limity jak w USA: strata dnia 2%, strata tygodnia 5%, obsunięcie 10% od szczytu wyłącza nowe wejścia. Portfel nie używa dźwigni (najwyżej 100% kapitału) i nie dokłada, gdy otwarte ryzyko do stopów przekracza 1%. Najwyżej 8 pozycji naraz, tak jak w bocie USA — plik silnika GPW tego limitu tu nie zawiera, więc bierzemy ten sam sufit, który już zmniejsza ryzyko.

Udział w obrocie najwyżej 10% wolumenu dnia. Brak serii adjusted blokuje sygnał. Brak obrotu (zero) nie daje fillu.

## Uniwersum

WIG20 plus płynny mWIG40. Lista ma przyjść z EODHD (giełda WAR), gdy jest klucz. Sama lista wszystkich spółek z Warszawy nie mówi, kto jest w indeksie. Bot **nie zgaduje** tickerów. Dopóki odpowiedź API nie ma pola indeksu, symulator na żywo nie wybiera spółek sam.

Testy używają pliku `tests/fixtures/gpw_universe.json`. Jest podpisany jako dane testowe. To nie jest prawdziwy skład indeksu.

## Cron

W `render.paid.yaml` cron po 18:30 czasu Warszawy jest nadal wyłączony. Zimą 18:30 to 17:30 UTC, latem 16:30 UTC. Bez `EODHD_API_KEY` cron i tak nie ma czego liczyć. Nie trzeba już podawać `GPW_STOP_PCT` — reguły są w kodzie i nie da się ich poluzować zmienną.
