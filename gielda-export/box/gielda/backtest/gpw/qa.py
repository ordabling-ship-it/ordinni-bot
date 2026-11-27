import pandas as pd, numpy as np, glob, os
rows=[]
for f in sorted(glob.glob('data/*_1d.csv')):
    s=os.path.basename(f)[:-7]; d=pd.read_csv(f,index_col=0,parse_dates=True)
    d=d[d.index>='2018-01-01']
    if len(d)<300: rows.append(dict(sym=s,bars=len(d))); 
    r=d.Close.pct_change()
    to=(d.Close*d.Volume)
    rows.append(dict(sym=s,bars=len(d),first=d.index[0].date(),zero_vol=(d.Volume==0).mean(),
        flat=((d.High==d.Low)).mean(),bad_hl=((d.High<d[['Open','Close']].max(axis=1)*0.999)|(d.Low>d[['Open','Close']].min(axis=1)*1.001)).sum(),
        jumps25=(r.abs()>0.25).sum(),maxjump=r.abs().max(),
        med_to_mln=to.median()/1e6, med_to_12m_mln=to.tail(250).median()/1e6))
q=pd.DataFrame(rows).drop_duplicates('sym',keep='last').sort_values('med_to_mln',ascending=False)
q.to_csv('data_quality.csv',index=False); pd.set_option('display.width',250); print(q.round(3).to_string(index=False))
