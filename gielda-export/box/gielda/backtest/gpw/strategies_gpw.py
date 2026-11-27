"""Strategy signal definitions. All indicators use data up to and including bar t (close);
the engine fills at the next bar's open."""
import numpy as np, pandas as pd

def sma(x,n): return x.rolling(n).mean()
def ema(x,n): return x.ewm(span=n,adjust=False).mean()
def atr(d,n=14):
    pc=d.Close.shift()
    tr=pd.concat([d.High-d.Low,(d.High-pc).abs(),(d.Low-pc).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False).mean()
def rsi(x,n):
    dlt=x.diff(); up=dlt.clip(lower=0).ewm(alpha=1/n,adjust=False).mean(); dn=(-dlt.clip(upper=0)).ewm(alpha=1/n,adjust=False).mean()
    return 100-100/(1+up/dn)
def adx(d,n=14):
    up=d.High.diff(); dn=-d.Low.diff()
    pdm=np.where((up>dn)&(up>0),up,0.0); ndm=np.where((dn>up)&(dn>0),dn,0.0)
    a=atr(d,n)
    pdi=100*pd.Series(pdm,index=d.index).ewm(alpha=1/n,adjust=False).mean()/a
    ndi=100*pd.Series(ndm,index=d.index).ewm(alpha=1/n,adjust=False).mean()/a
    dx=100*(pdi-ndi).abs()/(pdi+ndi)
    return dx.ewm(alpha=1/n,adjust=False).mean()

# ---------- 1) TREND FOLLOWING D1 ----------
def trend(d, fx=False, entry='breakout'):
    d=d.copy(); c=d.Close
    d['atr']=atr(d); s50=sma(c,50); s200=sma(c,200)
    up=(c>s200)&(s50>s200); dn=(c<s200)&(s50<s200)
    if entry=='breakout':
        L=c>d.High.rolling(20).max().shift(); S=c<d.Low.rolling(20).min().shift()
    else:  # pullback to EMA20 then close above prior high
        e20=ema(c,20)
        touchedL=(d.Low<=e20).rolling(3).max().astype(bool); touchedS=(d.High>=e20).rolling(3).max().astype(bool)
        L=touchedL&(c>d.High.shift())&(c>e20); S=touchedS&(c<d.Low.shift())&(c<e20)
    swingL=d.Low.rolling(10).min()-0.2*d['atr']; swingS=d.High.rolling(10).max()+0.2*d['atr']
    stopL=np.minimum(swingL, c-1.5*d['atr']); stopS=np.maximum(swingS, c+1.5*d['atr'])  # min distance 1.5 ATR
    okL=(c-stopL)<=4*d['atr']; okS=(stopS-c)<=4*d['atr']
    sigL=up&L&okL; sigS=(dn&S&okS) if fx else pd.Series(False,index=d.index)
    d['sig']=np.where(sigL,1,np.where(sigS,-1,0))
    d['stop']=np.where(sigL,stopL,np.where(sigS,stopS,np.nan))
    d['score']=c.pct_change(126).abs()
    hc=c.rolling(22).max(); lc=c.rolling(22).min()
    d['trail_long']=hc-3*d['atr']   # chandelier 3 ATR
    d['trail_short']=lc+3*d['atr']
    d['exit_long']=c<s200; d['exit_short']=c>s200
    return d
TREND_MGMT=dict(partial_R=1.0,be_R=1.0,trail=True)

# ---------- 2) MEAN REVERSION D1 (ETFs) ----------
def mr_rsi2(d, fx=False):
    d=d.copy(); c=d.Close; d['atr']=atr(d); s200=sma(c,200); r2=rsi(c,2); s5=sma(c,5)
    sigL=(c>s200)&(r2<10)
    sigS=((c<s200)&(r2>90)) if fx else pd.Series(False,index=d.index)
    d['sig']=np.where(sigL,1,np.where(sigS,-1,0))
    d['stop']=np.where(sigL,c-2.5*d['atr'],np.where(sigS,c+2.5*d['atr'],np.nan))
    d['score']=np.where(sigL,100-r2,r2)
    d['exit_long']=c>s5; d['exit_short']=c<s5
    return d
def mr_bb(d, fx=False):
    d=d.copy(); c=d.Close; d['atr']=atr(d); s200=sma(c,200); m=sma(c,20); sd=c.rolling(20).std()
    lo=m-2*sd; hi=m+2*sd
    sigL=(c>s200)&(c<lo); sigS=((c<s200)&(c>hi)) if fx else pd.Series(False,index=d.index)
    d['sig']=np.where(sigL,1,np.where(sigS,-1,0))
    d['stop']=np.where(sigL,c-2.5*d['atr'],np.where(sigS,c+2.5*d['atr'],np.nan))
    d['score']=((m-c)/sd).abs()
    d['exit_long']=c>m; d['exit_short']=c<m
    return d
MR_MGMT=dict(be_R=1.0,max_bars=10)

# ---------- 3) SWING (stocks/ETFs): momentum leaders, pullback to EMA20, fixed 2R target ----------
def swing(d, fx=False):
    d=d.copy(); c=d.Close; d['atr']=atr(d); s50=sma(c,50); s200=sma(c,200); e20=ema(c,20)
    up=(c>s50)&(s50>s200)
    pull=(d.Low<=e20*1.005)&(c>e20)&(c>d.Open)&(c>d.Close.shift())
    stopL=np.minimum(d.Low.rolling(5).min()-0.25*d['atr'], c-1.0*d['atr'])
    ok=(c-stopL)<=3*d['atr']
    sig=up&pull&ok
    d['sig']=np.where(sig,1,0); d['stop']=np.where(sig,stopL,np.nan)
    d['score']=c.pct_change(63)   # relative strength ranking
    return d
SWING_MGMT=dict(be_R=1.0,target_R=2.0,max_bars=15)

# ---------- 4) MEAN REVERSION H1 in consolidation (ADX<20) ----------
def mr_h1(d, fx=False):
    d=d.copy(); c=d.Close; d['atr']=atr(d); a=adx(d); m=sma(c,20); sd=c.rolling(20).std()
    rng=a<20
    sigL=rng&(c<m-2*sd); sigS=(rng&(c>m+2*sd)) if fx else pd.Series(False,index=d.index)
    d['sig']=np.where(sigL,1,np.where(sigS,-1,0))
    d['stop']=np.where(sigL,c-1.5*d['atr'],np.where(sigS,c+1.5*d['atr'],np.nan))
    d['score']=((m-c)/sd).abs()
    d['exit_long']=c>m; d['exit_short']=c<m
    return d
MRH1_MGMT=dict(be_R=1.0,max_bars=24,intraday=True)
