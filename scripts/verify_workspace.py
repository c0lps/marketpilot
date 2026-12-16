"""Verify the unified UI API. --live runs one short task per engine (LLM usage)."""
import argparse
import asyncio
import json
import time
from pathlib import Path
import httpx

async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',help='Run a bounded research task through each engine; consumes model usage')
    parser.add_argument('--engine',choices=['all','vibe','dexter'],default='all')
    args=parser.parse_args()
    report={'verification':'workspace API and real run artifacts','live_engine_calls':args.live}
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8787',trust_env=False,timeout=15) as client:
        status=(await client.get('/api/workspace/status')).json()
        report['integrations']={k: v.get('available') for k,v in status['integrations'].items() if isinstance(v,dict)}
        runs=(await client.get('/api/runs')).json()
        report['existing_runs']=len(runs.get('data',[]))
        if runs.get('data'):
            id=runs['data'][0]['run_id']
            detail=(await client.get('/api/runs/'+id)).json()
            report['run_detail']={'run_id':id,'metrics':bool(detail.get('data',{}).get('metrics')),'equity_rows':len(detail.get('data',{}).get('equity_curve',[])),'answer_available':bool(detail.get('data',{}).get('answer'))}
        if args.live:
            jobs={}
            question='本次是联合前端接口验证。请仅依据提供的行情上下文，用中文列出代码、数据来源、源时间、延迟标签和资料缺口。不要创建策略或回测，不进行额外检索。'
            for kind in (('vibe','dexter') if args.engine=='all' else (args.engine,)):
                r=await client.post('/api/tasks',json={'kind':kind,'ticker':'NVDA','question':question})
                r.raise_for_status();jobs[kind]=r.json()['id']
            pending=set(jobs);deadline=time.monotonic()+360
            while pending and time.monotonic()<deadline:
                for kind in list(pending):
                    job=(await client.get('/api/tasks/'+jobs[kind])).json()
                    if job['status'] not in ('queued','preparing','running','stopping'):
                        data=(job.get('result') or {}).get('data',{})
                        report[kind]={'id':job['id'],'status':job['status'],'source':(job.get('result') or {}).get('source'),'result_status':(job.get('result') or {}).get('status'),'seconds':job['elapsed_seconds'],'answer_available':bool(data.get('answer') or (data.get('run') or {}).get('answer')),'run_id':data.get('run_id'),'reason':data.get('reason')}
                        print(json.dumps({kind:report[kind]},ensure_ascii=False),flush=True);pending.remove(kind)
                if pending:await asyncio.sleep(2)
            if pending:report['pending']=[{'engine':k,'id':jobs[k]} for k in pending]
        report['task_history_count']=len((await client.get('/api/tasks')).json()['items'])
    path=Path(__file__).resolve().parents[1]/'docs/workspace-verification.json'
    if path.exists():
        previous=json.loads(path.read_text())
        for kind in ('vibe','dexter'):
            if kind not in report and kind in previous:report[kind]=previous[kind]
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2))
asyncio.run(main())
