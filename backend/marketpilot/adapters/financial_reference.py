"""Optional standardized financial reference backend (TradingView, anonymous).

One request = one short-lived Node process running
``workers/tradingview-history/financials_worker.mjs``. The worker reads a single
request from stdin, returns one JSON line and exits. Nothing here reuses or
occupies the reference-history worker, its process or its cache.

Only standardized supplier amounts are exposed: no ratio, no DCF, no free-cash
flow formula of our own, no unit scaling. Every original disclosure fact
(published_at / filed_at / reported_period_end / issuer reporting currency /
FX rate) stays ``None`` because the supplier does not provide it and the source
period anchor is not an issuer fiscal-period end.

The child environment comes from an injected factory (the already verified
history allowlist + proxy policy), then is re-constrained to the allowlist and
the optional proxy. No HOME, model key, NODE_OPTIONS or credential is inherited.
"""
import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from ..accepted_work import drain_accepted
from ..financial_period_quality import annotate_period_quality
from ..config import ROOT
from ..models import envelope
from .tradingview_history import ENV_ALLOWLIST

MAX_LINE = 2 * 1024 * 1024
MAX_INPUT = 4096
DEFAULT_TIMEOUT = 10.0
MAX_PENDING = 32
EXIT_BUDGET = 2.0
WORKER_RELATIVE = Path('workers/tradingview-history/financials_worker.mjs')
CONTRACT_RELATIVE = Path('workers/tradingview-history/financial_fields.json')
PACKAGE_RELATIVE = Path('workers/tradingview-history/node_modules/@mathieuc/tradingview/package.json')
REQUIRED_PACKAGE_VERSION = '4.0.0'
SCHEMA_VERSION = 'financial-reference-v1'
EXCHANGES = ('NASDAQ', 'NYSE', 'AMEX', 'CBOE')
TICKER_RE = re.compile(r'^[A-Z][A-Z0-9.\-]{0,9}$')
FY_LABEL_RE = re.compile(r'^\d{4}$')
FQ_LABEL_RE = re.compile(r'^\d{4}-Q[1-4]$')
CURRENCY_RE = re.compile(r'^[A-Za-z]{3}$')
REQUEST_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
MIN_EPOCH = 315532800  # 1980-01-01 UTC
SAFE_WORKER_CODES = frozenset({
    'PROTOCOL_ERROR', 'CONNECTION_ERROR', 'DISCONNECTED', 'AUTH_ERROR', 'SYMBOL_ERROR',
    'SERIES_ERROR', 'CRITICAL_ERROR', 'STUDY_ERROR', 'QUOTE_ERROR', 'PARSE_ERROR',
    'INVALID_STATE', 'INVALID_ARGUMENT', 'HTTP_ERROR', 'NOT_FOUND', 'NO_DATA',
    'TIMEOUT', 'ABORTED', 'CALLBACK_ERROR', 'CLOSE_FAILED', 'PROVIDER_ERROR',
})
SOURCE = 'TradingView standardized financial reference (anonymous)'
LIMITATIONS = [
    '期间标签与来源锚点均为供应商标准化口径，不代表发行人官方财政年/季度，也不是已核实的报告期结束日。',
    '金额为供应商标准化金额，不是原始财报原文，可能经过换算或口径调整；本机不做缩放。',
    '发布日、申报日、原始报告期结束日、发行人报告币种与汇率均未提供；不根据锚点推算。',
    '无汇率与时点证据，不用于 DCF、估值或 Point-in-Time 回测。',
    'ETF/基金不提供公司财务参考；本入口不自动代查底层公司。',
]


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


def _iso_day(epoch):
    return time.strftime('%Y-%m-%d', time.gmtime(epoch))


def _currency(value):
    if not isinstance(value, str) or not CURRENCY_RE.fullmatch(value.strip()):
        return None
    return value.strip().upper()


class FinancialReferenceAdapter:
    def __init__(self, *, environment_factory, root=None, command=None, timeout=None):
        if not callable(environment_factory):
            raise TypeError('environment_factory must be callable')
        self.root = Path(root) if root is not None else Path(ROOT)
        self.worker = self.root / WORKER_RELATIVE
        self.contract_path = self.root / CONTRACT_RELATIVE
        self.environment_factory = environment_factory
        self.command = list(command) if command is not None else None
        self.timeout = float(timeout) if timeout is not None else DEFAULT_TIMEOUT
        self._semaphore = asyncio.Semaphore(1)
        self._pending = 0
        self._tasks = set()
        self._contract_cache = None
        self.closed = False

    # --------------------------------------------------------------- public
    async def financials(self, qualified):
        symbol = qualified.strip().upper() if isinstance(qualified, str) else ''
        if self.closed:
            return self._unavailable(symbol, 'closed', 'TradingView 标准化财务参考服务已关闭。')
        parts = symbol.split(':')
        if len(parts) != 2 or parts[0] not in EXCHANGES or not TICKER_RE.fullmatch(parts[1]):
            return self._unavailable(symbol, 'invalid_symbol', '只接受 NASDAQ/NYSE/AMEX/CBOE 的美股代码。')
        if self._pending >= MAX_PENDING:
            return self._unavailable(symbol, 'too_many_pending', 'TradingView 标准化财务参考请求过多，请稍后重试。')
        self._pending += 1
        task = asyncio.ensure_future(self._request(symbol))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        try:
            return await asyncio.wait_for(task, self.timeout)
        except asyncio.TimeoutError:
            return self._unavailable(symbol, 'worker_timeout', 'TradingView 标准化财务参考请求超时。')
        finally:
            self._pending -= 1

    async def close(self):
        if self.closed:
            return
        self.closed = True
        tasks = [task for task in list(self._tasks) if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        # Every request owns its own process; wait for the slot to prove none is
        # still inside spawn or read when close was requested.
        try:
            await asyncio.wait_for(self._semaphore.acquire(), EXIT_BUDGET)
            self._semaphore.release()
        except asyncio.TimeoutError:
            pass

    # ------------------------------------------------------------ internals
    async def _request(self, symbol):
        request_id = uuid.uuid4().hex
        async with self._semaphore:
            if self.closed:
                return self._unavailable(symbol, 'closed', 'TradingView 标准化财务参考服务已关闭。')
            proc = None
            try:
                proc = await self._spawn()
                payload = json.dumps(
                    {'id': request_id, 'symbol': symbol}, separators=(',', ':')).encode('utf-8')
                if len(payload) > MAX_INPUT:
                    raise _Failure('invalid_symbol', 'TradingView 标准化财务参考请求过长。')
                proc.stdin.write(payload)
                await proc.stdin.drain()
                proc.stdin.close()
                message = await self._read_line(proc)
                extra = await proc.stdout.read(1)
                if extra:
                    raise _Failure('protocol_extra_frame', 'TradingView 标准化财务参考响应包含多余内容。')
                try:
                    code = await asyncio.wait_for(proc.wait(), EXIT_BUDGET)
                except asyncio.TimeoutError:
                    raise _Failure('worker_exit_timeout', 'TradingView 标准化财务参考工作进程未按时退出。') from None
                if code != 0:
                    raise _Failure('worker_exit', 'TradingView 标准化财务参考工作进程异常退出。')
                proc = None
                return self._parse(message, request_id, symbol)
            except asyncio.CancelledError:
                await self._reap(proc)
                raise
            except _Failure as exc:
                await self._reap(proc)
                return self._unavailable(symbol, exc.code, exc.reason)
            except Exception:
                await self._reap(proc)
                return self._unavailable(symbol, 'worker_failure', 'TradingView 标准化财务参考工作进程失败。')

    async def _spawn(self):
        command = self._command()
        env = self._child_env()
        self._contract()  # Reject a broken mapping before any child or source IO.
        # A cancelled waiter must not abandon an OS child between spawn and the
        # returned handle: drain the accepted spawn, reap it if interrupted, and
        # only then let the cancellation propagate.
        proc, interrupted = await drain_accepted(
            asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=env,
                limit=MAX_LINE + 4096,
            ))
        if interrupted:
            await self._reap(proc)
            raise asyncio.CancelledError()
        if self.closed:
            await self._reap(proc)
            raise _Failure('closed', 'TradingView 标准化财务参考服务已关闭。')
        return proc

    def _command(self):
        if self.command is not None:
            return self.command
        node = shutil.which('node')
        if not node:
            raise _Failure('runtime_missing', '本机未找到 Node.js，TradingView 标准化财务参考不可用。')
        if not self.worker.is_file():
            raise _Failure('runtime_missing', 'TradingView 标准化财务参考 worker 文件缺失。')
        package = self.root / PACKAGE_RELATIVE
        if not package.is_file():
            raise _Failure('runtime_missing', 'TradingView 标准化财务参考依赖未安装，暂不可用。')
        try:
            version = json.loads(package.read_text(encoding='utf-8')).get('version')
        except (OSError, ValueError):
            raise _Failure('runtime_missing', 'TradingView 标准化财务参考依赖版本无法确认。') from None
        if version != REQUIRED_PACKAGE_VERSION:
            raise _Failure('runtime_missing', 'TradingView 标准化财务参考依赖版本不符，暂不可用。')
        return [node, str(self.worker)]

    def _child_env(self):
        try:
            source = self.environment_factory()
        except _Failure:
            raise
        except Exception:
            raise _Failure('environment_unavailable', '无法读取已授权的工作进程环境策略。') from None
        if not isinstance(source, dict):
            raise _Failure('environment_unavailable', '已授权的工作进程环境策略无效。')
        env = {name: source[name] for name in ENV_ALLOWLIST if isinstance(source.get(name), str)}
        proxy = source.get('MARKETPILOT_TV_PROXY')
        if isinstance(proxy, str) and proxy:
            env['MARKETPILOT_TV_PROXY'] = proxy
        return env

    async def _read_line(self, proc):
        try:
            raw = await proc.stdout.readline()
        except (ValueError, asyncio.LimitOverrunError):
            raise _Failure('protocol_oversize', 'TradingView 标准化财务参考响应超过大小上限。') from None
        if len(raw) > MAX_LINE:
            raise _Failure('protocol_oversize', 'TradingView 标准化财务参考响应超过大小上限。')
        if not raw:
            raise _Failure('worker_eof', 'TradingView 标准化财务参考工作进程已退出。')
        if not raw.endswith(b'\n'):
            raise _Failure('protocol_incomplete', 'TradingView 标准化财务参考响应不完整。')
        try:
            text = raw.decode('utf-8').strip()
        except UnicodeDecodeError:
            raise _Failure('protocol_invalid', 'TradingView 标准化财务参考响应编码无效。') from None
        if len(text) > MAX_LINE:
            raise _Failure('protocol_oversize', 'TradingView 标准化财务参考响应超过大小上限。')
        try:
            message = json.loads(text)
        except ValueError:
            raise _Failure('protocol_invalid', 'TradingView 标准化财务参考响应不是合法JSON。') from None
        if not isinstance(message, dict):
            raise _Failure('protocol_invalid', 'TradingView 标准化财务参考响应结构无效。')
        return message

    async def _reap(self, proc):
        if proc is None:
            return
        cleanup = asyncio.ensure_future(self._terminate(proc))
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        try:
            cleanup.result()
        except Exception:
            pass

    async def _terminate(self, proc):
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

    # --------------------------------------------------------------- parsing
    def _contract(self):
        if self._contract_cache is not None:
            return self._contract_cache
        try:
            contract = json.loads(self.contract_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise _Failure('contract_missing', '财务字段契约缺失或无效。') from None
        if not isinstance(contract, dict) or contract.get('schema_version') != SCHEMA_VERSION:
            raise _Failure('contract_invalid', '财务字段契约版本不符。')
        metrics = contract.get('metrics')
        if not isinstance(metrics, list) or len(metrics) != 9:
            raise _Failure('contract_invalid', '财务字段契约指标数量不符。')
        for metric in metrics:
            if not isinstance(metric, dict) or not all(
                    isinstance(metric.get(key), str) and metric.get(key) for key in ('id', 'stem', 'label')):
                raise _Failure('contract_invalid', '财务字段契约指标定义无效。')
            if metric.get('kind') not in ('instant', 'duration'):
                raise _Failure('contract_invalid', '财务字段契约指标类型无效。')
        if len({metric['id'] for metric in metrics}) != 9 or len({metric['stem'] for metric in metrics}) != 9:
            raise _Failure('contract_invalid', '财务字段契约存在重复指标或来源字段。')
        self._contract_cache = contract
        return contract

    def _parse(self, message, request_id, symbol):
        if message.get('id') != request_id:
            raise _Failure('protocol_mismatch', 'TradingView 标准化财务参考响应对不上请求。')
        if message.get('symbol') != symbol:
            raise _Failure('protocol_mismatch', 'TradingView 标准化财务参考响应范围不一致。')
        status = message.get('status')
        if status == 'error':
            code = message.get('code')
            if not isinstance(code, str) or code not in SAFE_WORKER_CODES:
                raise _Failure('protocol_invalid', 'TradingView 标准化财务参考错误码无效。')
            raise _Failure('provider_error', 'TradingView 匿名标准化财务参考暂不可用（' + code + '）。')
        if status != 'ok':
            raise _Failure('protocol_invalid', 'TradingView 标准化财务参考响应状态无效。')
        quote = message.get('quote')
        if not isinstance(quote, dict):
            raise _Failure('protocol_invalid', 'TradingView 标准化财务参考响应缺少字段。')
        return self._build(symbol, quote)

    def _build(self, symbol, quote):
        contract = self._contract()
        exchange, ticker = symbol.split(':', 1)
        pro_name = quote.get('pro_name')
        if pro_name != symbol:
            return self._unavailable(symbol, 'symbol_mismatch', 'TradingView 返回的代码归属与请求不同。')
        listed = quote.get('listed_exchange')
        if listed is not None and listed != exchange:
            return self._unavailable(symbol, 'symbol_mismatch', 'TradingView 返回的上市交易所与请求不一致。')
        kind = quote.get('type')
        typespecs = quote.get('typespecs')
        specs = [spec.lower() for spec in typespecs if isinstance(spec, str)] if isinstance(typespecs, list) else []
        if kind == 'fund' or 'etf' in specs:
            return self._not_applicable(symbol, kind, '该标的为基金/ETF，供应商不提供公司财务参考；不自动代查底层公司。')
        if kind not in ('stock', 'dr'):
            return self._unavailable(symbol, 'instrument_unverified', '未能确认该标的是公司股票或存托凭证，不提供财务参考。')

        amount_currency = _currency(quote.get('fundamental_currency_code'))
        quote_currency = _currency(quote.get('currency_code'))
        metrics = contract['metrics']
        periods = {}
        global_issues = []
        if amount_currency is None:
            global_issues.append({
                'period': 'ALL', 'code': 'amount_currency_missing',
                'message': '供应商未提供标准化金额币种；金额一律置空，不默认美元。',
            })
        for period_kind in ('FY', 'FQ'):
            periods[period_kind] = self._period(quote, period_kind, metrics, amount_currency)

        total_cells = sum(len(period['rows']) * len(metrics) for period in periods.values())
        available_cells = sum(
            1 for period in periods.values() for row in period['rows']
            for value in row['values'].values() if value is not None)
        missing_cells = total_cells - available_cells
        issues = list(global_issues) + [
            {'period': kind, **issue} for kind, period in periods.items() for issue in period['issues']]
        status = 'partial' if available_cells else 'unavailable'
        if status == 'partial' and not issues and missing_cells == 0:
            status = 'ok'
        data = {
            'ticker': ticker,
            'company_symbol': symbol,
            'instrument_type': kind,
            'applicability': 'financial_reference' if available_cells else 'unknown',
            'amount_currency': amount_currency,
            'quote_currency': quote_currency,
            'issuer_reporting_currency': None,
            'fx_rate': None,
            'fx_conversion_verified': False,
            'metrics': [dict(metric) for metric in metrics],
            'periods': periods,
            'quality': {
                'available_cells': available_cells,
                'total_cells': total_cells,
                'missing_cells': missing_cells,
                'issue_count': len(issues),
                'issues': issues,
            },
            'field_sources': {
                'amount_currency': 'fundamental_currency_code',
                'quote_currency': 'currency_code',
                'period_labels': 'fiscal_period_fy_h / fiscal_period_fq_h',
                'period_anchors': 'fiscal_period_end_fy_h / fiscal_period_end_fq_h',
                'amount_fields': '{stem}_{period}_h',
                'schema_version': SCHEMA_VERSION,
            },
            'limitations': list(LIMITATIONS),
            'eligibility': {'point_in_time': False, 'valuation': False},
            'source_url': f'https://www.tradingview.com/symbols/{exchange}-{ticker}/financials-overview/',
        }
        if status == 'unavailable':
            data['reason'] = '供应商未返回任何可用的标准化金额；未伪造 0。'
        result = envelope(data, SOURCE, 'unknown', status)
        result['timestamp'] = None
        result['delay_level'] = 'unknown'
        result['dataset_hash'] = self._dataset_hash(data)
        return annotate_period_quality(result)

    def _period(self, quote, period_kind, metrics, amount_currency):
        period = period_kind.lower()
        label_field = f'fiscal_period_{period}_h'
        anchor_field = f'fiscal_period_end_{period}_h'
        issues = []
        base = {
            'period_kind': period_kind,
            'period_label_field': label_field,
            'period_anchor_field': anchor_field,
            'rows': [],
            'issues': issues,
        }

        def invalid(code, message):
            issues.append({'code': code, 'message': message})
            base['available'] = False
            return base

        labels = quote.get(label_field)
        anchors = quote.get(anchor_field)
        if not isinstance(labels, list) or not isinstance(anchors, list) or not labels or not anchors:
            return invalid('metadata_missing', '供应商未返回该期间的标签或锚点数组。')
        count = len(labels)
        if count > 64 or len(anchors) != count:
            return invalid('metadata_length', '供应商该期间的标签与锚点数量不一致或超出上限。')
        now = time.time()
        stamps = []
        for anchor in anchors:
            stamp = _as_epoch(anchor)
            if stamp is None or stamp < MIN_EPOCH or stamp > now:
                return invalid('anchor_invalid', '供应商锚点不是有效的当前或历史整秒时间。')
            stamps.append(stamp)
        if len(set(stamps)) != count:
            return invalid('anchor_duplicate', '供应商锚点存在重复。')
        if any(stamps[index] <= stamps[index + 1] for index in range(count - 1)):
            return invalid('anchor_order', '供应商锚点不是严格倒序。')
        label_pattern = FY_LABEL_RE if period_kind == 'FY' else FQ_LABEL_RE
        for label in labels:
            if not isinstance(label, str) or not label_pattern.fullmatch(label):
                return invalid('label_invalid', '供应商期间标签格式无效。')

        columns = {}
        column_issues = []
        for metric in metrics:
            field = f"{metric['stem']}_{period}_h"
            values = quote.get(field)
            if not isinstance(values, list) or len(values) != count:
                column_issues.append({
                    'code': 'column_length', 'metric': metric['id'],
                    'message': '该指标数组长度与期间不一致，整列置空。',
                })
                columns[metric['id']] = [None] * count
                continue
            if amount_currency is None:
                columns[metric['id']] = [None] * count
                continue
            cleaned = []
            invalid_values = 0
            for value in values:
                if _finite(value):
                    cleaned.append(float(value))
                else:
                    cleaned.append(None)
                    invalid_values += 1
            if invalid_values:
                column_issues.append({
                    'code': 'invalid_value', 'metric': metric['id'],
                    'message': f'该指标有 {invalid_values} 个值不是有限数字，已置空。',
                })
            columns[metric['id']] = cleaned
        issues.extend(column_issues)

        # Rows are returned oldest to newest even though the supplier arrays are
        # stored newest first; every value stays bound to its own anchor index.
        order = sorted(range(count), key=lambda index: stamps[index])
        rows = []
        for index in order:
            rows.append({
                'provider_period_label': labels[index],
                'source_period_anchor': _iso_day(stamps[index]),
                'values': {metric['id']: columns[metric['id']][index] for metric in metrics},
                'reported_period_end': None,
                'published_at': None,
                'filed_at': None,
            })
        base['rows'] = rows
        base['available'] = True
        return base

    def _dataset_hash(self, data):
        canonical = {
            'schema_version': SCHEMA_VERSION,
            'ticker': data['ticker'],
            'company_symbol': data['company_symbol'],
            'applicability': data['applicability'],
            'amount_currency': data['amount_currency'],
            'quote_currency': data['quote_currency'],
            'issuer_reporting_currency': data['issuer_reporting_currency'],
            'fx_rate': data['fx_rate'],
            'fx_conversion_verified': data['fx_conversion_verified'],
            'metrics': [{key: metric[key] for key in ('id','stem','statement','kind')} for metric in data['metrics']],
            'periods': {
                kind: {
                    'period_kind': period['period_kind'],
                    'rows': [
                        {'provider_period_label': row['provider_period_label'],
                         'source_period_anchor': row['source_period_anchor'],
                         'values': row['values']}
                        for row in period['rows']
                    ],
                }
                for kind, period in data['periods'].items()
            },
            'cells': [data['quality']['available_cells'], data['quality']['total_cells']],
        }
        raw = json.dumps(canonical, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    def _not_applicable(self, symbol, kind, reason):
        ticker = symbol.split(':', 1)[1] if ':' in symbol else (symbol or None)
        contract = self._contract_cache
        metrics = [dict(metric) for metric in contract['metrics']] if contract else []
        data = {
            'ticker': ticker,
            'company_symbol': symbol if ':' in symbol else None,
            'instrument_type': kind,
            'applicability': 'not_applicable',
            'amount_currency': None,
            'quote_currency': None,
            'issuer_reporting_currency': None,
            'fx_rate': None,
            'fx_conversion_verified': False,
            'metrics': metrics,
            'periods': {
                'FY': {'period_kind': 'FY', 'rows': [], 'issues': [], 'available': False},
                'FQ': {'period_kind': 'FQ', 'rows': [], 'issues': [], 'available': False},
            },
            'quality': {'available_cells': 0, 'total_cells': 0, 'missing_cells': 0,
                        'issue_count': 0, 'issues': []},
            'limitations': list(LIMITATIONS),
            'eligibility': {'point_in_time': False, 'valuation': False},
            'reason': reason,
        }
        result = envelope(data, SOURCE, 'unknown', 'not_applicable')
        result['timestamp'] = None
        result['delay_level'] = 'unknown'
        result['dataset_hash'] = self._dataset_hash(data)
        return result

    def _unavailable(self, symbol, code, reason):
        ticker = symbol.split(':', 1)[1] if ':' in symbol else (symbol or None)
        result = envelope(
            {'ticker': ticker, 'company_symbol': symbol or None, 'applicability': 'unknown',
             'amount_currency': None, 'quote_currency': None, 'issuer_reporting_currency': None,
             'fx_rate': None, 'fx_conversion_verified': False, 'metrics': [], 'periods': {},
             'quality': {'available_cells': 0, 'total_cells': 0, 'missing_cells': 0,
                         'issue_count': 0, 'issues': []},
             'limitations': list(LIMITATIONS), 'eligibility': {'point_in_time': False, 'valuation': False},
             'reason': reason},
            SOURCE, 'unknown', 'unavailable')
        result['timestamp'] = None
        result['delay_level'] = 'unknown'
        result['diagnostics'] = [{'provider': 'TradingView standardized financial reference',
                                  'code': code, 'message': reason}]
        return result
