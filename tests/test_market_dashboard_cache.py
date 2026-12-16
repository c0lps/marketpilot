"""批次3 fixture：市场总览的短 TTL 缓存、同 key 单飞与 min_cap 作用域隔离。

全部为合成 fixture：注入的"慢源/失败源"都在进程内，不访问真实供应商、不启动任务、
不读凭据。断言只针对可复现的本地行为 —— 同 key 并发只抓取一次、不同 min_cap 不串用、
TTL 到期才重取、缓存命中只刷新 served_at、stale/缺失不被升级、队列等待计入预算、
返回对象互不共享。不声称任何来源实时性、竞品对比或盘中 SLA。
"""

import asyncio
import time

import pytest

import marketpilot.service as smod
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

BENCHMARKS = ('^DJI', '^GSPC', '^IXIC', '^VIX')


def _row(symbol, cap, change, price=10.0, volume=100.0, sector='科技'):
    return {'symbol': symbol, 'sector_name': sector, 'market_cap': cap,
            'change_pct': change, 'price': price, 'volume': volume}


DEFAULT_ROWS = [_row('AAA', 2e9, 2.0), _row('BBB', 3e9, -2.0), _row('CCC', 1e6, 9.0)]


def _snapshot(rows, status='ok', stamp='2026-10-02T20:00:00+00:00'):
    return envelope({'rows': [dict(r) for r in rows],
                     'source_url': 'https://example.invalid/screener',
                     'retrieved_at': stamp, 'source_as_of': stamp[:10],
                     'source_time_note': 'fixture only; no live source was called'},
                    'fixture screener', 'delayed', status, stamp)


def _quote(symbol, status='ok', stamp='2026-10-02T20:00:00+00:00'):
    return envelope({'symbol': symbol, 'value': 100.0, 'as_of': stamp},
                    'fixture benchmark', 'delayed', status, stamp)


def _service(tmp_path, monkeypatch, snapshot_delay=0.0, rows=None, snapshot_status='ok',
             quote_status='ok', clock=None):
    """Service with in-process fake sources and call counters."""
    monkeypatch.setattr(smod, 'us_market_clock', lambda: clock or {'session': 'closed', 'basis': 'fixture'})
    s = Service(Store(tmp_path))
    calls = {'snapshot': 0, 'quotes': []}
    state = {'rows': [dict(r) for r in (rows if rows is not None else DEFAULT_ROWS)],
             'status': snapshot_status, 'stamp': '2026-10-02T20:00:00+00:00', 'fail': False}

    async def snapshot():
        calls['snapshot'] += 1
        if snapshot_delay:
            await asyncio.sleep(snapshot_delay)
        if state['fail']:
            raise RuntimeError('fixture screener down')
        return _snapshot(state['rows'], state['status'], state['stamp'])

    async def dashboard_quote(symbol):
        calls['quotes'].append(symbol)
        return _quote(symbol, quote_status, state['stamp'])

    s.industry_heatmap_snapshot = snapshot
    s.dashboard_quote = dashboard_quote
    return s, calls, state


async def test_same_key_concurrent_calls_share_one_source_sweep(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch, snapshot_delay=0.05)
    started = time.monotonic()
    results = await asyncio.gather(*(s.market_dashboard(1e9) for _ in range(5)))
    elapsed = time.monotonic() - started
    assert calls['snapshot'] == 1, '同 key 并发必须单飞，只允许一次来源扫描'
    assert sorted(calls['quotes']) == sorted(BENCHMARKS), '一次扫描只取四个基准，不重复抓取'
    assert all(r['status'] == 'ok' for r in results)
    assert all(r['data']['count'] == 2 for r in results)
    # 反证等待减少：串行 5 次至少 5×0.05s；共享一次聚合应远小于它。
    assert elapsed < 0.2, f'并发等待未收敛到单次聚合：{elapsed:.3f}s'
    await s.close()


async def test_min_cap_scopes_are_isolated_and_reused(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch)
    broad = await s.market_dashboard(1e6)
    narrow = await s.market_dashboard(1e9)
    assert broad['data']['count'] == 3 and narrow['data']['count'] == 2
    assert {r['name'] for r in narrow['data']['sectors']} == {'科技'}
    assert {r['symbol'] for r in narrow['data']['gainers']} == {'AAA', 'BBB'}
    assert 'CCC' not in {r['symbol'] for r in narrow['data']['gainers']}, '低于 min_cap 的行不得串入该范围排行榜'
    assert broad['data']['min_cap'] == 1e6 and narrow['data']['min_cap'] == 1e9
    assert calls['snapshot'] == 2, '不同 min_cap 各自聚合一次，不串用另一范围的排行'
    again = await s.market_dashboard(1e9)
    assert calls['snapshot'] == 2, '同 min_cap 命中缓存，不再抓取'
    assert again['data']['count'] == 2
    # 版本化键：范围隔离且同一数值只对应一个键。
    assert s.market_dashboard_key(1e9).startswith('market-dashboard-v1:')
    assert s.market_dashboard_key(1e9) == s.market_dashboard_key(1000000000.0)
    assert s.market_dashboard_key(1e9) != s.market_dashboard_key(2e9)
    await s.close()


async def test_ttl_expiry_refetches_and_cache_hit_keeps_source_time(tmp_path, monkeypatch):
    s, calls, state = _service(tmp_path, monkeypatch)
    first = await s.market_dashboard(1e9)
    state['stamp'] = '2026-10-03T20:00:00+00:00'
    hit = await s.market_dashboard(1e9)
    assert calls['snapshot'] == 1, 'TTL 内必须命中缓存'
    # 缓存命中只刷新 served_at 等响应元信息；源时点/检索时点/状态原样保留。
    assert hit['timestamp'] == first['timestamp']
    assert hit['retrieved_at'] == first['retrieved_at']
    assert hit['data']['retrieved_at'] == first['data']['retrieved_at']
    assert hit['data']['source_as_of'] == first['data']['source_as_of']
    assert hit['served_at'] >= first['served_at']
    assert hit['status'] == first['status']
    monkeypatch.setattr(smod, 'MARKET_DASHBOARD_TTL', 0.0)
    refetched = await s.market_dashboard(1e9)
    assert calls['snapshot'] == 2, 'TTL 到期后必须重取'
    # 顶层 timestamp 是本次组装的响应标记；来源侧时点是 data.retrieved_at/source_as_of。
    assert refetched['data']['retrieved_at'] == '2026-10-03T20:00:00+00:00'
    assert refetched['data']['retrieved_at'] != first['data']['retrieved_at']
    assert s.store.get(s.market_dashboard_key(1e9))[0]['data']['retrieved_at'] == '2026-10-03T20:00:00+00:00'
    await s.close()


async def test_stale_source_stays_stale_on_cache_hit(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch, snapshot_status='stale')
    first = await s.market_dashboard(1e9)
    assert first['status'] == 'stale' and first['delay_level'] == 'stale'
    hit = await s.market_dashboard(1e9)
    assert calls['snapshot'] == 1
    assert hit['status'] == 'stale', '缓存命中不得把 stale 升级为 ok'
    assert hit['timestamp'] == first['timestamp']
    assert hit['data']['snapshot_status'] == 'stale'
    assert s.store.get(s.market_dashboard_key(1e9))[0]['status'] == 'stale'
    await s.close()


async def test_queue_wait_is_part_of_the_budget_and_degrades_to_stale(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch)
    seeded = await s.market_dashboard(1e9)
    key = s.market_dashboard_key(1e9)
    # 外层总预算 = 源预算 + 收尾余量；这里显式注入两者，让锁等待超预算的判定保持快。
    monkeypatch.setattr(smod, 'AGGREGATE_TIMEOUT', 0.02)
    monkeypatch.setattr(smod, 'MARKET_DASHBOARD_WRAPUP', 0.02)
    entered = asyncio.Event()

    async def block():
        async with s.locks.hold(key):
            entered.set()
            await asyncio.Future()

    holder = asyncio.create_task(block())
    await entered.wait()
    try:
        result = await s.market_dashboard(1e9)
    finally:
        holder.cancel()
        await asyncio.gather(holder, return_exceptions=True)
    assert result['status'] == 'stale', '同 key 锁等待超预算必须降级，而不是无限等待'
    assert result['timestamp'] == seeded['timestamp'], '降级不得改写源时间戳'
    assert calls['snapshot'] == 1, '降级路径不得再抓取来源'
    assert s.store.get(key)[0]['status'] == 'ok', '降级只作用于本次响应，不回写缓存'
    assert len(s.locks) == 0, '取消后不得残留 key 锁'
    await s.close()


async def test_missing_cache_and_missing_values_are_not_zero_filled(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch)
    key = s.market_dashboard_key(1e9)
    monkeypatch.setattr(smod, 'AGGREGATE_TIMEOUT', 0.02)
    monkeypatch.setattr(smod, 'MARKET_DASHBOARD_WRAPUP', 0.02)
    entered = asyncio.Event()

    async def block():
        async with s.locks.hold(key):
            entered.set()
            await asyncio.Future()

    holder = asyncio.create_task(block())
    await entered.wait()
    try:
        empty = await s.market_dashboard(1e9)
    finally:
        holder.cancel()
        await asyncio.gather(holder, return_exceptions=True)
    assert empty['status'] == 'unavailable'
    assert empty['timestamp'] is None, '无有效源时间不得自动补 now'
    assert 'count' not in empty['data'], '缺失行情不得填 0 充数'
    assert calls['snapshot'] == 0
    # 合成行里的缺失变化率保持 missing，不补 0、不参与涨跌计数。
    s2, calls2, _ = _service(tmp_path / 'second', monkeypatch,
                             rows=[_row('AAA', 2e9, 2.0), _row('BBB', 2e9, None, price=None, volume=None)])
    payload = await s2.market_dashboard(1e9)
    assert payload['data']['count'] == 2 and payload['data']['missing'] == 1
    assert payload['data']['up'] == 1 and payload['data']['down'] == 0 and payload['data']['flat'] == 0
    assert {r['symbol'] for r in payload['data']['active']} == {'AAA'}, '无成交量不得伪造换手'
    await s.close()
    await s2.close()


async def test_failed_sweep_is_cooldown_backed_not_cached_forever(tmp_path, monkeypatch):
    s, calls, state = _service(tmp_path, monkeypatch)
    state['fail'] = True
    broken = await s.market_dashboard(1e9)
    assert broken['status'] == 'unavailable' and broken['timestamp'] is None
    assert calls['snapshot'] == 1
    assert await asyncio.to_thread(s.store.get, s.market_dashboard_key(1e9)) is None, '失败结果不得写入缓存'
    cooling = await s.market_dashboard(1e9)
    assert cooling['status'] == 'unavailable'
    assert calls['snapshot'] == 1, '冷却期内不得绕过源退避重试'
    s._cooldowns()[s.market_dashboard_key(1e9)] = time.monotonic() - 1  # 冷却到期
    state['fail'] = False
    recovered = await s.market_dashboard(1e9)
    assert calls['snapshot'] == 2 and recovered['status'] == 'ok'
    await s.close()


async def test_returned_objects_do_not_share_mutable_state(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch)
    first = await s.market_dashboard(1e9)
    first['data']['count'] = 999
    first['data']['benchmarks'][0]['label'] = 'tampered'
    first['data']['sectors'][0]['name'] = 'tampered'
    second = await s.market_dashboard(1e9)
    assert calls['snapshot'] == 1
    assert second['data']['count'] == 2
    assert second['data']['benchmarks'][0]['label'] != 'tampered'
    assert second['data']['sectors'][0]['name'] != 'tampered'
    assert s.store.get(s.market_dashboard_key(1e9))[0]['data']['count'] == 2
    await s.close()


STALE_STAMP = '2026-10-02T20:00:00+00:00'


def _source_bounded_service(tmp_path, monkeypatch, fetch_delay, quote_delay=0.0):
    """Service that keeps the real industry_heatmap_snapshot bounded path.

    Only the screener fetch and the benchmark quotes are replaced by in-process
    fakes, so the nested source budget / outer response budget interaction is the
    production code path rather than a stub.
    """
    monkeypatch.setattr(smod, 'us_market_clock', lambda: {'session': 'closed', 'basis': 'fixture'})
    s = Service(Store(tmp_path))
    calls = {'snapshot': 0, 'quotes': []}

    async def heatmap_fetch():
        calls['snapshot'] += 1
        await asyncio.sleep(fetch_delay)
        return _snapshot(DEFAULT_ROWS, 'ok', STALE_STAMP)

    async def dashboard_quote(symbol):
        calls['quotes'].append(symbol)
        if quote_delay:
            await asyncio.sleep(quote_delay)
        return _quote(symbol, 'ok', STALE_STAMP)

    s.industry_heatmap.fetch = heatmap_fetch
    s.dashboard_quote = dashboard_quote
    return s, calls


async def test_slow_source_still_assembles_stale_rows_inside_outer_budget(tmp_path, monkeypatch):
    """嵌套预算回归：内层源预算必须先于外层响应预算到期。

    复现的竞态：industry_heatmap_snapshot 的内层 bounded 与外层 market_dashboard
    用同一个 AGGREGATE_TIMEOUT，内层正要回退到已有 stale 源缓存时外层同时取消，
    导致首次无聚合缓存时 snapshot_available=False / unavailable，丢掉本可展示的
    stale 源。外层预算 = 源预算 + 收尾余量后，首次慢源仍能组装 stale 行并写缓存。
    """
    s, calls = _source_bounded_service(tmp_path, monkeypatch, fetch_delay=1.0)
    key = s.market_dashboard_key(1e9)
    # 已有但已过期（TTL 300s）的源缓存：内层超时后只能回退到它，不能重新抓取。
    await asyncio.to_thread(s.store.put, 'industry-heatmap-v2',
                            _snapshot(DEFAULT_ROWS, 'ok', STALE_STAMP), time.time() - 3600)
    # 注入小的、明确的源预算与总预算余量，而不是把外层放松成无限等待。
    monkeypatch.setattr(smod, 'AGGREGATE_TIMEOUT', 0.05)
    monkeypatch.setattr(smod, 'MARKET_DASHBOARD_WRAPUP', 0.3)

    started = time.monotonic()
    first = await asyncio.wait_for(s.market_dashboard(1e9), 5)
    elapsed = time.monotonic() - started

    assert calls['snapshot'] == 1, '慢源只允许尝试一次，不得绕过源'
    assert elapsed < 0.9, f'必须在外层总预算内返回，而不是等慢源睡满：{elapsed:.3f}s'
    assert first['data']['snapshot_available'] is True, '首次聚合必须仍能组装已有 stale 源行'
    assert first['data']['snapshot_status'] == 'stale'
    assert first['status'] == 'stale', 'stale 源不得被升级或降级为 unavailable'
    assert first['data']['count'] == 2
    # stale 源原始时点原样保留，不被本次响应的 now 覆盖。
    assert first['data']['retrieved_at'] == STALE_STAMP
    assert first['data']['source_as_of'] == STALE_STAMP[:10]
    assert first['data']['benchmarks'][0]['quote']['status'] == 'ok'

    # 首次慢源仍要写出聚合缓存（含 stale 源行），随后缓存命中快且源时点不变。
    stored = await asyncio.to_thread(s.store.get, key)
    assert stored is not None, '首次聚合必须写缓存'
    assert stored[0]['data']['snapshot_available'] is True
    assert stored[0]['data']['retrieved_at'] == STALE_STAMP

    started = time.monotonic()
    second = await s.market_dashboard(1e9)
    hit_elapsed = time.monotonic() - started
    assert hit_elapsed < 0.2, f'缓存命中必须快：{hit_elapsed:.3f}s'
    assert calls['snapshot'] == 1, '缓存命中不得再抓来源'
    assert second['status'] == 'stale'
    assert second['timestamp'] == first['timestamp']
    assert second['data']['retrieved_at'] == STALE_STAMP
    assert second['data']['snapshot_available'] is True
    await s.close()


def test_outer_dashboard_budget_strictly_exceeds_source_budget():
    """默认外层总预算必须严格大于源预算，否则源回退会被外层取消。"""
    assert smod.MARKET_DASHBOARD_WRAPUP > 0
    default_budget = smod.market_dashboard_budget(smod.AGGREGATE_TIMEOUT)
    assert default_budget > smod.AGGREGATE_TIMEOUT
    assert smod.market_dashboard_budget(6.0) == pytest.approx(7.0)


async def test_invalid_min_cap_is_rejected_before_any_source_call(tmp_path, monkeypatch):
    s, calls, _ = _service(tmp_path, monkeypatch)
    for value in (-1, float('nan'), float('inf'), float('-inf'), '1e9', None):
        with pytest.raises(ValueError):
            await s.market_dashboard(value)
    assert calls['snapshot'] == 0
    zero = await s.market_dashboard(0)
    assert zero is not None and zero['data']['min_cap'] == 0
    assert calls['snapshot'] == 1
    await s.close()
