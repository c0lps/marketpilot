"""Defer utility admission without changing association or admitting utilities."""
from types import SimpleNamespace

import pytest

import marketpilot.news_intelligence as module
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


def minimal():
    ni = object.__new__(NewsIntelligence)
    ni.config = {'terms': {'INTC': ['widget']}, 'excluded': {'INTC': ['excluded-word']}}
    ni.service = SimpleNamespace(news=SimpleNamespace(terms={'INTC': ['Specialsupplies']}))
    return ni


@pytest.mark.parametrize('symbol,title,changes,expected,checked', [
    ('INTC', 'Apple quarterly outlook', {}, None, False),
    ('INTC', 'Apple stock quote', {'url': 'https://example.com/quote/AAPL'}, None, False),
    ('INTC', 'Intel excluded-word earnings', {}, None, False),
    ('INTC', 'Intel quarterly earnings', {}, 'company', True),
    ('INTC', 'Intel stock quote', {}, None, True),
    ('INTC', 'Intel quarterly earnings', {'url': 'https://example.com/quote/INTC'}, None, True),
    ('INTC', 'Convert INTC tokenized USD', {}, None, True),
    ('INTC', 'Issuer quarterly release', {'scope': 'INTC', 'source_primary': True}, 'company', True),
    ('INTC', 'User supplied material', {'scope': 'INTC', 'user_material': True}, 'company', True),
    ('INTC', 'widget production outlook', {}, 'theme', True),
    ('INTC', 'Intel widget outlook', {}, 'company', True),
    ('INTC', 'Specialsupplies quarterly outlook', {}, 'company', True),
    ('INTC', 'Fed rate cut decision', {'scope': 'macro'}, 'macro', True),
    ('INTC', 'Fed website redesign', {'scope': 'macro', 'source_primary': True}, None, False),
    ('TSLL', 'Tesla quarterly outlook', {}, 'underlying', True),
    ('TSLL', 'Issuer quarterly release', {'scope': 'TSLA', 'source_primary': True}, 'underlying', True),
    ('TSLL', 'A personal view', {'scope': 'TSLL', 'evidence_kind': 'social_post_excerpt'}, 'company', True),
    ('TSLL', 'A personal view', {'scope': 'TSLA', 'evidence_kind': 'social_post_excerpt'}, 'underlying', True),
    ('INTC', 'Intel widget Fed rate cut', {'scope': 'TSLA', 'evidence_kind': 'social_post_excerpt'}, None, False),
    ('INTC', 'Intel stock quote', {'scope': 'INTC', 'evidence_kind': 'social_post_excerpt'}, None, True),
])
def test_classification_and_unchanged_admission(symbol, title, changes, expected, checked, monkeypatch):
    ni = minimal()
    item = {'title': title, 'url': 'https://example.com/article', 'scope': 'OTHER', **changes}
    calls = []
    original = module.rejection_reason
    def spy(row):
        calls.append(row)
        return original(row)
    monkeypatch.setattr(module, 'rejection_reason', spy)
    assert ni.matches(item, symbol) == expected
    assert len(calls) == int(checked)


def test_associated_admission_errors_still_propagate(monkeypatch):
    def fail(row):
        raise ValueError('admission failed')
    monkeypatch.setattr(module, 'rejection_reason', fail)
    ni = minimal()
    with pytest.raises(ValueError, match='admission failed'):
        ni.matches({'title': 'Intel earnings', 'url': 'https://example.com/a', 'scope': 'INTC'}, 'INTC')
    assert ni.matches({'title': 'Apple earnings', 'scope': 'AAPL'}, 'INTC') is None


@pytest.mark.asyncio
async def test_legacy_stored_utility_is_excluded_from_complete_cached_merge(tmp_path):
    ni = NewsIntelligence(SimpleNamespace(store=Store(tmp_path), news=SimpleNamespace(terms={})))
    source = {'id': 'example', 'name': 'Example', 'scope': 'INTC', 'primary': False}
    item = ni.normalize({'title': 'Intel quarterly earnings', 'url': 'https://example.com/release'}, source, False)
    # Deliberately simulate a pre-existing utility row; normal ingest admission
    # already rejects these before normalization, and must keep doing so.
    utility = dict(item, id='legacy-utility', event_id='legacy-utility',
                   title='Intel stock quote', url='https://example.com/quote/INTC')
    ni.store.ingest_news([item, utility])
    first = await ni.merged_events('INTC')
    second = await ni.merged_events('INTC')
    assert first == second
    assert [row['event_id'] for row in first] == [item['event_id']]
    assert first[0]['sources'][0]['url'] == item['url']
