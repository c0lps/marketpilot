"""Global charts must release work on deadline/disconnect, preserving source data.

Real Service/temp Store and ASGI route. No provider, model, or production writes.
"""
import asyncio
import copy
import json
import time

import httpx
import pytest

from marketpilot import app as app_module
from marketpilot import service as service_module
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store


def payload(interval='1d'):
    q = envelope({'symbol': '^IRX', 'interval': interval,
                  'bars': [{'time': 1790967600, 'open': 0, 'high': .1,
                            'low': -.1, 'close': 0, 'volume': None}]},
                 'Yahoo Finance', 'provider delay unverified',
                 timestamp='2026-10-02T20:00:00+00:00')
    q['retrieved_at'] = '2026-10-02T20:00:01+00:00'
    return q


async def test_global_chart_deadline_includes_http_slot_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, 'GLOBAL_HISTORY_TIMEOUT', .06, raising=False)
    s = Service(Store(tmp_path))
    sent = []

    async def handler(request):
        sent.append(request)
        raise AssertionError('no HTTP slot is available')

    await s.http.client.aclose()
    s.http.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    for _ in range(6):
        await s.http.semaphore.acquire()
    try:
        q = await asyncio.wait_for(s.global_market_history('^IRX', '1d'), .3)
        assert q['status'] == 'unavailable' and q['timestamp'] is None
        assert q['data']['symbol'] == '^IRX' and q['data']['interval'] == '1d'
        assert q['data']['bars'] == [] and q['data']['reason']
        assert q['diagnostics'][0]['code'] == 'timeout'
        assert not sent
        # Cancelled slot wait must not consume a later slot.
        assert not s.http.semaphore._waiters
    finally:
        for _ in range(6):
            s.http.semaphore.release()
        await s.close()


async def test_key_queue_timeout_serves_same_cached_series_without_rewriting(tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, 'GLOBAL_HISTORY_TIMEOUT', .06, raising=False)
    s = Service(Store(tmp_path))
    key = 'global-history:^IRX:1d'
    old = payload()
    s.store.put(key, old, time.time() - 1000)
    before = copy.deepcopy(s.store.get(key))
    try:
        async with s.locks.hold(key):
            q = await asyncio.wait_for(s.global_market_history('^IRX', '1d'), .3)
        assert q['status'] == 'stale'
        assert q['timestamp'] == old['timestamp'] and q['retrieved_at'] == old['retrieved_at']
        assert q['data'] == old['data']
        assert q['diagnostics'][0]['code'] == 'timeout'
        assert s.store.get(key) == before
        # An unrelated interval is not used as the fallback.
        assert s.store.get('global-history:^IRX:1wk') is None
    finally:
        await s.close()


async def test_deadline_cancels_source_and_releases_cache_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, 'GLOBAL_HISTORY_TIMEOUT', .06, raising=False)
    s = Service(Store(tmp_path))
    cancelled = asyncio.Event()

    async def source(symbol, interval):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    s.global_history.history = source
    try:
        q = await asyncio.wait_for(s.global_market_history('^IRX', '1d'), .3)
        assert q['status'] == 'unavailable' and cancelled.is_set()
        async with asyncio.timeout(.1):
            async with s.locks.hold('global-history:^IRX:1d'):
                pass
        assert s.store.get('global-history:^IRX:1d') is None
    finally:
        await s.close()


async def test_fresh_cache_preserves_payload_and_makes_no_source_call(tmp_path):
    s = Service(Store(tmp_path))
    original = payload()
    s.store.put('global-history:^IRX:1d', original, time.time())

    async def forbidden(*args):
        raise AssertionError('fresh cache must not fetch')

    s.global_history.history = forbidden
    try:
        q = await s.global_market_history('^IRX', '1d')
        assert all(q[k] == v for k, v in original.items())
        q['data']['bars'][0]['close'] = 999
        assert s.store.get('global-history:^IRX:1d')[0] == original
    finally:
        await s.close()


class Channel:
    def __init__(self):
        self.gone = asyncio.Event()
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        if self.calls == 1:
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        await self.gone.wait()
        return {'type': 'http.disconnect'}


def scope():
    path = '/api/global-markets/history'
    return {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
            'http_version': '1.1', 'method': 'GET', 'scheme': 'http', 'path': path,
            'raw_path': path.encode(), 'query_string': b'symbol=%5EIRX&interval=1d',
            'root_path': '', 'headers': [(b'host', b'testserver')],
            'client': ('127.0.0.1', 40000), 'server': ('127.0.0.1', 8787)}


async def test_chart_disconnect_cancels_only_its_read_and_allows_next_request(tmp_path, monkeypatch):
    s = Service(Store(tmp_path))
    monkeypatch.setattr(app_module, 'service', s)
    started = asyncio.Event()
    other_started = asyncio.Event()
    cancelled = asyncio.Event()
    release_other = asyncio.Event()
    messages = []
    channel = Channel()
    ready = False

    async def source(symbol, interval):
        if interval == '1wk':
            other_started.set()
            await release_other.wait()
            return payload(interval)
        if ready:
            return payload(interval)
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    async def send(message):
        messages.append(message)

    s.global_history.history = source
    task = asyncio.create_task(app_module.app(scope(), channel, send))
    other = asyncio.create_task(s.global_market_history('^IRX', '1wk'))
    try:
        await asyncio.wait_for(asyncio.gather(started.wait(), other_started.wait()), .3)
        channel.gone.set()
        await asyncio.wait_for(task, .3)
        assert cancelled.is_set()
        assert next(m['status'] for m in messages if m['type'] == 'http.response.start') == 499
        assert not other.done()
        assert s.store.get('global-history:^IRX:1d') is None
        assert not s._cooldowns().get('global-history:^IRX:1d')
        release_other.set()
        assert (await other)['status'] == 'ok'
        ready = True
        followup = await asyncio.wait_for(s.global_market_history('^IRX', '1d'), .3)
        assert followup['status'] == 'ok' and followup['timestamp'] == payload()['timestamp']
    finally:
        task.cancel()
        other.cancel()
        await asyncio.gather(task, other, return_exceptions=True)
        await s.close()


async def test_chart_route_returns_normal_data_unchanged(tmp_path, monkeypatch):
    s = Service(Store(tmp_path))
    monkeypatch.setattr(app_module, 'service', s)
    original = payload()
    messages = []

    async def source(*args):
        return copy.deepcopy(original)

    async def send(message):
        messages.append(message)

    s.global_history.history = source
    try:
        await app_module.app(scope(), Channel(), send)
        assert next(m['status'] for m in messages if m['type'] == 'http.response.start') == 200
        q = json.loads(b''.join(m.get('body', b'') for m in messages if m['type'] == 'http.response.body'))
        assert all(q[k] == v for k, v in original.items())
    finally:
        await s.close()
