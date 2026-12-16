import asyncio,math
from datetime import datetime, timezone
import pandas as pd
import yfinance as yf
from ..models import envelope
from ..config import setting
from .http import SourceError

INTERVALS={'1m':'5d','5m':'1mo','15m':'1mo','1h':'3mo','1d':'1y','1wk':'5y'}
SECTORS={'XLK':'Technology','XLF':'Financials','XLV':'Healthcare','XLY':'Consumer discretionary','XLP':'Consumer staples','XLE':'Energy','XLI':'Industrials','XLB':'Materials','XLU':'Utilities','XLRE':'Real estate','XLC':'Communication'}
class MarketAdapter:
    def __init__(self,http): self.http=http
    async def history(self,symbol,interval='1d',range_override=None,allow_yfinance_fallback=True):
        if interval not in INTERVALS: raise ValueError('Unsupported interval')
        try:
            r=await self.http.get(f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}',params={'interval':interval,'range':range_override or INTERVALS[interval],'includePrePost':'true'})
            result=r.json()['chart']['result'][0]
            q=result['indicators']['quote'][0]; rows=[]
            for i,ts in enumerate(result.get('timestamp',[])):
                row={k:q.get(k,[None]*len(result['timestamp']))[i] for k in ('open','high','low','close','volume')}
                adjusted=(result['indicators'].get('adjclose') or [{}])[0].get('adjclose',[])
                if i<len(adjusted):row['adj_close']=adjusted[i]
                if any(row[k] is None for k in ('open','high','low','close')): continue
                rows.append(dict(time=ts,**row))
            meta=result['meta']
        except Exception as exc:
            # Quote failures must honor HTTP cooldowns and cancellation; historical
            # downloads retain the existing optional yfinance recovery path.
            if not allow_yfinance_fallback or isinstance(exc,SourceError) and exc.code in ('rate_limited','source_backoff','access_denied'):raise
            def fetch():
                frame=yf.Ticker(symbol).history(period=range_override or INTERVALS[interval],interval=interval,prepost=True,auto_adjust=False)
                return [dict(time=int(idx.timestamp()),open=float(r.Open),high=float(r.High),low=float(r.Low),close=float(r.Close),volume=float(r.Volume)) for idx,r in frame.iterrows()]
            rows=await asyncio.to_thread(fetch); meta={}
        if not rows: raise ValueError('No price history returned')
        return envelope({'ticker':symbol,'interval':interval,'bars':rows,'meta':{k:meta.get(k) for k in ('exchangeName','currency','regularMarketTime','regularMarketPrice','chartPreviousClose','previousClose','currentTradingPeriod','shortName','exchangeTimezoneName','regularMarketDayHigh','regularMarketDayLow','regularMarketOpen','regularMarketVolume')}},'Yahoo Finance','provider delay unverified',timestamp=datetime.fromtimestamp(rows[-1]['time'],timezone.utc).isoformat())
    async def quote(self,symbol):
        key=setting('FINNHUB_API_KEY')
        if key:
            try:
                r=(await self.http.get('https://finnhub.io/api/v1/quote',params={'symbol':symbol,'token':key})).json()
                if r.get('c') and r.get('t'):
                    return envelope({'ticker':symbol,'price':r['c'],'change_pct':r.get('dp'),'previous_close':r.get('pc'),'session':'provider-defined'},'Finnhub','entitlement-dependent; not verified realtime',timestamp=datetime.fromtimestamp(r['t'],timezone.utc).isoformat())
            except Exception: pass
        h=await self.history(symbol,'1m',range_override='1d',allow_yfinance_fallback=False); bars=h['data']['bars']; meta=h['data']['meta']; last=bars[-1]
        # previousClose is the prior session close; chartPreviousClose may be the 5-day range start.
        prev=meta.get('previousClose')
        price=last['close']
        return envelope(stock_quote_data(symbol,last,meta),'Yahoo Finance','provider delay unverified',timestamp=datetime.fromtimestamp(last['time'],timezone.utc).isoformat())

def session_at(ts,periods):
    for name,period in (periods or {}).items():
        if isinstance(period,dict) and period.get('start',0)<=ts<period.get('end',0): return name
    return 'unknown / last available trade'


def positive(value):return isinstance(value,(int,float)) and math.isfinite(value) and value>0

def stock_quote_data(symbol,last,meta):
    prev=meta.get('previousClose');price=last['close'];session=session_at(last['time'],meta.get('currentTradingPeriod'))
    regular=None;extended=None
    if positive(meta.get('regularMarketPrice')) and meta.get('regularMarketTime'):
        rp=meta['regularMarketPrice'];rt=meta['regularMarketTime']
        regular={'price':rp,'timestamp':datetime.fromtimestamp(rt,timezone.utc).isoformat(),'change':rp-prev if positive(prev) else None,
                 'change_pct':(rp/prev-1)*100 if positive(prev) else None,'reference':'previous regular-session close'}
        if session in ('pre','post') and last['time']>rt:
            extended={'price':price,'timestamp':datetime.fromtimestamp(last['time'],timezone.utc).isoformat(),'session':session,
                      'change':price-rp,'change_pct':(price/rp-1)*100,'reference':'last regular-session price'}
    return {'ticker':symbol,'name':meta.get('shortName'),'currency':meta.get('currency'),'price':price,
            'change_pct':(price/prev-1)*100 if positive(prev) else None,'previous_close':prev,'session':session,
            'session_scope':'session of last observed trade, not current session','observed_trade_date':datetime.fromtimestamp(last['time'],timezone.utc).date().isoformat(),
            'regular':regular,'extended':extended,'day_high':meta.get('regularMarketDayHigh'),'day_low':meta.get('regularMarketDayLow'),
            'day_open':meta.get('regularMarketOpen'),'regular_volume':meta.get('regularMarketVolume')}
