"""Cooperative per-request cancellation for the TradingView history worker.

Every case is hermetic: no live provider, credential, cookie or npm install.
The adapter is driven against a real child process (a Python fake worker, or the
real ``worker.mjs`` with a fake ``@mathieuc/tradingview`` package when Node is
available) so the stdin protocol, single reply per request and process reuse are
exercised end to end.

The previous batch's forced-reap helper and its assertions stay untouched; these
tests only cover the new cooperative path and its forced-reap fallback.
"""
import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

import marketpilot.adapters.tradingview_history as tvh_module
from marketpilot.adapters.tradingview_history import TradingViewHistoryAdapter

FAKE_TEMPLATE = '''import json, os, select, sys, time
MODE = __MODE__
DELAY = __DELAY__
DIR = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(DIR, "frames.log")
NOW = int(time.time())
def info_for(symbol):
    ticker = str(symbol).split(":")[-1]
    return {
        "name": ticker, "full_name": "BATS:" + ticker, "pro_name": symbol,
        "exchange": "Cboe One", "listed_exchange": "NASDAQ",
        "currency_code": "USD", "timezone": "America/New_York",
        "session": "0400-2000", "subsession_id": "extended", "type": "stock",
    }
BARS = [
    {"time": NOW - 7200, "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 100},
    {"time": NOW - 6900, "open": 10.5, "high": 12.0, "low": 10.0, "close": 11.0, "volume": 200},
]

def log(entry):
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\\n")

def emit(payload):
    log({"out": payload})
    sys.stdout.write(json.dumps(payload) + "\\n")
    sys.stdout.flush()

with open(os.path.join(DIR, "pids.log"), "a", encoding="utf-8") as handle:
    handle.write(str(os.getpid()) + "\\n")

active = None
while True:
    timeout = 0.02
    if active is not None:
        timeout = max(0.0, min(timeout, active["deadline"] - time.monotonic()))
    ready, _, _ = select.select([sys.stdin], [], [], timeout)
    if ready:
        line = sys.stdin.readline()
        if line == "":
            break
        try:
            request = json.loads(line)
        except ValueError:
            continue
        log({"in": request})
        if request.get("kind") == "cancel":
            if active is not None and request.get("id") == active["id"]:
                if MODE == "cooperative":
                    emit({"id": active["id"], "status": "error", "symbol": active["symbol"],
                          "interval": active["interval"], "code": "ABORTED"})
                    active = None
                elif MODE == "okrace":
                    emit({"id": active["id"], "status": "ok", "symbol": active["symbol"],
                          "interval": active["interval"], "bars": BARS, "symbol_info": info_for(active["symbol"])})
                    active = None
                elif MODE == "wrongid":
                    emit({"id": "stale-id", "status": "error", "symbol": active["symbol"],
                          "interval": active["interval"], "code": "ABORTED"})
                elif MODE == "wrongsymbol":
                    emit({"id": active["id"], "status": "error", "symbol": "NYSE:AAPL",
                          "interval": active["interval"], "code": "ABORTED"})
                elif MODE == "wronginterval":
                    emit({"id": active["id"], "status": "error", "symbol": active["symbol"],
                          "interval": "1d", "code": "ABORTED"})
                elif MODE == "badcode":
                    emit({"id": active["id"], "status": "error", "symbol": active["symbol"],
                          "interval": active["interval"], "code": "INVALID_STATE"})
                elif MODE == "legacy":
                    emit({"id": active["id"], "status": "error", "code": "INVALID_ARGUMENT"})
            # Unknown/stale ids are ignored and produce no frame at all.
            continue
        if active is not None:
            emit({"id": request.get("id"), "status": "error", "symbol": request.get("symbol"),
                  "interval": request.get("interval"), "code": "INVALID_STATE"})
            continue
        active = {"id": request.get("id"), "symbol": request.get("symbol"),
                  "interval": request.get("interval"),
                  "deadline": time.monotonic() + DELAY}
    if active is not None and time.monotonic() >= active["deadline"]:
        emit({"id": active["id"], "status": "ok", "symbol": active["symbol"],
              "interval": active["interval"], "bars": BARS, "symbol_info": info_for(active["symbol"])})
        active = None
'''


@pytest.fixture(autouse=True)
def hermetic_proxy(monkeypatch):
    monkeypatch.setattr(tvh_module, 'getproxies', lambda: {})
    monkeypatch.setattr(tvh_module, 'proxy_bypass', lambda host: False)


def make_adapter(tmp_path, mode='cooperative', delay=0.6, timeout=5.0, name=None):
    directory = tmp_path / (name or f'{mode}-{delay}')
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / 'worker.py'
    script.write_text(
        FAKE_TEMPLATE.replace('__MODE__', repr(mode)).replace('__DELAY__', repr(delay)),
        encoding='utf-8')
    return TradingViewHistoryAdapter(node=sys.executable, worker=script, timeout=timeout), directory


def frames(directory):
    path = directory / 'frames.log'
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


def inbound(directory, kind=None):
    entries = [entry['in'] for entry in frames(directory) if 'in' in entry]
    if kind is None:
        return entries
    return [entry for entry in entries if entry.get('kind') == kind]


def outbound(directory):
    return [entry['out'] for entry in frames(directory) if 'out' in entry]


def seen_pids(directory):
    path = directory / 'pids.log'
    if not path.exists():
        return []
    return [int(line) for line in path.read_text(encoding='utf-8').split() if line.strip()]


async def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError('condition was not reached in time')


def assert_dead(pid):
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


async def start_and_wait(adapter, directory, symbol='NASDAQ:AAPL', interval='5m'):
    task = asyncio.create_task(adapter.history(symbol, interval))
    await wait_until(lambda: adapter._proc is not None and inbound(directory))
    return task


# ---------------------------------------------------------------- cooperative
async def test_cooperative_cancel_keeps_warm_worker_for_next_symbol(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'cooperative', delay=1.0)
    try:
        task = await start_and_wait(adapter, directory)
        pid = adapter._proc.pid
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert adapter._proc is not None, 'a cooperative cancel must keep the shared worker'
        assert adapter._proc.pid == pid and adapter._proc.returncode is None
        second = await adapter.history('NASDAQ:MSFT', '5m')
        assert second['status'] == 'ok'
        assert adapter._proc.pid == pid
        assert seen_pids(directory) == [pid]
    finally:
        await adapter.close()

    commands = inbound(directory)
    assert [cmd.get('kind') for cmd in commands] == [None, 'cancel', None]
    assert len(outbound(directory)) == 2, 'exactly one reply per query and none for cancel'
    first_reply = outbound(directory)[0]
    assert first_reply['status'] == 'error' and first_reply['code'] == 'ABORTED'
    assert first_reply['id'] == commands[0]['id']
    assert first_reply['symbol'] == 'NASDAQ:AAPL' and first_reply['interval'] == '5m'
    assert outbound(directory)[1]['status'] == 'ok'
    assert outbound(directory)[1]['id'] == commands[2]['id']


async def test_late_cancel_is_ignored_and_adds_no_frames(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'cooperative', delay=0.1)
    try:
        assert (await adapter.history('NASDAQ:AAPL', '5m'))['status'] == 'ok'
        pid = adapter._proc.pid
        old_id = inbound(directory)[0]['id']
        # A cancel for a request that already replied must be silently ignored.
        adapter._proc.stdin.write(
            (json.dumps({'kind': 'cancel', 'id': old_id}, separators=(',', ':')) + '\n').encode())
        await adapter._proc.stdin.drain()
        await wait_until(lambda: inbound(directory, 'cancel'))
        assert (await adapter.history('NASDAQ:MSFT', '5m'))['status'] == 'ok'
        assert adapter._proc.pid == pid
    finally:
        await adapter.close()
    replies = outbound(directory)
    assert [reply['status'] for reply in replies] == ['ok', 'ok']
    assert len(replies) == 2, 'a stale cancel must not add a reply frame'


async def test_racing_normal_reply_is_drained_and_worker_kept(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'okrace', delay=1.0)
    try:
        task = await start_and_wait(adapter, directory)
        pid = adapter._proc.pid
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert adapter._proc is not None and adapter._proc.pid == pid
        assert (await adapter.history('NASDAQ:MSFT', '5m'))['status'] == 'ok'
        assert adapter._proc.pid == pid
    finally:
        await adapter.close()
    replies = outbound(directory)
    assert len(replies) == 2 and all(reply['status'] == 'ok' for reply in replies)
    assert len(seen_pids(directory)) == 1


@pytest.mark.parametrize('mode', ['ignore', 'wrongid', 'wrongsymbol', 'wronginterval', 'badcode', 'legacy'])
async def test_unusable_cancel_ack_forces_reap_and_rebuild(tmp_path, mode):
    adapter, directory = make_adapter(tmp_path, mode, delay=0.6, timeout=5.0)
    try:
        task = await start_and_wait(adapter, directory)
        pid = adapter._proc.pid
        task.cancel()
        started = time.monotonic()
        with pytest.raises(asyncio.CancelledError):
            await task
        elapsed = time.monotonic() - started
        assert adapter._proc is None, f'{mode} must not leave an unusable stream for the next request'
        assert elapsed < 3.0
        assert_dead(pid)
        second = await adapter.history('NASDAQ:AAPL', '5m')
        assert second['status'] == 'ok'
        new_pid = adapter._proc.pid
        assert new_pid != pid
        assert seen_pids(directory) == [pid, new_pid]
    finally:
        await adapter.close()


async def test_queued_cancel_sends_no_cancel_and_spares_active_request(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'cooperative', delay=0.6)
    try:
        first = await start_and_wait(adapter, directory)
        pid = adapter._proc.pid
        queued = asyncio.create_task(adapter.history('NASDAQ:MSFT', '5m'))
        await asyncio.sleep(0.05)
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await queued
        assert inbound(directory, 'cancel') == [], 'a queued cancel must not send a cancel command'
        assert adapter._proc is not None and adapter._proc.pid == pid
        assert (await first)['status'] == 'ok'
        assert adapter._proc.pid == pid
        assert len(seen_pids(directory)) == 1
    finally:
        await adapter.close()


async def test_close_after_cooperative_cancel_still_reaps(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'cooperative', delay=1.0)
    task = await start_and_wait(adapter, directory)
    pid = adapter._proc.pid
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert adapter._proc is not None and adapter._proc.pid == pid
    await adapter.close()
    assert adapter._proc is None
    assert_dead(pid)
    result = await adapter.history('NASDAQ:AAPL', '5m')
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'closed'


async def test_repeated_cancel_waits_for_the_cooperative_ack(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'cooperative', delay=1.0)
    try:
        task = await start_and_wait(adapter, directory)
        pid = adapter._proc.pid
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Repeated cancellation must not skip the ACK wait and reap a warm worker.
        assert adapter._proc is not None and adapter._proc.pid == pid
        reply = outbound(directory)[0]
        assert reply['status'] == 'error' and reply['code'] == 'ABORTED'
        assert len(inbound(directory, 'cancel')) == 1
    finally:
        await adapter.close()


async def test_repeated_cancel_still_reaps_when_ack_never_comes(tmp_path):
    adapter, directory = make_adapter(tmp_path, 'ignore', delay=1.5, timeout=5.0)
    try:
        task = await start_and_wait(adapter, directory)
        pid = adapter._proc.pid
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert adapter._proc is None
        assert_dead(pid)
        assert (await adapter.history('NASDAQ:AAPL', '5m'))['status'] == 'ok'
        assert adapter._proc.pid != pid
    finally:
        await adapter.close()


# ------------------------------------------------- real worker.mjs (if Node)
FAKE_PACKAGE_JSON = json.dumps({
    'name': '@mathieuc/tradingview',
    'version': '0.0.0-fake',
    'type': 'module',
    'main': 'index.mjs',
    "exports": {".": "./index.mjs"},
}, indent=2)

FAKE_PACKAGE = '''import {appendFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';

const DIR = dirname(fileURLToPath(import.meta.url));
const LOG = join(DIR, 'frames.log');
function infoFor(symbol) {
  const ticker = String(symbol).split(':').pop();
  return {
    name: ticker, full_name: `BATS:${ticker}`, pro_name: symbol,
    exchange: 'Cboe One', listed_exchange: 'NASDAQ', currency_code: 'USD',
    timezone: 'America/New_York', session: '0400-2000',
    subsession_id: 'extended', type: 'stock',
  };
}

function log(entry) {
  appendFileSync(LOG, JSON.stringify(entry) + '\\n');
}

export class TradingViewClient {
  constructor(options = {}) {
    this.options = options;
    this.isClosed = false;
  }
  async close() {
    this.isClosed = true;
    log({event: 'client-close'});
  }
}

export function createProxy() {
  return {};
}

export function watchCandles(query, handlers) {
  if (typeof handlers?.onData !== 'function') {
    return Promise.reject(Object.assign(new Error('onData'), {code: 'INVALID_ARGUMENT'}));
  }
  const ticker = String(query.symbol || '').split(':')[1];
  const delay = ticker === 'SLOW' ? 2500 : 120;
  const signal = query.signal;
  log({event: 'query', symbol: query.symbol, hasSignal: Boolean(signal)});
  return new Promise((resolve, reject) => {
    let settled = false;
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      if (error) reject(error);
      else resolve(value);
    };
    const onAbort = () => {
      log({event: 'abort', symbol: query.symbol});
      finish(Object.assign(new Error('aborted'), {code: 'ABORTED'}));
    };
    const timer = setTimeout(() => {
      const now = Math.floor(Date.now() / 1000);
      const latest = [
        {time: now - 600, open: 10, high: 11, low: 9, close: 10.5, volume: 100},
        {time: now - 300, open: 10.5, high: 12, low: 10, close: 11, volume: 200},
      ];
      log({event: 'ready', symbol: query.symbol});
      resolve({
        latest,
        symbolInfo: infoFor(query.symbol),
        stop: async () => { log({event: 'stop', symbol: query.symbol}); },
      });
    }, delay);
    if (signal?.aborted) { onAbort(); return; }
    signal?.addEventListener('abort', onAbort, {once: true});
  });
}
'''


def node_binary():
    return shutil.which('node')


def make_real_worker(tmp_path):
    node = node_binary()
    if not node:
        pytest.skip('Node.js is not installed; real worker protocol check skipped')
    source = Path(__file__).resolve().parents[1] / 'workers/tradingview-history/worker.mjs'
    if not source.is_file():
        pytest.skip('worker.mjs is missing')
    directory = tmp_path / 'real-worker'
    package = directory / 'node_modules/@mathieuc/tradingview'
    package.mkdir(parents=True)
    (directory / 'worker.mjs').write_text(source.read_text(encoding='utf-8'), encoding='utf-8')
    (package / 'package.json').write_text(FAKE_PACKAGE_JSON, encoding='utf-8')
    (package / 'index.mjs').write_text(FAKE_PACKAGE, encoding='utf-8')
    adapter = TradingViewHistoryAdapter(
        root=directory, node=node, worker=directory / 'worker.mjs', timeout=6.0)
    return adapter, package


def package_events(package):
    path = package / 'frames.log'
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


async def test_real_worker_protocol_cancel_only_the_active_query(tmp_path):
    adapter, package = make_real_worker(tmp_path)
    try:
        assert (await adapter.history('NASDAQ:AAPL', '5m'))['status'] == 'ok'
        pid = adapter._proc.pid
        slow = asyncio.create_task(adapter.history('NASDAQ:SLOW', '5m'))
        await wait_until(
            lambda: any(event.get('event') == 'query' and event.get('symbol') == 'NASDAQ:SLOW'
                        for event in package_events(package)), timeout=5.0)
        slow.cancel()
        with pytest.raises(asyncio.CancelledError):
            await slow
        assert adapter._proc is not None, 'the real worker must survive a cooperative cancel'
        assert adapter._proc.pid == pid
        # The read loop stayed responsive and the shared client is still open.
        assert (await adapter.history('NASDAQ:MSFT', '5m'))['status'] == 'ok'
        assert adapter._proc.pid == pid
        events = package_events(package)
        assert [event['event'] for event in events].count('client-close') == 0
        assert sum(1 for event in events if event['event'] == 'abort') == 1
        aborted = [event for event in events if event['event'] == 'abort']
        assert aborted[0]['symbol'] == 'NASDAQ:SLOW'
        assert all(event.get('hasSignal') is True for event in events if event['event'] == 'query')
        # A late cancel for a completed query must not touch the next request.
        old = [event for event in events if event['event'] == 'query'][0]
        adapter._proc.stdin.write(
            (json.dumps({'kind': 'cancel', 'id': 'unknown-id'}, separators=(',', ':')) + '\n').encode())
        await adapter._proc.stdin.drain()
        await asyncio.sleep(0.05)
        assert (await adapter.history('NASDAQ:MSFT', '5m'))['status'] == 'ok'
        assert adapter._proc.pid == pid
        assert old['symbol'] == 'NASDAQ:AAPL'
    finally:
        await adapter.close()
    events = package_events(package)
    assert [event['event'] for event in events].count('client-close') == 1


async def test_real_worker_stop_failure_cannot_acknowledge_success(tmp_path):
    adapter, package = make_real_worker(tmp_path)
    stub = package / 'index.mjs'
    original = "stop: async () => { log({event: 'stop', symbol: query.symbol}); },"
    assert original in stub.read_text()
    stub.write_text(stub.read_text().replace(original,
        "stop: async () => { throw new Error('synthetic-private-stop-detail'); },"))
    try:
        result = await adapter.history('NASDAQ:AAPL', '5m')
        assert result['status'] == 'unavailable', 'failed session cleanup must not be acknowledged as success'
        assert adapter._proc is None, 'an uncertain worker must be reaped'
        assert 'synthetic-private-stop-detail' not in json.dumps(result)
    finally:
        await adapter.close()
