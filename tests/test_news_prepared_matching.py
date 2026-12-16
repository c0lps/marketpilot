"""Literal matching parity and per-build preparation; no provider or timing assertions."""
import copy
from types import SimpleNamespace

import pytest

from marketpilot.adapters import news
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.news_view_cache import VersionedNewsCache


@pytest.mark.parametrize('symbol,extra,title,expected', [
    ('NVDA', [], 'NVIDIA quarterly outlook', True),
    ('NVDA', [], 'XNVIDIA quarterly outlook', False),
    ('NVDA', [], 'NVIDIA1 quarterly outlook', False),
    ('NVDA', [], '_NVDA_ quarterly outlook', True),
    ('INTC', [], 'İNTC earnings', True),
    ('AAPL', [], 'pineapple orchard', False),
    ('AAPL', [], 'APPLE announces outlook', True),
    ('UNKNOWN', ['C++'], 'C++ outlook', True),
    ('UNKNOWN', ['C++'], 'C++17 outlook', False),
    ('UNKNOWN', ['A(B)'], 'A(B) quarterly outlook', True),
    ('UNKNOWN', ['a.b'], 'axb quarterly outlook', False),
    ('UNKNOWN', ['a.b'], 'a.b quarterly outlook', True),
    ('', ['苹果公司'], '苹果公司发布财报', True),
    ('', ['x', None, False, {}, []], 'x outlook', False),
    ('', [], 'anything', False),
    ('', ['Tesla', 'widget'], 'widget outlook', True),
])
def test_prepared_literal_matching_parity(symbol, extra, title, expected):
    factory = getattr(news, 'prepare_relevant', None)
    assert callable(factory), 'per-build predicate factory is missing'
    assert bool(news.relevant(title, symbol, extra)) is expected
    assert bool(factory(symbol, extra)(title)) is expected


def test_prepared_predicate_snapshots_aliases_and_terms(monkeypatch):
    factory = getattr(news, 'prepare_relevant', None)
    assert callable(factory)
    aliases = ['VendorName']
    monkeypatch.setitem(news.ALIASES, 'SYNTH', aliases)
    terms = ['StableName']
    prepared = factory('SYNTH', terms)
    aliases[:] = ['ChangedVendor']
    terms[:] = ['ChangedTerm']
    assert prepared('VendorName and StableName outlook')
    assert not prepared('ChangedVendor and ChangedTerm outlook')
    with pytest.raises(TypeError):
        prepared(123)


class Rows:
    def __init__(self):
        self.generation = 0
        self.scans = 0

    def news_generation(self):
        return self.generation

    def news_intelligence_matching_rows(self, matcher):
        self.scans += 1
        rows = [
            {'title': 'VendorName outlook', 'scope': 'OTHER', 'url': 'https://example.com/one'},
            {'title': 'widget outlook', 'scope': 'OTHER', 'url': 'https://example.com/two'},
            {'title': 'Company note', 'scope': 'TSLA', 'evidence_kind': 'social_post_excerpt', 'url': 'https://example.com/three'},
        ]
        return [(row, value) for row in rows if (value := matcher(row))]


@pytest.mark.asyncio
async def test_snapshot_built_once_and_rebuilt_for_rule_changes(monkeypatch):
    prepare = getattr(NewsIntelligence, '_prepare_association_context', None)
    assert callable(prepare), 'per-build association context is missing'
    ni = object.__new__(NewsIntelligence)
    ni.config = {'terms': {'NVDA': ['widget']}, 'excluded': {'NVDA': []}}
    ni.service = SimpleNamespace(news=SimpleNamespace(terms={'NVDA': ['VendorName']}))
    ni.store = Rows()
    ni.merged_cache = VersionedNewsCache()
    # Focus on classifications; the existing real-Store suites cover merge provenance/order.
    monkeypatch.setattr(ni, '_merge_selected_events', lambda symbol, selected: selected)
    prepared = []

    def spy(owner, symbol):
        prepared.append(symbol)
        return prepare(owner, symbol)

    monkeypatch.setattr(NewsIntelligence, '_prepare_association_context', spy)
    first = await ni.merged_events('NVDA')
    assert [kind for _, kind in first] == ['company', 'theme']
    assert prepared == ['NVDA']
    assert await ni.merged_events('NVDA') == first
    assert ni.store.scans == 1 and prepared == ['NVDA']
    ni.config['excluded']['NVDA'] = ['widget']
    assert [kind for _, kind in await ni.merged_events('NVDA')] == ['company']
    ni.service.news.terms['NVDA'] = ['DifferentVendor']
    assert await ni.merged_events('NVDA') == []
    ni.config['terms']['NVDA'] = ['new-topic']
    ni.store.generation += 1
    assert await ni.merged_events('NVDA') == []
    assert ni.store.scans == 4 and len(prepared) == 4
    assert not hasattr(ni, '_association_context'), 'prepared context must belong to a build copy'


def test_direct_matching_observes_current_config():
    ni = object.__new__(NewsIntelligence)
    ni.config = {'terms': {'TSLL': ['widget']}, 'excluded': {}}
    ni.service = SimpleNamespace(news=SimpleNamespace(terms={}))
    row = {'title': 'widget quarterly outlook', 'scope': 'OTHER', 'url': 'https://example.com/a'}
    assert ni.matches(row, 'TSLL') == 'theme'
    before = copy.deepcopy(row)
    ni.config['terms']['TSLL'] = ['other-topic']
    assert ni.matches(row, 'TSLL') is None
    assert row == before
