"""No provider traffic: verify fast preparation, display parity and stage timing."""
import asyncio,copy,json,time
from types import SimpleNamespace
import httpx
import pytest
from marketpilot.models import now
from marketpilot.storage import Store
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.adapters import llm as llm_module

@pytest.fixture
def ni(tmp_path):
    async def complete(*a,**k):return {'content':json.dumps({'summary':'fixture','facts':[],'scenarios':[],'limitations':[]})}
    intelligence=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda p:'deepseek-flash')))
    event=intelligence.normalize({'title':'Tesla quarterly earnings','url':'https://example.com/a','published_at':now()},
        {'id':'fixture','name':'Fixture','scope':'TSLA'},False)
    intelligence.store.ingest_news([event]);return intelligence

@pytest.mark.asyncio
async def test_quick_inputs_do_not_read_or_screen_unrelated_old_reports(ni,monkeypatch):
    async def forbidden(*a):raise AssertionError('presentation history is not a quick input')
    monkeypatch.setattr(ni,'quick_history',forbidden)
    symbol,events,model,signature=await ni.quick_inputs('TSLA',[])
    assert symbol=='TSLA' and model=='deepseek-flash' and signature
    assert len(events)==1 and 'stock_impacts' not in events[0]

@pytest.mark.asyncio
async def test_full_view_reads_history_once_and_keeps_labels(ni,monkeypatch):
    calls=[];original=ni.quick_history
    async def counted(*a):calls.append(1);return await original(*a)
    monkeypatch.setattr(ni,'quick_history',counted)
    view=await ni.view('TSLA')
    assert calls==[1] and view['events'][0]['stock_impacts'] and view['quick_reports']==[]

@pytest.mark.asyncio
async def test_summary_http_skips_history_and_labels_but_preserves_lead_and_count(ni,monkeypatch):
    from marketpilot import app as app_module,news_impact_labels
    full=await ni.view('TSLA')
    async def forbidden(*a):raise AssertionError('summary does not need reports')
    def no_labels(*a):raise AssertionError('summary does not need per-event labels')
    monkeypatch.setattr(ni,'quick_history',forbidden);monkeypatch.setattr(news_impact_labels,'attach',no_labels)
    monkeypatch.setattr(app_module,'service',SimpleNamespace(news_intelligence=ni))
    monkeypatch.setattr(app_module,'workspace',SimpleNamespace(news_summary=lambda symbol:None))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://testserver',trust_env=False) as client:
        response=await client.get('/api/intelligence/TSLA?view=summary')
    assert response.status_code==200
    data=response.json();assert data['event_count']==len(full['events']) and data['lead']['event_id']==full['events'][0]['event_id']
    assert data['collection']==full['collection'] and 'events' not in data and 'quick_reports' not in data

@pytest.mark.asyncio
async def test_raw_events_keep_all_identity_and_source_fields(ni):
    labeled=await ni.events('TSLA');raw=await ni.events('TSLA',with_labels=False)
    assert raw==[{k:v for k,v in row.items() if k!='stock_impacts'} for row in labeled]

@pytest.mark.asyncio
async def test_new_quick_records_preparation_and_worker_stages_without_paid_call(ni):
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    saved=ni.store.snapshot(job['id']);timings=saved['timings']
    assert saved['status']=='completed'
    for name in ['start_lock_ms','recovery_ms','evidence_ms','cache_lookup_ms','preparation_ms','admission_write_ms','running_write_ms','prompt_build_ms','validation_ms','worker_total_ms']:
        assert isinstance(timings[name],(int,float)) and timings[name]>=0
    assert timings['preparation_ms']>=timings['evidence_ms']
    assert timings['worker_total_ms']>=timings['running_write_ms']

@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(llm_module,'llm_config',lambda:{'key':'fixture','model':'deepseek-v4-pro','base':'https://api.deepseek.com/v1'})

@pytest.mark.asyncio
async def test_llm_success_separates_accounting_time_from_response_time(configured,tmp_path,monkeypatch):
    class Client:
        async def post(self,*a,**k):
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'usage':{'prompt_tokens':2,'completion_tokens':1},'choices':[{'message':{'content':'{}'}}]})
        async def aclose(self):pass
    monkeypatch.setattr(llm_module,'external_client',lambda **k:Client())
    def reserve(*a):time.sleep(.01);return 'fixture'
    def settle(*a):time.sleep(.02)
    store=Store(tmp_path);llm=llm_module.LLM(store,SimpleNamespace(reserve=reserve,settle=settle))
    result=await llm.complete([],purpose='news_impact');timings=result['_timings']
    for key in ('reservation_ms','client_ms','response_parse_ms','accounting_ms','client_total_ms'):
        assert timings[key]>=0
    assert timings['client_total_ms']>=timings['total_ms']+timings['accounting_ms']-.01
    assert store.llm_usage()[0]['timing_scope']=='queue_to_response_before_accounting'
    assert 'accounting_ms' not in store.llm_usage()[0]['timings']
    await llm.close()

@pytest.mark.asyncio
async def test_failed_http_keeps_measured_http_duration_and_usage_metadata(configured,tmp_path,monkeypatch):
    class Client:
        async def post(self,*a,**k):
            await asyncio.sleep(.005);raise httpx.ReadTimeout('fixture')
        async def aclose(self):pass
    monkeypatch.setattr(llm_module,'external_client',lambda **k:Client())
    store=Store(tmp_path);llm=llm_module.LLM(store)
    with pytest.raises(httpx.ReadTimeout):await llm.complete([],purpose='news_impact')
    row=store.llm_usage()[0]
    assert row['status']=='failed' and row['timings']['model_http_ms']>0 and row['timings']['client_ms']>=0
    assert row['usage'] is None and 'fixture' not in json.dumps(row)
    await llm.close()

@pytest.mark.asyncio
async def test_client_failure_does_not_invent_a_model_http_duration(configured,tmp_path,monkeypatch):
    def failed(**kwargs):raise RuntimeError('fixture')
    monkeypatch.setattr(llm_module,'external_client',failed)
    store=Store(tmp_path);llm=llm_module.LLM(store)
    with pytest.raises(RuntimeError):await llm.complete([],purpose='news_impact')
    timings=store.llm_usage()[0]['timings']
    assert timings['client_ms']>=0 and 'model_http_ms' not in timings

@pytest.mark.asyncio
async def test_summary_does_not_wait_on_ledger_state_used_only_by_full_view(ni,monkeypatch):
    from marketpilot import app as app_module
    calls=[]
    def blocked():calls.append(1);raise AssertionError('summary must not depend on billing transaction')
    ni.config['auto_quick']=True
    ni.service.budget=SimpleNamespace(status=blocked)
    monkeypatch.setattr(app_module,'service',SimpleNamespace(news_intelligence=ni))
    monkeypatch.setattr(app_module,'workspace',SimpleNamespace(news_summary=lambda symbol:None))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://testserver',trust_env=False) as client:
        response=await client.get('/api/intelligence/TSLA?view=summary')
    assert response.status_code==200 and response.json()['event_count']==1
    assert calls==[]
    full=await ni.view('TSLA')
    assert calls==[1] and full['automation']['status']=='budget_paused'


def test_news_order_index_avoids_temporary_sort_and_keeps_unknown_time_fallback(ni):
    rows=[]
    for i in range(12):
        rows.append(ni.normalize({'title':f'Tesla earnings {i}','url':f'https://example.com/{i}',
            'published_at':None if i%2 else '2020-01-01T01:00:00+00:00'},
            {'id':'fixture','name':'Fixture','scope':'TSLA'},False))
    ni.store.ingest_news(rows)
    with ni.store.connect() as db:db.execute('DROP INDEX IF EXISTS news_intelligence_event_time')
    before=ni.store.news_intelligence_rows()
    ni.store.init_news_intelligence()
    with ni.store.connect() as db:
        plan=db.execute('EXPLAIN QUERY PLAN SELECT payload FROM news_intelligence_items ORDER BY COALESCE(published,first_seen) DESC LIMIT 2000').fetchall()
    assert ni.store.news_intelligence_rows()==before
    assert any('USING INDEX' in row[-1] for row in plan)
    assert all('TEMP B-TREE' not in row[-1] for row in plan)


@pytest.mark.asyncio
async def test_cancelled_http_retains_elapsed_stage_without_claiming_response_parse(configured,tmp_path,monkeypatch):
    entered=asyncio.Event()
    class Client:
        async def post(self,*a,**k):entered.set();await asyncio.Event().wait()
        async def aclose(self):pass
    monkeypatch.setattr(llm_module,'external_client',lambda **k:Client())
    store=Store(tmp_path);llm=llm_module.LLM(store)
    task=asyncio.create_task(llm.complete([],purpose='news_impact'))
    await asyncio.wait_for(entered.wait(),1);task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    record=store.llm_usage()[0]
    assert record['status']=='cancelled' and record['timings']['model_http_ms']>=0
    assert 'response_parse_ms' not in record['timings'] and record['usage'] is None
    await llm.close()

@pytest.mark.asyncio
async def test_status_remains_small_with_detailed_timings(ni,monkeypatch):
    from marketpilot import app as app_module
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    monkeypatch.setattr(app_module,'service',SimpleNamespace(news_intelligence=ni))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://testserver',trust_env=False) as client:
        response=await client.get('/api/intelligence-job/'+job['id'])
    assert response.status_code==200 and len(response.content)<2000
    assert 'result' not in response.json() and 'evidence' not in response.json() and response.json()['timings']['evidence_ms']>=0
