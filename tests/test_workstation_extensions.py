import asyncio,json,time
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
import pytest
from marketpilot.storage import Store
from marketpilot.models import now,envelope
from marketpilot.catalysts import parse_ics,parse_fed,event,Catalysts
from marketpilot import workstation as module
from marketpilot.heatmap_extensions import history_return,prepare
from marketpilot.alert_preferences import quiet,DEFAULTS
from marketpilot.alerts import Alerts
from marketpilot.news_intelligence import NewsIntelligence,PRESETS


def test_ics_utc_folding_and_dst():
 text='BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Consumer Price\\, September\\n\n release\nDTSTART;TZID=America/New_York:20261014T083000\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:Winter release\nDTSTART;TZID=America/New_York:20261214T083000\nEND:VEVENT\nEND:VCALENDAR'
 rows=parse_ics(text,'BLS','https://www.bls.gov/schedule/')
 assert rows[0]['scheduled_at']=='2026-10-14T12:30:00+00:00'
 assert rows[1]['scheduled_at']=='2026-12-14T13:30:00+00:00'
 assert 'Consumer Price,' in rows[0]['title'] and 'release' in rows[0]['title']
 assert rows[0]['actual'] is None and rows[0]['consensus'] is None


def test_ics_unknown_timezone_and_cancelled_not_invented():
 text='BEGIN:VEVENT\nSUMMARY:Cancelled\nDTSTART:20261001T120000Z\nSTATUS:CANCELLED\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:Invalid\nDTSTART;TZID=Invented/Timezone:20261001T120000\nEND:VEVENT'
 assert not parse_ics(text,'fixture','https://www.bls.gov/')


def test_fed_date_only_meeting_and_joint_identity():
 text='<div class="panel"><div class="panel-heading">2026 FOMC Meetings</div><div class="fomc-meeting"><div class="fomc-meeting__month">October</div><div class="fomc-meeting__date">27-28*</div></div></div>'
 rows=parse_fed(text,'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm')
 assert rows[0]['time_precision']=='date' and rows[0]['scheduled_at'].startswith('2026-10-28')
 stamp='2026-10-06T12:30:00+00:00'
 a=event('US trade, August 2026',stamp,'BEA','https://www.bea.gov/')
 b=event('US trade, August 2026',stamp,'Census','https://www.census.gov/')
 assert a['id']==b['id']
 assert a['id']!=event('US trade, July 2026',stamp,'BEA','https://www.bea.gov/')['id']


@pytest.fixture
def svc(tmp_path,monkeypatch):
 value=SimpleNamespace(store=Store(tmp_path));monkeypatch.setattr(module,'service',lambda:value);return value


@pytest.mark.asyncio
async def test_vintages_preserve_zero_and_previous_and_reject_future(svc):
 id='a'*24
 body=module.Vintage(actual=0,consensus=1,previous=2,previous_revised=1.5,unit='%',period='September 2026',url='https://www.bea.gov/news/',published_at=datetime.now(timezone.utc)-timedelta(hours=1))
 first=await module.release_values(id,body)
 assert first['surprise']==-1 and first['actual']==0
 second=await module.release_values(id,body.model_copy(update={'actual':3}))
 saved=svc.store.get('calendar-values:'+id)[0]
 assert len(saved)==2 and saved[0]['actual']==0 and saved[1]['actual']==3
 with pytest.raises(ValueError):await module.release_values(id,body.model_copy(update={'published_at':datetime.now(timezone.utc)+timedelta(days=1)}))
 assert len(svc.store.get('calendar-values:'+id)[0])==2


@pytest.mark.asyncio
async def test_schedule_does_not_claim_user_confirmed_official(svc):
 body=module.CalendarEntry(title='Tesla earnings date',scope='TSLA',url='https://ir.tesla.com/press',scheduled_at=datetime.now(timezone.utc),date_confirmed=True)
 saved=await module.calendar_entry(body)
 assert not saved['date_confirmed'] and saved['claimed_confirmed'] and saved['source_status']=='user_supplied'


@pytest.mark.asyncio
async def test_opml_is_draft_only_and_refuses_restricted_internal_and_entities(svc):
 opml='<opml><body><outline text="Fed" xmlUrl="https://www.federalreserve.gov/feeds/press_all.xml"/><outline xmlUrl="http://127.0.0.1/secret"/></body></opml>'
 result=await module.import_opml(module.OPML(text=opml,symbol='TSLA'))
 assert len(result['sources'])==1 and len(result['rejected'])==1 and result['status']=='draft_only'
 assert svc.store.get('news-intelligence-config') is None
 with pytest.raises(ValueError):await module.import_opml(module.OPML(text='<!DOCTYPE opml [<!ENTITY x SYSTEM "file:///etc/passwd">]><opml>&x;</opml>',symbol='TSLA'))
 with pytest.raises(ValueError):await module.import_opml(module.OPML(text='<notxml',symbol='TSLA'))


@pytest.mark.asyncio
async def test_subscription_preview_has_no_untrusted_redirect(svc):
 async def get(*args,**kw):
  assert kw['follow_redirects'] is False
  return SimpleNamespace(is_redirect=True,content=b'x')
 svc.http=SimpleNamespace(get=get)
 with pytest.raises(ValueError):await module.preview(module.SubscriptionPreview(url='https://www.federalreserve.gov/feeds/press_all.xml'))


@pytest.mark.asyncio
async def test_custom_rss_configuration_reuses_security_and_presets(svc):
 ni=NewsIntelligence(svc)
 source={'id':'rss-12345678','name':'Public Fed','url':'https://www.federalreserve.gov/feeds/press_all.xml','kind':'rss','scope':'macro','interval':300,'enabled':True}
 await ni.configure('TSLA',[],[],180,False,[*PRESETS,source])
 assert ni.config['sources'][-1]['kind']=='rss' and ni.config['sources'][-1]['primary']
 with pytest.raises(ValueError):await ni.configure('TSLA',[],[],180,False,[*PRESETS,{**source,'url':'https://127.0.0.1/private'}])


@pytest.mark.asyncio
async def test_url_update_history_preserves_original(svc):
 ni=NewsIntelligence(svc);source={'id':'x','name':'fixture','scope':'TSLA'}
 item=ni.normalize({'title':'Tesla guidance released','url':'https://example.org/news','published_at':now()},source,False)
 svc.store.ingest_news([item]);new={**item,'title':'Tesla guidance revised','content_hash':'revision','retrieved_at':now()};svc.store.ingest_news([new])
 history=svc.store.news_revisions(item['id'])
 assert history[0]['evidence']['title']=='Tesla guidance released'
 assert svc.store.news_intelligence_rows()[0]['title']=='Tesla guidance revised'


@pytest.mark.asyncio
async def test_chart_prefix_and_parameters_never_use_future_prices(svc):
 bars=[dict(time=100000+i*86400,open=i+1,high=i+2,low=i+.5,close=i+1,volume=1000) for i in range(150)]
 async def history(*args):return envelope({'bars':bars},'fixture')
 svc.history=history
 result=await module.chart_view('TSLA','1d',bars[19]['time']+86400,2,3,9,10)
 assert result['data']['bars_count']==20 and result['data']['indicators']['latest']['ma20']==19.5
 assert all(p['time']<=bars[19]['time'] for series in result['data']['indicators']['series'].values() for p in series)


def test_adjusted_return_requires_reference_date_and_values():
 day=datetime(2026,10,6,tzinfo=timezone.utc).timestamp()
 bars=[{'time':day-8*86400,'adj_close':100},{'time':day,'adj_close':110}]
 assert history_return(bars,'1wk')==pytest.approx(10)
 assert history_return([{'time':day,'adj_close':110}],'1wk') is None
 assert history_return([{'time':day-8*86400,'close':100},{'time':day,'close':110}],'1wk') is None


@pytest.mark.asyncio
async def test_watchlist_period_missing_does_not_keep_daily_change(svc):
 async def history(*args):raise RuntimeError('missing history')
 svc.history=history
 source=envelope({'rows':[{'symbol':'AAPL','market_cap':100,'price':10,'change_pct':8}]},'fixture')
 result=await prepare(svc,source,'watchlist','1wk',['AAPL'])
 assert result['data']['rows'][0]['change_pct'] is None and source['data']['rows'][0]['change_pct']==8
 assert result['data']['missing_return_count']==1
 missing=await prepare(svc,source,'sp500','1d',[])
 assert not missing['data']['rows'] and missing['data']['universe']['membership'] is None


def test_quiet_overnight_and_dst():
 prefs={**DEFAULTS,'quiet_start':'22:00','quiet_end':'07:00','timezone':'America/New_York'}
 assert quiet(prefs,'2026-10-07T03:00:00Z')
 assert not quiet(prefs,'2026-10-07T16:00:00Z')
 assert quiet(prefs,'2026-12-07T04:00:00Z')


@pytest.mark.asyncio
async def test_hysteresis_and_quiet_local_events_survive_restart(svc,monkeypatch):
 import marketpilot.alerts as alerts_module
 monkeypatch.setattr(alerts_module,'setting',lambda name,default='':default)
 prices=iter([111,105,98,111])
 async def quote(*args):return {'status':'ok','age_seconds':0,'data':{'price':next(prices)}}
 svc.quote=quote;svc.store.put('alert-preferences',{**DEFAULTS,'cooldown_seconds':60,'hysteresis_pct':10},time.time())
 alerts=Alerts(svc);alerts.add({'ticker':'TSLA','kind':'price_above','threshold':110})
 await alerts.check();await alerts.check();assert len(alerts.events)==1 and alerts.rules()[0]['active']
 await alerts.check();assert not alerts.rules()[0]['active']
 await alerts.check();assert len(alerts.events)==1  # cooldown suppresses immediate re-entry
 restored=Alerts(svc);assert len(restored.events)==1


@pytest.mark.asyncio
async def test_unknown_trade_time_still_pauses_price_rules(svc):
 async def quote(*args):return {'status':'ok','age_seconds':None,'data':{'price':120,'source_time_available':False}}
 svc.quote=quote;alerts=Alerts(svc);alerts.add({'ticker':'TSLA','kind':'price_above','threshold':110})
 await alerts.check();assert not alerts.events and '源成交时间' in alerts.rules()[0]['data_status']


def test_daily_availability_is_close_with_dst_and_early_close():
 from marketpilot.analytics.replay import bar_end
 def stamp(value):return int(datetime.fromisoformat(value).timestamp())
 assert bar_end(stamp('2026-10-05T13:30:00+00:00'),'1d')[0]==stamp('2026-10-05T20:00:00+00:00')
 assert bar_end(stamp('2026-12-07T14:30:00+00:00'),'1d')[0]==stamp('2026-12-07T21:00:00+00:00')
 assert bar_end(stamp('2026-11-27T14:30:00+00:00'),'1d')[0]==stamp('2026-11-27T18:00:00+00:00')


@pytest.mark.asyncio
async def test_opening_timestamp_cannot_reveal_daily_close(svc):
 start=int(datetime.fromisoformat('2026-10-05T13:30:00+00:00').timestamp())
 bars=[{'time':start,'open':10,'high':100,'low':1,'close':50,'volume':999}]
 async def history(*args):return envelope({'bars':bars},'fixture')
 svc.history=history
 early=await module.chart_view('TSLA',interval='1d',as_of=start+60,fast=2,slow=3,kdj_length=9,crsi_rank=100,bar_time=None)
 assert early['data']['bars_count']==0 and not early['data']['indicators']
 close=int(datetime.fromisoformat('2026-10-05T20:00:00+00:00').timestamp())
 end=await module.chart_view('TSLA',interval='1d',as_of=close,fast=2,slow=3,kdj_length=9,crsi_rank=100,bar_time=None)
 assert end['data']['bars_count']==1


@pytest.mark.asyncio
async def test_context_only_option_research_uses_bounded_evidence_fallback(svc,monkeypatch):
 from marketpilot.workspace import Workspace
 import marketpilot.workspace as workspace_module
 captures=[]
 async def quote(*args):return envelope({'price':20},'fixture')
 async def history(*args):return envelope({'bars':[]},'fixture')
 async def options(*args):return envelope({'contracts':[{'symbol':str(i),'strike':i,'expiration':'2026-10-09','iv':.3} for i in range(30)],'coverage':{'complete':False}},'fixture','delayed','partial')
 async def deep(symbol,question,evidence):
  captures.extend(evidence);return envelope({'answer':'fixture','analysis_engine':'MarketPilot evidence reasoning'},'fixture','unknown','partial')
 svc.quote=quote;svc.history=history;svc.options=options;svc.llm=object();svc.news_intelligence=SimpleNamespace(evidence_deep=deep)
 w=Workspace(svc);monkeypatch.setattr(w,'integrations',lambda:{'dexter':{'available':True}});monkeypatch.setattr(workspace_module,'setting',lambda name:'')
 job=await w.start('dexter','TSLL','分析 TSLL 波动情景',research_profile='options',context_request={'option_snapshot':True})
 await w.workers[job['id']]
 evidence=next(e['result']['data'] for e in captures if e['tool']=='option_snapshot')
 assert len(evidence['contracts'])==20 and '不是全链' in evidence['sample_scope']
 assert w.list()[0]['fallback'] and w.list()[0]['research_profile']=='options'


def test_nasdaq_consensus_is_not_actual_or_previous_quarter_eps():
 from marketpilot.catalysts import parse_nasdaq_earnings
 payload={'data':{'rows':[{'symbol':'TSLA','epsForecast':'$0.68','lastYearEPS':'$0.40','fiscalQuarterEnding':'Sep/2026','time':'time-after-hours'},{'symbol':'AAPL','epsForecast':'$1.50'}]}}
 rows=parse_nasdaq_earnings(payload,'2026-10-22','TSLL')
 assert len(rows)==1 and rows[0]['scope']=='TSLA' and rows[0]['consensus']==.68
 assert rows[0]['actual'] is None and rows[0]['previous'] is None and not rows[0]['date_confirmed']
 assert rows[0]['last_year_eps']=='$0.40'


@pytest.mark.asyncio
async def test_local_incident_is_not_automatic_global_exposure_and_healthy_source_wins(svc):
 ni=NewsIntelligence(svc)
 source={'id':'a','name':'fixture','scope':'macro'}
 local=ni.normalize({'title':'Watch: Indonesian shoe shop torn apart by explosion','url':'https://example.org/local','published_at':now()},source,False)
 assert ni.matches(local,'TSLA') is None
 global_event=ni.normalize({'title':'Oil supply disrupted after refinery explosion','url':'https://example.org/oil','published_at':now()},source,False)
 assert ni.matches(global_event,'TSLA')=='macro'
 company=ni.normalize({'title':'Tesla factory reports local explosion','url':'https://example.org/a','published_at':now()},{'id':'a','name':'source A','scope':'TSLA'},False)
 alternate=ni.normalize({'title':company['title'],'url':'https://example.org/b','published_at':now()},{'id':'b','name':'source B','scope':'TSLA'},False)
 svc.store.ingest_news([company,alternate]);ni.health={'a':{'status':'unavailable'},'b':{'status':'ok','last_success':now()}}
 merged=(await ni.events('TSLA'))[0]
 assert merged['source_status']=='ok' and any(s['status']=='ok' for s in merged['sources'])
