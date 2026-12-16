"""Calendar view: per-symbol single-flight (no global lock), ~4s budget keeps the
successful sources (never drops the whole table), manual events / value vintages /
current watchlist stay correct, and merge uses a batched vintage read."""
import asyncio, time
from types import SimpleNamespace

import pytest

import marketpilot.catalysts as cmod
from marketpilot.catalysts import Catalysts, event
from marketpilot.models import now
from marketpilot.service import Service
from marketpilot.storage import Store


@pytest.fixture
async def svc(tmp_path, monkeypatch):
    monkeypatch.setattr(cmod, 'SOURCE_BUDGET', 3.5)
    monkeypatch.setattr(cmod, 'VIEW_BUDGET', 4.0)
    s = Service(Store(tmp_path))
    s.catalysts = Catalysts(s)
    yield s
    await s.close()


async def _ok_src(*a, **k):
    return {'status': 'ok', 'source': 'x', 'events': [], 'retrieved_at': now()}


async def _noop_close():
    pass


def _wire_static_sources(svc, monkeypatch, source=None, earnings=None, nasdaq=None, econ=None, ir=None, corp=None):
    svc.catalysts.source = source or _ok_src
    svc.catalysts.earnings = earnings or _ok_src
    monkeypatch.setattr(cmod, 'nasdaq_earnings', nasdaq or _ok_src)
    svc.completion = SimpleNamespace(
        economic=econ or _ok_src,
        ir=ir or _ok_src,
        corporate=corp or (lambda *a, **k: _ok_src()),
        close=_noop_close,
    )


async def test_same_symbol_coalesces_single_flight(svc, monkeypatch):
    calls = {'n': 0}
    async def counting(*a, **k):
        calls['n'] += 1
        return {'status': 'ok', 'source': 'x', 'events': [], 'retrieved_at': now()}
    _wire_static_sources(svc, monkeypatch, source=counting, earnings=counting,
                         nasdaq=counting, econ=counting, ir=counting, corp=counting)
    await asyncio.gather(svc.catalysts.view('SPY'), svc.catalysts.view('SPY'))
    # 9 sources per build; single-flight means the second concurrent view reuses
    # the first's fresh result instead of building again (18 → 9).
    assert calls['n'] == 9


async def test_different_symbols_run_in_parallel(svc, monkeypatch):
    entered = {}
    release = asyncio.Event()
    async def fake_nasdaq(service, symbol, day):
        entered[symbol] = True
        if len(entered) == 2:
            release.set()
        await asyncio.wait_for(release.wait(), 2.0)
        return {'status': 'ok', 'source': 'Nasdaq earnings calendar', 'events': [], 'retrieved_at': now()}
    _wire_static_sources(svc, monkeypatch, nasdaq=fake_nasdaq)
    await asyncio.wait_for(asyncio.gather(svc.catalysts.view('SPY'), svc.catalysts.view('AAPL')), 3.0)
    assert entered == {'SPY': True, 'AAPL': True}


async def test_partial_sources_survive_slow_timeout(svc, monkeypatch):
    monkeypatch.setattr(cmod, 'VIEW_BUDGET', 0.2)
    async def slow(*a, **k):
        await asyncio.sleep(10)
        return {'status': 'ok', 'source': 'x', 'events': [], 'retrieved_at': now()}
    async def fast_event(*a, **k):
        return {'status': 'ok', 'source': 'BEA', 'events': [event('CPI release', '2026-10-15T12:30:00+00:00', 'BEA', 'https://www.bea.gov')], 'retrieved_at': now()}
    _wire_static_sources(svc, monkeypatch, source=slow, earnings=fast_event,
                         nasdaq=fast_event, econ=fast_event, ir=fast_event, corp=fast_event)
    r = await asyncio.wait_for(svc.catalysts.view('SPY'), 2.0)
    assert r['status'] == 'partial'
    statuses = {s['source']: s['status'] for s in r['sources']}
    assert statuses['bea'] == 'unavailable' and statuses['bls'] == 'unavailable' and statuses['fed'] == 'unavailable'
    assert len(r['events']) >= 1  # successful sources kept, not the whole table dropped


async def test_merge_manual_vintage_watchlist_and_sorting(svc):
    ev = event('CPI release', '2026-10-15T12:30:00+00:00', 'BEA', 'https://www.bea.gov')
    svc.store.put('calendar-values:' + ev['id'], [{'actual': 3.1, 'fingerprint': 'v1'}], time.time())
    manual_ev = event('Fed speech', '2026-10-16T18:00:00+00:00', 'Fed', 'https://www.federalreserve.gov')
    svc.store.put('calendar-manual', [manual_ev], time.time())
    sources = [
        {'status': 'ok', 'source': 'BEA', 'events': [ev], 'retrieved_at': now()},
        {'status': 'unavailable', 'source': 'BLS', 'events': [], 'retrieved_at': None},
    ]
    r = await svc.catalysts._merge_sync('NVDA', sources)
    by_id = {e['id']: e for e in r['events']}
    assert ev['id'] in by_id and manual_ev['id'] in by_id
    merged = by_id[ev['id']]
    assert merged['actual'] == 3.1 and merged['vintages'] and merged['source_status'] == 'ok'
    assert merged['fingerprint'] == 'v1'
    tickers = {p['ticker'] for p in merged['stock_impacts']}
    assert 'NVDA' in tickers and 'AAPL' in tickers  # current watchlist, not a stale one
    assert r['status'] == 'partial'
    times = [e['scheduled_at'] for e in r['events']]
    assert times == sorted(times)


async def test_no_global_lock_attribute(svc):
    assert not hasattr(svc.catalysts, 'lock')
