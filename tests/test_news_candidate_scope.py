"""Stored target evidence must survive unrelated/repeated headline floods."""
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace

import pytest

from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


@pytest.fixture
def ni(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path),news=SimpleNamespace(terms={})))


def row(ni,title,url,scope,published,**fields):
    return ni.normalize({'title':title,'url':url,'published_at':published,**fields},
        {'id':scope+'-feed','name':'Synthetic source','scope':scope,'primary':fields.get('source_primary',False)},False)


def flood(ni,scope='AAPL',title_prefix='Apple operating update'):
    stamp=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat()
    ni.store.ingest_news([row(ni,f'{title_prefix} {i}',f'https://example.com/flood/{i}',scope,stamp) for i in range(2001)])


@pytest.mark.asyncio
async def test_older_target_not_hidden_by_global_2000_unrelated_limit(ni):
    past=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    target=row(ni,'Intel quarterly earnings release','https://example.com/target','INTC',past,source_primary=True)
    ni.store.ingest_news([target]);flood(ni)
    assert len(ni.store.news_intelligence_rows())==2000,'legacy diagnostic accessor remains bounded'
    events=await ni.merged_events('INTC')
    assert len(events)==1 and events[0]['event_id']==target['event_id']
    assert events[0]['published_at']==target['published_at']


@pytest.mark.asyncio
async def test_official_provenance_beyond_global_window_still_replaces_media(ni):
    now=datetime.now(timezone.utc);title='Intel quarterly earnings announcement'
    media=row(ni,title,'https://example.com/media','INTC',(now-timedelta(minutes=1)).isoformat(),excerpt='Media preview')
    official=row(ni,title,'https://example.com/issuer','INTC',(now-timedelta(days=3)).isoformat(),source_primary=True,excerpt='Issuer excerpt')
    official['retrieved_at']=(now-timedelta(days=4)).isoformat()
    ni.store.ingest_news([official,media]);flood(ni)
    event=(await ni.merged_events('INTC'))[0]
    assert event['url']==official['url'] and event['content_hash']==official['content_hash']
    assert event['published_at']==official['published_at'] and event['excerpt']=='Issuer excerpt'
    assert event['first_seen_at']==official['retrieved_at']
    assert {s['url'] for s in event['sources']}=={official['url'],media['url']}


@pytest.mark.asyncio
async def test_theme_and_live_config_filters_apply_before_any_global_cap(ni):
    past=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
    target=row(ni,'Specialsupplies production outlook','https://example.com/theme','OTHER',past)
    ni.store.ingest_news([target]);flood(ni);ni.config['terms']['INTC']=['specialsupplies']
    events=await ni.merged_events('INTC')
    assert len(events)==1 and events[0]['matched_scope']=='theme'
    ni.config['excluded']['INTC']=['specialsupplies']
    assert await ni.merged_events('INTC')==[], 'no stale cross-request matcher/result cache'


@pytest.mark.asyncio
async def test_duplicate_group_cannot_consume_all_raw_candidates(ni):
    now=datetime.now(timezone.utc)
    rows=[row(ni,'Intel repeated earnings headline',f'https://example.com/copy/{i}','INTC',(now-timedelta(minutes=1)).isoformat()) for i in range(2001)]
    distinct=row(ni,'Intel separate capital spending update','https://example.com/separate','INTC',(now-timedelta(days=1)).isoformat())
    ni.store.ingest_news([distinct,*rows])
    events=await ni.merged_events('INTC')
    assert len(events)==2
    assert distinct['event_id'] in {e['event_id'] for e in events}
    repeated=next(e for e in events if e['event_id']!=distinct['event_id'])
    assert len(repeated['sources'])==2001


@pytest.mark.asyncio
async def test_direct_social_material_wins_over_underlying_even_when_older(ni):
    now=datetime.now(timezone.utc)
    common={'evidence_kind':'social_post_excerpt','source_platform':'reddit','post_id':'abc123','user_material':True}
    own=row(ni,'User supplied leveraged ETF comment','https://www.reddit.com/r/stocks/comments/abc123/post','TSLL',None,**common)
    own.update(id='own-fixture',retrieved_at=(now-timedelta(days=1)).isoformat())
    underlying=row(ni,'User supplied Tesla comment','https://redd.it/abc123','TSLA',None,**common)
    underlying.update(id='underlying-fixture',retrieved_at=now.isoformat())
    ni.store.ingest_news([own,underlying]);flood(ni)
    events=await ni.merged_events('TSLL')
    assert len(events)==1 and events[0]['id']=='own-fixture'
    assert events[0]['matched_scope']=='company' and events[0]['user_material'] is True


@pytest.mark.asyncio
async def test_event_limit_still_applies_after_complete_matching(ni):
    stamp=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat()
    ni.store.ingest_news([row(ni,f'Intel distinct event {i}',f'https://example.com/intc/{i}','INTC',stamp) for i in range(130)])
    assert len(await ni.merged_events('INTC'))==120
