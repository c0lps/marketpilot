"""Yahoo Spark 批量报价的离线契约测试。

全部使用 httpx.MockTransport / 临时 Store；不联网、不写生产数据、不启动服务。
"""
import asyncio
import copy
import time

import httpx
import pytest

from marketpilot.adapters import market_sentiment as sentiment_module
from marketpilot.adapters.http import SourceError
from marketpilot.adapters.market_catalog import GLOBAL_SYMBOLS
from marketpilot.adapters.market_sentiment import MarketSentimentAdapter
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

TS = 1790967600


def node(symbol, price=100.0, prev=99.0, samples=True, meta_symbol=None):
    meta = {'symbol': meta_symbol or symbol, 'regularMarketPrice': price,
            'regularMarketTime': TS, 'previousClose': prev,
            'shortName': symbol + ' contract'}
    result = {'meta': meta}
    if samples:
        result.update(timestamp=[TS - 60, TS],
                      indicators={'quote': [{'close': [price - 0.5, price]}]})
    return result


def spark_body(rows):
    return {'spark': {'result': [{'symbol': symbol, 'response': [row]}
                                 for symbol, row in rows], 'error': None}}


def chart_body(symbol, price=100.0):
    return {'chart': {'result': [node(symbol, price)], 'error': None}}


class FakeHttp:
    def __init__(self, handler, chart_handler=None):
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.semaphore = asyncio.Semaphore(6)
        self.cooldowns = {}
        self.chart_handler = chart_handler
        self.chart_calls = []

    async def get(self, url, **kwargs):
        self.chart_calls.append((url, kwargs))
        if self.chart_handler is None:
            raise SourceError('source_backoff', 60)
        return await self.chart_handler(url=url, **kwargs)

    async def close(self):
        await self.client.aclose()


async def test_two_batches_reordered_rows_fill_36_symbols_under_budget():
    symbols = list(GLOBAL_SYMBOLS)
    assert len(symbols) == 36
    prices = {symbol: 100 + index + 0.5 for index, symbol in enumerate(symbols)}
    calls = []

    async def handler(request):
        assert request.url.path == '/v7/finance/spark'
        params = dict(request.url.params)
        packed = params['symbols'].split(',')
        calls.append(packed)
        assert params['range'] == '1d' and params['interval'] == '1m'
        assert params['includePrePost'] == 'true' and params['includeTimestamps'] == 'true'
        await asyncio.sleep(0.35)
        # 故意反序，验证按 symbol 绑定而不是按请求顺序 zip。
        return httpx.Response(200, json=spark_body(
            [(symbol, node(symbol, prices[symbol])) for symbol in reversed(packed)]))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        started = asyncio.get_running_loop().time()
        results = await asyncio.gather(*(adapter.latest(symbol) for symbol in symbols))
        elapsed = asyncio.get_running_loop().time() - started
        assert len(calls) == 2 and sum(len(call) for call in calls) == 36
        assert all(len(call) <= 18 for call in calls)
        assert elapsed < 1.4
        for symbol, result in zip(symbols, results):
            assert result['status'] == 'ok'
            assert result['data']['symbol'] == symbol
            assert result['data']['value'] == pytest.approx(prices[symbol])
            assert result['data']['previous_close'] == pytest.approx(99.0)
            assert result['data']['quote_transport'] == 'yahoo_spark'
            assert result['data']['sparkline_basis'] == 'provider_sparse_close_samples'
            assert result['data']['sparkline_interval_requested'] == '1m'
            assert result['data']['sparkline_include_prepost_requested'] is True
    finally:
        await adapter.close()
        await http.close()


async def test_missing_row_falls_back_to_same_provider_chart_only_for_that_symbol():
    symbols = ['ES=F', 'NQ=F', 'YM=F']

    async def handler(request):
        requested = request.url.params['symbols'].split(',')
        # YM=F 缺行，其它两个有效。
        return httpx.Response(200, json=spark_body(
            [(symbol, node(symbol)) for symbol in requested if symbol != 'YM=F']))

    async def chart(url, **kwargs):
        assert '/v8/finance/chart/YM%3DF' in url
        return httpx.Response(200, json=chart_body('YM=F', 77.0))

    http = FakeHttp(handler, chart_handler=chart)
    adapter = MarketSentimentAdapter(http)
    try:
        results = await asyncio.gather(*(adapter.latest(symbol) for symbol in symbols))
        by_symbol = {result['data']['symbol']: result for result in results}
        assert by_symbol['ES=F']['data']['quote_transport'] == 'yahoo_spark'
        assert by_symbol['NQ=F']['data']['quote_transport'] == 'yahoo_spark'
        fallback = by_symbol['YM=F']
        assert fallback['status'] == 'ok' and fallback['data']['value'] == pytest.approx(77.0)
        assert fallback['data']['quote_transport'] == 'yahoo_chart'
        assert fallback['interface_fallback'] == {'from': 'yahoo_spark', 'to': 'yahoo_chart',
                                                  'same_provider': True}
        assert fallback['diagnostics'][0]['code'] == 'invalid_data'
        assert len(http.chart_calls) == 1
    finally:
        await adapter.close()
        await http.close()


async def test_duplicate_and_wrong_meta_rows_fail_only_affected_symbols():
    symbols = ['ES=F', 'NQ=F', 'YM=F']

    async def handler(request):
        rows = [('ES=F', node('ES=F')),
                ('NQ=F', node('NQ=F')), ('NQ=F', node('NQ=F')),
                ('YM=F', node('YM=F', meta_symbol='RTY=F'))]
        return httpx.Response(200, json=spark_body(rows))

    async def chart(url, **kwargs):
        return httpx.Response(404)

    http = FakeHttp(handler, chart_handler=chart)
    adapter = MarketSentimentAdapter(http)
    try:
        results = await asyncio.gather(*(adapter.latest(symbol) for symbol in symbols))
        by_symbol = {result['data']['symbol']: result for result in results}
        assert by_symbol['ES=F']['status'] == 'ok'
        for symbol in ('NQ=F', 'YM=F'):
            assert by_symbol[symbol]['status'] == 'unavailable'
            codes = [item['code'] for item in by_symbol[symbol]['diagnostics']]
            assert codes[0] == 'invalid_data'
        assert len(http.chart_calls) == 2
    finally:
        await adapter.close()
        await http.close()


async def test_optional_sparse_samples_do_not_invalidate_primary_quote():
    async def handler(request):
        packed = request.url.params['symbols'].split(',')
        rows = []
        for symbol in packed:
            row = node(symbol, samples=False)
            if symbol == 'NQ=F':
                row['timestamp'] = None
                row['indicators'] = {'quote': [{'close': None}]}
            rows.append((symbol, row))
        return httpx.Response(200, json=spark_body(rows))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        results = await asyncio.gather(*(adapter.latest(symbol) for symbol in ('ES=F', 'NQ=F')))
        for result in results:
            assert result['status'] == 'ok'
            assert result['data']['value'] == pytest.approx(100.0)
            assert result['data']['sparkline'] == []
    finally:
        await adapter.close()
        await http.close()


async def test_response_size_is_bounded_before_json_parse():
    async def handler(request):
        return httpx.Response(200, content=b'x' * (2 * 1024 * 1024 + 1))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        with pytest.raises(SourceError) as caught:
            await adapter.batch.quote('ES=F')
        assert caught.value.code == 'invalid_data'
    finally:
        await adapter.close()
        await http.close()


async def test_429_sets_shared_cooldown_and_never_floods_chart():
    spark_calls, chart_calls = [], []

    async def handler(request):
        if request.url.path == '/v7/finance/spark':
            spark_calls.append(1)
            return httpx.Response(429, headers={'Retry-After': '90'})
        chart_calls.append(1)
        return httpx.Response(200, json=chart_body('ES=F'))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        first = await adapter.latest('ES=F')
        assert first['status'] == 'unavailable'
        assert first['diagnostics'][0]['code'] == 'rate_limited'
        assert chart_calls == [] and spark_calls == [1]
        wait = http.cooldowns['query1.finance.yahoo.com'] - time.monotonic()
        assert 80 <= wait <= 90
        second = await adapter.latest('NQ=F')
        assert second['status'] == 'unavailable'
        assert second['diagnostics'][0]['code'] == 'source_backoff'
        assert spark_calls == [1] and chart_calls == []
    finally:
        await adapter.close()
        await http.close()


async def test_primary_deadline_includes_blocked_shared_semaphore(monkeypatch):
    calls = []

    async def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=spark_body([('ES=F', node('ES=F'))]))

    monkeypatch.setattr(sentiment_module, 'PRIMARY_BUDGET', 0.15)
    http = FakeHttp(handler)
    for _ in range(6):
        await http.semaphore.acquire()
    adapter = MarketSentimentAdapter(http)
    try:
        started = asyncio.get_running_loop().time()
        result = await adapter.latest('ES=F')
        elapsed = asyncio.get_running_loop().time() - started
        assert elapsed < 0.8
        assert result['status'] == 'unavailable'
        assert calls == []  # 没拿到信号量，未发出请求，也未另行 chart 重试
    finally:
        for _ in range(6):
            http.semaphore.release()
        await asyncio.sleep(0.05)
        assert not adapter.batch._entries and not adapter.batch._active
        await adapter.close()
        await http.close()


async def test_singleflight_returns_independent_deep_copies():
    calls = []

    async def handler(request):
        calls.append(request.url.params['symbols'])
        await asyncio.sleep(0.02)
        return httpx.Response(200, json=spark_body([('ES=F', node('ES=F'))]))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        first, second = await asyncio.gather(adapter.latest('ES=F'), adapter.latest('ES=F'))
        assert len(calls) == 1
        assert first['data'] == second['data']
        assert first is not second
        assert first['data'] is not second['data']
        assert first['data']['sparkline'] is not second['data']['sparkline']
    finally:
        await adapter.close()
        await http.close()


async def test_waiter_cancellation_keeps_shared_inflight_for_peer():
    started, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def handler(request):
        calls.append(1)
        started.set()
        await release.wait()
        return httpx.Response(200, json=spark_body([('ES=F', node('ES=F'))]))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    first = asyncio.create_task(adapter.batch.quote('ES=F'))
    try:
        await started.wait()
        second = asyncio.create_task(adapter.batch.quote('ES=F'))
        await asyncio.sleep(0)
        assert adapter.batch._entries['ES=F'].refs == 2
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert calls == [1]
        assert adapter.batch._entries['ES=F'].refs == 1
        release.set()
        result = await second
        assert result['status'] == 'ok' and result['data']['value'] == pytest.approx(100.0)
        assert calls == [1]
    finally:
        release.set()
        await adapter.close()
        await http.close()


async def test_last_waiter_cancels_network_task_and_close_keeps_shared_client():
    started, never = asyncio.Event(), asyncio.Event()
    calls = []

    async def handler(request):
        calls.append(1)
        started.set()
        await never.wait()
        return httpx.Response(200, json=spark_body([('ES=F', node('ES=F'))]))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    task = asyncio.create_task(adapter.batch.quote('ES=F'))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.05)
    assert calls == [1]
    assert adapter.batch._entries == {} and adapter.batch._active == set()
    await adapter.close()
    assert http.client.is_closed is False
    await http.close()


async def test_queued_batches_are_bounded_to_two_active_tasks():
    symbols = [f'S{index:03d}' for index in range(90)]
    calls = []
    active = maximum = 0

    async def handler(request):
        nonlocal active, maximum
        packed = request.url.params['symbols'].split(',')
        calls.append(len(packed))
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0.05)
        active -= 1
        return httpx.Response(200, json=spark_body(
            [(symbol, node(symbol, 10.0)) for symbol in packed]))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        results = await asyncio.gather(*(adapter.batch.quote(symbol) for symbol in symbols))
        assert len(calls) == 5 and sum(calls) == 90 and all(size <= 18 for size in calls)
        assert maximum <= 2
        assert all(result['data']['value'] == pytest.approx(10.0) for result in results)
        assert {result['data']['symbol'] for result in results} == set(symbols)
    finally:
        await adapter.close()
        await http.close()


async def test_service_cache_hit_zero_new_calls_and_stale_keeps_original_time(tmp_path):
    service = Service(Store(tmp_path))
    calls = []

    class Adapter:
        async def latest(self, symbol):
            calls.append(symbol)
            return envelope({'symbol': symbol, 'value': 100}, 'Yahoo Finance',
                            timestamp='2026-10-02T00:00:00+00:00')

    service.market_sentiment = Adapter()
    try:
        first = await service.dashboard_quote('ES=F')
        second = await service.dashboard_quote('ES=F')
        assert calls == ['ES=F'] and first['data']['value'] == 100
        key = 'dashboard-latest-v2:ES=F'
        cached = await asyncio.to_thread(service.store.get, key)
        assert cached and cached[0]['timestamp'] == first['timestamp']

        old = copy.deepcopy(first)
        old['timestamp'] = '2026-10-01T00:00:00+00:00'
        old['retrieved_at'] = '2026-10-01T00:00:01+00:00'
        await asyncio.to_thread(service.store.put, key, old, time.time() - 100)

        async def failed(_):
            return envelope({'symbol': 'ES=F', 'value': None}, 'Yahoo Finance', 'unknown',
                            'unavailable', diagnostics=[{'provider': 'Yahoo Finance',
                                                         'code': 'source_backoff',
                                                         'message': '来源限流退避中'}])

        service.market_sentiment.latest = failed
        stale = await service.dashboard_quote('ES=F')
        assert stale['status'] == 'stale'
        assert stale['timestamp'] == old['timestamp']
        assert stale['retrieved_at'] == old['retrieved_at']
        assert stale['diagnostics'][0]['code'] == 'source_backoff'
        stored = await asyncio.to_thread(service.store.get, key)
        assert stored[0]['timestamp'] == old['timestamp']
    finally:
        await service.close()


async def test_lightweight_get_only_http_keeps_legacy_chart_path():
    class Source:
        def __init__(self):
            self.calls = []

        async def get(self, url, **kwargs):
            self.calls.append(url)
            return httpx.Response(200, json=chart_body('ES=F'))

    source = Source()
    adapter = MarketSentimentAdapter(source)
    try:
        result = await adapter.latest('ES=F')
        assert adapter.batch is None
        assert len(source.calls) == 1
        assert result['status'] == 'ok' and result['data']['value'] == pytest.approx(100.0)
        assert 'quote_transport' not in result['data']
    finally:
        await adapter.close()


async def test_cancel_before_merge_then_rejoin_never_duplicates_a_symbol(monkeypatch):
    from marketpilot.adapters import yahoo_quote_batch as batch_module
    monkeypatch.setattr(batch_module, 'MERGE_WINDOW', 0.2)
    calls = []

    async def handler(request):
        packed = request.url.params['symbols'].split(',')
        calls.append(packed)
        return httpx.Response(200, json=spark_body([(s, node(s)) for s in packed]))

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        old = asyncio.create_task(adapter.batch.quote('ES=F'))
        await asyncio.sleep(0)
        old.cancel()
        with pytest.raises(asyncio.CancelledError):
            await old
        # A canceled pre-merge symbol must not reappear across the18-symbol boundary.
        symbols = [f'B{i}' for i in range(17)] + ['ES=F']
        results = await asyncio.wait_for(asyncio.gather(
            *(adapter.batch.quote(s) for s in symbols)), 1)
        assert all(r['status'] == 'ok' for r in results)
        assert len(calls) == 1 and calls[0].count('ES=F') == 1
    finally:
        await adapter.close()
        await http.close()


@pytest.mark.parametrize('header,expected', [('Infinity', 60), ('NaN', 60), ('-999', 1), ('999999', 300)])
async def test_untrusted_retry_after_still_sets_shared_cooldown(header, expected):
    async def handler(request):
        return httpx.Response(429, headers={'Retry-After': header})

    http = FakeHttp(handler)
    adapter = MarketSentimentAdapter(http)
    try:
        started = time.monotonic()
        result = await adapter.latest('ES=F')
        assert result['diagnostics'][0]['code'] == 'rate_limited'
        assert expected - .1 <= http.cooldowns['query1.finance.yahoo.com'] - started <= expected + 1
        assert not http.chart_calls
    finally:
        await adapter.close()
        await http.close()
