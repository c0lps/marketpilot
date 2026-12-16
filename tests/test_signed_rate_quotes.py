"""Domain-specific finite yield values are distinct from positive prices."""
import json
import pytest
from marketpilot.adapters.market_sentiment import parse_quote
from marketpilot.adapters.market_catalog import GLOBAL_MARKETS


def quote(symbol,value,previous):
    return parse_quote({'chart':{'result':[{'meta':{
        'regularMarketPrice':value,'previousClose':previous,'regularMarketTime':1792436393,
        'regularMarketDayHigh':max(value,previous),'regularMarketDayLow':min(value,previous),
        'regularMarketOpen':previous,'regularMarketVolume':0},
        'timestamp':[],'indicators':{'quote':[{'close':[]}]}}]}},symbol)


@pytest.mark.parametrize('symbol',['^IRX','^FVX','^TNX'])
@pytest.mark.parametrize('value',[0,-.001,.001])
def test_rate_domain_keeps_finite_zero_and_negative_values(symbol,value):
    q=quote(symbol,value,-.002)
    assert q['status']=='ok' and q['data']['value']==value
    assert q['data']['previous_close']==-.002
    assert q['data']['change']==pytest.approx(value+.002)
    assert q['data']['change_pct'] is None
    assert q['timestamp']=='2026-10-19T18:59:53+00:00'


def test_flat_zero_rate_range_is_valid_not_a_missing_placeholder():
    q=quote('^IRX',0,0);d=q['data']
    assert (d['value'],d['previous_close'],d['change'],d['day_high'],d['day_low'],d['volume'])==(0,0,0,0,0,0)
    assert d['change_pct'] is None and not d.get('detail_diagnostics')


def test_rate_with_positive_previous_close_retains_relative_change():
    q=quote('^IRX',-.01,.02)
    assert q['data']['change']==pytest.approx(-.03)
    assert q['data']['change_pct']==pytest.approx(-150)


@pytest.mark.parametrize('symbol',['SPY','^VIX','^GSPC','EURUSD=X','ZN=F'])
@pytest.mark.parametrize('value',[0,-.001])
def test_nonrate_price_validation_is_not_relaxed(symbol,value):
    with pytest.raises(ValueError):quote(symbol,value,1)


@pytest.mark.parametrize('value',[True,False])
def test_rate_values_must_still_be_numeric_not_boolean(value):
    with pytest.raises(ValueError):quote('^IRX',value,1)


def test_catalog_rate_scope_is_explicit():
    rates={r['symbol'] for r in GLOBAL_MARKETS if r['group']=='bonds' and r['unit']=='%'}
    assert rates=={'^IRX','^FVX','^TNX'}


def test_derived_overflow_is_unknown_instead_of_invalid_json():
    q=quote('^IRX',1e308,-1e308)
    assert q['data']['change'] is None and q['data']['change_pct'] is None
    json.dumps(q,allow_nan=False)


async def test_global_and_monetary_aggregates_keep_zero_rates_available(tmp_path):
    from marketpilot.service import Service
    from marketpilot.storage import Store
    service=Service(Store(tmp_path))
    rates={'^IRX','^FVX','^TNX'}
    try:
        async def latest(symbol):return quote(symbol,0,0) if symbol in rates else quote(symbol,100,100)
        service.market_sentiment.latest=latest
        overview=await service.global_market_overview()
        rows={row['symbol']:row['quote'] for row in overview['data']['items']}
        assert all(rows[s]['status']=='ok' and rows[s]['data']['value']==0 for s in rates)
        monetary=await service.market_indicator_row('monetary')
        items={row['id']:row for row in monetary['data']['items']}
        assert items['^IRX']['value']==0 and items['^TNX']['value']==0
    finally:await service.close()


@pytest.mark.parametrize('stamp',[True,False,0,None,'1792436393',float('nan'),float('inf'),10**1000])
def test_zero_rate_still_requires_a_valid_provider_timestamp(stamp):
    body={'chart':{'result':[{'meta':{'regularMarketPrice':0,'previousClose':0,'regularMarketTime':stamp}}]}}
    with pytest.raises(ValueError):parse_quote(body,'^IRX')
