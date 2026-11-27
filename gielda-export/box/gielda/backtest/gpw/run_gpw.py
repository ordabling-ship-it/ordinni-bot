"""GPW backtest: same engine (../engine.py, ZASADY.md limits) and strategy families (../strategies.py), long only.
Usage: run_gpw.py <tag> <cost_per_side_fraction>"""
import sys, os, json
import pandas as pd, numpy as np
from engine_gpw import run, stats, Cfg
import strategies_gpw as S

W20=['PKO','PKN','PZU','PEO','LPP','ALE','DNP','KGH','CDR','MBK','PGE','KRU','KTY','BDX','ALR','OPL','PCO','ZAB',
     'JSW','CPS','TPE','ACP']   # current/recent WIG20 names available on Yahoo (CCC, SPL missing)
M40=['MIL','XTB','ENA','ATT','EUR','11B','TEN','GPW','BFT','TXT','ASB','BHW','ING','LWB']  # mWIG40-type names, median turnover >= 1 mln PLN/day 2018+
ETF=['ETFBW20TR','ETFBM40TR','ETFBS80TR']

def load(sym):
    d=pd.read_csv(f'data/{sym}_1d.csv',index_col=0,parse_dates=True)
    d=d[['Open','High','Low','Close','Volume']].dropna()
    d=d[(d.Volume>0)&(d.Close>0)&(d.High>=d.Low)]          # zero-volume = holiday/stale filler bars -> no fresh quote
    d['High']=d[['High','Open','Close']].max(axis=1); d['Low']=d[['Low','Open','Close']].min(axis=1)
    return d[['Open','High','Low','Close']]

D={s:load(s) for s in W20+M40+ETF}
rets=pd.DataFrame({s:D[s].Close.pct_change() for s in D})
START='2018-01-02'; OOS='2025-11-21'; IS_END='2025-11-20'
def build(fn, syms, **kw): return {s:fn(D[s],fx=False,**kw) for s in syms}
TESTS=[
 ('1a Trend breakout20 – WIG20', lambda: build(S.trend,W20,entry='breakout'), S.TREND_MGMT),
 ('1b Trend breakout20 – WIG20+mWIG40', lambda: build(S.trend,W20+M40,entry='breakout'), S.TREND_MGMT),
 ('1c Trend pullback EMA20 – WIG20', lambda: build(S.trend,W20,entry='pullback'), S.TREND_MGMT),
 ('1d Trend pullback EMA20 – WIG20+mWIG40', lambda: build(S.trend,W20+M40,entry='pullback'), S.TREND_MGMT),
 ('2a MR RSI(2) – ETF GPW', lambda: build(S.mr_rsi2,ETF), S.MR_MGMT),
 ('2b MR RSI(2) – WIG20', lambda: build(S.mr_rsi2,W20), S.MR_MGMT),
 ('2c MR RSI(2) – ETF+WIG20', lambda: build(S.mr_rsi2,ETF+W20), S.MR_MGMT),
 ('2d MR Bollinger – ETF GPW', lambda: build(S.mr_bb,ETF), S.MR_MGMT),
 ('2e MR Bollinger – WIG20', lambda: build(S.mr_bb,W20), S.MR_MGMT),
 ('3a Swing pullback 2R – WIG20', lambda: build(S.swing,W20), S.SWING_MGMT),
 ('3b Swing pullback 2R – WIG20+mWIG40', lambda: build(S.swing,W20+M40), S.SWING_MGMT),
]
def main(cost, tag):
    rows=[]; os.makedirs('trades',exist_ok=True)
    for name,b,mg in TESTS:
        fr=b(); cfg=Cfg(eq_slip=cost)
        for per,(st,en) in {'full':(START,None),'IS':(START,IS_END),'OOS_12m':(OOS,None)}.items():
            r=run(fr,mg,cfg,start=st,end=en,daily_rets=rets,name=name); s=stats(r,cfg); s['period']=per
            s['first']=str(r['curve'].index[0].date()); s['last']=str(r['curve'].index[-1].date()); s['blocked']=json.dumps(r['blocked'])
            rows.append(s)
            if per=='full': r['trades'].to_csv(f"trades/{tag}_{name.split()[0]}.csv",index=False)
        print(tag,name,{k:(round(v,4) if isinstance(v,float) else v) for k,v in rows[-3].items() if k not in('name','blocked')},flush=True)
    pd.DataFrame(rows).to_csv(f'results_{tag}.csv',index=False)
if __name__=='__main__':
    main(float(sys.argv[2]), sys.argv[1])
