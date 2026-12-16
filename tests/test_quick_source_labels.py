"""Supplied source labels in the Flash quick input: projection, scope audit, cache key.

All events are synthetic and all stores are temporary. The signature test uses
the real ``NewsIntelligence.quick_inputs`` with the event source swapped; it
still goes through ``evidence_status`` and never calls a provider or the model.
"""
import copy
from types import SimpleNamespace

import pytest

from marketpilot.models import now
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.quick_input import (
    SOURCE_LABEL_LIMIT,
    build_quick_input,
    scope_note,
)
from marketpilot.storage import Store


IDENTITY_FIELDS = ('event_id', 'title', 'excerpt', 'published_at', 'verification',
                   'matched_scope', 'source_primary', 'user_material', 'time_precision')


def event(source=None, **overrides):
    """One synthetic stored event carrying every field the projection reads."""
    row = {
        'event_id': 'event-1',
        'title': 'Tesla synthetic event',
        'excerpt': 'Synthetic excerpt with no claim of verification.',
        'published_at': '2026-10-25T12:00:00+00:00',
        'verification': '媒体线索 · 待核实',
        'source_primary': False,
        'matched_scope': 'company',
        'user_material': False,
        'time_precision': 'timestamp',
        'url': 'https://example.com/a',
        'source_id': 'fixture',
        'content_hash': 'a' * 64,
    }
    if source is not None or 'source' in overrides:
        row['source'] = source
    row.update(overrides)
    return row


def label_keys(row):
    return {key for key in row if key.startswith('source_label_')}


def test_supplied_names_are_copied_verbatim_without_platform_inference_or_mutation():
    events = [event('Reddit'),
              event('Discord', event_id='event-2', source_platform='discord')]
    original = copy.deepcopy(events)
    compact, selection = build_quick_input('TSLA', {'asset_type': 'equity'}, events)

    assert events == original
    assert [row['source_label'] for row in compact['events']] == ['Reddit', 'Discord']
    # A supplied label is not a platform permission: only x/reddit may surface.
    assert 'source_platform' not in compact['events'][0]
    assert 'source_platform' not in compact['events'][1]
    for sent, scope, source in zip(compact['events'], selection['events'], events):
        for field in IDENTITY_FIELDS:
            assert sent[field] == source[field]
        assert scope['source_label_available_chars'] == len(source['source'])
        assert scope['source_label_sent_chars'] == len(source['source'])
        assert scope['source_label_truncated'] is False
        assert 'source_label_truncated' not in sent.get('input_scope', {})


@pytest.mark.parametrize('source', ['', '   ', '\t\n', None, True, False, 0, 3.5,
                                    {'name': 'Reddit'}, ['Reddit']])
def test_missing_or_non_string_source_never_becomes_a_label(source):
    compact, selection = build_quick_input('TSLA', {}, [event(source)])
    sent = compact['events'][0]
    assert 'source_label' not in sent
    assert 'source_label_truncated' not in sent.get('input_scope', {})
    assert label_keys(selection['events'][0]) == set()
    note = scope_note(selection)
    assert note and '来源标签' not in note
    # Nothing is guessed from the other fields.
    assert sent['event_id'] not in note and sent['title'] not in note


def test_object_source_is_never_stringified():
    class Exploding:
        def __str__(self):
            raise AssertionError('an object source must not be coerced into a label')

    compact, selection = build_quick_input('TSLA', {}, [event(Exploding())])
    assert 'source_label' not in compact['events'][0]
    assert label_keys(selection['events'][0]) == set()


def test_unicode_label_limit_is_exact_and_only_over_160_is_marked():
    exact = '来' * SOURCE_LABEL_LIMIT
    over = '😀' * (SOURCE_LABEL_LIMIT + 1)
    compact, selection = build_quick_input('TSLA', {}, [
        event(exact, event_id='exact'),
        event(over, event_id='over'),
    ])
    sent_exact, sent_over = compact['events']
    scope_exact, scope_over = selection['events']

    assert sent_exact['source_label'] == exact
    assert len(sent_exact['source_label']) == SOURCE_LABEL_LIMIT
    assert 'input_scope' not in sent_exact
    assert scope_exact['source_label_available_chars'] == SOURCE_LABEL_LIMIT
    assert scope_exact['source_label_sent_chars'] == SOURCE_LABEL_LIMIT
    assert scope_exact['source_label_truncated'] is False

    assert sent_over['source_label'] == over[:SOURCE_LABEL_LIMIT]
    assert len(sent_over['source_label']) == SOURCE_LABEL_LIMIT
    assert sent_over['input_scope']['source_label_truncated'] is True
    assert scope_over['source_label_available_chars'] == SOURCE_LABEL_LIMIT + 1
    assert scope_over['source_label_sent_chars'] == SOURCE_LABEL_LIMIT
    assert scope_over['source_label_truncated'] is True
    assert scope_over['title_sent_chars'] == len(sent_over['title'])
    assert scope_over['excerpt_sent_chars'] == len(sent_over['excerpt'])

    note = scope_note(selection)
    assert '2 条来源标签' in note
    assert '其中 1 条来源标签因超出长度上限被截断' in note
    assert '不代表已读原帖或全文' in note
    assert exact not in note and over[:8] not in note


def test_scope_note_keeps_legacy_range_when_new_label_fields_are_stripped():
    compact, selection = build_quick_input('TSLA', {}, [event('Reddit')])
    assert '来源标签' in scope_note(selection)

    legacy = copy.deepcopy(selection)
    for row in legacy['events']:
        for key in label_keys(row):
            del row[key]
    note = scope_note(legacy)
    assert note
    assert '来源标签' not in note
    assert 'Reddit' not in note
    assert note.startswith('本次模型输入仅含已存事件的标题、摘要与用户提供材料的摘录预览')


@pytest.mark.parametrize('damage', ['missing_flag', 'wrong_flag', 'zero_available', 'sent_over'])
def test_partially_bad_label_scope_is_not_presented_as_a_read(damage):
    _, selection = build_quick_input('TSLA', {}, [event('Reddit')])
    row = selection['events'][0]
    if damage == 'missing_flag':
        del row['source_label_truncated']
    elif damage == 'wrong_flag':
        row['source_label_truncated'] = True
    elif damage == 'zero_available':
        row['source_label_available_chars'] = 0
        row['source_label_sent_chars'] = 0
    else:
        # 161 码点只发了 160，却声称没有截断。
        row['source_label_available_chars'] = SOURCE_LABEL_LIMIT + 1
        row['source_label_sent_chars'] = SOURCE_LABEL_LIMIT
        row['source_label_truncated'] = False
    assert scope_note(selection) == ''


@pytest.fixture
def ni(tmp_path):
    async def complete(*args, **kwargs):
        raise AssertionError('quick_inputs must not call the model')

    intelligence = NewsIntelligence(SimpleNamespace(store=Store(tmp_path), llm=SimpleNamespace(
        complete=complete, model_for=lambda purpose: 'deepseek-flash')))
    row = intelligence.normalize(
        {'title': 'Tesla synthetic event', 'url': 'https://example.com/a', 'published_at': now()},
        {'id': 'fixture', 'name': 'Reddit', 'scope': 'TSLA'}, False)
    intelligence.store.ingest_news([row])
    return intelligence


async def quick_signature(intelligence, row, source):
    async def events_override(symbol, **kwargs):
        assert symbol == 'TSLA'
        supplied = copy.deepcopy(row)
        supplied['source'] = source
        return [supplied]

    intelligence.events = events_override
    symbol, events, model, signature = await intelligence.quick_inputs('TSLA', [])
    return symbol, events, model, signature


@pytest.mark.asyncio
async def test_real_quick_inputs_signature_changes_only_with_the_supplied_source(ni):
    rows = await ni.events('TSLA', with_labels=False)
    assert len(rows) == 1
    row = rows[0]
    try:
        symbol_a, events_a, model_a, signature_a = await quick_signature(ni, row, 'Reddit')
        _, events_b, _, signature_b = await quick_signature(ni, row, 'Reddit')
        _, events_c, _, signature_c = await quick_signature(ni, row, 'Discord')
    finally:
        await ni.close()

    assert symbol_a == 'TSLA' and model_a == 'deepseek-flash'
    assert signature_a and signature_a == signature_b
    assert signature_c and signature_c != signature_a
    assert events_a == events_b
    assert len(events_a) == 1 and events_a[0] == row
    # 仅 source 不同；标题、ID、时间、证据字段等全部原样。
    assert events_c[0] == {**row, 'source': 'Discord'}


@pytest.mark.asyncio
async def test_quick_inputs_still_rejects_incomplete_evidence_before_signing(ni):
    rows = await ni.events('TSLA', with_labels=False)
    broken = copy.deepcopy(rows[0])
    del broken['url']

    async def events_override(symbol, **kwargs):
        return [broken]

    ni.events = events_override
    try:
        with pytest.raises(ValueError, match='来源或归属记录不完整'):
            await ni.quick_inputs('TSLA', [])
    finally:
        await ni.close()
