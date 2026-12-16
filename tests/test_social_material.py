import hashlib
from types import SimpleNamespace

import httpx
import pytest

from marketpilot.news_evidence import evidence_status
from marketpilot.news_intelligence import NewsIntelligence, public_document_url
from marketpilot.social_material import social_post_descriptor
from marketpilot.storage import Store


TEXT='我在 $TSLA 上的个人观点：交付数据看起来强劲，但这是我的判断，不是公司公告。'


@pytest.fixture
def ni(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))


def forbidden_http(ni):
    calls = []
    async def get(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError('social excerpt must not fetch a webpage')
    ni.service.http = SimpleNamespace(get=get)
    return calls


def forbidden_llm(ni):
    calls = []
    async def complete(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError('social excerpt must not call a model')
    ni.service.llm = SimpleNamespace(complete=complete, model_for=lambda purpose: 'deepseek-flash')
    return calls


X_ALIASES=[
    'https://x.com/elonmusk/status/123',
    'https://www.x.com/i/status/123',
    'https://twitter.com/elonmusk/status/123',
    'https://www.twitter.com/i/web/status/123',
    'https://x.com/elonmusk/status/000123',
    'https://x.com/elonmusk/status/123/',
    'https://x.com/elonmusk/status/123/photo/1',
    'https://x.com/elonmusk/status/123/video/2?s=20#frag',
]

REDDIT_ALIASES=[
    'https://www.reddit.com/r/wallstreetbets/comments/abc123/some_slug/',
    'https://www.reddit.com/r/wallstreetbets/comments/AbC123',
    'https://reddit.com/comments/abc123',
    'https://old.reddit.com/comments/abc123/slug_name/',
    'https://np.reddit.com/r/wallstreetbets/comments/abc123/',
    'https://redd.it/abc123',
]


@pytest.mark.parametrize('url', X_ALIASES)
def test_x_variants_normalize_to_one_post(url):
    descriptor = social_post_descriptor(url)
    assert descriptor['source_platform'] == 'x'
    assert descriptor['post_id'] == '123'
    assert descriptor['canonical_url'] == 'https://x.com/i/status/123'
    assert not descriptor['canonical_url'].endswith('/')
    assert descriptor['collection_mode'] == 'user_excerpt'
    assert descriptor['evidence_kind'] == 'social_post_excerpt'
    assert descriptor['independent_confirmation'] is False
    assert '?' not in descriptor['canonical_url'] and '#' not in descriptor['canonical_url']
    assert not [key for key in descriptor if 'author' in key or 'published' in key or 'engagement' in key]


@pytest.mark.parametrize('url', REDDIT_ALIASES)
def test_reddit_variants_normalize_to_one_post(url):
    descriptor = social_post_descriptor(url)
    assert descriptor['source_platform'] == 'reddit'
    assert descriptor['post_id'] == 'abc123'
    assert descriptor['canonical_url'] == 'https://www.reddit.com/comments/abc123'
    assert not descriptor['canonical_url'].endswith('/')
    assert descriptor['independent_confirmation'] is False


@pytest.mark.parametrize('url', [
    'http://x.com/i/status/123',
    'https://x.com:444/i/status/123',
    'https://user:password@x.com/i/status/123',
    'https://x.com/i/status/123?token=secret-value',
    'https://x.com/i/status/123?ACCESS_TOKEN=secret-value',
    'https://x.com/i/status/123?sessionid=secret-value',
    'https://x.com/i/status/1 2',
    'https://x.com/i/status/123\nnext',
    'https://x.com/home',
    'https://x.com/elonmusk',
    'https://x.com/search?q=tesla',
    'https://x.com/messages/1',
    'https://x.com/i/status/0',
    'https://x.com/i/status/' + '1' * 26,
    'https://x.com:bad/i/status/123',
    'https://www.reddit.com/r/wallstreetbets/comments/abc123/slug_name/def456',
    'https://www.reddit.com/user/someone',
    'https://www.reddit.com/s/abc123',
    'https://www.reddit.com/search?q=tsla',
    'https://www.reddit.com/r/wallstreetbets/comments/ab',
    'https://reddit.com',
])
def test_recognized_social_host_with_bad_url_is_rejected_without_echoing_input(url):
    with pytest.raises(ValueError) as caught:
        social_post_descriptor(url)
    message = str(caught.value)
    assert 'secret-value' not in message and url not in message
    assert 'http' not in message or 'HTTPS' in message


@pytest.mark.parametrize('url', [
    'https://example.com/x',
    'https://x.com.evil.example/i/status/123',
    'https://notx.com/i/status/123',
    'https://localhost/i/status/123',
    'https://127.0.0.1/i/status/123',
    'https://ir.tesla.com/press',
])
def test_non_social_host_returns_none_so_official_validation_still_applies(url):
    assert social_post_descriptor(url) is None


def test_over_long_url_is_rejected():
    with pytest.raises(ValueError):
        social_post_descriptor('https://x.com/i/status/123?pad=' + 'a' * 2100)


@pytest.mark.asyncio
async def test_manual_social_excerpt_saves_without_network_or_model(ni):
    http_calls = forbidden_http(ni)
    llm_calls = forbidden_llm(ni)
    saved = await ni.add_material('TSLA', '交付数据个人解读', 'https://twitter.com/elonmusk/status/123?s=20', TEXT)
    events = await ni.events('TSLA')
    assert len(events) == 1
    event = events[0]
    assert event['event_id'] == saved['event_id'] == event['id']
    assert event['url'] == 'https://x.com/i/status/123'
    assert event['source'] == '用户提供的 X 帖文摘录' and event['source_id'] == 'material:x:TSLA'
    assert event['verification'] == '用户摘录 · 待核实' and event['source_primary'] is False
    assert event['published_at'] is None and event['time_precision'] == 'unknown' and event['backfill'] is True
    assert event['evidence_kind'] == 'social_post_excerpt' and event['independent_confirmation'] is False
    assert event['collection_mode'] == 'user_excerpt' and event['post_id'] == '123'
    assert event['matched_scope'] == 'company' and event['scope'] == 'TSLA'
    assert event['content_hash'] == hashlib.sha256(TEXT.encode()).hexdigest()
    assert http_calls == [] and llm_calls == []


@pytest.mark.asyncio
async def test_same_title_on_different_posts_stays_two_events(ni):
    first = await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/111', TEXT)
    second = await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/222', TEXT)
    assert first['event_id'] != second['event_id']
    assert len(await ni.events('TSLA')) == 2


@pytest.mark.asyncio
async def test_aliases_for_one_post_dedupe_to_one_event(ni):
    first = await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/123', TEXT)
    second = await ni.add_material('TSLA', '交付数据个人解读', 'https://twitter.com/elonmusk/status/000123/photo/1', TEXT)
    assert first['event_id'] == second['event_id']
    assert len(await ni.events('TSLA')) == 1
    assert len(ni.store.news_intelligence_rows()) == 1


@pytest.mark.asyncio
async def test_same_post_imported_for_another_target_keeps_scope_and_cache(ni):
    tsla = await ni.add_material('TSLA', '同一帖子', 'https://x.com/elonmusk/status/777', TEXT + ' TSLA')
    tsll = await ni.add_material('TSLL', '同一帖子', 'https://x.com/elonmusk/status/777', TEXT + ' TSLL')
    assert tsla['event_id'] != tsll['event_id']
    tsla_events = await ni.events('TSLA')
    assert len(tsla_events) == 1 and tsla_events[0]['matched_scope'] == 'company'
    assert 'TSLA' in (await ni.documents(tsla_events))[0]['text']
    tsll_events = await ni.events('TSLL')
    own = [e for e in tsll_events if e['matched_scope'] == 'company']
    underlying = [e for e in tsll_events if e['matched_scope'] == 'underlying']
    assert len(own) == 1 and own[0]['scope'] == 'TSLL'
    assert len(underlying) == 0, 'own-target excerpt wins; same source post is not extra underlying confirmation'
    assert 'TSLL' in (await ni.documents(own))[0]['text']


@pytest.mark.asyncio
@pytest.mark.parametrize('text', [' '*40, '\n\t'*30, 'short'])
async def test_empty_or_too_short_excerpt_is_rejected_before_any_write(ni,text):
    with pytest.raises(ValueError):
        await ni.add_material('TSLA','Public post excerpt','https://x.com/i/status/12345',text)
    assert ni.store.news_intelligence_rows() == []


def test_x_identifiers_are_ascii_digits():
    with pytest.raises(ValueError):
        social_post_descriptor('https://x.com/i/status/١٢٣٤٥')


@pytest.mark.asyncio
async def test_pinned_social_excerpt_never_refetches_after_time_or_tampering(ni):
    await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/321', TEXT)
    event = (await ni.events('TSLA'))[0]
    key = 'news-document:' + event['id']
    cached = ni.store.get(key)[0]
    ni.store.put(key, cached, 0)  # older than the one-hour fetched-page window
    http_calls = forbidden_http(ni)
    pinned = (await ni.documents([event]))[0]
    assert pinned['text'] == TEXT and pinned['origin'] == 'user_excerpt'
    assert '不能当作已核实的发行人事实' in pinned['scope'] and '尚未独立核验' in pinned['scope']
    assert http_calls == []

    ni.store.put(key, {**cached, 'text': cached['text'] + ' 被篡改'}, 0)
    tampered = (await ni.documents([event]))[0]
    assert tampered['status'] == 'unavailable' and http_calls == []

    ni.store.put(key, {**cached, 'text_sha256': '0' * 64}, 0)
    damaged = (await ni.documents([event]))[0]
    assert damaged['status'] == 'unavailable' and http_calls == []


@pytest.mark.asyncio
async def test_missing_social_excerpt_cache_never_falls_back_to_webpage(ni):
    await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/654', TEXT)
    event = dict((await ni.events('TSLA'))[0])
    http_calls = forbidden_http(ni)
    event['id'] = 'f' * 24  # identical event, but no pinned excerpt under this key
    missing = (await ni.documents([event]))[0]
    assert missing['status'] == 'unavailable' and missing['reason'] == 'ValueError'
    assert http_calls == []


@pytest.mark.asyncio
async def test_edited_body_keeps_identity_but_invalidates_old_analysis(ni):
    saved = await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/999', TEXT)
    before = (await ni.events('TSLA'))[0]
    again = await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/999', TEXT + ' 更正：交付其实不及预期。')
    after_event = (await ni.events('TSLA'))[0]
    assert again['event_id'] == saved['event_id']
    assert after_event['id'] == before['id'] and after_event['event_id'] == before['event_id']
    assert after_event['content_hash'] != before['content_hash']
    revisions = ni.store.news_revisions(before['id'])
    assert revisions and revisions[0]['evidence']['content_hash'] == before['content_hash']
    assert evidence_status(after_event, before) == 'context_changed'
    assert len(await ni.events('TSLA')) == 1


@pytest.mark.asyncio
async def test_social_excerpt_does_not_leak_into_other_tickers_or_themes(ni):
    await ni.add_material('TSLA', 'Apple 与 Tesla 交付讨论和个人看法', 'https://x.com/elonmusk/status/555', TEXT)
    row = ni.store.news_intelligence_rows()[0]
    assert ni.matches(row, 'TSLA') == 'company'
    assert ni.matches(row, 'TSLL') == 'underlying'
    assert ni.matches(row, 'AAPL') is None
    assert ni.matches(row, 'SPY') is None
    ni.config['excluded']['TSLA'] = ['交付']
    assert ni.matches(row, 'TSLA') is None


@pytest.mark.asyncio
async def test_research_evidence_labels_social_excerpt_as_unverified_opinion(ni):
    await ni.add_material('TSLA', '交付数据个人解读', 'https://x.com/elonmusk/status/888', TEXT)
    result = await ni.research_evidence('TSLA')
    document = result['documents'][0]
    assert '用户提供的 X 帖文摘录' in document['scope']
    assert '不能当作已核实的发行人事实' in document['scope'] and '尚未独立核验' in document['scope']
    assert '交付数据看起来强劲' in document['passages']
    compact = result['events'][0]
    assert compact['published_at'] is None and compact['verification'] == '用户摘录 · 待核实'
    assert any('手工摘录' in item and 'X/Reddit' in item for item in result['missing'])
    assert any('Bloomberg' in item for item in result['missing'])


@pytest.mark.asyncio
async def test_non_social_material_and_official_fetch_policy_unchanged(ni):
    assert social_post_descriptor('https://ir.tesla.com/press') is None
    with pytest.raises(ValueError):
        public_document_url('https://x.com/i/status/123')

    saved = await ni.add_material('TSLA', 'Quarterly earnings excerpt', 'https://ir.tesla.com/press',
                                  'Revenue increased. This is a user supplied public financial table.')
    event = (await ni.events('TSLA'))[0]
    assert event['event_id'] == saved['event_id']
    assert event['source'] == '用户提供的公开材料' and event['verification'] == '用户摘录 · 待核实'
    assert 'evidence_kind' not in event
    with pytest.raises(ValueError):
        await ni.add_material('TSLA', 'Test title', 'https://localhost/secret', 'x' * 100)


@pytest.mark.asyncio
@pytest.mark.parametrize('initial_url,alias,platform',[
    ('https://twitter.com/example/status/12345?s=20','https://x.com/i/status/12345','X'),
    ('https://old.reddit.com/r/stocks/comments/abc123/example_title/','https://redd.it/abc123','Reddit'),
])
async def test_actual_api_save_read_and_cache_lookup_are_free_without_platform_access(ni,monkeypatch,initial_url,alias,platform):
    from marketpilot import app as app_module
    http_calls=forbidden_http(ni)
    model_calls=forbidden_llm(ni)
    ni.service.news_intelligence=ni
    monkeypatch.setattr(app_module,'service',ni.service)
    monkeypatch.setattr(app_module,'workspace',SimpleNamespace(list=lambda:[]))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://testserver') as client:
        body={'title':'Synthetic public post excerpt','url':initial_url,'text':TEXT}
        first=await client.post('/api/intelligence/TSLA/material',json=body)
        assert first.status_code==200
        body['url']=alias
        again=await client.post('/api/intelligence/TSLA/material',json=body)
        assert again.json()['event_id']==first.json()['event_id']
        response=await client.get('/api/intelligence/TSLA')
        assert response.status_code==200
        events=response.json()['events']
        assert len(events)==1 and events[0]['verification']=='用户摘录 · 待核实'
        assert events[0]['source_primary'] is False and events[0]['published_at'] is None
        doc=(await ni.documents(events))[0]
        assert doc['text']==TEXT and platform in doc['scope']
        cached=await client.get('/api/intelligence/TSLA/quick-cache')
        assert cached.status_code==200 and cached.json()['status']=='miss'
        assert cached.json()['llm_calls'] is False and cached.json()['task_started'] is False
        body['text']=' '*100
        rejected=await client.post('/api/intelligence/TSLA/material',json=body)
        assert rejected.status_code==422
    assert len(ni.store.news_intelligence_rows())==1
    assert ni.store.history('news_impact','TSLA')==[]
    assert not http_calls and not model_calls
