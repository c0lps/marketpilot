"""Concurrent single-flight for the quote chain and the signals stale-price
protection (HOLD + size 0) preserved under the new deadline/cache wrapper."""
import asyncio, time

import pytest

import marketpilot.analytics.registry as registry
import marketpilot.service as smod
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store


def quote(symbol='SPY', source='Yahoo Finance'):
    return envelope({'ticker': symbol, 'price': 102, 'change_pct': 2,
                     'regular': {'price': 100, 'change_pct': 0}}, source, 'provider delay unverified',
                    timestamp='2026-10-02T20:00:00+00:00')


async def test_concurrent_quote_same_key_single_fetch(tmp_path, monkeypatch):
    def setting(name, default=''):
        if name == 'QUOTE_PROVIDER': return 'tradingview'
        if name == 'FUTU_SNAPSHOT_ENABLED': return '0'
        return default
    monkeypatch.setattr(smod, 'setting', setting)
    monkeypatch.setattr(smod, 'us_market_clock', lambda: {'session': 'regular'})
    s = Service(Store(tmp_path))
    calls = []
    async def primary(_):
        calls.append(1)
        await asyncio.sleep(0.02)
        return quote(source='TradingView authenticated scanner')
    s.tradingview.quote = primary
    results = await asyncio.gather(*(s.quote('SPY') for _ in range(5)))
    assert len(calls) == 1 and all(r['status'] == 'ok' for r in results)
    await s.close()


async def test_tradingview_failure_prefers_futu_over_market(tmp_path, monkeypatch):
    def setting(name, default=''):
        if name == 'QUOTE_PROVIDER': return 'tradingview'
        if name == 'FUTU_SNAPSHOT_ENABLED': return '1'
        return default
    monkeypatch.setattr(smod, 'setting', setting)
    monkeypatch.setattr(smod, 'us_market_clock', lambda: {'session': 'regular'})
    s = Service(Store(tmp_path))

    async def tv(_):
        raise ValueError('tv down')
    async def futu(sym):
        return envelope({'ticker': sym, 'price': 100, 'change_pct': 1, 'previous_close': 99,
                         'regular': {'price': 100, 'change_pct': 1, 'timestamp': None}},
                        'Futu OpenD official quote API (snapshot)', 'snapshot pull; latency unmeasured')
    calls = []
    async def market(_):
        calls.append(1)
        return quote()
    s.tradingview.quote = tv
    s.futu_snapshot.quote = futu
    s.market.quote = market
    q = await s.quote('NVDA')
    assert q['source'] == 'Futu OpenD official quote API (snapshot)'
    assert q['fallback']['from'] == 'TradingView'
    assert not calls  # market adapter must not be reached
    await s.close()


async def test_signals_stale_history_keeps_hold_and_zero_size(tmp_path, monkeypatch):
    s = Service(Store(tmp_path))
    bars = [{'time': 1, 'close': 100}, {'time': 2, 'close': 101}]
    h = envelope({'ticker': 'NVDA', 'bars': bars, 'indicators': {'latest': {'atr14': 1.0}}},
                 'Yahoo Finance', 'provider delay unverified', 'stale', '2026-10-01T00:00:00+00:00')

    async def hist(symbol, *a, **k):
        return h
    async def opt(*a, **k):
        return envelope({}, 'TradingView options', 'unknown', 'unavailable')
    async def fil(*a, **k):
        return envelope({}, 'SEC EDGAR', 'unknown', 'unavailable')
    s.history = hist
    s.options = opt
    s.filings = fil
    monkeypatch.setattr(smod, 'compute_signals', lambda *a, **k: [object()])
    monkeypatch.setattr(smod, 'aggregate', lambda *a, **k: {'action': 'BUY', 'size_pct': 10, 'entry_low': 1, 'entry_high': 2, 'stop_loss': 3, 'take_profit': 4})
    monkeypatch.setattr(registry, 'load_evidence', lambda sym: ({}, []))

    r = await s.signals('NVDA')
    assert r['status'] == 'stale'
    assert r['data']['action'] == 'HOLD'
    assert r['data']['size_pct'] == 0
    assert r['data']['status'] == 'stale_price_evidence'
    assert r['data']['entry_low'] is None and r['data']['stop_loss'] is None
    # cached signals path also stays bounded
    r2 = await s.signals('NVDA')
    assert r2['data']['action'] == 'HOLD' and r2['data']['size_pct'] == 0
    await s.close()


def _seed_stale_signals(s):
    """Expired signals-v1 cache that still carries a fresh-price BUY/size build."""
    cached = envelope({'ticker': 'NVDA', 'action': 'BUY', 'size_pct': 5, 'entry_low': 1,
                       'entry_high': 2, 'stop_loss': 3, 'take_profit': 4},
                      'MarketPilot calculations + Yahoo + Vibe validation', 'unknown', 'ok',
                      '2026-10-01T00:00:00+00:00')
    s.store.put('signals-v1:NVDA', cached, time.time() - 1000)
    return cached


async def test_signals_stale_cache_hardens_on_bounded_timeout(tmp_path, monkeypatch):
    s = Service(Store(tmp_path))
    monkeypatch.setattr(smod, 'SIGNALS_TIMEOUT', 0.02)
    _seed_stale_signals(s)
    async def hist(symbol, *a, **k):
        await asyncio.Future()          # history hangs → outer bounded timeout
    s.history = hist
    r = await s.signals('NVDA')
    assert r['status'] == 'stale'
    assert r['data']['action'] == 'HOLD' and r['data']['size_pct'] == 0
    assert r['data']['status'] == 'stale_price_evidence'
    assert r['data']['entry_low'] is None and r['data']['entry_high'] is None
    assert r['data']['stop_loss'] is None and r['data']['take_profit'] is None
    await s.close()


async def test_signals_stale_cache_hardens_when_key_lock_queues(tmp_path, monkeypatch):
    s = Service(Store(tmp_path))
    monkeypatch.setattr(smod, 'SIGNALS_TIMEOUT', 0.02)
    _seed_stale_signals(s)
    entered = asyncio.Event()
    async def block():
        async with s.locks.hold('signals-v1:NVDA'):
            entered.set()
            await asyncio.Future()
    task = asyncio.create_task(block())
    await entered.wait()
    try:
        r = await s.signals('NVDA')
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert r['status'] == 'stale'
    assert r['data']['action'] == 'HOLD' and r['data']['size_pct'] == 0
    assert r['data']['status'] == 'stale_price_evidence'
    await s.close()


async def test_signals_stale_cache_hardens_on_build_failure(tmp_path):
    s = Service(Store(tmp_path))
    _seed_stale_signals(s)
    async def hist(symbol, *a, **k):
        raise RuntimeError('history failed')
    s.history = hist
    r = await s.signals('NVDA')
    assert r['status'] == 'stale'
    assert r['data']['action'] == 'HOLD' and r['data']['size_pct'] == 0
    assert r['data']['status'] == 'stale_price_evidence'
    assert r['data']['entry_low'] is None and r['data']['take_profit'] is None
    await s.close()
