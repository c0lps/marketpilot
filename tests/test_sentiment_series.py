from datetime import datetime,timezone,timedelta
def sentiment_series(*args):
    from marketpilot.analytics.news_metrics import sentiment_series as implementation
    return implementation(*args)

NOW=datetime.now(timezone.utc)
def sample(hours=0,score=.2,version=3,**fields):
    return {'timestamp':(NOW+timedelta(hours=hours)).isoformat(),'data':{'pipeline_version':version,'sentiment':{'status':'ok','score':score}},**fields}

def test_series_excludes_incompatible_invalid_and_future_points():
    rows=[sample(-3,.1),sample(-2,.9,2),sample(1,.3),sample(-1,True),None,
          sample(-1,float('nan')),sample(-200,.1),sample(-1,.4,timestamp='2026-10-19T00:00:00')]
    current=sample(0,.2)
    result=sentiment_series(rows,current,NOW)
    assert [p['score'] for p in result['trend_7d']]==[.1,.2]
    assert result['trend_24h']==result['trend_7d']
    assert result['trend_coverage']['excluded_points']==6
    assert result['trend_coverage']['incompatible_points']==1

def test_series_sorts_instants_and_collapses_same_timestamp_conflicts():
    first=sample(-2,.1);second=sample(-1,.3)
    first['timestamp']=(NOW-timedelta(hours=2)).astimezone(timezone(timedelta(hours=14))).isoformat()
    second['timestamp']=(NOW-timedelta(hours=1)).astimezone(timezone(timedelta(hours=-12))).isoformat()
    result=sentiment_series([second,first,second],sample(0,.5),NOW)
    assert [p['score'] for p in result['trend_7d']]==[.1,.3,.5]
    conflict={**second,'data':{'pipeline_version':3,'sentiment':{'status':'ok','score':-.2}}}
    result=sentiment_series([first,second,conflict],sample(0,.5),NOW)
    assert [p['score'] for p in result['trend_7d']]==[.1,.5]
    assert result['trend_coverage']['conflicting_times']==1

def test_failed_or_disabled_score_is_not_a_current_observation():
    current=sample();current['data']['sentiment']['status']='disabled'
    result=sentiment_series([sample(-48,.1)],current,NOW)
    assert result['trend_24h']==[] and len(result['trend_7d'])==1
    assert result['trend_coverage']['excluded_points']==1


import pytest
@pytest.mark.asyncio
async def test_live_sentiment_pipeline_does_not_mix_legacy_scope_into_trend():
    from types import SimpleNamespace
    from marketpilot.service import Service
    service=object.__new__(Service)
    histories=[sample(-3,.1),sample(-2,.9,2)]
    service.store=SimpleNamespace(put=lambda *a:None,history=lambda *a:histories,save=lambda *a:None)
    async def events(symbol):
        return [{'event_id':'id','title':'Apple earnings','url':'https://example.com/a',
                 'source':'fixture','published_at':NOW.isoformat(),'matched_scope':'company'}]
    async def score(items):return {'status':'ok','score':.2,'items':items}
    async def cached(items):return None
    service.news_intelligence=SimpleNamespace(events=events)
    service.finbert=SimpleNamespace(score=score);service.llm=SimpleNamespace(cached_summary=cached)
    result=await service._news_full('AAPL')
    assert [p['score'] for p in result['data']['trend_7d']]==[.1,.2]
