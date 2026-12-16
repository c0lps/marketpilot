import copy
from datetime import datetime, timezone, timedelta
import pytest
from marketpilot.news_impact_labels import screen,attach
from marketpilot.news_intelligence import QuickReport

def event(title,**kwargs):return {'event_id':'event-1','content_hash':'hash-1','title':title,'kind':'company','matched_scope':'company',
 'url':'https://example.com/news','source_id':'fixture','source_primary':False,'published_at':None,
 'time_precision':'timestamp' if kwargs.get('published_at') else 'unknown',
 'verification':'原始公告' if kwargs.get('source_primary') else '媒体线索 · 待核实',**kwargs}

@pytest.mark.parametrize('payload',[None,[],{'stock_impacts':None},{'stock_impacts':'bad'}])
def test_damaged_latest_payload_does_not_resurrect_old_model_label(payload):
 e=event('Tesla quarterly update')
 old={'id':'old','ticker':'TSLA','status':'completed','evidence':{'events':[copy.deepcopy(e)]},'result':{'stock_impacts':[{'event_id':'event-1','direction':'positive','magnitude':'high','reason':'仅用于验证历史标签不能冒充本次判断。','horizon':'一周'}]}}
 latest={**copy.deepcopy(old),'id':'latest','result':payload}
 original=copy.deepcopy([latest,old])
 mark=attach([e],'TSLA',[latest,old])[0]['stock_impacts'][0]
 assert mark['basis']=='rule_screen' and mark.get('report_id') is None
 assert [latest,old]==original

def test_multi_issuer_target_raise_is_not_intel_or_nvidia_signal():
 e=event('AMD Spikes 4% as Citi Lifts Target to $800; NVIDIA Ticks Up, Intel Slips')
 intel=screen(e,'INTC');nvidia=screen(e,'NVDA');amd=screen(e,'AMD')
 assert intel['direction']==nvidia['direction']=='uncertain'
 assert intel['magnitude']==nvidia['magnitude']=='low'
 assert amd['direction']=='positive' and amd['magnitude']=='low'

def test_target_raise_marks_only_the_named_subject():
    title='Citi raises Intel price target to $30, keeps NVIDIA and AMD neutral'
    assert screen(event(title),'INTC')['direction']=='positive'
    assert screen(event(title),'NVDA')['direction']=='uncertain'
    assert screen(event(title),'AMD')['direction']=='uncertain'

def test_downgrade_does_not_leak_across_comma_clauses():
    # The downgrade verb sits in AMD's clause; Intel/NVIDIA keep their own neutral clauses.
    title='JPMorgan downgrades AMD on valuation, reiterates Intel overweight, NVIDIA stays neutral'
    assert screen(event(title),'AMD')['direction']=='negative'
    assert screen(event(title),'INTC')['direction']=='uncertain'
    assert screen(event(title),'NVDA')['direction']=='uncertain'

def test_personal_wealth_comparison_and_speculation_are_distinct():
 assert screen(event('Elon Musk Is a Trillionaire Again Thanks to Tesla Rally'),'TSLA')['magnitude']=='low'
 assert screen(event('Stellantis vs. Tesla: Which Stock Is Better Buy?'),'TSLA')['magnitude']=='low'
 r=screen(event('Tesla and SpaceX surge: What says about a future merger?'),'TSLA')
 assert r['direction']=='uncertain' and r['magnitude']=='unknown'

def test_etf_is_underlying_association_not_multiplied_impact():
 r=screen(event('Tesla quarterly earnings guidance'),'TSLL')
 assert r['magnitude']=='high' and r['association']=='底层公司关联'
 assert '不把强度乘以杠杆' in r['reason'] and r['direction']=='uncertain'

def test_scheduled_releases_do_not_prejudge_surprise_or_stay_unreleased():
 future=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
 e=event('Fed interest rate decision',scheduled_at=future,importance='high',scope='macro')
 r=screen(e,'NVDA');assert r['direction']=='uncertain' and r['magnitude']=='high' and '尚未发布' in r['reason']
 e['actual']=1;assert '已取得发布值' in screen(e,'NVDA')['reason']
 assert screen(event('API Crude Oil Stock Change',scheduled_at=future),'AAPL')['magnitude']=='low'

def test_past_schedule_without_result_is_not_pretended_released():
 past=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat()
 r=screen(event('Fed interest rate decision',scheduled_at=past,importance='high',scope='macro'),'NVDA')
 assert r['direction']=='uncertain' and '结果未取得' in r['reason'] and '尚未发布' not in r['reason']

def test_date_precision_does_not_fabricate_release_time_and_zero_actual_counts():
 past=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat()
 r=screen(event('FOMC meeting ends',scheduled_at=past,importance='high',scope='macro',time_precision='date'),'NVDA')
 assert r['direction']=='uncertain' and '不编造发布时点' in r['reason'] and '尚未发布' not in r['reason']
 future=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
 zero=screen(event('Consumer Price Index',scheduled_at=future,importance='high',scope='macro',actual=0),'NVDA')
 assert '已取得发布值' in zero['reason'] and zero['direction']=='uncertain'

def test_macro_targets_prioritize_current_symbol_and_dedupe_to_21():
 from marketpilot.catalysts import impact_targets
 watched=[f'W{i}' for i in range(20)]
 targets=impact_targets({'scope':'macro'},'NVDA',watched)
 assert targets[0]=='NVDA' and len(targets)==21 and len(set(targets))==21
 dedup=impact_targets({'scope':'macro'},'NVDA',['NVDA',*[f'W{i}' for i in range(19)]])
 assert dedup[0]=='NVDA' and len(dedup)==20 and len(set(dedup))==20
 over=impact_targets({'scope':'macro'},'NVDA',[f'W{i}' for i in range(30)])
 assert len(over)==21 and over[0]=='NVDA'

def test_company_targets_still_filter_by_related_symbols():
 from marketpilot.catalysts import impact_targets
 watched=['NVDA','AAPL','MSFT','AMZN','TSLA']
 targets=impact_targets({'scope':'TSLA'},'TSLL',watched)
 assert targets==['TSLL','TSLA']
 assert impact_targets({'scope':'TSLA'},'NVDA',watched)==['TSLA']

def test_model_labels_require_matching_security_content_and_completed_report():
 e=event('Tesla quarterly earnings');point={'event_id':'event-1','direction':'mixed','magnitude':'high','reason':'收入和盈利渠道可能分化，需要核对共识。','horizon':'下一财报期'}
 report={'id':'report-1','ticker':'TSLA','status':'completed','evidence':{'events':[copy.deepcopy(e)]},'result':{'stock_impacts':[point]}}
 r=attach([copy.deepcopy(e)],'TSLA',[report])[0]['stock_impacts'][0]
 assert r['basis']=='model_excerpt' and r['report_id']=='report-1'
 changed=copy.deepcopy(e);changed['content_hash']='updated'
 assert attach([changed],'TSLA',[report])[0]['stock_impacts'][0]['basis']=='rule_screen'
 assert attach([copy.deepcopy(e)],'TSLL',[report])[0]['stock_impacts'][0]['basis']=='rule_screen'
 report['status']='failed';assert attach([e],'TSLA',[report])[0]['stock_impacts'][0]['basis']=='rule_screen'

def test_old_quick_report_is_compatible_and_grade_is_not_numeric_probability():
 r=QuickReport.model_validate({'summary':'旧报告','facts':[],'scenarios':[],'limitations':[]})
 assert r.stock_impacts==[]
 impact=screen(event('Nothing confirmed about company fundamentals'),'AAPL')
 assert impact['magnitude']=='unknown' and impact['confidence']=='low'
 assert 'probability' not in impact and 'price_change_pct' not in impact

@pytest.mark.parametrize('bad_payload',[
 None,'incomplete',{'stock_impacts':3},{'stock_impacts':['bad']},
 {'stock_impacts':[{'event_id':'event-1','direction':'positive','magnitude':'high','horizon':'一周'}]},
 {'stock_impacts':[{'event_id':'event-1','direction':'guaranteed','magnitude':'high','reason':'invalid','horizon':'一周'}]},
 {'stock_impacts':[{'event_id':'event-1','direction':['positive'],'magnitude':'high','reason':'invalid','horizon':'一周'}]},
])
def test_invalid_historical_point_keeps_event_readable(bad_payload):
 e=event('Tesla quarterly earnings')
 report={'id':'bad-report','ticker':'TSLA','status':'completed','evidence':{'events':[None,copy.deepcopy(e)]},'result':bad_payload}
 result=attach([e],'TSLA',[report])[0]
 assert result['event_id']=='event-1' and result['stock_impacts'][0]['basis']=='rule_screen'
 assert result['stock_impacts'][0]['direction']=='uncertain'

def test_anonymous_rumor_is_gated_to_verify_and_keeps_model_candidate():
 e=event('Anonymous forum predicts Tesla revenue growth',source_primary=False,published_at=None)
 point={'event_id':'event-1','direction':'positive','magnitude':'high','reason':'合成候选理由，仅用于规则门控验收。','horizon':'一周'}
 report={'id':'gate-report','ticker':'TSLA','status':'completed','evidence':{'events':[copy.deepcopy(e)]},'result':{'stock_impacts':[point]}}
 r=attach([e],'TSLA',[report])[0]['stock_impacts'][0]
 assert r['analysis_action']=='verify' and r['direction']=='uncertain'
 assert r['candidate_direction']=='positive' and r['candidate_reason']==point['reason'] and r['basis']=='model_excerpt'
 assert 'published_unknown' in r['analysis_flags'] and r['source_verified'] is False

def test_original_but_historical_material_is_archived_without_touching_time():
 e=event('Tesla quarterly update',source_primary=True,published_at='2023-01-01T00:00:00+00:00')
 r=attach([e],'TSLA',[])[0]['stock_impacts'][0]
 assert r['analysis_action']=='archive' and r['direction']=='uncertain'
 assert '7天' in r['analysis_note'] and '不是投资有效性结论' in r['analysis_note']
 assert e['published_at']=='2023-01-01T00:00:00+00:00' and e['stock_impacts'][0]['analysis_action']=='archive'

def test_gate_never_borrows_first_seen_or_retrieval_time_and_flags_bad_times():
 stamp=datetime.now(timezone.utc).isoformat()
 e=event('Tesla quarterly update',source_primary=True,first_seen_at=stamp,retrieved_at=stamp)
 r=attach([e],'TSLA',[])[0]['stock_impacts'][0]
 assert r['analysis_action']=='verify' and 'published_unknown' in r['analysis_flags'] and e.get('published_at') is None
 future=event('Tesla quarterly update',source_primary=True,published_at=(datetime.now(timezone.utc)+timedelta(days=3)).isoformat())
 rf=attach([future],'TSLA',[])[0]['stock_impacts'][0]
 assert rf['analysis_action']=='verify' and 'published_future' in rf['analysis_flags'] and rf['direction']=='uncertain'
 bad=event('Tesla quarterly update',source_primary=True,published_at='not-a-date')
 assert 'published_invalid' in attach([bad],'TSLA',[])[0]['stock_impacts'][0]['analysis_flags']

def test_fresh_primary_disclosure_stays_conditional_and_never_auto_deep_research():
 fresh=datetime.now(timezone.utc).isoformat()
 rule=attach([event('Tesla official deliveries update',source_primary=True,published_at=fresh)],'TSLA',[])[0]['stock_impacts'][0]
 assert rule['analysis_action']=='watch' and rule['direction']=='uncertain' and rule['source_verified'] is False
 assert '不等于独立事实核验' in rule['analysis_note']
 e=event('Tesla official deliveries update',source_primary=True,published_at=fresh)
 point={'event_id':'event-1','direction':'positive','magnitude':'high','reason':'合成模型候选理由，仅用于门控验收测试。','horizon':'一周'}
 report={'id':'fresh-report','ticker':'TSLA','status':'completed','evidence':{'events':[copy.deepcopy(e)]},'result':{'stock_impacts':[point]}}
 r=attach([e],'TSLA',[report])[0]['stock_impacts'][0]
 assert r['direction']=='positive' and r['candidate_direction']=='positive'
 assert r['analysis_action']=='deep_research_candidate' and '不自动触发' in r['analysis_note']

def test_comparison_role_and_etf_keep_association_boundaries():
 fresh=datetime.now(timezone.utc).isoformat()
 e=event('Stellantis vs. Tesla: Which Stock Is Better Buy?',source_primary=True,published_at=fresh)
 point={'event_id':'event-1','direction':'positive','magnitude':'high','reason':'比较报道中的观点，需要先核对研究主体归属。','horizon':'一周'}
 report={'id':'compare-report','ticker':'TSLA','status':'completed','evidence':{'events':[copy.deepcopy(e)]},'result':{'stock_impacts':[point]}}
 r=attach([e],'TSLA',[report])[0]['stock_impacts'][0]
 assert r['analysis_action']=='verify' and r['direction']=='uncertain' and r['candidate_direction']=='positive'
 etf=attach([event('Tesla quarterly earnings guidance',source_primary=True,published_at=fresh)],'TSLL',[])[0]['stock_impacts'][0]
 assert etf['association']=='底层公司关联' and etf['direction']=='uncertain' and '杠杆' in etf['analysis_note']

def test_gate_is_idempotent_and_leaves_report_and_rule_labels_untouched():
 title='Citi raises Intel price target to $30'
 e=event(title);report={'id':'idem-report','ticker':'INTC','status':'completed','evidence':{'events':[copy.deepcopy(e)]},'result':{'stock_impacts':[]}}
 frozen=copy.deepcopy(report)
 first=attach([e],'INTC',[report])[0]['stock_impacts'][0]
 second=attach([e],'INTC',[report])[0]['stock_impacts'][0]
 assert first==second and report==frozen
 assert screen(event(title),'INTC')['direction']=='positive'
 assert first['basis']=='rule_screen' and first['candidate_direction']=='positive' and first['analysis_action']=='verify'

@pytest.mark.asyncio
async def test_inbox_impact_symbols_returns_independent_per_ticker_marks(monkeypatch):
 from types import SimpleNamespace
 from marketpilot import workstation as module
 def impact(ticker,direction,magnitude,reason):
  return {'ticker':ticker,'event_id':'ev-1','direction':direction,'magnitude':magnitude,'reason':reason,'horizon':'当日','basis':'rule_screen'}
 async def events(stock):
  table={'INTC':('uncertain','low','主要复述已发生的行情，不能据此判断后续涨跌。'),
         'NVDA':('uncertain','low','主要复述已发生的行情，不能据此判断后续涨跌。'),
         'TSLA':('uncertain','unknown','缺少可核实的经营事实，尚不能判断方向和程度。'),
         'TSLL':('uncertain','unknown','缺少可核实的经营事实，尚不能判断方向和程度。')}
  direction,magnitude,reason=table[stock]
  return [{'event_id':'ev-1','title':'AMD price target raised; NVIDIA ticks up; Intel slips','published_at':'2026-10-06T12:00:00+00:00','first_seen_at':'2026-10-06T11:00:00+00:00','tracking':{'saved':stock=='NVDA'},'stock_impacts':[impact(stock,direction,magnitude,reason)]}]
 ni=SimpleNamespace(config={'watchlist':['NVDA']},events=events)
 monkeypatch.setattr(module,'service',lambda:SimpleNamespace(news_intelligence=ni))
 result=await module.inbox(symbol='all',impact_symbols='NVDA,INTC,TSLA,TSLL')
 ev=result['events'][0]
 assert ev['related_symbols']==['NVDA','INTC','TSLA','TSLL']
 marks={p['ticker']:(p['direction'],p['magnitude'],p['reason']) for p in ev['stock_impacts']}
 assert set(marks)=={'NVDA','INTC','TSLA','TSLL'}
 assert marks['INTC'][0]=='uncertain' and marks['NVDA'][0]=='uncertain'
 assert result['watchlist']==['NVDA','INTC','TSLA','TSLL']
 assert ev['tracking']['saved'] is True and ev['tracking_by_symbol']['NVDA']['saved'] is True
 assert ev['published_at']=='2026-10-06T12:00:00+00:00'
