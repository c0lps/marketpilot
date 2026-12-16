"""One shared deadline for waiting on a collection slot and running the fetch.

The actual collector lives in ``news_intelligence``; this module only provides
an isolated, dependency-free helper so that a single timeout budget covers
both the queue wait (the semaphore) and the HTTP/parse work (the fetch).

Scope and limits:

* This is a cooperative asyncio deadline. It can only cancel an awaitable that
  yields to the event loop. Blocking synchronous work (a thread, CPU loop or a
  coroutine that swallows ``CancelledError``) is *not* killed by the deadline.
* No retry, no extra task, no result transformation: whatever ``fetch``
  returns or raises is passed through unchanged.
"""
from __future__ import annotations

import asyncio
import math
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, TypeVar

T = TypeVar("T")

QUEUE_TIMEOUT_CODE = "collection_queue_timeout"


class CollectionQueueTimeout(TimeoutError):
    """The slot was not acquired inside the shared deadline.

    Distinguished from a fetch timeout by the ``code`` label; it is a
    ``TimeoutError`` subclass so existing generic handlers keep working.
    """

    code = QUEUE_TIMEOUT_CODE


def _validated_timeout(timeout: Any) -> float:
    """Return a positive finite float, or raise ValueError without side effects."""
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError(
            f"timeout must be a finite positive int or float, got {type(timeout).__name__}"
        )
    try:
        value = float(timeout)
    except OverflowError:
        raise ValueError("timeout cannot be represented as a finite float") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"timeout must be finite and > 0, got {timeout!r}")
    return value


async def fetch_with_slot_deadline(
    slots: Any,
    fetch: Callable[[], Awaitable[T]],
    timeout: float,
    *,
    queue_timeout: float | None = None,
) -> T:
    """Acquire ``slots`` and run ``fetch`` under one ``asyncio.timeout`` budget.

    ``slots`` is an async context manager (normally an ``asyncio.Semaphore``).
    ``fetch`` is a zero-argument async factory; it is called only after the
    slot is held, so a coroutine is never created for a fetch that cannot run.

    Raises ``CollectionQueueTimeout`` if the deadline expires before the slot
    is acquired, and lets the fetch's own ``TimeoutError``/``CancelledError``
    and any other exception propagate unchanged. External cancellation is
    propagated and the acquired slot is always released (success, exception or
    cancellation) by the ``async with`` block.
    """
    budget = _validated_timeout(timeout)
    # An optional shorter admission wait reserves useful fetch time. Queued
    # work can be deferred instead of starting a doomed request milliseconds
    # before the overall deadline. Default callers retain the original API.
    context = slots if queue_timeout is None else _bounded_queue(slots, min(budget, _validated_timeout(queue_timeout)))
    entered = False
    try:
        async with asyncio.timeout(budget):
            async with context:
                entered = True
                return await fetch()
    except TimeoutError:
        if not entered:
            raise CollectionQueueTimeout(
                "collection queue slot not acquired within the deadline"
            ) from None
        raise


@asynccontextmanager
async def _bounded_queue(slots, budget):
    async with asyncio.timeout(budget):
        await slots.acquire()
    try:
        yield
    finally:
        slots.release()


__all__ = [
    "CollectionQueueTimeout",
    "QUEUE_TIMEOUT_CODE",
    "fetch_with_slot_deadline",
]
