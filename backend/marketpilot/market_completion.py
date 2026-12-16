"""Read-only, bounded source maintenance for the personalized workstation."""
import asyncio,csv,hashlib,io,json,re,time,math
from datetime import datetime,timezone
from urllib.parse import urljoin,urlparse
from scrapling import Selector
from fastapi import APIRouter,Query,HTTPException
from pydantic import BaseModel,Field
from typing import Literal
from .models import now,ticker

router=APIRouter(prefix='/api')
def service():
 from .app import service
 return service

def text(node,selector):
 found=node.css(selector)
 return found[0].get_all_text().strip() if found else ''

def numeric(raw):
 """Return a comparable value only with an explicit normalized unit."""
 v=re.sub(r'\s+','',raw or '').replace(',','').replace('−','-')
 m=re.fullmatch(r'(\$)?([-+]?\d+(?:\.\d+)?)([KMB])?(%|bps)?',v)
 if not m:return None,None
 unit='USD' if m[1] else 'percent' if m[4]=='%' else 'bp' if m[4]=='bps' else 'source index/count'
 return float(m[2])*{'K':1000,'M':1e6,'B':1e9,None:1}[m[3]],unit

def parse_economic_page(html):
 page=Selector(html)
 selected=page.css('option[selected]')
 if not any(x.attrib.get('value')=='0' and x.get_all_text().strip()=='UTC' for x in selected):raise ValueError('calendar_timezone_unverified')
 rows=[]
 for tr in page.css('tr[data-country="united states"]'):
  title=text(tr,'.calendar-event');period=text(tr,'.calendar-reference');cells=tr.css(':scope > td')
  if not cells or not title:continue
  date=re.search(r'20\d{2}-\d{2}-\d{2}',cells[0].attrib.get('class',''));clock=text(cells[0],'span')
  if not date:continue
  try:dt=datetime.strptime(date[0]+' '+clock,'%Y-%m-%d %I:%M %p').replace(tzinfo=timezone.utc)
  except ValueError:continue
  from .catalysts import event
  url=urljoin('https://tradingeconomics.com',tr.attrib.get('data-url',''))
  if urlparse(url).hostname!='tradingeconomics.com':continue
  row=event(title,dt.isoformat(),'Trading Economics public calendar',url,confirmed=False)
  values={k:text(tr,'#'+k) for k in ['actual','consensus','previous','revised']}
  parsed={k:numeric(v) for k,v in values.items()}
  actual,unit=parsed['actual'];consensus,cu=parsed['consensus'];previous,pu=parsed['previous'];rev,ru=parsed['revised']
  reference_unit=unit or cu or pu
  # A published numeric value, never the provider's separate model forecast.
  row.update(period=period or None,actual=actual,consensus=consensus if cu==reference_unit else None,previous=previous if pu==reference_unit else None,previous_revised=rev if ru==reference_unit else None,unit=reference_unit,raw_values=values,provider_event_id=tr.attrib.get('data-id'),source_status='ok',values_basis='public_provider_calendar; source publication time unverified',retrieved_at=now(),published_at=None,date_confirmed=False)
  row['surprise']=round(actual-consensus,8) if actual is not None and consensus is not None and cu==unit else None
  rows.append(row)
 if not rows:raise ValueError('no_us_calendar_rows')
 return rows

IR_PAGES={'TSLA':'https://ir.tesla.com/','NVDA':'https://investor.nvidia.com/events-and-presentations/events-and-presentations/default.aspx','AAPL':'https://investor.apple.com/investor-relations/default.aspx','MSFT':'https://www.microsoft.com/en-us/Investor/events/default.aspx'}
def parse_ir_events(html,url,symbol):
 """Only source-provided structured Event dates. No date inference from news titles."""
 from .catalysts import event
 page=Selector(html);rows=[]
 def walk(obj):
  if isinstance(obj,list):
   for x in obj:walk(x)
  elif isinstance(obj,dict):
   if obj.get('@type') in ('Event','BusinessEvent') and obj.get('startDate') and obj.get('name'):
    raw=obj['startDate'];precision='date' if re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw) else 'timestamp'
    try:
     dt=datetime.fromisoformat(raw.replace('Z','+00:00'))
     if precision=='date':
      from zoneinfo import ZoneInfo
      dt=dt.replace(tzinfo=ZoneInfo('America/New_York'))
     if dt.tzinfo is None:return
     link=urljoin(url,obj.get('url') or url)
     if urlparse(link).hostname!=urlparse(url).hostname:link=url
     row=event(obj['name'],dt.astimezone(timezone.utc).isoformat(),symbol+' official IR',link,symbol,precision,True);row['values_basis']='official_ir_event';rows.append(row)
    except (ValueError,TypeError):pass
   for v in obj.values():
    if isinstance(v,(dict,list)):walk(v)
 for script in page.css('script[type="application/ld+json"]'):
  try:walk(json.loads(script.text or ''))
  except (ValueError,TypeError):pass
 return rows

class Completion:
 def __init__(self,svc):self.svc=svc;self.task=None;self.job=None;self.membership_lock=asyncio.Lock();self.economic_lock=asyncio.Lock()
 async def economic(self):
  async with self.economic_lock:
   key='economic-public-calendar-v1';cached=await asyncio.to_thread(self.svc.store.get,key)
   if cached and time.time()-cached[1]<300:return cached[0]
   try:
    r=await asyncio.wait_for(self.svc.http.get('https://tradingeconomics.com/calendar',timeout=3),3.5)
    rows=parse_economic_page(r.text)
    for row in rows:
     k='economic-vintages:'+row['provider_event_id'];old=await asyncio.to_thread(self.svc.store.get,k);versions=old[0] if old else []
     fingerprint=hashlib.sha256(json.dumps(row['raw_values'],sort_keys=True).encode()).hexdigest()
     if not versions or versions[-1]['fingerprint']!=fingerprint:
      versions.append({**{f:row.get(f) for f in ('actual','consensus','previous','previous_revised','unit','period','surprise','raw_values','values_basis','published_at','retrieved_at')},'fingerprint':fingerprint,'recorded_at':now()});await asyncio.to_thread(self.svc.store.put,k,versions[-100:],time.time())
     row['vintages']=versions
    result={'source':'Trading Economics public calendar','url':'https://tradingeconomics.com/calendar','events':rows,'status':'ok','retrieved_at':now(),'note':'公开网页当前窗口；可能延迟，发布时间未验证；不把 Forecast 当 Consensus'}
    await asyncio.to_thread(self.svc.store.put,key,result,time.time());return result
   except Exception as e:return {**(cached[0] if cached else {'source':'Trading Economics public calendar','url':'https://tradingeconomics.com/calendar','events':[]}),'status':'stale' if cached else 'unavailable','reason':getattr(e,'code',type(e).__name__)}
 async def ir(self,symbol):
  from .instruments import profile
  underlying=profile(symbol)['underlying'] or symbol;url=IR_PAGES.get(underlying)
  if not url:return {'source':underlying+' official IR','status':'unavailable','events':[],'reason':'尚未配置该公司官方IR解析器'}
  key='ir-catalysts:'+underlying;cached=await asyncio.to_thread(self.svc.store.get,key)
  if cached and time.time()-cached[1]<1800:return cached[0]
  try:
   r=await asyncio.wait_for(self.svc.http.get(url,timeout=3),3.5);rows=parse_ir_events(r.text,url,underlying)
   result={'source':underlying+' official IR','url':url,'events':rows,'status':'ok' if rows else 'partial','retrieved_at':now(),'reason':None if rows else '未发现可核实的结构化事件日期；可查看官方原页，不能推测'}
   await asyncio.to_thread(self.svc.store.put,key,result,time.time());return result
  except Exception as e:return {**(cached[0] if cached else {'source':underlying+' official IR','url':url,'events':[]}),'status':'stale' if cached else 'unavailable','reason':getattr(e,'code',type(e).__name__)}
 async def corporate(self,symbol,day,kind):
  from .instruments import profile
  from .catalysts import event
  from zoneinfo import ZoneInfo
  key='nasdaq-corporate:'+kind+':'+day;cached=await asyncio.to_thread(self.svc.store.get,key)
  try:
   if cached and time.time()-cached[1]<3600:payload=cached[0]
   else:
    r=await asyncio.wait_for(self.svc.http.get('https://api.nasdaq.com/api/calendar/'+kind,params={'date':day},timeout=3),3.5);payload=r.json().get('data')
    if not isinstance(payload,dict):raise ValueError('calendar_missing')
    payload={**payload,'retrieved_at':now()};await asyncio.to_thread(self.svc.store.put,key,payload,time.time())
   status='ok'
  except Exception as e:
   if not cached:return {'source':'Nasdaq '+kind,'events':[],'status':'unavailable','reason':getattr(e,'code',type(e).__name__)}
   payload=cached[0];status='stale'
  records=(payload.get('calendar') or {}).get('rows') or payload.get('rows') or [];rows=[];related=profile(symbol)['related_symbols']
  for record in records:
   stock=record.get('symbol')
   if stock not in related:continue
   fields=[('executionDate','stock split')] if kind=='splits' else [('dividend_Ex_Date','ex-dividend'),('payment_Date','dividend payment')]
   for field,label in fields:
    try:dt=datetime.strptime(record.get(field,''),'%m/%d/%Y').replace(tzinfo=ZoneInfo('America/New_York'))
    except (ValueError,TypeError):continue
    row=event(stock+' '+label,dt.astimezone(timezone.utc).isoformat(),'Nasdaq '+kind,'https://www.nasdaq.com/market-activity/'+kind,stock,'date',False)
    row.update(values_basis='provider_corporate_calendar; issuer confirmation required',dividend_rate=record.get('dividend_Rate'),split_ratio=record.get('ratio'),announcement_date=record.get('announcement_Date'),query_date=day);rows.append(row)
  return {'source':'Nasdaq '+kind,'url':'https://www.nasdaq.com/market-activity/'+kind,'events':rows,'status':status,'retrieved_at':payload.get('retrieved_at'),'note':'公开日程，除权/派息或拆分日期以发行人原公告确认；无结构化数据时不猜日期'}
 async def membership(self,pool):
  async with self.membership_lock:
   cached=await asyncio.to_thread(self.svc.store.get,'universe-memberships:'+pool)
   if cached and time.time()-cached[1]<86400:return {**cached[0],'status':'ok'}
   try:
    if pool=='sp500':
     repo,path='datasets/s-and-p-500-companies','data/constituents.csv'
    else:repo,path='Gary-Strauss/NASDAQ100_Constituents','data/nasdaq100_constituents.csv'
    r=await self.svc.http.get('https://api.github.com/repos/'+repo+'/commits',params={'path':path,'per_page':1},timeout=8);commit=r.json()[0];sha=commit['sha'];as_of=commit['commit']['committer']['date']
    if (datetime.now(timezone.utc)-datetime.fromisoformat(as_of.replace('Z','+00:00'))).days>35:raise ValueError('membership_source_older_than_35_days')
    r=await self.svc.http.get('https://raw.githubusercontent.com/'+repo+'/'+sha+'/'+path,timeout=8)
    records=list(csv.DictReader(io.StringIO(r.text)));symbols=[]
    for item in records:
     raw=item.get('Symbol') or item.get('Ticker') or item.get('symbol') or item.get('ticker');symbols.append(ticker(raw))
    symbols=list(dict.fromkeys(symbols));lower,upper=(490,510) if pool=='sp500' else (95,110)
    if not lower<=len(symbols)<=upper:raise ValueError('membership_count_out_of_bounds')
    result={'symbols':symbols,'source_url':'https://github.com/'+repo+'/blob/'+sha+'/'+path,'as_of':as_of,'retrieved_at':now(),'source_revision':sha,'verification':'third_party_versioned; not index operator certified','source_type':'automatic_public_dataset','content_hash':hashlib.sha256(r.content).hexdigest()}
    await asyncio.to_thread(self.svc.store.put,'universe-memberships:'+pool,result,time.time());return {**result,'status':'ok'}
   except Exception as e:return {**(cached[0] if cached else {'symbols':[]}), 'status':'stale' if cached else 'unavailable','reason':getattr(e,'code',str(e) if isinstance(e,ValueError) else type(e).__name__)}
 async def start_history(self,pool,symbols,limit,only_missing=False):
  if self.task and not self.task.done():raise HTTPException(409,'历史更新正在运行；可先取消')
  snap=await self.svc.industry_heatmap_snapshot();rows=snap.get('data',{}).get('rows',[])
  if pool in ('sp500','nasdaq100'):
   member=await self.membership(pool);allowed=set(member['symbols']);rows=[r for r in rows if r['symbol'] in allowed]
  elif pool=='watchlist':rows=[r for r in rows if r['symbol'] in symbols]
  selected=[r['symbol'] for r in rows]
  if only_missing:
   def missing():
    with self.svc.store.connect() as db:
     covered={key.split(':',1)[1] for key,raw in db.execute("SELECT key,value FROM cache WHERE key LIKE 'market-history-return:%' AND updated>?",(time.time()-86400,)).fetchall() if any(v is not None for v in json.loads(raw)['values'].values())}
    return [s for s in selected if s not in covered]
   selected=await asyncio.to_thread(missing)
  selected=selected[:limit]
  if not selected:raise HTTPException(409,'没有可更新的源覆盖证券；请检查股票池及成分来源')
  self.job={'id':hashlib.sha256((now()+pool).encode()).hexdigest()[:16],'pool':pool,'status':'running','requested':len(selected),'completed':0,'available':0,'failed':0,'started_at':now(),'errors':[],'remaining_symbols':selected,'only_missing':only_missing};await self.persist_job()
  self.task=asyncio.create_task(self.run_history(selected));return await self.job_status()
 async def persist_job(self):await asyncio.to_thread(self.svc.store.put,'market-history-job',self.job,time.time())
 async def run_history(self,symbols):
  from .heatmap_extensions import history_return
  try:
   for stock in symbols:
    while True:
     cooldowns=getattr(getattr(self.svc,'http',None),'cooldowns',{})
     wait=max(0,cooldowns.get('query1.finance.yahoo.com',0)-time.monotonic())
     if not wait:break
     self.job.update(status='backoff',retry_after_seconds=math.ceil(wait));await self.persist_job();await asyncio.sleep(min(wait,5))
    self.job.update(status='running',retry_after_seconds=0)
    self.job['current_symbol']=stock
    try:
     h=await asyncio.wait_for(self.svc.history(stock,'1d',allow_yfinance_fallback=False,persist_snapshot=False,include_indicators=False),20);bars=h.get('data',{}).get('bars',[])
     bars=[b for b in bars if b.get('closed_when_fetched',True)]
     valid=h.get('status') in ('ok','partial') and bars
     values={p:history_return(bars,p) if valid else None for p in ('1wk','1mo','ytd')}
     if any(v is not None for v in values.values()):
      result={'values':values,'source':h.get('source'),'source_status':h.get('status'),'end_date':datetime.fromtimestamp(bars[-1]['time'],timezone.utc).date().isoformat(),'timestamp':h.get('timestamp'),'retrieved_at':h.get('retrieved_at') or now(),'calculated_at':now(),'basis':'source adjusted close; current universe only'}
      await asyncio.to_thread(self.svc.store.put,'market-history-return:'+stock,result,time.time());self.job['available']+=1
     else:
      self.job['failed']+=1
      diagnostics=h.get('diagnostics') or []
      reason=diagnostics[0].get('code') if diagnostics else 'insufficient_adjusted_history'
      self.job['errors']=(self.job['errors']+[{'symbol':stock,'code':reason}])[-20:]
    except Exception as e:self.job['failed']+=1;self.job['errors']=(self.job['errors']+[{'symbol':stock,'code':getattr(e,'code',type(e).__name__)}])[-20:]
    self.job['completed']+=1;self.job['remaining_symbols']=self.job['remaining_symbols'][1:];await self.persist_job();await asyncio.sleep(1)
   self.job['status']='complete'
  except asyncio.CancelledError:self.job['status']='cancelled';raise
  finally:self.job['finished_at']=now();await self.persist_job()
 async def job_status(self):
  saved=await asyncio.to_thread(self.svc.store.get,'market-history-job')
  if not saved:return {'status':'idle'}
  job=saved[0]
  if job['status'] in ('running','backoff') and (not self.task or self.task.done()):job={**job,'status':'interrupted'}
  return {k:v for k,v in job.items() if k!='remaining_symbols'}
 async def resume_history(self):
  if self.task and not self.task.done():raise HTTPException(409,'历史更新正在运行')
  saved=await asyncio.to_thread(self.svc.store.get,'market-history-job')
  if not saved or not saved[0].get('remaining_symbols'):raise HTTPException(409,'没有可继续的更新')
  self.job={**saved[0],'status':'running','resumed_at':now()};await self.persist_job()
  self.task=asyncio.create_task(self.run_history(list(self.job['remaining_symbols'])));return await self.job_status()
 async def close(self):
  if self.task and not self.task.done():self.task.cancel();await asyncio.gather(self.task,return_exceptions=True)

def completion(svc):
 if not hasattr(svc,'completion'):svc.completion=Completion(svc)
 return svc.completion

@router.get('/symbol-search')
async def symbol_search(q:str=Query(min_length=2,max_length=100)):
 """Offline directory name search; never falls back to the heatmap network source."""
 from .instruments import COMPANY_NAMES,profile
 from .adapters.news import ALIASES
 from . import security_directory
 aliases={}
 for code in set(COMPANY_NAMES)|set(ALIASES):
  names=[x for x in (*COMPANY_NAMES.get(code,[]),*ALIASES.get(code,[])) if isinstance(x,str) and x.strip()]
  names=list(dict.fromkeys(names))
  if names:aliases[code]=names
 result=await asyncio.to_thread(security_directory.directory().search,q,aliases)
 # Local identity stays exactly as the explicit registry reports it; the
 # directory type is shown separately and never confirms an unknown symbol.
 for item in result.get('items',[]):
  local=profile(item['symbol'])
  item['asset_type']=local['asset_type'];item['identity_state']=local['identity_state']
 return result
@router.get('/watch-identities')
async def watch_identities(symbols:str=Query(default='',max_length=220)):
 from .instruments import profile
 stocks=list(dict.fromkeys(ticker(s) for s in symbols.split(',') if s))
 if len(stocks)>20:raise HTTPException(422,'最多20只自选')
 return {'items':{s:profile(s) for s in stocks},'basis':'explicit local registry; unknown remains unconfirmed'}

def daily_values(bars,adjusted=False):
 from zoneinfo import ZoneInfo
 values={}
 for b in bars:
  stamp=datetime.fromtimestamp(b['time'],timezone.utc)
  # Exclude today's incomplete session and any source-marked incomplete candle.
  if not b.get('closed_when_fetched',True) or stamp.date()>=datetime.now(timezone.utc).date():continue
  v=b.get('adj_close' if adjusted else 'close')
  if isinstance(v,(int,float)) and math.isfinite(v) and v>0:values[stamp.astimezone(ZoneInfo('America/New_York')).date().isoformat()]=v
 return values

def paired_relationship(macro,stock):
 """Pair levels first, then changes over identical calendar boundaries."""
 days=sorted(set(macro)&set(stock))[-61:]
 if len(days)<21:return {'status':'unavailable','paired_days':len(days),'reason':'至少需要21个共同交易日'}
 x=[(macro[b]/macro[a]-1)*100 for a,b in zip(days,days[1:])];y=[(stock[b]/stock[a]-1)*100 for a,b in zip(days,days[1:])]
 mx=sum(x)/len(x);my=sum(y)/len(y);a=sum((v-mx)**2 for v in x);b=sum((v-my)**2 for v in y)
 corr=sum((u-mx)*(v-my) for u,v in zip(x,y))/math.sqrt(a*b) if a>0 and b>0 else None
 return {'status':'ok' if corr is not None else 'unavailable','start_date':days[0],'end_date':days[-1],'paired_days':len(days),'observations':len(x),'correlation':round(corr,4) if corr is not None else None,'macro_window_change_pct':(macro[days[-1]]/macro[days[0]]-1)*100,'stock_window_return_pct':(stock[days[-1]]/stock[days[0]]-1)*100,'note':'共同交易日收盘变化的样本相关性；不代表因果或预测概率'}

@router.get('/macro-impact')
async def macro_impact(indicator:str,symbols:str=Query(default='',max_length=220)):
 from .adapters.market_sentiment import ALLOWED
 source={'vix':'^VIX','credit':'HYG','term':'^VIX'}.get(indicator,indicator)
 if source not in ALLOWED|{'QQQ','DIA','IWM'}:raise HTTPException(422,'不支持的指标')
 stocks=list(dict.fromkeys(ticker(s) for s in symbols.split(',') if s))
 if len(stocks)>20:raise HTTPException(422,'最多20只自选')
 svc=service();sem=asyncio.Semaphore(2)
 async def levels(symbol,adjusted=False):
  async with sem:
   h=await asyncio.wait_for(svc.cached('macro-impact-history:'+symbol,1800,lambda:svc.market.history(symbol,'1d',allow_yfinance_fallback=False),'Yahoo Finance'),8)
   return daily_values(h.get('data',{}).get('bars',[]),adjusted) if h.get('status') in ('ok','partial') else {}
 try:
  macro=await levels(source)
  if indicator=='term':
   three=await levels('^VIX3M');macro={d:v/three[d] for d,v in macro.items() if d in three}
 except Exception:macro={}
 if not macro:return {'indicator':indicator,'rows':[{'symbol':s,'status':'unavailable','reason':'指标历史不可用；未推算关系'} for s in stocks],'note':'指标缺少有效历史；不使用异日快照计算关系。'}
 rows=[]
 async def pair(stock):
  try:row=paired_relationship(macro,await levels(stock,True))
  except Exception:row={'status':'unavailable','reason':'历史来源不可用'}
  rows.append({'symbol':stock,**row})
 tasks=[asyncio.create_task(pair(s)) for s in stocks]
 try:await asyncio.wait_for(asyncio.gather(*tasks),25)
 except asyncio.TimeoutError:
  present={r['symbol'] for r in rows};rows.extend({'symbol':s,'status':'unavailable','reason':'本次观察超时'} for s in stocks if s not in present)
 return {'indicator':indicator,'source':'Yahoo Finance daily history','rows':sorted(rows,key=lambda r:stocks.index(r['symbol'])),'basis':'macro raw daily close; stocks source adjusted close; matched calendar boundaries','retrieved_at':now(),'note':'收益率指标使用收益率水平百分比变化，非债券收益；每只股票配对窗口可能不同。'}

@router.post('/universe-memberships/{pool}/refresh')
async def refresh_memberships(pool:Literal['sp500','nasdaq100']):return await completion(service()).membership(pool)

class HistoryRequest(BaseModel):
 pool:Literal['all','sp500','nasdaq100','watchlist']='watchlist'
 symbols:list[str]=Field(default_factory=list,max_length=20)
 limit:int=Field(default=20,ge=1,le=10000)
 only_missing:bool=False
@router.post('/market-history')
async def start_history(body:HistoryRequest):return await completion(service()).start_history(body.pool,[ticker(s) for s in body.symbols],body.limit,body.only_missing)
@router.get('/market-history')
async def history_status():return await completion(service()).job_status()
@router.get('/market-history-coverage')
async def history_coverage(pool:Literal['all','sp500','nasdaq100','watchlist']='all',symbols:str=Query(default='',max_length=220)):
 svc=service();snapshot=await svc.industry_heatmap_snapshot();available={r['symbol'] for r in snapshot.get('data',{}).get('rows',[])}
 if pool=='watchlist':available&={ticker(s) for s in symbols.split(',') if s}
 elif pool in ('sp500','nasdaq100'):available&=set((await completion(svc).membership(pool))['symbols'])
 def read():
  with svc.store.connect() as db:records=db.execute("SELECT key,value FROM cache WHERE key LIKE 'market-history-return:%' AND updated>?",(time.time()-86400,)).fetchall()
  counts={p:0 for p in ('1wk','1mo','ytd')};dates=[]
  for key,raw in records:
   if key.split(':',1)[1] not in available:continue
   item=json.loads(raw)
   for p in counts:
    if item['values'].get(p) is not None:counts[p]+=1
   dates.append(item['end_date'])
  return {'pool':pool,'requested':len(available),'counts':counts,'end_dates':sorted(set(dates)),'basis':'24h retrieval cache; source closed adjusted bars','served_at':now()}
 return await asyncio.to_thread(read)
@router.post('/market-history/cancel')
async def cancel_history():
 c=completion(service())
 if c.task and not c.task.done():c.task.cancel();await asyncio.gather(c.task,return_exceptions=True)
 return await c.job_status()
@router.post('/market-history/resume')
async def resume_history():return await completion(service()).resume_history()

@router.get('/workflow-verification')
async def workflow_verification():
 """Inspect native evidence without creating jobs, uploading files or changing mode."""
 apps=service().local_apps;state=await apps.status();result={'jev':{'service':state['jev'],'verified':False,'requirements':['在原控制台配置已有 TypeSafe Key 并明确启用真实模式','使用公开财报小样本执行真实任务','复核原文、统计期、单位和抽取结果；demo 不能作为证据']},'mirofish':{'service':state['mirofish'],'verified':False,'requirements':['在本机配置已有 Zep 凭据','选择公开材料并在原工作流完成图谱、推演、报告','核对项目、模拟及报告ID，情景意见不能当市场概率']}}
 try:
  runs=await apps.runs();actual=[r for r in runs.get('items',[]) if r.get('mode')=='live']
  result['jev']['native_runs']=[{k:r.get(k) for k in ('id','name','status','mode','total','done','failed','review','created')} for r in actual[:20]]
  result['jev']['execution_observed']=any(r.get('status') in ('done','completed') and r.get('done',0)>0 and not r.get('failed') for r in actual)
  result['jev']['note']='真实执行记录不等于财务字段抽取正确；需核对输入与结果。'
 except Exception:result['jev']['note']='暂无法读取原生任务记录'
 try:
  r=await apps.client.get('http://127.0.0.1:5001/api/report/list',params={'limit':20});r.raise_for_status();reports=r.json().get('data',[])
  result['mirofish']['native_reports']=[{k:v.get(k) for k in ('report_id','simulation_id','status','created_at','completed_at')} for v in reports]
  result['mirofish']['execution_observed']=any(r.get('status')=='completed' for r in reports)
  result['mirofish']['note']='读取原生报告记录；内容与金融情景仍需复核。'
 except Exception:result['mirofish']['note']='暂无法读取原生报告记录'
 return result
