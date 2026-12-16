"""Drain already-accepted local side effects before honoring cancellation.

Shielding a to_thread coroutine alone leaves its thread running after the caller
exits. Keep the task handle, including under repeated Task.cancel and AnyIO's
level cancellation, then let the caller propagate cancellation after cleanup.
"""
import asyncio
import anyio
from anyio.lowlevel import checkpoint_if_cancelled


async def drain_accepted(awaitable):
    task=asyncio.ensure_future(awaitable);interrupted=False
    with anyio.CancelScope(shield=True):
        while True:
            try:return await asyncio.shield(task),interrupted
            except asyncio.CancelledError:
                if task.cancelled():raise
                interrupted=True
            except Exception:
                if interrupted:raise asyncio.CancelledError from None
                raise


async def complete_cleanup(awaitable):
    _,interrupted=await drain_accepted(awaitable)
    if interrupted:raise asyncio.CancelledError
    await checkpoint_if_cancelled()
