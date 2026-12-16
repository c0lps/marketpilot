"""Bounded per-key failure cooldown for Service.cached/bounded, and the whole-chain
history deadline. A failed provider is never re-fetched back-to-back within the
cooldown window; the stale fallback never rewrites source timestamp/retrieved_at;
different keys never block each other; and the full history chain (key-lock queue
+ fetch + enrichment) returns inside the deadline without leaking tasks."""
import asyncio, time

import pytest

import marketpilot.service as smod
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store


async def test_cached_failure_cooldown_prevents_refetch(tmp_path):
    s = Service(Store(tmp_path))
    calls = {'n': 0}
    async def fetch():
        calls['n'] += 1
        raise TimeoutError('provider slow')
    seed = envelope({'v': 1}, 'fixture', timestamp='2020-01-01T00:00:00+00:00')
    s.store.put('k', seed, time.time() - 1000)
    r1 = await s.cached('k', 60, fetch, 'fixture')
    r2 = await s.cached('k', 60, fetch, 'fixture')
    assert r1['status'] == 'stale' and r2['status'] == 'stale'
    assert calls['n'] == 1                       # second call skipped by the cooldown
    # stale fallback never rewrites source timestamp/retrieved_at
    assert r1['timestamp'] == r2['timestamp'] == '2020-01-01T00:00:00+00:00'
    assert r1['retrieved_at'] == r2['retrieved_at'] == seed['retrieved_at']
    assert s.store.get('k')[0]['status'] == 'ok'  # cache stamp not rewritten to stale
    await s.close()


async def test_cached_unavailable_records_cooldown(tmp_path):
    s = Service(Store(tmp_path))
    calls = {'n': 0}
    async def fetch():
        calls['n'] += 1
        return envelope({'price': None}, 'fixture', status='unavailable')
    s.store.put('k', envelope({'v': 1}, 'fixture', timestamp='2020-01-01T00:00:00+00:00'), time.time() - 1000)
    await s.cached('k', 60, fetch, 'fixture')
    await s.cached('k', 60, fetch, 'fixture')
    assert calls['n'] == 1                       # unavailable also opens a cooldown
    await s.close()


async def test_concurrent_same_key_single_failed_fetch(tmp_path):
    s = Service(Store(tmp_path))
    calls = {'n': 0}
    async def fetch():
        calls['n'] += 1
        raise TimeoutError('provider slow')
    s.store.put('k', envelope({'v': 1}, 'fixture', timestamp='2020-01-01T00:00:00+00:00'), time.time() - 1000)
    results = await asyncio.gather(*(s.cached('k', 60, fetch, 'fixture') for _ in range(5)))
    assert calls['n'] == 1                       # key lock + cooldown → one failed fetch
    assert all(r['status'] == 'stale' for r in results)
    await s.close()


async def test_cooldown_recovery_retries_after_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(smod, 'FAILURE_COOLDOWN', 0.05)
    s = Service(Store(tmp_path))
    calls = {'n': 0}
    async def fetch():
        calls['n'] += 1
        raise TimeoutError('provider slow')
    s.store.put('k', envelope({'v': 1}, 'fixture', timestamp='2020-01-01T00:00:00+00:00'), time.time() - 1000)
    await s.cached('k', 60, fetch, 'fixture')     # records cooldown
    await s.cached('k', 60, fetch, 'fixture')     # skipped
    assert calls['n'] == 1
    await asyncio.sleep(0.06)                     # cooldown expires
    await s.cached('k', 60, fetch, 'fixture')     # retries again
    assert calls['n'] == 2
    await s.close()


async def test_different_keys_do_not_block_each_other(tmp_path):
    s = Service(Store(tmp_path))
    calls = {'a': 0, 'b': 0}
    async def fail_a():
        calls['a'] += 1
        raise TimeoutError('a slow')
    async def ok_b():
        calls['b'] += 1
        return envelope({'v': 2}, 'fixture')
    s.store.put('a', envelope({'v': 1}, 'fixture', timestamp='2020-01-01T00:00:00+00:00'), time.time() - 1000)
    await s.cached('a', 60, fail_a, 'fixture')
    r = await s.cached('b', 60, ok_b, 'fixture')
    assert r['status'] == 'ok' and r['data']['v'] == 2
    assert calls == {'a': 1, 'b': 1}
    await s.close()


async def test_bounded_timeout_records_same_key_cooldown(tmp_path):
    s = Service(Store(tmp_path))
    calls = {'n': 0}
    async def fetch():
        calls['n'] += 1
        await asyncio.Future()                    # hang → bounded timeout
    s.store.put('k', envelope({'v': 1}, 'fixture', timestamp='2020-01-01T00:00:00+00:00'), time.time() - 1000)
    r1 = await s.bounded(lambda: s.cached('k', 60, fetch, 'fixture'), 'k', 'fixture', {'v': None}, 0.02)
    assert r1['status'] == 'stale'
    r2 = await s.cached('k', 60, fetch, 'fixture')   # cooldown recorded by bounded
    assert r2['status'] == 'stale'
    assert calls['n'] == 1
    await s.close()


async def test_cancellation_propagates_and_is_not_a_failure(tmp_path):
    s = Service(Store(tmp_path))
    calls = {'n': 0}
    async def fetch():
        calls['n'] += 1
        await asyncio.Future()
    task = asyncio.create_task(s.cached('k', 60, fetch, 'fixture'))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # CancelledError is not treated as a provider failure: no cooldown recorded.
    assert 'k' not in s._cooldowns()
    assert calls['n'] == 1
    await s.close()


async def test_history_whole_chain_bounded_by_lock_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(smod, 'HISTORY_TIMEOUT', 0.05)
    s = Service(Store(tmp_path))
    entered = asyncio.Event()
    async def block():
        async with s.locks.hold('history-v3:NVDA:1d'):
            entered.set()
            await asyncio.Future()
    task = asyncio.create_task(block())
    await entered.wait()
    try:
        r = await asyncio.wait_for(s.history('NVDA'), 0.5)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert r['status'] in ('stale', 'unavailable')
    assert not len(s.locks)                       # lock released, no leftover task
    await s.close()


async def test_history_timeout_preserves_enriched_bars_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(smod, 'HISTORY_TIMEOUT', 0.05)
    s = Service(Store(tmp_path))
    bars = [{'time': 1700000000, 'close': 100, 'available_at': 1700000001,
             'availability_basis': 'x', 'closed_when_fetched': True}]
    enriched = envelope({'ticker': 'NVDA', 'bars': bars,
                         'indicators': {'latest': {'atr14': 1.0}}},
                        'Yahoo Finance', timestamp='2020-01-01T00:00:00+00:00')
    s.store.put('history-v3:NVDA:1d', enriched, time.time() - 1000)   # expired enriched cache
    async def slow(*a, **k):
        await asyncio.Future()                    # market.history hangs
    s.market.history = slow
    r = await asyncio.wait_for(s.history('NVDA'), 0.5)
    assert r['status'] == 'stale'
    assert r['data']['bars'] == bars
    assert r['data']['indicators']['latest']['atr14'] == 1.0
    await s.close()
