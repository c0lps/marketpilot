import json
import httpx
import pytest
from marketpilot.adapters.tradingview_options import FIELDS,parse_contract,pack,TradingViewOptionsAdapter
from marketpilot.analytics.options_workspace import quote_events,fingerprint

def fixture(symbol='OPRA:NVDA261009C235.0',**changes):
    fields={'ask':3.05,'bid':2.94,'currency':'USD','delta':.47,'expiration':20261009,'gamma':.047,'iv':.26,'option-type':'call','strike':235,'root':'NVDA','update_mode':'delayed_streaming_900',**changes}
    return {'s':symbol,'f':[fields.get(k) for k in FIELDS]}

def test_contract_missing_values_and_price_units():
    c=parse_contract(fixture(),FIELDS)
    assert c['expiration']=='2026-10-09' and c['mid']==pytest.approx(2.995)
    assert c['iv']==.26 and c['volume'] is None and c['oi'] is None
    assert c['multiplier'] is None and c['premium'] is None and not c['unusual']
    assert c['timestamp'] is None

def test_crossed_quotes_and_invalid_expiry():
    c=parse_contract(fixture(ask=1,bid=2),FIELDS)
    assert not c['quote_valid'] and c['mid'] is None and c['spread_pct'] is None
    assert parse_contract(fixture(expiration='not-a-date'),FIELDS) is None

def test_coverage_does_not_hide_duplicates_or_missing_oi():
    c=parse_contract(fixture(),FIELDS);r=pack('NVDA','NASDAQ:NVDA',[c],2,2)
    assert r['status']=='partial' and not r['data']['coverage']['complete']
    assert r['delay']=='15 minutes' and r['timestamp'] is None
    assert r['data']['capabilities']['open_interest'] is False
    assert r['data']['trades']==[]

def test_snapshot_events_are_not_trades_and_first_observation_is_empty():
    c=parse_contract(fixture(),FIELDS)
    old={'observed_at':'2026-10-04T01:00:00Z','contracts':[c]}
    current={'observed_at':'2026-10-04T01:02:00Z','contracts':[{**c,'mid':3.2,'iv':.28}]}
    events=quote_events(old,current)
    assert len(events)==1 and events[0]['kind']=='iv'
    assert events[0]['trade_side'] is None and events[0]['trade_size'] is None
    assert events[0]['iv_change_pp']==pytest.approx(2)
    assert quote_events({'contracts':[]},current)==[]
    assert fingerprint(old['contracts'])!=fingerprint(current['contracts'])
    json.dumps(events,allow_nan=False)

@pytest.mark.asyncio
async def test_pagination_auth_cookie_never_redirects_and_preserves_coverage(monkeypatch):
    from marketpilot.adapters.tradingview_quote import TradingViewQuoteAdapter
    import marketpilot.adapters.tradingview_options as module
    monkeypatch.setattr(module,'session_cookies',lambda:{'sessionid':'test-only'})
    q=TradingViewQuoteAdapter()
    async def underlying(_):return {'data':{'tradingview_symbol':'NASDAQ:NVDA'}}
    q.quote=underlying;requests=[]
    async def handler(request):
        body=json.loads(request.content);requests.append(body)
        assert request.url.host=='scanner.tradingview.com'
        assert request.headers['cookie']=='sessionid=test-only'
        index=body['range'][0]
        rows=[fixture()] if index==0 else [fixture('OPRA:NVDA261009P235.0',**{'option-type':'put'})]
        return httpx.Response(200,json={'totalCount':2,'fields':FIELDS,'symbols':rows})
    await q.client.aclose();q.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),follow_redirects=False)
    try:
        result=await TradingViewOptionsAdapter(q).fetch('NVDA')
        assert result['status']=='ok' and len(result['data']['contracts'])==2
        assert [r['range'][0] for r in requests]==[0,1]
        assert 'test-only' not in json.dumps(result)
    finally:await q.close()

def test_observation_gap_does_not_create_fake_intraday_event():
    c=parse_contract(fixture(),FIELDS)
    previous={'observed_at':'2026-10-02T01:00:00Z','contracts':[c]}
    current={'observed_at':'2026-10-04T01:00:00Z','contracts':[{**c,'mid':6,'iv':.5}]}
    assert quote_events(previous,current)==[]
