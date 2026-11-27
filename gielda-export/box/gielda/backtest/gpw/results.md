# Backtest GPW — GIELDA (paper), 2026-11-23 04:18 (Europe/Warsaw)

Silnik: kopia ../engine.py (limity z ZASADY.md: ryzyko 0,25%/trade, max 8 pozycji, łączne ryzyko 3%, max 2 skorelowane (korelacja 60d>0,7), dzienny stop 2%, tygodniowy 5%, kill-switch 10% DD, max 25% kapitału na pozycję) + 2 poprawki GPW: pominięcie wejścia gdy 1 akcja przekracza budżet ryzyka (LPP) i gdy otwarcie wypada <1% od SL (w wersji bez poprawki jedna transakcja PKN z 2025-04-07 dawała −174 R i fałszowała średnią).
Sygnał na zamknięciu, wejście na otwarciu następnej sesji. Tylko long. Kapitał startowy 100 000 (PLN). Pełny okres 2018-01-02 → 2026-11-20 (ETF od 2019), OOS = ostatnie 12 mies. od 2025-11-21 (osobny przebieg, świeży kapitał). Dane: Yahoo Finance (.WA), ceny skorygowane o dywidendy; świece z wolumenem 0 usunięte (wypełniacze świąt).
Uniwersa: WIG20 = PKO PKN PZU PEO LPP ALE DNP KGH CDR MBK PGE KRU KTY BDX ALR OPL PCO ZAB + JSW CPS TPE ACP (CCC i SPL niedostępne w Yahoo). mWIG40 (płynne, mediana obrotu ≥1 mln PLN/d) = MIL XTB ENA ATT EUR 11B TEN GPW BFT TXT ASB BHW ING LWB. ETF = ETFBW20TR (od 2019-01), ETFBM40TR (od 2019-09), ETFBS80TR (od 2021-12).
Kryterium (ZASADY.md): expectancy > 0 R i maxDD ≤ 15% i brak kill-switcha na pełnym okresie; dodatkowo OOS 12m: E > 0, bez kill-switcha.

## Koszty: 0,10%/stronę (ref. XTB 0% prowizji + spread/poślizg)

| Wariant | Tr | WR | AvgW | AvgL | E_R | PF | MaxDD | CAGR | Kill | Pełny | OOS_Tr | OOS_E | OOS_DD | OOS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1a Trend breakout20 – WIG20 | 275 | 55% | 1.08 | -0.93 | +0.183 | 1.50 | 3.9% | +1.24% | - | PASS | 42 | +0.353 | 1.1% | PASS |
| 1b Trend breakout20 – WIG20+mWIG40 | 373 | 54% | 1.13 | -0.93 | +0.179 | 1.39 | 4.8% | +1.40% | - | PASS | 53 | +0.474 | 1.2% | PASS |
| 1c Trend pullback EMA20 – WIG20 | 554 | 47% | 1.10 | -0.85 | +0.078 | 1.16 | 8.5% | +0.83% | - | PASS | 64 | +0.446 | 1.4% | PASS |
| 1d Trend pullback EMA20 – WIG20+mWIG40 | 657 | 47% | 1.11 | -0.85 | +0.069 | 1.12 | 9.7% | +0.75% | - | PASS | 67 | +0.565 | 2.3% | PASS |
| 2a MR RSI(2) – ETF GPW | 147 | 63% | 0.31 | -0.43 | +0.038 | 1.28 | 1.7% | +0.19% | - | PASS | 27 | +0.068 | 0.5% | PASS |
| 2b MR RSI(2) – WIG20 | 1037 | 64% | 0.30 | -0.52 | +0.005 | 1.02 | 4.5% | +0.08% | - | PASS | 141 | +0.023 | 1.6% | PASS |
| 2c MR RSI(2) – ETF+WIG20 | 1113 | 63% | 0.31 | -0.51 | +0.005 | 0.99 | 5.8% | -0.03% | - | PASS | 159 | +0.026 | 1.8% | PASS |
| 2d MR Bollinger – ETF GPW | 46 | 65% | 0.51 | -0.73 | +0.079 | 1.46 | 1.4% | +0.14% | - | PASS | 10 | +0.398 | 0.4% | PASS |
| 2e MR Bollinger – WIG20 | 335 | 60% | 0.50 | -0.67 | +0.031 | 1.06 | 3.1% | +0.15% | - | PASS | 31 | -0.193 | 1.6% | FAIL |
| 3a Swing pullback 2R – WIG20 | 207 | 41% | 0.80 | -0.90 | -0.213 | 0.55 | 10.0% | -1.11% | 2020-09-15 | FAIL | 136 | +0.147 | 2.1% | PASS |
| 3b Swing pullback 2R – WIG20+mWIG40 | 195 | 40% | 0.61 | -0.88 | -0.281 | 0.49 | 10.7% | -1.12% | 2019-08-05 | FAIL | 182 | +0.139 | 2.1% | PASS |

## Koszty: 0,20% prowizji + 0,05% poślizgu = 0,25%/stronę (BAZA)

| Wariant | Tr | WR | AvgW | AvgL | E_R | PF | MaxDD | CAGR | Kill | Pełny | OOS_Tr | OOS_E | OOS_DD | OOS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1a Trend breakout20 – WIG20 | 278 | 55% | 1.05 | -0.95 | +0.151 | 1.42 | 4.0% | +1.10% | - | PASS | 44 | +0.260 | 1.0% | PASS |
| 1b Trend breakout20 – WIG20+mWIG40 | 368 | 54% | 1.10 | -0.93 | +0.156 | 1.35 | 4.9% | +1.23% | - | PASS | 52 | +0.449 | 1.1% | PASS |
| 1c Trend pullback EMA20 – WIG20 | 551 | 46% | 1.04 | -0.87 | +0.007 | 0.99 | 9.3% | -0.04% | - | PASS | 64 | +0.360 | 1.4% | PASS |
| 1d Trend pullback EMA20 – WIG20+mWIG40 | 190 | 36% | 0.75 | -0.78 | -0.222 | 0.51 | 10.0% | -0.97% | 2020-03-23 | FAIL | 65 | +0.531 | 2.4% | PASS |
| 2a MR RSI(2) – ETF GPW | 147 | 57% | 0.25 | -0.43 | -0.041 | 0.79 | 2.4% | -0.15% | - | FAIL | 27 | -0.017 | 0.6% | FAIL |
| 2b MR RSI(2) – WIG20 | 1037 | 61% | 0.27 | -0.51 | -0.031 | 0.83 | 8.3% | -0.85% | - | FAIL | 141 | -0.008 | 1.8% | FAIL |
| 2c MR RSI(2) – ETF+WIG20 | 1112 | 60% | 0.27 | -0.51 | -0.036 | 0.80 | 9.9% | -1.10% | - | FAIL | 158 | -0.018 | 2.0% | FAIL |
| 2d MR Bollinger – ETF GPW | 46 | 63% | 0.44 | -0.73 | +0.006 | 1.13 | 1.5% | +0.04% | - | PASS | 10 | +0.299 | 0.3% | PASS |
| 2e MR Bollinger – WIG20 | 335 | 57% | 0.48 | -0.65 | -0.006 | 0.92 | 4.3% | -0.18% | - | FAIL | 31 | -0.195 | 1.6% | FAIL |
| 3a Swing pullback 2R – WIG20 | 127 | 35% | 0.68 | -0.96 | -0.389 | 0.34 | 10.1% | -1.13% | 2019-09-20 | FAIL | 136 | +0.055 | 2.6% | PASS |
| 3b Swing pullback 2R – WIG20+mWIG40 | 168 | 39% | 0.62 | -0.91 | -0.311 | 0.46 | 10.0% | -1.05% | 2019-06-26 | FAIL | 176 | +0.049 | 4.3% | PASS |

## Koszty: 0,29% + 0,05% = 0,34%/stronę

| Wariant | Tr | WR | AvgW | AvgL | E_R | PF | MaxDD | CAGR | Kill | Pełny | OOS_Tr | OOS_E | OOS_DD | OOS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1a Trend breakout20 – WIG20 | 277 | 55% | 1.03 | -0.96 | +0.123 | 1.35 | 4.3% | +0.93% | - | PASS | 44 | +0.242 | 1.1% | PASS |
| 1b Trend breakout20 – WIG20+mWIG40 | 366 | 53% | 1.08 | -0.94 | +0.124 | 1.27 | 5.5% | +0.99% | - | PASS | 52 | +0.396 | 1.2% | PASS |
| 1c Trend pullback EMA20 – WIG20 | 428 | 42% | 0.98 | -0.87 | -0.100 | 0.78 | 10.1% | -1.01% | 2024-11-08 | FAIL | 62 | +0.352 | 1.5% | PASS |
| 1d Trend pullback EMA20 – WIG20+mWIG40 | 148 | 34% | 0.66 | -0.80 | -0.306 | 0.39 | 10.0% | -1.00% | 2019-10-04 | FAIL | 69 | +0.404 | 2.4% | PASS |
| 2a MR RSI(2) – ETF GPW | 148 | 49% | 0.23 | -0.41 | -0.093 | 0.57 | 3.3% | -0.32% | - | FAIL | 27 | -0.064 | 0.8% | FAIL |
| 2b MR RSI(2) – WIG20 | 719 | 57% | 0.27 | -0.51 | -0.066 | 0.68 | 10.5% | -1.24% | 2024-08-05 | FAIL | 141 | -0.029 | 1.9% | FAIL |
| 2c MR RSI(2) – ETF+WIG20 | 725 | 57% | 0.27 | -0.52 | -0.067 | 0.69 | 10.3% | -1.21% | 2024-05-29 | FAIL | 158 | -0.043 | 2.2% | FAIL |
| 2d MR Bollinger – ETF GPW | 47 | 57% | 0.45 | -0.72 | -0.047 | 0.84 | 1.7% | -0.06% | - | FAIL | 10 | +0.244 | 0.3% | PASS |
| 2e MR Bollinger – WIG20 | 335 | 56% | 0.46 | -0.66 | -0.026 | 0.85 | 5.3% | -0.35% | - | FAIL | 31 | -0.212 | 1.7% | FAIL |
| 3a Swing pullback 2R – WIG20 | 117 | 32% | 0.68 | -0.98 | -0.440 | 0.29 | 10.2% | -1.14% | 2019-08-08 | FAIL | 139 | +0.009 | 3.4% | PASS |
| 3b Swing pullback 2R – WIG20+mWIG40 | 136 | 35% | 0.62 | -0.96 | -0.399 | 0.38 | 10.2% | -1.09% | 2019-03-28 | FAIL | 174 | +0.010 | 4.2% | PASS |

## Koszty: 0,39% + 0,05% = 0,44%/stronę

| Wariant | Tr | WR | AvgW | AvgL | E_R | PF | MaxDD | CAGR | Kill | Pełny | OOS_Tr | OOS_E | OOS_DD | OOS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1a Trend breakout20 – WIG20 | 279 | 54% | 0.99 | -0.96 | +0.088 | 1.29 | 4.1% | +0.78% | - | PASS | 46 | +0.204 | 1.0% | PASS |
| 1b Trend breakout20 – WIG20+mWIG40 | 364 | 52% | 1.04 | -0.96 | +0.080 | 1.15 | 5.6% | +0.57% | - | PASS | 52 | +0.377 | 1.1% | PASS |
| 1c Trend pullback EMA20 – WIG20 | 172 | 36% | 0.78 | -0.82 | -0.246 | 0.47 | 10.1% | -1.03% | 2020-10-15 | FAIL | 61 | +0.356 | 1.5% | PASS |
| 1d Trend pullback EMA20 – WIG20+mWIG40 | 136 | 32% | 0.66 | -0.80 | -0.331 | 0.34 | 10.2% | -1.02% | 2019-08-07 | FAIL | 70 | +0.423 | 2.4% | PASS |
| 2a MR RSI(2) – ETF GPW | 148 | 45% | 0.20 | -0.42 | -0.140 | 0.40 | 4.3% | -0.49% | - | FAIL | 27 | -0.114 | 0.9% | FAIL |
| 2b MR RSI(2) – WIG20 | 529 | 53% | 0.27 | -0.50 | -0.090 | 0.60 | 10.3% | -1.21% | 2023-03-15 | FAIL | 141 | -0.052 | 2.1% | FAIL |
| 2c MR RSI(2) – ETF+WIG20 | 550 | 53% | 0.27 | -0.49 | -0.090 | 0.61 | 10.2% | -1.20% | 2023-03-13 | FAIL | 158 | -0.070 | 2.9% | FAIL |
| 2d MR Bollinger – ETF GPW | 47 | 55% | 0.41 | -0.71 | -0.094 | 0.71 | 1.9% | -0.12% | - | FAIL | 10 | +0.186 | 0.3% | PASS |
| 2e MR Bollinger – WIG20 | 335 | 54% | 0.45 | -0.64 | -0.048 | 0.78 | 6.2% | -0.53% | - | FAIL | 31 | -0.231 | 1.8% | FAIL |
| 3a Swing pullback 2R – WIG20 | 118 | 31% | 0.63 | -0.97 | -0.467 | 0.26 | 10.2% | -1.14% | 2019-08-05 | FAIL | 141 | -0.041 | 3.2% | FAIL |
| 3b Swing pullback 2R – WIG20+mWIG40 | 132 | 35% | 0.50 | -0.95 | -0.444 | 0.30 | 10.1% | -1.13% | 2019-03-27 | FAIL | 179 | -0.037 | 4.9% | FAIL |

## Expectancy R wg roku wejścia (liczba transakcji), koszty bazowe

| Rok | 1a | 1b | 1c | 1d | 2a | 2b | 2c | 2d | 2e | 3a | 3b |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2018 | -0.07 (15) | -0.38 (24) | -0.23 (51) | -0.29 (84) | - | -0.09 (70) | -0.09 (70) | - | -0.06 (17) | -0.48 (53) | -0.43 (93) |
| 2019 | -0.07 (29) | -0.12 (44) | -0.08 (74) | -0.12 (84) | -0.89 (1) | -0.07 (97) | -0.08 (98) | - | +0.01 (35) | -0.32 (74) | -0.17 (75) |
| 2020 | +0.02 (31) | +0.31 (41) | -0.12 (61) | -0.35 (22) | +0.23 (5) | -0.07 (105) | -0.06 (110) | -1.05 (1) | +0.14 (38) | - | - |
| 2021 | +0.38 (40) | +0.37 (50) | +0.27 (57) | - | +0.08 (26) | +0.04 (164) | +0.04 (176) | -0.12 (8) | +0.13 (54) | - | - |
| 2022 | -0.64 (16) | -0.32 (34) | -0.37 (40) | - | -0.96 (4) | -0.14 (58) | -0.18 (62) | - | -0.33 (16) | - | - |
| 2023 | +0.65 (33) | +0.56 (38) | +0.03 (68) | - | -0.03 (29) | -0.01 (138) | -0.01 (150) | -0.44 (10) | -0.03 (51) | - | - |
| 2024 | -0.01 (35) | -0.04 (45) | -0.09 (83) | - | -0.13 (27) | -0.06 (125) | -0.08 (139) | +0.23 (8) | -0.09 (48) | - | - |
| 2025 | +0.34 (42) | +0.40 (49) | +0.30 (65) | - | +0.03 (32) | +0.01 (152) | +0.00 (165) | +0.23 (11) | +0.07 (48) | - | - |
| 2026 | +0.12 (37) | +0.29 (43) | +0.25 (52) | - | -0.04 (23) | -0.02 (128) | -0.03 (142) | +0.28 (8) | -0.21 (28) | - | - |

## Werdykt (automatyczny z wyników)
- PASS pełny okres + OOS przy kosztach bazowych: 1a Trend breakout20 – WIG20, 1b Trend breakout20 – WIG20+mWIG40, 1c Trend pullback EMA20 – WIG20, 2d MR Bollinger – ETF GPW
- PASS także przy 0,34% i 0,44%/stronę: 1a Trend breakout20 – WIG20, 1b Trend breakout20 – WIG20+mWIG40
## Odporność (koszty bazowe, z trades/base_*.csv i results_base.csv, okres IS = 2018-01-02 → 2025-11-20)
| Wariant | E_R pełny | E_R IS (bez ost. 12m) | E_R bez top5 trade | E_R bez top10 | mediana R |
|---|---|---|---|---|---|
| 1a Trend breakout20 – WIG20 | +0.151 | +0.128 | +0.071 | +0.027 | +0.45 |
| 1b Trend breakout20 – WIG20+mWIG40 | +0.156 | +0.097 | +0.086 | +0.043 | +0.49 |
| 1c Trend pullback EMA20 – WIG20 | +0.007 | -0.043 | -0.036 | -0.069 | -0.29 |
| 2d MR Bollinger – ETF GPW | +0.006 | -0.055 | -0.094 | -0.192 | +0.24 |

1a bez spółek, które weszły/urosły w okresie (ALE DNP XTB PCO ZAB BFT ASB TEN 11B KTY BDX): 206 transakcji, E = +0.166 R; 1b: 259 transakcji, E = +0.115 R.

## Zastrzeżenia
- Survivorship: skład WIG20/mWIG40 z dziś (brak CCC, SPL; brak spółek wycofanych/zdegradowanych). Częściowo złagodzone dodaniem JSW, CPS, TPE, ACP.
- Dane Yahoo (.WA): dywidendowo skorygowane (wynik ≈ total return, bez 19% podatku Belki); ~1,6% świec to wypełniacze z wolumenem 0 (usunięte); ETF Beta dopiero od 2019/2021 (ETFBW20TR ~0,5 mln PLN mediany obrotu/d → szeroki spread).
- stooq.pl niedostępny (JS anty-bot), więc brak drugiego źródła do weryfikacji.
- Kill-switch 10% przerywa przebieg, więc liczba transakcji różni się między wariantami kosztów.
- Ryzyko 0,25%/trade → CAGR ~1%/rok.
