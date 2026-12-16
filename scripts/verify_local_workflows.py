"""Read-only app checks by default; --demo creates a local Jev fixture run, never cloud inference."""
import argparse,asyncio,json,time
from pathlib import Path
import httpx

async def main():
 parser=argparse.ArgumentParser();parser.add_argument('--demo',action='store_true');args=parser.parse_args();report={}
 async with httpx.AsyncClient(base_url='http://127.0.0.1:8787',trust_env=False,timeout=15) as client:
  state=(await client.get('/api/workspace/status')).json()['integrations']
  report['services']={k:{'available':state[k]['available'],'note':state[k].get('note'),'mode':state[k].get('mode'),'workflow_ready':state[k].get('workflow_ready')} for k in ('jev','mirofish')}
  projects=(await client.get('/api/mirofish/projects')).json();report['mirofish_projects']=len(projects.get('items',[]))
  if args.demo:
   body={'name':'MarketPilot 联合工作台验证（模拟）','mode':'demo','rows':['接口报错无法使用','账单退款问题','购买套餐咨询','不清楚，待复核']*4,'questions':{'classification':{'type':'choice','instructions':'分类客服问题（仅模拟验证）','criteria':{'billing':'账单','technical':'技术','sales':'销售','other':'其他'}}}}
   r=await client.post('/api/jev/jobs',json=body);r.raise_for_status();id=r.json()['id']
   p=await client.post('/api/jev/runs/'+id+'/pause',json={});p.raise_for_status();report['pause']=p.json()['status']
   deadline=time.monotonic()+20
   while time.monotonic()<deadline:
    row=(await client.get('/api/jev/runs/'+id)).json()
    if row['status']=='paused':break
    await asyncio.sleep(.3)
   resumed=await client.post('/api/jev/runs/'+id+'/resume',json={});resumed.raise_for_status();report['resume']=resumed.json()['status']
   deadline=time.monotonic()+40
   while time.monotonic()<deadline:
    row=(await client.get('/api/jev/runs/'+id)).json()
    if row['status'] not in ('queued','running','pausing'):break
    await asyncio.sleep(.5)
   report['demo_run']={k:row.get(k) for k in ('id','status','mode','total','done','failed','review','hits')}
   report['demo_run']['only_demo_calls']=all(call['mode']=='demo' for call in row.get('calls',[]))
   report['demo_run']['original_order_preserved']=[item['idx'] for item in row['items']]==list(range(16))
   csv=await client.get('/api/jev/runs/'+id+'/export?format=csv');csv.raise_for_status();report['csv_export']={'status':csv.status_code,'rows':len(csv.text.splitlines())-1}
  history=(await client.get('/api/workflows')).json();report['unified_history']={'items':len(history['items']),'origins':sorted({item['origin'] for item in history['items']}),'warnings':history['warnings']}
 Path(__file__).resolve().parents[1].joinpath('docs/local-workflows-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
asyncio.run(main())
