"""Fault-path contracts: bounded queues, partial results and honest provider envelopes."""
import asyncio
import time
from types import SimpleNamespace

import httpx
import pytest

from marketpilot import service as module
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

@pytest.fixture
async def service(tmp_path,monkeypatch):
    def setting(name,default=''):
        if name=='QUOTE_PROVIDER':return 'tradingview'
        if name=='FUTU_SNAPSHOT_ENABLED':return '0'  # keep fallback-chain tests hermetic (no subprocess)
        return default
    monkeypatch.setattr(module,'setting',setting)
    monkeypatch.setattr(module,'us_market_clock',lambda:{'session':'regular'})
    monkeypatch.setattr(module,'QUOTE_SOURCE_TIMEOUT',.03)
    monkeypatch.setattr(module,'QUOTE_RESPONSE_TIMEOUT',.1)
    s=Service(Store(tmp_path))
    yield s
    await s.close()

def quote(symbol='SPY',source='Yahoo Finance'):
    return envelope({'ticker':symbol,'price':102,'change_pct':2,'regular':{'price':100,'change_pct':0},
        'extended':{'price':102,'session':'pre'}},source,'provider delay unverified',timestamp='2026-10-02T20:00:00+00:00')

@pytest.mark.parametrize('failure',['unavailable','exception','timeout'])
async def test_tv_failure_uses_fallback_and_keeps_source_semantics(service,failure):
    async def primary(_):
        if failure=='exception':raise ValueError('fixture')
        if failure=='timeout':await asyncio.Future()
        return envelope({'price':None},'TradingView','unknown','unavailable')
    fallback=quote();calls=[]
    async def market(_):calls.append(1);return fallback
    service.tradingview.quote=primary;service.market.quote=market
    q=await service.quote('SPY')
    assert q['status']=='ok' and q['source']=='Yahoo Finance'
    assert q['timestamp']==fallback['timestamp'] and q['retrieved_at']==fallback['retrieved_at']
    assert q['delay']==fallback['delay'] and q['data']['price']==102 and q['data']['extended']
    assert q['fallback']['from']=='TradingView' and 'Yahoo Finance' in q['data']['source_note']
    assert 'fallback' not in fallback
    await service.quote('SPY');assert len(calls)==1

async def test_healthy_primary_does_not_call_fallback(service):
    async def primary(_):return quote(source='TradingView authenticated scanner')
    async def forbidden(_):raise AssertionError('unneeded fallback')
    service.tradingview.quote=primary;service.market.quote=forbidden
    q=await service.quote('SPY')
    assert q['data']['price']==100 and q['data']['extended'] is None and 'fallback' not in q

async def test_both_sources_fail_keep_original_stale_or_unavailable(service):
    old=quote();service.store.put(service.quote_key('SPY'),old,time.time()-100)
    async def failure(_):raise RuntimeError('fixture')
    service.tradingview.quote=failure;service.market.quote=failure
    q=await service.quote('SPY')
    assert q['status']=='stale' and q['delay_level']=='stale'
    assert q['timestamp']==old['timestamp'] and q['retrieved_at']==old['retrieved_at'] and q['source']==old['source']
    q=await service.quote('QQQ')
    assert q['status']=='unavailable' and q['data']['ticker']=='QQQ' and q['data']['price'] is None and q['timestamp'] is None

async def test_total_quote_deadline_includes_key_lock_queue(service):
    entered=asyncio.Event()
    async def block():
        async with service.locks.hold(service.quote_key('SPY')):
            entered.set();await asyncio.Future()
    task=asyncio.create_task(block());await entered.wait()
    try:
        q=await asyncio.wait_for(service.quote('SPY'),.3)
        assert q['status']=='unavailable' and q['error']=='TimeoutError'
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True)
    assert not len(service.locks)

async def test_overview_preserves_order_and_partial_quotes_with_cancelled_slow_jobs(service,monkeypatch):
    original=service.bounded;cancelled=[]
    async def short(fetch,key,source,data,timeout=6):return await original(fetch,key,source,data,.03)
    service.bounded=short
    old=quote('QQQ');service.store.put(service.quote_key('QQQ'),old,time.time()-100)
    async def sample(symbol):
        if symbol=='SPY':return quote(symbol)
        try:await asyncio.Future()
        finally:cancelled.append(symbol)
    service.quote=sample
    result=await asyncio.wait_for(service.overview(),.3)
    rows=result['data']['indices']+result['data']['sectors']
    assert result['status']=='partial' and len(rows)==15 and len(cancelled)==14
    assert [q['data']['ticker'] for q in rows[:4]]==['SPY','QQQ','DIA','IWM']
    assert rows[0]['status']=='ok' and rows[1]['status']=='stale' and rows[2]['status']=='unavailable'
    assert rows[1]['timestamp']==old['timestamp'] and rows[2]['data']['price'] is None
    assert not len(service.locks)

async def test_sector_weights_timeout_returns_cached_weights(service):
    original=service.bounded
    async def short(fetch,key,source,data,timeout=6):return await original(fetch,key,source,data,.03)
    service.bounded=short
    weights=envelope({'sectors':[{'ticker':'XLK','weight_pct':100}],'scope':'fixture'},'State Street',timestamp='2026-10-01T00:00:00+00:00')
    service.store.put('sector-index-weights-v1',weights,time.time()-4000)
    async def slow():await asyncio.Future()
    async def sample(symbol):return quote(symbol)
    service.sectors.weights=slow;service.quote=sample
    result=await asyncio.wait_for(service.sector_heatmap(),.3)
    assert result['status']=='stale' and len(result['data']['sectors'])==1
    assert result['data']['weights']['timestamp']==weights['timestamp']

async def test_yahoo_quote_does_not_bypass_rate_limit_via_yfinance(monkeypatch):
    from marketpilot.adapters.market import MarketAdapter
    from marketpilot.adapters.http import SourceError
    import marketpilot.adapters.market as market_module
    monkeypatch.setattr(market_module,'setting',lambda *args:None)
    monkeypatch.setattr(market_module.yf,'Ticker',lambda *args:pytest.fail('must not spawn fallback download'))
    class Http:
        async def get(self,*args,**kwargs):raise SourceError('rate_limited')
    with pytest.raises(SourceError):await MarketAdapter(Http()).quote('SPY')

@pytest.mark.parametrize('provider',['http','tradingview'])
async def test_queued_requests_recheck_rate_limit(provider,monkeypatch):
    from marketpilot.adapters.http import Http,SourceError
    from marketpilot.adapters.tradingview_quote import TradingViewQuoteAdapter
    import marketpilot.adapters.tradingview_quote as tv
    monkeypatch.setattr(tv,'session_cookies',lambda:{})
    adapter=Http() if provider=='http' else TradingViewQuoteAdapter()
    adapter.semaphore=asyncio.Semaphore(1);calls=[]
    async def handler(request):calls.append(1);await asyncio.sleep(.01);return httpx.Response(429)
    await adapter.client.aclose();adapter.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False)
    try:
        fetch=(lambda:adapter.get('https://fixture.example/')) if provider=='http' else (lambda:adapter.quote('SPY'))
        results=await asyncio.gather(*(fetch() for _ in range(5)),return_exceptions=True)
        assert len(calls)==1
        assert all(isinstance(r,SourceError) for r in results) if provider=='http' else all(r['status']=='unavailable' for r in results)
    finally:await adapter.close()

@pytest.mark.parametrize('exception',['websocket','connection','runtime'])
async def test_ws_initial_disconnect_is_contained(monkeypatch,exception):
    from marketpilot import app as app_module
    from fastapi import WebSocketDisconnect
    from websockets.exceptions import ConnectionClosedOK
    class Socket:
        headers={}
        async def accept(self):pass
        async def receive_json(self):return {'type':'subscribe','symbols':['SPY','QQQ']}
        async def send_json(self,data):
            if exception=='websocket':raise WebSocketDisconnect()
            if exception=='connection':raise ConnectionClosedOK(None,None)
            raise RuntimeError('already closed')
    async def sample(symbol):return quote(symbol)
    monkeypatch.setattr(app_module,'service',SimpleNamespace(quote=sample))
    monkeypatch.setattr(app_module,'sockets',{})
    monkeypatch.setattr(app_module,'latest',{})
    ws=Socket();await asyncio.wait_for(app_module.websocket(ws),.3)
    assert ws not in app_module.sockets

async def test_global_overview_keeps_slow_and_failed_items_as_missing(service):
    original=service.bounded
    async def short(fetch,key,source,data,timeout=6):return await original(fetch,key,source,data,.03)
    service.bounded=short
    async def source(symbol):
        if symbol=='^DJI':return envelope({'symbol':symbol,'value':100},'Yahoo Finance')
        if symbol=='^GSPC':raise ValueError('fixture failure')
        await asyncio.Future()
    service.market_sentiment.latest=source
    result=await asyncio.wait_for(service.global_market_overview(),.3)
    items=result['data']['items']
    assert result['status']=='partial' and len(items)==len(module.GLOBAL_MARKETS)
    assert next(r for r in items if r['symbol']=='^DJI')['quote']['data']['value']==100
    assert result['data']['unavailable_count']==len(items)-1 and not len(service.locks)

async def test_request_cancellation_does_not_launch_fallback(service):
    entered=asyncio.Event();calls=[]
    async def primary(_):entered.set();await asyncio.Future()
    async def market(_):calls.append(1);return quote()
    service.tradingview.quote=primary;service.market.quote=market
    task=asyncio.create_task(service.quote('SPY'));await entered.wait();task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert not calls and not len(service.locks)
