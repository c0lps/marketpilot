"""Bounded public document reads: single-flight, deadlines, CAS publication.

Temporary stores plus injected/mock transports only. No live probes, models or
inference calls. Invalid PDF input must fail safely after PDF support was added.
"""
import asyncio
import hashlib
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest

from marketpilot import news_intelligence as ni_module
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.public_documents import MAX_BYTES, DocumentError, extract_public_html
from marketpilot.storage import Store

URL = 'https://ir.tesla.com/press-release/synthetic'
TEXT = 'Tesla revenue and deliveries are reported here. ' * 8
MATERIAL = 'User supplied public excerpt, not source HTML. ' * 25
HTML = '<html><main><p>' + TEXT + '</p></main></html>'


@pytest.fixture
def ni(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))


def event_for(ni, url=URL, excerpt='public guidance', title='Tesla synthetic official update'):
    return ni.normalize({'title': title, 'url': url, 'excerpt': excerpt},
                        {'id': 'issuer', 'name': 'Synthetic issuer', 'scope': 'TSLA', 'primary': True}, False)


def html_response(url, body=HTML, status=200, content_type='text/html', headers=None):
    return httpx.Response(status,
                          content=body.encode() if isinstance(body, str) else body,
                          headers={'content-type': content_type, **(headers or {})},
                          request=httpx.Request('GET', url))


def fetched(event, text=TEXT, origin='fetched_html'):
    return {'event_id': event['event_id'], 'url': event['url'], 'title': event['title'],
            'retrieved_at': '2026-10-21T00:00:00+00:00', 'text': text, 'origin': origin,
            'input_content_hash': event['content_hash'],
            'text_sha256': hashlib.sha256(text.encode()).hexdigest(),
            'scope': '原始HTML提取片段，可能不含全部表格；抓取时点不等于历史发布时点'}


def stream_http(handler):
    return SimpleNamespace(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                           semaphore=asyncio.Semaphore(6), cooldowns={})


async def close(http):
    await http.client.aclose()


# ---------------------------------------------------------------- single flight
@pytest.mark.asyncio
async def test_ten_concurrent_reads_share_one_fetch(ni):
    event = event_for(ni)
    calls = 0

    async def get(url, **kwargs):
        nonlocal calls
        calls += 1
        await asyncio.sleep(.03)
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    docs = await asyncio.gather(*(ni.documents([event]) for _ in range(10)))
    assert calls == 1
    assert all(not d[0].get('status') and d[0]['text'].strip() == TEXT.strip() for d in docs)
    assert all(d[0]['event_id'] == event['event_id'] for d in docs)


@pytest.mark.asyncio
async def test_missing_input_fingerprint_never_starts_a_fetch(ni):
    event = event_for(ni)
    event.pop('content_hash')
    calls = []

    async def forbidden(*args, **kwargs):
        calls.append(1)
        raise AssertionError('no fingerprint means no network read')

    ni.service.http = SimpleNamespace(get=forbidden)
    doc = (await ni.documents([event]))[0]
    assert calls == [] and doc['status'] == 'unavailable' and doc['reason'] == 'ValueError'


@pytest.mark.asyncio
async def test_failed_source_burst_reuses_short_failure_memo(ni):
    event = event_for(ni)
    calls = 0

    async def get(url, **kwargs):
        nonlocal calls
        calls += 1
        raise httpx.ConnectError('synthetic offline source')

    ni.service.http = SimpleNamespace(get=get)
    docs = await asyncio.gather(*(ni.documents([event]) for _ in range(10)))
    assert calls == 1
    assert all(d[0]['status'] == 'unavailable' and 'text' not in d[0] for d in docs)
    assert {d[0]['code'] for d in docs} == {'connection_failed'}
    assert {d[0]['reason'] for d in docs} == {'ConnectError'}
    # A valid cache recheck wins over the memo once a body is present.
    valid = fetched(event)
    ni.store.put('news-document:' + event['id'], valid, time.time())
    assert (await ni.documents([event]))[0]['text'] == TEXT


@pytest.mark.asyncio
async def test_new_input_hash_does_not_reuse_failure_memo(ni):
    event = event_for(ni)
    calls = 0

    async def get(url, **kwargs):
        nonlocal calls
        calls += 1
        raise httpx.ConnectError('synthetic offline source')

    ni.service.http = SimpleNamespace(get=get)
    assert (await ni.documents([event]))[0]['status'] == 'unavailable'
    assert (await ni.documents([event]))[0]['status'] == 'unavailable'
    assert calls == 1
    revised = event_for(ni, excerpt='revised guidance')
    assert revised['id'] == event['id'] and revised['content_hash'] != event['content_hash']
    assert (await ni.documents([revised]))[0]['status'] == 'unavailable'
    assert calls == 2


@pytest.mark.asyncio
async def test_expired_failure_memo_allows_one_new_attempt(ni, monkeypatch):
    monkeypatch.setattr(ni_module, 'DOCUMENT_FAILURE_TTL', .05)
    event = event_for(ni)
    calls = 0

    async def get(url, **kwargs):
        nonlocal calls
        calls += 1
        raise httpx.ConnectError('synthetic offline source')

    ni.service.http = SimpleNamespace(get=get)
    assert (await ni.documents([event]))[0]['status'] == 'unavailable'
    await asyncio.sleep(.07)
    assert (await ni.documents([event]))[0]['status'] == 'unavailable'
    assert calls == 2


# ---------------------------------------------------------------- deadlines
@pytest.mark.asyncio
async def test_document_deadline_covers_shared_slot_queue(ni, monkeypatch):
    monkeypatch.setattr(ni_module, 'DOCUMENT_TIMEOUT', .15)
    for _ in range(2):
        await ni.fetch_slots.acquire()
    calls = 0

    async def get(url, **kwargs):
        nonlocal calls
        calls += 1
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    try:
        doc = (await ni.documents([event_for(ni)]))[0]
    finally:
        for _ in range(2):
            ni.fetch_slots.release()
    assert doc['status'] == 'unavailable' and doc['code'] == 'timeout'
    assert doc['reason'] == 'TimeoutError' and 'text' not in doc
    assert calls == 0 and len(ni.document_locks) == 0


@pytest.mark.asyncio
async def test_timeout_keeps_sibling_success_and_input_order(ni, monkeypatch):
    monkeypatch.setattr(ni_module, 'DOCUMENT_TIMEOUT', .15)
    slow = event_for(ni, url='https://ir.tesla.com/slow-release')
    fast = event_for(ni, url='https://ir.tesla.com/fast-release')
    hang = asyncio.Event()

    async def get(url, **kwargs):
        if url.endswith('/slow-release'):
            await hang.wait()
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    try:
        docs = await asyncio.wait_for(ni.documents([slow, fast]), 2)
    finally:
        hang.set()
    assert [d.get('status') for d in docs] == ['unavailable', None]
    assert docs[0]['code'] == 'timeout' and 'text' not in docs[0]
    assert docs[1]['text'].strip() == TEXT.strip()
    assert ni.store.get('news-document:' + slow['id']) is None


# ---------------------------------------------------------------- transport
@pytest.mark.asyncio
async def test_stream_transport_reads_and_publishes_bounded_html(ni):
    http = stream_http(lambda request: httpx.Response(200, content=HTML.encode(),
                                                      headers={'content-type': 'text/html'}))
    ni.service.http = http
    try:
        doc = (await ni.documents([event_for(ni)]))[0]
    finally:
        await close(http)
    assert doc['origin'] == 'fetched_html' and doc['text'].strip() == TEXT.strip()
    assert doc['text_sha256'] == hashlib.sha256(doc['text'].encode()).hexdigest()


@pytest.mark.asyncio
async def test_redirect_is_rejected_without_following(ni):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(302, headers={'location': 'https://ir.tesla.com/elsewhere',
                                            'content-type': 'text/html'})

    http = stream_http(handler)
    ni.service.http = http
    try:
        doc = (await ni.documents([event_for(ni)]))[0]
    finally:
        await close(http)
    assert len(seen) == 1 and doc['status'] == 'unavailable'
    assert doc['code'] == doc['document_code'] == 'redirect' and 'text' not in doc


@pytest.mark.asyncio
async def test_invalid_pdf_is_unavailable_without_cache(ni):
    http = stream_http(lambda request: httpx.Response(200, content=b'%PDF-1.4 synthetic',
                                                      headers={'content-type': 'application/pdf'}))
    ni.service.http = http
    try:
        doc = (await ni.documents([event_for(ni)]))[0]
    finally:
        await close(http)
    assert doc['status'] == 'unavailable' and doc['document_code'] == 'pdf_invalid'
    assert 'text' not in doc and ni.store.get('news-document:' + event_for(ni)['id']) is None


@pytest.mark.asyncio
async def test_stream_cap_rejects_oversize_bodies(ni):
    oversized = b'<html><main><p>' + b'x' * (MAX_BYTES + 1024) + b'</p></main></html>'
    http = stream_http(lambda request: httpx.Response(200, content=oversized,
                                                      headers={'content-type': 'text/html'}))
    ni.service.http = http
    try:
        doc = (await ni.documents([event_for(ni)]))[0]
    finally:
        await close(http)
    assert doc['status'] == 'unavailable' and doc['document_code'] == 'oversize'


@pytest.mark.asyncio
async def test_declared_content_length_over_cap_is_rejected_before_reading(ni):
    http = stream_http(lambda request: httpx.Response(
        200, content=HTML.encode(),
        headers={'content-type': 'text/html', 'content-length': str(MAX_BYTES + 1)}))
    ni.service.http = http
    try:
        doc = (await ni.documents([event_for(ni)]))[0]
    finally:
        await close(http)
    assert doc['document_code'] == 'oversize'


@pytest.mark.asyncio
async def test_rate_limit_sets_shared_host_cooldown(ni):
    calls = {'n': 0}

    def handler(request):
        calls['n'] += 1
        return httpx.Response(429, headers={'retry-after': '7', 'content-type': 'text/html'})

    http = stream_http(handler)
    ni.service.http = http
    host = urlsplit(URL).hostname
    other = event_for(ni, url=URL + '?page=2')
    try:
        first = (await ni.documents([event_for(ni)]))[0]
        assert first['code'] == 'rate_limited'
        assert http.cooldowns[host] > time.monotonic() + 5
        second = (await ni.documents([other]))[0]
    finally:
        await close(http)
    assert calls['n'] == 1
    assert second['status'] == 'unavailable' and second['code'] == 'source_backoff'


# ---------------------------------------------------------------- extraction
def test_extraction_is_truncated_hashing_normal_text():
    html = '<html><main>' + ''.join(f'<p>row {i} ' + ('value ' * 20) + '</p>' for i in range(500)) + '</main></html>'
    text, digest = extract_public_html(html.encode(), 'utf-8')
    assert len(text) == 16000 and digest == hashlib.sha256(text.encode()).hexdigest()
    assert text.startswith('row 0 value')
    with pytest.raises(DocumentError) as short:
        extract_public_html(b'<html><main><p>tiny</p></main></html>')
    assert short.value.code == 'empty_extraction'
    raw = ('<html><main><p>' + 'caf\u00e9 ' * 40 + '</p></main></html>').encode()
    text, _ = extract_public_html(raw, 'no-such-codec')
    assert 'caf' in text


@pytest.mark.asyncio
async def test_extraction_runs_off_the_event_loop(ni, monkeypatch):
    event = event_for(ni)
    seen = {}

    def slow_extract(raw, encoding=None):
        seen['thread'] = threading.get_ident()
        time.sleep(.05)
        return TEXT, hashlib.sha256(TEXT.encode()).hexdigest()

    monkeypatch.setattr(ni_module, 'extract_public_html', slow_extract)

    async def get(url, **kwargs):
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    beats = 0
    stop = asyncio.Event()

    async def heartbeat():
        nonlocal beats
        while not stop.is_set():
            beats += 1
            await asyncio.sleep(.005)

    beat = asyncio.create_task(heartbeat())
    try:
        doc = (await ni.documents([event]))[0]
    finally:
        stop.set()
        await asyncio.gather(beat, return_exceptions=True)
    assert seen['thread'] != threading.get_ident()
    assert beats > 3 and doc['text'] == TEXT


@pytest.mark.asyncio
async def test_cancelled_caller_keeps_parse_slot_until_worker_finishes(ni, monkeypatch):
    event = event_for(ni)
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def blocking_extract(raw, encoding=None):
        started.set()
        try:
            release.wait(5)
        finally:
            finished.set()
        return TEXT, hashlib.sha256(TEXT.encode()).hexdigest()

    monkeypatch.setattr(ni_module, 'extract_public_html', blocking_extract)

    async def get(url, **kwargs):
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    task = asyncio.create_task(ni.documents([event]))
    try:
        for _ in range(200):
            if started.is_set():
                break
            await asyncio.sleep(.01)
        assert started.is_set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(ni.document_locks) == 0
        # Take the only free slot; a third acquisition must still get nothing
        # while the orphaned parser keeps its slot.
        assert await asyncio.wait_for(ni.fetch_slots.acquire(), .5) is True
        acquired = False
        try:
            acquired = await asyncio.wait_for(ni.fetch_slots.acquire(), .05)
        except asyncio.TimeoutError:
            pass
        finally:
            ni.fetch_slots.release()
        if acquired:
            ni.fetch_slots.release()
        assert acquired is False, 'a running parser must keep its CPU slot'
        assert not finished.is_set()
        release.set()
        for _ in range(200):
            if finished.is_set():
                break
            await asyncio.sleep(.01)
        assert finished.is_set()
        for _ in range(100):
            if await _slot_available(ni.fetch_slots):
                break
            await asyncio.sleep(.01)
        assert await asyncio.wait_for(ni.fetch_slots.acquire(), .5) is True
        ni.fetch_slots.release()
        assert ni.store.get('news-document:' + event['id']) is None
    finally:
        release.set()


async def _slot_available(slots):
    try:
        acquired = await asyncio.wait_for(slots.acquire(), .02)
    except asyncio.TimeoutError:
        return False
    if acquired:
        slots.release()
    return True


# ---------------------------------------------------------------- publication CAS
@pytest.mark.asyncio
async def test_late_old_fetch_cannot_overwrite_user_excerpt(ni):
    event = event_for(ni)
    ni.store.ingest_news([event])
    started, release = asyncio.Event(), asyncio.Event()

    async def get(url, **kwargs):
        started.set()
        await release.wait()
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    older = asyncio.create_task(ni.documents([event]))
    try:
        await asyncio.wait_for(started.wait(), 1)
        saved = await ni.add_material('TSLA', 'User supplied public excerpt', URL, MATERIAL)
        user = (await ni.events('TSLA'))[0]
        release.set()
        stale = (await older)[0]
    finally:
        release.set()
        if not older.done():
            older.cancel()
            await asyncio.gather(older, return_exceptions=True)
    assert saved['status'] == 'saved'
    assert stale['origin'] == 'fetched_html' and stale['text'].strip() == TEXT.strip()
    cached = ni.store.get('news-document:' + user['id'])[0]
    assert cached['origin'] == 'user_excerpt' and cached['text'] == MATERIAL
    doc = (await ni.documents([user]))[0]
    assert doc.get('status') != 'unavailable' and doc['text'] == MATERIAL


def test_publish_news_document_requires_unchanged_snapshot(ni):
    event = event_for(ni)
    key = 'news-document:' + event['id']
    document = fetched(event)
    assert ni.store.publish_news_document(event, document, None, time.time()) is True
    current = ni.store.get(key)
    assert current[0] == document
    newer = dict(document, text=TEXT + ' newer body', retrieved_at='2026-10-21T01:00:00+00:00')
    newer['text_sha256'] = hashlib.sha256(newer['text'].encode()).hexdigest()
    assert ni.store.publish_news_document(event, newer, None, time.time()) is False
    assert ni.store.get(key) == current


def test_publish_news_document_refuses_pinned_and_legacy_bodies(ni):
    event = event_for(ni)
    key = 'news-document:' + event['id']
    document = fetched(event)
    legacy = {'event_id': event['event_id'], 'url': event['url'], 'title': event['title'],
              'text': 'legacy manual body', 'retrieved_at': '2026-10-21T00:00:00+00:00'}
    ni.store.put(key, legacy, time.time())
    assert ni.store.publish_news_document(event, document, ni.store.get(key), time.time()) is False
    assert ni.store.get(key)[0] == legacy
    pinned = dict(legacy, origin='user_excerpt')
    ni.store.put(key, pinned, time.time())
    assert ni.store.publish_news_document(event, document, ni.store.get(key), time.time()) is False
    assert ni.store.get(key)[0] == pinned
    # Malformed non-document junk is repairable only while the snapshot is unchanged.
    ni.store.put(key, ['junk'], time.time())
    assert ni.store.publish_news_document(event, document, ni.store.get(key), time.time()) is True
    assert ni.store.get(key)[0] == document


def test_publish_news_document_refuses_changed_news_context(ni):
    event = event_for(ni)
    document = fetched(event)
    ni.store.ingest_news([dict(event, user_material=True)])
    assert ni.store.publish_news_document(event, document, None, time.time()) is False
    ni.store.ingest_news([dict(event, title='Changed context')])
    assert ni.store.publish_news_document(event, document, None, time.time()) is False
    assert ni.store.get('news-document:' + event['id']) is None


@pytest.mark.asyncio
async def test_document_write_failure_is_reported_unavailable(ni):
    event = event_for(ni)
    with ni.store.connect() as db:
        db.execute("CREATE TRIGGER block_document BEFORE INSERT ON cache "
                   "WHEN NEW.key LIKE 'news-document:%' "
                   "BEGIN SELECT RAISE(ABORT,'synthetic document failure'); END")

    async def get(url, **kwargs):
        return html_response(url)

    ni.service.http = SimpleNamespace(get=get)
    doc = (await ni.documents([event]))[0]
    assert doc['status'] == 'unavailable' and 'text' not in doc
    assert doc['reason'] == 'IntegrityError'
    assert ni.store.get('news-document:' + event['id']) is None


@pytest.mark.asyncio
async def test_pinned_material_read_never_fetches_after_cache_age(ni):
    await ni.add_material('TSLA', 'User financial table', URL, MATERIAL)
    event = (await ni.events('TSLA'))[0]
    key = 'news-document:' + event['id']
    ni.store.put(key, ni.store.get(key)[0], 0)
    calls = []

    async def forbidden(*args, **kwargs):
        calls.append(1)
        raise AssertionError('pinned excerpt must never fetch a webpage')

    ni.service.http = SimpleNamespace(get=forbidden)
    doc = (await ni.documents([event]))[0]
    assert doc['text'] == MATERIAL and doc['origin'] == 'user_excerpt'
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('mime',['application/text/html','text/html-not-really'])
async def test_non_html_media_type_is_not_accepted_by_substring(ni,mime):
    async def get(url,**kwargs):return html_response(url,content_type=mime)
    ni.service.http=SimpleNamespace(get=get)
    doc=(await ni.documents([event_for(ni)]))[0]
    assert doc['status']=='unavailable' and doc['document_code']=='unsupported_mime'
    assert 'text' not in doc


@pytest.mark.asyncio
async def test_get_only_transport_obeys_existing_host_backoff(ni):
    calls=[]
    async def get(url,**kwargs):calls.append(url);return html_response(url)
    ni.service.http=SimpleNamespace(get=get,cooldowns={'ir.tesla.com':time.monotonic()+60})
    doc=(await ni.documents([event_for(ni)]))[0]
    assert doc['status']=='unavailable' and doc['code']=='source_backoff'
    assert calls==[]


@pytest.mark.asyncio
async def test_deadline_covers_document_key_queue(ni,monkeypatch):
    monkeypatch.setattr(ni_module,'DOCUMENT_TIMEOUT',.08)
    event=event_for(ni)
    async def forbidden(*args,**kwargs):raise AssertionError('queued reader must not fetch')
    ni.service.http=SimpleNamespace(get=forbidden)
    async with ni.document_locks.hold(event['id']):
        doc=(await asyncio.wait_for(ni.documents([event]),.3))[0]
    assert doc['status']=='unavailable' and doc['code']=='timeout'
    assert len(ni.document_locks)==0 and not ni.document_parse_futures


@pytest.mark.asyncio
async def test_deadline_covers_shared_http_slot_queue(ni,monkeypatch):
    from marketpilot.adapters.http import Http
    monkeypatch.setattr(ni_module,'DOCUMENT_TIMEOUT',.08)
    transport=Http();await transport.client.aclose();calls=[]
    async def handler(request):calls.append(request);return html_response(str(request.url))
    transport.client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ni.service.http=transport
    for _ in range(6):await transport.semaphore.acquire()
    try:doc=(await asyncio.wait_for(ni.documents([event_for(ni)]),.3))[0]
    finally:
        for _ in range(6):transport.semaphore.release()
        await transport.close()
    assert doc['status']=='unavailable' and doc['code']=='timeout' and calls==[]
    assert ni.fetch_slots._value==2 and len(ni.document_locks)==0


def test_accessible_main_and_article_id_extract_once_without_navigation_text():
    raw=('<html><header><p>NAVIGATION_NOT_EVIDENCE</p></header>'
         '<div role="main"><div id="article"><h1>Public release</h1><p>'+TEXT+
         '</p></div></div><footer><p>FOOTER_NOT_EVIDENCE</p></footer></html>').encode()
    text,digest=extract_public_html(raw,'utf-8')
    assert text=='Public release\n'+TEXT.strip()
    assert 'NOT_EVIDENCE' not in text
    assert digest==hashlib.sha256(text.encode()).hexdigest()


def test_legacy_article_container_without_main_element_is_supported():
    text,_=extract_public_html(('<div id="article"><p>'+TEXT+'</p></div>').encode(),'utf-8')
    assert text==TEXT.strip()


@pytest.mark.asyncio
async def test_saved_manual_body_does_not_wait_for_old_network_reader(ni):
    started=asyncio.Event();release=asyncio.Event()
    async def get(url,**kwargs):started.set();await release.wait();return html_response(url)
    ni.service.http=SimpleNamespace(get=get)
    original=event_for(ni);ni.store.ingest_news([original])
    old=asyncio.create_task(ni.documents([original]))
    try:
        await asyncio.wait_for(started.wait(),.5)
        await ni.add_material('TSLA','User supplied financial excerpt',URL,MATERIAL)
        saved=(await ni.events('TSLA'))[0]
        pinned=(await asyncio.wait_for(ni.documents([saved]),.15))[0]
        assert pinned['text']==MATERIAL and pinned['origin']=='user_excerpt'
        assert not old.done(),'the unrelated old network read is still deliberately held'
    finally:
        release.set()
        await asyncio.wait_for(old,1)
