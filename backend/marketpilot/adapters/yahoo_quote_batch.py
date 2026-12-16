"""Yahoo Finance Spark 批量最新报价（同源、无独立缓存）。

设计约束（与 Codex 简报一致）：

* 复用注入的共享 ``Http`` 的 client / semaphore / cooldowns，不新建客户端，
  不改共享 ``Http``，也不做任何重试。
* 最多 10ms 合并窗口、每请求最多 18 个代码、最多 2 个在飞批次任务、
  最多 256 个待处理代码；排队批次也是真正排队，不先创建 256 个任务再靠
  semaphore 隐藏。
* 同一代码共享一个 inflight future；每个调用方拿独立深拷贝；调用方取消只
  释放自己的引用，最后一个等待者离开才移除条目并取消该代码 future；
  批次网络任务只在批次内所有代码都没有等待者时取消。
* 响应流式读取，单响应上限 2 MiB；JSON 与逐行解析在 ``asyncio.to_thread``
  内完成，且 worker 只做纯转换（无 I/O、无缓存写入）。
* 行身份绑定：请求代码必须同时等于 ``row.symbol`` 与
  ``response[0].meta.symbol``，且 response 恰有一条；绝不按请求顺序 zip。
  单行缺失/重复/元数据不匹配/无效只影响该代码，其它代码照常返回。

Spark 的 close 样本是供应商稀疏采样，不是完整 1 分钟或盘前盘后覆盖；
返回的 flags 只声明“请求参数”，不宣称覆盖率。来源仍是 Yahoo Finance，
延迟未由本机核验。
"""
import asyncio
import copy
import json
import math
import time
from collections import deque

import httpx

from .http import SourceError

HOST = 'query1.finance.yahoo.com'
URL = 'https://query1.finance.yahoo.com/v7/finance/spark'
SOURCE = 'Yahoo Finance'
TRANSPORT = 'yahoo_spark'
SPARKLINE_BASIS = 'provider_sparse_close_samples'
MERGE_WINDOW = 0.010
MAX_SYMBOLS = 18
MAX_TASKS = 2
MAX_PENDING = 256
MAX_BODY = 2 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
REQUEST_TIMEOUT = 1.5
RANGE = '1d'
INTERVAL = '1m'
INCLUDE_PREPOST = 'true'
INCLUDE_TIMESTAMPS = 'true'


def _retry_after(value):
    try:
        wait = int(float(value))
    except (TypeError, ValueError, OverflowError):
        wait = 60
    return max(1, min(300, wait))


def _annotate(result):
    """只在 Spark 路径上标注传输与样本口径；不改动价格/时间等主字段。"""
    data = result.get('data')
    if not isinstance(data, dict):
        return result
    data = dict(data)
    data.update({
        'quote_transport': TRANSPORT,
        'sparkline_basis': SPARKLINE_BASIS,
        'sparkline_interval_requested': INTERVAL,
        'sparkline_include_prepost_requested': INCLUDE_PREPOST == 'true',
    })
    result = dict(result)
    result['data'] = data
    return result


def parse_spark_payload(raw, requested, parse_quote_fn):
    """纯转换：JSON → {symbol: envelope}, {symbol: error_code}。

    必须在 worker 线程里调用；只读取入参与 ``parse_quote_fn``，不写缓存/不联网。
    整批结构无效时抛 ``SourceError``；单行问题只进入 errors。
    """
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise SourceError('invalid_data') from None
    if not isinstance(payload, dict):
        raise SourceError('invalid_data')
    spark = payload.get('spark')
    if not isinstance(spark, dict):
        raise SourceError('invalid_data')
    if spark.get('error'):
        raise SourceError('upstream_failure')
    rows = spark.get('result')
    if not isinstance(rows, list):
        raise SourceError('invalid_data')

    wanted = set(requested)
    candidates, errors, seen = {}, {}, set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = row.get('symbol')
        if not isinstance(symbol, str) or symbol not in wanted:
            continue
        if symbol in seen:
            # 重复的请求代码整段无效，即使内容完全相同。
            errors[symbol] = 'invalid_data'
            candidates.pop(symbol, None)
            continue
        seen.add(symbol)
        responses = row.get('response')
        if not isinstance(responses, list) or len(responses) != 1:
            errors[symbol] = 'invalid_data'
            continue
        node = responses[0]
        if not isinstance(node, dict):
            errors[symbol] = 'invalid_data'
            continue
        meta = node.get('meta')
        if not isinstance(meta, dict) or meta.get('symbol') != symbol:
            errors[symbol] = 'invalid_data'
            continue
        candidates[symbol] = node

    results = {}
    for symbol, node in candidates.items():
        try:
            parsed = parse_quote_fn({'chart': {'result': [node], 'error': None}}, symbol)
        except SourceError as exc:
            errors[symbol] = getattr(exc, 'code', None) or 'invalid_data'
            continue
        except (KeyError, IndexError, TypeError, ValueError):
            errors[symbol] = 'invalid_data'
            continue
        results[symbol] = _annotate(parsed)

    for symbol in requested:
        if symbol not in results and symbol not in errors:
            errors[symbol] = 'invalid_data'
    return results, errors


class _Entry:
    __slots__ = ('future', 'refs', 'batch')

    def __init__(self, future):
        self.future = future
        self.refs = 0
        self.batch = None


class _Batch:
    __slots__ = ('entries', 'task', 'finished')

    def __init__(self, entries):
        self.entries = entries
        self.task = None
        self.finished = False


class YahooQuoteBatch:
    """共享同一符号 inflight 的 Spark 批量报价协调器。构造函数零 I/O。"""

    def __init__(self, http, parse_quote):
        self.http = http
        self._parse_quote = parse_quote
        self._entries = {}
        self._merge_buffer = {}
        self._flush_handle = None
        self._pending_batches = deque()
        self._active = set()
        self._closed = False

    # ------------------------------------------------------------------ public
    async def quote(self, symbol):
        """返回该代码的 envelope 深拷贝；失败抛 ``SourceError``。"""
        if self._closed:
            raise SourceError('upstream_failure')
        loop = asyncio.get_running_loop()
        entry = self._entries.get(symbol)
        if entry is None or entry.future.done():
            if len(self._entries) >= MAX_PENDING:
                raise SourceError('upstream_failure')
            entry = _Entry(loop.create_future())
            entry.future.add_done_callback(_consume_future)
            self._entries[symbol] = entry
            self._merge_buffer[symbol] = entry
            if self._flush_handle is None:
                self._flush_handle = loop.call_later(MERGE_WINDOW, self._flush)
        entry.refs += 1
        try:
            result = await asyncio.shield(entry.future)
        except asyncio.CancelledError:
            self._release(symbol, entry)
            raise
        except BaseException:
            self._release(symbol, entry)
            raise
        self._release(symbol, entry)
        return copy.deepcopy(result)

    async def close(self):
        """取消并等待自己拥有的批次任务/合并定时器；绝不关闭共享 client。"""
        self._closed = True
        if self._flush_handle is not None:
            self._flush_handle.cancel()
            self._flush_handle = None
        self._merge_buffer.clear()
        queued = list(self._pending_batches)
        self._pending_batches.clear()
        for batch in queued:
            batch.finished = True
            for symbol, entry in list(batch.entries.items()):
                if self._entries.get(symbol) is entry:
                    self._entries.pop(symbol, None)
                if not entry.future.done():
                    entry.future.cancel()
            batch.entries.clear()
        tasks = list(self._active)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._active.clear()
        for symbol, entry in list(self._entries.items()):
            if not entry.future.done():
                entry.future.cancel()
        self._entries.clear()

    # --------------------------------------------------------------- scheduling
    def _flush(self):
        self._flush_handle = None
        if self._closed:
            return
        pending, self._merge_buffer = list(self._merge_buffer.items()), {}
        if not pending:
            return
        for start in range(0, len(pending), MAX_SYMBOLS):
            chunk = pending[start:start + MAX_SYMBOLS]
            entries = {symbol: entry for symbol, entry in chunk
                       if self._entries.get(symbol) is entry and entry.refs > 0}
            if not entries:
                continue
            batch = _Batch(entries)
            for entry in entries.values():
                entry.batch = batch
            self._pending_batches.append(batch)
        self._pump()

    def _pump(self):
        if self._closed:
            return
        while self._pending_batches and len(self._active) < MAX_TASKS:
            batch = self._pending_batches.popleft()
            if not batch.entries:
                continue
            task = asyncio.get_running_loop().create_task(self._run_batch(batch))
            batch.task = task
            self._active.add(task)
            task.add_done_callback(self._batch_done)

    def _batch_done(self, task):
        self._active.discard(task)
        if not task.cancelled():
            task.exception()  # 消费任务异常，避免事件循环告警
        self._pump()

    def _release(self, symbol, entry):
        if entry.refs > 0:
            entry.refs -= 1
        if entry.refs or self._entries.get(symbol) is not entry:
            return
        # 最后一个等待者离开：移除条目与自己的 future。
        self._entries.pop(symbol, None)
        if self._merge_buffer.get(symbol) is entry:
            self._merge_buffer.pop(symbol, None)
        if not entry.future.done():
            entry.future.cancel()
        batch = entry.batch
        if batch is None or batch.finished:
            return
        batch.entries.pop(symbol, None)
        if batch.entries:
            return
        # 该批次所有代码都没有等待者：排队中的批次直接移除，在飞批次取消网络任务。
        if batch.task is None:
            try:
                self._pending_batches.remove(batch)
            except ValueError:
                pass
        elif not batch.task.done():
            batch.task.cancel()

    # ----------------------------------------------------------------- transport
    def _guard_cooldown(self):
        until = self.http.cooldowns.get(HOST, 0)
        if time.monotonic() < until:
            raise SourceError('source_backoff',
                              int(math.ceil(until - time.monotonic())))

    async def _fetch(self, symbols):
        params = {'symbols': ','.join(symbols), 'range': RANGE, 'interval': INTERVAL,
                  'includePrePost': INCLUDE_PREPOST, 'includeTimestamps': INCLUDE_TIMESTAMPS}
        self._guard_cooldown()
        async with self.http.semaphore:
            self._guard_cooldown()  # 排队后重新检查共享退避
            try:
                async with self.http.client.stream('GET', URL, params=params,
                                                   timeout=REQUEST_TIMEOUT) as response:
                    status = response.status_code
                    if status == 429:
                        wait = _retry_after(response.headers.get('Retry-After'))
                        self.http.cooldowns[HOST] = time.monotonic() + wait
                        raise SourceError('rate_limited', wait)
                    if status == 404:
                        raise SourceError('symbol_missing')
                    if status in (401, 403):
                        raise SourceError('access_denied')
                    if status >= 500:
                        raise SourceError('upstream_failure')
                    if status >= 400:
                        raise SourceError('upstream_failure')
                    chunks, total = [], 0
                    async for chunk in response.aiter_bytes(chunk_size=CHUNK_SIZE):
                        total += len(chunk)
                        if total > MAX_BODY:
                            raise SourceError('invalid_data')
                        chunks.append(chunk)
                    return b''.join(chunks)
            except httpx.TimeoutException:
                raise SourceError('timeout') from None
            except httpx.HTTPError:
                raise SourceError('connection_failed') from None

    async def _run_batch(self, batch):
        symbols = list(batch.entries)
        try:
            raw = await self._fetch(symbols)
            results, errors = await asyncio.to_thread(
                parse_spark_payload, raw, symbols, self._parse_quote)
        except asyncio.CancelledError:
            self._settle(batch, cancelled=True)
            raise
        except SourceError as exc:
            self._settle(batch, error_code=getattr(exc, 'code', None) or 'upstream_failure')
        except Exception:
            self._settle(batch, error_code='invalid_data')
        else:
            self._settle(batch, results=results, errors=errors)

    def _settle(self, batch, results=None, errors=None, error_code=None, cancelled=False):
        batch.finished = True
        entries = list(batch.entries.items())
        batch.entries.clear()
        for symbol, entry in entries:
            if self._entries.get(symbol) is entry:
                self._entries.pop(symbol, None)
            future = entry.future
            if future.done():
                continue
            if cancelled:
                future.cancel()
            elif results and symbol in results:
                future.set_result(results[symbol])
            else:
                code = (errors or {}).get(symbol) or error_code or 'invalid_data'
                future.set_exception(SourceError(code))


def _consume_future(future):
    """消费未被等待的异常；await 方仍会收到同一异常。"""
    if not future.cancelled():
        future.exception()
