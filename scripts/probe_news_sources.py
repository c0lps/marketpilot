"""One-shot public headline fetch audit; no Service/LLM/FinBERT, no permanent scheduler."""
import asyncio,json,time
from pathlib import Path
from datetime import datetime,timezone
from marketpilot.adapters.http import Http
from marketpilot.adapters.news import NewsAdapter,relevant,deduplicate

async def main():
    http=Http();adapter=NewsAdapter(http);samples=[]
    async def sample(name,fetch):
        start=time.monotonic();started=datetime.now(timezone.utc).isoformat()
        try:
            rows=await fetch();matched=[r for r in rows if relevant(r['title'],'NVDA',adapter.terms.get('NVDA',[]))]
            record={'source':name,'request_started_at':started,'retrieved_at':datetime.now(timezone.utc).isoformat(),
                    'duration_seconds':round(time.monotonic()-start,3),'returned_headlines':len(rows),'relevant_headlines':len(matched),
                    'latest_publication':max((r['published_at'] for r in rows if r.get('published_at')),default=None),
                    'latest_relevant_publication':max((r['published_at'] for r in matched if r.get('published_at')),default=None),'invalid_entries':getattr(rows,'invalid_count',0),'unknown_publication':sum(not r.get('published_at') for r in rows),'status':('partial' if getattr(rows,'invalid_count',0) else 'ok') if rows else 'empty'}
        except Exception as exc:
            rows=[];record={'source':name,'request_started_at':started,'retrieved_at':datetime.now(timezone.utc).isoformat(),'duration_seconds':round(time.monotonic()-start,3),'status':'failed','error':type(exc).__name__}
        samples.append(record);return rows
    try:
        groups=await asyncio.gather(sample('Yahoo search',lambda:adapter.yahoo('NVDA')),sample('Yahoo RSS',lambda:adapter.rss('NVDA')),sample('Google News RSS',lambda:adapter.rss('NVDA',True)))
        unique=deduplicate([row for rows in groups for row in rows]);matched=sorted((r for r in unique if relevant(r['title'],'NVDA',adapter.terms.get('NVDA',[]))),key=lambda r:r.get('published_at') or '',reverse=True)
        result={'samples':samples,'ticker':'NVDA','unique':len(unique),'relevant':len(matched),'delivered':min(30,len(matched)),'latest_delivered_publication':matched[0]['published_at'] if matched else None,'paid_model_calls':0,'limitations':'One snapshot; acquisition duration is not publication-to-detection latency. No publisher first_seen history.'}
        path=Path(__file__).resolve().parents[1]/'data/news-review-20261005/detailed-source-probe.json';path.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2))
    finally:await http.close()

if __name__=='__main__':asyncio.run(main())
