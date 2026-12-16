"""Interactive evidence reads must not queue behind slow feed collection."""
import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from marketpilot import news_intelligence as module
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.pdf_documents import extract_public_pdf
from marketpilot.storage import Store

RAW=(Path(__file__).parent/'fixtures/pdf-text-layer.pdf').read_bytes()
URL='https://www.apple.com/newsroom/pdfs/fy2025-q4/synthetic.pdf'

@pytest.mark.asyncio
async def test_two_blocked_collections_do_not_consume_interactive_read_budget(tmp_path,monkeypatch):
    body=await extract_public_pdf(RAW);seen=[]
    async def get(url,**kwargs):
        seen.append(url);return httpx.Response(200,content=RAW,headers={'content-type':'application/pdf'},request=httpx.Request('GET',url))
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),http=SimpleNamespace(get=get)))
    release=asyncio.Event();ready=asyncio.Event();entered=0
    async def blocked():
        nonlocal entered
        entered+=1
        if entered==2:ready.set()
        await release.wait();return []
    async def parsed(raw):return copy.deepcopy(body)
    monkeypatch.setattr(module,'extract_public_pdf',parsed)
    monkeypatch.setattr(module,'DOCUMENT_TIMEOUT',.2)
    background=[asyncio.create_task(ni.collect_one({'id':f'blocked-{i}','name':'Synthetic feed','scope':'macro'},blocked)) for i in range(2)]
    try:
        await asyncio.wait_for(ready.wait(),1)
        result=await ni.preview_public_pdf('AAPL',URL,'Synthetic financial report')
        assert result['status']=='available', 'slow feeds must not exhaust a free interactive PDF read before download'
        assert seen==[URL] and all(not task.done() for task in background)
        assert ni.fetch_slots._value==2 and ni.quick_jobs=={}
    finally:
        release.set();await asyncio.gather(*background)

@pytest.mark.asyncio
async def test_real_work_caps_and_cancellation_remain_independent(tmp_path,monkeypatch):
    body=await extract_public_pdf(RAW)
    async def get(url,**kwargs):
        return httpx.Response(200,content=RAW,headers={'content-type':'application/pdf'},request=httpx.Request('GET',url))
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),http=SimpleNamespace(get=get)))
    release=asyncio.Event();collected=[asyncio.Event(),asyncio.Event()];parsed=[asyncio.Event(),asyncio.Event()]
    stats={'c':0,'d':0,'cs':0,'ds':0,'cm':0,'dm':0};active_feeds=set();active_documents=set()
    async def fetch(index):
        active_feeds.add(index)
        stats['c']+=1;stats['cs']+=1;stats['cm']=max(stats['cm'],stats['c'])
        if stats['cs']>=2:collected[0].set()
        if stats['cs']>=3:collected[1].set()
        try:await release.wait();return []
        finally:stats['c']-=1;active_feeds.discard(index)
    async def parse(raw):
        owner=asyncio.current_task();active_documents.add(owner)
        stats['d']+=1;stats['ds']+=1;stats['dm']=max(stats['dm'],stats['d'])
        if stats['ds']>=2:parsed[0].set()
        if stats['ds']>=3:parsed[1].set()
        try:await release.wait();return copy.deepcopy(body)
        finally:stats['d']-=1;active_documents.discard(owner)
    monkeypatch.setattr(module,'extract_public_pdf',parse)
    feeds=[asyncio.create_task(ni.collect_one({'id':f'cap-{i}','name':'Synthetic feed','scope':'macro'},lambda i=i:fetch(i))) for i in range(3)]
    docs=[]
    try:
        await asyncio.wait_for(collected[0].wait(),1)
        docs=[asyncio.create_task(ni.preview_public_pdf('AAPL',URL+f'?index={i}','Synthetic financial report')) for i in range(3)]
        await asyncio.wait_for(parsed[0].wait(),1)
        assert stats['c']==stats['d']==2 and stats['cs']==stats['ds']==2
        active_feed=feeds[next(iter(active_feeds))];active_feed.cancel();await asyncio.gather(active_feed,return_exceptions=True)
        await asyncio.wait_for(collected[1].wait(),1)
        assert stats['d']==2 and not parsed[1].is_set(), 'collector cancellation cannot release a document slot'
        active_document=next(iter(active_documents));active_document.cancel();await asyncio.gather(active_document,return_exceptions=True)
        await asyncio.wait_for(parsed[1].wait(),1)
        assert stats['c']==stats['d']==2 and stats['cm']==stats['dm']==2
    finally:
        release.set();await asyncio.gather(*feeds,*docs,return_exceptions=True)
    assert stats['c']==stats['d']==0
