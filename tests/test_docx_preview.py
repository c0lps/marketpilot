"""Independent API/read-only/evidence acceptance for DOCX report excerpts."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from marketpilot import app as app_module
from marketpilot import docx_documents
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store
from test_docx_documents import _docx, _financial_blocks

URL='https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/2025_AnnualReport.docx'
MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
RAW=_docx(_financial_blocks())

@pytest.fixture
def env(tmp_path,monkeypatch):
    calls=[]
    def handler(request):calls.append(str(request.url));return httpx.Response(200,content=RAW,headers={'content-type':MIME})
    http=SimpleNamespace(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),semaphore=asyncio.Semaphore(6),cooldowns={})
    store=Store(tmp_path);ni=NewsIntelligence(SimpleNamespace(store=store,http=http))
    class Forbidden:
        def __getattr__(self,name):raise AssertionError('No model or budget for document import')
    ni.service.budget=ni.service.llm=Forbidden()
    monkeypatch.setattr(app_module,'service',SimpleNamespace(news_intelligence=ni))
    return ni,http,calls,store

@pytest.mark.asyncio
async def test_docx_route_financial_and_start_are_read_only(env):
    ni,http,calls,store=env
    class NoStore:
        def __getattr__(self,name):raise AssertionError('No stores during DOCX preview')
    ni.store=ni.service.store=NoStore()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://127.0.0.1') as client:
            params={'url':URL,'title':'  Synthetic   Microsoft financial report '}
            r=await client.get('/api/intelligence/MSFT/docx-preview',params=params)
            assert r.status_code==200;r=r.json()
            assert r['ticker']=='MSFT' and r['title']=='Synthetic Microsoft financial report' and r['status']=='available'
            assert r['read_only'] and r['llm_calls'] is False and r['task_started'] is False and r['storage_written'] is False
            d=r['document'];assert d['origin']=='fetched_docx' and d['docx_selection_mode']=='financial_sections'
            assert d['docx_truncated'] is True and 100<=len(d['text'])<=16000
            assert all(x in d['text'] for x in ('INCOME','BALANCE','CASH FLOWS','In millions','2025'))
            assert 'pdf_page_count' not in d and 'raw_zip' not in d
            params['focus']='start';start=(await client.get('/api/intelligence/MSFT/docx-preview',params=params)).json()
            assert start['document']['docx_selection_mode']=='document_start'
            assert start['document']['text'].startswith('[DOCX b1]') and len(start['document']['text'])<=16000
            assert ni.quick_jobs=={} and len(calls)==2
    finally:await http.client.aclose()

@pytest.mark.asyncio
@pytest.mark.parametrize('bad',[
 {'url':URL.replace('/microsoftcorp/','/other-tenant/')},
 {'url':'https://127.0.0.1/private.docx'},
 {'url':URL+'?token=do-not-echo'},
 {'url':URL,'focus':'arbitrary'},
 {'url':URL,'title':''},
])
async def test_docx_validation_happens_before_network(env,bad):
    ni,http,calls,store=env
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://127.0.0.1') as client:
            response=await client.get('/api/intelligence/MSFT/docx-preview',params=bad)
            assert response.status_code==422 and calls==[] and 'do-not-echo' not in response.text
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_pdf_endpoint_remains_pdf_only_for_same_docx_link(env):
    ni,http,calls,store=env
    try:
        result=await ni.preview_public_pdf('MSFT',URL,'Synthetic report')
        assert result['status']=='unavailable' and result['code']=='unsupported_mime'
        assert 'document' not in result and result['storage_written'] is False
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_reviewed_docx_save_is_separate_and_deep_excerpt_keeps_units_year(env):
    ni,http,calls,store=env
    try:
        result=await ni.preview_public_docx('MSFT',URL,'Synthetic financial report')
        assert store.news_intelligence_rows()==[] and len(calls)==1
        saved=await ni.add_material('MSFT','Synthetic financial report',URL,result['document']['text'])
        events=await ni.events('MSFT');assert events[0]['verification']=='用户摘录 · 待核实' and events[0]['published_at'] is None
        bundle=await ni.research_evidence('MSFT',[saved['event_id']]);doc=bundle['documents'][0]
        assert len(doc['passages'])<=1200 and all(v in doc['passages'] for v in ('DOCX b','In millions','2025','Revenue'))
        assert len(calls)==1 and ni.quick_jobs=={} and doc['origin']=='user_excerpt'
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_docx_disconnect_reaps_actual_process_before_freeing_slot(env,tmp_path,monkeypatch):
    ni,http,calls,store=env
    path=tmp_path/'slow_docx_worker.py';path.write_text('import time\ntime.sleep(30)\n')
    monkeypatch.setattr(docx_documents,'_WORKER_PATH',str(path))
    original=asyncio.create_subprocess_exec;children=[];spawned=asyncio.Event()
    async def capture(*args,**kwargs):
        proc=await original(*args,**kwargs);children.append(proc);spawned.set();return proc
    monkeypatch.setattr(asyncio,'create_subprocess_exec',capture)
    class Request:
        def __init__(self):self.queue=asyncio.Queue()
        async def receive(self):return await self.queue.get()
    request=Request();await request.queue.put({'type':'http.request'})
    pending=asyncio.create_task(app_module.intelligence_docx_preview(request,'MSFT',URL,'Synthetic financial report','financial'))
    try:
        await asyncio.wait_for(spawned.wait(),2);assert ni.fetch_slots._value==1
        await request.queue.put({'type':'http.disconnect'})
        response=await asyncio.wait_for(pending,2)
        assert response.status_code==499 and all(p.returncode is not None for p in children) and ni.fetch_slots._value==2
    finally:
        if not pending.done():pending.cancel();await asyncio.gather(pending,return_exceptions=True)
        for child in children:
            if child.returncode is None:child.kill();await child.wait()
        await http.client.aclose()
