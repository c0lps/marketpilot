"""Free evidence preview: bounded reads, no model, no task, no new fetch policy."""
import asyncio,json
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from marketpilot import app as app_module
from marketpilot.news_intelligence import NewsIntelligence,EVIDENCE_PREVIEW_NOTE
from marketpilot.request_lifetime import serve_until_disconnect
from marketpilot.service import Service
from marketpilot.storage import Store


def ni(tmp_path,http=None):
    service=SimpleNamespace(store=Store(tmp_path))
    if http is not None:service.http=http
    return NewsIntelligence(service)


def row(intelligence,index,primary=True,user=False,published='default',title=None,excerpt=None):
    stamp=(datetime.now(timezone.utc)-timedelta(hours=index)).isoformat() if published=='default' else published
    return intelligence.normalize({'title':title or f'Tesla earnings announcement {index}',
        'url':f'https://ir.tesla.com/press/{index}','excerpt':excerpt or f'guidance {index}','published_at':stamp},
        {'id':f'source{index}','name':f'Source {index}','scope':'TSLA','primary':primary},user)


def doc(event,text='Tesla revenue guidance\nmargin and cash flow'):
    return {'event_id':event['event_id'],'url':event['url'],'title':event['title'],
            'retrieved_at':event['retrieved_at'],'text':text,'origin':'fetched_html'}


def failure(event,code='unsupported_pdf'):
    return {'event_id':event['event_id'],'url':event['url'],'status':'unavailable',
            'reason':'DocumentError','code':code,'message':'来源为 PDF，本批不提取 PDF 正文','document_code':code}


@pytest.mark.asyncio
async def test_empty_scope_is_not_ready_and_reads_no_document(tmp_path,monkeypatch):
    intelligence=ni(tmp_path)
    async def forbidden(events):raise AssertionError('No document read for an empty scope')
    intelligence.documents=forbidden
    result=await intelligence.evidence_preview('TSLA')
    assert result['checks']==[] and result['coverage']=={'events':0,'available_documents':0,'unavailable_documents':0,'not_checked_events':0}
    assert result['selection_mode']=='latest_6' and result['requested_event_ids']==result['selected_event_ids']==[]
    assert result['read_only'] is True and result['llm_calls'] is False and result['task_started'] is False
    assert result['limits']=={'max_events':6,'max_documents':2,'cache_may_update':True}
    assert result['limitations'][-1]==EVIDENCE_PREVIEW_NOTE
    assert 'ready' not in json.dumps(result) and 'analysis' not in json.dumps(result)


@pytest.mark.asyncio
async def test_explicit_ids_read_nothing_when_any_id_is_unknown(tmp_path):
    intelligence=ni(tmp_path);intelligence.store.ingest_news([row(intelligence,0),row(intelligence,1)])
    events=await intelligence.events('TSLA')
    async def forbidden(selected):raise AssertionError('Unknown ID must fail before any document read')
    intelligence.documents=forbidden
    with pytest.raises(ValueError):await intelligence.evidence_preview('TSLA',[events[0]['event_id'],'ghost'])
    assert intelligence.quick_jobs=={}


@pytest.mark.asyncio
async def test_ids_are_unique_ordered_and_at_most_six(tmp_path):
    intelligence=ni(tmp_path)
    intelligence.store.ingest_news([row(intelligence,i) for i in range(8)])
    events=await intelligence.events('TSLA')
    first,second=(e['event_id'] for e in events[:2])
    result=await intelligence.evidence_preview('TSLA',[second,first,second])
    assert result['requested_event_ids']==[second,first]
    assert set(result['selected_event_ids'])=={second,first} and result['selection_mode']=='explicit'
    with pytest.raises(ValueError):await intelligence.evidence_preview('TSLA',[e['event_id'] for e in events[:7]])
    with pytest.raises(ValueError):await intelligence.evidence_preview('TSLA',['  '])


@pytest.mark.asyncio
async def test_default_selection_is_latest_six_in_merge_order(tmp_path):
    intelligence=ni(tmp_path)
    rows=[row(intelligence,i) for i in range(8)]
    intelligence.store.ingest_news(rows)
    result=await intelligence.evidence_preview('TSLA')
    assert [e['event_id'] for e in rows[:6]]==result['selected_event_ids']
    assert result['coverage']['events']==6 and result['selection_mode']=='latest_6'


@pytest.mark.asyncio
async def test_statuses_and_two_document_cap(tmp_path):
    intelligence=ni(tmp_path)
    rows=[row(intelligence,0),row(intelligence,1),row(intelligence,2),row(intelligence,3,primary=False)]
    intelligence.store.ingest_news(rows)
    seen=[]
    async def docs(selected):
        seen.extend(e['event_id'] for e in selected)
        return [doc(selected[0]),failure(selected[1])]
    intelligence.documents=docs
    result=await intelligence.evidence_preview('TSLA')
    assert seen==[rows[0]['event_id'],rows[1]['event_id']]
    checks={c['event_id']:c for c in result['checks']}
    assert checks[rows[0]['event_id']]['status']=='available'
    assert checks[rows[1]['event_id']]['status']=='unavailable'
    assert checks[rows[2]['event_id']]['status']=='not_checked_limit' and checks[rows[2]['event_id']]['document'] is None
    assert checks[rows[3]['event_id']]['status']=='headline_only' and checks[rows[3]['event_id']]['document'] is None
    assert result['coverage']=={'events':4,'available_documents':1,'unavailable_documents':1,'not_checked_events':2}
    assert checks[rows[1]['event_id']]['document']['code']=='unsupported_pdf'
    assert checks[rows[1]['event_id']]['document']['message']=='来源为 PDF，本批不提取 PDF 正文'


@pytest.mark.asyncio
async def test_empty_passages_are_unavailable_not_available(tmp_path):
    intelligence=ni(tmp_path);intelligence.store.ingest_news([row(intelligence,0)])
    async def docs(selected):return [doc(selected[0],text='')]
    intelligence.documents=docs
    result=await intelligence.evidence_preview('TSLA')
    assert result['checks'][0]['status']=='unavailable'


@pytest.mark.asyncio
async def test_headlines_are_all_counted_as_not_checked(tmp_path):
    intelligence=ni(tmp_path)
    intelligence.store.ingest_news([row(intelligence,i,primary=False) for i in range(3)])
    result=await intelligence.evidence_preview('TSLA')
    assert result['coverage']=={'events':3,'available_documents':0,'unavailable_documents':0,'not_checked_events':3}
    assert all(c['status']=='headline_only' for c in result['checks'])


@pytest.mark.asyncio
async def test_preview_does_not_expose_arbitrary_document_fields(tmp_path):
    intelligence=ni(tmp_path)
    intelligence.store.ingest_news([row(intelligence,0)])
    async def documents(selected):return [{**doc(selected[0]),'raw_html':'SECRET_RAW_BODY'*5000}]
    intelligence.documents=documents
    result=await intelligence.evidence_preview('TSLA')
    assert 'raw_html' not in result['checks'][0]['document']
    assert 'SECRET_RAW_BODY' not in json.dumps(result)


@pytest.mark.asyncio
async def test_preview_rejects_scalar_id_before_any_read(tmp_path):
    intelligence=ni(tmp_path)
    with pytest.raises(ValueError):await intelligence.evidence_preview('TSLA','event-id')


@pytest.mark.asyncio
async def test_passages_and_excerpts_are_bounded_and_never_raw_text(tmp_path):
    intelligence=ni(tmp_path)
    tail='RAW-TAIL-MARKER'
    body='Tesla revenue guidance\n'+'\n'.join(f'guidance padding {i} '+'y'*60 for i in range(8))+'\n'+tail+'z'*1000
    intelligence.store.ingest_news([row(intelligence,0,excerpt=body)])
    async def docs(selected):return [doc(selected[0],text=body)]
    intelligence.documents=docs
    result=await intelligence.evidence_preview('TSLA')
    check=result['checks'][0]
    assert len(check['excerpt'])==300 and 'text' not in check['document']
    assert len(check['document']['passages'])<=1200
    assert tail not in json.dumps(result,ensure_ascii=False)


@pytest.mark.asyncio
async def test_unknown_publication_time_stays_none(tmp_path):
    intelligence=ni(tmp_path);intelligence.store.ingest_news([row(intelligence,0,published=None)])
    result=await intelligence.evidence_preview('TSLA')
    assert result['checks'][0]['published_at'] is None and result['checks'][0]['time_precision']=='unknown'
    assert result['checks'][0]['first_seen_at']


@pytest.mark.asyncio
async def test_pinned_user_material_keeps_original_retrieval_without_network(tmp_path):
    intelligence=ni(tmp_path)
    text='Revenue increased 20 percent. This is a user supplied public financial table.'
    saved=await intelligence.add_material('TSLA','User financial table','https://ir.tesla.com/press',text)
    async def forbidden(*args,**kwargs):raise AssertionError('Pinned material must not be refetched')
    intelligence.service.http=SimpleNamespace(get=forbidden)
    result=await intelligence.evidence_preview('TSLA')
    check=result['checks'][0]
    event=(await intelligence.events('TSLA'))[0]
    original=intelligence.store.get('news-document:'+event['id'])[0]
    assert check['status']=='available' and check['user_material'] is True and check['source_primary'] is False
    assert check['document']['origin']=='user_excerpt' and check['document']['retrieved_at']==original['retrieved_at']
    assert 'Revenue' in check['document']['passages']


@pytest.mark.asyncio
async def test_preview_hydrates_only_selected_six_without_labels_or_quick_history(tmp_path,monkeypatch):
    intelligence=ni(tmp_path)
    rows=[row(intelligence,i) for i in range(8)]
    intelligence.store.ingest_news(rows)
    batches=[]
    mget=intelligence.store.mget
    def capture(keys):batches.append(list(keys));return mget(keys)
    monkeypatch.setattr(intelligence.store,'mget',capture)
    async def forbidden(*args,**kwargs):raise AssertionError('Preview must not read labels or quick history')
    monkeypatch.setattr(intelligence,'quick_history',forbidden)
    from marketpilot import news_impact_labels
    monkeypatch.setattr(news_impact_labels,'attach',forbidden)
    async def docs(selected):return []
    intelligence.documents=docs
    await intelligence.evidence_preview('TSLA')
    assert len(batches)==1
    joined=' '.join(batches[0])
    assert all(r['event_id'] not in joined for r in rows[6:])
    assert all(r['event_id'] in joined for r in rows[:6])


@pytest.mark.asyncio
async def test_research_evidence_package_stays_compatible(tmp_path):
    intelligence=ni(tmp_path)
    rows=[row(intelligence,i) for i in range(8)]
    intelligence.store.ingest_news(rows)
    async def docs(selected):return [doc(e) for e in selected]
    intelligence.documents=docs
    result=await intelligence.research_evidence('TSLA')
    assert set(result)=={'instrument','events','documents','missing','scope'}
    assert len(result['events'])==6 and len(result['documents'])==2
    partial=await intelligence.research_evidence('TSLA',[rows[1]['event_id'],'ghost'])
    assert [e['event_id'] for e in partial['events']]==[rows[1]['event_id']]
    with pytest.raises(ValueError):await intelligence.research_evidence('TSLA',['ghost'])


@pytest.mark.asyncio
async def test_research_evidence_accepts_legacy_read_only_reader(tmp_path):
    intelligence=ni(tmp_path)
    rows=[row(intelligence,i) for i in range(3)]
    async def source(symbol):return rows
    async def docs(selected):return [doc(e) for e in selected]
    intelligence.events=source;intelligence.documents=docs
    result=await intelligence.research_evidence('TSLA',[rows[1]['event_id']])
    assert [e['event_id'] for e in result['events']]==[rows[1]['event_id']]


class ForbiddenLLM:
    async def complete(self,*args,**kwargs):raise AssertionError('Preview must never call a model')
    async def close(self):pass


class PreviewService(Service):
    def __init__(self,store):super().__init__(store)


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(app_module,'Service',lambda:PreviewService(Store(tmp_path/'svc')))
    with TestClient(app_module.app) as c:
        intelligence=ni(tmp_path/'news')
        intelligence.store.ingest_news([row(intelligence,i) for i in range(8)])
        app_module.service.news_intelligence=intelligence
        app_module.service.llm=ForbiddenLLM()
        app_module.service.budget=None
        yield c,intelligence


def test_api_preview_is_read_only_and_explicit_ids_are_ordered(client):
    c,intelligence=client
    rows=intelligence.store.news_intelligence_rows()
    ids=[rows[1]['event_id'],rows[0]['event_id']]
    response=c.get('/api/intelligence/TSLA/evidence-preview',params={'event_id':ids})
    assert response.status_code==200
    body=response.json()
    assert body['read_only'] is True and body['llm_calls'] is False and body['task_started'] is False
    assert body['requested_event_ids']==ids and set(body['selected_event_ids'])==set(ids)
    assert intelligence.quick_active is None and intelligence.quick_jobs=={}


def test_api_preview_rejects_over_six_unknown_and_bad_ticker(client):
    c,intelligence=client
    ids=[r['event_id'] for r in intelligence.store.news_intelligence_rows()][:7]
    assert c.get('/api/intelligence/TSLA/evidence-preview',params={'event_id':ids}).status_code==422
    assert c.get('/api/intelligence/TSLA/evidence-preview',params={'event_id':'ghost'}).status_code==422
    assert c.get('/api/intelligence/1BAD/evidence-preview').status_code==422


@pytest.mark.asyncio
async def test_disconnect_cancels_only_this_read():
    class Request:
        def __init__(self):self.queue=asyncio.Queue()
        async def receive(self):return await self.queue.get()
    request=Request();await request.queue.put({'type':'http.request'})
    started=asyncio.Event();cancelled=asyncio.Event()
    async def slow_read():
        started.set()
        try:await asyncio.sleep(30)
        except asyncio.CancelledError:cancelled.set();raise
    other=asyncio.create_task(asyncio.sleep(0.05))
    pending=asyncio.create_task(serve_until_disconnect(request,slow_read))
    await started.wait();await request.queue.put({'type':'http.disconnect'})
    response=await pending
    assert response.status_code==499 and cancelled.is_set()
    await other
    assert not other.cancelled()
