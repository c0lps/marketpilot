"""Broken source rows must not erase good evidence or invent publication time."""
import copy
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import pytest
from marketpilot.models import now
from marketpilot.storage import Store
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.adapters.news import NewsAdapter

SOURCE = {'id':'fixture', 'name':'Fixture', 'scope':'TSLA'}

@pytest.fixture
def ni(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))

@pytest.mark.asyncio
async def test_malformed_rows_are_isolated_and_partial_does_not_auto_analyze(ni):
    rows = [None, 7, {'title':{}, 'url':'https://example.com/bad'},
            {'title':'Tesla bad excerpt','url':'https://example.com/bad2','excerpt':[]},
            {'title':'Tesla earnings','url':'https://example.com/good','published_at':now()},
            {'title':'Tesla stock quote','url':'https://example.com/quote/TSLA'}]
    original=copy.deepcopy(rows)
    async def fetch(): return rows
    async def forbidden(*a): raise AssertionError('partial source must not schedule')
    ni.maybe_auto_quick=forbidden
    await ni.collect_one(SOURCE,fetch)
    assert ni.health['fixture']['status']=='partial'
    assert ni.health['fixture']['received']==1
    assert ni.health['fixture']['invalid_entries']==4
    assert ni.health['fixture']['rejected']==1
    assert len(ni.store.news_intelligence_rows())==1
    assert rows==original

@pytest.mark.asyncio
async def test_all_bad_retains_existing_evidence_and_previous_success(ni):
    async def good(): return [{'title':'Tesla earnings','url':'https://example.com/good'}]
    await ni.collect_one(SOURCE,good)
    success=ni.health['fixture']['last_success']
    async def bad(): return [None, {'title':[], 'url':'https://example.com/bad'}]
    await ni.collect_one(SOURCE,bad)
    assert ni.health['fixture']['status']=='unavailable'
    assert ni.health['fixture']['invalid_entries']==2
    assert ni.health['fixture']['last_success']==success
    assert len(ni.store.news_intelligence_rows())==1

@pytest.mark.parametrize('raw',['Mon, 19 Oct 2020 08:00:00','Mon, 19 Oct 2020 08:00:00 -0000','2026-10-19T08:00:00','2026-10-19',None,True,{},'2099-01-01T00:00:00Z'])
def test_unknown_dates_never_become_realtime(ni,raw):
    row=ni.normalize({'title':'Tesla update','url':'https://example.com/a','published_at':raw},SOURCE,False)
    assert row['published_at'] is None and row['time_precision']=='unknown' and row['backfill']

def test_partial_source_expires_and_counts_as_partially_usable(ni):
    old=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    assert ni.source_state({'status':'partial','last_success':old},'fixture')['status']=='stale'

@pytest.mark.asyncio
async def test_partial_source_view_is_not_healthy_or_empty(ni):
    ni.health['yahoo-rss:TSLA']={'status':'partial','last_success':now(),'received':1,'invalid_entries':1}
    data=await ni.view('TSLA')
    assert data['collection']['status']=='partial'
    assert data['collection']['usable_sources']==1

@pytest.mark.asyncio
async def test_public_rss_keeps_unknown_time_and_isolates_bad_entry(ni,monkeypatch):
    from marketpilot import news_intelligence as module
    raw='Mon, 19 Oct 2020 08:00:00'
    entries=[{'title':'Tesla update','link':'https://example.com/a','published':raw,'summary':'<p>evidence</p>'},
             {'title':'Tesla broken','link':'https://example.com/b','summary':{}},
             {'title':'Tesla offset','link':'https://example.com/c','published':'Mon, 19 Oct 2020 08:00:00 +0800'}]
    monkeypatch.setattr(module.feedparser,'parse',lambda _:SimpleNamespace(entries=entries))
    async def get(*a,**k): return SimpleNamespace(content=b'fixture')
    ni.service.http=SimpleNamespace(get=get)
    rows=await ni.rss({'url':'https://example.com/feed'})
    assert len(rows)==2 and rows.invalid_count==1
    assert rows[0]['published_at'] is None and rows[0]['published_at_raw']==raw
    assert rows[1]['published_at']=='2020-10-19T00:00:00+00:00'

@pytest.mark.asyncio
async def test_yahoo_bad_row_and_epoch_do_not_destroy_batch():
    payload={'quotes':[None,{'symbol':'TSLA','shortname':[]}], 'news':[
        {'title':'Tesla update','link':'https://example.com/a','providerPublishTime':1780000000},
        None, {'title':7,'link':'https://example.com/b'},
        {'title':'Tesla unknown','link':'https://example.com/c','providerPublishTime':True},
        {'title':'Tesla huge date','link':'https://example.com/d','providerPublishTime':10**30}]}
    async def get(*a,**k): return SimpleNamespace(json=lambda:payload)
    rows=await NewsAdapter(SimpleNamespace(get=get)).yahoo('TSLA')
    assert len(rows)==3 and rows.invalid_count==2
    assert rows[0]['published_at'] is not None
    assert all(r['published_at'] is None for r in rows[1:])

@pytest.mark.asyncio
async def test_company_rss_keeps_naive_and_missing_dates(monkeypatch):
    from marketpilot.adapters import news as module
    entries=[{'title':'Tesla update','link':'https://example.com/a','published':'Mon, 19 Oct 2020 08:00:00'},
             {'title':'Tesla missing','link':'https://example.com/b'},
             {'title':[], 'link':'https://example.com/bad'}]
    monkeypatch.setattr(module.feedparser,'parse',lambda _:SimpleNamespace(entries=entries))
    async def get(*a,**k): return SimpleNamespace(content=b'fixture')
    rows=await NewsAdapter(SimpleNamespace(get=get)).rss('TSLA',True)
    assert len(rows)==2 and rows.invalid_count==1
    assert all(r['published_at'] is None for r in rows)

@pytest.mark.asyncio
async def test_adapter_fetch_handles_unknown_date_and_partial_errors(monkeypatch):
    adapter=NewsAdapter(None)
    async def good(*a): return [{'title':'Tesla news','url':'https://example.com/a','published_at':None}]
    async def bad(*a): raise ValueError('fixture')
    adapter.yahoo=good; adapter.rss=bad; adapter.finnhub=good
    result=await adapter.fetch('TSLA')
    assert result['status']=='partial' and len(result['data']['items'])==1

@pytest.mark.asyncio
async def test_adapter_invalid_count_reaches_collector_and_utility_filter_is_distinct(ni):
    from marketpilot.news_ingestion import NewsBatch
    rows=NewsBatch();rows.invalid_count=2
    rows.append({'title':'Tesla earnings','url':'https://example.com/good'})
    async def fetch():return rows
    await ni.collect_one(SOURCE,fetch)
    assert ni.health['fixture']['status']=='partial' and ni.health['fixture']['invalid_entries']==2
    async def utilities():return [{'title':'Tesla quote','url':'https://example.com/quote/TSLA'}]
    await ni.collect_one(SOURCE,utilities)
    assert ni.health['fixture']['status']=='filtered' and ni.health['fixture']['invalid_entries']==0

@pytest.mark.parametrize('raw',[10**500,float('inf'),float('nan'),True,'1780000000','2099-01-01T00:00:00Z'])
def test_bad_publication_scalars_stay_unknown(raw):
    from marketpilot.news_ingestion import publication_time,publication_raw
    assert publication_time(raw,epoch=not isinstance(raw,str)) is None
    if not isinstance(raw,str):assert publication_raw(raw) is None

@pytest.mark.asyncio
async def test_finnhub_malformed_article_does_not_erase_valid_rows(monkeypatch):
    from marketpilot.adapters import news as module
    monkeypatch.setattr(module,'setting',lambda _: 'fixture')
    payload=[None, {'headline':[], 'url':'https://example.com/bad'},
             {'headline':'Tesla earnings','url':'https://example.com/good','datetime':1780000000},
             {'headline':'Tesla unknown','url':'https://example.com/unknown','datetime':None}]
    async def get(*a,**k):return SimpleNamespace(json=lambda:payload)
    rows=await NewsAdapter(SimpleNamespace(get=get)).finnhub('TSLA')
    assert len(rows)==2 and rows.invalid_count==2
    assert rows[0]['published_at'] is not None and rows[1]['published_at'] is None

@pytest.mark.asyncio
async def test_news_heat_does_not_treat_undated_as_last_24h():
    from marketpilot.service import Service
    store=SimpleNamespace(latest_by_ticker=lambda _:[{'data':{'pipeline_version':2,'ticker':'TSLA','items':[
        {'id':'unknown','published_at':None,'sentiment':.9},
        {'id':'known','published_at':now(),'sentiment':.1}]}}])
    result=await Service.news_heat(SimpleNamespace(store=store))
    assert result['data']['sectors'][0]['news_count_24h']==1
    assert result['data']['sectors'][0]['score']==.1

@pytest.mark.asyncio
async def test_duplicate_event_promotes_available_partial_source_but_never_full_ok(ni):
    first=ni.normalize({'title':'Tesla earnings','url':'https://example.com/first'},SOURCE,False)
    second=ni.normalize({'title':'Tesla earnings','url':'https://example.com/second'},{**SOURCE,'id':'partial'},False)
    # More recently seen unavailable evidence may lead grouping; order must not
    # hide the valid partial source of the same event.
    first['retrieved_at']=now()
    second['retrieved_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
    ni.store.ingest_news([first,second])
    ni.health['fixture']={'status':'unavailable'}
    ni.health['partial']={'status':'partial','last_success':now(),'received':1}
    events=await ni.events('TSLA')
    assert len(events)==1 and events[0]['source_status']=='partial'

    ni.health['fixture']={'status':'ok','last_success':now()}
    assert (await ni.events('TSLA'))[0]['source_status']=='ok'
