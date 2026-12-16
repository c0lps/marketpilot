"""Public PDF link preview is explicit, bounded, read-only and disconnect-aware."""
import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from marketpilot import app as app_module
from marketpilot import news_intelligence as ni_module
from marketpilot import pdf_documents
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store

RAW=(Path(__file__).parent/'fixtures/pdf-text-layer.pdf').read_bytes()
URL='https://ir.tesla.com/press/q3-update.pdf'
TITLE='Synthetic public financial PDF'

@pytest.fixture
def environment(tmp_path,monkeypatch):
    calls=[]
    def handler(request):
        calls.append(str(request.url));return httpx.Response(200,content=RAW,headers={'content-type':'application/pdf'})
    http=SimpleNamespace(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),semaphore=asyncio.Semaphore(6),cooldowns={})
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),http=http))
    class Forbidden:
        def __getattr__(self,name):raise AssertionError('PDF URL preview must not access stores, budgets, jobs or models')
    ni.store=ni.service.store=ni.service.llm=ni.service.budget=Forbidden()
    monkeypatch.setattr(app_module,'service',SimpleNamespace(news_intelligence=ni))
    return ni,http,calls

@pytest.mark.asyncio
async def test_real_route_reads_only_without_store_budget_or_model(environment):
    ni,http,calls=environment
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://127.0.0.1') as client:
            response=await client.get('/api/intelligence/TSLA/pdf-preview',params={'url':URL,'title':TITLE})
            assert response.status_code==200
            result=response.json()
            assert result['ticker']=='TSLA' and result['url']==URL and result['title']==TITLE
            assert result['read_only'] and result['llm_calls'] is False and result['task_started'] is False
            assert result['storage_written'] is False and result['status']=='available'
            doc=result['document'];assert doc['origin']=='fetched_pdf' and '[PDF p.1]' in doc['text']
            assert doc['pdf_page_count']==doc['pdf_pages_examined']==2 and doc['pdf_text_pages']==[1,2]
            assert doc['pdf_truncated'] is False and len(doc['text'])<=16000
            assert '125.50' in doc['text'] and '22.75' in doc['text']
            assert 'raw_pdf' not in doc and 'bytes' not in doc
            assert ni.quick_jobs=={} and ni.quick_active is None and len(calls)==1
            again=await client.get('/api/intelligence/TSLA/pdf-preview',params={'url':URL,'title':TITLE})
            assert again.status_code==200 and len(calls)==2,'explicit URL reads do not create document cache entries'
    finally:await http.client.aclose()

@pytest.mark.asyncio
@pytest.mark.parametrize('url',[
 'https://127.0.0.1/test.pdf','https://example.com/report.pdf',
 'http://ir.tesla.com/test.pdf','https://ir.tesla.com/test.pdf?token=do-not-print',
 'https://user:password@ir.tesla.com/test.pdf','https://ir.tesla.com:444/test.pdf',
])
async def test_unsafe_links_rejected_before_any_fetch(environment,url):
    ni,http,calls=environment
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://127.0.0.1') as client:
            response=await client.get('/api/intelligence/AAPL/pdf-preview',params={'url':url})
            assert response.status_code==422 and not calls
            assert 'do-not-print' not in response.text and 'password@' not in response.text
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_query_bounds_and_title_normalization(environment):
    ni,http,calls=environment
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://127.0.0.1') as client:
            for params in ({},{'url':URL,'title':''},{'url':'x'*2001},{'url':URL,'title':'x'*1001}):
                assert (await client.get('/api/intelligence/AAPL/pdf-preview',params=params)).status_code==422
            assert (await client.get('/api/intelligence/1BAD/pdf-preview',params={'url':URL})).status_code==422
            assert calls==[]
            result=(await client.get('/api/intelligence/AAPL/pdf-preview',params={'url':URL,'title':'  Synthetic   PDF\t text '})).json()
            assert result['title']==result['document']['title']=='Synthetic PDF text'
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_non_pdf_response_does_not_start_html_parser(environment,monkeypatch):
    ni,http,calls=environment
    async def get(url,**kwargs):return httpx.Response(200,content=b'<html>not a PDF</html>',headers={'content-type':'text/html'},request=httpx.Request('GET',url))
    ni.service.http=SimpleNamespace(get=get)
    def forbidden(*args):raise AssertionError('PDF-only route must not parse HTML')
    monkeypatch.setattr(ni_module,'extract_public_html',forbidden)
    try:
        r=await ni.preview_public_pdf('TSLA',URL,TITLE)
        assert r['status']=='unavailable' and r['code']=='unsupported_pdf' and r['storage_written'] is False
        assert 'document' not in r and ni.fetch_slots._value==2
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_invalid_worker_metadata_never_returned_as_readable(environment,monkeypatch):
    ni,http,calls=environment
    async def malformed(*args,**kwargs):return {'text':'bad document','pdf_page_count':False,'internal':'must-not-print'}
    monkeypatch.setattr(ni,'_fetch_document',malformed)
    try:
        r=await ni.preview_public_pdf('TSLA',URL,TITLE)
        assert r['status']=='unavailable' and r['code']=='pdf_output_invalid'
        assert 'internal' not in str(r) and 'document' not in r
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_disconnect_reaps_real_pdf_process_before_releasing_slot(environment,tmp_path,monkeypatch):
    ni,http,calls=environment
    sleeper=tmp_path/'sleeping_parser.py';sleeper.write_text('import time\ntime.sleep(30)\n')
    monkeypatch.setattr(pdf_documents,'_WORKER_PATH',str(sleeper))
    original=asyncio.create_subprocess_exec;children=[];spawned=asyncio.Event()
    async def capture(*args,**kwargs):
        proc=await original(*args,**kwargs);children.append(proc);spawned.set();return proc
    monkeypatch.setattr(asyncio,'create_subprocess_exec',capture)
    class Request:
        def __init__(self):self.queue=asyncio.Queue()
        async def receive(self):return await self.queue.get()
    request=Request();await request.queue.put({'type':'http.request'})
    other=asyncio.create_task(asyncio.sleep(.05))
    pending=asyncio.create_task(app_module.intelligence_pdf_preview(request,'TSLA',URL,TITLE))
    try:
        await asyncio.wait_for(spawned.wait(),2);assert ni.fetch_slots._value==1
        await request.queue.put({'type':'http.disconnect'})
        response=await asyncio.wait_for(pending,2)
        assert response.status_code==499 and all(p.returncode is not None for p in children)
        assert ni.fetch_slots._value==2 and ni.quick_jobs=={}
        await other;assert not other.cancelled()
    finally:
        if not pending.done():pending.cancel();await asyncio.gather(pending,return_exceptions=True)
        for proc in children:
            if proc.returncode is None:proc.kill();await proc.wait()
        await http.client.aclose()
