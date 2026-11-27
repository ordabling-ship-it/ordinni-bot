# Walk-forward i gotowość

To jest narzędzie do rozmowy. Nie włącza prawdziwego handlu i nie zmienia RSI, listy ETF ani 0,25%.

## Jak liczone są okna

- Trening: 36 miesięcy.
- Test: 6 miesięcy.
- Krok: 6 miesięcy.
- Ostatnie 12 miesięcy serii nie biorą udziału w wyborze parametru. To osobny test końcowy, na zamrożonych parametrach (RSI poniżej 10, stop 2,5×ATR).
- Jeśli historii nie starczy na 6 okien testowych, wynik mówi ile okien wyszło. Próg „co najmniej 6” wtedy nie jest zaliczony. Progu się nie obniża.

Parametr na dane okno (sąsiedzi: RSI 8 / 10 / 12 oraz ATR 2 / 2,5 / 3) wygrywa tylko średnim R treningu. Remis zostawia parametr zamrożony. Test tego wyboru nie poprawia.

## Czego okno nie przenosi

Wejście jest na otwarciu następnej sesji po sygnale. Jeśli to otwarcie jest już poza oknem, transakcja nie wchodzi ani do treningu, ani do testu. Nie ma „darmowej” pozycji przeniesionej przez granicę.

Pozycja, która na końcu okna nadal jest otwarta, w tej analizie jest zamykana po ostatnim zamknięciu okna. Żywy bot tak nie robi — on trzyma do średniej z 5 dni, do 10 sesji albo do stopu. To jest założenie tylko tej analizy, opisane tutaj, żeby nie mylić jej z paperem.

Koszt bazowy to 0,03% na stronę, jak w teście USA. Osobno liczony jest ten sam test przy podwójnym koszcie.

Dywidendy i splity: jeśli w danych ich nie ma, analiza tego nie zgaduje. W raporcie zostaje informacja, że seria ich nie zawierała.

## Niepewność średniego R

Średnie R dni (transakcje z jednego dnia i skorelowane ETF-y są w jednym dniu) jest przeliczane bootstrapem blokowym. Blok ma 5 dni. Wynik to średnia i pasmo 2,5%–97,5%. To opis niepewności, nie nowy próg.

## Lista gotowości

`gielda_bot/readiness.py` sprawdza m.in. 6 miesięcy paperu, 200 zamknięć, dodatnie średnie R i profit factor co najmniej 1,2 na paperze i na OOS, brak dominacji jednego ETF-a (ponad 40% R) i jednej transakcji (ponad 15% R), dodatni wynik przy podwójnym koszcie, obsunięcie poniżej 5%, 60 czystych sesji, co najmniej 99,5% kontroli na czas i zielone testy awarii.

Brak liczby = punkt niezaliczony. Lista nigdy nie włącza konta live. Gdyby kiedyś właściciel sam zdecydował o pilotażu, propozycja ryzyka to 0,05% na transakcję, osobna decyzja, nie ten program.
