"""One-shot QA honours its parsed POST body's connection lifetime."""
import asyncio,json
from types import SimpleNamespace
import httpx,pytest
from marketpilot import app as module


def asgi_call(body):
    queue=asyncio.Queue();sent=[];raw=json.dumps(body).encode()
    queue.put_nowait({'type':'http.request','body':raw,'more_body':False})
    scope={'type':'http','asgi':{'version':'3.0'},'http_version':'1.1','method':'POST','scheme':'http','path':'/api/ask','raw_path':b'/api/ask','query_string':b'','root_path':'','headers':[(b'host',b'127.0.0.1:8787'),(b'content-type',b'application/json'),(b'content-length',str(len(raw)).encode())],'client':('127.0.0.1',12345),'server':('127.0.0.1',8787)}
    async def receive():return await queue.get()
    async def send(message):sent.append(message)
    return asyncio.create_task(module.app(scope,receive,send)),queue,sent


@pytest.mark.asyncio
async def test_real_asgi_disconnect_stops_qa_and_releases_global_lock(monkeypatch):
    entered=asyncio.Event();closed=asyncio.Event();release=asyncio.Event();next_calls=[]
    async def qa(*args):
        entered.set()
        try:
            await release.wait();next_calls.append('later-model-round')
            return {'status':'ok','data':{}}
        finally:await asyncio.sleep(.01);closed.set()
    monkeypatch.setattr(module,'service',SimpleNamespace(qa=qa));monkeypatch.setattr(module,'qa_lock',asyncio.Lock())
    task,queue,sent=asgi_call({'question':'Synthetic request','ticker':'AAPL'})
    try:
        await asyncio.wait_for(entered.wait(),1);assert module.qa_lock.locked()
        await queue.put({'type':'http.disconnect'})
        await asyncio.wait_for(closed.wait(),.2)
        await asyncio.wait_for(task,1)
        assert not module.qa_lock.locked() and next_calls==[]
    finally:
        release.set()
        if not task.done():await asyncio.wait_for(task,1)


@pytest.mark.asyncio
async def test_body_parsed_post_starts_without_an_extra_request_packet(monkeypatch):
    calls=[]
    async def qa(question,ticker):calls.append((question,ticker));return {'status':'ok','data':{'answer':'local fake'}}
    monkeypatch.setattr(module,'service',SimpleNamespace(qa=qa));monkeypatch.setattr(module,'qa_lock',asyncio.Lock())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://127.0.0.1') as client:
        r=await asyncio.wait_for(client.post('/api/ask',json={'question':'Synthetic request','ticker':'AAPL'}),1)
        assert r.status_code==200 and calls==[('Synthetic request','AAPL')]


@pytest.mark.asyncio
async def test_busy_and_timeout_responses_stay_429_and_504(monkeypatch):
    lock=asyncio.Lock();await lock.acquire();monkeypatch.setattr(module,'qa_lock',lock)
    async def qa(*args):raise asyncio.TimeoutError
    monkeypatch.setattr(module,'service',SimpleNamespace(qa=qa))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://127.0.0.1') as client:
        assert (await client.post('/api/ask',json={'question':'Synthetic'})).status_code==429
        lock.release();r=await client.post('/api/ask',json={'question':'Synthetic'});assert r.status_code==504 and not lock.locked()
