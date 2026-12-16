"""Optional TradingView reference history: worker protocol, isolation and dispatch.

Every test is hermetic: no live TradingView/Yahoo request, no npm install and no
provider credential. The Node worker is replaced by a temporary Python script
started through a real child process, so protocol, cancellation, timeout and
process-reaping behaviour are exercised against the actual async plumbing.
"""
import asyncio
import json
import os
import sys
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import marketpilot.adapters.tradingview_history as tvh_module
from marketpilot import app as app_module
from marketpilot import service as service_module
from marketpilot.adapters.tradingview_history import TradingViewHistoryAdapter
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

FAKE_TEMPLATE = '''import json, os, sys, time
MODE = __MODE__
PAYLOAD = __PAYLOAD__
DIR = os.path.dirname(os.path.abspath(__file__))
MARKER = os.path.join(DIR, "first-done")
NOW = int(time.time())
INFO = {
    "name": "AAPL", "full_name": "BATS:AAPL", "pro_name": "NASDAQ:AAPL",
    "exchange": "Cboe One", "listed_exchange": "NASDAQ",
    "currency_code": "USD", "timezone": "America/New_York",
    "session": "0400-2000", "subsession_id": "extended", "type": "stock",
}
BARS = [
    {"time": 1700000000, "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 100},
    {"time": NOW, "open": 10.5, "high": 12.0, "low": 10.0, "close": 11.0, "volume": None},
]
with open(os.path.join(DIR, "seen-env.json"), "w", encoding="utf-8") as handle:
    json.dump(dict(os.environ), handle)
with open(os.path.join(DIR, "pids.log"), "a", encoding="utf-8") as handle:
    handle.write(str(os.getpid()) + "\\n")
first = False
if MODE.endswith("_first") and not os.path.exists(MARKER):
    first = True
    with open(MARKER, "w", encoding="utf-8") as handle:
        handle.write("1")
for line in sys.stdin:
    try:
        request = json.loads(line)
    except ValueError:
        continue
    rid = request.get("id")
    symbol = request.get("symbol")
    interval = request.get("interval")
    if MODE == "eof_first" and first:
        sys.exit(0)
    if MODE == "badjson_first" and first:
        sys.stdout.write("not-json\\n")
        sys.stdout.flush()
        continue
    if MODE == "oversize_first" and first:
        sys.stdout.write("x" * (2 * 1024 * 1024 + 16) + "\\n")
        sys.stdout.flush()
        continue
    if MODE == "delay_first" and first:
        time.sleep(1.5)
    response = {"id": rid, "status": "ok", "symbol": symbol, "interval": interval,
                "bars": BARS, "symbol_info": INFO}
    if PAYLOAD and (MODE == "payload" or (MODE == "payload_first" and first)):
        response.update(PAYLOAD)
    sys.stdout.write(json.dumps(response) + "\\n")
    sys.stdout.flush()
'''


@pytest.fixture(autouse=True)
def hermetic_proxy(monkeypatch):
    # Never consult the host proxy/NO_PROXY state unless a test overrides it.
    monkeypatch.setattr(tvh_module, 'getproxies', lambda: {})
    monkeypatch.setattr(tvh_module, 'proxy_bypass', lambda host: False)


def make_worker(tmp_path, mode='ok', payload=None, name=None):
    directory = tmp_path / (name or mode)
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / 'worker.py'
    script.write_text(
        FAKE_TEMPLATE.replace('__MODE__', repr(mode)).replace('__PAYLOAD__', repr(payload)),
        encoding='utf-8')
    return script, directory


def make_adapter(tmp_path, mode='ok', payload=None, timeout=5.0, name=None):
    script, directory = make_worker(tmp_path, mode, payload, name)
    return TradingViewHistoryAdapter(node=sys.executable, worker=script, timeout=timeout), directory


def seen_env(directory):
    return json.loads((directory / 'seen-env.json').read_text(encoding='utf-8'))


def seen_pids(directory):
    path = directory / 'pids.log'
    if not path.exists():
        return []
    return [int(line) for line in path.read_text(encoding='utf-8').split() if line.strip()]


def safe_bars(count=40):
    return [{'time': 1700000000 + index * 300, 'open': 100.0 + index, 'high': 101.0 + index,
             'low': 99.0 + index, 'close': 100.5 + index, 'volume': 100} for index in range(count)]


def info_payload(**overrides):
    info = {
        'name': 'AAPL', 'full_name': 'BATS:AAPL', 'pro_name': 'NASDAQ:AAPL',
        'exchange': 'Cboe One', 'listed_exchange': 'NASDAQ',
        'currency_code': 'USD', 'timezone': 'America/New_York',
        'session': '0400-2000', 'subsession_id': 'extended', 'type': 'stock',
    }
    info.update(overrides)
    return {'symbol_info': info}


async def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError('condition was not reached in time')


# --------------------------------------------------------------------- worker
async def test_reference_bars_metadata_bats_and_worker_reuse(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'ok')
    try:
        first = await adapter.history('NASDAQ:AAPL', '5m')
        pid = adapter._proc.pid
        assert first['status'] == 'ok'
        assert first['source'] == 'TradingView reference (anonymous; Cboe One)'
        assert first['delay_level'] == 'unknown' and first['delay'] == 'unknown'
        assert first['timestamp_basis'] == 'last_bar_open'
        data = first['data']
        assert data['ticker'] == 'AAPL' and data['interval'] == '5m'
        assert data['meta'] == {
            'currency': 'USD', 'requested_symbol': 'NASDAQ:AAPL', 'actual_symbol': 'BATS:AAPL',
            'listing_exchange': 'NASDAQ', 'market_data_exchange': 'Cboe One',
            'exchangeTimezoneName': 'America/New_York', 'requested_adjustment': 'splits',
            'requested_session': 'extended', 'returned_session': '0400-2000',
            'subsession_id': 'extended', 'authentication': 'anonymous',
        }
        bars = data['bars']
        assert [bar['time'] for bar in bars] == [1700000000, bars[-1]['time']]
        assert bars[-1]['time'] > bars[0]['time']
        assert bars[0]['closed_when_fetched'] is True
        assert bars[-1]['closed_when_fetched'] is False
        assert bars[-1]['available_at'] > bars[-1]['time']
        assert bars[1]['volume'] is None and bars[0]['volume'] == 100.0
        second = await adapter.history('NASDAQ:AAPL', '5m')
        assert second['status'] == 'ok'
        assert adapter._proc.pid == pid
        assert seen_pids(directory) == [pid]
    finally:
        await adapter.close()
    assert adapter._proc is None


async def test_child_environment_is_allowlisted(tmp_path, monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'do-not-forward')
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('HTTPS_PROXY', 'http://127.0.0.1:9')
    adapter, directory = make_adapter(tmp_path, 'ok')
    try:
        assert (await adapter.history('NASDAQ:AAPL', '5m'))['status'] == 'ok'
    finally:
        await adapter.close()
    environ = seen_env(directory)
    allowed = set(tvh_module.ENV_ALLOWLIST) | {'MARKETPILOT_TV_PROXY'}
    # macOS Python itself adds __CF_USER_TEXT_ENCODING during locale bootstrap;
    # it is not inherited from the parent environment.
    assert set(environ) - {'__CF_USER_TEXT_ENCODING'} <= allowed
    assert 'DEEPSEEK_API_KEY' not in environ and 'HOME' not in environ
    assert 'HTTPS_PROXY' not in environ and 'MARKETPILOT_TV_PROXY' not in environ


async def test_local_proxy_is_forwarded_only_to_the_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(tvh_module, 'getproxies', lambda: {'https': 'http://127.0.0.1:17890'})
    monkeypatch.setattr(tvh_module, 'proxy_bypass', lambda host: False)
    adapter, directory = make_adapter(tmp_path, 'ok')
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
    finally:
        await adapter.close()
    assert seen_env(directory)['MARKETPILOT_TV_PROXY'] == 'http://127.0.0.1:17890'
    assert '17890' not in json.dumps(result, ensure_ascii=False)


async def test_non_http_proxy_is_rejected_without_going_direct(tmp_path, monkeypatch):
    monkeypatch.setattr(tvh_module, 'getproxies', lambda: {'https': 'socks5://127.0.0.1:1080'})
    monkeypatch.setattr(tvh_module, 'proxy_bypass', lambda host: False)
    adapter, directory = make_adapter(tmp_path, 'ok')
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'proxy_unsupported'
    assert seen_pids(directory) == []


async def test_proxy_lookup_failure_is_safe_and_starts_no_worker(tmp_path, monkeypatch):
    secret = 'http://user:do-not-print@127.0.0.1:9'

    def broken():
        raise RuntimeError(secret)

    monkeypatch.setattr(tvh_module, 'getproxies', broken)
    adapter, directory = make_adapter(tmp_path, 'ok')
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'proxy_unavailable'
    assert seen_pids(directory) == []
    assert 'do-not-print' not in json.dumps(result, ensure_ascii=False)


async def test_proxy_bypass_failure_is_safe_and_starts_no_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(tvh_module, 'getproxies', lambda: {'https': 'http://127.0.0.1:17890'})

    def broken(host):
        raise RuntimeError('secret bypass detail')

    monkeypatch.setattr(tvh_module, 'proxy_bypass', broken)
    adapter, directory = make_adapter(tmp_path, 'ok')
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'proxy_bypass_unavailable'
    assert seen_pids(directory) == []
    assert 'secret bypass detail' not in json.dumps(result, ensure_ascii=False)


async def test_unknown_worker_error_code_is_protocol_invalid_without_echo(tmp_path):
    payload = {'status': 'error', 'code': 'SYNTHETIC_SECRET_CODE'}
    adapter, _ = make_adapter(tmp_path, 'payload_first', payload)
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'protocol_invalid'
    assert 'SYNTHETIC_SECRET_CODE' not in json.dumps(result, ensure_ascii=False)


async def test_symbol_info_keeps_real_session_and_allows_missing_listing(tmp_path):
    payload = info_payload(session=None, listed_exchange=None)
    adapter, _ = make_adapter(tmp_path, 'payload_first', payload)
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
    finally:
        await adapter.close()
    assert result['status'] == 'ok'
    meta = result['data']['meta']
    assert meta['returned_session'] is None
    assert meta['subsession_id'] == 'extended'
    assert meta['listing_exchange'] is None


async def test_connect_timeout_resets_worker_and_next_request_rebuilds(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'delay_first', timeout=0.3)
    try:
        first = await adapter.history('NASDAQ:AAPL', '5m')
        assert first['status'] == 'unavailable'
        assert first['diagnostics'][0]['code'] == 'worker_timeout'
        assert adapter._proc is None
        second = await adapter.history('NASDAQ:AAPL', '5m')
        assert second['status'] == 'ok'
    finally:
        await adapter.close()
    pids = seen_pids(directory)
    assert len(pids) == 2 and pids[0] != pids[1]


@pytest.mark.parametrize('mode,payload,code', [
    ('badjson_first', None, 'protocol_invalid'),
    ('oversize_first', None, 'protocol_oversize'),
    ('eof_first', None, 'worker_eof'),
    ('payload_first', {'id': 'other'}, 'protocol_mismatch'),
    ('payload_first', {'symbol': 'NYSE:AAPL'}, 'protocol_mismatch'),
    ('payload_first', {'status': 'error', 'code': 'TIMEOUT'}, 'provider_error'),
    ('payload_first', {'bars': []}, 'empty_data'),
    ('payload_first', {'bars': [
        {'time': 1700000100, 'open': 1, 'high': 2, 'low': 1, 'close': 2, 'volume': 1},
        {'time': 1700000100, 'open': 1, 'high': 2, 'low': 1, 'close': 2, 'volume': 1}]}, 'invalid_data'),
    ('payload_first', {'bars': [
        {'time': 1700000100, 'open': 5, 'high': 4, 'low': 1, 'close': 2, 'volume': 1}]}, 'invalid_data'),
    ('payload_first', {'bars': [
        {'time': 1700000100, 'open': 1, 'high': 2, 'low': 1, 'close': 2, 'volume': -1}]}, 'invalid_data'),
    ('payload_first', {'symbol_info': {'full_name': 'BATS:MSFT', 'pro_name': 'NASDAQ:AAPL',
        'exchange': 'Cboe One', 'listed_exchange': 'NASDAQ', 'currency_code': 'USD',
        'timezone': 'America/New_York', 'subsession_id': 'extended'}}, 'symbol_mismatch'),
    ('payload_first', {'symbol_info': {'full_name': 'BATS:AAPL', 'pro_name': 'NYSE:AAPL',
        'exchange': 'Cboe One', 'listed_exchange': 'NASDAQ', 'currency_code': 'USD',
        'timezone': 'America/New_York', 'subsession_id': 'extended'}}, 'symbol_mismatch'),
    ('payload_first', {'symbol_info': {'full_name': 'BATS:AAPL', 'pro_name': 'NASDAQ:AAPL',
        'exchange': 'Cboe One', 'listed_exchange': 'NASDAQ', 'currency_code': 'EUR',
        'timezone': 'America/New_York', 'subsession_id': 'extended'}}, 'currency_mismatch'),
    ('payload_first', {'symbol_info': {'full_name': 'BATS:AAPL', 'pro_name': 'NASDAQ:AAPL',
        'exchange': 'Cboe One', 'listed_exchange': 'NASDAQ', 'currency_code': 'USD',
        'timezone': 'UTC', 'subsession_id': 'extended'}}, 'timezone_mismatch'),
    ('payload_first', info_payload(full_name='OTC:AAPL'), 'invalid_data'),
    ('payload_first', info_payload(session=123), 'invalid_data'),
    ('payload_first', info_payload(subsession_id=42), 'invalid_data'),
    ('payload_first', info_payload(listed_exchange='NYSE'), 'symbol_mismatch'),
])
async def test_bad_protocol_or_data_degrades_and_next_request_rebuilds(tmp_path, mode, payload, code):
    adapter, directory = make_adapter(tmp_path, mode, payload, timeout=2.0)
    try:
        first = await adapter.history('NASDAQ:AAPL', '5m')
        assert first['status'] == 'unavailable'
        assert first['data']['bars'] == [] and first['timestamp'] is None
        assert first['diagnostics'][0]['code'] == code
        assert adapter._proc is None
        second = await adapter.history('NASDAQ:AAPL', '5m')
        assert second['status'] == 'ok'
    finally:
        await adapter.close()
    pids = seen_pids(directory)
    assert len(pids) == 2 and pids[0] != pids[1]


async def test_queued_cancel_does_not_kill_the_active_request(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'delay_first', timeout=3.0)
    try:
        active = asyncio.create_task(adapter.history('NASDAQ:AAPL', '5m'))
        await wait_until(lambda: adapter._proc is not None)
        await asyncio.sleep(0.05)
        queued = asyncio.create_task(adapter.history('NASDAQ:AAPL', '5m'))
        await asyncio.sleep(0.05)
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await queued
        result = await active
        assert result['status'] == 'ok'
        assert adapter._proc is not None and adapter._proc.returncode is None
    finally:
        await adapter.close()
    assert len(seen_pids(directory)) == 1


async def test_cancel_while_holding_semaphore_terminates_worker(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'delay_first', timeout=3.0)
    try:
        active = asyncio.create_task(adapter.history('NASDAQ:AAPL', '5m'))
        await wait_until(lambda: adapter._proc is not None)
        await asyncio.sleep(0.05)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await active
        assert adapter._proc is None
        assert (await adapter.history('NASDAQ:AAPL', '5m'))['status'] == 'ok'
    finally:
        await adapter.close()
    pids = seen_pids(directory)
    assert len(pids) == 2 and pids[0] != pids[1]


async def test_close_while_spawn_is_completing_reaps_the_new_worker(tmp_path, monkeypatch):
    """Counterexample: spawn has created the child but not returned when close runs."""
    adapter, _ = make_adapter(tmp_path, 'ok')
    original = asyncio.create_subprocess_exec
    started = asyncio.Event()
    release = asyncio.Event()
    created = []

    async def gated(*args, **kwargs):
        started.set()
        await release.wait()
        proc = await original(*args, **kwargs)
        created.append(proc)
        return proc

    monkeypatch.setattr(asyncio, 'create_subprocess_exec', gated)
    try:
        request = asyncio.create_task(adapter.history('NASDAQ:AAPL', '5m'))
        await started.wait()
        closing = asyncio.create_task(adapter.close())
        await wait_until(lambda: adapter.closed)
        release.set()
        await closing
        result = await request
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'closed'
    assert len(created) == 1 and created[0].returncode is not None
    assert adapter._proc is None


async def test_cancel_while_spawn_is_completing_reaps_the_new_worker(tmp_path, monkeypatch):
    adapter, _ = make_adapter(tmp_path, 'ok')
    original = asyncio.create_subprocess_exec
    started = asyncio.Event()
    release = asyncio.Event()
    created = []

    async def gated(*args, **kwargs):
        started.set()
        await release.wait()
        proc = await original(*args, **kwargs)
        created.append(proc)
        return proc

    monkeypatch.setattr(asyncio, 'create_subprocess_exec', gated)
    try:
        request = asyncio.create_task(adapter.history('NASDAQ:AAPL', '5m'))
        await started.wait()
        request.cancel()
        await asyncio.sleep(0.05)
        assert not request.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await request
    finally:
        await adapter.close()
    assert len(created) == 1 and created[0].returncode is not None
    assert adapter._proc is None


async def test_close_while_waiting_for_reader_terminates_worker(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'delay_first', timeout=5.0)
    try:
        request = asyncio.create_task(adapter.history('NASDAQ:AAPL', '5m'))
        await wait_until(lambda: adapter._proc is not None)
        await asyncio.sleep(0.05)
        pid = adapter._proc.pid
        await adapter.close()
        result = await request
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert adapter._proc is None
    assert pid in seen_pids(directory)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert (await adapter.history('NASDAQ:AAPL', '5m'))['diagnostics'][0]['code'] == 'closed'



    adapter, _ = make_adapter(tmp_path, 'ok')
    assert (await adapter.history('NASDAQ:AAPL', '5m'))['status'] == 'ok'
    await adapter.close()
    await adapter.close()
    assert adapter._proc is None
    result = await adapter.history('NASDAQ:AAPL', '5m')
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'closed'


# -------------------------------------------------------------------- service
@pytest.fixture
async def service(tmp_path):
    instance = Service(Store(tmp_path))
    yield instance
    await instance.close()


async def test_default_history_never_touches_the_optional_source(service):
    calls = []

    async def market_history(symbol, interval, **kwargs):
        calls.append((symbol, interval))
        return envelope({'ticker': symbol, 'interval': interval, 'bars': safe_bars()},
                        'Yahoo Finance', 'historical')

    async def forbidden(*args, **kwargs):
        raise AssertionError('optional TradingView source must not run by default')

    service.market.history = market_history
    service.tradingview.quote = forbidden
    service.tradingview_history.history = forbidden
    result = await service.history('AAPL', '5m', persist_snapshot=False)
    assert result['status'] == 'ok'
    assert calls == [('AAPL', '5m')]
    assert service.store.get('history-tv-reference-v1:AAPL:5m:anonymous:splits:extended:America_New_York') is None


async def test_reference_history_uses_only_the_explicit_source_and_separate_cache(service):
    scanned = []
    read = []

    async def scanner(symbol):
        scanned.append(symbol)
        return envelope({'tradingview_symbol': 'NASDAQ:AAPL', 'listing_exchange': 'NASDAQ'},
                        'TradingView scanner', 'unknown')

    async def reader(qualified, interval):
        read.append((qualified, interval))
        return envelope({'ticker': 'AAPL', 'interval': interval, 'bars': safe_bars(),
                         'meta': {'actual_symbol': 'BATS:AAPL'}},
                        'TradingView reference (anonymous; Cboe One)', 'unknown')

    async def forbidden(*args, **kwargs):
        raise AssertionError('default history must not run for the reference source')

    def no_snapshot(*args, **kwargs):
        raise AssertionError('reference history must not write a history snapshot')

    service.tradingview.quote = scanner
    service.tradingview_history.history = reader
    service.market.history = forbidden
    service.store.save = no_snapshot

    first = await service.reference_history('AAPL', '5m')
    assert first['status'] == 'ok'
    assert first['data']['indicators']
    assert read == [('NASDAQ:AAPL', '5m')]
    second = await service.reference_history('AAPL', '5m')
    assert second['status'] == 'ok'
    assert read == [('NASDAQ:AAPL', '5m')]
    assert scanned == ['AAPL']
    key = 'history-tv-reference-v1:AAPL:5m:anonymous:splits:extended:America_New_York'
    assert service.store.get(key) is not None
    assert service.store.get('history-v3:AAPL:5m') is None
    assert service.store.history('price_history', 'AAPL') == []


@pytest.mark.parametrize('resolved', [
    None,
    envelope({'tradingview_symbol': None}, 'TradingView scanner', 'unknown', 'unavailable'),
    envelope({'tradingview_symbol': 'BATS:AAPL'}, 'TradingView scanner', 'unknown'),
    envelope({'tradingview_symbol': 'NYSE:MSFT'}, 'TradingView scanner', 'unknown'),
    envelope({'tradingview_symbol': 'OTC:AAPL'}, 'TradingView scanner', 'unknown'),
    envelope({'tradingview_symbol': 42}, 'TradingView scanner', 'unknown'),
])
async def test_unconfirmed_listing_never_requests_history(service, resolved):
    async def scanner(symbol):
        return resolved

    async def forbidden(*args, **kwargs):
        raise AssertionError('history must not be requested without an exact US listing')

    service.tradingview.quote = scanner
    service.tradingview_history.history = forbidden
    result = await service.reference_history('AAPL', '5m')
    assert result['status'] == 'unavailable'
    assert result['data']['bars'] == [] and result['timestamp'] is None
    assert '交易所' in result['data']['reason']


async def test_scanner_failure_is_an_explicit_unavailable(service):
    async def scanner(symbol):
        raise RuntimeError('fixture')

    async def forbidden(*args, **kwargs):
        raise AssertionError('history must not be requested after scanner failure')

    service.tradingview.quote = scanner
    service.tradingview_history.history = forbidden
    result = await service.reference_history('AAPL', '5m')
    assert result['status'] == 'unavailable'
    assert result['data']['bars'] == []


async def test_reference_history_chain_is_bounded(service, monkeypatch):
    monkeypatch.setattr(service_module, 'HISTORY_TIMEOUT', 0.05)

    async def scanner(symbol):
        return envelope({'tradingview_symbol': 'NASDAQ:AAPL'}, 'TradingView scanner', 'unknown')

    async def slow(*args, **kwargs):
        await asyncio.Future()

    service.tradingview.quote = scanner
    service.tradingview_history.history = slow
    result = await asyncio.wait_for(service.reference_history('AAPL', '5m'), 1.0)
    assert result['status'] == 'unavailable'
    assert result['data']['bars'] == []


async def test_service_close_collects_the_optional_worker(service):
    calls = []

    async def close():
        calls.append('closed')

    service.tradingview_history.close = close
    await service.close()
    assert calls == ['closed']


# ------------------------------------------------------------------------ api
def test_history_api_dispatches_provider_and_rejects_invalid(tmp_path, monkeypatch):
    calls = []

    class TestService(Service):
        def __init__(self):
            super().__init__(Store(tmp_path))

        async def history(self, symbol, interval='1d'):
            calls.append(('yahoo', symbol, interval))
            return envelope({'ticker': symbol, 'bars': []}, 'Yahoo Finance', 'historical')

        async def reference_history(self, symbol, interval='1d'):
            calls.append(('tradingview', symbol, interval))
            return envelope({'ticker': symbol, 'bars': []}, 'TradingView reference', 'unknown')

    monkeypatch.setattr(app_module, 'Service', TestService)
    with TestClient(app_module.app) as client:
        response = client.get('/api/history/AAPL?interval=5m&provider=tradingview')
        assert response.status_code == 200
        assert calls[-1] == ('tradingview', 'AAPL', '5m')
        response = client.get('/api/history/AAPL?interval=5m')
        assert response.status_code == 200
        assert calls[-1] == ('yahoo', 'AAPL', '5m')
        assert client.get('/api/history/AAPL?provider=bogus').status_code == 422


async def test_reference_invalid_interval_does_not_resolve_or_start_worker(service):
    async def forbidden(*args,**kwargs):
        pytest.fail('invalid period must be rejected before source IO')
    service.tradingview.quote=forbidden
    service.tradingview_history.history=forbidden
    result=await service.reference_history('AAPL','invalid-period')
    assert result['status']=='unavailable' and result['timestamp'] is None
    assert not result['data']['bars'] and service.tradingview_history._proc is None
