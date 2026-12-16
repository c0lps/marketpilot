import pytest,httpx
from marketpilot.adapters.tradingview_quote import COLUMNS,parse_quote,TradingViewQuoteAdapter

def row(symbol='NASDAQ:NVDA',mode='streaming'):
    values={'name':'NVDA','description':'NVIDIA','close':233.95,'change':1.33847,'change_abs':3.09,'open':236,'high':237,'low':233,'volume':1000,'exchange':'NASDAQ','currency':'USD','update_mode':mode,'premarket_close':236.04,'premarket_time':1790928000,'postmarket_close':234.22,'postmarket_change':.1154,'postmarket_change_abs':.27,'postmarket_time':1790971200}
    return {'s':symbol,'d':[values.get(c) for c in COLUMNS]}

def test_snapshot_times_are_not_session_anchors_or_retrieval_time():
    q=parse_quote('NVDA',row(),True)
    assert q['timestamp'] is None and q['data']['regular']['timestamp'] is None
    assert q['data']['extended']['timestamp'] is None
    assert q['data']['extended']['session']=='post'
    assert q['data']['price']==234.22 and q['data']['regular']['price']==233.95
    assert q['data']['previous_close']==pytest.approx(230.86)
    assert q['data']['change_pct']==pytest.approx((234.22/230.86-1)*100)
    assert q['data']['update_mode']=='streaming' and q['delay_level']=='unknown'

def test_anonymous_delayed_snapshot_is_not_realtime():
    q=parse_quote('NVDA',row(mode='delayed_streaming_900'),False)
    assert q['delay']=='15 minutes' and q['delay_level']=='delayed'
    assert not q['data']['authenticated_session']

@pytest.mark.asyncio
async def test_ambiguous_ticker_selects_us_listing_and_no_redirect(monkeypatch):
    import marketpilot.adapters.tradingview_quote as module
    monkeypatch.setattr(module,'session_cookies',lambda:{'sessionid':'test-only-cookie'})
    adapter=TradingViewQuoteAdapter()
    async def handler(request):
        assert request.url.host=='scanner.tradingview.com'
        assert request.headers.get('cookie')=='sessionid=test-only-cookie'
        return httpx.Response(200,json={'data':[row('OTC:NVDA'),row()]})
    await adapter.client.aclose();adapter.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),follow_redirects=False)
    try:
        q=await adapter.quote('NVDA');assert q['data']['tradingview_symbol']=='NASDAQ:NVDA'
    finally:await adapter.close()

@pytest.mark.asyncio
async def test_rate_limit_and_redirect_never_leak_cookie(monkeypatch):
    import marketpilot.adapters.tradingview_quote as module
    monkeypatch.setattr(module,'session_cookies',lambda:{'sessionid':'test-only-cookie'})
    adapter=TradingViewQuoteAdapter();seen=[]
    async def handler(request):
        seen.append(request.url.host);return httpx.Response(302,headers={'Location':'https://other.example/'})
    await adapter.client.aclose();adapter.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),follow_redirects=False)
    try:
        q=await adapter.quote('NVDA');assert q['status']=='unavailable'
        assert seen==['scanner.tradingview.com'] and 'test-only-cookie' not in str(q)
    finally:await adapter.close()

@pytest.mark.asyncio
async def test_service_uses_tv_and_hides_premarket_during_regular_session(tmp_path,monkeypatch):
    from marketpilot.service import Service
    from marketpilot.storage import Store
    import marketpilot.service as module
    monkeypatch.setattr(module,'setting',lambda name,default='':'0' if name=='FUTU_SNAPSHOT_ENABLED' else ('tradingview' if name=='QUOTE_PROVIDER' else default))
    monkeypatch.setattr(module,'us_market_clock',lambda:{'session':'regular'})
    service=Service(Store(tmp_path))
    async def sample(_):return parse_quote('NVDA',row(),True)
    service.tradingview.quote=sample
    try:
        q=await service.quote('NVDA')
        assert q['data']['price']==233.95 and q['data']['extended'] is None
        assert q['timestamp'] is None and q['age_seconds'] is None
        assert 'TradingView' in q['source']
    finally:await service.close()
