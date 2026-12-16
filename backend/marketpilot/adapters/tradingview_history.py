"""Optional TradingView reference-history backend.

This adapter only runs when a caller explicitly requests the TradingView
history provider. It lazily starts one isolated Node worker
(``workers/tradingview-history/worker.mjs``), serialises every request through
a single semaphore and keeps no process alive by default.

The worker is anonymous: no account token, cookies, model keys or business
credentials are forwarded. The only child environment is a small allowlist plus
the optional local HTTP(S) proxy used to reach the fixed provider host. Nothing
here replaces the default Yahoo history path, its cache or its snapshots.
"""
import asyncio
import json
import math
import os
import re
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import getproxies, proxy_bypass

from ..config import ROOT
from ..models import envelope

MAX_LINE = 2 * 1024 * 1024
DEFAULT_TIMEOUT = 10.0
# Cooperative cancel + single-reply drain budget. The worker answers a cancel
# for the active query only; after this bound the parent forcibly reaps it.
COOPERATIVE_CANCEL_BUDGET = 0.25
PROXY_HOST = 'data.tradingview.com'
WORKER_RELATIVE = Path('workers/tradingview-history/worker.mjs')
PACKAGE_RELATIVE = Path('workers/tradingview-history/node_modules/@mathieuc/tradingview/package.json')
ENV_ALLOWLIST = ('PATH', 'TMPDIR', 'LANG', 'LC_ALL', 'SSL_CERT_FILE', 'SSL_CERT_DIR')
EXCHANGES = ('NASDAQ', 'NYSE', 'AMEX', 'CBOE')
INTERVALS = {
    '1m': '1', '5m': '5', '15m': '15', '1h': '60', '1d': 'D', '1wk': 'W',
}
TICKER_RE = re.compile(r'^[A-Z][A-Z0-9.\-]{0,9}$')
FULL_NAME_RE = re.compile(r'^([A-Z0-9.]{2,16}):([A-Z][A-Z0-9.\-]{0,9})$')
SAFE_WORKER_CODES = frozenset({'PROTOCOL_ERROR','CONNECTION_ERROR','DISCONNECTED','AUTH_ERROR','SYMBOL_ERROR','SERIES_ERROR','CRITICAL_ERROR','STUDY_ERROR','QUOTE_ERROR','PARSE_ERROR','INVALID_STATE','INVALID_ARGUMENT','HTTP_ERROR','NOT_FOUND','NO_DATA','TIMEOUT','ABORTED','CALLBACK_ERROR','PROVIDER_ERROR'})
MIN_EPOCH = 315532800          # 1980-01-01, a safe floor for US bar timestamps
MAX_FUTURE_SKEW = 7 * 86400


class _Failure(Exception):
    def __init__(self, code, reason):
        super().__init__(code)
        self.code = code
        self.reason = reason


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _as_epoch(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


class TradingViewHistoryAdapter:
    def __init__(self, root=None, node=None, worker=None, timeout=None):
        self.root = Path(root) if root is not None else Path(ROOT)
        self.worker = Path(worker) if worker is not None else self.root / WORKER_RELATIVE
        self.node = Path(node) if node is not None else None
        self.timeout = float(timeout) if timeout is not None else DEFAULT_TIMEOUT
        self._injected = node is not None or worker is not None
        self._proc = None
        self._semaphore = asyncio.Semaphore(1)
        self.closed = False

    # --------------------------------------------------------------- public
    async def history(self, qualified, interval):
        symbol = qualified.strip().upper() if isinstance(qualified, str) else ''
        if self.closed:
            return self._unavailable(symbol, interval, 'closed', 'TradingView 历史行情服务已关闭。')
        parts = symbol.split(':')
        if len(parts) != 2 or parts[0] not in EXCHANGES or not TICKER_RE.fullmatch(parts[1]):
            return self._unavailable(symbol, interval, 'invalid_symbol', '只接受 NASDAQ/NYSE/AMEX/CBOE 的美股代码。')
        if interval not in INTERVALS:
            return self._unavailable(symbol, interval, 'unsupported_interval', '不支持该K线周期。')
        try:
            return await asyncio.wait_for(self._request(symbol, interval), self.timeout)
        except asyncio.TimeoutError:
            return self._unavailable(symbol, interval, 'worker_timeout', 'TradingView 历史行情请求超时。')

    async def close(self):
        if self.closed:
            return
        self.closed = True
        await self._reset_worker()
        # Let an in-flight request observe the terminated stream and settle.
        try:
            await asyncio.wait_for(self._semaphore.acquire(), 2.0)
            self._semaphore.release()
        except asyncio.TimeoutError:
            pass

    # ------------------------------------------------------------ internals
    async def _request(self, symbol, interval):
        request_id = uuid.uuid4().hex
        async with self._semaphore:
            if self.closed:
                return self._unavailable(symbol, interval, 'closed', 'TradingView 历史行情服务已关闭。')
            proc = None
            sent = False
            try:
                proc = await self._ensure_process()
                payload = json.dumps(
                    {'id': request_id, 'symbol': symbol, 'interval': interval},
                    separators=(',', ':')) + '\n'
                proc.stdin.write(payload.encode('utf-8'))
                # From here the request may reach the worker even if drain is
                # interrupted, so a cooperative cancel is allowed.
                sent = True
                await proc.stdin.drain()
                raw = await self._read_line(proc)
                return self._parse_response(raw, request_id, symbol, interval)
            except asyncio.CancelledError:
                # Cancellation while owning the semaphore settles this request
                # before propagating; queued waiters are cancelled without
                # touching an unrelated in-flight request.
                await self._settle_cancelled(proc, request_id, symbol, interval, sent)
                raise
            except _Failure as exc:
                await self._reset_worker()
                return self._unavailable(symbol, interval, exc.code, exc.reason)
            except Exception:
                await self._reset_worker()
                return self._unavailable(symbol, interval, 'worker_failure', 'TradingView 历史行情工作进程失败。')

    async def _settle_cancelled(self, proc, request_id, symbol, interval, sent):
        """Cooperatively cancel this request, falling back to forced reaping.

        Repeated cancellation of the caller must not skip the wait: cleanup
        runs in its own task and is shielded until it settles.
        """
        cleanup = asyncio.create_task(
            self._cooperative_or_reset(proc, request_id, symbol, interval, sent))
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                continue
        try:
            cleanup.result()
        except Exception:
            await self._reset_worker()

    async def _cooperative_or_reset(self, proc, request_id, symbol, interval, sent):
        kept = False
        try:
            kept = await self._cooperative_cancel(proc, request_id, symbol, interval, sent)
        except Exception:
            kept = False
        if not kept:
            await self._reset_worker()

    def _can_cooperate(self, proc, sent):
        return (
            proc is not None
            and sent
            and not self.closed
            and self._proc is proc
            and proc.returncode is None
            and proc.stdin is not None
            and not proc.stdin.is_closing()
        )

    async def _cooperative_cancel(self, proc, request_id, symbol, interval, sent):
        """Ask the worker to abort just this query and drain its single reply.

        Returns True only when the worker acknowledged the exact request (an
        ``ABORTED`` error or a racing normal ``ok`` payload) and stayed usable.
        Any timeout, unexpected frame or closed stream returns False so the
        caller force-reaps the process and discards the old stream.
        """
        if not self._can_cooperate(proc, sent):
            return False
        loop = asyncio.get_running_loop()
        deadline = loop.time() + COOPERATIVE_CANCEL_BUDGET
        try:
            command = json.dumps(
                {'kind': 'cancel', 'id': request_id}, separators=(',', ':')) + '\n'
            proc.stdin.write(command.encode('utf-8'))
            await asyncio.wait_for(
                proc.stdin.drain(), max(0.0, deadline - loop.time()))
            raw = await asyncio.wait_for(
                self._read_line(proc), max(0.0, deadline - loop.time()))
        except (asyncio.TimeoutError, OSError, ValueError):
            return False
        if not isinstance(raw, dict):
            return False
        if raw.get('id') != request_id:
            return False
        if raw.get('symbol') != symbol or raw.get('interval') != interval:
            return False
        status = raw.get('status')
        if status == 'error':
            # Only the acknowledgement for this exact request counts.
            return raw.get('code') == 'ABORTED'
        if status == 'ok':
            # The query finished before the cancel was seen; validate the
            # payload but discard it rather than replaying an old frame.
            try:
                self._parse_response(raw, request_id, symbol, interval)
            except _Failure:
                return False
            return True
        return False

    async def _read_line(self, proc):
        try:
            raw = await proc.stdout.readline()
        except (ValueError, asyncio.LimitOverrunError):
            raise _Failure('protocol_oversize', 'TradingView 历史行情响应超过大小上限。')
        if len(raw) > MAX_LINE:
            raise _Failure('protocol_oversize', 'TradingView 历史行情响应超过大小上限。')
        if not raw:
            raise _Failure('worker_eof', 'TradingView 历史行情工作进程已退出。')
        if not raw.endswith(b'\n'):
            raise _Failure('protocol_incomplete', 'TradingView 历史行情响应不完整。')
        try:
            text = raw.decode('utf-8').strip()
        except UnicodeDecodeError:
            raise _Failure('protocol_invalid', 'TradingView 历史行情响应编码无效。')
        if len(text) > MAX_LINE:
            raise _Failure('protocol_oversize', 'TradingView 历史行情响应超过大小上限。')
        try:
            message = json.loads(text)
        except ValueError:
            raise _Failure('protocol_invalid', 'TradingView 历史行情响应不是合法JSON。')
        if not isinstance(message, dict):
            raise _Failure('protocol_invalid', 'TradingView 历史行情响应结构无效。')
        return message

    def _parse_response(self, message, request_id, symbol, interval):
        if message.get('id') != request_id:
            raise _Failure('protocol_mismatch', 'TradingView 历史行情响应对不上请求。')
        if message.get('symbol') != symbol or message.get('interval') != interval:
            raise _Failure('protocol_mismatch', 'TradingView 历史行情响应范围不一致。')
        status = message.get('status')
        if status == 'error':
            code = message.get('code')
            if not isinstance(code, str) or code not in SAFE_WORKER_CODES:
                raise _Failure('protocol_invalid', 'TradingView 历史行情错误码无效。')
            raise _Failure('provider_error', 'TradingView 匿名历史行情暂不可用（'+code+'）。')
        if status != 'ok':
            raise _Failure('protocol_invalid', 'TradingView 历史行情响应状态无效。')
        bars = self._validate_bars(message.get('bars'))
        meta = self._validate_symbol_info(message.get('symbol_info'), symbol)
        return self._success(symbol, interval, bars, meta)

    def _validate_bars(self, bars):
        if not isinstance(bars, list) or not bars:
            raise _Failure('empty_data', 'TradingView 未返回该周期的历史K线。')
        now = time.time()
        result = []
        previous = None
        for item in bars:
            if not isinstance(item, dict):
                raise _Failure('invalid_data', 'TradingView 历史K线结构无效。')
            stamp = _as_epoch(item.get('time'))
            if stamp is None or stamp < MIN_EPOCH or stamp > now + MAX_FUTURE_SKEW:
                raise _Failure('invalid_data', 'TradingView 历史K线时间无效。')
            if previous is not None and stamp <= previous:
                raise _Failure('invalid_data', 'TradingView 历史K线时间未严格递增。')
            values = {}
            for field in ('open', 'high', 'low', 'close'):
                value = item.get(field)
                if not _finite(value) or value <= 0:
                    raise _Failure('invalid_data', 'TradingView 历史K线价格无效。')
                values[field] = float(value)
            if not (values['low'] <= values['open'] <= values['high']
                    and values['low'] <= values['close'] <= values['high']):
                raise _Failure('invalid_data', 'TradingView 历史K线高低价关系无效。')
            volume = item.get('volume')
            if volume is not None:
                if not _finite(volume) or volume < 0:
                    raise _Failure('invalid_data', 'TradingView 历史K线成交量无效。')
                volume = float(volume)
            previous = stamp
            result.append({'time': stamp, **values, 'volume': volume})
        return result

    def _validate_symbol_info(self, info, requested):
        if not isinstance(info, dict):
            raise _Failure('invalid_data', 'TradingView 历史行情元数据缺失。')
        full_name = info.get('full_name')
        pro_name = info.get('pro_name')
        if not isinstance(full_name, str):
            raise _Failure('invalid_data', 'TradingView 历史行情实际代码缺失。')
        match = FULL_NAME_RE.fullmatch(full_name)
        if match is None or match.group(1) not in (*EXCHANGES, 'BATS'):
            raise _Failure('invalid_data', 'TradingView 历史行情实际代码无效。')
        requested_exchange, requested_ticker = requested.split(':', 1)
        if match.group(2) != requested_ticker:
            raise _Failure('symbol_mismatch', 'TradingView 返回的实际代码与请求不同。')
        if pro_name != requested:
            raise _Failure('symbol_mismatch', 'TradingView 返回的代码归属与请求不同。')
        currency = info.get('currency_code')
        if currency != 'USD':
            raise _Failure('currency_mismatch', 'TradingView 返回的计价币种不是美元。')
        if info.get('timezone') != 'America/New_York':
            raise _Failure('timezone_mismatch', 'TradingView 返回的时区不是纽约时区。')
        market = info.get('exchange')
        listing = info.get('listed_exchange')
        if not isinstance(market, str) or not market.strip():
            raise _Failure('invalid_data', 'TradingView 历史行情市场信息缺失。')
        if listing is not None and not isinstance(listing, str):
            raise _Failure('invalid_data', 'TradingView 历史行情上市交易所信息无效。')
        if listing is not None and listing != requested_exchange:
            raise _Failure('symbol_mismatch', 'TradingView 返回的上市交易所与请求不一致。')
        session = info.get('session')
        if session is not None and not isinstance(session, str):
            raise _Failure('invalid_data', 'TradingView 历史行情交易时间无效。')
        subsession = info.get('subsession_id')
        if subsession is not None and not isinstance(subsession, str):
            raise _Failure('invalid_data', 'TradingView 历史行情交易时段信息无效。')
        return {
            'currency': currency,
            'requested_symbol': requested,
            'actual_symbol': full_name,
            'listing_exchange': listing,
            'market_data_exchange': market.strip(),
            'exchangeTimezoneName': info.get('timezone'),
            'requested_adjustment': 'splits',
            'requested_session': 'extended',
            'returned_session': session,
            'subsession_id': subsession,
            'authentication': 'anonymous',
        }

    def _success(self, symbol, interval, bars, meta):
        from ..analytics.replay import bar_end
        captured = time.time()
        for bar in bars:
            available_at, basis = bar_end(bar['time'], interval)
            bar['available_at'] = available_at
            bar['availability_basis'] = basis
            bar['closed_when_fetched'] = available_at <= captured
        ticker = symbol.split(':', 1)[1]
        stamp = datetime.fromtimestamp(bars[-1]['time'], timezone.utc).isoformat()
        source = f"TradingView reference (anonymous; {meta['market_data_exchange']})"
        result = envelope(
            {'ticker': ticker, 'interval': interval, 'bars': bars, 'meta': meta},
            source, 'unknown')
        result['timestamp'] = stamp
        result['timestamp_basis'] = 'last_bar_open'
        result['delay_level'] = 'unknown'
        return result

    def _unavailable(self, symbol, interval, code, reason):
        ticker = symbol.split(':', 1)[1] if ':' in symbol else (symbol or None)
        result = envelope(
            {'ticker': ticker, 'interval': interval, 'bars': [], 'reason': reason},
            'TradingView reference (anonymous)', 'unknown', 'unavailable')
        result['timestamp'] = None
        result['delay_level'] = 'unknown'
        result['diagnostics'] = [{'provider': 'TradingView reference', 'code': code, 'message': reason}]
        return result

    # -------------------------------------------------------------- runtime
    def _command(self):
        if self._injected:
            executable = str(self.node) if self.node is not None else sys.executable
            return [executable, str(self.worker)]
        node = shutil.which('node')
        if not node:
            raise _Failure('runtime_missing', '本机未找到 Node.js，TradingView 历史行情不可用。')
        if not self.worker.is_file():
            raise _Failure('runtime_missing', 'TradingView 历史行情 worker 文件缺失。')
        if not (self.root / PACKAGE_RELATIVE).is_file():
            raise _Failure('runtime_missing', 'TradingView 历史行情依赖未安装，暂不可用。')
        return [node, str(self.worker)]

    def _child_env(self):
        env = {name: os.environ[name] for name in ENV_ALLOWLIST if name in os.environ}
        proxy = self._proxy()
        if proxy:
            env['MARKETPILOT_TV_PROXY'] = proxy
        return env

    def _proxy(self):
        try:
            proxies = getproxies()
        except Exception:
            raise _Failure('proxy_unavailable', '无法读取本机代理策略，未建立行情连接。') from None
        try:
            if proxy_bypass(PROXY_HOST):
                return None
        except Exception:
            raise _Failure('proxy_bypass_unavailable', '无法确认本机代理绕过策略，未建立行情连接。') from None
        for scheme in ('https', 'all'):
            value = proxies.get(scheme)
            if not value:
                continue
            value = value if '://' in value else 'http://' + value
            parsed = urlparse(value)
            # Refuse an unsupported proxy scheme instead of silently going direct.
            if parsed.scheme not in ('http', 'https') or not parsed.hostname:
                raise _Failure('proxy_unsupported', '本机代理不是 HTTP(S) 代理，拒绝绕过。')
            return value
        return None

    async def _ensure_process(self):
        if self._proc is not None and self._proc.returncode is None:
            return self._proc
        self._proc = None
        command = self._command()
        env = self._child_env()
        # The semaphore owns startup until a process handle is available. A
        # cancelled waiter must not abandon an OS child between spawn and the
        # assignment below; repeated cancellation also waits for that handle.
        startup = asyncio.create_task(asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            limit=MAX_LINE + 4096,
        ))
        cancelled = False
        while True:
            try:
                proc = await asyncio.shield(startup)
                break
            except asyncio.CancelledError:
                cancelled = True
                if startup.done():
                    # Startup itself may have been cancelled during loop shutdown.
                    if startup.cancelled():
                        raise
                    proc = startup.result()
                    break
            except Exception:
                if cancelled:
                    raise asyncio.CancelledError() from None
                raise
        self._proc = proc
        if cancelled:
            # _request's cancellation handler now owns and reaps this handle.
            raise asyncio.CancelledError()
        if self.closed:
            raise _Failure('closed', 'TradingView 历史行情服务已关闭。')
        return proc

    async def _reset_worker(self):
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.returncode is None:
                proc.terminate()
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(proc.wait(), 1.0)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), 1.0)
            except asyncio.TimeoutError:
                pass
