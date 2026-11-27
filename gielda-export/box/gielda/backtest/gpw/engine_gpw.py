"""Portfolio backtest engine for GIELDA paper bot.
Signals computed on bar close t, filled at open t+1 (no look-ahead).
Hard limits from ZASADY.md enforced in code."""
import numpy as np, pandas as pd, math

FX = {'EURUSD=X':'quote','GBPUSD=X':'quote','AUDUSD=X':'quote',
      'USDJPY=X':'base','USDCHF=X':'base','USDCAD=X':'base'}

def is_fx(s): return s in FX
def pip(s): return 0.01 if 'JPY' in s else 0.0001

class Cfg:
    capital=100_000.0
    risk=0.0025            # 0.25% per trade (start)
    max_pos=8
    max_open_risk=0.03
    max_corr_pos=2         # max 2 positions in a correlated cluster
    corr_thr=0.7; corr_win=60
    daily_stop=0.02; weekly_stop=0.05; dd_kill=0.10
    eq_slip=0.0003         # per side, fraction of price (spread+slippage)
    fx_cost_pips=0.7       # per side: 0.5 pip half-spread + 0.2 pip slippage
    max_pos_notional=0.25  # of equity
    max_gross=1.5
    min_stop_frac=0.01     # GPW: min SL distance 1% of fill price
    def __init__(self, **kw):
        for k,v in kw.items(): setattr(self,k,v)

def load(sym, tf='1d'):
    d=pd.read_csv(f'data/{sym}_{tf}.csv',index_col=0,parse_dates=True)
    if tf=='1h':
        d.index=pd.to_datetime(d.index,utc=True)
    d=d[['Open','High','Low','Close']].dropna()
    d=d[(d.High>=d.Low)&(d.Close>0)]
    return d

def cost(sym, price, cfg):
    return cfg.fx_cost_pips*pip(sym) if is_fx(sym) else price*cfg.eq_slip

def to_usd(sym, pnl_quote, price):
    if is_fx(sym) and FX[sym]=='base': return pnl_quote/price
    return pnl_quote

def run(frames, strat, cfg=None, start=None, end=None, daily_rets=None, name=''):
    """frames: {sym: df with OHLC + strategy columns}. strat: dict of mgmt params.
    columns used: sig (+1/-1/0), stop (price), score, exit_long/exit_short (bool), trail_long/trail_short (price), tgt (price, optional)"""
    cfg=cfg or Cfg()
    idx=sorted(set().union(*[f.index for f in frames.values()]))
    idx=pd.DatetimeIndex(idx)
    if start is not None: idx=idx[idx>=pd.Timestamp(start, tz=idx.tz)]
    if end is not None: idx=idx[idx<=pd.Timestamp(end, tz=idx.tz)]
    F={s:f.reindex(idx) for s,f in frames.items()}
    A={s:{c:F[s][c].values for c in F[s].columns} for s in F}
    cash=cfg.capital; pos={}; pending=[]; trades=[]; curve=[]
    peak=cfg.capital; killed=None
    last_close={s:np.nan for s in F}
    day_start_eq=cfg.capital; week_start_eq=cfg.capital
    block_day=None; block_week=None; cur_day=None; cur_week=None
    loss_streak=0; reduced_left=0
    blocked_counts={'max_pos':0,'open_risk':0,'corr':0,'loss_limit':0,'notional':0,'gap':0}
    def equity():
        e=cash
        for s,p in pos.items():
            px=last_close[s]
            e+=to_usd(s,(px-p['entry'])*p['qty']*p['dir'],px)
        return e
    def close(s, px_raw, t, reason, frac=1.0):
        nonlocal cash, loss_streak, reduced_left
        p=pos[s]; c=cost(s,px_raw,cfg)
        px=px_raw - c*p['dir']
        q=p['qty'] if frac>=1 else math.floor(p['qty']*frac)
        if q<=0: return False
        pnl=to_usd(s,(px-p['entry'])*q*p['dir'],px)
        cash+=pnl; p['realized']+=pnl; p['qty']-=q
        if p['qty']<=0:
            R=p['realized']/p['risk_usd']
            trades.append(dict(sym=s,dir=p['dir'],entry_t=p['t'],exit_t=t,entry=p['entry'],exit=px,
                               stop0=p['stop0'],pnl=p['realized'],R=R,reason=reason,bars=p['bars']))
            del pos[s]
            if p['realized']<0:
                loss_streak+=1
                if loss_streak>=3: reduced_left=5; loss_streak=0
            else: loss_streak=0
        return True
    for i,t in enumerate(idx):
        d=t.date(); wk=t.isocalendar()[:2]
        if d!=cur_day:
            cur_day=d; day_start_eq=equity()
        if wk!=cur_week:
            cur_week=wk; week_start_eq=equity()
        # ---- open: fill pending entries
        new_pending=[]
        for o in pending:
            s=o['sym']; op=A[s]['Open'][i]
            if np.isnan(op): continue  # no fresh quote -> drop order
            if killed or s in pos: continue
            if (block_day==d) or (block_week==wk): blocked_counts['loss_limit']+=1; continue
            dirn=o['dir']; c=cost(s,op,cfg); fill=op+c*dirn
            dist=(fill-o['stop'])*dirn
            if dist<=0 or dist<cfg.min_stop_frac*fill: blocked_counts['gap']+=1; continue  # GPW: open gapped to (almost) the stop -> skip, tiny-risk trades distort R
            eq=equity()
            r=cfg.risk*(0.5 if reduced_left>0 else 1.0)
            risk_usd=eq*r
            # qty from risk
            dist_usd_per_unit=to_usd(s,dist,fill)
            qty=math.floor(risk_usd/dist_usd_per_unit)
            if qty<=0: blocked_counts['notional']+=1; continue  # GPW fix: share price too high for risk budget (e.g. LPP)
            notional_usd = (qty*fill if not is_fx(s) else (qty*fill if FX[s]=='quote' else qty))
            unit_notional=notional_usd/max(qty,1)
            maxq=math.floor(cfg.max_pos_notional*eq/unit_notional)
            if qty>maxq: qty=maxq
            if qty<=0: blocked_counts['notional']+=1; continue
            gross=sum((p['qty']*last_close[x] if not is_fx(x) else (p['qty']*last_close[x] if FX[x]=='quote' else p['qty'])) for x,p in pos.items())
            if gross+qty*unit_notional>cfg.max_gross*eq: blocked_counts['notional']+=1; continue
            if len(pos)>=cfg.max_pos: blocked_counts['max_pos']+=1; continue
            open_risk=sum(max(0.0,to_usd(x,(p['entry']-p['stop'])*p['dir']*p['qty'],last_close[x])) for x,p in pos.items())
            this_risk=to_usd(s,dist*qty,fill)
            if open_risk+this_risk>cfg.max_open_risk*eq: blocked_counts['open_risk']+=1; continue
            if daily_rets is not None and pos:
                n=0; hist=daily_rets.loc[:pd.Timestamp(d)].iloc[-cfg.corr_win-1:-1]
                for x,p in pos.items():
                    if s in hist and x in hist:
                        cc=(hist[s]*dirn).corr(hist[x]*p['dir'])
                        if cc>cfg.corr_thr: n+=1
                if n>=cfg.max_corr_pos: blocked_counts['corr']+=1; continue
            if reduced_left>0: reduced_left-=1
            tgt=None
            if strat.get('target_R'): tgt=fill+dirn*dist*strat['target_R']
            pos[s]=dict(dir=dirn,qty=qty,entry=fill,stop=o['stop'],stop0=o['stop'],risk_usd=this_risk,
                        t=t,bars=0,realized=0.0,partial=False,be=False,tgt=tgt,dist=dist)
            last_close[s]=op
        pending=[]
        # ---- intrabar: stops / partial / target  (conservative ordering)
        for s in list(pos):
            p=pos[s]; op,hi,lo=A[s]['Open'][i],A[s]['High'][i],A[s]['Low'][i]
            if np.isnan(op): continue
            if p['t']!=t: p['bars']+=1
            dirn=p['dir']
            def hit_stop(level, price_lo, price_hi):
                return price_lo<=level if dirn>0 else price_hi>=level
            # time/sig exit scheduled at this open
            if p.get('exit_next'):
                close(s,op,t,p['exit_next']); continue
            # gap through stop at open
            if (dirn>0 and op<=p['stop']) or (dirn<0 and op>=p['stop']):
                close(s,op,t,'stop_gap'); continue
            if hit_stop(p['stop'],lo,hi):
                close(s,p['stop'],t,'stop' if not p['be'] else 'stop_be/trail'); continue
            fav = hi if dirn>0 else lo
            oneR=p['entry']+dirn*p['dist']
            if strat.get('partial_R') and not p['partial'] and (fav-strat['partial_R']*0 - (p['entry']+dirn*p['dist']*strat['partial_R']))*dirn>=0:
                lvl=p['entry']+dirn*p['dist']*strat['partial_R']
                close(s,lvl,t,'partial',frac=0.5); p['partial']=True
                if s not in pos: continue
            if strat.get('be_R') and not p['be'] and (fav-(p['entry']+dirn*p['dist']*strat['be_R']))*dirn>=0:
                newst=p['entry']+dirn*cost(s,p['entry'],cfg)*2  # BE incl. costs
                if (newst-p['stop'])*dirn>0: p['stop']=newst
                p['be']=True
                # conservative: if bar also reaches BE after the 1R touch, assume exit at BE
                if hit_stop(p['stop'],lo,hi):
                    close(s,p['stop'],t,'stop_be/trail'); continue
            if p['tgt'] is not None and (fav-p['tgt'])*dirn>=0:
                close(s,p['tgt'],t,'target'); continue
        # ---- close: mark, update trails, exits, new signals
        for s in F:
            c=A[s]['Close'][i]
            if not np.isnan(c): last_close[s]=c
        eq=equity()
        curve.append((t,eq))
        peak=max(peak,eq)
        if not killed and eq<=peak*(1-cfg.dd_kill):
            killed=t
            for s in list(pos): pos[s]['exit_next']='dd_kill'
        if eq<=day_start_eq*(1-cfg.daily_stop): block_day=d if not strat.get('intraday') else d
        # daily bars: block next trading day
        if not strat.get('intraday') and eq<=day_start_eq*(1-cfg.daily_stop): block_day=('next',d)
        if eq<=week_start_eq*(1-cfg.weekly_stop): block_week=wk
        for s in list(pos):
            p=pos[s]
            if np.isnan(A[s]['Close'][i]): continue
            dirn=p['dir']
            tcol='trail_long' if dirn>0 else 'trail_short'
            if strat.get('trail') and (p['be'] or p['partial'] or strat.get('trail_always')) and tcol in A[s]:
                tl=A[s][tcol][i]
                if not np.isnan(tl) and (tl-p['stop'])*dirn>0: p['stop']=tl
            ecol='exit_long' if dirn>0 else 'exit_short'
            if ecol in A[s] and A[s][ecol][i]==True: p['exit_next']='signal_exit'
            if strat.get('max_bars') and p['bars']>=strat['max_bars']: p['exit_next']='time'
        if killed: continue
        cands=[]
        for s in F:
            sg=A[s]['sig'][i]
            if sg==sg and sg!=0 and s not in pos and not np.isnan(A[s]['stop'][i]):
                cands.append(dict(sym=s,dir=int(sg),stop=A[s]['stop'][i],score=A[s]['score'][i]))
        cands.sort(key=lambda o:-(o['score'] if o['score']==o['score'] else -1e9))
        pending=cands
        # resolve 'next day' block marker for daily mode
        if isinstance(block_day,tuple):
            nxt=idx[i+1].date() if i+1<len(idx) else None
            block_day=nxt
    # close at end
    for s in list(pos): close(s,last_close[s],idx[-1],'end')
    curve=pd.Series(dict(curve))
    return dict(trades=pd.DataFrame(trades),curve=curve,killed=killed,blocked=blocked_counts,name=name)

def stats(res, cfg=None):
    cfg=cfg or Cfg(); tr=res['trades']; cv=res['curve']
    out=dict(name=res['name'])
    n=len(tr); out['trades']=n
    if n==0: return out
    w=tr[tr.R>0]; l=tr[tr.R<=0]
    out['win_rate']=len(w)/n
    out['avg_win_R']=w.R.mean() if len(w) else 0
    out['avg_loss_R']=l.R.mean() if len(l) else 0
    out['expectancy_R']=tr.R.mean()
    out['profit_factor']=w.pnl.sum()/abs(l.pnl.sum()) if len(l) and l.pnl.sum()!=0 else np.inf
    dd=(cv/cv.cummax()-1).min(); out['max_dd']=-dd
    yrs=(cv.index[-1]-cv.index[0]).days/365.25
    out['cagr']=(cv.iloc[-1]/cv.iloc[0])**(1/yrs)-1 if yrs>0 else np.nan
    out['final_eq']=cv.iloc[-1]; out['years']=yrs
    out['killed']=str(res['killed']) if res['killed'] is not None else ''
    out['accept']= (out['expectancy_R']>0) and (out['max_dd']<=0.15) and res['killed'] is None
    return out
