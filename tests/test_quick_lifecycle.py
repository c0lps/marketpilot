import asyncio
import json
import threading
from types import SimpleNamespace

import pytest

from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


@pytest.fixture
def intelligence(tmp_path):
    calls=[]
    async def complete(*args,**kwargs):
        calls.append(1)
        return {'content':json.dumps({'summary':'local fixture result','facts':[],'scenarios':[],'limitations':[]})}
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash')))
    row=ni.normalize({'title':'Tesla deliveries announcement','url':'https://example.com/tesla'},
                     {'id':'fixture','name':'Fixture','scope':'TSLA'},False)
    ni.store.ingest_news([row]);ni.test_calls=calls
    return ni


@pytest.mark.asyncio
async def test_immediate_cancel_before_worker_first_step_releases_slot(intelligence):
    ni=intelligence;job=await ni.quick('TSLA',[])
    cancelled=await ni.cancel(job['id'])
    assert cancelled['status']=='cancelled' and ni.quick_active is None and ni.test_calls==[]
    assert ni.store.snapshot(job['id'])['status']=='cancelled'


@pytest.mark.asyncio
async def test_close_also_finalizes_never_started_job(intelligence):
    ni=intelligence;job=await ni.quick('TSLA',[])
    await ni.close()
    assert ni.quick_active is None and ni.store.snapshot(job['id'])['status']=='cancelled'
    assert ni.test_calls==[] and ni.workers=={}


def fail_terminal_saves(ni,monkeypatch,partial=False):
    original=ni.store.save
    def save(id,kind,symbol,job):
        if kind=='news_impact' and job['status'] in ('completed','failed','cancelled'):
            if partial:original(id,kind,symbol,job)
            raise OSError('synthetic storage failure')
        return original(id,kind,symbol,job)
    monkeypatch.setattr(ni.store,'save',save)
    return original


@pytest.mark.asyncio
@pytest.mark.parametrize('partial',[False,True])
async def test_terminal_write_failure_keeps_result_and_does_not_reinfer(intelligence,monkeypatch,partial):
    ni=intelligence;original=fail_terminal_saves(ni,monkeypatch,partial)
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    assert ni.quick_active is None
    pending=await ni.quick_job(job['id'])
    assert pending['status']=='completed' and pending['persistence_status']=='pending'
    assert pending['result']['summary']=='local fixture result'
    view=await ni.view('TSLA')
    assert view['quick_reports'][0]['id']==job['id'] and view['quick_reports'][0]['persistence_note']
    repeated=await ni.quick('TSLA',[])
    assert repeated['id']==job['id'] and repeated['cache_hit'] and ni.test_calls==[1]
    assert list((ni.store.directory/'news-impact-recovery').glob('*.json'))
    monkeypatch.setattr(ni.store,'save',original)
    recovered=await ni.quick('TSLA',[])
    assert recovered['id']==job['id'] and recovered['cache_hit'] and ni.test_calls==[1]
    assert ni.store.snapshot(job['id'])['status']=='completed'
    assert not list((ni.store.directory/'news-impact-recovery').glob('*.json'))


@pytest.mark.asyncio
@pytest.mark.parametrize('storage_still_down',[True,False])
async def test_restart_recovers_journal_without_model_call(intelligence,monkeypatch,storage_still_down):
    ni=intelligence;original=fail_terminal_saves(ni,monkeypatch)
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    if not storage_still_down:monkeypatch.setattr(ni.store,'save',original)
    restored=NewsIntelligence(ni.service)
    saved=await restored.quick_job(job['id'])
    assert saved['status']=='completed'
    assert (saved.get('persistence_status')=='pending')==storage_still_down
    assert ni.store.snapshot(job['id'])['status']==('running' if storage_still_down else 'completed')
    assert (await restored.quick('TSLA',[]))['id']==job['id'] and ni.test_calls==[1]
    monkeypatch.setattr(ni.store,'save',original)
    saved=await restored.quick('TSLA',[])
    assert saved['cache_hit'] and saved['id']==job['id'] and ni.test_calls==[1]


@pytest.mark.asyncio
async def test_unrelated_paid_job_is_blocked_until_pending_result_is_saved(intelligence,monkeypatch):
    ni=intelligence;original=fail_terminal_saves(ni,monkeypatch)
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    row=ni.store.news_intelligence_rows()[0];row.update(content_hash='changed-content',excerpt='Revised delivery guidance')
    ni.store.ingest_news([row])
    with pytest.raises(ValueError,match='保存'):await ni.quick('TSLA',[])
    assert ni.test_calls==[1] and ni.quick_active is None
    monkeypatch.setattr(ni.store,'save',original)
    new=await ni.quick('TSLA',[]);await ni.workers[new['id']]
    assert new['id']!=job['id'] and ni.test_calls==[1,1]


@pytest.mark.asyncio
async def test_cancel_during_admission_finishes_save_but_never_starts_model(intelligence,monkeypatch):
    ni=intelligence;entered=asyncio.Event();release=threading.Event();loop=asyncio.get_running_loop();original=ni.store.save
    def save(id,kind,symbol,job):
        if job['status']=='queued':
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(3)
        return original(id,kind,symbol,job)
    monkeypatch.setattr(ni.store,'save',save)
    task=asyncio.create_task(ni.quick('TSLA',[]))
    try:
        await asyncio.wait_for(entered.wait(),1);task.cancel();release.set()
        await asyncio.gather(task,return_exceptions=True)
        assert task.cancelled() and ni.quick_active is None and ni.test_calls==[]
        assert ni.store.history('news_impact','TSLA')[0]['status']=='cancelled'
    finally:release.set();await asyncio.gather(task,return_exceptions=True)


@pytest.mark.asyncio
async def test_cancel_while_terminal_save_is_running_does_not_cancel_finalization(intelligence,monkeypatch):
    ni=intelligence;entered=asyncio.Event();release=threading.Event();loop=asyncio.get_running_loop();original=ni.store.save
    def save(id,kind,symbol,job):
        if job['status']=='completed':
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(3)
        return original(id,kind,symbol,job)
    monkeypatch.setattr(ni.store,'save',save)
    job=await ni.quick('TSLA',[])
    try:
        await asyncio.wait_for(entered.wait(),1)
        progress=await ni.quick_job(job['id'])
        assert progress['status']=='running' and progress['persistence_status']=='saving'
        cancelled=asyncio.create_task(ni.cancel(job['id']))
        await asyncio.sleep(0);release.set();saved=await cancelled
        assert saved['status']=='completed' and ni.quick_active is None and ni.test_calls==[1]
        assert ni.store.snapshot(job['id'])['status']=='completed'
    finally:release.set();await ni.close()


@pytest.mark.asyncio
async def test_cancel_drains_running_writer_before_persisting_terminal_state(intelligence,monkeypatch):
    ni=intelligence;entered=asyncio.Event();release=threading.Event();written=threading.Event()
    loop=asyncio.get_running_loop();original=ni.store.save;finish=ni._finish_quick
    def save(id,kind,symbol,job):
        if job['status']=='running':
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(3)
            result=original(id,kind,symbol,job);written.set();return result
        return original(id,kind,symbol,job)
    async def audited_finish(job):
        assert written.is_set(),'a stale running write could overwrite the terminal status'
        return await finish(job)
    monkeypatch.setattr(ni.store,'save',save);monkeypatch.setattr(ni,'_finish_quick',audited_finish)
    job=await ni.quick('TSLA',[])
    try:
        await asyncio.wait_for(entered.wait(),1)
        cancelled=asyncio.create_task(ni.cancel(job['id']))
        await asyncio.sleep(0);await asyncio.sleep(0);release.set()
        saved=await cancelled
        assert saved['status']=='cancelled' and ni.store.snapshot(job['id'])['status']=='cancelled'
        assert ni.quick_active is None and ni.test_calls==[]
    finally:release.set();await ni.close()


@pytest.mark.asyncio
async def test_initial_admission_write_failure_is_terminal_and_never_calls_model(intelligence,monkeypatch):
    ni=intelligence;original=ni.store.save
    def save(id,kind,symbol,job):
        if job['status']=='queued':raise OSError('synthetic admission failure')
        return original(id,kind,symbol,job)
    monkeypatch.setattr(ni.store,'save',save)
    with pytest.raises(OSError):await ni.quick('TSLA',[])
    assert ni.test_calls==[] and ni.quick_active is None and ni.workers=={}
    assert ni.store.history('news_impact','TSLA')[0]['status']=='failed'


@pytest.mark.asyncio
async def test_both_storage_paths_failing_explicitly_reports_memory_only(intelligence,monkeypatch):
    ni=intelligence;original=fail_terminal_saves(ni,monkeypatch)
    journal_save=ni.quick_journal.save
    def fail(*args):raise OSError('synthetic journal failure')
    monkeypatch.setattr(ni.quick_journal,'save',fail)
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    pending=await ni.quick_job(job['id'])
    assert pending['persistence_status']=='pending' and '内存' in pending['persistence_note']
    assert (await ni.quick('TSLA',[]))['id']==job['id'] and ni.test_calls==[1]
    monkeypatch.setattr(ni.store,'save',original);monkeypatch.setattr(ni.quick_journal,'save',journal_save)
    assert (await ni.quick('TSLA',[]))['cache_hit'] and ni.test_calls==[1]


@pytest.mark.asyncio
async def test_pending_result_status_endpoint_is_read_only_and_compact(intelligence,monkeypatch):
    import httpx
    from marketpilot import app as module
    ni=intelligence;fail_terminal_saves(ni,monkeypatch)
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    monkeypatch.setattr(module,'service',SimpleNamespace(store=ni.store,news_intelligence=ni))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        result=await client.get('/api/intelligence-job/'+job['id'])
        data=result.json()
        assert result.status_code==200 and data['status']=='completed' and data['persistence_status']=='pending'
        assert 'evidence' not in data and 'result' not in data and len(result.content)<2000
        retry=await client.post('/api/intelligence-job/'+job['id']+'/save')
        assert retry.status_code==200 and retry.json()['persistence_status']=='pending'
    assert ni.test_calls==[1]


@pytest.mark.asyncio
async def test_explicit_save_does_not_analyze_newly_collected_material(intelligence,monkeypatch):
    ni=intelligence;original=fail_terminal_saves(ni,monkeypatch)
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    row=ni.store.news_intelligence_rows()[0];row.update(content_hash='changed-after-analysis',excerpt='A different delivery update')
    ni.store.ingest_news([row]);monkeypatch.setattr(ni.store,'save',original)
    result=await ni.retry_quick_save(job['id'])
    assert result['id']==job['id'] and result['status']=='completed' and ni.test_calls==[1]
    assert not list((ni.store.directory/'news-impact-recovery').glob('*.json'))


def test_corrupt_recovery_copy_is_retained_and_never_loaded(tmp_path):
    from marketpilot.quick_recovery import QuickJournal
    journal=QuickJournal(tmp_path)
    job={'id':'safe-id','ticker':'TSLA','event_ids':['test-event'],'status':'completed','result':{'summary':'fixture'}}
    journal.save(job);path=journal.path(job['id'])
    assert path.stat().st_mode & 0o777==0o600 and journal.load()==[job]
    wrapper=json.loads(path.read_text());wrapper['job']['result']['summary']='changed'
    path.write_text(json.dumps(wrapper));before=path.read_bytes()
    assert journal.load()==[] and path.read_bytes()==before
    with pytest.raises(ValueError):journal.path('../escape')
