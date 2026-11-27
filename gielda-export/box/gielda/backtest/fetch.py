import yfinance as yf, pandas as pd, os
os.makedirs('data', exist_ok=True)
EQ=['SPY','QQQ','IWM','DIA','GLD','TLT','XLK','XLF','XLE','AAPL','MSFT','NVDA','AMZN','GOOGL','META']
FX=['EURUSD=X','GBPUSD=X','USDJPY=X','AUDUSD=X','USDCHF=X','USDCAD=X']
for t in EQ+FX:
    d=yf.download(t,start='2017-01-01',end='2026-11-23',auto_adjust=True,progress=False)
    if isinstance(d.columns,pd.MultiIndex): d.columns=d.columns.get_level_values(0)
    d.to_csv(f'data/{t}_1d.csv'); 
    h=yf.download(t,period='730d',interval='1h',auto_adjust=True,progress=False)
    if isinstance(h.columns,pd.MultiIndex): h.columns=h.columns.get_level_values(0)
    h.to_csv(f'data/{t}_1h.csv')
    print(t,len(d),d.index.min().date() if len(d) else None,d.index.max().date() if len(d) else None,'1h',len(h))
