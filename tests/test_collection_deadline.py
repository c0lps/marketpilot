"""Unit tests for the shared collection queue/fetch deadline helper.

Real ``asyncio.Semaphore`` instances and event-driven gates only: no network,
model, disk or business calls, and the whole module finishes in a few seconds.
"""
import asyncio
import time

import pytest

from marketpilot.collection_deadline import (
    CollectionQueueTimeout,
    fetch_with_slot_deadline,
)


async def test_success_returns_the_same_object():
    sem = asyncio.Semaphore(2)
    payload = object()
    calls = []

    async def fetch():
        calls.append(1)
        return payload

    assert await fetch_with_slot_deadline(sem, fetch, 1) is payload
    assert calls == [1]
    assert sem._value == 2


async def test_queue_timeout_never_calls_fetch():
    sem = asyncio.Semaphore(1)
    await sem.acquire()
    calls = []

    async def fetch():
        calls.append(1)
        return "unreachable"

    try:
        with pytest.raises(CollectionQueueTimeout) as info:
            await fetch_with_slot_deadline(sem, fetch, 0.05)
    finally:
        sem.release()

    assert calls == []
    assert isinstance(info.value, TimeoutError)
    assert info.value.code == "collection_queue_timeout"
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ is True
    assert sem._value == 1


async def test_queue_wait_consumes_the_shared_budget():
    sem = asyncio.Semaphore(1)
    await sem.acquire()
    entered = asyncio.Event()

    async def fetch():
        entered.set()
        await asyncio.Event().wait()

    started = time.monotonic()
    task = asyncio.create_task(fetch_with_slot_deadline(sem, fetch, 0.15))
    try:
        await asyncio.sleep(0.07)
        sem.release()
        with pytest.raises(TimeoutError) as info:
            await asyncio.wait_for(task, 1)
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    elapsed = time.monotonic() - started
    assert entered.is_set()
    # A fresh timeout granted after the slot was released would land near 0.22s.
    assert 0.12 <= elapsed < 0.20
    assert not isinstance(info.value, CollectionQueueTimeout)
    assert sem._value == 1


async def test_fetch_own_timeout_is_not_reported_as_queue_timeout():
    sem = asyncio.Semaphore(1)

    async def fetch():
        raise TimeoutError("upstream timed out")

    with pytest.raises(TimeoutError) as info:
        await fetch_with_slot_deadline(sem, fetch, 1)

    assert not isinstance(info.value, CollectionQueueTimeout)
    assert str(info.value) == "upstream timed out"
    assert sem._value == 1


async def test_arbitrary_fetch_exception_is_propagated_unchanged():
    sem = asyncio.Semaphore(1)
    error = ValueError("parse failed")

    async def fetch():
        raise error

    with pytest.raises(ValueError) as info:
        await fetch_with_slot_deadline(sem, fetch, 1)

    assert info.value is error
    assert sem._value == 1


async def test_external_cancel_while_queued_propagates_and_keeps_slots():
    sem = asyncio.Semaphore(1)
    await sem.acquire()
    calls = []

    async def fetch():
        calls.append(1)

    task = asyncio.create_task(fetch_with_slot_deadline(sem, fetch, 5))
    try:
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert calls == []
        assert sem._value == 0
    finally:
        sem.release()

    assert sem._value == 1

    async def quick():
        return "ok"

    assert await fetch_with_slot_deadline(sem, quick, 1) == "ok"


async def test_external_cancel_while_fetching_propagates_and_releases_slot():
    sem = asyncio.Semaphore(1)
    entered = asyncio.Event()
    cancelled = asyncio.Event()

    async def fetch():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    task = asyncio.create_task(fetch_with_slot_deadline(sem, fetch, 5))
    try:
        await asyncio.wait_for(entered.wait(), 0.5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    assert cancelled.is_set()
    assert sem._value == 1


@pytest.mark.parametrize(
    "timeout",
    [
        pytest.param(True, id="bool-true"),
        pytest.param(False, id="bool-false"),
        pytest.param(0, id="zero"),
        pytest.param(-0.5, id="negative"),
        pytest.param(float("nan"), id="nan"),
        pytest.param(float("inf"), id="inf"),
        pytest.param(float("-inf"), id="-inf"),
        pytest.param("1", id="string"),
        pytest.param(None, id="none"),
        pytest.param(10**1000, id="unrepresentable-int"),
    ],
)
async def test_invalid_timeout_is_rejected_without_calling_fetch(timeout):
    sem = asyncio.Semaphore(1)
    calls = []

    async def fetch():
        calls.append(1)
        return None

    with pytest.raises(ValueError):
        await fetch_with_slot_deadline(sem, fetch, timeout)

    assert calls == []
    assert sem._value == 1


async def test_at_most_two_fetches_run_concurrently():
    sem = asyncio.Semaphore(2)
    active = 0
    peak = 0
    results = []

    async def fetch(index):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.02)
            return index * 10
        finally:
            active -= 1

    async def worker(index):
        return await fetch_with_slot_deadline(sem, lambda: fetch(index), 2)

    results = await asyncio.gather(*(worker(i) for i in range(4)))

    assert results == [0, 10, 20, 30]
    assert peak == 2
    assert active == 0
    assert sem._value == 2

async def test_shorter_queue_cap_defers_without_starting_fetch():
    sem=asyncio.Semaphore(1);await sem.acquire();calls=[]
    async def fetch():calls.append(1)
    try:
        with pytest.raises(CollectionQueueTimeout):
            await asyncio.wait_for(fetch_with_slot_deadline(sem,fetch,1,queue_timeout=.02),.3)
        assert calls==[] and sem._value==0
    finally:sem.release()

@pytest.mark.parametrize('queue_timeout',[0,True,float('nan')])
async def test_invalid_queue_cap_is_rejected_before_acquire(queue_timeout):
    sem=asyncio.Semaphore(1)
    async def fetch():raise AssertionError('must not fetch')
    with pytest.raises(ValueError):await fetch_with_slot_deadline(sem,fetch,1,queue_timeout=queue_timeout)
    assert sem._value==1

async def test_queue_cap_releases_slot_on_external_fetch_cancellation():
    sem=asyncio.Semaphore(1);entered=asyncio.Event()
    async def fetch():entered.set();await asyncio.Future()
    task=asyncio.create_task(fetch_with_slot_deadline(sem,fetch,1,queue_timeout=.1))
    await entered.wait();task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert sem._value==1
