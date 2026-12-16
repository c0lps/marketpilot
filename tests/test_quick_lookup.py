import json
from types import SimpleNamespace

import httpx
import pytest

from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


@pytest.fixture
def intelligence(tmp_path):
    calls=[]
    async def complete(*args,**kwargs):
        calls.append(1)
        return {'content':json.dumps({'summary':'offline cached report','facts':[],'scenarios':[],'limitations':[]})}
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash')))
    ni.store.ingest_news([ni.normalize({'title':'Tesla quarterly deliveries','url':'https://example.com/tesla'},
        {'id':'fixture','name':'Fixture','scope':'TSLA'},False)])
    ni.service.news_intelligence=ni;ni.test_calls=calls
    return ni


def policy(**changes):
    return SimpleNamespace(status=lambda:{'configured':True,'paused':False,'needs_review':False,'daily_limit':'1','remaining':'1',**changes})


async def seed(ni):
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    return ni.store.snapshot(job['id'])


@pytest.mark.asyncio
async def test_lookup_hit_is_read_only_even_with_pending_storage_and_unset_budget(intelligence,monkeypatch):
    from marketpilot import app as module
    ni=intelligence;saved=await seed(ni);before=ni.store.snapshot(saved['id'])
    ni.service.budget=policy(configured=False,daily_limit=None,remaining=None)
    ni.quick_jobs[saved['id']]={**saved,'persistence_status':'pending','persistence_note':'local fixture'}
    def forbidden(*args):raise AssertionError('cache lookup cannot write, retry storage or infer')
    monkeypatch.setattr(ni.store,'save',forbidden);monkeypatch.setattr(ni.quick_journal,'save',forbidden)
    monkeypatch.setattr(module,'service',ni.service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        response=await client.get('/api/intelligence/TSLA/quick-cache')
    data=response.json();assert response.status_code==200
    assert data['status']=='hit' and data['report']['id']==saved['id']
    assert data['read_only'] and not data['task_started'] and not data['llm_calls'] and not data['external_requests']
    assert data['report']['persistence_status']=='pending'
    assert ni.store.snapshot(saved['id'])==before and ni.test_calls==[1]


@pytest.mark.asyncio
async def test_lookup_miss_never_starts_or_saves_a_job(intelligence,monkeypatch):
    from marketpilot import app as module
    ni=intelligence;monkeypatch.setattr(module,'service',ni.service)
    def forbidden(*args):raise AssertionError('read-only miss must stay free')
    monkeypatch.setattr(ni.store,'save',forbidden)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        response=await client.get('/api/intelligence/TSLA/quick-cache')
    data=response.json();assert response.status_code==200 and data['status']=='miss' and data['report'] is None
    assert data['read_only'] and not data['task_started'] and not data['llm_calls']
    assert ni.test_calls==[] and ni.workers=={} and ni.quick_active is None


@pytest.mark.asyncio
@pytest.mark.parametrize('state',['missing','unconfigured','paused','review','exhausted','unknown_remaining'])
async def test_blocked_budget_rejects_new_quick_before_creating_job(intelligence,monkeypatch,state):
    from marketpilot import app as module
    ni=intelligence
    states={'unconfigured':{'configured':False,'daily_limit':None,'remaining':None},'paused':{'paused':True,'daily_limit':'0','remaining':'0'},
            'review':{'needs_review':True},'exhausted':{'remaining':'0'},'unknown_remaining':{'remaining':None}}
    if state!='missing':ni.service.budget=policy(**states[state])
    monkeypatch.setattr(module,'service',ni.service)
    async def forbidden(*args,**kwargs):raise AssertionError('blocked deep admission cannot create a task')
    monkeypatch.setattr(module,'workspace',SimpleNamespace(start=forbidden))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        response=await client.post('/api/intelligence/TSLA/quick',json={'event_ids':[]})
        deep=await client.post('/api/intelligence/TSLA/deep',json={'event_ids':[]})
    assert response.status_code==409 and ni.test_calls==[]
    assert deep.status_code==409
    assert ni.store.history('news_impact','TSLA')==[] and ni.quick_active is None and ni.workers=={}


@pytest.mark.asyncio
async def test_existing_valid_cache_stays_available_when_new_analysis_is_blocked(intelligence,monkeypatch):
    from marketpilot import app as module
    ni=intelligence;saved=await seed(ni);ni.service.budget=policy(configured=False,remaining=None,daily_limit=None)
    monkeypatch.setattr(module,'service',ni.service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        response=await client.post('/api/intelligence/TSLA/quick',json={'event_ids':[]})
    assert response.status_code==202 and response.json()['cache_hit'] and response.json()['id']==saved['id']
    assert ni.test_calls==[1]


@pytest.mark.asyncio
async def test_positive_known_state_still_allows_normal_quick_admission(intelligence,monkeypatch):
    from marketpilot import app as module
    ni=intelligence;ni.service.budget=policy();monkeypatch.setattr(module,'service',ni.service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        response=await client.post('/api/intelligence/TSLA/quick',json={'event_ids':[]})
        assert response.status_code==202
        id=response.json()['id']
        worker=ni.workers.get(id)
        if worker:await worker
    assert ni.test_calls==[1] and ni.store.snapshot(id)['status']=='completed'


@pytest.mark.asyncio
async def test_cache_selection_and_query_bound_remain_read_only(intelligence,monkeypatch):
    from marketpilot import app as module
    ni=intelligence;saved=await seed(ni);monkeypatch.setattr(module,'service',ni.service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        hit=await client.get('/api/intelligence/TSLA/quick-cache',params={'event_id':saved['event_ids'][0]})
        missing=await client.get('/api/intelligence/TSLA/quick-cache',params={'event_id':'not-in-current-material'})
        partial=await client.get('/api/intelligence/TSLA/quick-cache',params=[('event_id',saved['event_ids'][0]),('event_id','no-longer-available')])
        too_many=await client.get('/api/intelligence/TSLA/quick-cache',params=[('event_id',str(i)) for i in range(7)])
    assert hit.status_code==200 and hit.json()['report']['id']==saved['id']
    assert missing.status_code==409 and partial.status_code==409 and too_many.status_code==422
    assert ni.test_calls==[1] and len(ni.store.history('news_impact','TSLA'))==1
