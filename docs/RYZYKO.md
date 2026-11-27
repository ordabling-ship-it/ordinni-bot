# Limity ryzyka

Bot sam pilnuje limitów. Nie da się ich podnieść z czatu ani z raportu.

## Co już było w kodzie

| Limit | Wartość |
|---|---|
| Ryzyko jednej transakcji | 0,25% kapitału. Po 3 stratach z rzędu przez 5 kolejnych wejść spada do połowy. Nigdy nie rośnie. |
| Pozycje naraz | 8 |
| Otwarte ryzyko naraz (stary limit) | 3% kapitału |
| Jeden ETF | 25% kapitału |
| Wszystko naraz (stary limit) | 150% kapitału |
| Korelacja | nie dokłada trzeciego, gdy dwa już chodzą podobnie (powyżej 0,7) |
| Strata dnia | 2% — bez nowych wejść do następnej sesji |
| Strata tygodnia | 5% — bez nowych wejść do końca tygodnia |
| Obsunięcie od szczytu | 10% — zamknięcie i blokada, którą zdejmuje tylko człowiek |
| Dokładanie do otwartego ETF | zakazane |

## Co jest ostrzejsze

Właściciel doprecyzował dwa limity. Są **dodatkowe**. Mogą tylko zmniejszyć pozycję.

- Suma ryzyka do stopów, razem z kupnami, które jeszcze nie weszły, ma być najwyżej **1%** kapitału.
- Brak dźwigni: wartość wszystkich pozycji najwyżej **100%** kapitału.

Stary limit 150% zostaje w kodzie jako sufit z testu historycznego, ale nowy limit 100% jest sprawdzany potem i jest ciaśniejszy. **To jest konflikt: test historyczny dopuszczał 150%, a nowa zasada zabrania dźwigni.** Bot stosuje 100%. Nie podnoszę tego po obejrzeniu wyników.

Wiszące kupno, którego ryzyka nie znam co do grosza, liczę jak pełne 0,25%. To też tylko zmniejsza kolejne wejście.

## Strata dnia, tygodnia i szczyt

Dzień i tydzień liczą się sesjami w USA, nie kalendarzem z Warszawy.

Wynik obejmuje zysk i stratę na papierze, także nie sprzedane pozycje, oraz koszty. Wpłaty i wypłaty (ruchy na koncie Alpaca) nie są stratą ani zyskiem strategii. Szczyt do progu 10% jest z takiego oczyszczonego kapitału i jest pamiętany w bazie. Bez bazy bot liczy szczyt z historii Alpaca. Gdy nie da się odczytać wpłat, nowych wejść nie ma, bo szczyt mógłby być przekłamany.

Przy 2% dnia i 5% tygodnia bot nie kupuje i zdejmuje kupna, które jeszcze nie weszły. Otwartych pozycji przy samym progu dnia albo tygodnia nie wyprzedaje: tak działała ta strategia w teście. Przy 10% zamyka pozycje, zostawia temat stopu do potwierdzenia i nie włącza się sam.

Blokada dnia i tygodnia sama znika dopiero w następnym okresie i tylko wtedy, gdy stan konta jest czysty. Blokada 10%, rozjazd z brokerem i nieznany stan zlecenia wymagają komendy:

```bash
GIELDA_UNLOCK_CRITICAL=1 python -m gielda_bot unlock
```

Potem ustaw `GIELDA_UNLOCK_CRITICAL` z powrotem na `0`. Lista `GIELDA_KILL_SWITCH` na Alpaca i tak zostaje, dopóki nie usuniesz jej ręcznie na koncie paper.
