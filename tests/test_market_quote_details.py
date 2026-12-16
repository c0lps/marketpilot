"""Yahoo optional quote detail validation, including pre-fix persisted caches."""
import copy
import math
import time

import pytest
from marketpilot.adapters.market_sentiment import parse_quote, quote_sparkline
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store


def payload(**values):
    meta={'regularMarketPrice':4.075,'regularMarketTime':1792436393,'previousClose':4.07,
          'regularMarketDayHigh':0,'regularMarketDayLow':0,'regularMarketOpen':None,'regularMarketVolume':0}
    meta.update(values)
    return {'chart':{'result':[{'meta':meta,'timestamp':[1792436300,1792436360],
                              'indicators':{'quote':[{'close':[4.06,4.08]}]}}]}}


def test_nonzero_quote_does_not_report_an_all_zero_day_range():
    source=payload();before=copy.deepcopy(source);q=parse_quote(source,'^IRX')
    assert q['data']['value']==4.075 and q['data']['previous_close']==4.07
    assert q['data']['day_high'] is None and q['data']['day_low'] is None
    assert q['data']['volume']==0
    assert q['timestamp']=='2026-10-19T18:59:53+00:00'
    assert source==before


@pytest.mark.parametrize('bad',[True,False,'0',[],{},math.nan,math.inf,-math.inf,10**1000])
def test_invalid_optional_numeric_fields_never_replace_a_valid_quote(bad):
    q=parse_quote(payload(regularMarketDayHigh=bad,regularMarketDayLow=bad,
                          regularMarketOpen=bad,regularMarketVolume=bad,previousClose=bad),'^IRX')
    assert q['data']['value']==4.075
    assert all(q['data'][key] is None for key in ('day_high','day_low','open','volume','previous_close'))


def test_valid_zero_and_negative_optional_values_are_not_blanket_dropped():
    q=parse_quote(payload(regularMarketDayHigh=5,regularMarketDayLow=0,
                          regularMarketOpen=-.1,regularMarketVolume=0),'^IRX')
    assert (q['data']['day_high'],q['data']['day_low'],q['data']['open'],q['data']['volume'])==(5,0,-.1,0)


def test_reversed_or_quote_excluding_day_range_is_unknown():
    for high,low in ((3,4),(3,2),(5,4.5)):
        q=parse_quote(payload(regularMarketDayHigh=high,regularMarketDayLow=low),'^IRX')
        assert q['data']['day_high'] is None and q['data']['day_low'] is None
        assert q['data']['value']==4.075


def test_malformed_previous_close_and_negative_volume_are_missing():
    q=parse_quote(payload(previousClose='bad',regularMarketVolume=-1),'^IRX')
    assert q['data']['previous_close'] is None and q['data']['change'] is None and q['data']['change_pct'] is None
    assert q['data']['volume'] is None


def test_boolean_prices_and_sparkline_values_are_not_numbers():
    with pytest.raises(ValueError):parse_quote(payload(regularMarketPrice=True),'^IRX')
    source=payload();source['chart']['result'][0]['indicators']['quote'][0]['close']=[True,4.08]
    assert quote_sparkline(source)==[{'time':1792436360,'value':4.08}]


@pytest.mark.parametrize('expired',[False,True])
async def test_legacy_cache_is_normalized_without_rewriting_history_or_clock(tmp_path,expired):
    service=Service(Store(tmp_path))
    try:
        seed=parse_quote(payload(),'^IRX');seed['data']['day_high']=seed['data']['day_low']=0
        seed['data'].pop('detail_diagnostics',None)
        stamp=time.time()-(3600 if expired else 0)
        key='dashboard-latest-v2:^IRX';service.store.put(key,seed,stamp);calls=[]
        async def fetch(symbol):
            calls.append(symbol)
            return envelope({'symbol':symbol,'value':None},'Yahoo Finance','unknown','unavailable')
        service.market_sentiment.latest=fetch
        result=await service.dashboard_quote('^IRX')
        assert result['data']['day_high'] is None and result['data']['day_low'] is None
        assert result['data']['value']==seed['data']['value']
        assert result['timestamp']==seed['timestamp'] and result['retrieved_at']==seed['retrieved_at']
        assert result['status']==('stale' if expired else 'ok')
        assert service.store.get(key)==(seed,stamp)
        assert calls==(['^IRX'] if expired else [])
    finally:await service.close()
