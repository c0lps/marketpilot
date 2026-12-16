"""Latency-path contracts without provider traffic or production budgets."""
import asyncio,json
from types import SimpleNamespace
import pytest
from marketpilot.adapters import llm as module
from marketpilot.news_intelligence import NewsIntelligence,QUICK_PROMPT
from marketpilot.storage import Store

@pytest.mark.asyncio
async def test_real_routing_pool_reuse_timing_and_close(monkeypatch):
    created=[];sent=[]
    class Client:
        closed=False
        async def post(self,url,**kwargs):
            sent.append(kwargs)
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'usage':{'prompt_tokens':2,'completion_tokens':1,'total_tokens':3},'choices':[{'message':{'content':'{}'}}]})
        async def aclose(self):self.closed=True
    def factory(**kwargs):client=Client();created.append(client);return client
    monkeypatch.setattr(module,'external_client',factory)
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'fixture-only','model':'deepseek-v4-pro','base':'https://api.deepseek.com/v1'})
    llm=module.LLM()
    assert not created
    a=await llm.complete([],purpose='news_impact',timeout=3)
    await llm.complete([],purpose='news_deep',timeout=9)
    assert len(created)==1
    assert [r['json']['model'] for r in sent]==['deepseek-flash','deepseek-v4-pro']
    assert [r['timeout'] for r in sent]==[3,9]
    assert all(a['_timings'][k]>=0 for k in ['queue_ms','model_http_ms','total_ms'])
    await llm.close();assert created[0].closed

@pytest.mark.asyncio
async def test_quick_compacts_without_quote_and_cache_respects_source_metadata(tmp_path):
    captured=[]
    event={'event_id':'original-source-id','content_hash':'same-content','title':'Tesla deliveries','excerpt':'a'*900,'published_at':'2026-10-09','verification':'媒体线索','source_primary':False,'matched_scope':'company','url':'https://example.com/source','first_seen_at':'2026-10-10','source_id':'fixture-feed','time_precision':'date'}
    async def events(symbol,**kwargs):return [dict(event)]
    async def quote(symbol):raise AssertionError('Unnecessary quote request')
    async def complete(messages,**kwargs):
        captured.append((messages,kwargs))
        body=json.loads(messages[1]['content'])
        source=body['events'][0]['event_id']
        return {'content':json.dumps({'summary':'fixture','stock_impacts':[],'facts':[{'claim':'报道','evidence_ids':[source],'pathway':'待核','horizon':'未知','confirmation':'原文'}],'scenarios':[],'limitations':['fixture']}),'_timings':{'queue_ms':0,'model_http_ms':1}}
    service=SimpleNamespace(store=Store(tmp_path),quote=quote,llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash'))
    ni=NewsIntelligence(service);ni.events=events
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    saved=service.store.snapshot(job['id'])
    assert saved['status']=='completed' and saved['model']=='deepseek-flash'
    body=json.loads(captured[0][0][1]['content'])
    assert 'quote' not in body and 'url' not in body['events'][0]
    assert len(body['events'][0]['excerpt'])==600
    assert saved['evidence']['events'][0]['excerpt']==event['excerpt']
    assert saved['result']['facts'][0]['evidence_ids']==['original-source-id']
    assert saved['timings']['model_http_ms']==1
    ni.quick_active='another-running-task'
    assert (await ni.quick('TSLA',[]))['cache_hit'] and len(captured)==1
    ni.quick_active=None;event['verification']='原始公告'
    again=await ni.quick('TSLA',[]);await ni.workers[again['id']]
    assert again['id']!=job['id'] and len(captured)==2
    await ni.close()

@pytest.mark.asyncio
async def test_unknown_reference_still_rejected(tmp_path):
    async def events(symbol,**kwargs):return [{'event_id':'allowed','content_hash':'x','title':'Tesla','published_at':None,'url':'https://example.com/source','source_id':'fixture-feed','time_precision':'unknown','source_primary':False,'verification':'媒体线索','matched_scope':'company'}]
    async def complete(*a,**k):return {'content':json.dumps({'summary':'fixture','facts':[{'claim':'x','evidence_ids':['invented'],'pathway':'x','horizon':'x','confirmation':'x'}],'scenarios':[],'limitations':[]})}
    service=SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda p:'deepseek-flash'))
    ni=NewsIntelligence(service);ni.events=events
    job=await ni.quick('TSLA',[]);await ni.workers[job['id']]
    assert service.store.snapshot(job['id'])['status']=='failed'
    await ni.close()

@pytest.mark.asyncio
async def test_status_poll_excludes_evidence_and_full_report(tmp_path,monkeypatch):
    import httpx
    from marketpilot import app as app_module
    store=Store(tmp_path)
    store.save('quick-fixture','news_impact','TSLA',{'id':'quick-fixture','ticker':'TSLA','status':'running','model':'deepseek-flash','event_ids':['allowed'],'evidence':{'text':'x'*10000},'result':{'large_report':'y'*10000}})
    monkeypatch.setattr(app_module,'service',SimpleNamespace(store=store))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://testserver',trust_env=False) as client:
        response=await client.get('/api/intelligence-job/quick-fixture')
        assert response.status_code==200 and len(response.content)<500
        assert 'evidence' not in response.json() and 'result' not in response.json()
        assert (await client.get('/api/intelligence-job/missing')).status_code==404

@pytest.mark.asyncio
async def test_two_slow_jobs_do_not_block_quick_lane(monkeypatch):
    entered=asyncio.Event();release=asyncio.Event();active=0;maximum=0
    class Client:
        async def post(self,url,**kwargs):
            nonlocal active,maximum
            active+=1;maximum=max(maximum,active)
            try:
                if kwargs['json']['model']=='deepseek-v4-pro':entered.set();await release.wait()
                return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'choices':[{'message':{'content':'{}'}}]})
            finally:active-=1
        async def aclose(self):pass
    monkeypatch.setattr(module,'external_client',lambda **k:Client())
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'fixture','model':'deepseek-v4-pro','base':'https://api.deepseek.com/v1'})
    llm=module.LLM()
    slow=[asyncio.create_task(llm.complete([],purpose='news_deep')) for _ in range(2)]
    try:
        await entered.wait()
        quick=await asyncio.wait_for(llm.complete([],purpose='news_impact'),1)
        assert quick['content']=='{}' and not slow[0].done() and not slow[1].done()
        assert maximum<=2
    finally:
        release.set();await asyncio.gather(*slow);await llm.close()
