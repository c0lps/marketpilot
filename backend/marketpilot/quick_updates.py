"""Read-only long polling for news quick-analysis job state.

The legacy status GET keeps returning the full fixed projection. This module
adds the same projection plus a content revision, and a single shared
``asyncio.Event`` used only to wake waiters. It never reads models, budgets,
evidence or the store; :meth:`QuickUpdates.wait` receives the caller's
read-only job lookup.
"""
import asyncio,hashlib,json,time

PROJECTION_FIELDS=('id','ticker','status','model','created_at','finished_at',
                   'error','timings','persistence_status','persistence_note')
ACTIVE_STATUSES=('queued','preparing','running','stopping')


def project_job(job,expected_id):
    """Return the fixed lightweight projection, or None for an unknown job.

    The validation is exactly the legacy GET's: a dict whose id matches the
    requested id and whose ``event_ids`` is a list. ``result``/``evidence`` and
    original events are never included.
    """
    if not isinstance(job,dict) or job.get('id')!=expected_id or not isinstance(job.get('event_ids'),list):
        return None
    return {key:job.get(key) for key in PROJECTION_FIELDS}


def revision_of(projection):
    payload=json.dumps(projection,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
    return hashlib.sha256(payload).hexdigest()


def is_terminal(projection):
    return projection.get('status') not in ACTIVE_STATUSES


class QuickUpdates:
    """One process-wide wake-up source for quick job state changes.

    All waiters share one event; a notify replaces the event before setting the
    old one, so a waiter that captured the previous event cannot miss the wake.
    No per-request registry is created and notify never awaits.
    """

    def __init__(self):
        self._event=asyncio.Event()

    def notify(self):
        old=self._event
        self._event=asyncio.Event()
        old.set()

    async def _read(self,read_job,expected_id):
        projection=project_job(await read_job(expected_id),expected_id)
        return None if projection is None else (projection,revision_of(projection))

    async def wait(self,read_job,expected_id,after=None,timeout=10.0):
        """Wait for a change, at most ``timeout`` seconds on a monotonic clock.

        Returns ``{**projection, revision, changed}`` or None for an unknown
        job. The event is captured before the first read, so a notify between
        that read and the wait still wakes this waiter.
        """
        try:timeout=float(timeout)
        except (TypeError,ValueError):timeout=0.0
        if timeout!=timeout:timeout=0.0
        timeout=max(0.0,timeout)
        deadline=time.monotonic()+timeout
        event=self._event
        read=await self._read(read_job,expected_id)
        if read is None:return None
        projection,revision=read
        if after is None or revision!=after or is_terminal(projection) or timeout<=0:
            return {**projection,'revision':revision,'changed':after is not None and revision!=after}
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:break
            try:await asyncio.wait_for(event.wait(),remaining)
            except asyncio.TimeoutError:pass
            event=self._event
            read=await self._read(read_job,expected_id)
            if read is None:return None
            projection,revision=read
            if revision!=after or is_terminal(projection):
                return {**projection,'revision':revision,'changed':True}
            if time.monotonic()>=deadline:break
        read=await self._read(read_job,expected_id)
        if read is None:return None
        projection,revision=read
        return {**projection,'revision':revision,'changed':after is not None and revision!=after}
