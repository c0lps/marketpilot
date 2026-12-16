"""Independent acceptance of PDF evidence through real NI, transport and Store."""
import asyncio
import copy
import hashlib
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from marketpilot import news_intelligence as module
from marketpilot.news_intelligence import NewsIntelligence, pdf_passages
from marketpilot.pdf_documents import PDF_MAX_BYTES
from marketpilot.public_documents import MAX_BYTES, DocumentError, fetch_public_document, fetch_public_html
from marketpilot.storage import Store

RAW=(Path(__file__).parent/'fixtures/pdf-text-layer.pdf').read_bytes()
URL='https://ir.tesla.com/press-release/test.pdf'

def service(tmp_path, handler):
    http=SimpleNamespace(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),semaphore=asyncio.Semaphore(6),cooldowns={})
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),http=http))
    return ni,http

def event(ni):
    return ni.normalize({'title':'Tesla synthetic financial statement','url':URL,'excerpt':'Revenue guidance and cash'}, {'id':'issuer','name':'Synthetic official source','scope':'TSLA','primary':True},False)

@pytest.mark.asyncio
async def test_real_pdf_preview_cache_and_research_keep_physical_pages_without_model(tmp_path):
    calls=[]
    def handler(request):
        calls.append(str(request.url));return httpx.Response(200,content=RAW,headers={'content-type':'application/pdf; charset=binary'})
    ni,http=service(tmp_path,handler);item=event(ni);ni.store.ingest_news([item])
    class Forbidden:
        def __getattr__(self,name):raise AssertionError('No models, budgets or jobs for material preview')
    ni.service.llm=ni.service.budget=Forbidden()
    try:
        first=(await ni.documents([item]))[0]
        assert first['origin']=='fetched_pdf' and first['pdf_page_count']==2
        assert first['pdf_pages_examined']==2 and first['pdf_text_pages']==[1,2]
        assert first['text_sha256']==hashlib.sha256(first['text'].encode()).hexdigest()
        assert '125.50' in first['text'] and '[PDF p.2]' in first['text']
        second=(await ni.documents([item]))[0]
        assert second['retrieved_at']==first['retrieved_at'] and len(calls)==1
        preview=await ni.evidence_preview('TSLA',[item['event_id']])
        doc=preview['checks'][0]['document']
        assert doc['origin']=='fetched_pdf' and doc['pdf_page_count']==2
        assert doc['pdf_pages_examined']==2 and doc['pdf_text_pages']==[1,2]
        assert doc['pdf_truncated'] is False and '[PDF p.' in doc['passages']
        assert len(doc['passages'])<=1200 and 'text' not in doc and 'raw_pdf' not in doc
        bundle=await ni.research_evidence('TSLA',[item['event_id']])
        assert '[PDF p.' in bundle['documents'][0]['passages']
        assert bundle['documents'][0]['pdf_page_count']==2
        assert len(calls)==1 and ni.quick_jobs=={} and ni.quick_active is None
        assert preview['read_only'] and not preview['llm_calls'] and not preview['task_started']
    finally:await http.client.aclose()

@pytest.mark.asyncio
@pytest.mark.parametrize('mime', ['application/pdf-not-real','application/text/html','application/octet-stream'])
async def test_exact_mime_before_parser(tmp_path,mime):
    ni,http=service(tmp_path,lambda request:httpx.Response(200,content=RAW,headers={'content-type':mime}))
    try:
        result=(await ni.documents([event(ni)]))[0]
        assert result['document_code']=='unsupported_mime' and result['status']=='unavailable'
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_legacy_html_entry_still_rejects_pdf(tmp_path):
    ni,http=service(tmp_path,lambda request:httpx.Response(200,content=RAW,headers={'content-type':'application/pdf'}))
    try:
        with pytest.raises(DocumentError) as caught:await fetch_public_html(http,URL)
        assert caught.value.code=='unsupported_pdf'
        raw,encoding,mime=await fetch_public_document(http,URL)
        assert raw==RAW and mime=='application/pdf'
    finally:await http.client.aclose()

@pytest.mark.asyncio
@pytest.mark.parametrize('mime,limit',[('application/pdf',PDF_MAX_BYTES),('text/html',MAX_BYTES)])
@pytest.mark.parametrize('declared',[True,False])
async def test_format_byte_limits_on_declaration_and_stream(tmp_path,mime,limit,declared):
    headers={'content-type':mime}
    if declared:headers['content-length']=str(limit+1)
    ni,http=service(tmp_path,lambda request:httpx.Response(200,content=b'x'*(1 if declared else limit+1),headers=headers))
    try:
        result=(await ni.documents([event(ni)]))[0]
        assert result['status']=='unavailable' and result['document_code']=='oversize'
        assert not ni.store.get('news-document:'+event(ni)['id'])
    finally:await http.client.aclose()

@pytest.mark.asyncio
async def test_pdf_cache_binding_and_cas_guards_still_hold(tmp_path):
    ni,http=service(tmp_path,lambda request:httpx.Response(200,content=RAW,headers={'content-type':'application/pdf'}))
    item=event(ni);ni.store.ingest_news([item])
    try:
        doc=(await ni.documents([item]))[0];cached=ni.store.get('news-document:'+item['id'])
        assert ni.document_matches(doc,item)
        assert not ni.document_matches({**doc,'pdf_pages_examined':True},item)
        assert not ni.document_matches({**doc,'input_content_hash':'other'},item)
        with pytest.raises(ValueError):ni.store.publish_news_document(item,{**doc,'pdf_page_count':0},cached,time.time())
        pinned={'origin':'user_excerpt','text':'protected public user excerpt'}
        ni.store.put('news-document:'+item['id'],pinned,time.time())
        assert ni.store.publish_news_document(item,doc,cached,time.time()) is False
        assert ni.store.get('news-document:'+item['id'])[0]==pinned
    finally:await http.client.aclose()

@pytest.mark.asyncio
@pytest.mark.parametrize('cancel',[True,False])
async def test_pdf_timeout_and_cancellation_release_slot_after_reader_cleanup(tmp_path,monkeypatch,cancel):
    ni,http=service(tmp_path,lambda request:httpx.Response(200,content=RAW,headers={'content-type':'application/pdf'}))
    entered,finished=asyncio.Event(),asyncio.Event()
    async def blocked(raw):
        entered.set()
        try:await asyncio.sleep(30)
        finally:await asyncio.sleep(.01);finished.set()
    monkeypatch.setattr(module,'extract_public_pdf',blocked)
    if not cancel:monkeypatch.setattr(module,'DOCUMENT_TIMEOUT',.06)
    try:
        pending=asyncio.create_task(ni.documents([event(ni)]));await entered.wait()
        assert ni.fetch_slots._value==1
        if cancel:
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):await pending
        else:
            result=await pending;assert result[0]['code']=='timeout'
        assert finished.is_set() and ni.fetch_slots._value==2
        assert not ni.document_parse_futures and ni.quick_jobs=={}
    finally:await http.client.aclose()

def test_pdf_selected_passages_remain_bounded_and_physical_page_scoped():
    text='[PDF p.1]\nUnmatched heading\n[PDF p.2]\nRevenue 125.50\nCash flow 22.75\n[PDF p.3]\nOther text'
    result=pdf_passages(text,['revenue','cash'])
    assert result.startswith('[PDF p.2]\n') and 'Revenue 125.50' in result
    assert '[PDF p.1]' not in result and len(result)<=1200
    fallback=pdf_passages(text,['no-match'])
    assert fallback.startswith('[PDF p.1]\n') and len(fallback)<=1200
