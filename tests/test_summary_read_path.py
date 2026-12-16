"""Actual summary route: same display data, no per-event metadata/report walks."""
import copy,json,time
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace

import httpx
import pytest

from marketpilot.news_intelligence import NewsIntelligence,PRESETS
from marketpilot.storage import Store
from marketpilot.workspace import Workspace


@pytest.fixture
def context(tmp_path):
    store=Store(tmp_path);service=SimpleNamespace(store=store);ni=NewsIntelligence(service);service.news_intelligence=ni
    w=Workspace(service);stamp=datetime.now(timezone.utc)
    rows=[]
    for i in range(130):
        event=ni.normalize({'title':f'Tesla earnings release {i}','url':f'https://example.com/{i}',
            'published_at':(stamp-timedelta(minutes=i)).isoformat()},
            {'id':'yahoo-search:TSLA','name':'Synthetic feed','scope':'TSLA','primary':False},False)
        rows.append(event);store.put('event-state:TSLA:'+event['event_id'],{'saved':True,'notes':'synthetic tracking'},time.time())
    store.ingest_news(rows)
    for key in ['yahoo-search:TSLA','yahoo-rss:TSLA','google-rss:TSLA',*[s['id'] for s in PRESETS]]:
        store.put('news-source-health:'+key,{'id':key,'status':'ok','last_success':stamp.isoformat()},time.time())
    for i in range(110):
        w.jobs[str(i)]={'id':str(i),'ticker':'TSLA' if i%3==0 else 'AAPL','status':'completed',
            'created_at':(stamp-timedelta(minutes=i)).isoformat(),'finished_at':stamp.isoformat(),
            'question':'Synthetic question','news_request':{'event_ids':[]} if i%2==0 else None,
            'result':{'data':{'analysis_engine':'MarketPilot evidence reasoning','structured':{'summary':'Fixture','limitations':[]}}},'evidence':[]}
    return ni,w


async def get_summary(ni,w,monkeypatch):
    from marketpilot import app as module
    monkeypatch.setattr(module,'service',ni.service);monkeypatch.setattr(module,'workspace',w)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver',trust_env=False) as client:
        response=await client.get('/api/intelligence/TSLA?view=summary')
        assert response.status_code==200
        return response.json()


@pytest.mark.asyncio
async def test_summary_keeps_full_merge_cap_lead_collection_and_deep_status(context,monkeypatch):
    ni,w=context
    full=await ni.view('TSLA')
    deep=next(j for j in w.list() if j['ticker']=='TSLA' and j.get('news_request'))
    result=await get_summary(ni,w,monkeypatch)
    assert result['event_count']==len(full['events'])==120
    assert result['lead']=={k:full['events'][0].get(k) for k in ('event_id','title','published_at','first_seen_at')}
    assert result['collection']==full['collection'] and result['instrument']==full['instrument']
    assert result['deep']=={k:deep.get(k) for k in ('id','ticker','status','actual_engine','fallback')}
    assert set(result)=={'ticker','instrument','collection','event_count','lead','deep','served_at'}


@pytest.mark.asyncio
async def test_summary_never_hydrates_event_tracking_or_labels(context,monkeypatch):
    ni,w=context
    async def forbidden(*args,**kwargs):raise AssertionError('summary does not render event metadata')
    monkeypatch.setattr(ni,'hydrate_events',forbidden)
    result=await get_summary(ni,w,monkeypatch)
    assert result['event_count']==120


@pytest.mark.asyncio
async def test_summary_never_builds_full_workspace_views(context,monkeypatch):
    ni,w=context
    def forbidden(*args,**kwargs):raise AssertionError('no report/evidence processing in summary')
    monkeypatch.setattr(w,'view',forbidden)
    result=await get_summary(ni,w,monkeypatch)
    assert result['deep']=={'id':'0','ticker':'TSLA','status':'completed','actual_engine':'MarketPilot evidence reasoning','fallback':True}


@pytest.mark.asyncio
async def test_cold_summary_uses_one_source_health_batch_and_no_tracking_keys(context,monkeypatch):
    ni,w=context;batches=[];singles=[];get=ni.store.get;mget=ni.store.mget
    def counted_get(key):singles.append(key);return get(key)
    def counted_mget(keys):
        keys=list(keys);batches.append(keys);return mget(keys)
    monkeypatch.setattr(ni.store,'get',counted_get);monkeypatch.setattr(ni.store,'mget',counted_mget)
    await get_summary(ni,w,monkeypatch)
    assert not any(k.startswith('event-state:') for keys in batches for k in keys)
    assert not any(k.startswith('news-source-health:') for k in singles)
    assert len([keys for keys in batches if keys and all(k.startswith('news-source-health:') for k in keys)])==1


def test_latest_news_projection_preserves_global_hundred_task_window(context):
    _,w=context;reference=w.list()
    # An older matching job outside the global 100 must not reappear just
    # because the optimization filters the ticker before applying the cap.
    for j in w.jobs.values():j['news_request']=None
    w.jobs['108']['news_request']={'event_ids':[]};w.jobs['108']['ticker']='TSLA'
    assert w.news_summary('TSLA') is None


@pytest.mark.asyncio
async def test_summary_still_applies_seven_day_filter_and_unknown_time_fallback(context,monkeypatch):
    ni,w=context
    # A frozen merged set tests the existing route's filter; the actual
    # merge/order/120 cap are covered by the preceding real-store case.
    original=await ni.merged_events('TSLA')
    rows=[{**original[0],'event_id':'old','title':'old','published_at':(datetime.now(timezone.utc)-timedelta(days=10)).isoformat(),'first_seen_at':datetime.now(timezone.utc).isoformat()},
          {**original[1],'event_id':'undated','title':'Unknown publication','published_at':None,'first_seen_at':datetime.now(timezone.utc).isoformat()}]
    async def merged(symbol):assert symbol=='TSLA';return copy.deepcopy(rows)
    monkeypatch.setattr(ni,'merged_events',merged)
    result=await get_summary(ni,w,monkeypatch)
    assert result['event_count']==1 and result['lead']['event_id']=='undated' and result['lead']['published_at'] is None
