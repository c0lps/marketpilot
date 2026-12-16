"""Futu OpenD snapshot adapter/worker: mock-safe unit tests (no real subprocess,
no trade/account calls). Verifies 0/NaN missing, ET/DST conversion, regular
session vs stale pre/after anchors, safe error codes, batching + single-flight
+ cooldown, and that the worker never imports trade/unlock interfaces."""
import asyncio, importlib.util, json, math, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from marketpilot.adapters.futu_snapshot import (FutuSnapshotAdapter, normalize, parse_update_time,
                                                session_for, number)

ROOT = Path(__file__).resolve().parents[1]


def load_worker():
    spec = importlib.util.spec_from_file_location('futu_snapshot_worker', ROOT / 'scripts/futu_snapshot_worker.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# --- pure parse/normalize -----------------------------------------------------

def test_number_maps_zero_and_nan():
    assert number(0) == 0.0
    assert number(float('nan')) is None
    assert number(float('inf')) is None
    assert number('x') is None


def test_parse_update_time_et_dst():
    from datetime import timezone
    dt = parse_update_time('2026-10-07 14:39:52')   # during EDT (UTC-4)
    assert dt is not None and dt.utcoffset().total_seconds() == -4 * 3600
    assert dt.astimezone(timezone.utc).isoformat() == '2026-10-07T18:39:52+00:00'
    assert session_for(dt) == 'regular'
    # winter (EST, UTC-5)
    winter = parse_update_time('2026-01-15 10:00:00')
    assert winter.utcoffset().total_seconds() == -5 * 3600


def test_session_buckets():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    NY = ZoneInfo('America/New_York')
    assert session_for(datetime(2026, 10, 7, 8, 0, tzinfo=NY)) == 'pre'
    assert session_for(datetime(2026, 10, 7, 14, 0, tzinfo=NY)) == 'regular'
    assert session_for(datetime(2026, 10, 7, 18, 0, tzinfo=NY)) == 'post'
    assert session_for(datetime(2026, 10, 7, 3, 0, tzinfo=NY)) == 'off_hours'
    assert session_for(None) == 'unknown'


def test_normalize_missing_and_after_anchor_not_current():
    row = {'code': 'US.XLK', 'name': 'XLK', 'update_time': '2026-10-07 14:39:52',
           'last_price': 201.17, 'prev_close_price': 0, 'open_price': float('nan'),
           'high_price': None, 'low_price': None, 'volume': 0,
           'after_price': 999.0, 'equity_valid': False, 'stock_type': 'ETF'}
    q = normalize('XLK', row)
    d = q['data']
    assert q['status'] == 'ok' and q['source'].startswith('Futu OpenD')
    assert d['price'] == 201.17            # last_price is the current price, not after_price
    assert d['after_anchor']['price'] == 999.0 and d['price'] != 999.0
    assert d['previous_close'] == 0 and d['change'] is None and d['change_pct'] is None
    assert d['day_open'] is None and d['day_high'] is None and d['day_low'] is None
    assert d['asset_type'] == 'etf'        # stock_type='ETF', never equity_valid alone
    assert d['observation_basis'] == 'market_snapshot'
    assert d['session'] == 'regular'
    assert q['timestamp'] == '2026-10-07T18:39:52+00:00'
    assert q['delay'] == 'snapshot pull; latency unmeasured' and q['delay_level'] == 'unknown'


def test_equity_valid_false_without_stock_type_stays_unknown():
    # equity_valid=False is NOT an ETF discriminator; unclassified stays unknown.
    row = {'code': 'US.XYZ', 'name': 'XYZ', 'update_time': '2026-10-07 14:39:52',
           'last_price': 10.0, 'prev_close_price': 9.0, 'equity_valid': False}
    q = normalize('XYZ', row)
    assert q['data']['asset_type'] == 'unknown'
    assert q['data']['observation_basis'] == 'market_snapshot'


def test_asset_type_uses_official_stock_type_only():
    assert normalize('NVDA', {'last_price': 1, 'stock_type': 'STOCK'})['data']['asset_type'] == 'equity'
    assert normalize('QQQ', {'last_price': 1, 'stock_type': 'ETF'})['data']['asset_type'] == 'etf'
    assert normalize('X', {'last_price': 1, 'stock_type': 'DRVT'})['data']['asset_type'] == 'unknown'
    assert normalize('Y', {'last_price': 1, 'stock_type': 'N/A'})['data']['asset_type'] == 'unknown'
    assert normalize('Z', {'last_price': 1})['data']['asset_type'] == 'unknown'


def test_normalize_no_update_time_has_no_source_timestamp():
    q = normalize('NVDA', {'last_price': 236.8})
    assert q['status'] == 'ok' and q['timestamp'] is None
    assert q['data']['source_time_available'] is False


def test_unavailable_uses_safe_error_code_only():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    r = a._unavailable('NVDA', 'permission_denied')
    assert r['status'] == 'unavailable'
    assert r['diagnostics'][0]['code'] == 'permission_denied'
    assert 'http' not in str(r).lower() and 'token' not in str(r).lower()
    assert r['data']['price'] is None and r['timestamp'] is None


# --- worker (no futu import on the guarded branches) --------------------------

def test_worker_clean_and_error_kind():
    m = load_worker()
    assert m.clean({'a': float('nan'), 'b': [1.0, float('inf')]}) == {'a': None, 'b': [1.0, None]}
    assert m.error_kind('权限不足') == 'permission_denied'
    assert m.error_kind('请登录') == 'login_required'
    assert m.error_kind('other') == 'provider_error'


def test_worker_invalid_symbol_and_closed_port_are_safe():
    m = load_worker()
    assert m.run(['BAD SYMBOL!'], 11111)['reason_code'] == 'invalid_symbol'
    # port 1 is closed: connection refused, no futu import, no subprocess
    r = m.run(['NVDA'], 1)
    assert r['status'] == 'unavailable' and r['reason_code'] == 'opend_not_running'


def test_worker_never_imports_trade_or_unlock():
    src = (ROOT / 'scripts/futu_snapshot_worker.py').read_text()
    assert 'OpenSecTradeContext' not in src
    assert 'unlock_trade' not in src
    assert 'get_account' not in src.lower() and 'accinfo' not in src.lower()


# --- adapter batching / single-flight / cooldown ------------------------------

def row(sym, price):
    return {'code': 'US.' + sym, 'name': sym, 'update_time': '2026-10-07 14:39:52',
            'last_price': price, 'prev_close_price': price - 1, 'equity_valid': True, 'stock_type': 'STOCK'}


async def test_batch_coalesces_and_caches_one_fetch():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: True
    calls = []
    async def fake_fetch(symbols):
        calls.append(list(symbols))
        return {s: normalize(s, row(s, 100 + i)) for i, s in enumerate(symbols)}
    a._fetch_batch = fake_fetch
    qs = await asyncio.gather(*[a.quote(s) for s in ['NVDA', 'AAPL', 'MSFT']])
    assert len(calls) == 1 and set(calls[0]) == {'NVDA', 'AAPL', 'MSFT'}
    assert all(q['status'] == 'ok' for q in qs)
    # cache: a second single-symbol quote does not launch another batch
    again = await a.quote('NVDA')
    assert again['data']['price'] == qs[0]['data']['price'] and len(calls) == 1
    await a.close()


async def test_cooldown_short_circuits_without_subprocess():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.cooldown_until = time.monotonic() + 100
    out = await a._fetch_batch(['NVDA'])
    assert out['NVDA']['status'] == 'unavailable'
    assert out['NVDA']['diagnostics'][0]['code'] == 'source_backoff'


async def test_disabled_returns_unavailable_without_subprocess():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: False
    q = await a.quote('NVDA')
    assert q['status'] == 'unavailable' and q['diagnostics'][0]['code'] == 'disabled'


async def test_quote_deadline_surfaces_timeout(monkeypatch):
    import marketpilot.adapters.futu_snapshot as fs
    monkeypatch.setattr(fs, 'WORKER_DEADLINE', 0.1)
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: True
    async def hang(symbols):
        await asyncio.Future()
    a._fetch_batch = hang
    q = await a.quote('NVDA')   # WORKER_DEADLINE bounds the await
    assert q['status'] == 'unavailable' and q['diagnostics'][0]['code'] == 'timeout'
    await a.close()


# --- worker: batch rejection isolation + official stock_type -------------------

def _frame(rows):
    class Frame:
        def to_json(self, orient='records'):
            return json.dumps(rows)
    return Frame()


def test_worker_snapshot_rows_isolates_invalid_alias():
    m = load_worker()
    RET_OK = 0
    class Ctx:
        def get_market_snapshot(self, codes):
            if len(codes) > 1:
                return 1, 'invalid code'            # whole batch rejected
            if codes[0].endswith('BRK-B'):
                return 1, 'invalid code'            # unsupported alias still rejected
            return RET_OK, _frame([{'code': codes[0], 'last_price': 100}])
    rows, reason = m.snapshot_rows(Ctx(), ['US.NVDA', 'US.BRK-B'], RET_OK)
    assert reason is None
    assert [r['code'] for r in rows] == ['US.NVDA']   # valid symbol survives, alias isolated


def test_worker_snapshot_rows_global_failure_keeps_reason():
    m = load_worker()
    RET_OK = 0
    class Ctx:
        def get_market_snapshot(self, codes):
            return 1, '权限不足'
    rows, reason = m.snapshot_rows(Ctx(), ['US.NVDA'], RET_OK)
    assert rows == [] and reason == 'permission_denied'


def test_worker_stock_types_map_reads_basicinfo_only():
    m = load_worker()
    class Ctx:
        def get_stock_basicinfo(self, market, code_list=None):
            return 0, _frame([{'code': 'US.XLK', 'stock_type': 'ETF'},
                              {'code': 'US.NVDA', 'stock_type': 'STOCK'}])
    st = m.stock_types_map(Ctx(), ['US.XLK', 'US.NVDA'], 0, SimpleNamespace(US='US'))
    assert st == {'US.XLK': 'ETF', 'US.NVDA': 'STOCK'}


# --- adapter: late same-symbol single-flight / close / cross-window batches ----

async def test_late_same_symbol_shares_inflight_future():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: True
    entered = asyncio.Event(); release = asyncio.Event(); calls = []
    async def fake_fetch(symbols):
        calls.append(list(symbols))
        entered.set()
        await release.wait()
        return {s: normalize(s, row(s, 100)) for s in symbols}
    a._fetch_batch = fake_fetch
    first = asyncio.create_task(a.quote('NVDA'))
    await entered.wait()                # first worker is now in _fetch_batch
    second = asyncio.create_task(a.quote('NVDA'))   # late duplicate, same symbol
    await asyncio.sleep(0.05)
    assert len(calls) == 1              # no second worker launched for the same symbol
    release.set()
    q1, q2 = await asyncio.gather(first, second)
    assert q1['status'] == 'ok' and q2['status'] == 'ok'
    assert q1['data']['price'] == q2['data']['price']
    await a.close()


async def test_close_during_active_worker_kills_and_settles():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: True
    entered = asyncio.Event(); cancelled = []
    async def fake_fetch(symbols):
        entered.set()
        try:
            await asyncio.Future()      # hang until the worker is cancelled
        finally:
            cancelled.append(list(symbols))
        return {s: normalize(s, row(s, 100)) for s in symbols}
    a._fetch_batch = fake_fetch
    t = asyncio.create_task(a.quote('NVDA'))
    await entered.wait()
    await a.close()                     # close must cancel the running worker and settle waiters
    r = await asyncio.wait_for(t, 1.0)
    assert r['status'] == 'unavailable' and r['diagnostics'][0]['code'] == 'disabled'
    assert cancelled == [['NVDA']]      # in-flight fetch was cancelled, not leaked
    assert not a.pending and not a.inflight
    # close is idempotent and leaves no unhandled task
    await a.close()


async def test_batch_across_windows_continues_without_duplicate_symbol():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: True
    entered = asyncio.Event(); release = asyncio.Event(); calls = []
    async def fake_fetch(symbols):
        calls.append(list(symbols))
        if len(calls) == 1:
            entered.set()
            await release.wait()
        return {s: normalize(s, row(s, 100 + len(calls))) for s in symbols}
    a._fetch_batch = fake_fetch
    t1 = asyncio.create_task(a.quote('NVDA'))
    await entered.wait()
    t2 = asyncio.create_task(a.quote('AAPL'))   # new symbol queued for the next window
    t3 = asyncio.create_task(a.quote('NVDA'))   # same symbol shares the in-flight future
    await asyncio.sleep(0.01)
    assert len(calls) == 1
    release.set()
    q1, q2, q3 = await asyncio.gather(t1, t2, t3)
    assert len(calls) == 2                     # NVDA batch + AAPL batch, no duplicate NVDA
    assert {tuple(c) for c in calls} == {('NVDA',), ('AAPL',)}
    assert q1['status'] == 'ok' and q2['status'] == 'ok' and q3['status'] == 'ok'
    assert q3['data']['price'] == q1['data']['price']
    await a.close()


async def test_fetch_batch_bad_payload_returns_sdk_error(monkeypatch):
    import marketpilot.adapters.futu_snapshot as fs
    a = FutuSnapshotAdapter(runtime=ROOT / 'scripts/futu_snapshot_worker.py')   # exists so we reach the subprocess
    a.cooldown_until = 0.0
    class _CM:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(fs.socket, 'create_connection', lambda *a, **k: _CM())
    class Proc:
        returncode = 0
        async def communicate(self): return (b'not-json', b'')
        def kill(self): pass
    async def fake_exec(*a, **k): return Proc()
    monkeypatch.setattr(fs.asyncio, 'create_subprocess_exec', fake_exec)
    out = await a._fetch_batch(['NVDA'])
    assert out['NVDA']['status'] == 'unavailable' and out['NVDA']['diagnostics'][0]['code'] == 'sdk_error'


async def test_fetch_batch_exception_settles_waiters_as_provider_error():
    a = FutuSnapshotAdapter(runtime=Path('/nonexistent-python'))
    a.enabled = lambda: True
    async def boom(symbols):
        raise RuntimeError('worker blew up')
    a._fetch_batch = boom
    q = await a.quote('NVDA')
    assert q['status'] == 'unavailable' and q['diagnostics'][0]['code'] == 'provider_error'
    assert not a.pending and not a.inflight
    await a.close()
