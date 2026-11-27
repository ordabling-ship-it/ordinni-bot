import pandas as pd, numpy as np, glob
TAGS={'low':'0,10%/stronę (ref. XTB 0% prowizji + spread/poślizg)','base':'0,20% prowizji + 0,05% poślizgu = 0,25%/stronę (BAZA)','mid':'0,29% + 0,05% = 0,34%/stronę','high':'0,39% + 0,05% = 0,44%/stronę'}
def table(tag):
    df=pd.read_csv(f'results_{tag}.csv'); f=df[df.period=='full'].set_index('name'); o=df[df.period=='OOS_12m'].set_index('name')
    rows=[]
    for n in f.index:
        a=f.loc[n]; b=o.loc[n]
        oos_ok=(b.trades>0) and (b.expectancy_R>0) and (b.max_dd<=0.15) and (pd.isna(b.killed) or b.killed=='')
        rows.append(dict(Wariant=n,Tr=int(a.trades),WR=f"{a.win_rate:.0%}",AvgW=f"{a.avg_win_R:.2f}",AvgL=f"{a.avg_loss_R:.2f}",E_R=f"{a.expectancy_R:+.3f}",PF=f"{a.profit_factor:.2f}",
            MaxDD=f"{a.max_dd:.1%}",CAGR=f"{a.cagr:+.2%}",Kill=(str(a.killed)[:10] if isinstance(a.killed,str) and a.killed else '-'),
            Pełny='PASS' if a.accept in (True,'True') else 'FAIL',OOS_Tr=int(b.trades) if b.trades==b.trades else 0,OOS_E=f"{b.expectancy_R:+.3f}" if b.trades>0 else '-',OOS_DD=f"{b.max_dd:.1%}" if b.trades>0 else '-',OOS='PASS' if oos_ok else 'FAIL'))
    return pd.DataFrame(rows)
def md(t):
    h='| '+' | '.join(t.columns)+' |\n|'+'---|'*len(t.columns)+'\n'
    return h+''.join('| '+' | '.join(map(str,r))+' |\n' for r in t.values)
T={k:table(k) for k in TAGS}
yr=[]
for f in sorted(glob.glob('trades/base_*.csv')):
    t=pd.read_csv(f,parse_dates=['entry_t']); k=f.split('_')[1][:-4]
    if len(t)==0: continue
    g=t.groupby(t.entry_t.dt.year).R.agg(['mean','count']); yr.append(g.apply(lambda r:f"{r['mean']:+.2f} ({int(r['count'])})",axis=1).rename(k))
Y=pd.concat(yr,axis=1).fillna('-')
both=[n for n in T['base'].Wariant if (T['base'].set_index('Wariant').loc[n,['Pełny','OOS']]=='PASS').all()]
robust=[n for n in both if all((T[k].set_index('Wariant').loc[n,['Pełny','OOS']]=='PASS').all() for k in ['mid','high'])]
out="# Backtest GPW — GIELDA (paper), "+pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')+" (Europe/Warsaw)\n\n"
out+="""Silnik: kopia ../engine.py (limity z ZASADY.md: ryzyko 0,25%/trade, max 8 pozycji, łączne ryzyko 3%, max 2 skorelowane (korelacja 60d>0,7), dzienny stop 2%, tygodniowy 5%, kill-switch 10% DD, max 25% kapitału na pozycję) + 2 poprawki GPW: pominięcie wejścia gdy 1 akcja przekracza budżet ryzyka (LPP) i gdy otwarcie wypada <1% od SL (w wersji bez poprawki jedna transakcja PKN z 2025-04-07 dawała −174 R i fałszowała średnią).
Sygnał na zamknięciu, wejście na otwarciu następnej sesji. Tylko long. Kapitał startowy 100 000 (PLN). Pełny okres 2018-01-02 → 2026-11-20 (ETF od 2019), OOS = ostatnie 12 mies. od 2025-11-21 (osobny przebieg, świeży kapitał). Dane: Yahoo Finance (.WA), ceny skorygowane o dywidendy; świece z wolumenem 0 usunięte (wypełniacze świąt).
Uniwersa: WIG20 = PKO PKN PZU PEO LPP ALE DNP KGH CDR MBK PGE KRU KTY BDX ALR OPL PCO ZAB + JSW CPS TPE ACP (CCC i SPL niedostępne w Yahoo). mWIG40 (płynne, mediana obrotu ≥1 mln PLN/d) = MIL XTB ENA ATT EUR 11B TEN GPW BFT TXT ASB BHW ING LWB. ETF = ETFBW20TR (od 2019-01), ETFBM40TR (od 2019-09), ETFBS80TR (od 2021-12).
Kryterium (ZASADY.md): expectancy > 0 R i maxDD ≤ 15% i brak kill-switcha na pełnym okresie; dodatkowo OOS 12m: E > 0, bez kill-switcha.

"""
for k,v in TAGS.items(): out+=f"## Koszty: {v}\n\n"+md(T[k])+"\n"
out+="## Expectancy R wg roku wejścia (liczba transakcji), koszty bazowe\n\n"+md(Y.reset_index().rename(columns={'entry_t':'Rok'}))+"\n"
out+=f"## Werdykt (automatyczny z wyników)\n- PASS pełny okres + OOS przy kosztach bazowych: {', '.join(both) or 'brak'}\n- PASS także przy 0,34% i 0,44%/stronę: {', '.join(robust) or 'brak'}\n"
open('results.md','w').write(out); print(out)
