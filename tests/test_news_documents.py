import asyncio
import copy
import time
from types import SimpleNamespace

import httpx
import pytest

from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


TEXT='Tesla revenue and deliveries are reported here. '*8


def response(url,text=TEXT,status=200):
    return httpx.Response(status,text='<html><main><p>'+text+'</p></main></html>',
                          headers={'content-type':'text/html'},request=httpx.Request('GET',url))


@pytest.fixture
def intelligence(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))


def official(ni,index=0):
    return ni.normalize({'title':f'Tesla earnings announcement {index}',
                         'url':f'https://ir.tesla.com/press-release/{index}','excerpt':f'guidance {index}'},
                        {'id':'issuer','name':'Issuer','scope':'TSLA','primary':True},False)


@pytest.mark.asyncio
async def test_document_selection_cannot_fetch_unselected_seventh_event(intelligence):
    events=[official(intelligence,i) for i in range(7)]
    for event in events[:6]:event['source_primary']=False
    calls=[]
    async def source(symbol):return events
    async def docs(selected):
        calls.extend(selected)
        return [{'event_id':e['event_id'],'text':TEXT} for e in selected]
    intelligence.events=source;intelligence.documents=docs
    result=await intelligence.research_evidence('TSLA')
    assert len(result['events'])==6
    assert calls==[] and result['documents']==[]


@pytest.mark.asyncio
async def test_explicit_selection_keeps_document_ids_inside_model_events(intelligence):
    events=[official(intelligence,i) for i in range(8)]
    async def source(symbol):return events
    async def docs(selected):return [{'event_id':e['event_id'],'text':TEXT} for e in selected]
    intelligence.events=source;intelligence.documents=docs
    selected=[events[i]['event_id'] for i in [3,5,7]]
    result=await intelligence.research_evidence('TSLA',selected)
    assert {d['event_id'] for d in result['documents']} <= {e['event_id'] for e in result['events']}==set(selected)


@pytest.mark.asyncio
async def test_same_url_revised_event_does_not_borrow_old_document(intelligence):
    calls=[]
    async def get(url,**kwargs):calls.append(url);return response(url,TEXT+str(len(calls)))
    intelligence.service.http=SimpleNamespace(get=get)
    first=official(intelligence)
    before=(await intelligence.documents([first]))[0]
    revised=intelligence.normalize({'title':'Tesla revised earnings announcement','url':first['url'],'excerpt':'revised guidance'},
        {'id':'issuer','name':'Issuer','scope':'TSLA','primary':True},False)
    after=(await intelligence.documents([revised]))[0]
    assert len(calls)==2
    assert before['event_id']!=after['event_id']==revised['event_id']
    assert before['text']!=after['text'] and after['title']==revised['title']
    cached=(await intelligence.documents([revised]))[0]
    assert len(calls)==2 and cached==after


@pytest.mark.asyncio
@pytest.mark.parametrize('damage',['input_hash','text','url','malformed'])
async def test_invalid_cached_document_is_not_relabelled_as_current_evidence(intelligence,damage):
    calls=[]
    async def get(url,**kwargs):calls.append(url);return response(url)
    intelligence.service.http=SimpleNamespace(get=get)
    event=official(intelligence)
    first=(await intelligence.documents([event]))[0]
    broken=copy.deepcopy(first)
    if damage=='input_hash':broken['input_content_hash']='different-input'
    elif damage=='text':broken['text']='unrelated cached document'
    elif damage=='url':broken['url']='https://ir.tesla.com/other-document'
    else:broken=['bad legacy payload']
    intelligence.store.put('news-document:'+event['id'],broken,time.time())
    result=(await intelligence.documents([event]))[0]
    assert len(calls)==2 and result['text']==first['text'] and result['event_id']==event['event_id']


@pytest.mark.asyncio
async def test_legacy_user_excerpt_survives_cache_age_without_fetching_page(intelligence):
    await intelligence.add_material('TSLA','User financial table','https://ir.tesla.com/press',TEXT)
    event=(await intelligence.events('TSLA'))[0];key='news-document:'+event['id']
    original=intelligence.store.get(key)[0]
    # Existing material cache records have no new metadata; their full text
    # digest already matches the saved material event's content_hash.
    legacy={k:v for k,v in original.items() if k not in ('input_content_hash','text_sha256','origin')}
    intelligence.store.put(key,legacy,time.time()-7200)
    calls=[]
    async def forbidden(*args,**kwargs):calls.append(1);raise AssertionError('Do not replace supplied material with current HTML')
    intelligence.service.http=SimpleNamespace(get=forbidden)
    doc=(await intelligence.documents([event]))[0]
    assert calls==[] and doc['text']==TEXT and doc['retrieved_at']==legacy['retrieved_at']
    assert intelligence.store.get(key)[0]==legacy


@pytest.mark.asyncio
async def test_legacy_material_retains_original_label_spacing_and_tracking_link(intelligence):
    title='  User   financial table  ';url='https://ir.tesla.com/press?utm_source=reference'
    await intelligence.add_material('TSLA',title,url,TEXT)
    event=(await intelligence.events('TSLA'))[0];key='news-document:'+event['id']
    cached=intelligence.store.get(key)[0]
    legacy={k:v for k,v in cached.items() if k not in ('input_content_hash','text_sha256','origin')}
    legacy.update(title=title,url=url)
    intelligence.store.put(key,legacy,time.time()-7200)
    doc=(await intelligence.documents([event]))[0]
    assert doc['text']==TEXT and doc['origin']=='user_excerpt' and doc['title']==title
    assert intelligence.store.get(key)[0]==legacy


@pytest.mark.asyncio
async def test_missing_or_changed_user_material_stops_without_network_fallback(intelligence):
    await intelligence.add_material('TSLA','User financial table','https://ir.tesla.com/press',TEXT)
    event=(await intelligence.events('TSLA'))[0];key='news-document:'+event['id']
    saved=intelligence.store.get(key)[0];saved['text']='tampered excerpt';intelligence.store.put(key,saved,time.time())
    calls=[]
    async def get(url,**kwargs):calls.append(url);return response(url)
    intelligence.service.http=SimpleNamespace(get=get)
    doc=(await intelligence.documents([event]))[0]
    assert calls==[] and doc['status']=='unavailable' and 'text' not in doc


@pytest.mark.asyncio
async def test_documents_use_two_shared_slots_and_keep_order(intelligence):
    active=0;maximum=0;both=asyncio.Event();release=asyncio.Event();calls=[]
    async def get(url,**kwargs):
        nonlocal active,maximum
        active+=1;maximum=max(active,maximum);calls.append(url)
        if active==2:both.set()
        try:await release.wait();return response(url)
        finally:active-=1
    intelligence.service.http=SimpleNamespace(get=get)
    events=[official(intelligence,i) for i in range(3)]
    task=asyncio.create_task(intelligence.documents(events))
    try:
        await asyncio.wait_for(both.wait(),1)
        assert maximum==2 and len(calls)==2
        release.set();docs=await task
        assert maximum==2 and len(calls)==3
        assert [d['event_id'] for d in docs]==[e['event_id'] for e in events]
    finally:
        release.set();task.cancel();await asyncio.gather(task,return_exceptions=True)


@pytest.mark.asyncio
async def test_http_error_page_is_unavailable_and_does_not_block_sibling_document(intelligence):
    async def get(url,**kwargs):return response(url,status=403 if url.endswith('/0') else 200)
    intelligence.service.http=SimpleNamespace(get=get)
    docs=await intelligence.documents([official(intelligence,i) for i in range(2)])
    assert docs[0]['status']=='unavailable' and 'text' not in docs[0]
    assert docs[1]['text'].strip()==TEXT.strip()
