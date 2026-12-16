import asyncio,json,time
from types import SimpleNamespace
from pathlib import Path
import pytest
from marketpilot.market_completion import parse_economic_page,numeric,parse_ir_events,Completion,paired_relationship
from marketpilot.storage import Store
from marketpilot.models import envelope
from marketpilot.heatmap_extensions import prepare

def economic_html(timezone='UTC',value='0',actual='1.5%',consensus='1.3%'):
 return f'''<select><option selected value="{value}">{timezone}</option></select><table><tr data-country="united states" data-id="123" data-url="/united-states/inflation"><td class="2026-10-06"><span>12:30 PM</span></td><td><a class="calendar-event">Inflation Rate</a><span class="calendar-reference">SEP</span></td><td><span id="actual">{actual}</span></td><td><span id="previous">1.2%</span><span id="revised">1.1%</span></td><td><a id="consensus">{consensus}</a></td><td><span id="forecast">99%</span></td></tr></table>'''

def test_economic_units_timezone_and_forecast_separation():
 row=parse_economic_page(economic_html())[0]
 assert row['actual']==1.5 and row['consensus']==1.3 and row['surprise']==.2
 assert row['previous_revised']==1.1 and row['unit']=='percent'
 assert row['published_at'] is None and not row['date_confirmed']
 assert row['scheduled_at']=='2026-10-06T12:30:00+00:00'
 assert numeric('$-88.6B')==(-88600000000,'USD')
 assert numeric('N/A')==(None,None)
 with pytest.raises(ValueError):parse_economic_page(economic_html('New York','-4'))
 assert parse_economic_page(economic_html(consensus='100K'))[0]['consensus'] is None
 assert parse_economic_page(economic_html(actual=''))[0]['surprise'] is None

def test_ir_requires_explicit_date_and_timezone():
 data=[{'@type':'Event','name':'Earnings call','startDate':'2026-10-21'}, {'@type':'Event','name':'Unzoned time','startDate':'2026-10-21T16:00:00'}, {'@type':'NewsArticle','name':'News date','startDate':'2026-10-20'}]
 rows=parse_ir_events('<script type="application/ld+json">'+json.dumps(data)+'</script>','https://ir.tesla.com/','TSLA')
 assert len(rows)==1 and rows[0]['date_confirmed'] and rows[0]['time_precision']=='date'

def test_relationship_uses_same_boundaries_and_does_not_invent_small_samples():
 days=[f'2026-09-{i:02}' for i in range(1,26)]
 macro={d:10+i*.1+i*i*.01 for i,d in enumerate(days)};stocks=dict(macro)
 assert paired_relationship(macro,stocks)['correlation']==1
 assert paired_relationship(macro,{days[0]:10})['status']=='unavailable'
 # A missing stock session must also remove that level from macro boundaries.
 stocks.pop(days[10]);r=paired_relationship(macro,stocks)
 assert r['observations']==23 and r['paired_days']==24 and r['correlation']==1

@pytest.mark.asyncio
async def test_history_never_bypasses_source_backoff(monkeypatch):
 from marketpilot.adapters.market import MarketAdapter
 from marketpilot.adapters.http import SourceError
 class Http:
  async def get(self,*args,**kwargs):raise SourceError('rate_limited',60)
 def fail(*args):raise AssertionError('alternate data path was called')
 monkeypatch.setattr('marketpilot.adapters.market.yf.Ticker',fail)
 with pytest.raises(SourceError):await MarketAdapter(Http()).history('AAPL')

@pytest.mark.asyncio
async def test_background_history_persistence_cancel_resume_and_period_cache(tmp_path):
 store=Store(tmp_path/'db.sqlite')
 rows=[{'symbol':'AAPL','market_cap':100,'price':10,'change_pct':99},{'symbol':'MSFT','market_cap':200,'price':20,'change_pct':88}]
 async def snapshot():return envelope({'rows':rows},'fixture')
 async def history(s,interval,**kwargs):
  return envelope({'bars':[{'time':1735689600,'adj_close':10},{'time':1767225600,'adj_close':20},{'time':1767916800,'adj_close':22}]},'fixture')
 svc=SimpleNamespace(store=store,history=history,industry_heatmap_snapshot=snapshot)
 c=Completion(svc);svc.completion=c
 await c.start_history('all',[],2)
 await asyncio.sleep(.05);await c.close()
 job=await c.job_status();assert job['status']=='cancelled' and job['completed']==1
 assert 'remaining_symbols' not in job
 await c.resume_history();await c.task
 job=await c.job_status();assert job['status']=='complete' and job['available']==2 and job['completed']==2
 result=await prepare(svc,await snapshot(),'all','1wk',[])
 assert all(r['change_pct']==pytest.approx(10) for r in result['data']['rows'])
 assert rows[0]['change_pct']==99
 old=store.get('market-history-return:AAPL')[0];store.put('market-history-return:AAPL',old,time.time()-90000)
 result=await prepare(svc,await snapshot(),'all','1wk',[])
 assert result['data']['rows'][0]['change_pct'] is None and result['data']['expired_history_count']==1

@pytest.mark.asyncio
async def test_economic_versions_change_only_when_values_change(tmp_path):
 class Http:
  html=economic_html()
  async def get(self,*args,**kwargs):return SimpleNamespace(text=self.html)
 store=Store(tmp_path/'db.sqlite');http=Http();c=Completion(SimpleNamespace(store=store,http=http))
 first=await c.economic();assert len(first['events'][0]['vintages'])==1
 store.put('economic-public-calendar-v1',first,0)
 second=await c.economic();assert len(second['events'][0]['vintages'])==1
 http.html=economic_html(actual='1.6%');store.put('economic-public-calendar-v1',second,0)
 third=await c.economic();assert len(third['events'][0]['vintages'])==2
 assert third['events'][0]['vintages'][0]['actual']==1.5

@pytest.mark.asyncio
async def test_membership_bad_or_old_upstream_keeps_original_version(tmp_path):
 store=Store(tmp_path/'db.sqlite');saved={'symbols':['AAPL'],'as_of':'2026-01-01','verification':'user supplied'};store.put('universe-memberships:sp500',saved,0)
 class Http:
  async def get(self,*args,**kwargs):return SimpleNamespace(json=lambda:[{'sha':'abc','commit':{'committer':{'date':'2020-01-01T00:00:00Z'}}}])
 c=Completion(SimpleNamespace(store=store,http=Http()));result=await c.membership('sp500')
 assert result['status']=='stale' and result['as_of']=='2026-01-01' and result['symbols']==['AAPL']
 assert store.get('universe-memberships:sp500')[0]==saved

@pytest.mark.asyncio
async def test_corporate_calendar_keeps_issuer_scope_and_date_precision(tmp_path):
 class Http:
  async def get(self,*args,**kwargs):return SimpleNamespace(json=lambda:{'data':{'rows':[{'symbol':'TSLA','executionDate':'10/23/2026','ratio':'1 : 10'},{'symbol':'AAPL','executionDate':'10/23/2026'}]}})
 c=Completion(SimpleNamespace(store=Store(tmp_path/'db.sqlite'),http=Http()))
 result=await c.corporate('TSLL','2026-10-06','splits');row=result['events'][0]
 assert len(result['events'])==1 and row['scope']=='TSLA' and row['split_ratio']=='1 : 10'
 assert row['time_precision']=='date' and not row['date_confirmed']

def test_history_return_never_uses_open_or_nonfinite_adjusted_bar():
 from marketpilot.heatmap_extensions import history_return
 bars=[{'time':1767225600,'adj_close':20},{'time':1767916800,'adj_close':22},{'time':1768003200,'adj_close':99,'closed_when_fetched':False}]
 assert history_return(bars,'1wk')==pytest.approx(10)
 bars[1]['adj_close']=float('nan');assert history_return(bars,'1wk') is None

@pytest.mark.asyncio
async def test_bulk_history_preserves_closed_bar_semantics_without_duplicate_snapshot(monkeypatch):
 from marketpilot.service import Service
 from datetime import datetime
 dates=['2026-01-02T14:30:00+00:00','2026-01-09T14:30:00+00:00']
 async def provider(*args,**kwargs):return envelope({'bars':[{'time':int(datetime.fromisoformat(d).timestamp()),'adj_close':20+i*2} for i,d in enumerate(dates)]},'fixture')
 async def cached(key,ttl,fetch,source):return await fetch()
 async def bounded(fetch,key,source,data,timeout=6):return await fetch()
 def unwanted(*args):raise AssertionError('bulk path must not duplicate snapshots or run chart indicators')
 monkeypatch.setattr('marketpilot.service.indicators',unwanted)
 svc=SimpleNamespace(market=SimpleNamespace(history=provider),store=SimpleNamespace(save=unwanted),cached=cached,bounded=bounded)
 result=await Service.history(svc,'AAPL',persist_snapshot=False,include_indicators=False)
 assert all(b['closed_when_fetched'] and b['available_at']>b['time'] for b in result['data']['bars'])
 assert 'indicators' not in result['data']

@pytest.mark.asyncio
async def test_indicator_free_cache_can_serve_single_chart_without_refetch_or_new_timestamp():
 import copy
 from marketpilot.service import Service
 memory={};calls=[]
 async def provider(*args,**kwargs):
  calls.append(1)
  return envelope({'bars':[{'time':1790854200+i*300,'open':100+i*.1,'high':102+i*.1,'low':99+i*.1,'close':101+i*.1,'volume':1000} for i in range(150)]},'fixture',timestamp='2026-10-01T13:30:00+00:00')
 async def cached(key,ttl,fetch,source):
  if key not in memory:memory[key]=await fetch()
  return memory[key]
 async def bounded(fetch,*args):return await fetch()
 svc=SimpleNamespace(market=SimpleNamespace(history=provider),store=SimpleNamespace(save=lambda *a:None),cached=cached,bounded=bounded)
 first=await Service.history(svc,'TSLA','5m',include_indicators=False)
 frozen=copy.deepcopy(first)
 second=await Service.history(svc,'TSLA','5m',include_indicators=True)
 assert len(calls)==1 and first==frozen
 assert 'indicators' not in first['data'] and second['data']['indicators']['latest']['ma20'] is not None
 assert second['timestamp']==first['timestamp'] and second['retrieved_at']==first['retrieved_at']

@pytest.mark.asyncio
async def test_retry_missing_does_not_refetch_successful_history(tmp_path):
 from fastapi import HTTPException
 store=Store(tmp_path/'db.sqlite');calls=[]
 async def snapshot():return envelope({'rows':[{'symbol':s} for s in ('AAPL','MSFT')]},'fixture')
 async def history(s,*args,**kwargs):
  calls.append(s);return envelope({'bars':[{'time':1767225600,'adj_close':20},{'time':1767916800,'adj_close':22}]},'fixture')
 store.put('market-history-return:AAPL',{'values':{'1wk':10}},time.time())
 c=Completion(SimpleNamespace(store=store,history=history,industry_heatmap_snapshot=snapshot))
 job=await c.start_history('all',[],20,True);await c.task
 assert job['requested']==1 and calls==['MSFT']
 with pytest.raises(HTTPException):await c.start_history('all',[],20,True)
