import asyncio,json
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
import httpx,pytest
from marketpilot.service import Service
from marketpilot.storage import Store
from marketpilot.keyed_locks import KeyedLocks
from marketpilot.models import envelope,now
from marketpilot.adapters import llm as module

def isolated_service(path):
    service=object.__new__(Service)
    service.store=Store(path);service.locks=KeyedLocks()
    return service

@pytest.mark.asyncio
async def test_options_one_shot_then_cache_and_pause(tmp_path):
    service=isolated_service(tmp_path);calls=[]
    async def fetch(symbol):
        calls.append(symbol)
        return envelope({'contracts':[dict(symbol='C',type='call',expiration='2026-10-09',strike=10,bid=1,ask=2,mid=1.5,iv=.3)]},'fixture')
    service.tradingview_options=SimpleNamespace(fetch=fetch)
    await service.options('NVDA');await service.options('NVDA')
    assert len(calls)==1
    assert (await service.options_events('NVDA'))['data']['observation_state']=='warming'
    await service.options('NVDA',True);await service.options('NVDA');await service.options_events('NVDA')
    assert len(calls)==2
    active=await service.options_events('NVDA')
    assert active['data']['observation_state']=='active' and active['timestamp'] is None
    async def unavailable(symbol):return envelope({'contracts':[]},'fixture',status='unavailable')
    service.tradingview_options.fetch=unavailable
    stale=await service.options('NVDA',True)
    assert stale['status']=='stale'
    async def options(symbol):return stale
    service.options=options
    paused=await service.options_events('NVDA')
    assert paused['status']=='stale' and paused['data']['observation_state']=='paused'
    assert paused['data']['last_successful_observation']==active['data']['last_successful_observation']

@pytest.mark.asyncio
@pytest.mark.parametrize('status,contracts,expected',[('unavailable',[], 'paused'),('partial',[], 'paused'),('partial',[{'symbol':'C'}],'active')])
async def test_events_preserve_status_and_existing_records(tmp_path,status,contracts,expected):
    service=isolated_service(tmp_path)
    service.store.save('base','options_tv_snapshot','NVDA',{'observed_at':now(),'comparison_ready':True})
    service.store.save('event','options_tv_events','NVDA',{'events':[{'id':'event'}]})
    async def options(symbol):return envelope({'contracts':contracts},'fixture',status=status)
    service.options=options
    result=await service.options_events('NVDA')
    assert result['status']==status and result['data']['observation_state']==expected
    assert result['data']['events'][0]['id']=='event' and result['timestamp'] is None

@pytest.mark.asyncio
async def test_observation_gap_rebuilds_baseline(tmp_path):
    service=isolated_service(tmp_path)
    old=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
    service.store.save('options-tv-last-NVDA','options_tv_snapshot','NVDA',{'contracts':[{'symbol':'C'}],'observed_at':old})
    async def fetch(symbol):return envelope({'contracts':[{'symbol':'C','mid':2}]},'fixture')
    service.tradingview_options=SimpleNamespace(fetch=fetch)
    result=await service.options_events('NVDA')
    assert result['data']['observation_state']=='warming' and not result['data']['events']

@pytest.mark.asyncio
async def test_summary_dedup_restart_model_and_content(tmp_path,monkeypatch):
    config={'key':'test-only','base':'https://fixture.example','model':'fixture-model'}
    monkeypatch.setattr(module,'llm_config',lambda:config)
    store=Store(tmp_path);llm=module.LLM(store);calls=[]
    async def complete(messages,**kwargs):
        calls.append(messages);await asyncio.sleep(.01)
        return {'content':json.dumps({'points':[{'text':'fixture','kind':'fact','news_ids':['a']}],'bullish':[],'bearish':[],'impact':'unknown','horizon':'unknown','confidence':.1})}
    monkeypatch.setattr(llm,'complete',complete)
    items=[dict(id='a',title='Original',url='https://fixture.example/a',published_at=now(),source='fixture')]
    results=await asyncio.gather(*(llm.summarize(items) for _ in range(4)))
    assert len(calls)==1 and sum(r['cache_hit'] for r in results)==3
    restarted=module.LLM(store);monkeypatch.setattr(restarted,'complete',complete)
    assert (await restarted.summarize(items))['cache_hit'] and len(calls)==1
    await restarted.summarize([{**items[0],'title':'Changed'}]);assert len(calls)==2
    config['model']='other-model';await restarted.summarize(items);assert len(calls)==3
    assert not len(llm.summary_locks)

@pytest.mark.asyncio
async def test_summary_failure_not_cached(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'test','base':'https://fixture.example','model':'fixture'})
    llm=module.LLM(Store(tmp_path));calls=[]
    async def complete(*args,**kwargs):calls.append(1);return {'content':'invalid'}
    monkeypatch.setattr(llm,'complete',complete)
    items=[dict(id='a',title='title',url='u',published_at=now(),source='s')]
    assert (await llm.summarize(items))['status']=='unavailable'
    await llm.summarize(items);assert len(calls)==2

@pytest.mark.asyncio
async def test_llm_concurrency_usage_and_no_sensitive_content(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'dummy-secret','base':'https://fixture.example','model':'fixture'})
    active=0;peak=0
    async def handler(request):
        nonlocal active,peak
        active+=1;peak=max(peak,active);await asyncio.sleep(.01);active-=1
        return httpx.Response(200,json={'choices':[{'message':{'content':'private answer'}}],'usage':{'prompt_tokens':10,'completion_tokens':3,'total_tokens':13,'unsafe':'private'}})
    monkeypatch.setattr(module,'external_client',lambda **kwargs:httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False))
    store=Store(tmp_path);llm=module.LLM(store)
    await asyncio.gather(*(llm.complete([{'role':'user','content':'private prompt'}],purpose='news_impact' if i%2 else 'research') for i in range(5)))
    records=store.llm_usage()
    assert peak==2 and len(records)==5
    assert all(r['usage']['total_tokens']==13 and r['status']=='ok' for r in records)
    serialized=json.dumps(records)
    assert all(secret not in serialized for secret in ['dummy-secret','private prompt','private answer','unsafe'])
    monkeypatch.setattr(module,'external_client',lambda **kwargs:httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(500)),trust_env=False))
    with pytest.raises(httpx.HTTPStatusError):await llm.complete([])
    assert store.llm_usage()[0]['status']=='failed' and store.llm_usage()[0]['usage'] is None
    await llm.close()

@pytest.mark.asyncio
async def test_missing_usage_is_unknown_and_cancel_releases_slot(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'test-only','base':'https://fixture.example','model':'fixture'})
    entered=asyncio.Event()
    async def handler(request):
        if json.loads(request.content)['messages']:
            entered.set();await asyncio.Future()
        return httpx.Response(200,json={'choices':[{'message':{'content':'ok'}}]})
    monkeypatch.setattr(module,'external_client',lambda **kwargs:httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False))
    store=Store(tmp_path);llm=module.LLM(store)
    task=asyncio.create_task(llm.complete([{'role':'user','content':'fixture'}]))
    await entered.wait();task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert store.llm_usage()[0]['status']=='cancelled'
    assert (await llm.complete([]))['content']=='ok'
    assert store.llm_usage()[0]['usage'] is None

@pytest.mark.asyncio
async def test_usage_endpoint_reports_limited_scope(tmp_path,monkeypatch):
    from marketpilot import app as app_module
    service=SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(usage_record_errors=0))
    monkeypatch.setattr(app_module,'service',service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://testserver',trust_env=False) as client:
        result=(await client.get('/api/llm-usage')).json()
    assert result['items']==[] and result['budget_limit'] is None and result['currency_cost'] is None
    assert 'Vibe 桥' in result['scope'] and '不含原生 Dexter' in result['scope']
    assert '不能当作平台账户账单' in result['scope']
