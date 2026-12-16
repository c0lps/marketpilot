"""Parallel evidence ownership and unchanged source/model contracts."""
import asyncio,copy,gc,json,math
from types import SimpleNamespace
import pytest
from marketpilot.financial_research import prepare_research_evidence
from marketpilot.workspace import Workspace
from marketpilot.storage import Store
from marketpilot.models import envelope,now
from marketpilot.instruments import profile
from test_financial_research import source


@pytest.mark.asyncio
async def test_all_four_sources_start_together_and_ids_are_not_rebuilt():
    entered=[asyncio.Event() for _ in range(4)];release=asyncio.Event();ids=['selected-b','selected-a'];seen=[]
    q={'q':1};h={'h':2};n={'events':[{'event_id':x} for x in ids]}
    async def read(i,value):entered[i].set();await release.wait();return value
    async def news(symbol,wanted):seen.append(wanted);return await read(3,n)
    s=SimpleNamespace(quote=lambda symbol:read(0,q),history=lambda symbol:read(1,h),financials=lambda symbol:read(2,source()),news_intelligence=SimpleNamespace(research_evidence=news))
    task=asyncio.create_task(prepare_research_evidence(s,'AAPL',True,True,ids))
    try:
        await asyncio.wait_for(asyncio.gather(*(e.wait() for e in entered)),1)
        assert not task.done();release.set();a,b,f,c=await task
        assert a is q and b is h and c is n and seen[0] is ids and f['status']=='ok'
    finally:
        release.set()
        if not task.done():task.cancel()
        await asyncio.gather(task,return_exceptions=True)


@pytest.mark.asyncio
async def test_no_news_does_not_touch_news_property_or_financial_reader():
    class Service:
        @property
        def news_intelligence(self):raise AssertionError('Unrequested source')
        @property
        def financials(self):raise AssertionError('Unrequested source')
        async def quote(self,symbol):return {'quote':1}
        async def history(self,symbol):return {'history':2}
    assert await prepare_research_evidence(Service(),'AAPL')==({'quote':1},{'history':2},None,None)


@pytest.mark.asyncio
@pytest.mark.parametrize('failing',[0,1,3])
async def test_read_failure_drains_other_sources_and_preserves_error_type(failing):
    entered=[asyncio.Event() for _ in range(4)];fail=asyncio.Event();closed=[]
    async def read(i,value):
        entered[i].set()
        try:
            if i==failing:await fail.wait();raise ValueError('source fixture')
            await asyncio.sleep(30)
            return value
        finally:await asyncio.sleep(.005);closed.append(i)
    s=SimpleNamespace(quote=lambda symbol:read(0,{}),history=lambda symbol:read(1,{}),financials=lambda symbol:read(2,source()),news_intelligence=SimpleNamespace(research_evidence=lambda symbol,ids:read(3,{})))
    task=asyncio.create_task(prepare_research_evidence(s,'AAPL',True,True))
    await asyncio.wait_for(asyncio.gather(*(e.wait() for e in entered)),1);fail.set()
    with pytest.raises(ValueError,match='source fixture'):await asyncio.wait_for(task,1)
    assert sorted(closed)==[0,1,2,3]


@pytest.mark.asyncio
async def test_repeated_cancel_finishes_async_cleanup_without_unobserved_futures():
    entered=[asyncio.Event() for _ in range(4)];cleanup=asyncio.Event();closed=[];errors=[]
    loop=asyncio.get_running_loop();previous=loop.get_exception_handler();loop.set_exception_handler(lambda loop,context:errors.append(context))
    async def read(i,value):
        entered[i].set()
        try:await asyncio.sleep(30);return value
        finally:cleanup.set();await asyncio.sleep(.02);closed.append(i)
    s=SimpleNamespace(quote=lambda symbol:read(0,{}),history=lambda symbol:read(1,{}),financials=lambda symbol:read(2,source()),news_intelligence=SimpleNamespace(research_evidence=lambda symbol,ids:read(3,{})))
    try:
        task=asyncio.create_task(prepare_research_evidence(s,'AAPL',True,True));await asyncio.wait_for(asyncio.gather(*(e.wait() for e in entered)),1)
        task.cancel();await asyncio.wait_for(cleanup.wait(),1);task.cancel()
        with pytest.raises(asyncio.CancelledError):await asyncio.wait_for(task,1)
        assert sorted(closed)==[0,1,2,3]
        del task;gc.collect();await asyncio.sleep(0);assert errors==[]
    finally:loop.set_exception_handler(previous)


@pytest.mark.asyncio
async def test_synchronous_news_factory_failure_has_no_unobserved_task():
    loop=asyncio.get_running_loop();errors=[];previous=loop.get_exception_handler();loop.set_exception_handler(lambda loop,context:errors.append(context))
    async def market(symbol):await asyncio.sleep(30)
    def fail(symbol,ids):raise LookupError('sync fixture')
    s=SimpleNamespace(quote=market,history=market,news_intelligence=SimpleNamespace(research_evidence=fail))
    try:
        with pytest.raises(LookupError):await prepare_research_evidence(s,'AAPL',False,True)
        gc.collect();await asyncio.sleep(0);assert errors==[]
    finally:loop.set_exception_handler(previous)


@pytest.mark.asyncio
@pytest.mark.parametrize('kind,financial,news_request,expected_news,expected_financial',[
    ('dexter',True,None,True,True),('dexter',False,None,True,False),
    ('vibe',False,None,False,False),('vibe',False,{'event_ids':['b','a']},True,False),
    ('backtest',True,{'event_ids':['b']},False,False),
])
async def test_workspace_gates_sources_keeps_order_and_excludes_timing_from_model(tmp_path,kind,financial,news_request,expected_news,expected_financial):
    calls=[];captured=[]
    async def quote(symbol):calls.append('quote');return envelope({'price':100},'fixture','unknown')
    async def history(symbol):calls.append('history');return envelope({'bars':[],'indicators':{'latest':{}}},'fixture','unknown')
    async def financials(symbol):calls.append('financial');return source()
    class NI:
        async def research_evidence(self,symbol,ids):
            calls.append('news');assert ids is ((news_request or {}).get('event_ids'))
            return {'events':[],'documents':[],'missing':[]}
        async def evidence_deep(self,symbol,question,evidence):captured.extend(copy.deepcopy(evidence));return envelope({'answer':'local fake'},'fixture','unknown')
    class Vibe:
        async def research(self,symbol,question,context):captured.extend(json.loads(context));return envelope({'answer':'local fake'},'fixture','unknown')
        async def run(self,symbol,strategy):calls.append('backtest');return envelope({},'fixture','unknown')
    s=SimpleNamespace(store=Store(tmp_path),budget=object(),llm=object(),quote=quote,history=history,financials=financials,news_intelligence=NI(),vibe=Vibe())
    ws=Workspace(s);job={'id':'parallel-workspace-fixture','kind':kind,'engine':'dexter' if kind=='dexter' else 'vibe','ticker':'AAPL','instrument':profile('AAPL'),'research_profile':'financial' if financial else 'general','news_request':news_request,'question':'核对AAPL证据','strategy':'trend','context_request':None,'status':'queued','created_at':now(),'evidence':[]}
    await ws.execute(job);assert job['status']=='completed'
    assert ('news' in calls) is expected_news and ('financial' in calls) is expected_financial
    if kind=='backtest':assert calls==['backtest'] and 'timings' not in job
    else:
        expected=(['news_intelligence_evidence'] if expected_news else [])+['get_quote','get_price_history']+(['financial_reference'] if expected_financial else [])+['instrument_identity']
        assert [e['tool'] for e in captured]==expected
        assert math.isfinite(job['timings']['core_evidence_prepare_ms']) and job['timings']['core_evidence_prepare_ms']>=0
        assert 'core_evidence_prepare_ms' not in json.dumps(captured)


@pytest.mark.asyncio
async def test_workspace_cancel_records_timing_after_all_core_readers_close(tmp_path):
    entered=[asyncio.Event() for _ in range(3)];cleanup=asyncio.Event();closed=[];model=[]
    async def read(i):
        entered[i].set()
        try:await asyncio.sleep(30)
        finally:cleanup.set();await asyncio.sleep(.02);closed.append(i)
    class NI:
        async def research_evidence(self,*args):return await read(2)
        async def evidence_deep(self,*args):model.append(1);raise AssertionError('No model before preparation')
    s=SimpleNamespace(store=Store(tmp_path),budget=object(),llm=object(),quote=lambda symbol:read(0),history=lambda symbol:read(1),news_intelligence=NI())
    ws=Workspace(s);job={'id':'cancelled-prep','kind':'dexter','engine':'dexter','ticker':'AAPL','instrument':profile('AAPL'),'research_profile':'general','question':'核对证据','context_request':None,'status':'queued','created_at':now(),'evidence':[]}
    task=asyncio.create_task(ws.execute(job));await asyncio.wait_for(asyncio.gather(*(e.wait() for e in entered)),1)
    task.cancel();await asyncio.wait_for(cleanup.wait(),1);task.cancel();await asyncio.wait_for(task,1)
    assert job['status']=='cancelled' and sorted(closed)==[0,1,2] and not model
    assert job['timings']['core_evidence_prepare_ms']>=0
