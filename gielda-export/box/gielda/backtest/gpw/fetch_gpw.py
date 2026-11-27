"""Download daily OHLCV for GPW tickers from yfinance (.WA). stooq CSV endpoint is behind a JS bot-check, so yfinance is used."""
import yfinance as yf, pandas as pd, sys, os
WIG20=['PKO','PKN','PZU','PEO','SPL','LPP','ALE','DNP','KGH','CDR','MBK','PGE','KRU','KTY','BDX','ALR','OPL','CCC','PCO','ZAB','JSW','LTS','CPS','TPE','ACP']
MWIG40=['ASB','ATT','BHW','DOM','ENA','EUR','GPW','GPP','ING','MIL','XTB','11B','TEN','PLW','BFT','WPL','ASE','APR','NEU','AMC','ECH','LWB','PEP','SNT','CBF','DVL','MBR','BNP','CIG','TXT','RBW','ABE','MRC','DAT','VRG','ALL','STP','GRX','1AT','HUG','CAR','ELT','AMB','MLG','BRS','PXM','KER','CMR','DIG','SLV','OND','WTN','ATC','PHN','KGN','ZEP','ECH','ATR']
IDX=['ETFBW20TR','ETFBM40TR','ETFBS80TR','ETFBW20LV','^WIG20','WIG20.WA','^WIG','WIG.WA']
syms=sorted(set(WIG20+MWIG40))
os.makedirs('data',exist_ok=True)
ok=[]
for s in [x+'.WA' for x in syms]+IDX:
    try:
        d=yf.download(s,start='2010-01-01',interval='1d',auto_adjust=True,progress=False,threads=False)
        if d is None or len(d)==0: print('NODATA',s); continue
        if isinstance(d.columns,pd.MultiIndex): d.columns=d.columns.get_level_values(0)
        d=d[['Open','High','Low','Close','Volume']].dropna(subset=['Close'])
        d.to_csv(f'data/{s.replace(".WA","").replace("^","IDX_")}_1d.csv'); ok.append((s,len(d),str(d.index[0].date()),str(d.index[-1].date())))
        print(s,len(d),d.index[0].date(),d.index[-1].date(),flush=True)
    except Exception as e: print('ERR',s,e)
