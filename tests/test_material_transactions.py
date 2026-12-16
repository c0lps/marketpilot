"""Material event/document atomicity, durable versions and independent writers.

Only temporary SQLite stores and synthetic public excerpts. No provider/models.
"""
import asyncio
import copy
import hashlib
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store

URL='https://x.com/i/status/12345'
TITLE='Synthetic public post excerpt'
A='A_UNIQUE public original excerpt. '+('Original complete public body. '*55)
B='B_UNIQUE public updated excerpt. '+('Updated complete public body. '*55)


@pytest.fixture
def ni(tmp_path):
    async def forbidden(*args,**kwargs):
        raise AssertionError('no provider or model calls')
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path),http=SimpleNamespace(get=forbidden),
                                           llm=SimpleNamespace(complete=forbidden)))


def fail_document_writes(store):
    with store.connect() as db:
        db.execute("CREATE TRIGGER fail_material_doc BEFORE INSERT ON cache "
                   "WHEN NEW.key LIKE 'news-document:%' "
                   "BEGIN SELECT RAISE(ABORT,'synthetic document failure'); END")


async def test_new_material_document_failure_leaves_no_orphan_event_or_revision(ni):
    fail_document_writes(ni.store)
    with pytest.raises(sqlite3.IntegrityError):
        await ni.add_material('TSLA',TITLE,URL,A)
    assert ni.store.news_intelligence_rows()==[]
    with ni.store.connect() as db:
        assert db.execute('SELECT count(*) FROM news_revisions').fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM cache WHERE key LIKE 'news-document:%'").fetchone()[0]==0


async def test_edit_failure_rolls_back_event_document_and_revision_together(ni):
    await ni.add_material('TSLA',TITLE,URL,A)
    event=(await ni.events('TSLA'))[0]
    before=copy.deepcopy(ni.store.news_intelligence_rows())
    document=copy.deepcopy(ni.store.get('news-document:'+event['id']))
    fail_document_writes(ni.store)
    with pytest.raises(sqlite3.IntegrityError):
        await ni.add_material('TSLA',TITLE,URL,B)
    assert ni.store.news_intelligence_rows()==before
    assert ni.store.get('news-document:'+event['id'])==document
    assert ni.store.news_revisions(event['id'])==[]


async def test_complete_old_body_is_retained_and_can_read_the_pinned_old_event(ni):
    await ni.add_material('TSLA',TITLE,URL,A)
    old=(await ni.events('TSLA'))[0]
    old_doc=(await ni.documents([old]))[0]
    await ni.add_material('TSLA',TITLE,URL,B)
    current=(await ni.events('TSLA'))[0]
    assert current['id']==old['id'] and current['content_hash']!=old['content_hash']
    versions=ni.store.news_revisions(old['id'])
    assert len(versions)==1
    historical=versions[0]['evidence']['material_document']
    assert historical['text']==A and len(A)>500
    pinned=(await ni.documents([old]))[0]
    assert pinned['text']==A and pinned['retrieved_at']==old_doc['retrieved_at']
    assert (await ni.documents([current]))[0]['text']==B


async def test_title_only_edit_retains_context_and_idempotent_resave_does_not_add_revision(ni):
    await ni.add_material('TSLA',TITLE,URL,A)
    old=(await ni.events('TSLA'))[0]
    await ni.add_material('TSLA',TITLE+' corrected context',URL,A)
    current=(await ni.events('TSLA'))[0]
    versions=ni.store.news_revisions(old['id'])
    assert len(versions)==1 and versions[0]['evidence']['title']==TITLE
    assert versions[0]['evidence']['material_document']['text']==A
    assert (await ni.documents([old]))[0]['title']==TITLE
    assert current['first_seen_at']==old['first_seen_at'] and current['backfill'] is True
    await ni.add_material('TSLA',TITLE+' corrected context','https://twitter.com/example/status/12345?s=20',A)
    assert len(ni.store.news_revisions(old['id']))==1


async def test_two_store_writers_serialize_complete_pairs_without_mixed_body(ni):
    other=NewsIntelligence(SimpleNamespace(store=Store(ni.store.directory)))
    entered=threading.Event()
    release=threading.Event()
    original=ni.store.connect

    def connect():
        db=original()
        def trace(statement):
            sql=statement.lstrip().upper()
            if sql.startswith('INSERT') and 'INTO CACHE' in sql and 'news-document:' in statement and 'A_UNIQUE' in statement:
                entered.set()
                release.wait(3)
        db.set_trace_callback(trace)
        return db

    ni.store.connect=connect
    one=asyncio.create_task(ni.add_material('TSLA',TITLE,URL,A))
    two=None
    try:
        assert await asyncio.to_thread(entered.wait,3),'first writer did not reach document insertion'
        two=asyncio.create_task(other.add_material('TSLA',TITLE,URL,B))
        await asyncio.sleep(.1)
        # A second Store instance cannot bypass the first transaction's DB lock.
        blocked=not two.done()
    finally:
        release.set()
        tasks=[t for t in (one,two) if t is not None]
        receipts=await asyncio.wait_for(asyncio.gather(*tasks),3)
    assert blocked and all(r['status']=='saved' for r in receipts)
    current=(await ni.events('TSLA'))[0]
    doc=(await ni.documents([current]))[0]
    assert doc['text']==B and current['content_hash']==hashlib.sha256(B.encode()).hexdigest()
    revision=ni.store.news_revisions(current['id'])[0]['evidence']
    assert revision['material_document']['text']==A


async def test_old_revision_without_full_document_does_not_invent_or_fetch_it(ni):
    await ni.add_material('TSLA',TITLE,URL,A)
    old=(await ni.events('TSLA'))[0]
    await ni.add_material('TSLA',TITLE,URL,B)
    with ni.store.connect() as db:
        import json
        rows=db.execute('SELECT rowid,payload FROM news_revisions').fetchall()
        for rowid,raw in rows:
            payload=json.loads(raw);payload.pop('material_document',None)
            db.execute('UPDATE news_revisions SET payload=? WHERE rowid=?',(json.dumps(payload),rowid))
    unavailable=(await ni.documents([old]))[0]
    assert unavailable['status']=='unavailable'


async def test_full_document_revision_survives_existing_archive_restore(ni):
    await ni.add_material('TSLA',TITLE,URL,A)
    old=(await ni.events('TSLA'))[0]
    await ni.add_material('TSLA',TITLE,URL,B)
    count=ni.store.archive_news_revisions(keep=0,days=3650)
    assert count==1 and ni.store.news_revisions(old['id'])==[]
    archives=list((ni.store.directory/'archives').glob('news-revisions-*.jsonl.gz'))
    assert len(archives)==1
    assert ni.store.restore_news_revisions(archives[0])==1
    revision=ni.store.news_revisions(old['id'])[0]['evidence']
    assert revision['material_document']['text']==A
    assert (await ni.documents([old]))[0]['text']==A


async def test_corrupted_historical_material_document_is_never_served(ni):
    await ni.add_material('TSLA',TITLE,URL,A)
    old=(await ni.events('TSLA'))[0]
    await ni.add_material('TSLA',TITLE,URL,B)
    with ni.store.connect() as db:
        import json
        rowid,raw=db.execute('SELECT rowid,payload FROM news_revisions').fetchone()
        payload=json.loads(raw)
        payload['material_document']['text']+=A
        db.execute('UPDATE news_revisions SET payload=? WHERE rowid=?',(json.dumps(payload),rowid))
    unavailable=(await ni.documents([old]))[0]
    assert unavailable['status']=='unavailable' and unavailable['reason']=='ValueError'


async def test_legacy_pinned_title_and_tracking_url_survive_a_new_edit(ni):
    await ni.add_material('TSLA',TITLE,'https://ir.tesla.com/press',A)
    old=(await ni.events('TSLA'))[0]
    key='news-document:'+old['id']
    legacy={k:v for k,v in ni.store.get(key)[0].items() if k not in ('origin','input_content_hash','text_sha256')}
    legacy.update(url='https://ir.tesla.com/press?utm_source=legacy',title='  '+TITLE.replace(' ','   ')+'  ',retrieved_at='2026-01-01T00:00:00+00:00')
    ni.store.put(key,legacy,0)
    assert (await ni.documents([old]))[0]['text']==A
    await ni.add_material('TSLA',TITLE,'https://ir.tesla.com/press',B)
    revision=ni.store.news_revisions(old['id'])[0]['evidence']
    assert revision['material_document']==legacy
    pinned=(await ni.documents([old]))[0]
    assert pinned['text']==A and pinned['retrieved_at']==legacy['retrieved_at']
