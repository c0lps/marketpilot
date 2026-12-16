"""Quick-job long polling must release its waiter when the client disconnects.

Every case drives the real FastAPI app (routing, validation and the
local-origin middleware included) through a synthetic ASGI channel, exactly as
``test_reference_disconnect.py`` does. The model worker is represented by an
independent task that the tests never cancel by accident; disconnect handling is
gated by events and loop turns, never by wall-clock sleeps.

Covered contract:
* a client that disconnects while waiting gets 499, this request's waiter is
  drained, reads stop, and an in-flight model worker keeps running;
* one of two waiters leaving must not cancel the shared wake-up event or the
  other waiter;
* an already-gone client never reads the job at all;
* ``wait=0`` still returns the plain snapshot contract;
* unknown jobs stay 404 and a missing ``quick_updates`` service stays 503;
* parent-request cancellation cleans up the waiter and the disconnect monitor
  without leaking tasks and without touching the model worker.
"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from marketpilot import app as app_module
from marketpilot.quick_updates import QuickUpdates, project_job, revision_of

from test_reference_disconnect import (
    Channel,
    Gone,
    Recorder,
    _scope,
    assert_clean,
)

UPDATES = '/api/intelligence-job/job-1/updates'
SETTLE = 3


def scope(query=''):
    """Reuse the reference scope but retarget it at the quick-updates route."""
    result = _scope(query)
    result['path'] = UPDATES
    result['raw_path'] = UPDATES.encode()
    result['query_string'] = query.encode()
    return result


def query(after=None, wait=None):
    parts = []
    if after is not None:
        parts.append('after=' + after)
    if wait is not None:
        parts.append('wait=' + str(wait))
    return '&'.join(parts)


def start(query_string='', channel=None, recorder=None):
    channel = channel or Channel()
    recorder = recorder or Recorder()
    task = asyncio.create_task(app_module.app(scope(query_string), channel, recorder))
    return task, channel, recorder


def job_payload(status='running', **overrides):
    job = {
        'id': 'job-1',
        'ticker': 'AAPL',
        'status': status,
        'model': 'deepseek-v4-pro',
        'created_at': '2026-10-27T01:00:00+00:00',
        'finished_at': None,
        'error': None,
        'timings': {'queued': 0.0},
        'persistence_status': 'pending',
        'persistence_note': None,
        'event_ids': ['e1'],
        # The projection must never expose either of these.
        'result': {'secret': 'must-not-leak'},
        'evidence': {'form4': ['e1']},
    }
    job.update(overrides)
    return job


def cursor_for(job):
    return revision_of(project_job(job, job['id']))


def find_changed(node):
    if isinstance(node, dict):
        if 'changed' in node:
            return node
        for value in node.values():
            found = find_changed(value)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = find_changed(value)
            if found is not None:
                return found
    return None


def payload(recorder):
    data = json.loads(recorder.body.decode())
    found = find_changed(data)
    assert found is not None, f'no changed/revision payload in {data!r}'
    return found


class TrackedUpdates:
    """Real ``QuickUpdates`` plus live waiter accounting for assertions."""

    def __init__(self):
        self.inner = QuickUpdates()
        self.active = 0
        self.entered = []

    def notify(self):
        self.inner.notify()

    async def wait(self, read_job, expected_id, after=None, timeout=10.0):
        gate = asyncio.Event()
        self.entered.append(gate)
        self.active += 1
        gate.set()
        try:
            return await self.inner.wait(read_job, expected_id,
                                         after=after, timeout=timeout)
        finally:
            self.active -= 1


def install(monkeypatch, news_intelligence):
    monkeypatch.setattr(app_module, 'service',
                        SimpleNamespace(news_intelligence=news_intelligence))


async def settle():
    for _ in range(SETTLE):
        await asyncio.sleep(0)


async def until(predicate, timeout=2):
    async def _poll():
        while not predicate():
            await asyncio.sleep(0)
    await asyncio.wait_for(_poll(), timeout)


async def reap(*tasks):
    for task in tasks:
        if task is not None and not task.done():
            task.cancel()
    for task in tasks:
        if task is None:
            continue
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            pass


def worker_task():
    """Stand-in for the model worker: runs until the test cancels it."""
    return asyncio.create_task(asyncio.Event().wait())


async def test_disconnect_releases_waiter_reads_stop_and_worker_survives(monkeypatch):
    before = set(asyncio.all_tasks())
    job = job_payload()
    updates = TrackedUpdates()
    state = SimpleNamespace(reads=0)

    async def quick_job(job_id):
        state.reads += 1
        return dict(job)

    install(monkeypatch, SimpleNamespace(quick_job=quick_job,
                                         quick_updates=updates))
    worker = worker_task()
    task = None
    try:
        task, channel, recorder = start(query(after=cursor_for(job), wait=10))
        await until(lambda: state.reads == 1 and updates.active == 1)
        assert not worker.done()

        channel.disconnect()
        await asyncio.wait_for(task, 2)

        assert recorder.status == 499
        assert updates.active == 0, 'the disconnected request must drain its waiter'
        reads = state.reads
        await settle()
        assert state.reads == reads, 'a disconnected waiter must stop reading the job'
        assert not worker.done(), 'disconnect handling must never cancel the model worker'
        assert not worker.cancelled()
    finally:
        await reap(task, worker)
    await assert_clean(before)


async def test_one_of_two_waiters_leaving_keeps_the_shared_event_and_the_other(monkeypatch):
    before = set(asyncio.all_tasks())
    job = job_payload()
    updates = TrackedUpdates()
    state = SimpleNamespace(reads=0)

    async def quick_job(job_id):
        state.reads += 1
        return dict(job)

    install(monkeypatch, SimpleNamespace(quick_job=quick_job,
                                         quick_updates=updates))
    worker = worker_task()
    first = second = None
    try:
        running_cursor = cursor_for(job)
        first, first_channel, first_recorder = start(
            query(after=running_cursor, wait=10))
        second, second_channel, second_recorder = start(
            query(after=running_cursor, wait=10))
        await until(lambda: state.reads == 2 and updates.active == 2)
        await settle()

        first_channel.disconnect()
        await asyncio.wait_for(first, 2)
        assert first_recorder.status == 499
        assert updates.active == 1, 'only the leaving waiter may be drained'
        assert not second.done()
        assert not worker.done()

        job['status'] = 'completed'
        expected = cursor_for(job)
        assert expected != running_cursor
        updates.notify()
        await asyncio.wait_for(second, 2)

        assert second_recorder.status == 200
        body = payload(second_recorder)
        assert body['changed'] is True
        assert body['status'] == 'completed'
        assert body['revision'] == expected
        raw = second_recorder.body
        assert b'must-not-leak' not in raw
        assert b'"result"' not in raw
        assert b'"evidence"' not in raw
        assert b'event_ids' not in raw
        assert not worker.done(), 'a notify must not cancel the model worker'
        assert not worker.cancelled()
    finally:
        await reap(first, second, worker)
    await assert_clean(before)


async def test_gone_client_never_reads_and_wait_zero_keeps_snapshot(monkeypatch):
    before = set(asyncio.all_tasks())
    job = job_payload()
    updates = TrackedUpdates()
    state = SimpleNamespace(reads=0)

    async def quick_job(job_id):
        state.reads += 1
        return dict(job)

    install(monkeypatch, SimpleNamespace(quick_job=quick_job,
                                         quick_updates=updates))
    gone_task = snapshot_task = None
    try:
        gone_task, gone_channel, gone_recorder = start(
            query(after=cursor_for(job), wait=10), channel=Gone())
        await asyncio.wait_for(gone_task, 2)
        assert gone_recorder.status == 499
        assert gone_channel.calls == 1
        assert state.reads == 0, 'a known-gone client must not start a wait'

        cursor = cursor_for(job)
        snapshot_task, snapshot_channel, snapshot_recorder = start(
            query(after=cursor, wait=0))
        await asyncio.wait_for(snapshot_task, 2)
        assert snapshot_recorder.status == 200
        body = payload(snapshot_recorder)
        assert body['changed'] is False
        assert body['status'] == 'running'
        assert body['revision'] == cursor
        raw = snapshot_recorder.body
        assert b'must-not-leak' not in raw
        assert b'"result"' not in raw
        assert b'"evidence"' not in raw
    finally:
        await reap(gone_task, snapshot_task)
    await assert_clean(before)


async def test_unknown_job_is_404(monkeypatch):
    before = set(asyncio.all_tasks())
    updates = TrackedUpdates()
    state = SimpleNamespace(reads=0)

    async def quick_job(job_id):
        state.reads += 1
        return None

    install(monkeypatch, SimpleNamespace(quick_job=quick_job,
                                         quick_updates=updates))
    task = None
    try:
        task, channel, recorder = start(query(wait=0))
        await asyncio.wait_for(task, 2)
        assert recorder.status == 404
        assert state.reads == 1
    finally:
        await reap(task)
    await assert_clean(before)


async def test_missing_updates_contract_is_503(monkeypatch):
    before = set(asyncio.all_tasks())

    async def quick_job(job_id):
        raise AssertionError('an unavailable updates service must not read the job')

    install(monkeypatch, SimpleNamespace(quick_job=quick_job,
                                         quick_updates=None))
    task = None
    try:
        task, channel, recorder = start(query(after='0' * 64, wait=10))
        await asyncio.wait_for(task, 2)
        assert recorder.status == 503
    finally:
        await reap(task)
    await assert_clean(before)


async def test_parent_cancellation_cleans_up_without_touching_the_worker(monkeypatch):
    before = set(asyncio.all_tasks())
    job = job_payload()
    updates = TrackedUpdates()
    state = SimpleNamespace(reads=0)

    async def quick_job(job_id):
        state.reads += 1
        return dict(job)

    install(monkeypatch, SimpleNamespace(quick_job=quick_job,
                                         quick_updates=updates))
    worker = worker_task()
    task = None
    try:
        task, channel, recorder = start(query(after=cursor_for(job), wait=10))
        await until(lambda: state.reads == 1 and updates.active == 1)

        task.cancel()
        await asyncio.sleep(0)
        task.cancel()  # a repeated cancel must not skip cleanup
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)

        assert recorder.status is None
        assert updates.active == 0
        assert channel.calls >= 2
        assert not worker.done()
        assert not worker.cancelled()
    finally:
        await reap(task, worker)
    await assert_clean(before)
