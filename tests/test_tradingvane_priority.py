"""Regression examples from the read-only UI audit; no external/model calls."""
import asyncio
import importlib.util
import os
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from marketpilot.instruments import profile, validate_question
from marketpilot.news_admission import rejection_reason
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store
from marketpilot.workspace import Workspace
from marketpilot.models import now, envelope


@pytest.mark.parametrize('title,url', [
    ('TSLL 261218C00012000 Interactive Stock Chart', 'https://example.org/chart'),
    ('TSLL Stock Price, News, Quote & History', 'https://example.org/page'),
    ('TSLL quote', 'https://finance.yahoo.com/quote/TSLL261218C00012000/'),
    ('Convert TSLL tokenized ETF to EUR', 'https://example.org/convert'),
])
def test_utility_pages_are_not_news(title, url):
    assert rejection_reason({'title': title, 'url': url})


@pytest.mark.parametrize('title', [
    'Tesla stock price falls after delivery guidance',
    'Tesla reports quarterly earnings and revises outlook',
    'ETF investors react to interest rate decision',
])
def test_market_reporting_not_rejected_as_utility(title):
    assert rejection_reason({'title': title, 'url': 'https://example.org/news/story'}) is None


@pytest.mark.asyncio
async def test_historical_utility_rows_are_excluded_without_deletion(tmp_path):
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))
    source={'id':'fixture','name':'fixture','scope':'TSLL'}
    good=ni.normalize({'title':'TSLL reacts to Tesla delivery update','url':'https://example.org/news','published_at':now()},source,False)
    old={**good,'id':'old','event_id':'old','title':'TSLL Interactive Stock Chart','url':'https://example.org/chart'}
    ni.store.ingest_news([good,old])
    assert [e['event_id'] for e in await ni.events('TSLL')]==[good['event_id']]
    assert len(ni.store.news_intelligence_rows())==2
    assert ni.normalize(old,source,False) is None


@pytest.mark.asyncio
async def test_filtered_source_is_not_fetch_failure_and_old_health_expires(tmp_path):
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))
    async def fetch():return [{'title':'TSLL Interactive Stock Chart','url':'https://example.org/chart'}]
    await ni.collect_one({'id':'fixture','name':'fixture','scope':'TSLL'},fetch)
    assert ni.health['fixture']['status']=='filtered' and ni.health['fixture']['rejected']==1
    old={'id':'yahoo-search:TSLL','status':'ok','last_success':(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()}
    ni.health[old['id']]=old
    view=await ni.view('TSLL')
    assert next(s for s in view['sources'] if s['id']==old['id'])['status']=='stale'
    assert view['collection']['usable_sources']==0 and view['collection']['status']=='degraded'
    assert old['status']=='ok'  # computed view does not rewrite persisted observations


@pytest.mark.asyncio
async def test_etf_collects_underlying_and_associates_original_event(tmp_path):
    calls=[]
    async def yahoo(symbol):calls.append(symbol);return []
    async def rss(symbol,google=False):return []
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),news=SimpleNamespace(yahoo=yahoo,rss=rss)))
    ni.config['watchlist']=['TSLL'];ni.config['sources']=[]
    await ni.collect_due(force_symbol='TSLL')
    assert set(calls)=={'TSLL','TSLA'}
    event=ni.normalize({'title':'Tesla reports delivery update','url':'https://ir.tesla.com/press-release/fixture','published_at':now()}, {'id':'tsla-ir','name':'Tesla IR','scope':'TSLA','primary':True},False)
    ni.store.ingest_news([event])
    events=await ni.events('TSLL')
    assert events[0]['matched_scope']=='underlying' and 'TSLA' in events[0]['association_note']
    assert profile('TSLL')['asset_type']=='etf' and profile('ZZZZ')['asset_type']=='unknown'


def test_question_mismatch_and_explicit_comparison():
    for question in ['研究 Tesla 盈利质量','分析 Telsa 财报','分析特斯拉交付']:
        with pytest.raises(ValueError,match='研究对象冲突'):validate_question('AAPL',question)
    assert validate_question('AAPL','比较 AAPL 与 Tesla 的盈利风险')
    assert validate_question('TSLL','分析 Tesla 对底层标的的影响')['underlying']=='TSLA'
    assert validate_question('TSLA','分析趋势、RSI 与 EBITDA 风险')


def test_official_bank_approval_not_assumed_macro_exposure(tmp_path):
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))
    source={'id':'fed','scope':'macro','primary':True,'name':'Fed'}
    approval=ni.normalize({'title':'Federal Reserve Board approves application by Example Bank','url':'https://www.federalreserve.gov/newsevents/pressreleases/orders.htm'},source,False)
    gdp=ni.normalize({'title':'Gross domestic product third quarter release','url':'https://www.bea.gov/news/gdp'},source,False)
    assert ni.matches(approval,'TSLL') is None
    assert ni.matches(gdp,'TSLL')=='macro'


@pytest.mark.asyncio
async def test_mismatch_rejected_before_job_or_worker_creation(tmp_path):
    workspace=Workspace(SimpleNamespace(store=Store(tmp_path)))
    with pytest.raises(ValueError,match='研究对象冲突'):
        await workspace.start('dexter','AAPL','研究 Tesla 财报')
    assert not workspace.jobs and not workspace.workers


@pytest.mark.asyncio
async def test_fallback_engine_and_gaps_survive_history_restore(tmp_path,monkeypatch):
    from marketpilot import workspace as module
    async def quote(symbol):return envelope({'price':100},'fixture')
    async def history(symbol):return envelope({'bars':[]},'fixture')
    async def evidence(symbol,ids):return {'events':[],'missing':['共识未接入']}
    async def deep(*args):return envelope({'answer':'fixture','analysis_engine':'MarketPilot evidence reasoning'},'fixture','unknown','partial')
    service=SimpleNamespace(store=Store(tmp_path),quote=quote,history=history,llm=object(),news_intelligence=SimpleNamespace(research_evidence=evidence,evidence_deep=deep))
    w=Workspace(service);monkeypatch.setattr(w,'integrations',lambda:{'dexter':{'available':True}})
    monkeypatch.setattr(module,'setting',lambda name:'')
    task=await w.start('dexter','TSLL','分析 Tesla 事件',news_request={'event_ids':[]})
    await w.workers[task['id']]
    row=w.list()[0]
    assert row['engine']=='dexter' and row['actual_engine']=='MarketPilot evidence reasoning'
    assert row['fallback'] and row['evidence_status']=='limited' and '共识未接入' in row['evidence_limitations']
    assert 'result' not in row
    restored=Workspace(service);await restored.restore()
    assert restored.list()[0]['actual_engine']==row['actual_engine']


def test_legacy_mismatch_is_flagged_without_rewriting_original(tmp_path):
    w=Workspace(SimpleNamespace(store=Store(tmp_path)))
    job={'id':'legacy','kind':'dexter','engine':'dexter','ticker':'AAPL','question':'研究 Tesla 财报','status':'completed','created_at':now(),'result':envelope({'answer':'original'},'fixture')}
    result=w.view(job,False)
    assert result['evidence_status']=='limited' and result['actual_engine']=='not_recorded'
    assert job['result']['data']['answer']=='original' and 'evidence_status' not in job


def test_build_publishes_index_last_and_retains_recent_old_assets(tmp_path,monkeypatch):
    spec=importlib.util.spec_from_file_location('build_frontend',Path(__file__).parents[1]/'scripts/build_frontend.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    stage=tmp_path/'stage';target=tmp_path/'dist'
    (stage/'assets').mkdir(parents=True);(target/'assets').mkdir(parents=True)
    (stage/'index.html').write_text('new');(stage/'assets/new.js').write_text('new module')
    (target/'index.html').write_text('old');(target/'assets/old.js').write_text('old module')
    expired=target/'assets/expired.js';expired.write_text('expired');os.utime(expired,(time.time()-4*86400,)*2)
    order=[];replace=module.os.replace
    def observe(source,destination):order.append(Path(destination));replace(source,destination)
    monkeypatch.setattr(module.os,'replace',observe)
    module.publish(stage,target)
    assert [path.name for path in order if path.is_relative_to(target)][-1]=='index.html' and not expired.exists()
    import gzip
    assert gzip.decompress((target.parent/'.retained-assets/assets/old.js.gz').read_bytes())==b'old module'
    assert (target/'index.html').read_text()=='new'
    with pytest.raises(ValueError):module.publish(tmp_path/'missing',target)
    assert (target/'index.html').read_text()=='new'
