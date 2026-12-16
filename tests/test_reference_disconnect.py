"""Read-only reference history must not hold a worker after the client leaves.

Every case runs the real FastAPI app (routing, validation and the local-origin
middleware included) against a synthetic ASGI channel. No upstream provider,
credential, cookie or business model is touched, and the disconnect is gated by
events rather than sleeps.
"""
import asyncio
from types import SimpleNamespace

import pytest

from marketpilot import app as app_module
from marketpilot import request_lifetime
from marketpilot.models import envelope

REFERENCE = '/api/history/AAPL'
SETTLE = 3  # event-loop turns allowed for cancelled tasks to finish


def _scope(query=''):
    path = REFERENCE
    return {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
            'http_version': '1.1', 'method': 'GET', 'scheme': 'http',
            'path': path, 'raw_path': path.encode(), 'query_string': query.encode(),
            'root_path': '', 'headers': [(b'host', b'testserver')],
            'client': ('127.0.0.1', 40000), 'server': ('127.0.0.1', 8787)}


class Channel:
    """ASGI receive that reports a disconnect only after the test signals it."""

    def __init__(self):
        self.event = asyncio.Event()
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        if self.calls == 1:
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        await self.event.wait()
        return {'type': 'http.disconnect'}

    def disconnect(self):
        self.event.set()


class Gone:
    """ASGI receive for a client that is already gone."""

    def __init__(self):
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        return {'type': 'http.disconnect'}


class Unread:
    """ASGI receive that fails loudly if the endpoint listens to the body."""

    def __init__(self):
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        raise AssertionError('this route must not read the request body')


class Recorder:
    def __init__(self):
        self.messages = []

    async def __call__(self, message):
        self.messages.append(message)

    @property
    def status(self):
        return next((m.get('status') for m in self.messages
                     if m['type'] == 'http.response.start'), None)

    @property
    def body(self):
        return b''.join(m.get('body') or b'' for m in self.messages
                        if m['type'] == 'http.response.body')


def install(monkeypatch, reference, history=None):
    service = SimpleNamespace(reference_history=reference)
    if history is not None:
        service.history = history
    monkeypatch.setattr(app_module, 'service', service)
    return service


def start(query='provider=tradingview', channel=None, recorder=None):
    channel = channel or Channel()
    recorder = recorder or Recorder()
    task = asyncio.create_task(app_module.app(_scope(query), channel, recorder))
    return task, channel, recorder


async def settle():
    for _ in range(SETTLE):
        await asyncio.sleep(0)


async def assert_clean(before):
    await settle()
    leftover = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and t not in before]
    assert leftover == [], f'leaked tasks: {[t.get_coro().__qualname__ for t in leftover]}'


def reference_payload(timestamp='2026-10-02T20:00:00+00:00'):
    return envelope({'ticker': 'AAPL', 'interval': '1d', 'bars': []},
                    'TradingView reference (anonymous)', 'historical',
                    timestamp=timestamp)


async def test_normal_result_returns_source_payload_unchanged(monkeypatch):
    before = set(asyncio.all_tasks())
    payload = reference_payload()
    install(monkeypatch, lambda symbol, interval='1d': _ready(payload))
    task, channel, recorder = start()
    assert await asyncio.wait_for(task, 2) is None
    assert recorder.status == 200
    assert recorder.body.decode() and payload['timestamp'] in recorder.body.decode()
    assert recorder.body.decode().count('2026-10-02T20:00:00+00:00') == 1
    assert channel.calls == 2
    await assert_clean(before)


async def _ready(payload):
    return payload


async def test_upstream_exception_propagates_unchanged(monkeypatch):
    before = set(asyncio.all_tasks())

    async def boom(symbol, interval='1d'):
        raise RuntimeError('synthetic source failure')

    install(monkeypatch, boom)
    task, channel, recorder = start()
    with pytest.raises(RuntimeError, match='synthetic source failure'):
        await asyncio.wait_for(task, 2)
    assert recorder.status == 500
    assert channel.calls == 2
    await assert_clean(before)


async def test_disconnect_before_start_never_calls_factory(monkeypatch):
    before = set(asyncio.all_tasks())
    called = []

    async def reference(symbol, interval='1d'):
        called.append(symbol)
        raise AssertionError('factory must not start after a known disconnect')

    install(monkeypatch, reference)
    channel = Gone()
    task, channel, recorder = start(channel=channel)
    await asyncio.wait_for(task, 2)
    assert recorder.status == 499
    assert called == []
    assert channel.calls == 1
    await assert_clean(before)


async def test_disconnect_cancels_operation_and_awaits_cleanup(monkeypatch):
    before = set(asyncio.all_tasks())
    started = asyncio.Event()
    cleaned = asyncio.Event()
    state = SimpleNamespace(cancelled=0, cleaned_at_disconnect=False)

    async def reference(symbol, interval='1d'):
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            state.cancelled += 1
            await asyncio.sleep(0)  # real adapter reaping is not instant
            cleaned.set()
            raise

    install(monkeypatch, reference)
    task, channel, recorder = start()
    await asyncio.wait_for(started.wait(), 2)
    channel.disconnect()
    await asyncio.wait_for(task, 2)
    assert recorder.status == 499
    assert state.cancelled == 1
    assert cleaned.is_set(), 'the 499 reply must wait for adapter cleanup'
    await assert_clean(before)


async def test_parent_cancellation_is_repeated_safe_and_propagates(monkeypatch):
    before = set(asyncio.all_tasks())
    started = asyncio.Event()
    cleaned = asyncio.Event()
    state = SimpleNamespace(cancelled=0)

    async def reference(symbol, interval='1d'):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            state.cancelled += 1
            await asyncio.sleep(0)
            cleaned.set()

    install(monkeypatch, reference)
    task, channel, recorder = start()
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    await asyncio.sleep(0)
    task.cancel()  # repeated cancel must not skip cleanup
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 2)
    assert state.cancelled == 1
    assert cleaned.is_set()
    assert recorder.status is None
    await assert_clean(before)


async def test_operation_completing_with_disconnect_keeps_result(monkeypatch):
    before = set(asyncio.all_tasks())
    payload = reference_payload()
    channel = Channel()
    state = SimpleNamespace(cancelled=0)

    async def reference(symbol, interval='1d'):
        channel.disconnect()  # both sides become ready in the same turn
        await asyncio.sleep(0)
        return payload

    install(monkeypatch, reference)
    task, channel, recorder = start(channel=channel)
    await asyncio.wait_for(task, 2)
    assert recorder.status == 200
    assert payload['timestamp'] in recorder.body.decode()
    assert state.cancelled == 0
    await assert_clean(before)


async def test_queued_disconnect_spares_the_active_request(monkeypatch):
    before = set(asyncio.all_tasks())
    sem = asyncio.Semaphore(1)
    hold = asyncio.Event()
    entered = asyncio.Event()
    state = SimpleNamespace(active=0, cancelled=0, failures=0)

    async def reference(symbol, interval='1d'):
        async with sem:
            state.active += 1
            entered.set()
            try:
                await hold.wait()
            except asyncio.CancelledError:
                state.cancelled += 1
                raise
            finally:
                state.active -= 1
        return reference_payload()

    install(monkeypatch, reference)
    first, first_channel, first_recorder = start()
    await asyncio.wait_for(entered.wait(), 2)
    second, second_channel, second_recorder = start()
    await asyncio.sleep(0)  # let the second request reach the queue
    second_channel.disconnect()
    await asyncio.wait_for(second, 2)
    assert second_recorder.status == 499
    assert state.cancelled == 0, 'a queued request must not cancel the active one'
    assert not first.done() and state.active == 1
    hold.set()
    await asyncio.wait_for(first, 2)
    assert first_recorder.status == 200
    assert state.failures == 0, 'cancellation must not enter source failure/cooldown'
    await assert_clean(before)


async def test_active_disconnect_releases_worker_for_next_request(monkeypatch):
    before = set(asyncio.all_tasks())
    release = asyncio.Event()
    started = asyncio.Event()
    cleaned = asyncio.Event()
    state = SimpleNamespace(calls=0, failures=0)

    async def reference(symbol, interval='1d'):
        state.calls += 1
        if state.calls == 1:
            started.set()
            try:
                await release.wait()
            finally:
                cleaned.set()
        return reference_payload()

    install(monkeypatch, reference)
    first, first_channel, first_recorder = start()
    await asyncio.wait_for(started.wait(), 2)
    first_channel.disconnect()
    await asyncio.wait_for(first, 2)
    assert first_recorder.status == 499 and cleaned.is_set()
    assert state.calls == 1 and state.failures == 0
    nxt, _, next_recorder = start()
    await asyncio.wait_for(nxt, 2)
    assert next_recorder.status == 200 and state.calls == 2
    await assert_clean(before)


async def test_default_yahoo_route_is_unchanged_and_unwatched(monkeypatch):
    before = set(asyncio.all_tasks())
    payload = reference_payload()
    calls = []

    async def history(symbol, interval='1d'):
        calls.append((symbol, interval))
        return payload

    async def forbidden(symbol, interval='1d'):
        raise AssertionError('tradingview reference must not run for the default provider')

    install(monkeypatch, forbidden, history=history)
    channel = Unread()
    task, channel, recorder = start(query='', channel=channel)
    await asyncio.wait_for(task, 2)
    assert recorder.status == 200
    assert payload['timestamp'] in recorder.body.decode()
    assert channel.calls == 0, 'the Yahoo branch must not listen for disconnects'
    assert calls == [('AAPL', '1d')]
    await assert_clean(before)


async def test_invalid_provider_still_rejected_with_422(monkeypatch):
    before = set(asyncio.all_tasks())
    called = []

    async def reference(symbol, interval='1d'):
        called.append(symbol)

    install(monkeypatch, reference)
    channel = Unread()
    task, channel, recorder = start(query='provider=nasdaq', channel=channel)
    await asyncio.wait_for(task, 2)
    assert recorder.status == 422
    assert called == [] and channel.calls == 0
    await assert_clean(before)


async def test_factory_failure_does_not_leak_monitor(monkeypatch):
    before = set(asyncio.all_tasks())
    channel = Channel()

    def bad_factory():
        raise TypeError('factory returned no coroutine')

    with pytest.raises(TypeError, match='factory returned no coroutine'):
        await request_lifetime.serve_until_disconnect(SimpleNamespace(receive=channel), bad_factory)
    await assert_clean(before)


async def test_receive_failure_is_not_reported_as_client_disconnect():
    called=[]
    async def receive():
        raise RuntimeError('synthetic receive failure')
    async def factory():
        called.append(1)
        return 'should not run'
    before=set(asyncio.all_tasks())
    with pytest.raises(RuntimeError,match='synthetic receive failure'):
        await request_lifetime.serve_until_disconnect(SimpleNamespace(receive=receive),factory)
    assert not called
    await assert_clean(before)
