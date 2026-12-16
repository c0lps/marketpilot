"""Cache reuse must preserve live matching, metadata and committed evidence."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


@pytest.fixture
def ni(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path), news=SimpleNamespace(terms={})))


def add(ni, title='Intel earnings update', **changes):
    item = ni.normalize({'title': title, 'url': 'https://example.com/intc',
                         'published_at': datetime.now(timezone.utc).isoformat(), **changes},
                        {'id': 'intc-feed', 'name': 'Example', 'scope': 'INTC', 'primary': False}, False)
    ni.store.ingest_news([item])
    return item


def count_reads(ni, monkeypatch):
    calls = []
    original = ni.store.news_intelligence_matching_rows
    def read(matcher):
        calls.append(True)
        return original(matcher)
    monkeypatch.setattr(ni.store, 'news_intelligence_matching_rows', read)
    return calls


@pytest.mark.asyncio
async def test_warm_raw_cache_isolated_from_caller_and_fresh_tracking(ni, monkeypatch):
    item = add(ni)
    calls = count_reads(ni, monkeypatch)
    first = await ni.events('INTC', with_labels=False)
    first[0]['sources'][0]['url'] = 'mutated'
    first[0]['title'] = 'mutated'
    ni.store.put('event-state:INTC:' + item['event_id'], {'starred': True}, 0)
    second = await ni.events('INTC', with_labels=False)
    assert len(calls) == 1
    assert second[0]['title'] == item['title']
    assert second[0]['sources'][0]['url'] == item['url']
    assert second[0]['tracking'] == {'starred': True}
    ni.health['intc-feed'] = {'id': 'intc-feed', 'status': 'unavailable'}
    third = await ni.events('INTC', with_labels=False)
    assert third[0]['source_status'] == 'unavailable'
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_committed_ingest_and_direct_delete_invalidate(ni, monkeypatch):
    item = add(ni, excerpt='Original evidence')
    calls = count_reads(ni, monkeypatch)
    assert (await ni.merged_events('INTC'))[0]['excerpt'] == 'Original evidence'
    item.update(excerpt='Corrected evidence', content_hash='corrected')
    ni.store.ingest_news([item])
    assert (await ni.merged_events('INTC'))[0]['excerpt'] == 'Corrected evidence'
    with ni.store.connect() as db:
        db.execute('DELETE FROM news_intelligence_items WHERE id=?', (item['id'],))
    assert await ni.merged_events('INTC') == []
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_company_alias_changes_and_exclusion_invalidate_context(ni, monkeypatch):
    add(ni, title='Specialsupplies production update')
    calls = count_reads(ni, monkeypatch)
    assert await ni.merged_events('INTC') == []
    ni.service.news.terms['INTC'] = ['Specialsupplies']
    assert (await ni.merged_events('INTC'))[0]['matched_scope'] == 'company'
    ni.config['excluded']['INTC'] = ['Specialsupplies']
    assert await ni.merged_events('INTC') == []
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_rollback_preserves_cached_committed_evidence(ni, monkeypatch):
    item = add(ni)
    calls = count_reads(ni, monkeypatch)
    before = await ni.merged_events('INTC')
    with ni.store.connect() as db:
        db.execute('DELETE FROM news_intelligence_items WHERE id=?', (item['id'],))
        db.rollback()
    assert await ni.merged_events('INTC') == before
    assert len(calls) == 1
