"""Quote-only connectivity probe. Never prints credentials/accounts or raw errors.
Run with MarketPilot's .venv: python scripts/probe_futu_flow.py NVDA
"""
import asyncio,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from marketpilot.adapters.futu_flow import FutuFlowAdapter
async def main():
    r=await FutuFlowAdapter().money_flow(sys.argv[1] if len(sys.argv)>1 else 'NVDA');d=r['data']
    print(json.dumps({'ticker':d['ticker'],'status':r['status'],'source':r['source'],'source_time':r['timestamp'],'distribution_buckets':len(d['distribution']),'intraday_points':len(d['curve']),'historical_points':{k:len(v['curve']) for k,v in d['views'].items()},'reason':d.get('reason'),'errors':d.get('errors')},ensure_ascii=False,indent=2))
asyncio.run(main())
