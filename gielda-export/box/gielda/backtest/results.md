# Backtest strategii GIELDA (paper) — wyniki
Wygenerowano: 2026-11-23 (Europe/Warsaw). Kod: `fetch.py`, `engine.py`, `strategies.py`, `run_all.py`, `make_report.py`. Dane: yfinance (daily 2017-01 → 2026-11-20, 1h ~730 dni), `data/`. Transakcje: `trades/`.
Wszystkie liczby pochodzą z uruchomień tego kodu (`results_base.csv`, `results_highcost.csv`).

## Metodyka
- Sygnał na zamknięciu świecy t, wejście po open t+1 (brak look-ahead). Trailing/wyjścia sygnałowe liczone na close, działają od następnej świecy.
- Kapitał 100 000 USD, ryzyko 0,25%/trade od bieżącego equity; wolumen = ryzyko / (odl. SL × wartość punktu), liczony po cenie fill (cały akcje, bez frakcji).
- Limity w kodzie: max 8 pozycji, łączne otwarte ryzyko ≤3% (ryzyko po BE = 0), korelacja: nowa pozycja odrzucona, gdy ≥2 otwarte pozycje mają korelację 60-dniowych dziennych zwrotów (z kierunkiem) >0,7; dzienna strata ≥2% → brak wejść następnego dnia (H1: do końca dnia); tygodniowa ≥5% → brak wejść do końca tygodnia; DD 10% od szczytu → zamknięcie wszystkiego i wyłączenie strategii; 3 straty z rzędu → ryzyko ×0,5 na 5 transakcji. Limit notional 25% equity/pozycję, 150% brutto.
- Każda pozycja ma SL od wejścia; SL tylko w stronę mniejszej straty. Po 1R: SL na BE (+koszty); w trendzie dodatkowo zamknięcie 50% na 1R, reszta trailing (chandelier 22d high − 3×ATR).
- Kolejność wewnątrz świecy konserwatywna: jeśli w tej samej świecy możliwy SL i cel → najpierw SL; po dotknięciu 1R, jeśli świeca wraca do BE → wyjście na BE. Gap przez SL → wyjście po open.
- Koszty bazowe: akcje/ETF 0,03% na stronę (spread+poślizg, prowizja 0 Alpaca); FX 0,7 pipsa na stronę (0,5 pipsa pół-spreadu + 0,2 poślizgu ≈ 1,4 pipsa round-trip). Wariant „highcost”: 0,05%/stronę i 1,0 pipsa/stronę.
- IS = 2018-01-02 → 2025-11-20; OOS = ostatnie 12 mies. 2025-11-21 → 2026-11-20, osobny przebieg ze świeżym kapitałem (wskaźniki rozgrzane na wcześniejszych danych). Parametry są podręcznikowe, nieoptymalizowane; wszystkie przetestowane warianty są pokazane (10 wariantów — uwaga na multiple testing).
- Akceptacja wg ZASADY.md: expectancy > 0 i maxDD ≤ 15% (oraz brak wyzwolenia kill-switcha 10%) na pełnym okresie ≥2 lat.

## Strategie
1. **Trend D1** — filtr: close>SMA200 i SMA50>SMA200 (short dla FX odwrotnie). Wejście: (a) wybicie 20-dniowego maksimum, (b) pullback do EMA20 w ost. 3 dniach + close > high poprzedniej świecy. SL: min(10-dniowy dołek − 0,2 ATR, close − 1,5 ATR); pominięcie gdy SL > 4 ATR. Wyjście: SL/trailing lub close<SMA200. Akcje tylko long.
2. **Mean reversion D1** — (a) RSI(2)<10 przy close>SMA200, wyjście close>SMA5; (b) close < dolna BB(20,2) przy close>SMA200, wyjście close>SMA20. SL 2,5 ATR, BE po 1R, time stop 10 dni. ETF (i wariant FX L/S dla RSI2).
3. **Swing akcje/ETF** — trend (close>SMA50>SMA200), świeca wzrostowa po teście EMA20, ranking siły 63d; SL pod 5-dniowym dołkiem (min 1 ATR, max 3 ATR); TP 2R, BE po 1R, time stop 15 dni.
4. **MR H1 w konsolidacji** — ADX(14)<20 na H1, close poza BB(20,2) → powrót do środka; SL 1,5 ATR(H1), BE po 1R, time stop 24 świece. ETF (long) i FX (L/S).

Uniwersum: ETF SPY QQQ IWM DIA GLD TLT XLK XLF XLE; akcje AAPL MSFT NVDA AMZN GOOGL META; FX EURUSD GBPUSD USDJPY AUDUSD USDCHF USDCAD.

## Wyniki — koszty bazowe
| Strategia | Okres | Od–do | Trans. | WR | Śr. zysk R | Śr. strata R | Expectancy R | PF | MaxDD | CAGR | Kill 10% DD | Reguła |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1a Trend D1 breakout20 – ETF+akcje | full | 2018-01-02–2026-11-20 | 273 | 52.7% | 1.17 | -0.95 | +0.170 | 1.33 | 3.3% | +0.96% | – | PASS |
| 1a Trend D1 breakout20 – ETF+akcje | IS | 2018-01-02–2025-11-20 | 240 | 54.2% | 1.19 | -0.94 | +0.215 | 1.45 | 3.3% | +1.23% | – | PASS |
| 1a Trend D1 breakout20 – ETF+akcje | OOS_12m | 2025-11-21–2026-11-20 | 35 | 40.0% | 0.83 | -0.97 | -0.248 | 0.56 | 2.1% | -1.86% | – | FAIL |
| 1b Trend D1 pullback EMA20 – ETF+akcje | full | 2018-01-02–2026-11-20 | 477 | 50.7% | 1.18 | -0.88 | +0.161 | 1.38 | 4.3% | +1.88% | – | PASS |
| 1b Trend D1 pullback EMA20 – ETF+akcje | IS | 2018-01-02–2025-11-20 | 405 | 51.9% | 1.18 | -0.88 | +0.191 | 1.48 | 4.3% | +2.18% | – | PASS |
| 1b Trend D1 pullback EMA20 – ETF+akcje | OOS_12m | 2025-11-21–2026-11-20 | 74 | 41.9% | 1.13 | -0.86 | -0.027 | 0.90 | 3.0% | -0.76% | – | FAIL |
| 1c Trend D1 breakout20 – FX (L/S) | full | 2018-01-02–2026-11-20 | 128 | 50.0% | 0.84 | -0.90 | -0.031 | 0.99 | 2.5% | -0.01% | – | FAIL |
| 1c Trend D1 breakout20 – FX (L/S) | IS | 2018-01-02–2025-11-20 | 109 | 47.7% | 0.87 | -0.90 | -0.057 | 0.94 | 2.5% | -0.08% | – | FAIL |
| 1c Trend D1 breakout20 – FX (L/S) | OOS_12m | 2025-11-21–2026-11-20 | 20 | 60.0% | 0.71 | -0.76 | +0.122 | 1.44 | 0.7% | +0.56% | – | PASS |
| 1d Trend D1 pullback EMA20 – FX (L/S) | full | 2018-01-02–2026-11-20 | 261 | 47.1% | 0.80 | -0.86 | -0.081 | 0.75 | 6.5% | -0.66% | – | FAIL |
| 1d Trend D1 pullback EMA20 – FX (L/S) | IS | 2018-01-02–2025-11-20 | 238 | 45.8% | 0.81 | -0.86 | -0.092 | 0.73 | 6.5% | -0.75% | – | FAIL |
| 1d Trend D1 pullback EMA20 – FX (L/S) | OOS_12m | 2025-11-21–2026-11-20 | 23 | 56.5% | 0.70 | -0.92 | -0.002 | 1.12 | 0.8% | +0.20% | – | FAIL |
| 2a MR D1 RSI(2) – ETF | full | 2018-01-02–2026-11-20 | 535 | 64.9% | 0.41 | -0.60 | +0.055 | 1.21 | 4.6% | +0.59% | – | PASS |
| 2a MR D1 RSI(2) – ETF | IS | 2018-01-02–2025-11-20 | 454 | 65.2% | 0.42 | -0.63 | +0.053 | 1.17 | 4.6% | +0.49% | – | PASS |
| 2a MR D1 RSI(2) – ETF | OOS_12m | 2025-11-21–2026-11-20 | 81 | 59.3% | 0.37 | -0.45 | +0.037 | 1.26 | 1.3% | +0.78% | – | PASS |
| 2b MR D1 Bollinger – ETF | full | 2018-01-02–2026-11-20 | 202 | 61.4% | 0.64 | -0.81 | +0.081 | 1.31 | 2.2% | +0.48% | – | PASS |
| 2b MR D1 Bollinger – ETF | IS | 2018-01-02–2025-11-20 | 171 | 60.8% | 0.66 | -0.78 | +0.094 | 1.36 | 2.0% | +0.52% | – | PASS |
| 2b MR D1 Bollinger – ETF | OOS_12m | 2025-11-21–2026-11-20 | 31 | 51.6% | 0.46 | -0.82 | -0.158 | 0.55 | 2.2% | -1.12% | – | FAIL |
| 2c MR D1 RSI(2) – FX (L/S) | full | 2018-01-02–2026-11-20 | 604 | 58.1% | 0.30 | -0.42 | -0.001 | 0.98 | 4.1% | -0.05% | – | FAIL |
| 2c MR D1 RSI(2) – FX (L/S) | IS | 2018-01-02–2025-11-20 | 547 | 58.3% | 0.31 | -0.41 | +0.010 | 1.04 | 3.4% | +0.11% | – | PASS |
| 2c MR D1 RSI(2) – FX (L/S) | OOS_12m | 2025-11-21–2026-11-20 | 57 | 54.4% | 0.25 | -0.52 | -0.102 | 0.59 | 1.8% | -1.27% | – | FAIL |
| 3a Swing pullback 2R – ETF+akcje | full | 2018-01-02–2026-11-20 | 745 | 49.9% | 1.11 | -0.94 | +0.080 | 1.21 | 7.3% | +1.75% | – | PASS |
| 3a Swing pullback 2R – ETF+akcje | IS | 2018-01-02–2025-11-20 | 644 | 52.2% | 1.12 | -0.94 | +0.135 | 1.36 | 5.4% | +2.73% | – | PASS |
| 3a Swing pullback 2R – ETF+akcje | OOS_12m | 2025-11-21–2026-11-20 | 102 | 35.3% | 1.00 | -0.97 | -0.271 | 0.56 | 7.2% | -5.13% | – | FAIL |
| 4a MR H1 ADX<20 – ETF | full | 2023-12-26–2026-11-20 | 302 | 47.0% | 0.81 | -1.11 | -0.209 | 0.64 | 10.1% | -3.37% | 2026-08-31 13:30:00+00:00 | FAIL |
| 4a MR H1 ADX<20 – ETF | IS | 2023-12-26–2025-11-19 | 216 | 48.1% | 0.87 | -1.13 | -0.164 | 0.73 | 5.7% | -2.67% | – | FAIL |
| 4a MR H1 ADX<20 – ETF | OOS_12m | 2025-11-21–2026-11-20 | 114 | 45.6% | 0.64 | -1.07 | -0.294 | 0.48 | 5.7% | -5.33% | – | FAIL |
| 4b MR H1 ADX<20 – FX (L/S) | full | 2024-02-06–2026-11-23 | 1189 | 50.0% | 0.62 | -1.01 | -0.196 | 0.65 | 10.0% | -3.70% | 2025-05-23 18:00:00+00:00 | FAIL |
| 4b MR H1 ADX<20 – FX (L/S) | IS | 2024-02-06–2025-11-20 | 1189 | 50.0% | 0.62 | -1.01 | -0.196 | 0.65 | 10.0% | -5.72% | 2025-05-23 18:00:00+00:00 | FAIL |
| 4b MR H1 ADX<20 – FX (L/S) | OOS_12m | 2025-11-21–2026-11-23 | 895 | 52.3% | 0.60 | -1.00 | -0.166 | 0.67 | 6.0% | -5.86% | – | FAIL |

## Wyniki — koszty podwyższone (0,05%/stronę, FX 1,0 pipsa/stronę)
| Strategia | Okres | Od–do | Trans. | WR | Śr. zysk R | Śr. strata R | Expectancy R | PF | MaxDD | CAGR | Kill 10% DD | Reguła |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1a Trend D1 breakout20 – ETF+akcje | full | 2018-01-02–2026-11-20 | 273 | 52.7% | 1.17 | -0.96 | +0.163 | 1.32 | 3.4% | +0.93% | – | PASS |
| 1a Trend D1 breakout20 – ETF+akcje | IS | 2018-01-02–2025-11-20 | 240 | 54.2% | 1.18 | -0.94 | +0.208 | 1.44 | 3.4% | +1.19% | – | PASS |
| 1a Trend D1 breakout20 – ETF+akcje | OOS_12m | 2025-11-21–2026-11-20 | 35 | 40.0% | 0.83 | -0.97 | -0.253 | 0.55 | 2.1% | -1.90% | – | FAIL |
| 1b Trend D1 pullback EMA20 – ETF+akcje | full | 2018-01-02–2026-11-20 | 473 | 50.7% | 1.18 | -0.89 | +0.163 | 1.39 | 5.0% | +1.93% | – | PASS |
| 1b Trend D1 pullback EMA20 – ETF+akcje | IS | 2018-01-02–2025-11-20 | 401 | 51.9% | 1.20 | -0.89 | +0.194 | 1.50 | 5.0% | +2.26% | – | PASS |
| 1b Trend D1 pullback EMA20 – ETF+akcje | OOS_12m | 2025-11-21–2026-11-20 | 74 | 41.9% | 1.11 | -0.87 | -0.037 | 0.88 | 3.0% | -0.91% | – | FAIL |
| 1c Trend D1 breakout20 – FX (L/S) | full | 2018-01-02–2026-11-20 | 128 | 49.2% | 0.83 | -0.90 | -0.047 | 0.91 | 3.0% | -0.12% | – | FAIL |
| 1c Trend D1 breakout20 – FX (L/S) | IS | 2018-01-02–2025-11-20 | 109 | 46.8% | 0.86 | -0.90 | -0.075 | 0.89 | 2.6% | -0.14% | – | FAIL |
| 1c Trend D1 breakout20 – FX (L/S) | OOS_12m | 2025-11-21–2026-11-20 | 20 | 60.0% | 0.71 | -0.76 | +0.119 | 1.43 | 0.7% | +0.55% | – | PASS |
| 1d Trend D1 pullback EMA20 – FX (L/S) | full | 2018-01-02–2026-11-20 | 260 | 46.5% | 0.80 | -0.86 | -0.086 | 0.74 | 6.8% | -0.70% | – | FAIL |
| 1d Trend D1 pullback EMA20 – FX (L/S) | IS | 2018-01-02–2025-11-20 | 237 | 45.1% | 0.82 | -0.85 | -0.097 | 0.72 | 6.8% | -0.79% | – | FAIL |
| 1d Trend D1 pullback EMA20 – FX (L/S) | OOS_12m | 2025-11-21–2026-11-20 | 23 | 56.5% | 0.70 | -0.92 | -0.005 | 1.11 | 0.8% | +0.19% | – | FAIL |
| 2a MR D1 RSI(2) – ETF | full | 2018-01-02–2026-11-20 | 535 | 64.3% | 0.40 | -0.60 | +0.041 | 1.14 | 5.0% | +0.39% | – | PASS |
| 2a MR D1 RSI(2) – ETF | IS | 2018-01-02–2025-11-20 | 454 | 64.8% | 0.40 | -0.63 | +0.038 | 1.10 | 5.0% | +0.29% | – | PASS |
| 2a MR D1 RSI(2) – ETF | OOS_12m | 2025-11-21–2026-11-20 | 81 | 58.0% | 0.37 | -0.44 | +0.026 | 1.18 | 1.3% | +0.56% | – | PASS |
| 2b MR D1 Bollinger – ETF | full | 2018-01-02–2026-11-20 | 202 | 60.4% | 0.64 | -0.80 | +0.071 | 1.28 | 2.2% | +0.43% | – | PASS |
| 2b MR D1 Bollinger – ETF | IS | 2018-01-02–2025-11-20 | 171 | 59.6% | 0.66 | -0.77 | +0.083 | 1.32 | 2.1% | +0.47% | – | PASS |
| 2b MR D1 Bollinger – ETF | OOS_12m | 2025-11-21–2026-11-20 | 31 | 51.6% | 0.45 | -0.82 | -0.166 | 0.54 | 2.2% | -1.16% | – | FAIL |
| 2c MR D1 RSI(2) – FX (L/S) | full | 2018-01-02–2026-11-20 | 604 | 57.3% | 0.30 | -0.42 | -0.004 | 0.97 | 4.1% | -0.08% | – | FAIL |
| 2c MR D1 RSI(2) – FX (L/S) | IS | 2018-01-02–2025-11-20 | 547 | 57.6% | 0.31 | -0.40 | +0.007 | 1.03 | 3.3% | +0.09% | – | PASS |
| 2c MR D1 RSI(2) – FX (L/S) | OOS_12m | 2025-11-21–2026-11-20 | 57 | 52.6% | 0.26 | -0.51 | -0.106 | 0.57 | 1.8% | -1.31% | – | FAIL |
| 3a Swing pullback 2R – ETF+akcje | full | 2018-01-02–2026-11-20 | 745 | 50.2% | 1.09 | -0.95 | +0.075 | 1.19 | 7.5% | +1.58% | – | PASS |
| 3a Swing pullback 2R – ETF+akcje | IS | 2018-01-02–2025-11-20 | 644 | 52.5% | 1.11 | -0.95 | +0.131 | 1.33 | 5.5% | +2.56% | – | PASS |
| 3a Swing pullback 2R – ETF+akcje | OOS_12m | 2025-11-21–2026-11-20 | 102 | 35.3% | 0.99 | -0.97 | -0.280 | 0.55 | 7.3% | -5.26% | – | FAIL |
| 4a MR H1 ADX<20 – ETF | full | 2023-12-26–2026-11-20 | 257 | 46.7% | 0.78 | -1.14 | -0.242 | 0.59 | 10.1% | -3.45% | 2026-03-26 17:30:00+00:00 | FAIL |
| 4a MR H1 ADX<20 – ETF | IS | 2023-12-26–2025-11-19 | 216 | 47.2% | 0.82 | -1.16 | -0.223 | 0.64 | 7.7% | -3.86% | – | FAIL |
| 4a MR H1 ADX<20 – ETF | OOS_12m | 2025-11-21–2026-11-20 | 114 | 41.2% | 0.65 | -1.05 | -0.350 | 0.42 | 6.5% | -6.31% | – | FAIL |
| 4b MR H1 ADX<20 – FX (L/S) | full | 2024-02-06–2026-11-23 | 1088 | 49.6% | 0.58 | -1.02 | -0.222 | 0.61 | 10.0% | -3.71% | 2025-04-08 21:00:00+00:00 | FAIL |
| 4b MR H1 ADX<20 – FX (L/S) | IS | 2024-02-06–2025-11-20 | 1088 | 49.6% | 0.58 | -1.02 | -0.222 | 0.61 | 10.0% | -5.73% | 2025-04-08 21:00:00+00:00 | FAIL |
| 4b MR H1 ADX<20 – FX (L/S) | OOS_12m | 2025-11-21–2026-11-23 | 889 | 51.7% | 0.58 | -1.02 | -0.190 | 0.63 | 6.9% | -6.78% | – | FAIL |

## Stabilność w czasie
```
Expectancy R per rok wejścia (liczba transakcji), koszty bazowe
                 1a          1b          2a          2b           3a          1c          2c
entry_t                                                                                     
2018      0.03 (36)   0.03 (47)  -0.17 (60)  -0.11 (24)     0.0 (79)  -0.23 (17)   0.02 (73)
2019      0.33 (32)   0.51 (49)  -0.09 (46)   0.16 (19)    0.36 (61)  -0.39 (14)   0.04 (77)
2020      0.34 (28)   0.54 (44)   0.04 (49)   0.17 (25)    0.44 (83)   0.71 (14)   0.04 (71)
2021      0.33 (35)   0.03 (72)   0.11 (74)   0.26 (32)  -0.02 (125)  -0.11 (17)   0.01 (67)
2022      -0.5 (10)  -0.15 (31)   0.05 (30)  -0.35 (10)   -0.15 (23)    0.5 (12)   0.12 (62)
2023      0.56 (30)   0.27 (52)   0.03 (63)  -0.06 (18)    0.05 (77)  -0.42 (16)  -0.03 (72)
2024      0.16 (39)   0.19 (66)   0.18 (84)   0.26 (25)    0.2 (124)  -0.29 (12)  -0.15 (64)
2025      0.15 (35)   0.22 (51)   0.23 (55)   0.36 (19)    0.16 (87)   0.06 (10)   0.05 (68)
2026     -0.34 (28)  -0.12 (65)   0.03 (74)  -0.18 (30)   -0.42 (86)   0.06 (16)  -0.14 (50)

```

## Werdykt
- **PASS (pełny okres, wg reguły):** 1a Trend breakout ETF+akcje, 1b Trend pullback ETF+akcje, 2a MR RSI(2) ETF, 2b MR Bollinger ETF, 3a Swing ETF+akcje — przechodzą też przy wyższych kosztach.
- **Tylko 2a MR RSI(2) ETF ma dodatnią expectancy także w OOS (ostatnie 12 mies.)** i w wariancie z wyższymi kosztami. 1a, 1b, 2b, 3a są ujemne w OOS (2026 słaby rok dla tych reguł).
- **FAIL:** 1c/1d Trend FX, 2c MR RSI(2) FX (expectancy ≤ 0 na pełnym okresie), 4a/4b MR H1 (silnie ujemne, kill-switch 10% DD wyzwolony).

## Zastrzeżenia
- Spółki (NVDA, META itd.) wybrane z perspektywy dziś → bias przetrwania/selekcji; wyniki na akcjach są zawyżone.
- Dane yfinance (ceny skorygowane o dywidendy/splity; OHLC FX z yfinance bywa niedokładne). Świece dzienne nie pokazują kolejności intraday — przyjęto wariant pesymistyczny.
- Dzienny limit straty sprawdzany na zamknięciu (D1), nie intraday. Wolumen liczony po cenie open (bot musi sprawdzić cenę przed zleceniem).
- Ryzyko 0,25%/trade daje niski CAGR (0,5–2%/rok) — to zgodne z celem ochrony kapitału, nie błąd.
- Brak shortów na akcjach i brak przewagi z łączenia strategii (każda testowana osobno, z własnym kapitałem 100k).
