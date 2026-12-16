"""What Flash actually receives is distinct from event-label coverage.

Temporary local stores and a capture-only model; no provider or network.
"""
import copy
import json
from types import SimpleNamespace

import pytest

from marketpilot.news_intelligence import NewsIntelligence, reusable_quick_report
from marketpilot.storage import Store


def setup(tmp_path, limitations=None):
    captured = []
    async def complete(messages, **kwargs):
        captured.append((copy.deepcopy(messages), kwargs))
        return {'content': json.dumps({'summary': 'Synthetic report', 'stock_impacts': [],
                'facts': [], 'scenarios': [], 'limitations': limitations or []})}
    ni = NewsIntelligence(SimpleNamespace(store=Store(tmp_path), llm=SimpleNamespace(
        complete=complete, model_for=lambda purpose: 'deepseek-flash')))
    return ni, captured


async def quick(ni):
    job = await ni.quick('TSLA', [])
    if job.get('cache_hit'): return job
    if job['id'] in ni.workers: await ni.workers[job['id']]
    return await ni.quick_job(job['id'])


@pytest.mark.asyncio
@pytest.mark.parametrize('url,platform', [('https://x.com/i/status/123', 'x'),
    ('https://www.reddit.com/r/stocks/comments/abc123/a_post', 'reddit')])
async def test_long_manual_material_scope_reaches_model_audit_and_user_notes(tmp_path, url, platform):
    ni, captured = setup(tmp_path)
    text = 'Synthetic financial claim. ' * 100 + 'The claim above has NOT been independently confirmed.'
    try:
        await ni.add_material('TSLA', 'Tesla supplied excerpt', url, text)
        events = await ni.events('TSLA', with_labels=False)
        assert events[0].get('material_text_chars') == len(text)
        assert events[0].get('material_excerpt_chars') == 500
        job = await quick(ni)
        assert job['status'] == 'completed' and len(captured) == 1
        payload = json.loads(captured[0][0][1]['content'])
        event = payload['events'][0]
        assert event['excerpt'] == text[:500]
        assert event['source_platform'] == platform and event['source_primary'] is False
        assert event['user_material'] is True and event['time_precision'] == 'unknown'
        assert event['published_at'] is None
        assert event['input_scope']['material_coverage'] == 'partial_supplied_excerpt'
        selection = job['evidence']['model_input_selection']
        row = selection['events'][0]
        assert selection['basis'] == 'stored_event_title_and_excerpt'
        assert row['material_text_chars'] == len(text) and row['excerpt_sent_chars'] == 500
        assert row['material_coverage'] == 'partial_supplied_excerpt'
        assert job['coverage']['model_input_selection'] == selection
        assert any('材料' in note and ('片段' in note or '摘录' in note) for note in job['result']['limitations'])
        assert 'input_scope' in captured[0][0][0]['content'] and '截断' in captured[0][0][0]['content']
    finally: await ni.close()


@pytest.mark.asyncio
async def test_long_feed_fields_keep_originals_and_declare_exact_projection(tmp_path):
    ni, captured = setup(tmp_path)
    title = 'Tesla ' + 'T' * 500
    excerpt = 'Original prefix. ' * 80 + 'Tail qualification remains outside the quick preview.'
    event = ni.normalize({'title': title, 'url': 'https://example.com/tesla', 'excerpt': excerpt},
                         {'id': 'feed', 'name': 'Media', 'scope': 'TSLA'}, False)
    ni.store.ingest_news([event])
    try:
        job = await quick(ni)
        assert job['status'] == 'completed'
        sent = json.loads(captured[0][0][1]['content'])['events'][0]
        assert sent['title'] == title[:300] and sent['excerpt'] == excerpt[:600]
        assert sent['input_scope']['title_truncated'] is True
        assert sent['input_scope']['excerpt_truncated'] is True
        assert 'material_coverage' not in sent['input_scope']
        row = job['evidence']['model_input_selection']['events'][0]
        assert row['title_available_chars'] == len(title) and row['title_sent_chars'] == 300
        assert row['excerpt_available_chars'] == len(excerpt) and row['excerpt_sent_chars'] == 600
        assert job['evidence']['events'][0]['excerpt'] == excerpt
        assert ni.store.news_intelligence_rows()[0]['excerpt'] == excerpt
        assert any('截断' in note for note in job['result']['limitations'])
    finally: await ni.close()


@pytest.mark.asyncio
async def test_historical_manual_length_is_unknown_instead_of_guessed(tmp_path):
    ni, captured = setup(tmp_path)
    event = ni.normalize({'title': 'Tesla old supplied excerpt', 'url': 'https://ir.tesla.com/press',
                          'excerpt': 'x' * 500, 'user_material': True},
                         {'id': 'material:TSLA', 'name': 'Old material', 'scope': 'TSLA'}, True)
    ni.store.ingest_news([event])
    try:
        job = await quick(ni)
        assert job['status'] == 'completed'
        row = job['evidence']['model_input_selection']['events'][0]
        assert row['material_text_chars'] is None and row['material_coverage'] == 'unknown'
        sent = json.loads(captured[0][0][1]['content'])['events'][0]
        assert sent['input_scope']['material_coverage'] == 'unknown'
        assert 'material_text_chars' not in ni.store.news_intelligence_rows()[0]
    finally: await ni.close()


@pytest.mark.asyncio
async def test_full_short_supplied_excerpt_does_not_claim_full_platform_post(tmp_path):
    ni, captured = setup(tmp_path)
    text = 'User supplied only this public excerpt. No verification is implied.'
    try:
        await ni.add_material('TSLA', 'Tesla short supplied text', 'https://x.com/i/status/234', text)
        job = await quick(ni)
        assert job['status'] == 'completed'
        row = job['evidence']['model_input_selection']['events'][0]
        assert row['material_coverage'] == 'complete_supplied_excerpt'
        assert row['material_text_chars'] == len(text) == row['excerpt_sent_chars']
        assert job['evidence']['events'][0]['verification'] == '用户摘录 · 待核实'
        assert any('全文' in note or '原帖' in note for note in job['result']['limitations'])
    finally: await ni.close()


@pytest.mark.asyncio
async def test_scope_notes_keep_report_reusable_at_full_model_limitations(tmp_path):
    ni, captured = setup(tmp_path, ['Model note ' + str(i) for i in range(10)])
    try:
        await ni.add_material('TSLA', 'Tesla supplied text', 'https://x.com/i/status/345', 'public text ' * 70)
        job = await quick(ni)
        assert job['status'] == 'completed'
        assert len(job['model_result']['limitations']) == 10
        assert job['result']['limitations'][:10] == job['model_result']['limitations']
        assert len(job['result']['limitations']) <= 12
        events = await ni.events('TSLA', with_labels=False)
        assert reusable_quick_report(job, job['signature'], 'TSLA', 'deepseek-flash', events)
        again = await quick(ni)
        assert again['id'] == job['id'] and again['cache_hit'] and len(captured) == 1
    finally: await ni.close()


@pytest.mark.asyncio
async def test_changed_actual_input_scope_invalidates_cache_without_rewriting_old_report(tmp_path):
    ni, captured = setup(tmp_path)
    event = ni.normalize({'title': 'Tesla old supplied excerpt', 'url': 'https://ir.tesla.com/press',
                          'excerpt': 'x' * 500, 'user_material': True},
                         {'id': 'material:TSLA', 'name': 'Old material', 'scope': 'TSLA'}, True)
    ni.store.ingest_news([event])
    try:
        first = await quick(ni)
        original = ni.store.snapshot(first['id'])
        assert first['evidence']['model_input_selection']['events'][0]['material_coverage'] == 'unknown'
        event['material_text_chars'] = 500
        ni.store.ingest_news([event])
        second = await quick(ni)
        assert second['id'] != first['id'] and len(captured) == 2
        assert second['signature'] != first['signature']
        assert second['evidence']['model_input_selection']['events'][0]['material_coverage'] == 'complete_supplied_excerpt'
        assert ni.store.snapshot(first['id']) == original
    finally: await ni.close()


@pytest.mark.parametrize('count', [None, True, -1, 499, '500', float('nan'), 60001])
def test_invalid_or_inconsistent_original_length_remains_unknown(count):
    from marketpilot.quick_input import build_quick_input
    event = {'event_id': 'one', 'title': 'Tesla', 'excerpt': 'x' * 500,
             'user_material': True, 'material_text_chars': count}
    compact, selection = build_quick_input('TSLA', {'asset_type': 'equity'}, [event])
    assert compact['events'][0]['input_scope']['material_coverage'] == 'unknown'
    assert selection['events'][0]['material_text_chars'] is None


def test_six_event_projection_is_bounded_unicode_preserving_and_does_not_mutate():
    from marketpilot.quick_input import build_quick_input
    events = [{'event_id': str(i), 'title': '中文😀' * 300, 'excerpt': 'original中文😀' * 200,
               'source_primary': False, 'verification': '媒体线索 · 待核实'} for i in range(6)]
    original = copy.deepcopy(events)
    compact, selection = build_quick_input('TSLA', {'asset_type': 'equity'}, events)
    assert events == original and len(compact['events']) == 6
    for source, sent, scope in zip(events, compact['events'], selection['events']):
        assert sent['title'] == source['title'][:300] and sent['excerpt'] == source['excerpt'][:600]
        assert scope['title_sent_chars'] == 300 and scope['excerpt_sent_chars'] == 600
    assert '原文' not in compact


def test_sparse_wire_flags_omit_only_documented_defaults_not_unknown_material_scope():
    from marketpilot.quick_input import build_quick_input
    events = [{'event_id': 'feed', 'title': 'short', 'excerpt': 'short',
               'source_primary': False, 'source_platform': 'unrecorded'},
              {'event_id': 'manual', 'title': 'short', 'excerpt': 'short', 'user_material': True}]
    compact, selection = build_quick_input('TSLA', {}, events)
    assert 'input_scope' not in compact['events'][0] and 'source_platform' not in compact['events'][0]
    assert compact['events'][0]['source_primary'] is False
    assert compact['events'][1]['input_scope'] == {'material_coverage': 'unknown'}
    assert all(row['title_truncated'] is False and row['excerpt_truncated'] is False for row in selection['events'])


@pytest.mark.parametrize('damage', ['missing_fields', 'impossible_count', 'invented_completeness'])
def test_malformed_scope_is_not_presented_as_a_measured_read(damage):
    from marketpilot.quick_input import build_quick_input, scope_note
    event = {'event_id': 'opaque-not-for-display', 'title': 'Sensitive title',
             'excerpt': 'x' * 500, 'user_material': True}
    _, selection = build_quick_input('TSLA', {}, [event])
    note = scope_note(selection)
    assert note and event['event_id'] not in note and event['title'] not in note
    if damage == 'missing_fields': selection['events'] = [{}]
    elif damage == 'impossible_count': selection['events'][0]['excerpt_sent_chars'] = 501
    else: selection['events'][0]['material_coverage'] = 'complete_supplied_excerpt'
    assert scope_note(selection) == ''
