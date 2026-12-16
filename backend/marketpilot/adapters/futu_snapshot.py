"""Official Futu OpenD read-only US equity/ETF market snapshots via one isolated
subprocess per coalesced batch (never one SDK per symbol). No accounts, trades,
unlock or subscription calls. Source time is parsed as America/New_York (DST-aware);
the provider delay is explicitly unverified, and pre/after anchor fields are never
presented as the current price.

Asset type is taken from the official `get_stock_basicinfo` `stock_type` column
(read-only, same connection, no subscription) — never inferred from
`equity_valid`, which only says whether the equity-specific columns are valid.
Unclassified securities stay `unknown`."""
import asyncio, json, math, os, socket, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ..config import ROOT, setting
from ..models import envelope, ticker

NY = ZoneInfo('America/New_York')

REASONS = {
    'opend_not_running': '富途 OpenD 行情服务未就绪。请在已打开的 OpenD 中登录现有富途账号（127.0.0.1:11111）。',
    'runtime_missing': '富途只读 SDK 环境未安装。',
    'login_required': 'OpenD 需要登录富途账号后才能获取快照行情。',
    'permission_denied': '该账号的 OpenAPI 美股快照权限不足，请在 OpenD 核对；未购买行情卡。',
    'provider_error': 'OpenD 已连接，但暂未取得该股票的快照。',
    'sdk_error': '富途 SDK 连接未完成，请检查 OpenD 登录状态。',
    'timeout': 'OpenD 快照请求超时。',
    'disabled': 'Futu 快照降级源未启用。',
    'symbol_missing': '该证券代码不在富途 OpenD 支持范围内，改走已有市场路径。',
}

SNAPSHOT_TTL = 10.0      # in-memory single-process cache, bounded by the WS poll cadence
BATCH_WINDOW = 0.12      # coalesce concurrent quote requests into one worker call
WORKER_DEADLINE = 5.0    # hard deadline for the subprocess; killed on timeout/cancel
MIN_RUN_INTERVAL = 0.5   # throttle pacing: never launch batches back-to-back


def number(v):
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None


def parse_update_time(text):
    """OpenD `update_time` is a local string in America/New_York (DST-aware).

    Real snapshots carry fractional seconds ('2026-10-09 00:55:44.592'); the
    source precision is preserved instead of being rounded or padded with the
    current time. Surrounding whitespace is ignored, unknown shapes stay None.
    """
    if not text:
        return None
    value = str(text).strip()
    if not value or value == 'N/A':
        return None
    for fmt in ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            dt = datetime.strptime(value, fmt)
            return dt.replace(tzinfo=NY)
        except (ValueError, TypeError):
            continue
    return None


def session_for(dt):
    """Market session derived from the source timestamp; not an entitlement claim."""
    if dt is None:
        return 'unknown'
    minutes = dt.hour * 60 + dt.minute
    if 570 <= minutes < 960:      # 09:30–16:00 ET
        return 'regular'
    if 240 <= minutes < 570:      # 04:00–09:30 ET
        return 'pre'
    if 960 <= minutes < 1200:     # 16:00–20:00 ET
        return 'post'
    return 'off_hours'


def asset_type_for(row):
    """Classify from the official `stock_type` evidence only. `equity_valid` is
    never an ETF/equity discriminator — it only flags whether equity columns are
    meaningful, and it may be False for several non-ETF security kinds."""
    st = str(row.get('stock_type') or '').strip().upper()
    if st == 'ETF':
        return 'etf'
    if st == 'STOCK':
        return 'equity'
    return 'unknown'


def normalize(symbol, row):
    symbol = ticker(symbol)
    price = number(row.get('last_price'))
    prev = number(row.get('prev_close_price'))
    update = parse_update_time(row.get('update_time')) or parse_update_time(row.get('last_valid_time'))
    session = session_for(update)
    change = (price - prev) if price is not None and prev is not None and prev > 0 else None
    change_pct = (price / prev - 1) * 100 if change is not None else None
    status = 'ok' if (price is not None and price > 0) else 'unavailable'
    def anchor(key, label):
        v = number(row.get(key))
        return {'price': v, 'note': f'最近一次{label}记录字段，非当前'} if v is not None else None
    data = {
        'ticker': symbol,
        'name': row.get('name'),
        'currency': 'USD',
        'price': price,
        'change': change,
        'change_pct': change_pct,
        'previous_close': prev,
        'day_open': number(row.get('open_price')),
        'day_high': number(row.get('high_price')),
        'day_low': number(row.get('low_price')),
        'regular_volume': number(row.get('volume')),
        'session': session,
        'session_basis': 'derived from source update_time in America/New_York (DST-aware)',
        'regular': {'price': price, 'change': change, 'change_pct': change_pct,
                    'timestamp': update.astimezone(timezone.utc).isoformat() if update else None,
                    'reference': 'previous regular-session close'},
        'pre_anchor': anchor('pre_price', '盘前'),
        'after_anchor': anchor('after_price', '盘后'),
        'source_time_available': update is not None,
        'source_time_note': 'update_time 为行情源时间（按 America/New_York/DST 解析）；快照为拉取式，延迟未验证',
        'asset_type': asset_type_for(row),
        'observation_basis': 'market_snapshot',
        'type_basis': 'asset_type 取自官方 get_stock_basicinfo 的 stock_type（只读、同连接、不开订阅）；'
                      '缺失或非 ETF/股票保持 unknown，不据 equity_valid 推断',
    }
    result = envelope(data, 'Futu OpenD official quote API (snapshot)', 'snapshot pull; latency unmeasured', status,
                      update.astimezone(timezone.utc).isoformat() if update else None)
    result['delay_level'] = 'unknown'
    if update is None:
        result['timestamp'] = None
    return result


class FutuSnapshotAdapter:
    def __init__(self, runtime=None):
        self.runtime = runtime or (ROOT / 'data/futu-runtime/.venv/bin/python')
        self.cache = {}            # symbol -> (monotonic, result)
        self.pending = {}          # symbol -> asyncio.Future (queued, not yet dispatched)
        self.inflight = {}         # symbol -> asyncio.Future (dispatched to the running worker; shared)
        self._worker = None        # single long-lived drain task (bounded global concurrency)
        self._wake = asyncio.Event()
        self._next_launch_at = 0.0 # throttle pacing: budgeted queue, never source_backoff
        self.cooldown_until = 0.0  # genuine failure cooldown only
        self._closed = False

    @property
    def port(self):
        return int(setting('FUTU_OPEND_PORT', '11111'))

    def enabled(self):
        return setting('FUTU_SNAPSHOT_ENABLED', '1').strip().lower() in ('1', 'true', 'on', 'yes')

    async def quote(self, symbol):
        symbol = ticker(symbol)
        if self._closed or not self.enabled():
            return self._unavailable(symbol, 'disabled')
        hit = self.cache.get(symbol)
        if hit and time.monotonic() - hit[0] < SNAPSHOT_TTL:
            return hit[1]
        # Share an in-flight or queued Future for the same symbol so a late
        # duplicate never launches a second worker while the first is running.
        fut = self.inflight.get(symbol) or self.pending.get(symbol)
        if fut is None:
            fut = asyncio.get_running_loop().create_future()
            self.pending[symbol] = fut
        self._wake.set()
        self._ensure_worker()
        try:
            return await asyncio.wait_for(asyncio.shield(fut), WORKER_DEADLINE)
        except asyncio.TimeoutError:
            return self._unavailable(symbol, 'timeout')
        except asyncio.CancelledError:
            raise

    def _ensure_worker(self):
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._drain())

    async def _drain(self):
        try:
            while not self._closed:
                if not self.pending:
                    self._wake.clear()
                    if not self.pending:            # re-check to close the set-before-wait race
                        await self._wake.wait()
                        continue
                await asyncio.sleep(BATCH_WINDOW)   # coalesce concurrent requests
                if self._closed:
                    break
                if not self.pending:
                    continue
                # Budgeted queue: wait out the throttle window instead of marking
                # a normal follow-up batch source_backoff.
                delay = self._next_launch_at - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
                if self._closed:
                    break
                batch = dict(self.pending)
                self.pending.clear()
                for sym in batch:
                    self.inflight[sym] = batch[sym]
                self._next_launch_at = time.monotonic() + MIN_RUN_INTERVAL
                results = None
                try:
                    results = await self._fetch_batch(list(batch))
                except asyncio.CancelledError:
                    for sym, fut in batch.items():
                        if not fut.done():
                            fut.set_result(self._unavailable(sym, 'disabled'))
                    raise
                except Exception:
                    for sym, fut in batch.items():
                        if not fut.done():
                            fut.set_result(self._unavailable(sym, 'provider_error'))
                finally:
                    for sym in batch:
                        self.inflight.pop(sym, None)
                if results is not None:
                    for sym, fut in batch.items():
                        r = results.get(sym) or self._unavailable(sym, 'provider_error')
                        if r.get('status') != 'unavailable':
                            self.cache[sym] = (time.monotonic(), r)
                        if not fut.done():
                            fut.set_result(r)
        finally:
            # Never leave a waiter hanging: settle everything on shutdown.
            for sym, fut in {**self.pending, **self.inflight}.items():
                if not fut.done():
                    fut.set_result(self._unavailable(sym, 'disabled'))
            self.pending.clear()
            self.inflight.clear()

    async def _fetch_batch(self, symbols):
        if time.monotonic() < self.cooldown_until:
            return {s: self._unavailable(s, 'source_backoff') for s in symbols}
        if not self.runtime.exists():
            return {s: self._unavailable(s, 'runtime_missing') for s in symbols}

        def reachable():
            try:
                with socket.create_connection(('127.0.0.1', self.port), timeout=.5):
                    return True
            except OSError:
                return False
        if not await asyncio.to_thread(reachable):
            return {s: self._unavailable(s, 'opend_not_running') for s in symbols}

        environment = {k: os.environ[k] for k in ('HOME', 'PATH', 'LANG', 'TMPDIR') if k in os.environ}
        process = await asyncio.create_subprocess_exec(
            str(self.runtime), str(ROOT / 'scripts/futu_snapshot_worker.py'), *symbols,
            '--port', str(self.port),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env=environment, cwd=ROOT / 'data/futu-runtime')
        try:
            out, _ = await asyncio.wait_for(process.communicate(), WORKER_DEADLINE)
            if process.returncode != 0:
                self.cooldown_until = time.monotonic() + MIN_RUN_INTERVAL  # genuine failure cooldown
                return {s: self._unavailable(s, 'sdk_error') for s in symbols}
            payload = json.loads(out.decode())
        except asyncio.TimeoutError:
            process.kill()
            await process.communicate()
            self.cooldown_until = time.monotonic() + MIN_RUN_INTERVAL
            return {s: self._unavailable(s, 'timeout') for s in symbols}
        except asyncio.CancelledError:
            process.kill()
            await process.communicate()
            raise
        except (ValueError, UnicodeError):
            self.cooldown_until = time.monotonic() + MIN_RUN_INTERVAL
            return {s: self._unavailable(s, 'sdk_error') for s in symbols}

        rows = payload.get('rows', []) if isinstance(payload, dict) else []
        if payload.get('status') != 'ok' or not rows:
            reason = payload.get('reason_code', 'provider_error')
            return {s: self._unavailable(s, reason) for s in symbols}
        by_code = {str(r.get('code', '')).upper(): r for r in rows}
        out = {}
        for s in symbols:
            row = by_code.get('US.' + s) or by_code.get(s)
            out[s] = normalize(s, row) if row else self._unavailable(s, 'symbol_missing')
        return out

    def _unavailable(self, symbol, reason):
        result = envelope({'ticker': symbol, 'price': None, 'reason': REASONS.get(reason, REASONS['provider_error'])},
                          'Futu OpenD official quote API (snapshot)', 'unknown', 'unavailable',
                          diagnostics=[{'provider': 'Futu OpenD snapshot', 'code': reason, 'message': REASONS.get(reason, REASONS['provider_error'])}])
        result['timestamp'] = None
        return result

    async def close(self):
        self._closed = True
        self._wake.set()
        worker = self._worker
        if worker is not None and not worker.done():
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
        for sym, fut in {**self.pending, **self.inflight}.items():
            if not fut.done():
                fut.set_result(self._unavailable(sym, 'disabled'))
        self.pending.clear()
        self.inflight.clear()
