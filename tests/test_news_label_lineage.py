import copy
from datetime import datetime,timezone,timedelta

import pytest

from marketpilot.news_impact_labels import attach
from marketpilot.news_intelligence import reusable_quick_report


def event():
    return {'event_id':'same-event','content_hash':'same-body','title':'Tesla official quarterly earnings',
            'excerpt':'Revenue and operating results.','url':'https://ir.tesla.com/press-release/earnings',
            'source_id':'tesla-ir','source_primary':True,'verification':'原始公告','user_material':False,
            'published_at':datetime.now(timezone.utc).isoformat(),'time_precision':'timestamp','matched_scope':'company','kind':'earnings'}


def report(e,identifier='saved'):
    return {'id':identifier,'ticker':'TSLA','model':'deepseek-flash','signature':'same-signature','status':'completed',
            'finished_at':'2026-10-01T00:00:00+00:00','evidence':{'events':[copy.deepcopy(e)]},
            'result':{'summary':'fixture','facts':[],'scenarios':[],'limitations':[],
                      'stock_impacts':[{'event_id':e['event_id'],'direction':'positive','magnitude':'high',
                                       'reason':'合成候选，仅验证标签输入归属。','horizon':'一周'}]}}


@pytest.mark.parametrize('field,value',[
    ('published_at','2026-01-01T00:00:00+00:00'),('source_primary',False),('verification','媒体线索 · 待核实'),
    ('matched_scope','macro'),('url','https://ir.tesla.com/press-release/another'),('source_id','other-issuer-feed'),
    ('title','Tesla revised quarterly earnings'),('excerpt','Revised margin guidance.'),
    ('time_precision','unknown'),('user_material',True),
])
def test_same_hash_cannot_transfer_model_label_across_changed_context(field,value):
    old=event();saved=report(old);current=copy.deepcopy(old);current[field]=value;before=copy.deepcopy(saved)
    mark=attach([current],'TSLA',[saved])[0]['stock_impacts'][0]
    assert mark['basis']=='rule_screen' and mark.get('report_id') is None
    assert mark['model_evidence_status']=='context_changed'
    assert '变化' in mark['analysis_note'] and saved==before
    assert not reusable_quick_report(saved,saved['signature'],'TSLA','deepseek-flash',[current])


def test_matching_context_keeps_original_model_label_and_analysis_time():
    e=event();saved=report(e);before=copy.deepcopy(saved)
    mark=attach([e],'TSLA',[saved])[0]['stock_impacts'][0]
    assert mark['basis']=='model_excerpt' and mark['model_evidence_status']=='matched'
    assert mark['report_id']==saved['id'] and mark['analyzed_at']==saved['finished_at']
    assert saved==before and mark['analysis_action']=='deep_research_candidate'


def test_retrieval_and_source_health_updates_do_not_invalidate_matching_material():
    e=event();saved=report(e)
    e.update(first_seen_at='2026-10-01T01:00:00+00:00',retrieved_at=datetime.now(timezone.utc).isoformat(),source_status='stale')
    mark=attach([e],'TSLA',[saved])[0]['stock_impacts'][0]
    assert mark['basis']=='model_excerpt' and mark['model_evidence_status']=='matched'
    assert reusable_quick_report(saved,saved['signature'],'TSLA','deepseek-flash',[e])


def test_material_aging_changes_gate_not_saved_analysis_identity():
    e=event();e['published_at']=(datetime.now(timezone.utc)-timedelta(days=8)).isoformat();saved=report(e)
    mark=attach([e],'TSLA',[saved])[0]['stock_impacts'][0]
    assert mark['basis']=='model_excerpt' and mark['candidate_direction']=='positive'
    assert mark['direction']=='uncertain' and mark['analysis_action']=='archive'


def test_legacy_hash_only_context_stops_old_label_borrowing_without_rewriting_report():
    e=event();older=report(e,'older');latest=report(e,'legacy')
    latest['evidence']['events']=[{'event_id':e['event_id'],'content_hash':e['content_hash']}]
    before=copy.deepcopy([latest,older])
    mark=attach([e],'TSLA',[latest,older])[0]['stock_impacts'][0]
    assert mark['basis']=='rule_screen' and mark['model_evidence_status']=='context_unknown'
    assert '不完整' in mark['analysis_note'] and [latest,older]==before
    assert not reusable_quick_report(latest,latest['signature'],'TSLA','deepseek-flash',[e])


@pytest.mark.parametrize('duplicate',['input','label'])
def test_ambiguous_latest_evidence_or_label_does_not_borrow_old_model_point(duplicate):
    e=event();older=report(e,'older');latest=report(e,'ambiguous')
    if duplicate=='input':latest['evidence']['events'].append(copy.deepcopy(e))
    else:latest['result']['stock_impacts'].append(copy.deepcopy(latest['result']['stock_impacts'][0]))
    mark=attach([e],'TSLA',[latest,older])[0]['stock_impacts'][0]
    assert mark['basis']=='rule_screen' and mark['model_evidence_status']=='ambiguous_'+duplicate


def test_report_for_different_context_can_be_skipped_for_an_exact_matching_report():
    e=event();older=report(e,'exact');different=copy.deepcopy(e);different['source_id']='different-feed'
    latest=report(different,'different')
    mark=attach([e],'TSLA',[latest,older])[0]['stock_impacts'][0]
    assert mark['basis']=='model_excerpt' and mark['report_id']=='exact'


def test_no_report_does_not_invent_a_model_context_warning():
    mark=attach([event()],'TSLA',[])[0]['stock_impacts'][0]
    assert mark['basis']=='rule_screen' and mark['model_evidence_status']=='not_analyzed'
    assert '旧模型标签' not in mark['analysis_note']


@pytest.mark.asyncio
async def test_incomplete_new_input_is_stopped_before_model_call(tmp_path):
    from types import SimpleNamespace
    from marketpilot.news_intelligence import NewsIntelligence
    from marketpilot.storage import Store
    calls=[]
    async def complete(*args,**kwargs):calls.append(1);raise AssertionError('Incomplete input must not incur model costs')
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete)))
    async def events(symbol,**kwargs):return [{'event_id':'legacy-event','content_hash':'legacy-body','title':'Tesla earnings'}]
    ni.events=events
    with pytest.raises(ValueError,match='尚未调用模型'):await ni.quick('TSLA',[])
    assert calls==[] and ni.quick_active is None and ni.store.history('news_impact','TSLA')==[]
