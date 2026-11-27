# Co zrobić, gdy bot coś zgłosi

Konto jest papierowe. Prawdziwych pieniędzy tu nie ma. Najpierw przeczytaj log Rendera (`gielda-paper-bot` → Logs). Nie wklejaj kluczy do czatu.

Godzina w alercie jest w UTC i w czasie Warszawy. Zdanie „nowe wejścia zablokowane: tak” znaczy, że bot nie kupi, dopóki sprawa nie zniknie. Stopy, które już są na Alpaca, zostaw.

## Pozycja bez potwierdzonego stopu

1. Otwórz Alpaca, konto **Paper**, pozycje i zlecenia.
2. Jeśli stop jest i obejmuje całą liczbę sztuk, odczekaj do następnego nadzoru.
3. Jeśli stopu nie ma, nie dokupuj. Ustaw `KILL_SWITCH` na `1`.
4. Na paperze możesz ręcznie sprzedać tę pozycję w panelu Alpaca albo poczekać, aż faza `supervise` (gdy będzie włączona) sama ją zamknie.
5. Napisz do osoby, która ogarnia Rendera, z godziną z logu. Bez kluczy.

## Przekroczony limit (dzień 2%, tydzień 5%, obsunięcie 10%)

- 2% dnia albo 5% tygodnia: bot nie kupuje do końca tego okresu. Nic nie rób, jeśli log jest poza tym spokojny. Otwarte pozycje zostają pod stopem.
- 10% od szczytu: bot zamyka pozycje tej strategii i zakłada listę `GIELDA_KILL_SWITCH`. Sam jej nie kasuje.
- Żeby grać dalej po 10%: przeczytaj raport. Potem, jeśli świadomie chcesz, usuń listę `GIELDA_KILL_SWITCH` na koncie paper i raz uruchom `GIELDA_UNLOCK_CRITICAL=1 python -m gielda_bot unlock`. Zaraz potem ustaw `GIELDA_UNLOCK_CRITICAL` z powrotem na `0`. `KILL_SWITCH` zostaw `0` tylko wtedy, gdy naprawdę chcesz nowe kupna.

## Rozjazd z brokerem albo z saldem

Bot nie kupuje. Nie poprawiaj liczb w bazie ręcznie. Historia ma zostać.

1. Porównaj pozycje w Alpaca (Paper) z tym, co pisze log.
2. Ręczne kupno, wpłata albo obce zlecenie na tym koncie często jest przyczyną. To konto ma być puste i tylko dla bota.
3. Zostaw `KILL_SWITCH` na `1`, aż osoba techniczna powie, że stan jest czysty.
4. Blokadę `reconcile` zdejmuje się tak samo jak 10%: komenda `unlock` przy `GIELDA_UNLOCK_CRITICAL=1`, i zaraz wyłączenie tej zmiennej.

## Nie wiadomo, czy zlecenie doszło

Bot nie wyśle go drugi raz. Ten ETF jest zablokowany.

1. W Alpaca (Paper) wyszukaj zlecenie z numerem z logu (`g2aE-...`).
2. Jak jest — nic nie składaj drugi raz.
3. Jak nie ma i minął dzień — w logu będzie odmowa albo cisza. Nie klikaj „kup” ręcznie na tym koncie.
4. Zgłoś godzinę i symbol. Bez kluczy.

## Nieświeże dane albo zerowy obrót

Bot nie kupuje, gdy brakuje wczorajszej świecy albo kwotowanie jest starsze niż poprzednia sesja. Samo stare kwotowanie w środku nocy, poza oknem przed otwarciem, nie jest awarią: cron wtedy nic nie wysyła i kończy się normalnie. Szczegóły są w `docs/KWOTOWANIA.md`.

1. Sprawdź, czy to na pewno dzień sesji w USA.
2. Jeśli powtarza się codziennie, a masz płatne dane SIP, można ustawić `ALPACA_DATA_FEED` na `sip`. Bez tego zostaw `iex`.
3. Dla GPW: świeca EODHD bywa później niż zamknięcie Warszawy. Brak świecy = brak symulowanego wejścia. To jest dobrze.

## Bot nie wstał (brak pulsu)

1. Render → `gielda-paper-bot` → ostatnie logi. Szukaj błędu albo „Suspended”.
2. Jeśli usługa jest wstrzymana, stopy na Alpaca **zostają**. Nowe kupno nie wyjdzie, bo cron nie startuje.
3. Puls Healthchecks przychodzi tylko, gdy jest `HEALTHCHECKS_PING_URL`. Bez tego o awarii Rendera nikt z zewnątrz nie pisze.
4. Nie kasuj stopów tylko dlatego, że cron nie wstał.

## Jak zatrzymać nowe kupna od razu

`KILL_SWITCH` = `1` i zapisz. Jedna zmienna. Stopy zostają.

Żeby wyłączyć całego crona: Suspend na usłudze. Stopy i tak zostają, dopóki nie zdejmiesz ich ręcznie w Alpaca.

## Czego nie robić

- Nie wpisuj adresu `api.alpaca.markets` (to byłoby prawdziwe konto). Bot i tak odmówi startu, ale nie próbuj.
- Nie kasuj listy `GIELDA_KILL_SWITCH`, zanim przeczytasz, czemu powstała.
- Nie dokładaj ręcznych transakcji na tym koncie paper.
- Notatka poranna i pomysły GPW nie są poleceniem kupna. Ignoruj je, jeśli każą zmienić ryzyko albo listę ETF.
