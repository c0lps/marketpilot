import asyncio
import copy
import hashlib
import json
from types import SimpleNamespace

import pytest

from marketpilot.models import now
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


@pytest.fixture
def intelligence(tmp_path):
    calls=[]
    async def complete(*args,**kwargs):
        calls.append(1)
        return {'content':json.dumps({'summary':'offline fixture','facts':[],'scenarios':[],'limitations':[]})}
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete,model_for=lambda purpose:'deepseek-flash')))
    event=ni.normalize({'title':'Tesla deliveries report','url':'https://example.com/tesla','published_at':now()},
                       {'id':'fixture','name':'Fixture','scope':'TSLA'},False)
    ni.store.ingest_news([event])
    ni.test_calls=calls
    return ni


async def completed(ni):
    job=await ni.quick('TSLA',[])
    await ni.workers[job['id']]
    saved=ni.store.snapshot(job['id'])
    assert saved['status']=='completed'
    return saved


@pytest.mark.asyncio
async def test_cached_report_survives_more_than_twelve_newer_reports_and_restart(intelligence):
    ni=intelligence;saved=await completed(ni)
    for i in range(15):
        ni.store.save('unrelated-'+str(i),'news_impact','TSLA',{'id':'unrelated-'+str(i),'ticker':'TSLA','status':'completed','signature':'other-'+str(i)})
    assert saved['id'] not in [r['id'] for r in ni.store.history('news_impact','TSLA',12)]
    before=ni.store.snapshot(saved['id'])
    restored=NewsIntelligence(ni.service)
    cached=await restored.quick('TSLA',saved['event_ids'])
    if not cached.get('cache_hit'):await restored.workers[cached['id']]
    assert cached.get('cache_hit') is True and cached['id']==saved['id']
    assert ni.test_calls==[1] and ni.store.snapshot(saved['id'])==before


@pytest.mark.asyncio
@pytest.mark.parametrize('damage',['missing_status','bad_result','bad_citation','duplicate_label','wrong_evidence','wrong_model','wrong_ticker'])
async def test_damaged_matching_candidate_does_not_mask_an_older_valid_result(intelligence,damage):
    ni=intelligence;saved=await completed(ni);broken=copy.deepcopy(saved)
    broken['id']='new-broken'
    if damage=='missing_status':broken.pop('status')
    elif damage=='bad_result':broken['result']=[]
    elif damage=='bad_citation':broken['result']['facts']=[{'claim':'bad','evidence_ids':['invented'],'pathway':'bad','horizon':'bad','confirmation':'bad'}]
    elif damage=='duplicate_label':
        point={'event_id':saved['event_ids'][0],'direction':'uncertain','magnitude':'unknown','reason':'合成材料，仅测试重复标签校验。','horizon':'待核实'}
        broken['result']['stock_impacts']=[point,point]
    elif damage=='wrong_evidence':broken['evidence']['events'][0]['content_hash']='revised-input'
    elif damage=='wrong_model':broken['model']='another-model'
    else:broken['ticker']='AAPL'
    ni.store.save(broken['id'],'news_impact','TSLA',broken)
    cached=await ni.quick('TSLA',saved['event_ids'])
    if not cached.get('cache_hit'):await ni.workers[cached['id']]
    assert cached.get('cache_hit') is True and cached['id']==saved['id']
    assert ni.test_calls==[1] and ni.store.snapshot(broken['id'])==broken


@pytest.mark.asyncio
@pytest.mark.parametrize('changed',['body','publication','model'])
async def test_changed_inputs_do_not_reuse_cached_judgment(intelligence,changed):
    ni=intelligence;saved=await completed(ni)
    event=ni.store.news_intelligence_rows()[0]
    if changed=='body':
        event['excerpt']='Revised operating guidance'
        event['content_hash']=hashlib.sha256((event['title']+'|'+event['excerpt']).encode()).hexdigest()
    elif changed=='publication':event['published_at']='2026-01-01T00:00:00+00:00'
    else:ni.service.llm.model_for=lambda purpose:'other-offline-model'
    if changed!='model':ni.store.ingest_news([event])
    next_report=await completed(ni)
    assert next_report['id']!=saved['id'] and ni.test_calls==[1,1]


@pytest.mark.asyncio
async def test_concurrent_requests_for_evicted_result_both_reuse_one_saved_report(intelligence):
    ni=intelligence;saved=await completed(ni)
    for i in range(13):ni.store.save('newer-'+str(i),'news_impact','TSLA',{'id':'newer-'+str(i),'ticker':'TSLA','status':'failed'})
    results=await asyncio.gather(ni.quick('TSLA',[]),ni.quick('TSLA',[]))
    for report in results:
        if report['id'] in ni.workers:await ni.workers[report['id']]
    assert all(r.get('cache_hit') and r['id']==saved['id'] for r in results)
    assert ni.test_calls==[1]


def test_signature_index_handles_invalid_legacy_json_without_rewriting_payloads(tmp_path):
    store=Store(tmp_path)
    with store.connect() as db:
        db.execute('INSERT INTO snapshots VALUES (?,?,?,?,?)',('bad','news_impact','TSLA',now(),'{broken-json'))
        db.execute('INSERT INTO snapshots VALUES (?,?,?,?,?)',('good','news_impact','TSLA',now(),json.dumps({'signature':'needle','status':'completed'})))
    restored=Store(tmp_path)
    assert restored.news_impact_candidates('TSLA','needle')==[{'signature':'needle','status':'completed'}]
    with restored.connect() as db:assert db.execute('SELECT payload FROM snapshots WHERE id=?',('bad',)).fetchone()[0]=='{broken-json'
