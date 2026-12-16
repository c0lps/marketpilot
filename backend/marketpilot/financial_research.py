"""Explicit bounded financial-reference evidence for research preparation.

Two responsibilities, both read-only and free:

* ``financial_research_context`` turns the already verified
  ``Service.financials`` result into a bounded reference package: the fixed
  nine-metric manifest, the newest two FY and four FQ rows in their original
  ascending order, the original null disclosure timestamps and a selection
  hash that never pretends to be the source dataset hash.
* ``prepare_market_research`` starts quote, history and the optional financial
  read concurrently and owns every task handle, so a failure or a cancelled
  caller cannot leave a preparation task running.

Nothing here calls a model, starts a workspace task, writes storage or reads a
provider directly. A known ETF is answered locally with ``not_applicable`` and
its underlying company is never fetched. No DCF, valuation, free-cash-flow
formula or FX conversion is computed.
"""
import asyncio
import hashlib
import json
import math
import re
from datetime import date,datetime

from .financial_period_quality import annotate_period_quality,period_quality_issues
from .adapters.financial_reference import LIMITATIONS as FINANCIAL_LIMITATIONS
from .adapters.financial_reference import SOURCE as FINANCIAL_SOURCE,EXCHANGES
from .config import ROOT
from .instruments import profile
from .models import now, ticker
from .accepted_work import complete_cleanup

FINANCIAL_RESEARCH_BUDGET = 6.0
FY_ROWS = 2
FQ_ROWS = 4
SCHEMA_VERSION = 'financial-reference-selection-v1'
CONTRACT_RELATIVE = 'workers/tradingview-history/financial_fields.json'
ANCHOR_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
CURRENCY_RE = re.compile(r'^[A-Za-z]{3}$')
SOURCE_URL_PREFIX = 'https://www.tradingview.com/symbols/'
FAILURE_REASONS = {
    'timeout': '标准化财务参考读取超出协作预算，本次未获得可用数据。',
    'unavailable': '标准化财务参考暂不可用，本次未获得可用数据。',
    'invalid_contract': '标准化财务参考数据结构不符合本机契约，已拒绝该结果。',
    'unsupported': '当前服务未提供标准化财务参考读取入口，未获取数据。',
}
NOT_APPLICABLE_REASON = '已知 ETF/基金：本入口不提供公司财务参考，也不自动代查底层公司。'

_CONTRACT = None


class _InvalidContract(Exception):
    pass


def _contract():
    """The fixed nine-metric manifest shared with the supplier adapter."""
    global _CONTRACT
    if _CONTRACT is None:
        raw = json.loads((ROOT / CONTRACT_RELATIVE).read_text('utf-8'))
        metrics = []
        for metric in raw.get('metrics') or []:
            metrics.append({'id': metric['id'], 'label': metric['label'],
                            'statement': metric['statement'], 'kind': metric['kind']})
        ids = [metric['id'] for metric in metrics]
        if len(ids) != 9 or len(set(ids)) != 9:
            raise RuntimeError('financial_fields.json must define nine distinct metrics')
        _CONTRACT = {'metrics': metrics, 'ids': ids, 'id_set': frozenset(ids)}
    return _CONTRACT


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _currency(value):
    if value is None:
        return None
    if not isinstance(value, str) or not CURRENCY_RE.fullmatch(value):
        raise _InvalidContract('currency')
    return value.upper()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _context(symbol, status, *, data=None, retrieved_at=None, source_dataset_hash=None,
             selection=None, selection_hash=None, code=None, reason=None):
    result = {
        'ticker': symbol,
        'read_only': True,
        'llm_calls': False,
        'task_started': False,
        'cache_may_update': True,
        'status': status,
        'source': _source(),
        'retrieved_at': retrieved_at,
        'prepared_at': now(),
        'timestamp': None,
        'source_dataset_hash': source_dataset_hash,
    }
    if data is not None:
        result['data'] = data
    if selection is not None:
        result['selection'] = selection
    if selection_hash is not None:
        result['selection_hash'] = selection_hash
    if code is not None:
        result['code'] = code
    if reason is not None:
        result['reason'] = reason
    return result


def _source():
    return FINANCIAL_SOURCE


def _limitations():
    return list(FINANCIAL_LIMITATIONS)


def _failure(symbol, code):
    return _context(symbol, 'unavailable', code=code, reason=FAILURE_REASONS[code])


def _row(symbol, row, metric_ids):
    if not isinstance(row, dict):
        raise _InvalidContract('row')
    label = row.get('provider_period_label')
    anchor = row.get('source_period_anchor')
    if not isinstance(label, str) or not label or len(label) > 32:
        raise _InvalidContract('label')
    if not isinstance(anchor, str) or not ANCHOR_RE.fullmatch(anchor):
        raise _InvalidContract('anchor')
    try:
        date.fromisoformat(anchor)
    except ValueError:
        raise _InvalidContract('anchor') from None
    values = row.get('values')
    if not isinstance(values, dict) or set(values) != set(metric_ids):
        raise _InvalidContract('values')
    clean = {}
    for metric_id in metric_ids:
        value = values[metric_id]
        if value is not None and not _finite(value):
            # bool, NaN, inf and strings are not amounts; a real 0 is kept.
            raise _InvalidContract('value')
        clean[metric_id] = value
    for field in ('reported_period_end', 'published_at', 'filed_at'):
        if row.get(field) is not None:
            raise _InvalidContract(field)
    return {
        'provider_period_label': label,
        'source_period_anchor': anchor,
        'values': clean,
        'reported_period_end': None,
        'published_at': None,
        'filed_at': None,
    }


def _period(symbol, period, kind, limit, metric_ids):
    if not isinstance(period, dict) or period.get('period_kind') != kind:
        raise _InvalidContract('period')
    rows = period.get('rows')
    if not isinstance(rows, list) or len(rows)>256:
        raise _InvalidContract('rows')
    clean = [_row(symbol, row, metric_ids) for row in rows]
    pattern = r'\d{4}' if kind == 'FY' else r'\d{4}-Q[1-4]'
    if any(not re.fullmatch(pattern, row['provider_period_label']) for row in clean):
        raise _InvalidContract('period_label')
    anchors=[row['source_period_anchor'] for row in clean]
    if anchors!=sorted(anchors) or len(set(anchors))!=len(anchors):
        raise _InvalidContract('period_order')
    # The verified service contract is oldest first; take the tail as-is and
    # never re-sort or rewrite a supplier value.
    return clean[-limit:], len(clean)


def _data(symbol, source, *, not_applicable=False):
    contract = _contract()
    metrics = [dict(metric) for metric in contract['metrics']]
    data = source.get('data') if isinstance(source, dict) else None
    if not isinstance(data, dict):
        raise _InvalidContract('data')
    if data.get('ticker') != symbol:
        raise _InvalidContract('ticker')
    source_url = data.get('source_url')
    if source_url is not None and (not isinstance(source_url, str) or not source_url.startswith(SOURCE_URL_PREFIX)):
        raise _InvalidContract('source_url')
    limitations = data.get('limitations')
    if not isinstance(limitations, list) or len(limitations) > 12 \
            or not all(isinstance(item, str) and len(item)<=1024 for item in limitations):
        raise _InvalidContract('limitations')
    metrics_in = data.get('metrics')
    if not isinstance(metrics_in, list) or len(metrics_in) != 9:
        raise _InvalidContract('metrics')
    if {metric.get('id') if isinstance(metric, dict) else None for metric in metrics_in} != contract['id_set']:
        raise _InvalidContract('metrics')
    instrument_type = data.get('instrument_type')
    if instrument_type is not None and (not isinstance(instrument_type, str) or len(instrument_type)>32):
        raise _InvalidContract('instrument_type')
    applicability = data.get('applicability')
    if applicability not in ('financial_reference', 'not_applicable', 'unknown'):
        raise _InvalidContract('applicability')
    amount_currency = _currency(data.get('amount_currency'))
    quote_currency = _currency(data.get('quote_currency'))
    issuer_currency = _currency(data.get('issuer_reporting_currency'))
    fx_rate = data.get('fx_rate')
    if issuer_currency is not None or fx_rate is not None:
        raise _InvalidContract('fx_rate')
    verified = data.get('fx_conversion_verified')
    if verified is not False:
        raise _InvalidContract('fx_conversion_verified')
    company_symbol = data.get('company_symbol')
    if not not_applicable:
        if not isinstance(company_symbol,str) or company_symbol not in {exchange+':'+symbol for exchange in EXCHANGES}:
            raise _InvalidContract('company_symbol')
        exchange=company_symbol.split(':',1)[0]
        expected_url=f'https://www.tradingview.com/symbols/{exchange}-{symbol}/financials-overview/'
        if source_url!=expected_url:raise _InvalidContract('source_url')

    periods = data.get('periods') if not not_applicable else {}
    if not isinstance(periods, dict):
        raise _InvalidContract('periods')
    selected = {}
    counts = {}
    if not_applicable:
        for kind in ('FY', 'FQ'):
            selected[kind] = []
            counts[kind] = 0
    else:
        for kind, limit in (('FY', FY_ROWS), ('FQ', FQ_ROWS)):
            rows, total = _period(symbol, periods.get(kind), kind, limit, contract['ids'])
            selected[kind] = rows
            counts[kind] = total
        if amount_currency is None and any(value is not None for rows in selected.values()
                                          for row in rows for value in row['values'].values()):
            raise _InvalidContract('amount_currency')

    bounded = {
        'ticker': symbol,
        'company_symbol': company_symbol,
        'instrument_type': instrument_type,
        'applicability': 'not_applicable' if not_applicable else applicability,
        'amount_currency': amount_currency,
        'quote_currency': quote_currency,
        'issuer_reporting_currency': issuer_currency,
        'fx_rate': fx_rate,
        'fx_conversion_verified': verified,
        'source_url': source_url,
        'metrics': metrics,
        'periods': {
            kind: {
                'period_kind': kind,
                'rows': selected[kind],
                'available': any(value is not None for row in selected[kind]
                                 for value in row['values'].values()),
            }
            for kind in ('FY', 'FQ')
        },
        'limitations': list(limitations),
        'eligibility': {'point_in_time': False, 'valuation': False},
    }
    amounts=[value for rows in selected.values() for row in rows for value in row['values'].values()]
    bounded['quality']={'scope':'selected_rows_only','available_cells':sum(value is not None for value in amounts),
                        'total_cells':len(amounts),'missing_cells':sum(value is None for value in amounts)}
    period_issues=period_quality_issues(source)
    if period_issues:
        bounded['source_period_issues']={'scope':'full_source_snapshot','issues':period_issues}
    if not_applicable:
        underlying = profile(symbol).get('underlying')
        bounded['underlying_company'] = underlying
        bounded['underlying_lookup'] = 'not_performed'
        bounded['reason'] = NOT_APPLICABLE_REASON
    selection = {
        'schema_version': SCHEMA_VERSION,
        'FY': {'source_row_count': counts['FY'], 'selected_row_count': len(selected['FY']), 'row_limit': FY_ROWS},
        'FQ': {'source_row_count': counts['FQ'], 'selected_row_count': len(selected['FQ']), 'row_limit': FQ_ROWS},
        'metric_ids': list(contract['ids']),
        'ordering': 'source ascending, tail slice, values unchanged',
    }
    payload = {
        'schema_version': SCHEMA_VERSION,
        'ticker': symbol,
        'company_symbol': company_symbol,
        'applicability': bounded['applicability'],
        'amount_currency': amount_currency,
        'quote_currency': quote_currency,
        'metric_ids': list(contract['ids']),
        'periods': {
            kind: [dict(row) for row in selected[kind]]
            for kind in ('FY', 'FQ')
        },
        'selection': selection,
    }
    if period_issues:
        payload['source_period_issues']=bounded['source_period_issues']
    return bounded, selection, hashlib.sha256(_json(payload).encode('utf-8')).hexdigest()


def _build(symbol, source):
    if not isinstance(source, dict):
        raise _InvalidContract('result')
    if source.get('source') != _source():
        raise _InvalidContract('source')
    source=annotate_period_quality(source)
    status = source.get('status')
    retrieved=source.get('retrieved_at')
    if retrieved is not None:
        try:
            if not isinstance(retrieved,str) or len(retrieved)>64:raise ValueError
            if datetime.fromisoformat(retrieved.replace('Z','+00:00')).tzinfo is None:raise ValueError
        except ValueError:raise _InvalidContract('retrieved_at') from None
    if status in ('ok','partial','stale') and source.get('timestamp') is not None:
        raise _InvalidContract('timestamp')
    digest=source.get('dataset_hash')
    if digest is not None and (not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest)):
        raise _InvalidContract('dataset_hash')
    if status=='unavailable':
        return _context(symbol,'unavailable',retrieved_at=source.get('retrieved_at'),
                        code='unavailable',reason=FAILURE_REASONS['unavailable'])
    if status == 'not_applicable':
        data, selection, digest = _data(symbol, source, not_applicable=True)
        return _context(symbol, 'not_applicable', data=data, retrieved_at=source.get('retrieved_at'),
                        source_dataset_hash=source.get('dataset_hash'),
                        selection=selection, selection_hash=digest)
    if status not in ('ok', 'partial','stale'):
        raise _InvalidContract('status')
    data, selection, digest = _data(symbol, source)
    if status=='ok' and data.get('source_period_issues'):status='partial'
    return _context(symbol, status, data=data, retrieved_at=source.get('retrieved_at'),
                    source_dataset_hash=source.get('dataset_hash'),
                    selection=selection, selection_hash=digest)


async def _settle(task):
    """Cancel and await one preparation task, tolerating repeated cancellation."""
    if task is None:
        return
    await _settle_all([task])


async def _settle_all(tasks, group=None):
    for task in tasks:
        if not task.done():task.cancel()
    # Drain the original aggregate too: shielding it without keeping/retrieving
    # its eventual exception otherwise leaves an unobserved cancelled Future.
    accepted=list(tasks)+([group] if group is not None else [])
    await complete_cleanup(asyncio.gather(*accepted,return_exceptions=True))


async def financial_research_context(service, symbol):
    """Return bounded standardized financial reference evidence for one symbol.

    The read is capped at ``FINANCIAL_RESEARCH_BUDGET`` seconds; ordinary
    failures degrade to a fixed ``unavailable`` package without reflecting the
    exception text. Cancellation is propagated after the read is reaped.
    """
    symbol = ticker(symbol)
    if profile(symbol).get('asset_type') == 'etf':
        return _local_not_applicable(symbol)
    financials = getattr(service, 'financials', None)
    if not callable(financials):
        return _failure(symbol, 'unsupported')
    task = None
    try:
        task = asyncio.ensure_future(financials(symbol))
        source = await asyncio.wait_for(asyncio.shield(task), FINANCIAL_RESEARCH_BUDGET)
    except asyncio.TimeoutError:
        await _settle(task)
        return _failure(symbol, 'timeout')
    except asyncio.CancelledError:
        await _settle(task)
        raise
    except Exception:
        await _settle(task)
        return _failure(symbol, 'unavailable')
    try:
        return _build(symbol, source)
    except _InvalidContract:
        return _failure(symbol, 'invalid_contract')
    except Exception:
        return _failure(symbol, 'unavailable')


def _local_not_applicable(symbol):
    data = {
        'ticker': symbol,
        'company_symbol': None,
        'instrument_type': 'etf',
        'applicability': 'not_applicable',
        'amount_currency': None,
        'quote_currency': None,
        'issuer_reporting_currency': None,
        'fx_rate': None,
        'fx_conversion_verified': False,
        'source_url': None,
        'metrics': [dict(metric) for metric in _contract()['metrics']],
        'periods': {
            'FY': {'period_kind': 'FY', 'rows': [], 'available': False},
            'FQ': {'period_kind': 'FQ', 'rows': [], 'available': False},
        },
        'limitations': _limitations(),
        'eligibility': {'point_in_time': False, 'valuation': False},
        'underlying_company': profile(symbol).get('underlying'),
        'underlying_lookup': 'not_performed',
        'reason': NOT_APPLICABLE_REASON,
    }
    selection = {
        'schema_version': SCHEMA_VERSION,
        'FY': {'source_row_count': 0, 'selected_row_count': 0, 'row_limit': FY_ROWS},
        'FQ': {'source_row_count': 0, 'selected_row_count': 0, 'row_limit': FQ_ROWS},
        'metric_ids': list(_contract()['ids']),
        'ordering': 'source ascending, tail slice, values unchanged',
    }
    payload = {
        'schema_version': SCHEMA_VERSION,
        'ticker': symbol,
        'company_symbol': None,
        'applicability': 'not_applicable',
        'amount_currency': None,
        'quote_currency': None,
        'metric_ids': list(_contract()['ids']),
        'periods': {'FY': [], 'FQ': []},
        'selection': selection,
    }
    digest = hashlib.sha256(_json(payload).encode('utf-8')).hexdigest()
    return _context(symbol, 'not_applicable', data=data, selection=selection,
                    selection_hash=digest)


async def prepare_market_research(service, symbol, with_financial=False):
    """Prepare quote, history and optional financial evidence concurrently.

    Returns ``(quote, history, financial_context_or_None)``. Quote and history
    results and errors stay exactly as the service returned them; the
    financial read already degrades safely. On any error or caller cancellation
    every task this call created is cancelled and awaited before re-raising.
    """
    tasks = []; group = None
    try:
        tasks.append(asyncio.ensure_future(service.quote(symbol)))
        tasks.append(asyncio.ensure_future(service.history(symbol)))
        if with_financial:
            tasks.append(asyncio.ensure_future(financial_research_context(service, symbol)))
        # This scope owns cancellation. Let settlement send it once, rather
        # than gather propagating it first and interrupting async cleanup later.
        group = asyncio.gather(*tasks)
        values = await asyncio.shield(group)
    except BaseException:
        await _settle_all(tasks,group)
        raise
    return values[0], values[1], (values[2] if with_financial else None)


async def prepare_research_evidence(service, symbol, with_financial=False,
                                    with_news=False, event_ids=None):
    """Prepare quote, history, optional financial and optional news evidence.

    Returns ``(quote, history, financial_context_or_None, news_bundle_or_None)``.

    ``with_news=False`` reuses :func:`prepare_market_research` unchanged and never
    touches news intelligence. With news enabled the two independent read groups
    (market preparation and the news bundle) run as two concurrent tasks created
    by this call; ``event_ids`` is forwarded as the same object in the same order
    so the news selection contract is unchanged. Both task handles are owned
    here: on any error, caller cancellation or a synchronous creation failure
    every task created by this call is cancelled and awaited through the existing
    settlement helpers before the original exception propagates. No extra read,
    lookup, cache or global concurrency slot is introduced.
    """
    if not with_news:
        quote, history, financial_context = await prepare_market_research(
            service, symbol, with_financial=with_financial)
        return quote, history, financial_context, None
    news_intelligence = service.news_intelligence
    tasks = []; group = None
    try:
        tasks.append(asyncio.ensure_future(
            prepare_market_research(service, symbol, with_financial=with_financial)))
        tasks.append(asyncio.ensure_future(
            news_intelligence.research_evidence(symbol, event_ids)))
        group = asyncio.gather(*tasks)
        market, news = await asyncio.shield(group)
    except BaseException:
        await _settle_all(tasks,group)
        raise
    quote, history, financial_context = market
    return quote, history, financial_context, news
