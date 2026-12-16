"""Bounded watchlist history and explicitly sourced membership filters."""
import asyncio,copy,time,math
from datetime import datetime,timezone,timedelta
from .models import ticker

def history_return(bars,period):
 bars=[b for b in bars if b.get('closed_when_fetched',True)]
 if not bars:return None
 last=bars[-1];day=datetime.fromtimestamp(last['time'],timezone.utc)
 start=datetime(day.year,1,1,tzinfo=timezone.utc) if period=='ytd' else day-timedelta(days=7 if period=='1wk' else 30)
 previous=[b for b in bars if b['time']<=start.timestamp()]
 if not previous:return None
 base=previous[-1].get('adj_close');end=last.get('adj_close')
 return (end/base-1)*100 if isinstance(base,(float,int)) and math.isfinite(base) and base>0 and isinstance(end,(float,int)) and math.isfinite(end) and end>0 else None

async def prepare(service,result,universe,period,symbols):
 data=copy.deepcopy(result['data']);rows=data.get('rows',[]);membership=None
 if universe in ('sp500','nasdaq100'):
  from .market_completion import completion
  membership_result=await completion(service).membership(universe)
  membership=membership_result if membership_result.get('symbols') else None
  data['membership_diagnostic']={k:v for k,v in membership_result.items() if k in ('status','reason')}
  rows=[r for r in rows if membership and r['symbol'] in membership['symbols']]
 elif universe=='watchlist':rows=[r for r in rows if r['symbol'] in symbols]
 data['universe']={'id':universe,'membership':membership,'requested_count':len(membership['symbols']) if membership else len(symbols) if universe=='watchlist' else data.get('source_count'),'covered_count':len(rows)}
 if period!='1d':
  if universe!='watchlist':
   dates=[];expired=0
   for r in rows:
    saved=await asyncio.to_thread(service.store.get,'market-history-return:'+r['symbol'])
    r['change_pct']=None
    if saved:
     history=saved[0];r['return_source']=history
     if time.time()-saved[1]<=86400:
      r['change_pct']=history['values'].get(period)
      if r['change_pct'] is not None:dates.append(history['end_date'])
     else:expired+=1
   data['period_note']='后台源复权收盘价计算；仅展示24小时内取得的缓存。起点为目标日期前最近交易日；不同证券结束日可能不同。'
   data['history_dates']=sorted(set(dates));data['expired_history_count']=expired
  else:
   sem=asyncio.Semaphore(2)
   async def enrich(row):
    async with sem:
     try:
      h=await asyncio.wait_for(service.history(row['symbol'],'1d'),8)
      row['change_pct']=history_return(h.get('data',{}).get('bars',[]),period) if h.get('status') in ('ok','partial') else None
     except Exception:row['change_pct']=None
   for row in rows:row['change_pct']=None
   try:await asyncio.wait_for(asyncio.gather(*(enrich(r) for r in rows[:20])),18)
   except asyncio.TimeoutError:pass
   data['period_note']='仅自选已取得的源复权收盘价；不补缺值，起点为目标日期前最近交易日。'
 data['period']=period;data['rows']=rows
 if period!='1d':data['color_basis']='market-cap weighted source adjusted closed-price returns; '+period+'; missing excluded from weighted return'
 data['missing_price_count']=sum(r.get('price') is None for r in rows)
 data['missing_return_count']=sum(r.get('change_pct') is None for r in rows)
 return {**result,'data':data}
