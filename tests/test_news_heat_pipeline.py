from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
import pytest
from marketpilot.service import Service

NOW=datetime.now(timezone.utc)
def iso(delta=0):return (NOW+timedelta(hours=delta)).isoformat()
def snapshot(version=3, symbol='AAPL', items=None, timestamp=None):
    return {'timestamp':timestamp or iso(), 'data':{'ticker':symbol,'pipeline_version':version,'items':items if items is not None else [item()]}}
def item(**fields):
    return {'id':'event','title':'Apple earnings report','matched_scope':'company','published_at':iso(-1),'sentiment':.5,**fields}
async def heat(rows):
    return await Service.news_heat(SimpleNamespace(store=SimpleNamespace(latest_by_ticker=lambda _:rows)))

@pytest.mark.asyncio
async def test_current_pipeline_is_included_and_legacy_stays_identifiable():
    result=await heat([snapshot(),snapshot(2,'NVDA',[item(id='nvidia',title='Nvidia earnings')])])
    row=result['data']['sectors'][0]
    assert row['news_count_24h']==2 and row['scored_count']==2
    assert result['data']['coverage']['pipeline_versions']=={'2':1,'3':1}
    assert result['data']['window_start'] and result['data']['window_end']

@pytest.mark.asyncio
async def test_time_window_uses_aware_instants_not_string_order_or_retrieval():
    # Same recent instant expressed with an offset near the window boundary.
    valid=(NOW-timedelta(hours=23)).astimezone(timezone(timedelta(hours=-12))).isoformat()
    rows=[item(published_at=valid),item(id='missing',published_at=None),
          item(id='future',published_at=iso(1)),item(id='naive',published_at=NOW.replace(tzinfo=None).isoformat()),
          item(id='old',published_at=iso(-25)),item(id='date',published_at=NOW.date().isoformat())]
    result=await heat([snapshot(items=rows)])
    assert result['data']['sectors'][0]['news_count_24h']==1
    assert result['data']['coverage']['unknown_publication']==3
    assert result['data']['coverage']['outside_window']==2

@pytest.mark.asyncio
async def test_bad_rows_unknown_versions_and_macro_scope_do_not_poison_current_data():
    rows=[None,7,item(),item(id='macro',matched_scope='macro'),item(id='theme',matched_scope='theme')]
    result=await heat([None,snapshot(items=rows),snapshot(99,'TSLA')])
    assert result['data']['sectors'][0]['news_count_24h']==1
    coverage=result['data']['coverage']
    assert coverage['invalid_entries']==2 and coverage['excluded_scope']==2 and coverage['unsupported_snapshots']==2
    assert result['status']=='partial'

@pytest.mark.asyncio
async def test_cross_version_duplicate_titles_count_once_and_conflicting_scores_stay_unknown():
    a=snapshot(2,'NVDA',[item(id='legacy16',title='Shared earnings report',sentiment=.2)])
    b=snapshot(3,'AAPL',[item(id='current24',title='Shared earnings report',sentiment=-.3)])
    one=await heat([a,b]);two=await heat([b,a])
    assert one['data']['sectors']==two['data']['sectors']
    row=one['data']['sectors'][0]
    assert row['news_count_24h']==1 and row['score'] is None and row['scored_count']==0
    assert one['data']['coverage']['conflicting_scores']==1

@pytest.mark.asyncio
@pytest.mark.parametrize('score',[True,float('inf'),float('nan'),2,None])
async def test_invalid_scores_do_not_become_sector_sentiment(score):
    result=await heat([snapshot(items=[item(sentiment=score)])])
    row=result['data']['sectors'][0]
    assert row['news_count_24h']==1 and row['scored_count']==0 and row['score'] is None

@pytest.mark.asyncio
async def test_old_snapshots_are_explicitly_stale_and_empty_store_is_pending():
    result=await heat([snapshot(timestamp=iso(-48))])
    assert result['status']=='stale' and result['data']['coverage']['stale_snapshots']==1
    assert (await heat([]))['status']=='pending'
