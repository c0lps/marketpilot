import asyncio,json,threading,time
from types import SimpleNamespace

import pytest

from marketpilot import app as module
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.quick_updates import QuickUpdates,project_job,revision_of,PROJECTION_FIELDS
from marketpilot.storage import Store

def job(status='running',id='job-1',ticker='TSLA',**extra):
    base={'id':id,'ticker':ticker,'status':status,'model':'fixture-model','created_at':'2026-10-19T00:00:00Z',
          'finished_at':None,'error':None,'timings':{'admission_write_ms':1},'persistence_status':None,
          'persistence_note':None,'event_ids':['event-1'],'result':{'summary':'must not leak'},
          'evidence':{'events':[{'title':'must not leak'}]}}
    base.update(extra)
    return base


def reader(job):
    async def read_job(expected_id):
        return job if job.get('id')==expected_id else None
    return read_job


def test_projection_keeps_legacy_fields_and_hides_payload():
    source=job()
    projection=project_job(source,'job-1')
    assert tuple(projection)==PROJECTION_FIELDS
    assert 'result' not in projection and 'evidence' not in projection and 'event_ids' not in projection
    assert project_job(source,'other') is None
    assert project_job({**source,'event_ids':'not-a-list'},'job-1') is None
    assert project_job(None,'job-1') is None
    revision=revision_of(projection)
    assert len(revision)==64 and revision==revision.lower()
    assert revision==revision_of(project_job(dict(reversed(list(source.items()))),'job-1'))


async def test_first_snapshot_and_immediate_terminal_change():
    updates=QuickUpdates();source=job()
    started=time.monotonic()
    first=await updates.wait(reader(source),'job-1',None,10)
    assert time.monotonic()-started<0.5 and first['changed'] is False
    assert first['revision']==revision_of(project_job(source,'job-1'))
    source.update(status='completed',finished_at='2026-10-19T00:01:00Z')
    started=time.monotonic()
    changed=await updates.wait(reader(source),'job-1',first['revision'],10)
    assert time.monotonic()-started<0.5 and changed['changed'] is True and changed['status']=='completed'
    same=await updates.wait(reader(source),'job-1',changed['revision'],10)
    assert same['changed'] is False and same['status']=='completed','terminal state must return without waiting'


async def test_no_change_times_out_without_resetting_the_deadline():
    updates=QuickUpdates();source=job()
    revision=revision_of(project_job(source,'job-1'))
    started=time.monotonic()
    result=await updates.wait(reader(source),'job-1',revision,0.12)
    elapsed=time.monotonic()-started
    assert result['changed'] is False and result['status']=='running'
    assert 0.1<=elapsed<0.6,elapsed
    budget=time.monotonic()
    assert (await updates.wait(reader(source),'job-1',revision,0))['changed'] is False
    assert time.monotonic()-budget<0.2,'wait=0 must be a read-only snapshot'


async def test_notify_between_read_and_wait_is_not_lost():
    updates=QuickUpdates();source=job();loop=asyncio.get_running_loop();reads=[]
    old_revision=revision_of(project_job(source,'job-1'))
    def mutate():source.update(status='completed');updates.notify()
    async def read_job(expected_id):
        reads.append(1)
        if len(reads)==1:loop.call_soon(mutate)
        return source
    result=await asyncio.wait_for(updates.wait(read_job,'job-1',old_revision,2),1)
    assert result['changed'] is True and result['status']=='completed'


async def test_cancelling_one_waiter_does_not_affect_peers_or_background_task():
    updates=QuickUpdates();source_a=job(id='job-a');source_b=job(id='job-b',ticker='NVDA')
    rev_a=revision_of(project_job(source_a,'job-a'));rev_b=revision_of(project_job(source_b,'job-b'))
    model_task=asyncio.create_task(asyncio.sleep(5))
    waiter_a=asyncio.create_task(updates.wait(reader(source_a),'job-a',rev_a,3))
    waiter_b=asyncio.create_task(updates.wait(reader(source_b),'job-b',rev_b,3))
    await asyncio.sleep(0.05);waiter_a.cancel()
    await asyncio.gather(waiter_a,return_exceptions=True)
    source_b.update(status='completed');updates.notify()
    result=await asyncio.wait_for(waiter_b,1)
    assert result['changed'] is True and result['status']=='completed'
    assert not model_task.done(),'cancelling progress waits must not cancel the model task'
    model_task.cancel();await asyncio.gather(model_task,return_exceptions=True)


def quick_intelligence(tmp_path,complete=None):
    async def default_complete(*args,**kwargs):
        return {'content':json.dumps({'summary':'fixture','facts':[],'scenarios':[],'limitations':[]})}
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete or default_complete,model_for=lambda purpose:'deepseek-flash')))
    ni.store.ingest_news([ni.normalize({'title':'Tesla deliveries announcement','url':'https://example.com/tesla'},{'id':'fixture','name':'Fixture','scope':'TSLA'},False)])
    return ni


async def wait_running(ni,job_id,timeout=2):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        view=await ni.quick_job(job_id)
        if view.get('status')=='running':return view
        await asyncio.sleep(0.01)
    raise AssertionError('job never reached running')


async def test_real_worker_notifies_running_to_completed(tmp_path):
    # Gate the synthetic model so the job cannot finish before the test has
    # actually observed running and started its subscription. Without the gate
    # this only passes when SQLite/thread timing happens to be slow enough.
    release=asyncio.Event();entered=asyncio.Event()
    async def gated(*args,**kwargs):
        entered.set()
        await asyncio.wait_for(release.wait(),5)
        return {'content':json.dumps({'summary':'fixture','facts':[],'scenarios':[],'limitations':[]})}
    ni=quick_intelligence(tmp_path,gated)
    job=await ni.quick('TSLA',[])
    # Running-write/prompt timings may change after the status first becomes running.
    # Subscribe only once the gated synthetic model has actually been entered.
    await asyncio.wait_for(entered.wait(),2)
    running=await wait_running(ni,job['id'])
    cursor=revision_of(project_job(running,job['id']))
    started=time.monotonic()
    waiter=asyncio.create_task(ni.quick_updates.wait(ni.quick_job,job['id'],cursor,3))
    await asyncio.sleep(0.05)
    assert not waiter.done(),'the waiter must be subscribed while the job is still running'
    release.set()
    result=await asyncio.wait_for(waiter,2)
    assert result['changed'] is True and result['status']=='completed'
    assert time.monotonic()-started<1
    assert ni.store.snapshot(job['id'])['status']=='completed'


async def test_real_worker_notifies_running_to_cancelled(tmp_path):
    entered=asyncio.Event()
    async def blocked(*args,**kwargs):
        entered.set();await asyncio.sleep(30)
    ni=quick_intelligence(tmp_path,blocked)
    job=await ni.quick('TSLA',[]);await asyncio.wait_for(entered.wait(),2)
    running=await wait_running(ni,job['id'])
    cursor=revision_of(project_job(running,job['id']))
    waiter=asyncio.create_task(ni.quick_updates.wait(ni.quick_job,job['id'],cursor,3))
    await ni.cancel(job['id'])
    result=await asyncio.wait_for(waiter,2)
    assert result['changed'] is True and result['status']=='cancelled'
    assert ni.store.snapshot(job['id'])['status']=='cancelled'


async def test_pending_terminal_save_is_not_reported_completed_early(tmp_path,monkeypatch):
    ni=quick_intelligence(tmp_path);entered=asyncio.Event();release=threading.Event();loop=asyncio.get_running_loop();original=ni.store.save
    def save(id,kind,symbol,state):
        if kind=='news_impact' and state.get('status')=='completed':
            loop.call_soon_threadsafe(entered.set);assert release.wait(3)
            raise OSError('synthetic storage failure')
        return original(id,kind,symbol,state)
    monkeypatch.setattr(ni.store,'save',save)
    job=await ni.quick('TSLA',[])
    try:
        await asyncio.wait_for(entered.wait(),2)
        finalizing=await ni.quick_job(job['id'])
        assert finalizing['status']=='running' and finalizing['persistence_status']=='saving'
        cursor=revision_of(project_job(finalizing,job['id']))
        early=await ni.quick_updates.wait(ni.quick_job,job['id'],cursor,0.2)
        assert early['changed'] is False and early['status']=='running','terminal save in progress must not read as completed'
        waiter=asyncio.create_task(ni.quick_updates.wait(ni.quick_job,job['id'],cursor,3))
        release.set()
        result=await asyncio.wait_for(waiter,2)
        assert result['status']=='completed' and result['changed'] is True
        assert result['persistence_status']=='pending'
    finally:
        release.set();await ni.close()


def api_service(intelligence=None,store=None):
    return SimpleNamespace(store=store,news_intelligence=intelligence)


class _EmptyRequest:
    """Stand-in Request for direct route calls: one http.request, then silence.

    The route now ties its wait to the ASGI connection, so it needs a request
    whose receive reports the initial body-free GET and then never disconnects.
    The route's own cleanup cancels this monitor once the short result returns.
    """

    def __init__(self):
        self.calls=0
        self._idle=asyncio.Event()

    async def receive(self):
        self.calls+=1
        if self.calls==1:return {'type':'http.request','body':b'','more_body':False}
        await self._idle.wait()
        return {'type':'http.disconnect'}


async def test_updates_route_snapshot_404_and_503(tmp_path,monkeypatch):
    ni=SimpleNamespace(quick_jobs={},quick_updates=QuickUpdates())
    async def quick_job(id):return job() if id=='job-1' else None
    ni.quick_job=quick_job
    monkeypatch.setattr(module,'service',api_service(ni))
    legacy=await module.intelligence_job_status('job-1')
    assert set(legacy)==set(PROJECTION_FIELDS) and legacy['id']=='job-1'
    snapshot=await module.intelligence_job_updates(_EmptyRequest(),'job-1',None,0)
    assert snapshot['id']=='job-1' and snapshot['changed'] is False and len(snapshot['revision'])==64
    assert 'result' not in snapshot and 'evidence' not in snapshot
    with pytest.raises(module.HTTPException) as missing:
        await module.intelligence_job_updates(_EmptyRequest(),'unknown',None,0)
    assert missing.value.status_code==404
    no_wait=SimpleNamespace(quick_job=quick_job)
    monkeypatch.setattr(module,'service',api_service(no_wait))
    with pytest.raises(module.HTTPException) as unavailable:
        await module.intelligence_job_updates(_EmptyRequest(),'job-1',None,0)
    assert unavailable.value.status_code==503


def test_updates_route_rejects_bad_parameters_without_starting_work(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    ni=SimpleNamespace()
    async def quick_job(id):return job()
    ni.quick_job=quick_job;ni.quick_updates=QuickUpdates()
    monkeypatch.setattr(module,'service',api_service(ni))
    client=TestClient(module.app)
    try:
        for query in ('?wait=11','?wait=-1','?wait=x','?after=ABC','?after='+'a'*63,'?after='+'A'*64):
            assert client.get('/api/intelligence-job/job-1/updates'+query).status_code==422,query
        ok=client.get('/api/intelligence-job/job-1/updates?wait=0')
        assert ok.status_code==200 and ok.json()['status']=='running'
    finally:
        client.close()
