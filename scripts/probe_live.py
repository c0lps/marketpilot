"""Bounded, redacted endpoint probe; writes only public market data/status."""
import asyncio,json,time
from pathlib import Path
import httpx,websockets
from datetime import datetime,timezone
async def main():
 report={}
 async with httpx.AsyncClient(trust_env=False,base_url='http://127.0.0.1:8787',timeout=120) as c:
  for route in ['health','quote/AAPL','quote/MSFT','quote/NVDA','news/NVDA','signals/NVDA','runs']:
   start=time.monotonic(); r=await c.get('/api/'+route);data=r.json();d=data.get('data',{})
   report[route]={'http_status':r.status_code,'seconds':round(time.monotonic()-start,3),'status':data.get('status'),'source':data.get('source'),'timestamp':data.get('timestamp')}
   if route.startswith('news'): report[route].update(count=len(d.get('items',[])),finbert=d.get('sentiment',{}).get('status'),summary=d.get('summary',{}).get('status'),summary_error=d.get('summary',{}).get('reason'))
   if route=='health': report[route]['vibe']=data.get('vibe')
 async with websockets.connect('ws://127.0.0.1:8787/ws') as ws:
  await ws.send(json.dumps({'type':'subscribe','symbols':['AAPL','MSFT','NVDA']}))
  seen={}; start=time.monotonic()
  while len(seen)<3 and time.monotonic()-start<35:
   m=json.loads(await asyncio.wait_for(ws.recv(),20))
   if m.get('type')=='quote':seen[m['quote']['data']['ticker']]=(datetime.now(timezone.utc)-datetime.fromisoformat(m['sent_at'])).total_seconds()
  report['websocket']={'symbols':list(seen),'send_to_receive_seconds':seen}
 Path('docs/live-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
 print(json.dumps(report,ensure_ascii=False,indent=2))
asyncio.run(main())
