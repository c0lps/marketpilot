"""Optional paid feed backfill. Requires configured Polygon entitlement."""
import argparse,asyncio,json
from datetime import datetime,timedelta,timezone
import exchange_calendars as xcals
from marketpilot.adapters.http import Http
from marketpilot.adapters.flow_history import fetch_day
from marketpilot.storage import Store
from marketpilot.models import ticker
from marketpilot.config import setting
async def main():
 p=argparse.ArgumentParser();p.add_argument('ticker');p.add_argument('--sessions',type=int,default=20);a=p.parse_args();symbol=ticker(a.ticker)
 if not setting('POLYGON_API_KEY'):raise SystemExit('Configure POLYGON_API_KEY locally first')
 end=datetime.now(timezone.utc).date()-timedelta(days=1)
 dates=xcals.get_calendar('XNYS').sessions_in_range(str(end-timedelta(days=60)),str(end))[-min(20,max(1,a.sessions)):]
 h=Http();store=Store()
 try:
  for d in dates:
   day=str(d.date());r=await fetch_day(h,symbol,day)
   if r['data'].get('complete_session'):await asyncio.to_thread(store.save,f'flow-{symbol}-{day}','flow_day',symbol,r)
   print(json.dumps({'day':day,'status':r['status'],'complete':r['data'].get('complete_session',False)}))
 finally:await h.close()
asyncio.run(main())
