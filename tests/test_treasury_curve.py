"""官方日度平价收益率曲线：离线验收（无网络、无凭据、无真实业务模型）。

覆盖解析契约、14 个期限（含 1.5 个月）、缺值/0/负值、坏文档、流式上限与早停、
状态码/429 退避、9s 预算含队列、取消后恢复、1 月跨年回退、Service 独立缓存与
过期失败保留旧值、路由断连绑定、能力目录不泄漏 URL 也不改现有记录。
"""
import asyncio
import json
import time
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from marketpilot import app as app_module
from marketpilot import capabilities
from marketpilot.adapters import treasury_curve as module
from marketpilot.adapters.http import SourceError
from marketpilot.service import Service
from marketpilot.storage import Store

TODAY = date(2026, 10, 20)

BASE_PREV = {'1m': 4.10, '1.5m': 4.09, '2m': 4.08, '3m': 4.26, '4m': 4.02, '6m': 3.99,
             '1y': 3.95, '2y': 4.74, '3y': 4.68, '5y': 4.79, '7y': 4.95, '10y': 5.09,
             '20y': 5.60, '30y': 5.65}
BASE_LAST = {'1m': 4.30, '1.5m': 4.28, '2m': 4.27, '3m': 4.27, '4m': 4.25, '6m': 4.22,
             '1y': 4.16, '2y': 4.77, '3y': 4.74, '5y': 4.86, '7y': 5.02, '10y': 5.15,
             '20y': 5.66, '30y': 5.71}


# --------------------------------------------------------------- XML helpers
def entry(day, values=None, nulls=(), extra=''):
    values = values or BASE_LAST
    parts = ['<entry><content type="application/xml"><m:properties>',
             f'<d:NEW_DATE m:type="Edm.DateTime">{day}T00:00:00</d:NEW_DATE>',
             f'<d:Id m:type="Edm.Int32">1</d:Id>']
    for tenor_id, _months, _label, field in module.TENORS:
        if tenor_id in nulls:
            parts.append(f'<d:{field} m:null="true" />')
        else:
            parts.append(f'<d:{field} m:type="Edm.Double">{values[tenor_id]}</d:{field}>')
    # 官方 feed 的冗余展示列：必须被忽略，不能变成第 15 个 30 年期限。
    parts.append('<d:BC_30YEARDISPLAY m:type="Edm.Double">9.99</d:BC_30YEARDISPLAY>')
    parts.append(extra)
    parts.append('</m:properties></content></entry>')
    return ''.join(parts)


def feed(*entries):
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom" '
            'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" '
            'xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices">'
            + ''.join(entries) + '</feed>').encode('utf-8')


def empty_feed():
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom" '
            'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" '
            'xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" />').encode('utf-8')


def valid_feed():
    return feed(entry('2026-10-16', BASE_PREV), entry('2026-10-19', BASE_LAST))


# ------------------------------------------------------------ adapter plumbing
class FakeHttp:
    def __init__(self, handler):
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.semaphore = asyncio.Semaphore(6)
        self.cooldowns = {}


@pytest.fixture
async def make_adapter():
    made = []

    def build(handler, today=TODAY, http=None):
        holder = http or FakeHttp(handler)
        made.append(holder.client)
        return module.TreasuryCurveAdapter(holder, today_factory=lambda: today), holder

    yield build
    for client in made:
        await client.aclose()


def route(handlers):
    """按年度返回响应；handlers=year -> httpx.Response 或 callable。"""
    def handler(request):
        year = int(dict(request.url.params)['field_tdr_date_value'])
        result = handlers.get(year, httpx.Response(404))
        return result() if callable(result) else result
    return handler


# --------------------------------------------------------------------- parse
def test_parse_contract_keeps_fourteen_tenors_and_ignores_redundant_column():
    rows = module.parse_year_xml(valid_feed(), 2026, TODAY)
    assert [row['as_of'] for row in rows] == ['2026-10-16', '2026-10-19']
    latest = rows[-1]['values']
    assert len(latest) == 14 and list(latest) == list(module.TENOR_IDS)
    assert latest['1.5m'] == 4.28
    assert latest['30y'] == 5.71  # BC_30YEARDISPLAY=9.99 被忽略
    assert rows[0]['values']['10y'] == 5.09


def test_parse_missing_zero_and_negative_values():
    last = dict(BASE_LAST, **{'1y': 0, '2y': -0.5})
    body = feed(entry('2026-10-19', last, nulls=('3m', '10y')))
    # 手工覆盖 None/N/A/NaN 三种缺值写法
    body = body.replace(b'<d:BC_4MONTH m:type="Edm.Double">4.25</d:BC_4MONTH>', b'<d:BC_4MONTH>N/A</d:BC_4MONTH>')
    body = body.replace(b'<d:BC_6MONTH m:type="Edm.Double">4.22</d:BC_6MONTH>', b'<d:BC_6MONTH />')
    body = body.replace(b'<d:BC_20YEAR m:type="Edm.Double">5.66</d:BC_20YEAR>', b'<d:BC_20YEAR>NaN</d:BC_20YEAR>')
    values = module.parse_year_xml(body, 2026, TODAY)[-1]['values']
    assert values['3m'] is None and values['10y'] is None
    assert values['4m'] is None and values['6m'] is None and values['20y'] is None
    assert values['1y'] == 0 and values['2y'] == -0.5


@pytest.mark.parametrize('body,code', [
    (b'<html><body>not xml</body></html>', 'bad_root'),
    (b'<root/>', 'bad_root'),
    (b'<!DOCTYPE feed [<!ENTITY x "y">]><feed/>', 'forbidden_markup'),
    (b'<!ENTITY foo "bar"><feed/>', 'forbidden_markup'),
    (b'\xff\xfe<feed/>', 'encoding'),
    (b'', 'empty_response'),
    (b'x' * (module.MAX_BODY + 1), 'oversized'),
])
def test_parse_rejects_bad_documents(body, code):
    with pytest.raises(module.CurveParseError) as caught:
        module.parse_year_xml(body, 2026, TODAY)
    assert caught.value.code == code


def test_parse_rejects_bad_dates_conflicts_and_duplicate_fields():
    with pytest.raises(module.CurveParseError) as future:
        module.parse_year_xml(feed(entry('2026-10-21', BASE_LAST)), 2026, TODAY)
    assert future.value.code == 'date_future'
    with pytest.raises(module.CurveParseError) as wrong_year:
        module.parse_year_xml(feed(entry('2025-10-21', BASE_LAST)), 2026, TODAY)
    assert wrong_year.value.code == 'date_year'
    with pytest.raises(module.CurveParseError) as bad_date:
        module.parse_year_xml(feed(entry('not-a-date', BASE_LAST)), 2026, TODAY)
    assert bad_date.value.code == 'date_invalid'
    with pytest.raises(module.CurveParseError) as conflict:
        module.parse_year_xml(feed(entry('2026-10-19', BASE_LAST),
                                   entry('2026-10-19', dict(BASE_LAST, **{'10y': 5.16}))), 2026, TODAY)
    assert conflict.value.code == 'date_conflict'
    duplicate = feed(entry('2026-10-19', BASE_LAST)).replace(
        b'<d:BC_1MONTH m:type="Edm.Double">4.3</d:BC_1MONTH>',
        b'<d:BC_1MONTH m:type="Edm.Double">4.3</d:BC_1MONTH><d:BC_1MONTH>4.3</d:BC_1MONTH>')
    with pytest.raises(module.CurveParseError) as repeated:
        module.parse_year_xml(duplicate, 2026, TODAY)
    assert repeated.value.code == 'duplicate_field'


def test_parse_sorts_unsorted_rows_and_dedupes_identical_entries():
    body = feed(entry('2026-10-19', BASE_LAST), entry('2026-10-16', BASE_PREV),
                entry('2026-10-19', BASE_LAST))
    rows = module.parse_year_xml(body, 2026, TODAY)
    assert [row['as_of'] for row in rows] == ['2026-10-16', '2026-10-19']


def test_empty_feed_is_empty_not_an_error():
    assert module.parse_year_xml(empty_feed(), 2026, TODAY) == []


# ------------------------------------------------------------------- adapter
async def test_envelope_is_official_daily_curve_with_same_day_spreads(make_adapter):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, content=valid_feed())

    adapter, _http = make_adapter(handler)
    result = await adapter.fetch()
    assert result['status'] == 'ok'
    assert result['source'] == 'U.S. Treasury official daily par yield curve'
    assert result['timestamp'] is None and result['delay_level'] == 'unknown'
    assert result['retrieved_at']
    data = result['data']
    assert data['dataset'] == 'treasury_par_yield_curve'
    assert data['observation_basis'] == 'daily_treasury_par_yield_curve'
    assert data['unit'] == 'percent' and data['spread_unit'] == 'basis_points'
    assert data['as_of'] == '2026-10-19' and data['previous_as_of'] == '2026-10-16'
    assert data['published_at'] is None and data['observation_age_days'] == 1
    assert data['changes_bp']['10y'] == 6.0
    assert data['spreads_bp'] == {'10y_2y': 38.0, '10y_3m': 88.0}
    assert data['spread_changes_bp'] == {'10y_2y': 3.0, '10y_3m': 5.0}
    assert len(data['tenors']) == 14 and data['tenors'][1] == {
        'id': '1.5m', 'months': 1.5, 'label': '1.5个月', 'field': 'BC_1_5MONTH'}
    assert len(data['history']) == 2 and data['years_requested'] == [2026]
    assert data['source_urls'][0].endswith('field_tdr_date_value=2026')
    assert len(requests) == 1
    assert requests[0].url.host == 'home.treasury.gov'


async def test_previous_missing_is_partial_without_fabricated_changes(make_adapter):
    adapter, _http = make_adapter(lambda request: httpx.Response(
        200, content=feed(entry('2026-10-19', BASE_LAST))), today=TODAY)
    result = await adapter.fetch()
    assert result['status'] == 'partial'
    data = result['data']
    assert data['previous'] is None and data['previous_as_of'] is None
    assert all(value is None for value in data['changes_bp'].values())
    assert data['spreads_bp']['10y_2y'] == 38.0
    assert data['spread_changes_bp'] == {'10y_2y': None, '10y_3m': None}
    assert any(issue['code'] == 'previous_unavailable' for issue in data['quality']['issues'])


async def test_stale_when_latest_publication_is_older_than_seven_days(make_adapter):
    adapter, _http = make_adapter(lambda request: httpx.Response(200, content=valid_feed()),
                                 today=date(2026, 11, 2))
    result = await adapter.fetch()
    assert result['status'] == 'stale' and result['delay_level'] == 'stale'
    assert result['data']['observation_age_days'] == 14


async def test_missing_cells_are_null_and_counted(make_adapter):
    body = feed(entry('2026-10-16', BASE_PREV), entry('2026-10-19', BASE_LAST, nulls=('3m', '1.5m')))
    adapter, _http = make_adapter(lambda request: httpx.Response(200, content=body))
    result = await adapter.fetch()
    data = result['data']
    assert result['status'] == 'partial'
    assert data['latest']['values']['3m'] is None and data['latest']['values']['1.5m'] is None
    assert data['quality']['missing_cells'] == 2
    assert data['changes_bp']['3m'] is None
    assert data['spreads_bp']['10y_3m'] is None and data['spreads_bp']['10y_2y'] == 38.0


async def test_latest_without_any_value_is_unavailable(make_adapter):
    adapter, _http = make_adapter(lambda request: httpx.Response(
        200, content=feed(entry('2026-10-19', BASE_LAST, nulls=module.TENOR_IDS))))
    result = await adapter.fetch()
    assert result['status'] == 'unavailable'
    assert result['data']['latest'] is None
    assert result['data']['dataset'] == 'treasury_par_yield_curve'
    assert result['diagnostics'][0]['code'] == 'latest_empty'


class ChunkStream(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.yielded = 0
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            self.yielded += 1
            yield chunk

    async def aclose(self):
        self.closed = True


async def test_streaming_stops_early_and_closes_at_two_mib(make_adapter):
    stream = ChunkStream([b'x' * 600_000 for _ in range(5)])
    adapter, _http = make_adapter(lambda request: httpx.Response(200, stream=stream))
    result = await adapter.fetch()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'oversized'
    assert stream.yielded == 4, 'must stop reading as soon as the 2 MiB limit is crossed'
    assert stream.closed is True


@pytest.mark.parametrize('status,headers,code', [
    (401, {}, 'access_denied'),
    (403, {}, 'access_denied'),
    (404, {}, 'symbol_missing'),
    (500, {}, 'upstream_failure'),
    (400, {}, 'upstream_failure'),
    (429, {'Retry-After': '7'}, 'rate_limited'),
])
async def test_status_mapping_and_retry_after_backoff(make_adapter, status, headers, code):
    adapter, http = make_adapter(lambda request: httpx.Response(status, headers=headers))
    result = await adapter.fetch()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == code
    if status == 429:
        wait = http.cooldowns['home.treasury.gov'] - time.monotonic()
        assert 1 <= wait <= 8


async def test_retry_after_is_clamped(make_adapter):
    adapter, http = make_adapter(lambda request: httpx.Response(429, headers={'Retry-After': '0'}))
    await adapter.fetch()
    wait = http.cooldowns['home.treasury.gov'] - time.monotonic()
    assert 0 < wait <= 1.5
    adapter2, http2 = make_adapter(lambda request: httpx.Response(429, headers={'Retry-After': 'later'}))
    await adapter2.fetch()
    wait2 = http2.cooldowns['home.treasury.gov'] - time.monotonic()
    assert 55 <= wait2 <= 60


async def test_budget_includes_semaphore_queue_and_slot_recovers(make_adapter, monkeypatch):
    monkeypatch.setattr(module, 'FETCH_BUDGET', 0.2)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, content=valid_feed())

    adapter, http = make_adapter(handler)
    occupied = 0
    while not http.semaphore.locked():
        await http.semaphore.acquire()
        occupied += 1
    try:
        queued = await adapter.fetch()
    finally:
        for _ in range(occupied):
            http.semaphore.release()
    assert queued['status'] == 'unavailable'
    assert queued['diagnostics'][0]['code'] == 'timeout'
    assert requests == []  # 队列内就超时：没有发出请求
    recovered = await adapter.fetch()
    assert recovered['status'] == 'ok'
    assert len(requests) == 1


class BlockingStream(httpx.AsyncByteStream):
    def __init__(self):
        self.started = asyncio.Event()
        self.closed = False

    async def __aiter__(self):
        self.started.set()
        yield b'<feed'
        await asyncio.Event().wait()

    async def aclose(self):
        self.closed = True


async def test_cancellation_closes_response_releases_slot_and_next_read_works(make_adapter):
    stream = BlockingStream()
    state = {'handler': lambda request: httpx.Response(200, stream=stream)}

    def dispatch(request):
        return state['handler'](request)

    adapter, http = make_adapter(dispatch)
    task = asyncio.ensure_future(adapter.fetch())
    await asyncio.wait_for(stream.started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    for _ in range(3):
        await asyncio.sleep(0)
    assert stream.closed is True
    assert http.cooldowns == {}, 'cancellation must not create a failure backoff'
    assert http.semaphore.locked() is False, 'the slot must be released after cancellation'
    state['handler'] = lambda request: httpx.Response(200, content=valid_feed())
    assert (await adapter.fetch())['status'] == 'ok'


# ------------------------------------------------------------- year fallback
async def test_january_empty_current_year_reads_previous_year(make_adapter):
    calls = []

    def handler(request):
        year = int(dict(request.url.params)['field_tdr_date_value'])
        calls.append(year)
        if year == 2026:
            return httpx.Response(200, content=empty_feed())
        return httpx.Response(200, content=feed(entry('2025-12-31', BASE_LAST)))

    adapter, _http = make_adapter(handler, today=date(2026, 1, 5))
    result = await adapter.fetch()
    assert calls == [2026, 2025]
    assert result['status'] == 'partial'
    data = result['data']
    assert data['years_requested'] == [2026, 2025]
    assert data['as_of'] == '2025-12-31'
    assert data['previous_as_of'] is None


async def test_january_missing_current_year_404_reads_previous_year(make_adapter):
    calls = []

    def handler(request):
        year = int(dict(request.url.params)['field_tdr_date_value'])
        calls.append(year)
        if year == 2026:
            return httpx.Response(404)
        return httpx.Response(200, content=feed(entry('2025-12-30', BASE_PREV),
                                                entry('2025-12-31', BASE_LAST)))

    adapter, _http = make_adapter(handler, today=date(2026, 1, 5))
    result = await adapter.fetch()
    assert calls == [2026, 2025]
    assert result['data']['as_of'] == '2025-12-31'


async def test_january_previous_year_failure_leaves_unavailable(make_adapter):
    adapter, _http = make_adapter(route({
        2026: lambda: httpx.Response(200, content=empty_feed()),
        2025: lambda: httpx.Response(500),
    }), today=date(2026, 1, 5))
    result = await adapter.fetch()
    assert result['status'] == 'unavailable'


async def test_non_january_empty_feed_never_uses_previous_year(make_adapter):
    calls = []

    def handler(request):
        calls.append(int(dict(request.url.params)['field_tdr_date_value']))
        return httpx.Response(200, content=empty_feed())

    adapter, _http = make_adapter(handler, today=date(2026, 6, 5))
    result = await adapter.fetch()
    assert calls == [2026]
    assert result['status'] == 'unavailable'
    assert result['data']['years_requested'] == [2026]


async def test_single_row_current_year_reads_previous_year_for_one_bar(make_adapter):
    adapter, _http = make_adapter(route({
        2026: lambda: httpx.Response(200, content=feed(entry('2026-03-02', BASE_LAST))),
        2025: lambda: httpx.Response(200, content=feed(entry('2025-12-31', BASE_PREV))),
    }), today=date(2026, 3, 3))
    result = await adapter.fetch()
    data = result['data']
    assert data['as_of'] == '2026-03-02' and data['previous_as_of'] == '2025-12-31'
    assert data['changes_bp']['10y'] == 6.0


async def test_single_row_with_previous_year_failure_is_partial(make_adapter):
    adapter, _http = make_adapter(route({
        2026: lambda: httpx.Response(200, content=feed(entry('2026-03-02', BASE_LAST))),
        2025: lambda: httpx.Response(500),
    }), today=date(2026, 3, 3))
    result = await adapter.fetch()
    assert result['status'] == 'partial'
    assert result['data']['previous'] is None
    assert any(issue['code'] == 'previous_year_unavailable'
               for issue in result['data']['quality']['issues'])


# ------------------------------------------------------------------- Service
async def test_service_constructs_offline_and_uses_its_own_cache(make_adapter, tmp_path):
    service = Service(Store(tmp_path))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, content=valid_feed())

    adapter, _http = make_adapter(handler)
    service.treasury = adapter
    first = await service.treasury_curve()
    second = await service.treasury_curve()
    assert first['data']['as_of'] == second['data']['as_of'] == '2026-10-19'
    assert len(requests) == 1, 'the second read must hit the 30-minute cache'
    with service.store.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0] == 0
        keys = [row[0] for row in db.execute('SELECT key FROM cache')]
    assert keys == ['treasury-par-curve-v1'], 'no other cache key or business ledger is written'
    cached = service.store.get('treasury-par-curve-v1')
    assert cached and cached[0]['data']['dataset'] == 'treasury_par_yield_curve'


async def test_expired_cache_survives_a_failed_refresh_with_original_times(make_adapter, tmp_path):
    service = Service(Store(tmp_path))
    adapter, _http = make_adapter(lambda request: httpx.Response(200, content=valid_feed()))
    service.treasury = adapter
    first = await service.treasury_curve()
    retrieved = first['retrieved_at']
    # 手动把缓存改成已过期，再把来源切成 500。
    old = service.store.get('treasury-par-curve-v1')
    service.store.put('treasury-par-curve-v1', old[0], time.time() - 4000)
    failing = FakeHttp(lambda request: httpx.Response(500))
    service.treasury.http = failing
    result = await service.treasury_curve()
    assert result['status'] == 'stale'
    assert result['data']['as_of'] == '2026-10-19'
    assert result['retrieved_at'] == retrieved, 'the original retrieval time must be preserved'
    await failing.client.aclose()


async def test_concurrent_reads_share_one_fetch(make_adapter, tmp_path):
    service = Service(Store(tmp_path))
    requests = []

    async def handler(request):
        requests.append(request)
        await asyncio.sleep(0.05)
        return httpx.Response(200, content=valid_feed())

    adapter, _http = make_adapter(handler)
    service.treasury = adapter
    first, second = await asyncio.gather(service.treasury_curve(), service.treasury_curve())
    assert first['data']['as_of'] == second['data']['as_of'] == '2026-10-19'
    assert len(requests) == 1, 'the per-key lock must merge concurrent reads'


# --------------------------------------------------------------------- route
class Channel:
    def __init__(self):
        self.event = asyncio.Event()
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        if self.calls == 1:
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        await self.event.wait()
        return {'type': 'http.disconnect'}

    def disconnect(self):
        self.event.set()


class Recorder:
    def __init__(self):
        self.messages = []

    async def __call__(self, message):
        self.messages.append(message)

    @property
    def status(self):
        return next((m.get('status') for m in self.messages
                     if m['type'] == 'http.response.start'), None)


def scope(path):
    return {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
            'http_version': '1.1', 'method': 'GET', 'scheme': 'http',
            'path': path, 'raw_path': path.encode(), 'query_string': b'',
            'root_path': '', 'headers': [(b'host', b'testserver')],
            'client': ('127.0.0.1', 40000), 'server': ('127.0.0.1', 8787)}


async def test_route_binds_the_read_to_the_request_disconnect(monkeypatch):
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow():
        started.set()
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()

    monkeypatch.setattr(app_module, 'service', SimpleNamespace(treasury_curve=slow))
    channel, recorder = Channel(), Recorder()
    task = asyncio.ensure_future(app_module.app(
        scope('/api/official/treasury-curve'), channel, recorder))
    await asyncio.wait_for(started.wait(), 2)
    channel.disconnect()
    await asyncio.wait_for(task, 2)
    assert recorder.status == 499
    assert cancelled.is_set(), 'the disconnected read must be cancelled'


# ------------------------------------------------------------- capabilities
def test_capability_catalog_lists_official_curve_without_urls_or_realtime_claim(monkeypatch):
    monkeypatch.setattr(capabilities, 'configured', lambda name: False)
    payload = capabilities.capability_records()
    assert 'treasury_par_curve' in capabilities.dataset_ids()
    row = next(item for item in payload['records'] if item['id'] == 'treasury_par_curve')
    assert row['category'] == '官方宏观' and '美国' in row['market_scope']
    assert row['evidence_state'] == 'partial'
    assert row['entrypoints'] == ['/api/official/treasury-curve']
    assert row['permission']['public_endpoints'] is True
    assert row['permission']['exchange_realtime'] == 'unknown'
    assert 'https://' not in json.dumps(payload, ensure_ascii=False)
    monetary = next(item for item in payload['records'] if item['id'] == 'us_monetary')
    assert monetary['category'] == '行情', 'the existing quote record must stay unchanged'
    assert 'treasury' not in json.dumps(monetary)


def test_explicit_null_date_cannot_be_promoted_to_observation_date():
    body = feed(entry('2026-10-19', BASE_LAST)).replace(b'<d:NEW_DATE ', b'<d:NEW_DATE m:null="true" ')
    with pytest.raises(module.CurveParseError) as caught:
        module.parse_year_xml(body, 2026, TODAY)
    assert caught.value.code == 'date_invalid'


async def test_finite_input_overflow_never_escapes_as_nonfinite_json(make_adapter):
    body = feed(entry('2026-10-16', BASE_PREV), entry('2026-10-19', dict(BASE_LAST, **{'10y': 1e308, '2y': -1e308})))
    adapter, _ = make_adapter(lambda request: httpx.Response(200, content=body))
    result = await adapter.fetch()
    assert result['status'] == 'unavailable'
    json.dumps(result, allow_nan=False)


async def test_large_xml_parsing_runs_outside_the_api_event_loop(make_adapter, monkeypatch):
    import threading
    api_thread = threading.get_ident()
    original = module.parse_year_xml

    def checked_parse(*args):
        assert threading.get_ident() != api_thread, 'XML parsing must not block quote/WebSocket processing'
        return original(*args)

    monkeypatch.setattr(module, 'parse_year_xml', checked_parse)
    adapter, _ = make_adapter(lambda request: httpx.Response(200, content=valid_feed()))
    assert (await adapter.fetch())['status'] == 'ok'
