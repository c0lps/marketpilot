"""新闻轮询传输：真实 ASGI 路由 + 纯响应辅助的回归。

路由用 fakeNI/Workspace 猴补模块级 service，不读库、不调模型、不触网；
辅助函数单独验证修订绑定、编码语义与输入不变。
"""
import copy
import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from fastapi.encoders import jsonable_encoder

from marketpilot import news_poll

REVISION = re.compile(r'^[0-9a-f]{64}$')
HEADER = news_poll.REVISION_HEADER


def _recent(hours=1):
    """相对当前 UTC 的时点，保证 summary 的 7 日窗口不过期。"""
    from datetime import timedelta
    return (datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=hours)).isoformat()


def event(event_id, title, **extra):
    published = _recent(2)
    seen = _recent(1)
    row = {
        'event_id': event_id,
        'title': title,
        'url': 'https://example.com/' + event_id,
        'published_at': published,
        'first_seen_at': seen,
        'source': 'Yahoo RSS',
        'source_status': 'ok',
        'sources': [{'source_id': 'yahoo-rss:TSLA', 'name': 'Yahoo RSS · TSLA', 'status': 'ok',
                     'published_at': published,
                     'url': 'https://example.com/' + event_id}],
        'tags': ['earnings'],
        'saved': False,
        'notes': '',
        'tracking': {'saved': False, 'notes': ''},
    }
    row.update(extra)
    return row


def view(symbol='TSLA', events=None):
    events = [event('e1', 'Tesla deliveries'), event('e2', 'Tesla robotaxi 提示')] if events is None else events
    return {
        'ticker': symbol,
        'instrument': {'symbol': symbol, 'asset_type': 'company'},
        'collection': {'status': 'healthy', 'usable_sources': 4, 'enabled_sources': 5,
                       'filtered_sources': 0,
                       'note': '采集状态不代表新闻发布时间或行情实时性；历史记录保留原日期。'},
        'automation': {'enabled': False, 'status': 'disabled', 'message': '自动分析已关闭',
                       'window_seconds': 3600, 'max_admissions': 3, 'admitted_attempts': None,
                       'last_attempt': None, 'last_ticker': None, 'last_source_id': None,
                       'last_job_id': None, 'last_status': None, 'reason_code': None},
        'events': events,
        'sources': [{'id': 'yahoo-search:TSLA', 'name': 'Yahoo 搜索 · TSLA', 'status': 'ok',
                     'last_success': _recent(3), 'retry_after_seconds': 0}],
        'quick_reports': [],
        'config': {'auto_quick': False, 'company_interval': 180, 'terms': [], 'excluded': [],
                   'sources': [], 'watchlist': ['TSLA']},
        'limitations': ['新闻源状态与事件发布时间分开；首次回填不等于新突发'],
        'served_at': _recent(0),
    }


@pytest.fixture
def context(monkeypatch):
    from marketpilot import app as module
    state = {'result': view()}

    class FakeNI:
        def __init__(self):
            self.calls = []

        async def view(self, symbol, *, summary=False):
            self.calls.append((symbol, summary))
            return copy.deepcopy(state['result'])

    ni = FakeNI()
    jobs = [
        {'id': 'job-1', 'ticker': 'TSLA', 'status': 'completed', 'question': 'q',
         'created_at': '2026-10-27T06:00:00+00:00', 'news_request': {'event_ids': []}},
        {'id': 'job-2', 'ticker': 'AAPL', 'status': 'completed', 'question': 'q',
         'created_at': '2026-10-27T05:00:00+00:00', 'news_request': None},
    ]
    ws = SimpleNamespace(
        list=lambda: copy.deepcopy(jobs),
        news_summary=lambda symbol: {'id': 'job-1', 'ticker': symbol, 'status': 'completed',
                                     'actual_engine': 'fixture', 'fallback': False},
    )
    monkeypatch.setattr(module, 'service', SimpleNamespace(news_intelligence=ni))
    monkeypatch.setattr(module, 'workspace', ws)
    return module, ni, state


async def get(module, path, headers=None):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),
                                 base_url='http://testserver', trust_env=False) as client:
        return await client.get(path, headers=headers or {})


@pytest.mark.asyncio
async def test_full_view_contract_unchanged(context):
    module, ni, _ = context
    response = await get(module, '/api/intelligence/TSLA')
    assert response.status_code == 200
    body = response.json()
    expected = set(view()) | {'deep_reports'}
    assert set(body) == expected
    assert '_news_poll' not in body
    assert [e['event_id'] for e in body['events']] == ['e1', 'e2']
    assert body['deep_reports'] == [{'id': 'job-1', 'ticker': 'TSLA', 'status': 'completed',
                                     'question': 'q', 'created_at': '2026-10-27T06:00:00+00:00',
                                     'news_request': {'event_ids': []}}]
    assert ni.calls == [('TSLA', False)]


@pytest.mark.asyncio
async def test_summary_contract_unchanged(context):
    module, ni, _ = context
    response = await get(module, '/api/intelligence/TSLA?view=summary')
    body = response.json()
    assert response.status_code == 200
    assert set(body) == {'ticker', 'instrument', 'collection', 'event_count', 'lead', 'deep', 'served_at'}
    assert body['event_count'] == 2 and body['lead']['event_id'] == 'e1'
    assert body['deep'] == {'id': 'job-1', 'ticker': 'TSLA', 'status': 'completed',
                            'actual_engine': 'fixture', 'fallback': False}
    assert '_news_poll' not in body and 'events' not in body
    assert ni.calls == [('TSLA', True)]


@pytest.mark.asyncio
async def test_poll_first_read_returns_full_events_and_revision(context):
    module, ni, _ = context
    response = await get(module, '/api/intelligence/TSLA?view=poll')
    body = response.json()
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['content-type'].startswith('application/json')
    full = await get(module, '/api/intelligence/TSLA')
    assert {k: v for k, v in body.items() if k not in ('events', '_news_poll')} == {
        k: v for k, v in full.json().items() if k != 'events'}
    assert [e['event_id'] for e in body['events']] == ['e1', 'e2']
    poll = body['_news_poll']
    assert poll['version'] == 'news-poll:v1'
    assert REVISION.match(poll['events_revision'])
    assert poll['events_unchanged'] is False and poll['events_count'] == 2
    assert body['_news_poll']['events_revision'] == news_poll.events_revision('TSLA', body['events'])
    assert ni.calls == [('TSLA', False), ('TSLA', False)]


@pytest.mark.asyncio
async def test_poll_revision_match_omits_events_but_returns_current_metadata(context):
    module, _ni, state = context
    first = (await get(module, '/api/intelligence/TSLA?view=poll')).json()
    revision = first['_news_poll']['events_revision']
    state['result']['served_at'] = '2026-10-27T07:30:00+00:00'
    state['result']['sources'][0]['retry_after_seconds'] = 30
    state['result']['automation']['status'] = 'idle'
    state['result']['collection']['status'] = 'partial'
    response = await get(module, '/api/intelligence/TSLA?view=poll', headers={HEADER: revision})
    body = response.json()
    assert response.status_code == 200
    assert 'events' not in body
    assert set(body) == (set(view()) - {'events'}) | {'deep_reports', '_news_poll'}
    assert body['served_at'] == '2026-10-27T07:30:00+00:00'
    assert body['sources'][0]['retry_after_seconds'] == 30
    assert body['automation']['status'] == 'idle' and body['collection']['status'] == 'partial'
    assert body['_news_poll'] == {'version': 'news-poll:v1', 'events_revision': revision,
                                  'events_unchanged': True, 'events_count': 2}
    assert len(response.content) < len((await get(module, '/api/intelligence/TSLA?view=poll')).content)


@pytest.mark.asyncio
@pytest.mark.parametrize('header', ['', '0' * 64, 'A' * 64, 'a' * 63, 'a' * 65, 'g' * 64,
                                    ' ' + 'a' * 64, 'a' * 64 + ' '])
async def test_invalid_or_mismatched_header_returns_full_events(context, header):
    module, _ni, _ = context
    response = await get(module, '/api/intelligence/TSLA?view=poll', headers={HEADER: header})
    body = response.json()
    assert response.status_code == 200
    assert [e['event_id'] for e in body['events']] == ['e1', 'e2']
    assert body['_news_poll']['events_unchanged'] is False


@pytest.mark.asyncio
async def test_poll_deep_reports_are_present_as_metadata(context):
    module, _ni, _ = context
    body = (await get(module, '/api/intelligence/TSLA?view=poll')).json()
    assert body['deep_reports'][0]['id'] == 'job-1'
    assert 'events' in body


def test_revision_binds_whole_projection_order_sources_labels_times_and_ticker():
    base_events = view()['events']
    base = news_poll.events_revision('TSLA', base_events)
    assert REVISION.match(base)
    mutations = []
    changed_title = copy.deepcopy(base_events); changed_title[0]['title'] = 'Tesla revised deliveries'; mutations.append(changed_title)
    changed_body = copy.deepcopy(base_events); changed_body[0]['content_hash'] = 'changed'; mutations.append(changed_body)
    swapped = copy.deepcopy(base_events); swapped.reverse(); mutations.append(swapped)
    changed_time = copy.deepcopy(base_events); changed_time[1]['sources'][0]['published_at'] = '2026-10-27T02:00:00+00:00'; mutations.append(changed_time)
    changed_source = copy.deepcopy(base_events); changed_source[1]['sources'].append({'source_id': 'official:TSLA', 'name': 'SEC', 'status': 'ok', 'published_at': '2026-10-27T01:59:00+00:00', 'url': 'https://sec.gov/x'}); mutations.append(changed_source)
    changed_tags = copy.deepcopy(base_events); changed_tags[0]['tags'] = ['earnings', 'guidance']; mutations.append(changed_tags)
    changed_saved = copy.deepcopy(base_events); changed_saved[0]['tracking'] = {'saved': True, 'notes': '关注'}; mutations.append(changed_saved)
    changed_notes = copy.deepcopy(base_events); changed_notes[1]['notes'] = '备注'; mutations.append(changed_notes)
    seen = {base}
    for index, events in enumerate(mutations):
        revision = news_poll.events_revision('TSLA', events)
        assert REVISION.match(revision), index
        assert revision not in seen, index
        seen.add(revision)
    assert news_poll.events_revision('AAPL', base_events) not in seen
    assert base_events[0]['title'] == 'Tesla deliveries', '哈希不得修改输入'


def test_helper_encoding_and_input_immutability():
    events = [event('e1', 'Tesla “deliveries”\n第二行\u2028', title_zh='中文行', zero=0, missing=None,
                    amount=Decimal('1.50'), when=datetime(2026, 10, 27, 7, 0, tzinfo=timezone.utc),
                    tags=['earnings', '中文标签', 'emoji🚀'], notes='quote " and backslash \\')]
    result = view(events=events)
    before = copy.deepcopy(result)
    response = news_poll.poll_response(result, None)
    body = json.loads(response.body)
    assert result == before, '响应辅助不得修改输入'
    assert body['ticker'] == 'TSLA' and body['events'][0]['title'] == events[0]['title']
    assert body['events'][0]['title_zh'] == '中文行'
    assert body['events'][0]['zero'] == 0 and body['events'][0]['missing'] is None
    assert body['events'][0]['amount'] == 1.5
    assert body['events'][0]['when'] == '2026-10-27T07:00:00+00:00'
    assert body['events'][0]['tags'] == ['earnings', '中文标签', 'emoji🚀']
    assert body['events'][0]['notes'] == 'quote " and backslash \\'
    assert body['_news_poll']['events_count'] == 1
    assert '中文行'.encode() in response.body and '🚀'.encode() in response.body
    assert b'\\u4e2d' not in response.body, '中文与特殊字符保持 UTF-8'


def test_empty_events_and_decimal_rounding_are_valid():
    result = view(events=[])
    response = news_poll.poll_response(result, None)
    body = json.loads(response.body)
    revision = body['_news_poll']['events_revision']
    assert body['events'] == [] and body['_news_poll']['events_count'] == 0
    assert body['_news_poll']['events_unchanged'] is False
    match = json.loads(news_poll.poll_response(result, revision).body)
    assert 'events' not in match
    assert match['_news_poll']['events_unchanged'] is True
    assert match['_news_poll']['events_count'] == 0


def test_revision_keeps_sorted_payload_algorithm():
    """修订算法（排序后的 version/ticker/events 对象）保持不变。"""
    events = view()['events']
    expected = hashlib.sha256(json.dumps(
        {'version': 'news-poll:v1', 'ticker': 'TSLA', 'events': events},
        ensure_ascii=False,
        allow_nan=False,
        separators=(',', ':'),
        default=jsonable_encoder,
        sort_keys=True,
    ).encode('utf-8')).hexdigest()
    assert news_poll.events_revision('TSLA', events) == expected


def test_poll_full_response_encodes_events_only_once(monkeypatch):
    """完整 poll 响应中事件数组只被 json.dumps 编码一次（响应与哈希共用片段）。"""
    events = [event('e1', 'Tesla deliveries'), event('e2', 'Tesla robotaxi 提示')]
    result = view(events=events)
    real_dumps = json.dumps
    encoded = []

    def spy(value, *args, **kwargs):
        text = real_dumps(value, *args, **kwargs)
        encoded.append((value, text))
        return text

    monkeypatch.setattr(news_poll.json, 'dumps', spy)
    response = news_poll.poll_response(result, None)

    event_encodings = [(value, text) for value, text in encoded if value is events]
    assert len(event_encodings) == 1, '事件数组必须在一次 full poll 中只编码一次'
    fragment = event_encodings[0][1].encode('utf-8')
    assert response.body.startswith(b'{"events":' + fragment + b',')
    assert response.body.count(fragment) == 1
    assert not any(isinstance(value, dict) and 'events' in value for value, _ in encoded), \
        '不得再把包含 events 的对象整体编码一次'
    body = json.loads(response.body)
    assert body['_news_poll']['events_revision'] == news_poll.events_revision('TSLA', events)


def test_valid_revision_rejects_bad_header_values():
    good = 'a' * 64
    assert news_poll.valid_revision(good) == good
    for value in (None, '', good.upper(), 'a' * 63, 'a' * 65, ' ' + good, good + '\n', 'g' * 64, 123):
        assert news_poll.valid_revision(value) is None, value
