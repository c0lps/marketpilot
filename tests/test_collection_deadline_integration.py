"""Queue/fetch bounds and wake-up ordering through the real collector.

All sources and storage are local fixtures; no network, model or business budget.
"""
import asyncio,time,threading
from types import SimpleNamespace

import pytest

from marketpilot import news_intelligence as module
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.models import now
from marketpilot.storage import Store


def collector(tmp_path,monkeypatch,timeout=.04):
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))
    ni.config.update(auto_quick=False,watchlist=['TSLA'],sources=[])
    monkeypatch.setattr(module,'COLLECTION_TIMEOUT',timeout,raising=False)
    return ni


@pytest.mark.asyncio
@pytest.mark.parametrize('historical',[False,True])
async def test_slot_wait_expires_without_claiming_provider_attempt(tmp_path,monkeypatch,historical):
    ni=collector(tmp_path,monkeypatch)
    source={'id':'yahoo-search:TSLA','name':'Synthetic source','scope':'TSLA'}
    old={'id':source['id'],'status':'ok','last_success':'2026-01-01T00:00:00Z','last_attempt':'2026-01-01T00:01:00Z'} if historical else {}
    if historical:ni.store.put('news-source-health:'+source['id'],old,time.time())
    called=[]
    async def fetch():called.append(1);return []
    await ni.collection_slots.acquire();await ni.collection_slots.acquire()
    try:
        await asyncio.wait_for(ni.collect_one(source,fetch),.35)
    finally:
        ni.collection_slots.release();ni.collection_slots.release()
    assert called==[]
    saved=ni.store.get('news-source-health:'+source['id'])[0]
    assert saved['status']==('stale' if historical else 'pending') and saved['error']=='collection_queue_timeout'
    assert saved.get('last_attempt')==old.get('last_attempt')
    assert saved.get('last_success')==old.get('last_success')
    assert saved.get('queue_checked_at')
    assert ni.due[source['id']]==0 and ni.wake.is_set(), 'retry next cycle without extending normal source interval'


@pytest.mark.asyncio
async def test_fetch_has_only_remaining_budget_after_queue_wait(tmp_path,monkeypatch):
    ni=collector(tmp_path,monkeypatch,.09);entered=asyncio.Event();cancelled=asyncio.Event()
    ni.collection_slots=asyncio.Semaphore(1);await ni.collection_slots.acquire()
    async def fetch():
        entered.set()
        try:await asyncio.Future()
        finally:cancelled.set()
    started=time.monotonic();task=asyncio.create_task(ni.collect_one({'id':'slow','name':'Synthetic slow','scope':'TSLA'},fetch))
    try:
        await asyncio.sleep(.03);ni.collection_slots.release()
        await asyncio.wait_for(entered.wait(),.2)
        await asyncio.wait_for(task,.3)
    finally:
        if not task.done():task.cancel()
        await asyncio.gather(task,return_exceptions=True)
    assert time.monotonic()-started<.23
    assert cancelled.is_set() and ni.collection_slots._value==1
    saved=ni.store.get('news-source-health:slow')[0]
    assert saved['status']=='unavailable' and saved['error']=='timeout'


@pytest.mark.asyncio
async def test_deferred_source_retries_before_normal_interval(tmp_path,monkeypatch):
    ni=collector(tmp_path,monkeypatch);source={'id':'yahoo-search:TSLA','name':'Synthetic feed','scope':'TSLA'}
    await ni.collection_slots.acquire();await ni.collection_slots.acquire()
    async def forbidden():raise AssertionError('No provider slot yet')
    try:await asyncio.wait_for(ni.collect_one(source,forbidden),.35)
    finally:ni.collection_slots.release();ni.collection_slots.release()
    calls=[]
    async def yahoo(symbol):
        calls.append('yahoo');return [{'title':'Tesla quarterly delivery report','url':'https://example.com/yahoo','published_at':now()}]
    async def rss(symbol,google=False):
        calls.append('google' if google else 'rss');return [{'title':'Tesla quarterly delivery report','url':'https://example.com/'+str(google),'published_at':now()}]
    ni.service.news=SimpleNamespace(yahoo=yahoo,rss=rss)
    # Deferred work remains immediately eligible for the next scheduler cycle.
    assert ni.due[source['id']]==0
    await ni.collect_due()
    assert sorted(calls)==['google','rss','yahoo']
    assert ni.health[source['id']]['status']=='ok'
    assert ni.store.get('news-source-health:'+source['id'])[0].get('queue_checked_at') is None


@pytest.mark.asyncio
async def test_refresh_during_collection_is_not_lost(tmp_path,monkeypatch):
    ni=collector(tmp_path,monkeypatch);started=asyncio.Event();release=asyncio.Event();again=asyncio.Event();calls=[]
    async def cycle():
        calls.append(1)
        if len(calls)==1:started.set();await release.wait()
        else:again.set()
    ni.collect_due=cycle;runner=asyncio.create_task(ni.run())
    try:
        await asyncio.wait_for(started.wait(),.2)
        ni.wake.set();release.set()
        await asyncio.wait_for(again.wait(),.25)
    finally:
        runner.cancel();await asyncio.gather(runner,return_exceptions=True)


@pytest.mark.asyncio
async def test_idle_run_does_not_spin_without_a_refresh_signal(tmp_path,monkeypatch):
    ni=collector(tmp_path,monkeypatch);started=asyncio.Event();again=asyncio.Event();count=0
    async def cycle():
        nonlocal count
        count+=1
        (started if count==1 else again).set()
    ni.collect_due=cycle;runner=asyncio.create_task(ni.run())
    try:
        await asyncio.wait_for(started.wait(),.2)
        with pytest.raises(asyncio.TimeoutError):await asyncio.wait_for(again.wait(),.04)
    finally:
        runner.cancel();await asyncio.gather(runner,return_exceptions=True)


@pytest.mark.asyncio
async def test_cancelled_slot_wait_never_creates_failure(tmp_path,monkeypatch):
    ni=collector(tmp_path,monkeypatch,.2);await ni.collection_slots.acquire();await ni.collection_slots.acquire()
    called=[]
    async def fetch():called.append(1);return []
    task=asyncio.create_task(ni.collect_one({'id':'cancelled','name':'Synthetic cancelled','scope':'TSLA'},fetch))
    await asyncio.sleep(.01);task.cancel()
    try:
        with pytest.raises(asyncio.CancelledError):await task
        assert called==[] and ni.store.get('news-source-health:cancelled') is None
    finally:ni.collection_slots.release();ni.collection_slots.release()


@pytest.mark.asyncio
async def test_healthy_feed_after_slow_sources_gets_a_fresh_next_cycle(tmp_path,monkeypatch):
    ni=collector(tmp_path,monkeypatch,.1);blocked=0;gate=threading.Event();fresh=asyncio.Event();google_calls=[]
    get=ni.store.get
    def controlled_get(key):
        if key=='news-source-health:google-rss:TSLA':
            assert gate.wait(.4)
            # Admit this queued source a little later than the two active
            # sources, leaving less fetch time than its ordinary response needs.
            time.sleep(.025)
        return get(key)
    ni.store.get=controlled_get
    async def slow():
        nonlocal blocked
        blocked+=1
        if blocked==2:gate.set()
        await asyncio.Future()
    async def yahoo(symbol):return await slow()
    async def rss(symbol,google=False):
        if not google:return await slow()
        google_calls.append(1)
        await asyncio.sleep(.045)
        fresh.set()
        return [{'title':'Tesla independent delivery update','url':'https://example.com/fresh','published_at':now()}]
    ni.service.news=SimpleNamespace(yahoo=yahoo,rss=rss)
    runner=asyncio.create_task(ni.run())
    try:
        await asyncio.wait_for(fresh.wait(),.6)
        await asyncio.wait_for(ni.collect_lock.acquire(),.3)
        ni.collect_lock.release()
        assert google_calls==[1], 'healthy provider must not get a doomed near-expiry first attempt'
        assert ni.health['google-rss:TSLA']['status']=='ok'
        assert ni.store.news_intelligence_rows()[0]['url']=='https://example.com/fresh'
    finally:
        gate.set();runner.cancel();await asyncio.gather(runner,return_exceptions=True)
