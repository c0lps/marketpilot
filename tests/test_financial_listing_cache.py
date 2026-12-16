"""Fresh TradingView quote rows reused as the standardized-financials listing.

Hermetic: temporary ``Store`` and stubs only; no provider, worker, cookie or net.
The validator is pure, and the service tests prove that a qualifying row removes
exactly one scanner call while every rejection keeps the original bounded path.
"""
import asyncio
import math
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from marketpilot.financial_listing_cache import (EXCHANGES, FRESH_SECONDS, SOURCES,
                                                 fresh_listing_qualified)
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

FINANCIAL_SOURCE = 'TradingView standardized financial reference (anonymous)'
AUTH = 'TradingView authenticated scanner'
ANON = 'TradingView scanner (anonymous)'


# --------------------------------------------------------------- validator
def row(symbol='AAPL', exchange='NASDAQ', source=AUTH, status='ok',
        updated=None, retrieved_at=None, data_extra=None, extra=None):
    stamp = datetime.now(timezone.utc)
    payload = envelope({'ticker': symbol, 'price': 123.45, 'currency': 'USD',
                        'tradingview_symbol': exchange + ':' + symbol,
                        'listing_exchange': exchange},
                       source, 'unknown', status)
    payload['retrieved_at'] = retrieved_at if retrieved_at is not None else stamp.isoformat()
    payload.update(data_extra or {})
    payload.update(extra or {})
    return (payload, time.time() if updated is None else updated)


def test_fresh_rows_from_both_sources_and_both_allowed_statuses():
    for source in sorted(SOURCES):
        for status in ('ok', 'partial'):
            for age in (0.0, FRESH_SECONDS - 0.001):
                now = 1792470000.0
                cached = row(source=source, status=status, updated=now - age,
                             retrieved_at=datetime.fromtimestamp(now - age, timezone.utc).isoformat())
                assert fresh_listing_qualified(cached, 'AAPL', now) == 'NASDAQ:AAPL'
    assert SOURCES == {'TradingView authenticated scanner', 'TradingView scanner (anonymous)'}
    assert EXCHANGES == ('NASDAQ', 'NYSE', 'AMEX', 'CBOE')


@pytest.mark.parametrize('case', [
    'not_cached',
    'not_pair',
    'payload_not_dict',
    'updated_bool',
    'updated_nonfinite',
    'updated_huge_int',
    'updated_text',
    'updated_at_boundary',
    'updated_future',
    'now_nonfinite',
    'status_stale',
    'status_unavailable',
    'status_missing',
    'source_yahoo',
    'source_list',
    'source_generic_scanner',
    'source_trailing_space',
    'fallback_present',
    'error_present',
    'data_missing',
    'ticker_wrong',
    'ticker_missing',
    'qualified_missing',
    'qualified_otc',
    'qualified_other_symbol',
    'qualified_extra_part',
    'exchange_mismatch',
    'exchange_missing',
    'retrieved_missing',
    'retrieved_naive',
    'retrieved_invalid',
    'retrieved_expired',
    'retrieved_future',
])
def test_any_missing_wrong_or_nonfresh_row_is_rejected(case):
    now = 1792470000.0
    cached = row(updated=now, retrieved_at=datetime.fromtimestamp(now, timezone.utc).isoformat())
    if case == 'not_cached':
        cached = None
    elif case == 'not_pair':
        cached = ('too-short',)
    elif case == 'payload_not_dict':
        cached = ('not-a-payload', now)
    elif case == 'updated_bool':
        cached = (cached[0], True)
    elif case == 'updated_nonfinite':
        cached = (cached[0], math.nan)
    elif case == 'updated_huge_int':
        cached = (cached[0], 10**1000)
    elif case == 'updated_text':
        cached = (cached[0], '1790000000')
    elif case == 'updated_at_boundary':
        cached = (cached[0], now - FRESH_SECONDS)
    elif case == 'updated_future':
        cached = (cached[0], now + 1.0)
    elif case == 'now_nonfinite':
        return assert_rejected(cached, now_epoch=math.inf)
    elif case.startswith('status'):
        payload = dict(cached[0], status={'status_stale': 'stale', 'status_unavailable': 'unavailable',
                                          'status_missing': None}[case])
        if case == 'status_missing':
            payload.pop('status')
        cached = (payload, cached[1])
    elif case.startswith('source'):
        payload = dict(cached[0], source={'source_yahoo': 'Yahoo Finance', 'source_list': [],
                                          'source_generic_scanner': 'TradingView scanner',
                                          'source_trailing_space': AUTH + ' '}[case])
        cached = (payload, cached[1])
    elif case in ('fallback_present', 'error_present'):
        payload = dict(cached[0], fallback={'from': 'TradingView', 'reason': 'fixture'})
        if case == 'error_present':
            payload.pop('fallback')
            payload['error'] = 'TimeoutError'
        cached = (payload, cached[1])
    elif case in ('data_missing', 'ticker_wrong', 'ticker_missing', 'qualified_missing',
                  'qualified_otc', 'qualified_other_symbol', 'qualified_extra_part',
                  'exchange_mismatch', 'exchange_missing'):
        data = dict(cached[0]['data'])
        if case == 'data_missing':
            data = None
        elif case == 'ticker_wrong':
            data['ticker'] = 'MSFT'
        elif case == 'ticker_missing':
            data.pop('ticker')
        elif case == 'qualified_missing':
            data.pop('tradingview_symbol')
        elif case == 'qualified_otc':
            data['tradingview_symbol'] = 'OTC:AAPL'
        elif case == 'qualified_other_symbol':
            data['tradingview_symbol'] = 'NASDAQ:MSFT'
        elif case == 'qualified_extra_part':
            data['tradingview_symbol'] = 'NASDAQ:AAPL:extra'
        elif case == 'exchange_mismatch':
            data['listing_exchange'] = 'NYSE'
        else:
            data.pop('listing_exchange')
        cached = (dict(cached[0], data=data), cached[1])
    elif case.startswith('retrieved'):
        payload = dict(cached[0])
        payload['retrieved_at'] = {
            'retrieved_missing': None,
            'retrieved_naive': '2026-10-20T04:00:00',
            'retrieved_invalid': 'not-a-time',
            'retrieved_expired': datetime.fromtimestamp(now - FRESH_SECONDS, timezone.utc).isoformat(),
            'retrieved_future': datetime.fromtimestamp(now + 5, timezone.utc).isoformat(),
        }[case]
        if payload['retrieved_at'] is None:
            payload.pop('retrieved_at')
        cached = (payload, cached[1])
    else:  # pragma: no cover - guard against a typo in the case table
        raise AssertionError(case)
    assert_rejected(cached, now_epoch=now)


def assert_rejected(cached, now_epoch):
    before = repr(cached)
    assert fresh_listing_qualified(cached, 'AAPL', now_epoch) is None
    assert repr(cached) == before, 'validator must not mutate its input'


# ----------------------------------------------------------------- service
@pytest.fixture
async def service(tmp_path):
    instance = Service(Store(tmp_path))
    try:
        yield instance
    finally:
        await instance.close()


@pytest.fixture
def tradingview_provider(monkeypatch):
    monkeypatch.setenv('QUOTE_PROVIDER', 'tradingview')


def seed_quote(store, symbol='AAPL', exchange='NASDAQ', source=AUTH, status='ok',
               age=0.0, retrieved_at=None, quote_text='2026-10-20T04:00:00+00:00'):
    stamp = time.time() - age
    payload = envelope({'ticker': symbol, 'price': 123.45, 'currency': 'USD',
                        'tradingview_symbol': exchange + ':' + symbol,
                        'listing_exchange': exchange}, source, 'unknown', status)
    payload['retrieved_at'] = retrieved_at if retrieved_at is not None else \
        (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat()
    payload['quote_text_marker'] = quote_text
    key = 'quote-v4:tradingview:' + symbol
    store.put(key, payload, stamp)
    return payload, stamp


def financial_result(qualified, stamp='2026-10-20T04:10:11+00:00'):
    listed = qualified.split(':', 1)[1]
    result = envelope({'ticker': listed, 'company_symbol': listed,
                       'applicability': 'financial_reference',
                       'amount_currency': 'USD', 'quote_currency': None,
                       'issuer_reporting_currency': None, 'fx_rate': None,
                       'fx_conversion_verified': False, 'metrics': [], 'periods': {},
                       'quality': {'available_cells': 0, 'total_cells': 0,
                                   'missing_cells': 0, 'issue_count': 0, 'issues': []},
                       'limitations': [],
                       'eligibility': {'point_in_time': False, 'valuation': False}},
                      FINANCIAL_SOURCE, 'unknown')
    result['timestamp'] = None
    result['retrieved_at'] = stamp
    result['dataset_hash'] = 'worker-hash-' + listed
    return result


def scanner_stub(calls, mapping='NASDAQ', failure=None):
    async def quote(symbol):
        calls.append(symbol)
        if failure is not None:
            raise failure
        return envelope({'tradingview_symbol': mapping + ':' + symbol,
                         'listing_exchange': mapping}, 'TradingView scanner', 'unknown')
    return quote


async def test_fresh_same_source_quote_skips_scanner_and_keeps_worker_values(service, tradingview_provider):
    seeded, updated = seed_quote(service.store)
    scanner_calls, worker_calls = [], []

    async def forbidden_scanner(*args, **kwargs):
        raise AssertionError('a fresh same-symbol quote must not call the scanner')

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        return financial_result(qualified)

    def forbidden_save(*args, **kwargs):
        raise AssertionError('financials must not persist a snapshot/report')

    async def forbidden_summary(*args, **kwargs):
        raise AssertionError('financials must not trigger an LLM action')

    service.tradingview.quote = forbidden_scanner
    service.financial_reference.financials = fake_financials
    service.store.save = forbidden_save
    service.llm.cached_summary = forbidden_summary
    result = await service.financials('AAPL')
    assert worker_calls == ['NASDAQ:AAPL']
    assert result['status'] == 'ok'
    assert result['retrieved_at'] == '2026-10-20T04:10:11+00:00'
    assert result['data']['amount_currency'] == 'USD'
    assert result['dataset_hash'] == 'worker-hash-AAPL'
    assert 'snapshot' not in result
    assert service.store.history('price_history', 'AAPL') == []
    assert service.store.get('quote-v4:tradingview:AAPL') == (seeded, updated)


async def test_six_concurrent_financial_reads_share_one_worker_without_scanner(service, tradingview_provider):
    seeded, updated = seed_quote(service.store)
    worker_calls = []

    async def forbidden_scanner(*args, **kwargs):
        raise AssertionError('concurrent financial reads must not call the scanner')

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        await asyncio.sleep(0.05)
        return financial_result(qualified)

    service.tradingview.quote = forbidden_scanner
    service.financial_reference.financials = fake_financials
    results = await asyncio.gather(*(service.financials('AAPL') for _ in range(6)))
    assert worker_calls == ['NASDAQ:AAPL']
    assert [r['status'] for r in results] == ['ok'] * 6
    assert service.store.get('quote-v4:tradingview:AAPL') == (seeded, updated)
    assert service.locks.entries == {}


@pytest.mark.parametrize('overrides', [
    {'status': 'stale'},
    {'status': 'partial', 'source': 'Yahoo Finance'},
    {'source': 'TradingView scanner'},
    {'source': []},
    {'source': AUTH + ' '},
    {'age': FRESH_SECONDS},
    {'retrieved_at': '2026-10-20T03:00:00+00:00'},
    {'retrieved_at': '2026-10-20T04:00:00'},
    {'exchange': 'OTC'},
    {'retrieved_at': 'future'},
])
async def test_rejected_rows_fall_back_to_exactly_one_scanner_and_worker(tmp_path, monkeypatch, overrides):
    monkeypatch.setenv('QUOTE_PROVIDER', 'tradingview')
    service = Service(Store(tmp_path))
    try:
        overrides = dict(overrides)
        if overrides.get('retrieved_at') == 'future':
            overrides['retrieved_at'] = (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat()
        seed_quote(service.store, **overrides)
        scanner_calls, worker_calls = [], []

        async def fake_financials(qualified):
            worker_calls.append(qualified)
            return financial_result(qualified)

        service.tradingview.quote = scanner_stub(scanner_calls, mapping='NYSE')
        service.financial_reference.financials = fake_financials
        result = await service.financials('AAPL')
        assert scanner_calls == ['AAPL']
        assert worker_calls == ['NYSE:AAPL'], 'must use the fresh scanner mapping, not a rejected cache row'
        assert result['status'] == 'ok'
    finally:
        await service.close()


async def test_scanner_failure_with_rejected_row_is_unavailable_without_worker(tmp_path, monkeypatch):
    monkeypatch.setenv('QUOTE_PROVIDER', 'tradingview')
    service = Service(Store(tmp_path))
    try:
        seed_quote(service.store, age=FRESH_SECONDS)
        worker_calls = []

        async def forbidden_worker(qualified):
            worker_calls.append(qualified)
            raise AssertionError('no worker when the listing is unconfirmed')

        service.tradingview.quote = scanner_stub([], failure=RuntimeError('fixture'))
        service.financial_reference.financials = forbidden_worker
        result = await service.financials('AAPL')
        assert result['status'] == 'unavailable'
        assert result['timestamp'] is None
        assert worker_calls == []
        assert '交易所' in result['data']['reason']
    finally:
        await service.close()


async def test_other_provider_never_reads_the_tradingview_cache(service, monkeypatch):
    monkeypatch.setenv('QUOTE_PROVIDER', 'yahoo')
    seeded, updated = seed_quote(service.store)
    scanner_calls, worker_calls = [], []

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        return financial_result(qualified)

    original_get = service.store.get
    quote_reads = []

    def counting_get(key):
        if key.startswith('quote-v4:'):
            quote_reads.append(key)
        return original_get(key)

    service.store.get = counting_get
    service.tradingview.quote = scanner_stub(scanner_calls, mapping='NYSE')
    service.financial_reference.financials = fake_financials
    result = await service.financials('AAPL')
    assert scanner_calls == ['AAPL']
    assert worker_calls == ['NYSE:AAPL']
    assert result['status'] == 'ok'
    assert quote_reads == [], 'a non-TradingView provider must not read the TradingView quote cache'
    assert service.store.get('quote-v4:tradingview:AAPL') == (seeded, updated)


async def test_known_etf_short_circuits_before_cache_and_providers(service, tradingview_provider):
    seed_quote(service.store, symbol='SPY', exchange='AMEX')

    def forbidden_get(key):
        raise AssertionError('known ETF read must not touch any cache: ' + key)

    async def forbidden(*args, **kwargs):
        raise AssertionError('known ETF must not touch a provider or the worker')

    service.store.get = forbidden_get
    service.tradingview.quote = forbidden
    service.financial_reference.financials = forbidden
    result = await service.financials('SPY')
    assert result['status'] == 'not_applicable'
    assert result['timestamp'] is None


async def test_financial_cache_hit_does_not_read_the_quote_again(service, tradingview_provider):
    seed_quote(service.store)
    worker_calls, quote_reads = [], []
    original_get = service.store.get

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        return financial_result(qualified)

    def counting_get(key):
        if key.startswith('quote-v4:'):
            quote_reads.append(key)
        return original_get(key)

    service.tradingview.quote = scanner_stub([])
    service.financial_reference.financials = fake_financials
    service.store.get = counting_get
    assert (await service.financials('AAPL'))['status'] == 'ok'
    assert (await service.financials('AAPL'))['status'] == 'ok'
    assert quote_reads == ['quote-v4:tradingview:AAPL']
    assert worker_calls == ['NASDAQ:AAPL']


async def test_quote_cache_read_exception_falls_back_to_the_scanner(service, tradingview_provider):
    seed_quote(service.store)
    scanner_calls, worker_calls = [], []
    original_get = service.store.get

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        return financial_result(qualified)

    def flaky_get(key):
        if key.startswith('quote-v4:'):
            raise RuntimeError('fixture cache read failure')
        return original_get(key)

    service.store.get = flaky_get
    service.tradingview.quote = scanner_stub(scanner_calls, mapping='NYSE')
    service.financial_reference.financials = fake_financials
    result = await service.financials('AAPL')
    assert result['status'] == 'ok'
    assert scanner_calls == ['AAPL']
    assert worker_calls == ['NYSE:AAPL']


async def test_cancelled_slow_quote_cache_read_propagates_and_releases_the_lock(service, tradingview_provider):
    seed_quote(service.store)
    original_get = service.store.get
    entered, finished = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()

    def slow_get(key):
        if not key.startswith('quote-v4:'):
            return original_get(key)
        loop.call_soon_threadsafe(entered.set)
        try:
            assert release.wait(2.0), 'test did not release the cache read'
            return original_get(key)
        finally:
            loop.call_soon_threadsafe(finished.set)

    service.store.get = slow_get
    task = asyncio.create_task(service.financials('AAPL'))
    try:
        await asyncio.wait_for(entered.wait(), 1.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert service._cooldowns() == {}
        service.store.get = original_get
        scanner_calls, worker_calls = [], []

        async def fake_financials(qualified):
            worker_calls.append(qualified)
            return financial_result(qualified)

        service.tradingview.quote = scanner_stub(scanner_calls)
        service.financial_reference.financials = fake_financials
        assert (await service.financials('AAPL'))['status'] == 'ok'
        assert scanner_calls == [] and worker_calls == ['NASDAQ:AAPL']
        assert service.locks.entries == {}
    finally:
        release.set()
        await asyncio.wait_for(finished.wait(), 1.0)
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        service.store.get = original_get


async def test_cancelled_slow_scanner_propagates_without_cooldown_and_releases_the_lock(service, tradingview_provider):
    seed_quote(service.store, age=FRESH_SECONDS)
    entered = asyncio.Event()

    async def slow_scanner(symbol):
        entered.set()
        await asyncio.Future()

    service.tradingview.quote = slow_scanner
    task = asyncio.create_task(service.financials('AAPL'))
    await asyncio.wait_for(entered.wait(), 1.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert service._cooldowns() == {}
    scanner_calls, worker_calls = [], []

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        return financial_result(qualified)

    service.tradingview.quote = scanner_stub(scanner_calls)
    service.financial_reference.financials = fake_financials
    assert (await service.financials('AAPL'))['status'] == 'ok'
    assert scanner_calls == ['AAPL'] and worker_calls == ['NASDAQ:AAPL']
    assert service.locks.entries == {}


async def test_cancelled_slow_worker_propagates_and_releases_the_lock(service, tradingview_provider):
    seed_quote(service.store)
    entered = asyncio.Event()

    async def slow_worker(qualified):
        entered.set()
        await asyncio.Future()

    service.tradingview.quote = scanner_stub([])
    service.financial_reference.financials = slow_worker
    task = asyncio.create_task(service.financials('AAPL'))
    await asyncio.wait_for(entered.wait(), 1.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert service._cooldowns() == {}
    worker_calls = []

    async def fake_financials(qualified):
        worker_calls.append(qualified)
        return financial_result(qualified)

    service.financial_reference.financials = fake_financials
    assert (await service.financials('AAPL'))['status'] == 'ok'
    assert worker_calls == ['NASDAQ:AAPL']
    assert service.locks.entries == {}
