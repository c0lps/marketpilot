"""Committed side effects must finish before cancellation releases the request."""
import asyncio,json,sqlite3,threading
from decimal import Decimal
from types import SimpleNamespace
import pytest
from marketpilot.storage import Store
from marketpilot.llm_budget import LLMBudget
from marketpilot.adapters import llm as direct_module,vibe_llm_bridge as bridge_module

MODEL='deepseek-v4-pro'
BASE='https://api.deepseek.com/v1'
USAGE={'prompt_tokens':10,'completion_tokens':2,'total_tokens':12,'prompt_cache_hit_tokens':0,'prompt_cache_miss_tokens':10}
PAYLOAD={'model':MODEL,'messages':[{'role':'user','content':'synthetic input'}],'max_tokens':256}

@pytest.fixture
def harness(tmp_path,monkeypatch):
    calls=[]
    class Client:
        async def post(self,*a,**k):
            calls.append(1)
            return SimpleNamespace(status_code=200,raise_for_status=lambda:None,json=lambda:{'usage':USAGE,'choices':[{'message':{'content':'{}'}}]})
        async def aclose(self):pass
    for module in (direct_module,bridge_module):
        monkeypatch.setattr(module,'external_client',lambda **k:Client())
        monkeypatch.setattr(module,'llm_config',lambda:{'key':'fixture-only-secret','model':MODEL,'base':BASE})
    budget=LLMBudget(tmp_path);budget.set_daily_limit(1)
    store=Store(tmp_path)
    def engine(kind):
        if kind=='direct':
            obj=direct_module.LLM(store,budget)
            async def run():return await obj.complete(PAYLOAD['messages'],purpose='news_impact',max_tokens=256)
        else:
            obj=bridge_module.VibeLLMBridge(budget=budget,store=store);token=obj.acquire()
            async def run():return await obj.completions('Bearer '+token,dict(PAYLOAD))
        return obj,run
    return SimpleNamespace(budget=budget,store=store,calls=calls,engine=engine)

async def entered(event):
    assert await asyncio.wait_for(asyncio.to_thread(event.wait,2),3)

@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['direct','bridge'])
async def test_cancel_during_committed_reservation_drains_then_settles_without_http(harness,monkeypatch,kind):
    h=harness;committed=threading.Event();release=threading.Event();reserve=h.budget.reserve
    def blocked(*a):
        result=reserve(*a);committed.set();assert release.wait(3);return result
    monkeypatch.setattr(h.budget,'reserve',blocked)
    obj,run=h.engine(kind);task=asyncio.create_task(run())
    try:
        await entered(committed);task.cancel();await asyncio.sleep(0);task.cancel();await asyncio.sleep(0)
        pending=not task.done();release.set()
        with pytest.raises(asyncio.CancelledError):await task
        assert pending,'cancel must wait for the accepted reserve thread'
        state=h.budget.status()
        assert state['reserved_open']=='0.000000' and state['recent'][0]['status']=='uncertain'
        assert state['needs_review'] and Decimal(state['charged_today'])>0 and h.calls==[]
        row=h.store.llm_usage()[0]
        assert row['status']=='cancelled' and row['http_attempted'] is False
        assert row['budget_reservation_id']==state['recent'][0]['id']
        assert 'fixture-only-secret' not in json.dumps(row)
    finally:
        release.set();await asyncio.gather(task,return_exceptions=True);await obj.close()

@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['direct','bridge'])
async def test_repeated_cancel_while_recording_usage_cannot_skip_known_usage_settlement(harness,monkeypatch,kind):
    h=harness;writing=threading.Event();release=threading.Event();record=h.store.record_llm_usage
    def blocked(row):writing.set();assert release.wait(3);return record(row)
    monkeypatch.setattr(h.store,'record_llm_usage',blocked)
    obj,run=h.engine(kind);task=asyncio.create_task(run())
    try:
        await entered(writing);task.cancel();await asyncio.sleep(0);task.cancel();await asyncio.sleep(0)
        pending=not task.done();release.set()
        with pytest.raises(asyncio.CancelledError):await task
        assert pending
        state=h.budget.status()
        assert state['recent'][0]['status']=='settled' and not state['needs_review'] and Decimal(state['charged_today'])>0
        assert len(h.calls)==1 and len(h.store.llm_usage())==1
        assert h.store.llm_usage()[0]['budget_reservation_id']==state['recent'][0]['id']
    finally:
        release.set();await asyncio.gather(task,return_exceptions=True);await obj.close()

@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['direct','bridge'])
async def test_commit_failure_is_never_accepted_as_permission_to_send(harness,monkeypatch,kind):
    h=harness;original=h.budget._tx
    class FailingCommit:
        def __init__(self,db):self.db=db
        def execute(self,sql,*a):
            if sql=='COMMIT':raise sqlite3.OperationalError('synthetic commit failure')
            return self.db.execute(sql,*a)
        def close(self):self.db.close()
    monkeypatch.setattr(h.budget,'_tx',lambda:FailingCommit(original()))
    obj,run=h.engine(kind)
    try:
        with pytest.raises(Exception):await run()
        assert h.calls==[]
        monkeypatch.setattr(h.budget,'_tx',original)
        assert h.budget.status()['recent']==[] and h.store.llm_usage()==[]
    finally:await obj.close()

@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['direct','bridge'])
async def test_anyio_level_cancel_drains_reservation_and_never_sends(harness,monkeypatch,kind):
    import anyio
    h=harness;committed=threading.Event();release=threading.Event();reserve=h.budget.reserve;scopes=[]
    def blocked(*a):result=reserve(*a);committed.set();assert release.wait(3);return result
    monkeypatch.setattr(h.budget,'reserve',blocked)
    obj,run=h.engine(kind)
    async def scoped():
        with anyio.CancelScope() as scope:scopes.append(scope);await run()
    task=asyncio.create_task(scoped())
    try:
        await entered(committed);scopes[0].cancel();await asyncio.sleep(0)
        assert not task.done();release.set();await asyncio.wait_for(task,2)
        assert h.calls==[] and h.budget.status()['recent'][0]['status']=='uncertain'
        assert h.store.llm_usage()[0]['http_attempted'] is False
    finally:release.set();await asyncio.gather(task,return_exceptions=True);await obj.close()

@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['direct','bridge'])
async def test_cancel_during_settlement_waits_for_accepted_transaction(harness,monkeypatch,kind):
    h=harness;settling=threading.Event();release=threading.Event();settle=h.budget.settle
    def blocked(*a):settling.set();assert release.wait(3);return settle(*a)
    monkeypatch.setattr(h.budget,'settle',blocked)
    obj,run=h.engine(kind);task=asyncio.create_task(run())
    try:
        await entered(settling);task.cancel();await asyncio.sleep(0);task.cancel();await asyncio.sleep(0)
        assert not task.done();release.set()
        with pytest.raises(asyncio.CancelledError):await task
        assert h.budget.status()['recent'][0]['status']=='settled' and len(h.store.llm_usage())==1
    finally:release.set();await asyncio.gather(task,return_exceptions=True);await obj.close()

@pytest.mark.asyncio
async def test_stream_error_preserves_status_and_still_accounts(harness):
    h=harness;obj,_=h.engine('bridge');closed=[]
    class Response:
        status_code=429
        async def aread(self):return b'{"error":{"message":"synthetic upstream error"}}'
        async def aclose(self):closed.append(1)
    class Client:
        def build_request(self,*a,**k):return None
        async def send(self,*a,**k):h.calls.append(1);return Response()
        async def aclose(self):pass
    obj.client=Client();token=obj.acquire()
    response=await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    assert response.status_code==429 and closed==[1]
    assert h.budget.status()['recent'][0]['status']=='uncertain' and len(h.store.llm_usage())==1
    await obj.close()

@pytest.mark.asyncio
@pytest.mark.parametrize('with_usage',[False,True])
async def test_real_asgi_stream_disconnect_drains_close_and_accounting(harness,with_usage):
    h=harness;obj,_=h.engine('bridge');closing=asyncio.Event();release=asyncio.Event();sent=asyncio.Event();closed=[]
    class Response:
        status_code=200
        async def aiter_lines(self):
            yield 'data: '+json.dumps({'choices':[{'index':0,'delta':{'content':'synthetic'}}]})
            if with_usage:yield 'data: '+json.dumps({'choices':[],'usage':USAGE})
            await asyncio.Event().wait()
        async def aclose(self):closing.set();await release.wait();closed.append(1)
    class Client:
        def build_request(self,*a,**k):return None
        async def send(self,*a,**k):h.calls.append(1);return Response()
        async def aclose(self):pass
    obj.client=Client();token=obj.acquire();response=await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    async def receive():await sent.wait();return {'type':'http.disconnect'}
    async def send(message):
        body=message.get('body',b'')
        if message['type']=='http.response.body' and (b'usage' in body if with_usage else b'synthetic' in body):sent.set()
    scope={'type':'http','asgi':{'version':'3.0','spec_version':'2.0'},'method':'POST','path':'/','headers':[]}
    serving=asyncio.create_task(response(scope,receive,send))
    try:
        await asyncio.wait_for(closing.wait(),2);assert not serving.done();release.set();await asyncio.wait_for(serving,2)
        assert closed==[1] and len(h.store.llm_usage())==1
        assert h.budget.status()['recent'][0]['status']==('settled' if with_usage else 'uncertain')
    finally:release.set();await asyncio.gather(serving,return_exceptions=True);await obj.close()

@pytest.mark.asyncio
async def test_unconsumed_stream_is_closed_and_conservatively_settled_on_bridge_shutdown(harness):
    h=harness;obj,_=h.engine('bridge');closed=[]
    class Response:
        status_code=200
        async def aiter_lines(self):yield 'data: [DONE]'
        async def aclose(self):closed.append(1)
    class Client:
        def build_request(self,*a,**k):return None
        async def send(self,*a,**k):h.calls.append(1);return Response()
        async def aclose(self):pass
    obj.client=Client();token=obj.acquire()
    await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    await obj.close()
    assert closed==[1] and len(h.store.llm_usage())==1
    assert h.budget.status()['recent'][0]['status']=='uncertain'

@pytest.mark.asyncio
async def test_stream_response_header_failure_still_closes_and_settles(harness):
    h=harness;obj,_=h.engine('bridge');closed=[]
    class Response:
        status_code=200
        async def aiter_lines(self):yield 'data: [DONE]'
        async def aclose(self):closed.append(1)
    class Client:
        def build_request(self,*a,**k):return None
        async def send(self,*a,**k):return Response()
        async def aclose(self):pass
    obj.client=Client();token=obj.acquire();response=await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    async def receive():await asyncio.Event().wait()
    async def send(message):raise OSError('synthetic client gone before headers')
    scope={'type':'http','asgi':{'version':'3.0','spec_version':'2.4'},'method':'POST','path':'/','headers':[]}
    with pytest.raises(Exception):await response(scope,receive,send)
    assert closed==[1] and not obj.stream_cleanups and len(h.store.llm_usage())==1
    assert h.budget.status()['recent'][0]['status']=='uncertain'
    await obj.close()

@pytest.mark.asyncio
async def test_cancelled_shutdown_drains_all_unconsumed_streams_once(harness,monkeypatch):
    h=harness;obj,_=h.engine('bridge');closing=threading.Event();release=threading.Event();closed=[];record=h.store.record_llm_usage
    class Response:
        status_code=200
        async def aiter_lines(self):yield 'data: [DONE]'
        async def aclose(self):closed.append('upstream')
    class Client:
        def build_request(self,*a,**k):return None
        async def send(self,*a,**k):return Response()
        async def aclose(self):closed.append('client')
    obj.client=Client();token=obj.acquire()
    await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    def blocked(row):closing.set();assert release.wait(3);record(row)
    monkeypatch.setattr(h.store,'record_llm_usage',blocked)
    task=asyncio.create_task(obj.close())
    try:
        await entered(closing);task.cancel();await asyncio.sleep(0);task.cancel();await asyncio.sleep(0)
        assert not task.done();release.set()
        with pytest.raises(asyncio.CancelledError):await task
        assert closed==['upstream','upstream','client'] and len(h.store.llm_usage())==2 and not obj.stream_cleanups
        assert all(r['status']=='uncertain' for r in h.budget.status()['recent'])
    finally:release.set();await asyncio.gather(task,return_exceptions=True)

@pytest.mark.asyncio
async def test_invalid_stream_options_never_reserve_or_send(harness):
    from fastapi import HTTPException
    h=harness;obj,_=h.engine('bridge');token=obj.acquire()
    with pytest.raises(HTTPException) as error:
        await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True,'stream_options':'invalid'})
    assert error.value.status_code==400 and h.budget.status()['recent']==[] and h.calls==[]
    await obj.close()

@pytest.mark.asyncio
async def test_record_write_failure_does_not_skip_settlement(harness,monkeypatch):
    h=harness
    def failed(record):raise OSError('synthetic local record error')
    monkeypatch.setattr(h.store,'record_llm_usage',failed)
    obj,run=h.engine('direct');await run()
    assert obj.usage_record_errors==1 and h.budget.status()['recent'][0]['status']=='settled'
    await obj.close()

@pytest.mark.asyncio
async def test_direct_lane_stays_owned_until_accepted_accounting_finishes(harness,monkeypatch):
    h=harness;writing=threading.Event();release=threading.Event();record=h.store.record_llm_usage;count=0
    def blocked(row):
        nonlocal count
        count+=1
        if count==1:writing.set();assert release.wait(3)
        record(row)
    monkeypatch.setattr(h.store,'record_llm_usage',blocked)
    obj,run=h.engine('direct');first=asyncio.create_task(run());second=None
    try:
        await entered(writing);first.cancel();await asyncio.sleep(0)
        second=asyncio.create_task(run());await asyncio.sleep(0)
        assert len(h.calls)==1 and not first.done() and not second.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):await first
        await second
        assert len(h.calls)==2 and len(h.store.llm_usage())==2
        assert all(r['status']=='settled' for r in h.budget.status()['recent'])
    finally:
        release.set();await asyncio.gather(first,*([second] if second else []),return_exceptions=True);await obj.close()

@pytest.mark.asyncio
async def test_stalled_stream_close_does_not_prevent_conservative_accounting(harness,monkeypatch):
    h=harness;obj,_=h.engine('bridge')
    monkeypatch.setattr(bridge_module,'STREAM_CLOSE_TIMEOUT',.001)
    class Response:
        status_code=200
        async def aiter_lines(self):yield 'data: [DONE]'
        async def aclose(self):await asyncio.Event().wait()
    class Client:
        def build_request(self,*a,**k):return None
        async def send(self,*a,**k):return Response()
        async def aclose(self):pass
    obj.client=Client();token=obj.acquire()
    await obj.completions('Bearer '+token,{**PAYLOAD,'stream':True})
    await asyncio.wait_for(obj.close(),1)
    assert not obj.stream_cleanups and len(h.store.llm_usage())==1
    assert h.budget.status()['recent'][0]['status']=='uncertain'

@pytest.mark.asyncio
@pytest.mark.parametrize('kind',['direct','bridge'])
async def test_settlement_commit_failure_keeps_original_reservation_counted(harness,monkeypatch,kind):
    h=harness;original=h.budget._tx;transactions=0
    class FailingCommit:
        def __init__(self,db):self.db=db
        def execute(self,sql,*a):
            if sql=='COMMIT':raise sqlite3.OperationalError('synthetic settlement commit failure')
            return self.db.execute(sql,*a)
        def close(self):self.db.close()
    def transaction():
        nonlocal transactions
        transactions+=1;db=original()
        return FailingCommit(db) if transactions==2 else db
    monkeypatch.setattr(h.budget,'_tx',transaction)
    obj,run=h.engine(kind);await run()
    monkeypatch.setattr(h.budget,'_tx',original)
    state=h.budget.status()
    assert state['recent'][0]['status']=='reserved' and Decimal(state['reserved_open'])>0
    assert len(h.calls)==1 and len(h.store.llm_usage())==1
    await obj.close()
