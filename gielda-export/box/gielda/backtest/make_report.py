import pandas as pd
def tbl(tag):
    r=pd.read_csv(f'results_{tag}.csv')
    out=["| Strategia | Okres | Od–do | Trans. | WR | Śr. zysk R | Śr. strata R | Expectancy R | PF | MaxDD | CAGR | Kill 10% DD | Reguła |","|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for _,x in r.iterrows():
        out.append(f"| {x['name']} | {x.period} | {x['first']}–{x['last']} | {int(x.trades)} | {x.win_rate:.1%} | {x.avg_win_R:.2f} | {x.avg_loss_R:.2f} | {x.expectancy_R:+.3f} | {x.profit_factor:.2f} | {x.max_dd:.1%} | {x.cagr:+.2%} | {x.killed if isinstance(x.killed,str) else '–'} | {'PASS' if x.accept else 'FAIL'} |")
    return "\n".join(out)
yearly=open('yearly_base.txt').read()
md=f"""# Backtest strategii GIELDA (paper) — wyniki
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
{tbl('base')}

## Wyniki — koszty podwyższone (0,05%/stronę, FX 1,0 pipsa/stronę)
{tbl('highcost')}

## Stabilność w czasie
```
{yearly}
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
"""
open('results.md','w').write(md); print(len(md))
