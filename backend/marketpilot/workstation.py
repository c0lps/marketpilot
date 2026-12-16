"""Local event tracking, release vintages, subscriptions and exports."""
import asyncio, hashlib, json, math, re, time
from datetime import datetime,timezone
from defusedxml import ElementTree as XML
from fastapi import APIRouter,HTTPException,Query
from fastapi.responses import Response
from pydantic import BaseModel,Field
from typing import Literal
from .models import ticker,now
from .catalysts import Catalysts,event
from .news_intelligence import public_document_url,PRESETS
from .instruments import profile

router=APIRouter(prefix='/api')
def service():
 from . import app
 return app.service
def safe_id(value):
 if not re.fullmatch(r'[a-zA-Z0-9\-:]{1,80}',value):raise ValueError('Invalid evidence id')
 return value

def state_update(store,key,changes):
 with store.lock:
  old=store.get(key);value={**(old[0] if old else {}),**changes,'updated_at':now()};store.put(key,value,time.time());return value

class EventState(BaseModel):
 saved:bool|None=None
 status:Literal['unread','following','verified','reviewed','pending']= 'following'
 note:str=Field(default='',max_length=2000)

@router.post('/event-state/{symbol}/{id}')
async def track_event(symbol:str,id:str,body:EventState):
 return await asyncio.to_thread(state_update,service().store,'event-state:'+ticker(symbol)+':'+safe_id(id),body.model_dump(exclude_none=True))

@router.get('/news-inbox')
async def inbox(symbol:str='all',impact_symbols:str=Query(default='',max_length=240)):
 ni=service().news_intelligence;requested=list(dict.fromkeys(ticker(s) for s in impact_symbols.split(',') if s))
 if len(requested)>21:raise ValueError('影响范围最多21只股票')
 symbols=list(dict.fromkeys([*ni.config['watchlist'],*requested])) if symbol=='all' else [ticker(symbol)]
 found={}
 for stock in symbols:
  for row in await ni.events(stock):
   if row['event_id'] not in found:found[row['event_id']]={**row,'related_symbols':[],'tracking_by_symbol':{}}
   entry=found[row['event_id']];entry['stock_impacts']=[p for p in entry.get('stock_impacts',[]) if p['ticker']!=stock]+row.get('stock_impacts',[]);entry['related_symbols'].append(stock);entry['tracking_by_symbol'][stock]=row.get('tracking',{})
   entry['tracking']={**entry.get('tracking',{}),'saved':any(s.get('saved') for s in entry['tracking_by_symbol'].values())}
 return {'events':sorted(found.values(),key=lambda e:e.get('published_at') or e['first_seen_at'],reverse=True)[:300],'watchlist':requested or symbols,'served_at':now()}

@router.get('/calendar/{symbol}')
async def calendar_view(symbol:str,earnings_date:str|None=None):
 svc=service()
 if not hasattr(svc,'catalysts'):svc.catalysts=Catalysts(svc)
 return await svc.catalysts.view(ticker(symbol),earnings_date)

class CalendarEntry(BaseModel):
 title:str=Field(min_length=5,max_length=300)
 scheduled_at:datetime
 scope:str='macro'
 url:str=Field(max_length=1000)
 period:str=Field(default='',max_length=200)
 date_confirmed:bool=False
 time_precision:Literal['date','timestamp']='date'

@router.post('/calendar-entry')
async def calendar_entry(body:CalendarEntry):
 public_document_url(body.url);scope='macro' if body.scope=='macro' else ticker(body.scope)
 if body.scheduled_at.tzinfo is None:raise ValueError('日程需要时区')
 row=event(body.title,body.scheduled_at.astimezone(timezone.utc).isoformat(),'用户提供 · 待核实',body.url,scope,body.time_precision,False)
 row.update(period=body.period or None,source_status='user_supplied',claimed_confirmed=body.date_confirmed)
 def save():
  with service().store.lock:
   old=service().store.get('calendar-manual');rows=[e for e in (old[0] if old else []) if e['id']!=row['id']];rows.append(row);service().store.put('calendar-manual',rows[-500:],time.time())
 await asyncio.to_thread(save);return row

class Vintage(BaseModel):
 actual:float|None=Field(default=None,allow_inf_nan=False)
 consensus:float|None=Field(default=None,allow_inf_nan=False)
 previous:float|None=Field(default=None,allow_inf_nan=False)
 previous_revised:float|None=Field(default=None,allow_inf_nan=False)
 unit:str=Field(min_length=1,max_length=80)
 period:str=Field(min_length=1,max_length=200)
 url:str=Field(max_length=1000)
 published_at:datetime

@router.post('/calendar-values/{id}')
async def release_values(id:str,body:Vintage):
 safe_id(id);public_document_url(body.url)
 if body.published_at.tzinfo is None or body.published_at>datetime.now(timezone.utc):raise ValueError('需要已发生、带时区的原始发布时间')
 row={**body.model_dump(mode='json'),'recorded_at':now(),'values_basis':'user_supplied; independently unverified','surprise':round(body.actual-body.consensus,8) if body.actual is not None and body.consensus is not None else None}
 def save():
  with service().store.lock:
   old=service().store.get('calendar-values:'+id);values=old[0] if old else [];values.append(row);service().store.put('calendar-values:'+id,values[-100:],time.time())
 await asyncio.to_thread(save);return row

class SubscriptionPreview(BaseModel):
 url:str=Field(max_length=1000)
@router.post('/subscriptions/preview')
async def preview(body:SubscriptionPreview):
 public_document_url(body.url)
 r=await service().http.get(body.url,follow_redirects=False,timeout=8)
 if r.is_redirect or len(r.content)>1000000:raise ValueError('订阅重定向或过大，需核对')
 import feedparser
 parsed=await asyncio.to_thread(feedparser.parse,r.content)
 if not parsed.entries:raise ValueError('没有有效 RSS/Atom 条目')
 return {'name':parsed.feed.get('title','订阅'),'items':[{'title':e.get('title',''),'url':e.get('link',''),'published':e.get('published') or e.get('updated')} for e in parsed.entries[:5]],'status':'preview_only','note':'预览不是事实核实或延迟验证；保存后才持续采集'}
class OPML(BaseModel):
 text:str=Field(max_length=500000)
 symbol:str
@router.post('/subscriptions/opml')
async def import_opml(body:OPML):
 symbol=ticker(body.symbol)
 try:root=XML.fromstring(body.text)
 except Exception:raise ValueError('OPML 不是有效、安全的 XML') from None
 accepted=[];rejected=[]
 for node in root.iter('outline'):
  url=node.attrib.get('xmlUrl')
  if not url:continue
  try:public_document_url(url)
  except ValueError:rejected.append({'url':url,'reason':'非允许的公开来源域名'});continue
  if any(s['url']==url for s in accepted):continue
  accepted.append({'id':'rss-'+hashlib.sha256(url.encode()).hexdigest()[:8],'name':(node.attrib.get('title') or node.attrib.get('text') or 'RSS')[:100],'url':url,'scope':symbol,'kind':'rss','interval':300,'enabled':True})
  if len(accepted)>=10:break
 return {'sources':accepted,'rejected':rejected,'status':'draft_only'}

@router.get('/reports/{id}/export')
async def export_report(id:str,format:Literal['md','html','json']='md'):
 from . import app
 job=await app.workspace.get(safe_id(id))
 if not job:raise HTTPException(404,'Unknown report')
 result=job.get('result') or {};answer=(result.get('data') or {}).get('answer') or ''
 metadata={k:job.get(k) for k in ['id','ticker','kind','actual_engine','created_at','finished_at','evidence_status','evidence_limitations']}
 text='# '+job['ticker']+' 研究记录\n\n'+json.dumps(metadata,ensure_ascii=False,indent=2)+'\n\n'+answer
 if format=='json':text=json.dumps({'metadata':metadata,'result':result,'evidence':job.get('evidence',[])},ensure_ascii=False,indent=2)
 elif format=='html':
  import html
  text='<meta charset="utf-8"><title>MarketPilot research</title><style>body{max-width:900px;margin:40px auto;font:16px/1.7 sans-serif}pre{white-space:pre-wrap;overflow-wrap:anywhere}@media print{body{margin:0}}</style><pre>'+html.escape(text)+'</pre>'
 return Response(text,media_type={'md':'text/markdown','html':'text/html','json':'application/json'}[format],headers={'Content-Disposition':f'attachment; filename="marketpilot-{job["ticker"]}-{id}.{format}"'})

@router.get("/event-history/{id}")
async def event_history(id:str):return {"versions":await asyncio.to_thread(service().store.news_revisions,safe_id(id))}

@router.get('/multi-timeframe/{symbol}')
async def multi_timeframe(symbol:str,base:str='5m',confirm:str='15m',as_of:int|None=Query(default=None,ge=0)):
 from .analytics.multi_timeframe import PAIRS,study
 stock=ticker(symbol)
 if (base,confirm) not in PAIRS:raise HTTPException(422,'仅支持5m/15m、15m/1h、1h/1d周期组合')
 async def history(interval):
  try:return await service().history(stock,interval,include_indicators=False)
  except Exception:return {'status':'unavailable','source':None,'timestamp':None,'retrieved_at':None,'data':{'bars':[]}}
 frames=await asyncio.gather(history(base),history(confirm))
 return await asyncio.to_thread(study,stock,base,confirm,frames,as_of)

from .analytics.mtf_backtest import Settings as MTFBacktestSettings

class MTFBacktestRequest(BaseModel):
 model_config={'extra':'forbid'}
 base:str='5m'
 confirm:str='15m'
 as_of:int|None=Field(default=None,ge=0)
 settings:MTFBacktestSettings=Field(default_factory=MTFBacktestSettings)

_mtf_persist_lock=asyncio.Lock()

def mtf_public_report(report):
 # Full source bars are retained locally for reproducibility; ordinary UI reads
 # use metadata. Only the explicit export includes the captured input snapshot.
 from .analytics.mtf_backtest import LEGACY_WARNING
 return {**report,'compatibility_warning':LEGACY_WARNING if report.get('engine')=='mtf-execution-v1' else None,
         'source_evidence':[{k:v for k,v in source.items() if k!='bars'}|
         {'bars_count':len(source.get('bars',[]))} for source in report.get('source_evidence',[])]}

@router.post('/multi-timeframe/{symbol}/backtest')
async def mtf_backtest_run(symbol:str,body:MTFBacktestRequest):
 from .analytics.multi_timeframe import PAIRS
 from .analytics.mtf_backtest import run
 stock=ticker(symbol);svc=service()
 if (body.base,body.confirm) not in PAIRS:raise HTTPException(422,'不支持的多周期组合')
 async def history(interval):
  try:return await svc.history(stock,interval,include_indicators=False)
  except Exception:return {'status':'unavailable','data':{'bars':[]}}
 frames=await asyncio.gather(history(body.base),history(body.confirm))
 report=await asyncio.to_thread(run,stock,body.base,body.confirm,frames,body.settings,body.as_of)
 if report['status']!='completed':return report
 async with _mtf_persist_lock:
  saved=await asyncio.to_thread(svc.store.snapshot,report['id'])
  if saved and saved.get('engine')==report['engine']:return {**mtf_public_report(saved),'cache_hit':True}
  await asyncio.to_thread(svc.store.save,report['id'],'mtf_backtest',stock,report)
 return mtf_public_report(report)

@router.get('/multi-timeframe-backtests/{symbol}')
async def mtf_backtest_history(symbol:str):
 from .analytics.mtf_backtest import READABLE_ENGINES
 reports=await asyncio.to_thread(service().store.history,'mtf_backtest',ticker(symbol),20)
 return {'items':[{k:r.get(k) for k in ('id','ticker','base','confirm','created_at','currency','parameters','engine')}|
         {'metrics':r.get('result',{}).get('metrics',{})} for r in reports if r.get('engine') in READABLE_ENGINES]}

async def mtf_saved_report(id):
 from .analytics.mtf_backtest import READABLE_ENGINES
 if not re.fullmatch(r'mtf-bt-[a-f0-9]{24}',id):raise HTTPException(404,'未找到本地回测')
 report=await asyncio.to_thread(service().store.snapshot,id)
 if not report or report.get('engine') not in READABLE_ENGINES:raise HTTPException(404,'未找到本地回测')
 return report

@router.get('/multi-timeframe-backtest/{id}/study')
async def mtf_snapshot_study(id:str,as_of:int|None=Query(default=None,ge=0)):
 from .analytics.mtf_snapshot import replay,SnapshotError
 report=await mtf_saved_report(id)
 try:return await asyncio.to_thread(replay,report,as_of)
 except SnapshotError as exc:raise HTTPException(409,str(exc)) from None

@router.get('/multi-timeframe-backtest/{id}')
async def mtf_backtest_report(id:str,export:bool=False):
 report=await mtf_saved_report(id)
 if export:return Response(json.dumps(report,ensure_ascii=False,allow_nan=False),media_type='application/json',
                           headers={'Content-Disposition':f'attachment; filename="{id}.json"'})
 return mtf_public_report(report)

@router.get('/chart-view/{symbol}')
async def chart_view(symbol:str,interval:str='1d',as_of:int|None=None,fast:int=Query(default=20,ge=2,le=200),slow:int=Query(default=50,ge=2,le=200),kdj_length:int=Query(default=9,ge=2,le=60),crsi_rank:int=Query(default=100,ge=10,le=200),bar_time:int|None=None):
 from .analytics.indicators import indicators,extra_indicators
 import pandas as pd
 h=await service().history(ticker(symbol),interval);bars=h.get('data',{}).get('bars',[])
 from .analytics.replay import bar_end
 try:clock=datetime.fromisoformat(h['retrieved_at'].replace('Z','+00:00')).timestamp()
 except (KeyError,ValueError):clock=datetime.now(timezone.utc).timestamp()
 if bar_time is not None:
  bars=[b for b in bars if b['time']<=bar_time and bar_end(b['time'],interval)[0]<=clock]
  as_of=bar_end(bars[-1]['time'],interval)[0] if bars else None
 elif as_of is not None:bars=[b for b in bars if bar_end(b['time'],interval)[0]<=min(as_of,clock)]
 values=await asyncio.to_thread(indicators,bars)
 if bars:
  extra=extra_indicators(pd.DataFrame(bars),kdj_length=kdj_length,crsi_rank=crsi_rank)
  for key,column in extra.items():
   values.setdefault('series',{})[key]=[{'time':b['time'],'value':float(v)} for b,v in zip(bars,column) if pd.notna(v)]
   values.setdefault('latest',{})[key]=float(column.iloc[-1]) if pd.notna(column.iloc[-1]) else None
  for key,n in [('ma20',fast),('ma50',slow)]:
   average=pd.Series([b['close'] for b in bars]).rolling(n).mean()
   values.setdefault('series',{})[key]=[{'time':b['time'],'value':float(v)} for b,v in zip(bars,average) if pd.notna(v)]
   values.setdefault('latest',{})[key]=float(average.iloc[-1]) if pd.notna(average.iloc[-1]) else None
 return {**h,'timestamp':datetime.fromtimestamp(bars[-1]['time'],timezone.utc).isoformat() if bars else None,'source_snapshot_timestamp':h.get('timestamp'),'data':{'ticker':symbol,'interval':interval,'as_of':as_of,'bars_count':len(bars),'indicators':values,'parameters':{'fast':fast,'slow':slow,'kdj_length':kdj_length,'crsi_rank':crsi_rank}}}

class Membership(BaseModel):
 symbols:list[str]=Field(min_length=1,max_length=1000)
 source_url:str=Field(max_length=1000)
 as_of:str=Field(max_length=30)
@router.post('/universe-memberships/{universe}')
async def membership(universe:Literal['sp500','nasdaq100'],body:Membership):
 from .news_intelligence import clean_url
 if not clean_url(body.source_url) or not body.source_url.startswith('https://'):raise ValueError('需要公开来源链接')
 row={**body.model_dump(),'symbols':list(dict.fromkeys(ticker(s) for s in body.symbols)),'verification':'user_provided; independently unverified','recorded_at':now()}
 await asyncio.to_thread(service().store.put,'universe-memberships:'+universe,row,time.time());return row

class AlertPreferences(BaseModel):
 enabled:bool=True
 cooldown_seconds:int=Field(default=300,ge=60,le=86400)
 hysteresis_pct:float=Field(default=0,ge=0,le=20,allow_inf_nan=False)
 quiet_start:str=Field(default='',pattern=r'^(?:|(?:[01]\d|2[0-3]):[0-5]\d)$')
 quiet_end:str=Field(default='',pattern=r'^(?:|(?:[01]\d|2[0-3]):[0-5]\d)$')
 timezone:Literal['America/New_York','Asia/Shanghai']='America/New_York'
@router.get('/alert-preferences')
async def alert_preferences():
 from . import app
 return await asyncio.to_thread(app.alerts.preferences)
@router.post('/alert-preferences')
async def save_alert_preferences(body:AlertPreferences):
 await asyncio.to_thread(service().store.put,'alert-preferences',body.model_dump(),time.time());return body.model_dump()
@router.post('/alerts-preview')
async def preview_alert(body:dict):
 from .alerts import evaluate,KINDS
 kind=body.get('kind');threshold=body.get('threshold');value=body.get('value')
 if kind not in KINDS or not isinstance(threshold,(float,int)) or not math.isfinite(threshold):raise ValueError('Invalid alert preview')
 return {'matches':evaluate({'kind':kind,'threshold':threshold},{kind:value}),'delivery':'preview_only','note':'仅试算条件；不通过行情新鲜度判定，不创建规则或通知'}

class Toggle(BaseModel):
 enabled:bool
@router.post('/alerts/{id}/toggle')
async def toggle_alert(id:str,body:Toggle):
 from . import app
 row=next((r for r in await asyncio.to_thread(app.alerts.rules) if r['id']==id),None)
 if not row:raise HTTPException(404,'Unknown alert')
 row['enabled']=body.enabled;await asyncio.to_thread(app.alerts.update,row);return row
@router.post('/alert-ack/{id}')
async def alert_ack(id:str):return await asyncio.to_thread(state_update,service().store,'alert-ack:'+safe_id(id),{'read':True})
@router.get('/alert-inbox')
async def alert_inbox():
 from . import app
 output=[]
 for e in app.alerts.events:
  ack=await asyncio.to_thread(service().store.get,'alert-ack:'+e['id']);output.append({**e,'read':bool(ack and ack[0].get('read'))})
 return {'events':output}
