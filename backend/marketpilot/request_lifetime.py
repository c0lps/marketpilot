"""Tie one request's own work to its ASGI connection lifetime.

A browser that aborts a fetch, or closes the tab, does not cancel the server
side coroutine. Uvicorn only reports it as an ``http.disconnect`` receive
event, which is why an unobserved GET can keep a worker busy until its own
timeout. This helper watches that event with no polling and cancels only the
operation created for this request.

The factory is mandatory: this module never cancels a shared model task or a
shared adapter handle. Cancellation reaches the operation's own coroutine, so
the adapter keeps ownership of its source signal/reaping semantics, and the
caller waits for that cleanup before replying with 499.
"""
import asyncio

from starlette.responses import Response

from .accepted_work import complete_cleanup

# The client is gone; this is not a provider failure and must never feed source
# failure/cooldown bookkeeping.
DISCONNECTED_STATUS = 499

async def _wait_for_disconnect(request, ready, body_consumed=False):
    """Resolve on http.disconnect only; the initial http.request is skipped."""
    try:
        # A parsed POST body has already consumed its final http.request packet.
        # Signal that monitoring is active without waiting for another packet.
        if body_consumed:ready.set()
        while True:
            message = await request.receive()
            # For this body-free GET, an initial empty http.request is the
            # deterministic readiness checkpoint. It avoids timing guesses
            # across BaseHTTPMiddleware's nested receive tasks.
            ready.set()
            if message and message.get('type') == 'http.disconnect':
                return True
    finally:
        ready.set()


async def _cancel_and_cleanup(*tasks):
    alive = [task for task in tasks if task is not None and not task.done()]
    for task in alive:
        task.cancel()
    all_tasks = [task for task in tasks if task is not None]
    if all_tasks:
        # gather(return_exceptions=True) keeps a second cancel from skipping the
        # drain; complete_cleanup still propagates a parent-task cancellation
        # after the children are gone.
        await complete_cleanup(asyncio.gather(*all_tasks, return_exceptions=True))


async def serve_until_disconnect(request, factory, *, body_consumed=False):
    """Run ``factory()`` for one request, honouring ASGI disconnects.

    ``factory`` must build a fresh coroutine for this request. The operation's
    own result or exception is returned unchanged; the request only ends early
    (with 499) when the connection is gone and the operation has not finished.
    Set ``body_consumed=True`` only after the framework has parsed a POST body;
    there is then no initial request packet left to wait for. No body is replayed.
    """
    monitor = None
    operation = None
    try:
        ready = asyncio.Event()
        monitor = asyncio.ensure_future(_wait_for_disconnect(request, ready, body_consumed))
        await ready.wait()
        if monitor.done():
            await monitor  # A receive failure must not masquerade as disconnect.
            return Response(status_code=DISCONNECTED_STATUS)
        operation = asyncio.ensure_future(factory())
        await asyncio.wait((operation, monitor), return_when=asyncio.FIRST_COMPLETED)
        # A completed operation wins the race, even if the disconnect arrived in
        # the same loop iteration: its payload stays exactly as produced.
        if operation.done():
            return operation.result()
        await monitor  # Propagate a receive/protocol error before cancelling work.
        operation.cancel()
        await complete_cleanup(asyncio.gather(operation, return_exceptions=True))
        return Response(status_code=DISCONNECTED_STATUS)
    finally:
        await _cancel_and_cleanup(operation, monitor)
