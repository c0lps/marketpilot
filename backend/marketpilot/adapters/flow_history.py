"""Polygon pagination with explicit coverage. Complete sessions only enter history."""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlparse
import asyncio
from ..analytics.flow import classify_trades,aggregate_flow
from ..models import envelope
from ..config import setting
NY=ZoneInfo('America/New_York')
async def fetch_day(http,symbol,day):
    key=setting('POLYGON_API_KEY')
    if not key:return envelope({'ticker':symbol,'reason':'POLYGON_API_KEY required'},'Polygon','unknown','unavailable')
    start=datetime.fromisoformat(day).replace(tzinfo=NY);end=start+timedelta(days=1)
    async def pages(kind):
        url=f'https://api.polygon.io/v3/{kind}/{symbol}'
        params={'timestamp.gte':int(start.timestamp()*1e9),'timestamp.lt':int(end.timestamp()*1e9),'limit':50000,'sort':'timestamp','order':'asc','apiKey':key}
        rows=[];complete=False
        for _ in range(10):
            data=(await http.get(url,params=params)).json(); rows.extend(data.get('results',[]));nxt=data.get('next_url')
            if not nxt:complete=True;break
            parsed=urlparse(nxt)
            if parsed.scheme!='https' or parsed.netloc!='api.polygon.io' or not parsed.path.startswith('/v3/'):break
            url=nxt;params={'apiKey':key}
        return rows,complete
    (trades,tc),(quotes,qc)=await asyncio.gather(pages('trades'),pages('quotes'))
    ts=[{'time':x['sip_timestamp']/1e9,'price':x['price'],'size':x['size']} for x in trades]
    qs=[{'time':x['sip_timestamp']/1e9,'bid':x['bid_price'],'ask':x['ask_price']} for x in quotes]
    all_rows=classify_trades(ts,qs);data=aggregate_flow(all_rows)
    complete=tc and qc and bool(ts) and bool(qs) and end<datetime.now(NY)
    data.update(ticker=symbol,day=day,complete_session=complete,coverage={'trade_pagination_complete':tc,'quote_pagination_complete':qc,'quote_count':len(qs),'trade_count':len(ts),'max_pages_per_feed':10},limitations='SIP order, 0-second quote lag and 10-second quote-age limit; trade corrections/conditions are not fully reconstructed. No institutional identity inference.')
    # Bound payload size while preserving computed totals and full-day coverage flags.
    data['trades']=sorted(all_rows,key=lambda x:x['notional'],reverse=True)[:200]
    by_minute={}
    for point in data['curve']:by_minute[int(point['time']//60)*60]={**point,'time':int(point['time']//60)*60}
    data['curve']=[point for _,point in sorted(by_minute.items())]
    stamp=datetime.fromtimestamp(ts[-1]['time'],timezone.utc).isoformat() if ts else None
    return envelope(data,'Polygon SIP trades + quotes','entitlement dependent',status='ok' if tc and qc and ts and qs else 'partial' if ts else 'unavailable',timestamp=stamp)

def cumulative(history,required_dates):
    days={x['data']['day']:x['data'] for x in history if x.get('data',{}).get('complete_session')}
    result={}
    for count in (5,20):
        required=required_dates[-count:]
        available=[d for d in required if d in days]
        result[f'history_{count}d']={'net':sum(days[d]['net'] for d in required) if len(required)==count and len(available)==count else None,'available_sessions':len(available),'required_sessions':count,'missing_dates':[d for d in required if d not in days]}
    return result

def period_flow(history, current, required_dates):
    """Only sum a window when every requested session has four-bucket data."""
    days={x['data']['day']:x['data'] for x in history if x.get('data',{}).get('complete_session') and x['data'].get('distribution')}
    if current.get('day') and current.get('distribution'):days[current['day']]=current
    available=[day for day in required_dates if day in days]
    missing=[day for day in required_dates if day not in days]
    totals={k:{'buy':0.,'sell':0.,'unknown':0.} for k in ('small','medium','large','extra_large')}
    curve=[];net=0.;bucket_net={k:0. for k in totals}
    # A cumulative line must not bridge a missing trading day.
    for day in required_dates:
        if day not in days:break
        item=days[day];net+=item['net']
        for bucket in totals:
            for side in totals[bucket]:totals[bucket][side]+=item['distribution'][bucket][side]
            bucket_net[bucket]+=item['distribution'][bucket]['buy']-item['distribution'][bucket]['sell']
        stamp=datetime.fromisoformat(day).replace(hour=16,tzinfo=NY).timestamp()
        curve.append({'time':int(stamp),'net':net,**bucket_net})
    return {'distribution':totals if not missing else {},'net':net if not missing else None,'curve':curve if not missing else [],'available_sessions':len(available),'required_sessions':len(required_dates),'missing_dates':missing,'complete_session':not missing and all(days[d].get('complete_session') for d in required_dates),'day':required_dates[-1] if required_dates else None,'unit':'USD'}
