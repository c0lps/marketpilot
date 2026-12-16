import asyncio,json
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
import pytest
from marketpilot.storage import Store
from marketpilot.models import now,envelope
from marketpilot.news_intelligence import NewsIntelligence,public_document_url,PRESETS

@pytest.fixture
def intelligence(tmp_path):
    service=SimpleNamespace(store=Store(tmp_path))
    return NewsIntelligence(service)

def row(intelligence,title='Tesla deliveries update',published=None,url='https://example.com/tesla'):
    return intelligence.normalize({'title':title,'url':url,'published_at':published or now()},{'id':'company','scope':'TSLA','name':'source'},False)

def test_ingestion_update_keeps_first_seen(intelligence):
    first=row(intelligence);intelligence.store.ingest_news([first]);changed={**first,'title':'Tesla revised deliveries','content_hash':'changed','retrieved_at':(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat()}
    assert not intelligence.store.ingest_news([changed])
    saved=intelligence.store.news_intelligence_rows()[0]
    assert saved['first_seen_at']==first['retrieved_at'] and saved['changed_at']==changed['retrieved_at']

@pytest.mark.asyncio
@pytest.mark.parametrize('official_excerpt',['公司原文',None])
async def test_event_batch_reads_keep_tracking_sources_and_original_times(intelligence,monkeypatch,official_excerpt):
    ni=intelligence;store=ni.store;stamp=now()
    media_time=(datetime.now(timezone.utc)-timedelta(hours=2,minutes=30)).isoformat()
    official_time=(datetime.now(timezone.utc)-timedelta(hours=3)).isoformat()
    first=ni.normalize({'title':'Tesla deliveries update','url':'https://example.com/media','published_at':media_time,'excerpt':'媒体解读'},
        {'id':'media','scope':'TSLA','name':'Media','primary':False},False)
    document={'title':'Tesla deliveries update','url':'https://example.com/official','published_at':official_time}
    if official_excerpt is not None:document['excerpt']=official_excerpt
    official=ni.normalize(document,
        {'id':'official','scope':'TSLA','name':'Issuer','primary':True},False)
    old=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat();first['retrieved_at']=old
    store.ingest_news([first,official])
    store.put('news-source-health:media',{'id':'media','status':'ok','last_success':old},0)
    store.put('news-source-health:official',{'id':'official','status':'ok','last_success':stamp},0)
    store.put('event-state:TSLA:'+first['event_id'],{'saved':True},0)
    calls=[];mget=store.mget
    def batch(keys):calls.append(list(keys));return mget(keys)
    def forbidden(*args):raise AssertionError('Per-row metadata query returned')
    monkeypatch.setattr(store,'mget',batch);monkeypatch.setattr(store,'get',forbidden)
    events=await ni.events('TSLA')
    assert len(calls)==1 and len(events)==1
    event=events[0]
    assert event['tracking']=={'saved':True}
    assert event['published_at']==official_time and event['first_seen_at']==old
    assert event.get('excerpt')==official_excerpt and event['content_hash']==official['content_hash']
    assert event['source_primary'] and event['source_id']=='official' and event['source_status']=='ok'
    assert {s['source_id']:s['status'] for s in event['sources']}=={'media':'stale','official':'ok'}
    assert len(await ni.events('TSLL'))==1
    assert (await ni.events('TSLL'))[0]['tracking']=={} # no cross-ticker state leak

@pytest.mark.asyncio
async def test_empty_event_match_avoids_metadata_query(intelligence,monkeypatch):
    intelligence.store.ingest_news([row(intelligence)])
    intelligence.config['excluded']['TSLA']=['deliveries']
    def forbidden(*args):raise AssertionError('No metadata needed for an empty match')
    monkeypatch.setattr(intelligence.store,'mget',forbidden)
    assert await intelligence.events('TSLA')==[]

def test_public_document_hosts_block_internal_and_restricted_sources():
    for url in ['http://ir.tesla.com/press','https://127.0.0.1/x','https://ir.tesla.com@127.0.0.1/x','https://ir.tesla.com:444/x','https://bloomberg.com/x','https://x.com/x']:
        with pytest.raises(ValueError):public_document_url(url)
    assert public_document_url('https://ir.tesla.com/press')

def test_relevance_not_assumed_from_search_scope(intelligence):
    assert intelligence.matches(row(intelligence,'Apple fruit recipe'), 'TSLA') is None
    assert intelligence.matches(row(intelligence), 'TSLA')=='company'
    macro=row(intelligence,'Federal Reserve interest rate statement');macro['scope']='macro'
    assert intelligence.matches(macro,'TSLA')=='macro'
    intelligence.config['excluded']['TSLA']=['recipe']
    assert intelligence.matches(row(intelligence,'Tesla recipe'), 'TSLA') is None

def test_unknown_and_future_publication_not_realtime(intelligence):
    item=intelligence.normalize({'title':'Tesla earnings','url':'https://example.com/a','published_at':'2099-01-01T01:00:00+00:00'},{'id':'a','scope':'TSLA','name':'A'},False)
    assert item['published_at'] is None and item['time_precision']=='unknown' and item['backfill']
    assert intelligence.normalize({'title':'x','url':'javascript:alert(1)'},{'id':'a','name':'A'},False) is None

@pytest.mark.asyncio
async def test_background_baseline_does_not_invoke_model(intelligence):
    async def fetch():return [{'title':'Tesla recall','url':'https://ir.tesla.com/press-release/a','published_at':now()}]
    async def forbidden(*args):raise AssertionError('No inference during baseline')
    intelligence.quick=forbidden;intelligence.config['auto_quick']=True
    await intelligence.collect_one({'id':'a','name':'A','primary':True,'scope':'TSLA'},fetch)
    assert intelligence.health['a']['status']=='ok'
    assert intelligence.store.news_intelligence_rows()[0]['backfill']
    async def failed():raise RuntimeError('fixture')
    await intelligence.collect_one({'id':'a','name':'A','scope':'TSLA'},failed)
    assert intelligence.health['a']['status']=='unavailable' and intelligence.health['a']['last_success']
    assert len(intelligence.store.news_intelligence_rows())==1

@pytest.mark.asyncio
async def test_event_merge_preserves_multiple_sources(intelligence):
    a=row(intelligence,url='https://example.com/a');b=row(intelligence,url='https://example.com/b');b.update(source='official',source_primary=True)
    intelligence.store.ingest_news([a,b]);events=await intelligence.events('TSLA')
    assert len(events)==1 and len(events[0]['sources'])==2 and events[0]['verification']=='原始公告'

@pytest.mark.asyncio
async def test_quick_report_citations_cache_and_no_automatic_call(intelligence):
    item=row(intelligence);intelligence.store.ingest_news([item]);calls=[]
    async def quote(symbol):return envelope({'price':100},'fixture')
    async def complete(messages,**kwargs):
        calls.append(messages)
        return {'content':json.dumps({'summary':'fixture','facts':[{'claim':'报道更新','evidence_ids':[item['event_id']],'pathway':'需核查','horizon':'一周','confirmation':'原始公告'}],'scenarios':[],'limitations':['仅标题']})}
    intelligence.service.quote=quote;intelligence.service.llm=SimpleNamespace(complete=complete)
    job=await intelligence.quick('TSLA',[item['event_id']]);await intelligence.workers[job['id']]
    saved=intelligence.store.snapshot(job['id']);assert saved['status']=='completed' and not intelligence.quick_active
    cached=await intelligence.quick('TSLA',[item['event_id']]);assert cached['cache_hit'] and len(calls)==1

@pytest.mark.asyncio
async def test_quick_invalid_evidence_fails(intelligence):
    intelligence.store.ingest_news([row(intelligence)])
    async def quote(symbol):return envelope({},'fixture')
    async def complete(*args,**kwargs):return {'content':json.dumps({'summary':'fixture','facts':[{'claim':'x','evidence_ids':['invented'],'pathway':'x','horizon':'x','confirmation':'x'}],'scenarios':[],'limitations':[]})}
    intelligence.service.quote=quote;intelligence.service.llm=SimpleNamespace(complete=complete)
    job=await intelligence.quick('TSLA',[]);await intelligence.workers[job['id']]
    assert intelligence.store.snapshot(job['id'])['status']=='failed'

@pytest.mark.asyncio
async def test_config_validation_and_persistence(intelligence):
    kwargs=dict(terms=['robotaxi'],excluded=['recipe'],company_interval=120,auto_quick=False,sources=[{**s,'enabled':False} for s in PRESETS])
    await intelligence.configure('TSLA',**kwargs)
    assert intelligence.store.get('news-intelligence-config')[0]['terms']['TSLA']==['robotaxi']
    view=await intelligence.view('TSLA');assert all(s['status']=='disabled' for s in view['sources'] if s['id'] in {x['id'] for x in PRESETS})
    with pytest.raises(ValueError):await intelligence.configure('TSLA',**{**kwargs,'sources':[{'id':'private','url':'http://localhost'}]})

@pytest.mark.asyncio
async def test_news_specific_deep_context_reaches_workspace(tmp_path,monkeypatch):
    from marketpilot.workspace import Workspace
    from marketpilot import workspace as module
    store=Store(tmp_path);seen=[]
    async def quote(symbol):return envelope({'price':100},'fixture')
    async def history(symbol):return envelope({'bars':[]},'fixture')
    async def evidence(symbol,ids):
        assert symbol=='TSLA' and ids==['event']
        return {'events':[{'event_id':'event','title':'Tesla official earnings','url':'https://ir.tesla.com/press'}],'documents':[],'missing':['consensus unavailable']}
    service=SimpleNamespace(store=store,quote=quote,history=history,news_intelligence=SimpleNamespace(research_evidence=evidence))
    workspace=Workspace(service)
    monkeypatch.setattr(workspace,'integrations',lambda:{'dexter':{'available':True}})
    async def research(query,context,iterations):
        seen.append(json.loads(context));return envelope({'answer':'fixture report'},'fixture')
    monkeypatch.setattr(module,'dexter_research',research)
    job=await workspace.start('dexter','TSLA','fixture',news_request={'event_ids':['event'],'purpose':'news_deep'})
    await workspace.workers[job['id']]
    assert seen[0][0]['tool']=='news_intelligence_evidence'
    assert (await workspace.get(job['id']))['result']['data']['answer']=='fixture report'
    restored=Workspace(service);await restored.restore()
    assert (await restored.get(job['id']))['news_request']['purpose']=='news_deep'

@pytest.mark.asyncio
async def test_collector_runs_without_ui_and_obeys_due_time(intelligence):
    calls=[]
    intelligence.config['watchlist']=['TSLA'];intelligence.config['sources']=[]
    async def yahoo(symbol):calls.append('yahoo');return [{'title':'Tesla deliveries','url':'https://example.com/a','published_at':now()}]
    async def rss(symbol,google=False):calls.append('rss');return [{'title':'Tesla earnings','url':'https://example.com/'+str(google),'published_at':now()}]
    intelligence.service.news=SimpleNamespace(yahoo=yahoo,rss=rss)
    await intelligence.collect_due();await intelligence.collect_due()
    assert len(calls)==3 and len(intelligence.store.news_intelligence_rows())==3

@pytest.mark.asyncio
async def test_quick_cancel_persists_and_releases_slot(intelligence):
    intelligence.store.ingest_news([row(intelligence)]);entered=asyncio.Event()
    async def quote(symbol):return envelope({},'fixture')
    async def complete(*args,**kwargs):entered.set();await asyncio.Future()
    intelligence.service.quote=quote;intelligence.service.llm=SimpleNamespace(complete=complete)
    job=await intelligence.quick('TSLA',[]);await entered.wait();saved=await intelligence.cancel(job['id'])
    assert saved['status']=='cancelled' and intelligence.quick_active is None

@pytest.mark.asyncio
async def test_public_material_is_unverified_and_retrievable(intelligence):
    saved=await intelligence.add_material('TSLA','Quarterly earnings excerpt','https://ir.tesla.com/press','Revenue increased. This is a user supplied public financial table.')
    events=await intelligence.events('TSLA')
    assert events[0]['verification']=='用户摘录 · 待核实' and not events[0]['source_primary']
    result=await intelligence.research_evidence('TSLA',[saved['event_id']])
    assert 'Revenue' in result['documents'][0]['passages']
    with pytest.raises(ValueError):await intelligence.add_material('TSLA','Test title','https://localhost/secret','x'*100)

@pytest.mark.asyncio
async def test_evidence_deep_horizons_and_citation_validation(intelligence):
    report={'summary':'fixture','horizons':[{'horizon':h,'direction':'conditional','volatility':'conditional','drivers':['evidence only'],'confirmation':'new official release','evidence_ids':['get_quote']} for h in ('当日','一周','一月')],'financial_channels':[],'limitations':['缺少财报和共识']}
    async def complete(*args,**kwargs):return {'content':json.dumps(report)}
    intelligence.service.llm=SimpleNamespace(complete=complete)
    result=await intelligence.evidence_deep('TSLA','fixture',[{'tool':'news_intelligence_evidence','result':{'events':[]}}])
    assert result['status']=='partial' and '一月' in result['data']['answer']
    report['horizons'][0]['evidence_ids']=['unknown-source']
    with pytest.raises(ValueError):await intelligence.evidence_deep('TSLA','fixture',[])

@pytest.mark.asyncio
async def test_concurrent_quick_start_allows_only_one_job(intelligence):
    intelligence.store.ingest_news([row(intelligence)]);entered=asyncio.Event()
    async def quote(symbol):raise AssertionError('Quick classification must not wait for a quote')
    async def complete(*args,**kwargs):entered.set();await asyncio.Future()
    intelligence.service.quote=quote
    intelligence.service.llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash')
    results=await asyncio.gather(intelligence.quick('TSLA',[]),intelligence.quick('TSLA',[]),return_exceptions=True)
    assert all(isinstance(x,dict) for x in results)
    assert results[0]['id']==results[1]['id'] and len(intelligence.workers)==1
    await entered.wait();await intelligence.close()

@pytest.mark.asyncio
async def test_first_success_after_failure_is_backfill(intelligence):
    intelligence.config['auto_quick']=True
    async def fail():raise RuntimeError('fixture')
    async def good():return [{'title':'Tesla recall','url':'https://ir.tesla.com/press-release/fixture','published_at':now()}]
    source={'id':'initial','name':'first','primary':True,'scope':'TSLA'}
    await intelligence.collect_one(source,fail);await intelligence.collect_one(source,good)
    assert intelligence.store.news_intelligence_rows()[0]['backfill']
    assert not intelligence.store.history('news_impact','TSLA')

def test_historical_risk_zero_returns_and_missing_data():
    from marketpilot.analytics.news_risk import historical_risk
    bars=[{'time':i,'close':100.} for i in range(41)]
    risk=historical_risk(bars)
    assert risk['rv20_annualized_pct']==0 and risk['previous_rv20_annualized_pct']==0
    bars[-1]['close']=None
    assert historical_risk(bars)['rv20_annualized_pct'] is None

@pytest.mark.asyncio
async def test_custom_public_web_source_configured_with_host_guard(intelligence):
    sources=[*PRESETS,{'id':'web-a1234567','name':'Public Fed page','kind':'web','url':'https://www.federalreserve.gov/newsevents/pressreleases.htm','scope':'macro','enabled':True,'interval':300,'selector':'a'}]
    await intelligence.configure('TSLA',[],[],180,False,sources)
    assert intelligence.config['sources'][-1]['kind']=='web'
    sources[-1]['url']='https://127.0.0.1/private'
    with pytest.raises(ValueError):await intelligence.configure('TSLA',[],[],180,False,sources)

def test_unknown_price_conditions_are_flagged():
    from marketpilot.analytics.news_risk import numeric_conditions
    evidence=[{'tool':'get_quote','result':{'data':{'price':377.14,'day_high':379.5}}}]
    good={'horizons':[{'direction':'突破379.5时的条件情景','confirmation':'一周后确认'}]}
    assert not numeric_conditions(good,evidence)
    bad={'horizons':[{'direction':'突破400','confirmation':'到达330-340'}]}
    assert '400' in numeric_conditions(bad,evidence)[0]

def quick_event(index,title=None):
 return {'event_id':'e%d'%index,'content_hash':'hash%d'%index,'title':title or 'Tesla deliveries update %d'%index,'kind':'company','matched_scope':'company','source_primary':False,'published_at':None}
def impact(event_id,direction='uncertain'):
 return {'event_id':event_id,'direction':direction,'magnitude':'unknown','reason':'合成事件缺乏可核验资料，不能判断方向。','horizon':'未知'}

@pytest.mark.asyncio
async def test_zero_model_coverage_is_rule_screen_attributed_without_retry(tmp_path):
 calls=[]
 async def complete(*args,**kwargs):
  calls.append(1)
  return {'content':json.dumps({'summary':'fixture','stock_impacts':[],'facts':[],'scenarios':[],'limitations':['模型未给出事件方向']})}
 ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash')))
 job={'id':'coverage-none','ticker':'TSLA','status':'queued'}
 await ni.execute_quick(job,[quick_event(1),quick_event(2)])
 assert job['status']=='completed' and len(calls)==1
 coverage=job['coverage']
 assert coverage['status']=='none' and coverage['expected_events']==2 and coverage['model_events']==0
 assert coverage['missing_event_ids']==['e1','e2'] and coverage['fallback_basis']=='rule_screen'
 assert all(x['attribution']=='rule_screen' for x in coverage['events'])
 assert {r['event_id'] for r in coverage['rule_fallback']}=={'e1','e2'}
 assert all(r['basis']=='rule_screen' for r in coverage['rule_fallback'])
 assert job['model_result']['limitations']==['模型未给出事件方向']
 assert job['result']['limitations'][0]=='模型未给出事件方向' and any('模型覆盖 0/2' in x for x in job['result']['limitations'])
 await ni.close()

@pytest.mark.asyncio
async def test_full_coverage_keeps_system_gap_notes_even_with_full_model_list(tmp_path):
 model_limitations=['模型自报缺口 %d'%i for i in range(10)]
 async def complete(*args,**kwargs):
  return {'content':json.dumps({'summary':'fixture','stock_impacts':[impact('e1'),impact('e2')],'facts':[],'scenarios':[],'limitations':model_limitations})}
 ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash')))
 job={'id':'coverage-full','ticker':'TSLA','status':'queued'}
 await ni.execute_quick(job,[quick_event(1),quick_event(2)])
 coverage=job['coverage']
 assert coverage['status']=='full' and coverage['model_events']==2 and coverage['missing_event_ids']==[] and coverage['rule_fallback']==[]
 limits=job['result']['limitations']
 assert limits[:10]==model_limitations and len(limits)==12
 assert any('覆盖完整' in x for x in limits) and any('不等于独立事实核验' in x for x in limits)
 from marketpilot.news_intelligence import QuickReport
 assert QuickReport.model_validate(job['result']).limitations==limits
 await ni.close()

@pytest.mark.asyncio
async def test_legacy_report_coverage_is_derived_at_read_time_without_writing(intelligence):
 store=intelligence.store
 report={'id':'legacy-coverage','ticker':'TSLA','status':'completed','created_at':now(),
  'evidence':{'events':[{'event_id':'e1','content_hash':'h1'},{'event_id':'e2','content_hash':'h2'}]},
  'result':{'summary':'旧报告','stock_impacts':[impact('e1')],'facts':[],'scenarios':[],'limitations':['仅标题']}}
 store.save(report['id'],'news_impact','TSLA',report)
 before=store.snapshot(report['id'])
 view=await intelligence.view('TSLA')
 stored=next(r for r in view['quick_reports'] if r['id']=='legacy-coverage')
 assert stored['coverage_derived'] is True and stored['coverage']['basis']=='derived'
 assert stored['coverage']['status']=='partial' and stored['coverage']['model_events']==1
 assert stored['coverage']['missing_event_ids']==['e2'] and '只读补算' in stored['coverage']['note']
 assert store.snapshot(report['id'])==before
 assert 'coverage' not in before

def test_topic_keyword_is_not_company_verification(intelligence):
    intelligence.config['terms']['TSLA']=['tariff']
    event=row(intelligence,'New tariff policy in foreign market')
    assert intelligence.matches(event,'TSLA')=='theme'

def test_system_coverage_note_shows_counts_without_internal_identifiers():
 from marketpilot.news_intelligence import coverage_summary,system_limitations
 hidden_id='private-opaque-event-0123456789'
 coverage=coverage_summary([{'event_id':hidden_id}],[])
 notes=system_limitations([],coverage)
 assert coverage['missing_event_ids']==[hidden_id]
 assert any('0/1' in note and '其余 1 条' in note for note in notes)
 assert all(hidden_id not in note and 'basis=' not in note for note in notes)
