"""Header/body timing with real HTTPX; all responses local and synthetic."""
import asyncio,json,copy
from types import SimpleNamespace
import httpx,pytest
from marketpilot.adapters import llm as module
from marketpilot.storage import Store

BODY={'usage':{'prompt_tokens':12,'completion_tokens':3,'total_tokens':15,'prompt_cache_hit_tokens':8,'prompt_cache_miss_tokens':4},'choices':[{'message':{'content':'fixture-response-only'}}]}
REAL_CLIENT=httpx.AsyncClient

class Budget:
    def __init__(self):self.reserves=[];self.settles=[]
    def reserve(self,*args):self.reserves.append(copy.deepcopy(args));return 'local-reservation-'+str(len(self.reserves))
    def settle(self,*args):self.settles.append(args)

class Stream(httpx.AsyncByteStream):
    def __init__(self,delay=.04,fail=False):self.delay=delay;self.fail=fail;self.closed=False;self.entered=asyncio.Event()
    async def __aiter__(self):
        self.entered.set();await asyncio.sleep(self.delay);yield b'\n\n'
        if self.fail:raise httpx.ReadError('synthetic read failure')
        yield json.dumps(BODY).encode()
    async def aclose(self):self.closed=True

@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'fixture-key-must-not-record','model':'deepseek-v4-pro','base':'https://model.invalid.test/v1'})
    store=Store(tmp_path);budget=Budget();clients=[];requests=[];streams=[]
    def install(header_delay=.015,body_delay=.04,fail=False):
        async def handler(request):
            requests.append(request);await asyncio.sleep(header_delay)
            stream=Stream(body_delay,fail);streams.append(stream)
            return httpx.Response(200,stream=stream)
        def factory(**kwargs):
            client=REAL_CLIENT(transport=httpx.MockTransport(handler),trust_env=False,**kwargs);clients.append(client);return client
        monkeypatch.setattr(module,'external_client',factory)
    return SimpleNamespace(store=store,budget=budget,clients=clients,requests=requests,streams=streams,install=install)

@pytest.mark.asyncio
async def test_headers_body_split_is_recorded_without_changing_wire_or_accounting(setup):
    s=setup;s.install();llm=module.LLM(s.store,s.budget)
    try:
        msg=await llm.complete([{'role':'user','content':'fixture-prompt-must-not-record'}],purpose='news_impact',timeout=3,max_tokens=512)
        t=msg['_timings'];row=s.store.llm_usage()[0]
        assert t['response_headers_ms']>=10 and t['response_body_ms']>=30
        assert abs(t['response_headers_ms']+t['response_body_ms']-t['model_http_ms'])<.01
        assert row['timings']['response_headers_ms']==t['response_headers_ms'] and row['timings']['response_body_ms']==t['response_body_ms']
        assert msg['content']==BODY['choices'][0]['message']['content'] and row['usage']==BODY['usage']
        assert len(s.budget.reserves)==len(s.budget.settles)==len(s.requests)==1
        req=s.requests[0];payload=json.loads(req.content)
        assert payload=={'model':'deepseek-flash','messages':[{'role':'user','content':'fixture-prompt-must-not-record'}],'max_tokens':512,'temperature':.1,'thinking':{'type':'disabled'},'response_format':{'type':'json_object'}}
        assert set(req.headers)=={'host','accept','accept-encoding','connection','user-agent','authorization','content-length','content-type'}
        assert all(v==3 for v in req.extensions['timeout'].values())
        text=json.dumps(row);assert all(value not in text for value in ('fixture-key-must-not-record','fixture-prompt-must-not-record','fixture-response-only','http_start',module.MODEL_TIMING_KEY,'extensions'))
        assert s.streams[0].closed
    finally:await llm.close()

@pytest.mark.asyncio
async def test_concurrent_requests_do_not_share_timing_context(setup):
    s=setup;s.install();llm=module.LLM(s.store,s.budget)
    try:
        a,b=await asyncio.gather(llm.complete([],purpose='news_impact'),llm.complete([],purpose='news_deep'))
        assert len(s.clients)==1 and len(s.requests)==2
        assert a['_timings'] is not b['_timings']
        for item in (a,b):assert abs(item['_timings']['response_headers_ms']+item['_timings']['response_body_ms']-item['_timings']['model_http_ms'])<.01
        original=b['_timings']['response_headers_ms'];a['_timings']['response_headers_ms']=123456
        assert b['_timings']['response_headers_ms']==original and len(s.store.llm_usage())==2
    finally:await llm.close()

@pytest.mark.asyncio
async def test_missing_hook_support_keeps_breakdown_unknown(setup,monkeypatch):
    s=setup
    class Client:
        async def post(self,*args,**kwargs):return SimpleNamespace(raise_for_status=lambda:None,json=lambda:copy.deepcopy(BODY))
        async def aclose(self):pass
    monkeypatch.setattr(module,'external_client',lambda **kwargs:Client())
    llm=module.LLM(s.store,s.budget)
    try:
        result=await llm.complete([],purpose='news_impact')
        assert 'response_headers_ms' not in result['_timings'] and 'response_body_ms' not in s.store.llm_usage()[0]['timings']
    finally:await llm.close()

@pytest.mark.asyncio
async def test_body_failure_keeps_known_partial_timings_and_settles_once(setup):
    s=setup;s.install(fail=True);llm=module.LLM(s.store,s.budget)
    try:
        with pytest.raises(httpx.ReadError):await llm.complete([],purpose='news_impact')
        row=s.store.llm_usage()[0];assert row['status']=='failed' and row['usage'] is None
        assert row['timings']['response_headers_ms']>=0 and row['timings']['response_body_ms']>=0
        assert len(s.budget.settles)==1 and s.streams[0].closed
    finally:await llm.close()

@pytest.mark.asyncio
async def test_cancel_after_headers_closes_body_and_records_partial_wait(setup):
    s=setup;s.install(body_delay=30);llm=module.LLM(s.store,s.budget)
    task=asyncio.create_task(llm.complete([],purpose='news_impact'))
    try:
        while not s.streams:await asyncio.sleep(0)
        await asyncio.wait_for(s.streams[0].entered.wait(),1);task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
        row=s.store.llm_usage()[0];assert row['status']=='cancelled' and row['timings']['response_headers_ms']>=0 and row['timings']['response_body_ms']>=0
        assert len(s.budget.settles)==1 and s.streams[0].closed and llm.fast_slots._value==1
    finally:
        if not task.done():task.cancel();await asyncio.gather(task,return_exceptions=True)
        await llm.close()

@pytest.mark.asyncio
async def test_client_or_connection_failure_does_not_invent_headers(setup,monkeypatch):
    s=setup
    def broken(**kwargs):raise RuntimeError('synthetic client failure')
    monkeypatch.setattr(module,'external_client',broken);llm=module.LLM(s.store,s.budget)
    try:
        with pytest.raises(RuntimeError):await llm.complete([],purpose='news_impact')
        t=s.store.llm_usage()[0]['timings'];assert 'response_headers_ms' not in t and 'response_body_ms' not in t
    finally:await llm.close()

@pytest.mark.asyncio
async def test_connection_failure_before_headers_leaves_breakdown_absent(setup,monkeypatch):
    s=setup
    async def handler(request):raise httpx.ConnectError('synthetic connection failure')
    monkeypatch.setattr(module,'external_client',lambda **kwargs:REAL_CLIENT(transport=httpx.MockTransport(handler),trust_env=False,**kwargs))
    llm=module.LLM(s.store,s.budget)
    try:
        with pytest.raises(httpx.ConnectError):await llm.complete([],purpose='news_impact')
        row=s.store.llm_usage()[0];assert row['http_attempted'] and row['status']=='failed'
        assert 'response_headers_ms' not in row['timings'] and 'response_body_ms' not in row['timings']
        assert len(s.budget.reserves)==len(s.budget.settles)==1
    finally:await llm.close()

@pytest.mark.asyncio
async def test_response_hook_without_valid_private_trace_is_observational():
    for response in [None,SimpleNamespace(),SimpleNamespace(request=SimpleNamespace(extensions={})),SimpleNamespace(request=SimpleNamespace(extensions={module.MODEL_TIMING_KEY:{'http_start':True}})),SimpleNamespace(request=SimpleNamespace(extensions={module.MODEL_TIMING_KEY:{'http_start':float('nan')}}))]:
        await module._record_response_headers(response)
