"""Source-backed release calendars. Schedules are not released economic values."""
import asyncio, hashlib, re, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from scrapling import Selector
from .models import now
from .instruments import profile
from .config import setting

SOURCE_BUDGET = 3.5      # per-source upper bound; sources run in parallel
VIEW_BUDGET = 4.0        # whole view upper bound incl. lock queue + merge
VIEW_TTL = 60.0          # served calendar view cache

SOURCES={
 'bea':('BEA','https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics','https://www.bea.gov/news/schedule/full'),
 'bls':('BLS','https://www.bls.gov/schedule/news_release/bls.ics','https://www.bls.gov/schedule/'),
 'fed':('Fed','https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm','https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm')}

def identity(title,stamp,scope):
 normalized=re.sub(r'[^a-z0-9]+',' ',title.lower()).strip()
 return hashlib.sha256((normalized+'|'+stamp+'|'+scope).encode()).hexdigest()[:24]

def event(title,stamp,source,url,scope='macro',precision='timestamp',confirmed=True):
 return {'id':identity(title,stamp,scope),'title':title,'scheduled_at':stamp,'scope':scope,'time_precision':precision,'date_confirmed':confirmed,'sources':[{'name':source,'url':url}],'importance':'high' if re.search(r'inflation|consumer price|employment situation|gross domestic|personal income|FOMC|earnings',title,re.I) else 'normal','period':title.split(',',1)[1].strip() if ',' in title else None,'actual':None,'consensus':None,'previous':None,'previous_revised':None,'unit':None,'surprise':None,'values_basis':'not_provided'}

def parse_ics(text,name,url):
 text=re.sub(r'\r?\n[ \t]','',text)
 rows=[]
 for block in re.findall(r'BEGIN:VEVENT\s*(.*?)END:VEVENT',text,re.S):
  values={};params={}
  for line in block.splitlines():
   if ':' not in line:continue
   head,value=line.split(':',1);key=head.split(';')[0];values[key]=value.replace('\\,',',').replace('\\n',' ').replace('\\;',';');params[key]=head
  raw=values.get('DTSTART','');title=values.get('SUMMARY','')
  if not raw or not title or values.get('STATUS')=='CANCELLED':continue
  try:
   precision='date' if len(raw)==8 else 'timestamp'
   dt=datetime.strptime(raw,'%Y%m%d' if precision=='date' else '%Y%m%dT%H%M%SZ' if raw.endswith('Z') else '%Y%m%dT%H%M%S')
   tz=re.search(r'TZID=([^;:]+)',params.get('DTSTART',''))
   # Floating timestamps use the official feed's Eastern convention, not the machine timezone.
   dt=dt.replace(tzinfo=timezone.utc if raw.endswith('Z') else ZoneInfo(tz.group(1) if tz else 'America/New_York'))
   rows.append(event(title,dt.astimezone(timezone.utc).isoformat(),name,url,precision=precision))
  except (ValueError,KeyError):continue
 return rows

def parse_fed(text,url):
 page=Selector(text);rows=[]
 for panel in page.css('.panel'):
  heading=' '.join(x.get_all_text() for x in panel.css('.panel-heading'))
  year=re.search(r'(20\d{2})\s+FOMC',heading)
  if not year:continue
  for meeting in panel.css('.fomc-meeting'):
   month=' '.join(x.get_all_text().strip() for x in meeting.css('.fomc-meeting__month'))
   date=' '.join(x.get_all_text().strip() for x in meeting.css('.fomc-meeting__date'))
   months=month.replace('/',' ').split();days=re.findall(r'\d+',date)
   if not months or not days:continue
   try:
    dt=datetime.strptime(f'{year.group(1)} {months[-1]} {days[-1]}','%Y %B %d').replace(tzinfo=ZoneInfo('America/New_York'))
    rows.append(event('FOMC meeting ends',dt.astimezone(timezone.utc).isoformat(),'Fed',url,precision='date'))
   except ValueError:continue
 return rows

def impact_targets(row,symbol,watchlist):
 """宏观优先包含当前 symbol 并去重最多 21 个目标；公司事件仍按 related_symbols 关联过滤。"""
 candidates=list(dict.fromkeys([symbol,*watchlist[:20]]))
 if row.get('scope')!='macro':
  candidates=[s for s in candidates if row.get('scope') in profile(s)['related_symbols']]
 return candidates[:21]

class Catalysts:
 def __init__(self,service):self.service=service;self.refresh={}
 async def source(self,key):
  name,url,page=SOURCES[key]
  async with self.service.locks.hold('calendar-source:'+key):
   cache=await asyncio.to_thread(self.service.store.get,'calendar-source:'+key)
   if cache and time.time()-cache[1]<1800:return cache[0]
   try:
    r=await asyncio.wait_for(self.service.http.get(url,timeout=3),SOURCE_BUDGET)
    rows=parse_fed(r.text,page) if key=='fed' else parse_ics(r.text,name,page)
    if not rows:raise ValueError('no_parseable_schedule')
    output={'status':'ok','source':name,'url':page,'events':rows,'retrieved_at':now()}
    await asyncio.to_thread(self.service.store.put,'calendar-source:'+key,output,time.time());return output
   except Exception as exc:
    return {**(cache[0] if cache else {'events':[],'source':name,'url':page}),'status':'stale' if cache else 'unavailable','reason':getattr(exc,'code',type(exc).__name__)}
 async def earnings(self,symbol):
  instrument=profile(symbol)
  if instrument['asset_type']=='etf' and not instrument['underlying']:return {'status':'not_applicable','source':'公司财报日历','events':[],'reason':'ETF 不套用单家公司财报'}
  underlying=instrument['underlying'] or symbol;key=setting('FINNHUB_API_KEY')
  if not key:return {'status':'unavailable','source':'Finnhub earnings calendar','events':[],'reason':'未配置已有 Finnhub Key；可导入官方日程，不推测日期'}
  async def fetch():
   start=datetime.now(timezone.utc).date().isoformat()
   from datetime import timedelta
   end=(datetime.now(timezone.utc)+timedelta(days=90)).date().isoformat()
   r=await self.service.http.get('https://finnhub.io/api/v1/calendar/earnings',params={'symbol':underlying,'from':start,'to':end,'token':key},timeout=3)
   rows=[]
   for item in r.json().get('earningsCalendar',[]):
    dt=datetime.strptime(item['date'],'%Y-%m-%d').replace(tzinfo=ZoneInfo('America/New_York'))
    row=event(underlying+' earnings',dt.astimezone(timezone.utc).isoformat(),'Finnhub','https://finnhub.io/',underlying,'date',False)
    row.update(period=f"{item.get('year','—')} Q{item.get('quarter','—')}",session=item.get('hour'),values_basis='provider_calendar; confirmation required')
    rows.append(row)
   return {'source':'Finnhub earnings calendar','status':'ok','events':rows,'retrieved_at':now()}
  try:return await asyncio.wait_for(fetch(),SOURCE_BUDGET)
  except Exception as exc:return {'source':'Finnhub earnings calendar','status':'unavailable','events':[],'reason':getattr(exc,'code',type(exc).__name__)}
 async def view(self,symbol,earnings_date=None):
  day=earnings_date or datetime.now(ZoneInfo('America/New_York')).date().isoformat();datetime.strptime(day,'%Y-%m-%d')
  key=f'calendar-view:{symbol}:{day}'
  cached=await asyncio.to_thread(self.service.store.get,key)
  if cached and time.time()-cached[1]<VIEW_TTL:return self.service.decorate(cached[0])
  async with self.service.locks.hold('calendar-build:'+key):
   cached=await asyncio.to_thread(self.service.store.get,key)
   if cached and time.time()-cached[1]<VIEW_TTL:return self.service.decorate(cached[0])
   if cached:
    # Serve the last result immediately (honest stale) and refresh once, coalesced.
    self._schedule_refresh(key,symbol,day)
    stale=dict(cached[0]);stale['status']='stale';stale['refreshing']=True
    return self.service.decorate(stale)
   result=await self._build(symbol,day)
   await asyncio.to_thread(self.service.store.put,key,result,time.time())
   return self.service.decorate(result)
 def _schedule_refresh(self,key,symbol,day):
  task=self.refresh.get(key)
  if task and not task.done():return
  async def run():
   try:
    result=await self._build(symbol,day)
    await asyncio.to_thread(self.service.store.put,key,result,time.time())
   finally:self.refresh.pop(key,None)
  self.refresh[key]=asyncio.create_task(run())
 def _unavailable_source(self,name):
  return {'source':name,'status':'unavailable','events':[],'reason':'timeout'}
 async def _build(self,symbol,day):
  from .market_completion import completion
  calls=[('bea',lambda:self.source('bea')),('bls',lambda:self.source('bls')),('fed',lambda:self.source('fed')),
         ('earnings',lambda:self.earnings(symbol)),('nasdaq_earnings',lambda:nasdaq_earnings(self.service,symbol,day)),
         ('economic',lambda:completion(self.service).economic()),('ir',lambda:completion(self.service).ir(symbol)),
         ('dividends',lambda:completion(self.service).corporate(symbol,day,'dividends')),('splits',lambda:completion(self.service).corporate(symbol,day,'splits'))]
  tasks={name:asyncio.create_task(fn()) for name,fn in calls}
  done,_pending=await asyncio.wait(tasks.values(),timeout=VIEW_BUDGET)
  sources=[]
  for name,_fn in calls:
   t=tasks[name]
   if t in done:
    try:sources.append(t.result())
    except Exception:sources.append(self._unavailable_source(name))
   else:
    t.cancel();sources.append(self._unavailable_source(name))
  return await self._merge_sync(symbol,sources)
 async def _merge_sync(self,symbol,sources):
  related=profile(symbol)['related_symbols']
  manual=await asyncio.to_thread(self.service.store.get,'calendar-manual')
  rows=[{**e,'source_status':s['status']} for s in sources for e in s['events']]
  rows.extend(e for e in (manual[0] if manual else []) if e['scope']=='macro' or e['scope'] in related)
  merged={}
  for row in rows:
   if row['id'] in merged:merged[row['id']]['sources']+=row['sources']
   else:merged[row['id']]=dict(row)
  # Batch the per-event vintage reads (one SQLite query) instead of one open per row.
  vintage_keys=['calendar-values:'+id for id in merged]
  vintages=await asyncio.to_thread(self.service.store.mget,vintage_keys)
  from .news_impact_labels import screen
  watched=getattr(getattr(self.service,'news_intelligence',None),'config',{}).get('watchlist',[symbol])
  for id,row in merged.items():
   vintage=vintages.get('calendar-values:'+id)
   row['vintages']=(row.get('vintages',[])+(vintage[0] if vintage else []))
   if vintage and vintage[0]:row.update(vintage[0][-1])
   targets=impact_targets(row,symbol,watched)
   row['stock_impacts']=[screen(row,s) for s in targets]
  statuses=[s['status'] for s in sources]
  status='ok' if all(x=='ok' or x=='not_applicable' for x in statuses) else 'unavailable' if all(x=='unavailable' for x in statuses) else 'stale' if all(x in ('stale','unavailable') for x in statuses) else 'partial'
  return {'ticker':symbol,'events':sorted(merged.values(),key=lambda e:e['scheduled_at']),'status':status,
          'sources':[{k:v for k,v in s.items() if k!='events'} for s in sources],'served_at':now(),
          'limitations':['Trading Economics 公开页面自动提供当前窗口发布值与共识；发布时点及完整覆盖未验证，保留采集版本；缺值保持 —','FOMC 仅会议结束日期，未假设具体决议发布时间','日程不是数据发布本体；官方时间仍可能调整']}
 async def close(self):
  for task in list(self.refresh.values()):
   if not task.done():task.cancel()
  if self.refresh:await asyncio.gather(*self.refresh.values(),return_exceptions=True)

def parse_nasdaq_earnings(payload,day,symbol):
 related=profile(symbol)['related_symbols'];rows=[]
 for record in (payload.get('data') or {}).get('rows') or []:
  stock=record.get('symbol')
  if stock not in related:continue
  dt=datetime.strptime(day,'%Y-%m-%d').replace(tzinfo=ZoneInfo('America/New_York'))
  row=event(stock+' earnings',dt.astimezone(timezone.utc).isoformat(),'Nasdaq earnings calendar','https://www.nasdaq.com/market-activity/earnings',stock,'date',False)
  raw=record.get('epsForecast');estimate=None
  if isinstance(raw,str) and re.fullmatch(r'-?\$?-?\d+(?:\.\d+)?',raw.strip()):
   try:estimate=float(raw.replace('$',''))
   except ValueError:pass
  row.update(period=record.get('fiscalQuarterEnding'),consensus=estimate,unit='USD/share EPS' if estimate is not None else None,session=record.get('time'),values_basis='provider_consensus; accounting basis per source; not an actual release',last_year_eps=record.get('lastYearEPS'),last_year_report_date=record.get('lastYearRptDt'),query_date=day)
  rows.append(row)
 return rows

async def nasdaq_earnings(service,symbol,day):
 key='earnings-schedule:'+day+':'+symbol;cached=await asyncio.to_thread(service.store.get,key)
 if cached and time.time()-cached[1]<3600:return cached[0]
 try:
  r=await asyncio.wait_for(service.http.get('https://api.nasdaq.com/api/calendar/earnings',params={'date':day},timeout=3),SOURCE_BUDGET)
  payload=r.json()
  if payload.get('data') is None:raise ValueError('missing_calendar_data')
  result={'source':'Nasdaq earnings calendar','status':'ok','events':parse_nasdaq_earnings(payload,day,symbol),'retrieved_at':now(),'url':'https://www.nasdaq.com/market-activity/earnings','query_date':day,'note':'仅所选日期；预定日程需公司 IR 确认，EPS 共识口径以原页为准'}
  await asyncio.to_thread(service.store.put,key,result,time.time());return result
 except Exception as exc:return {**(cached[0] if cached else {'source':'Nasdaq earnings calendar','events':[],'query_date':day}),'status':'stale' if cached else 'unavailable','reason':getattr(exc,'code',type(exc).__name__)}
