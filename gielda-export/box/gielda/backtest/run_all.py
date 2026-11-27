import pandas as pd, numpy as np, json, sys
from engine import load, run, stats, Cfg, is_fx
import strategies as S
ETF=['SPY','QQQ','IWM','DIA','GLD','TLT','XLK','XLF','XLE']
STK=['AAPL','MSFT','NVDA','AMZN','GOOGL','META']
FXS=['EURUSD=X','GBPUSD=X','USDJPY=X','AUDUSD=X','USDCHF=X','USDCAD=X']
D={s:load(s,'1d') for s in ETF+STK+FXS}
H={s:load(s,'1h') for s in ETF+STK+FXS}
rets=pd.DataFrame({s:D[s].Close.pct_change() for s in D})
START='2018-01-02'; OOS='2025-11-21'; IS_END='2025-11-20'

def build(fn, syms, data, **kw):
    return {s:fn(data[s],fx=is_fx(s),**kw) for s in syms}

TESTS=[
 ('1a Trend D1 breakout20 – ETF+akcje', lambda: build(S.trend,ETF+STK,D,entry='breakout'), S.TREND_MGMT),
 ('1b Trend D1 pullback EMA20 – ETF+akcje', lambda: build(S.trend,ETF+STK,D,entry='pullback'), S.TREND_MGMT),
 ('1c Trend D1 breakout20 – FX (L/S)', lambda: build(S.trend,FXS,D,entry='breakout'), S.TREND_MGMT),
 ('1d Trend D1 pullback EMA20 – FX (L/S)', lambda: build(S.trend,FXS,D,entry='pullback'), S.TREND_MGMT),
 ('2a MR D1 RSI(2) – ETF', lambda: build(S.mr_rsi2,ETF,D), S.MR_MGMT),
 ('2b MR D1 Bollinger – ETF', lambda: build(S.mr_bb,ETF,D), S.MR_MGMT),
 ('2c MR D1 RSI(2) – FX (L/S)', lambda: build(S.mr_rsi2,FXS,D), S.MR_MGMT),
 ('3a Swing pullback 2R – ETF+akcje', lambda: build(S.swing,ETF+STK,D), S.SWING_MGMT),
 ('4a MR H1 ADX<20 – ETF', lambda: build(S.mr_h1,ETF,H), S.MRH1_MGMT),
 ('4b MR H1 ADX<20 – FX (L/S)', lambda: build(S.mr_h1,FXS,H), S.MRH1_MGMT),
]
def main(slip=0.0003, fxc=0.7, tag='base'):
    rows=[]; alltr={}
    for name,b,mg in TESTS:
        fr=b(); h1='H1' in name
        st=None if h1 else START
        cfg=Cfg(eq_slip=slip,fx_cost_pips=fxc)
        # full period
        r=run(fr,mg,cfg,start=st,daily_rets=rets,name=name); s=stats(r,cfg); s['period']='full'
        s['first']=str(r['curve'].index[0].date()); s['last']=str(r['curve'].index[-1].date())
        s['blocked']=json.dumps(r['blocked']); rows.append(s); alltr[name]=r['trades']
        # in-sample (to IS_END) and OOS (last 12m, fresh capital, indicators warmed on prior data)
        r2=run(fr,mg,cfg,start=st,end=IS_END,daily_rets=rets,name=name); s2=stats(r2,cfg); s2['period']='IS'
        s2['first']=str(r2['curve'].index[0].date()); s2['last']=str(r2['curve'].index[-1].date()); rows.append(s2)
        r3=run(fr,mg,cfg,start=OOS,daily_rets=rets,name=name); s3=stats(r3,cfg); s3['period']='OOS_12m'
        s3['first']=str(r3['curve'].index[0].date()); s3['last']=str(r3['curve'].index[-1].date()); rows.append(s3)
        print(name, {k:(round(v,4) if isinstance(v,float) else v) for k,v in s.items() if k not in('name','blocked')}, flush=True)
    df=pd.DataFrame(rows); df.to_csv(f'results_{tag}.csv',index=False)
    for k,t in alltr.items():
        t.to_csv(f"trades/{tag}_{k.split()[0]}.csv",index=False)
    return df
if __name__=='__main__':
    import os; os.makedirs('trades',exist_ok=True)
    tag=sys.argv[1] if len(sys.argv)>1 else 'base'
    slip=float(sys.argv[2]) if len(sys.argv)>2 else 0.0003
    fxc=float(sys.argv[3]) if len(sys.argv)>3 else 0.7
    main(slip,fxc,tag)
