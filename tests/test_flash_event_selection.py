"""Flash 事件选择与水合专项合同（只读本地证据，不调用模型或网络）。

覆盖 2026-10-19 Flash 水合批次的冻结合同：
- 默认 events 全合并排序截 120；quick 只水合前 6 / 手选最多 6，且来自完整 120 视图。
- 请求第 121 或部分失效 ids 必须拒绝；乱序 ids 输出保持原排序。
- 同 event 多来源保留全部来源；后出现的官方源绑定官方 URL/正文/哈希/时间/精度/来源 ID。
- mget 只读输出事件的来源状态与 tracking；多次水合不重复读未输出事件。
- 配置排除词/关键词、来源健康、正文与发布时间即时生效；股票与 TSLL 底层关联不串。
- 签名随证据变化、同证据稳定；准入精确 title+url LRU 的复用、重判、上限与异常输入合同。

所有材料用 tmp_path 合成，禁用真实 Service lifespan、真实 LLM 与业务数据。
"""
import asyncio
import hashlib
import time
from datetime import datetime, timedelta, timezone

import pytest

from marketpilot.models import now
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store

BASE = datetime(2026, 9, 1, tzinfo=timezone.utc)


def stamp(minutes=0):
    return (BASE + timedelta(minutes=minutes)).isoformat()


def source(sid, primary, scope='TSLA', name=None):
    return {'id': sid, 'name': name or sid, 'scope': scope, 'primary': primary}


def make_row(ni, title, url, minute, src, excerpt=None):
    row = ni.normalize({'title': title, 'url': url, 'published_at': stamp(minute),
                        'excerpt': excerpt if excerpt is not None else '摘要 ' + title}, src, False)
    assert row is not None, title
    return row


def ingest(ni, specs):
    """specs: (title,url,minute,source,excerpt) -> 批量入库，避免逐条小步骤。"""
    rows = [make_row(ni, *spec) for spec in specs]
    ni.store.ingest_news(rows)
    return rows


@pytest.fixture
def ni(tmp_path):
    async def complete(*args, **kwargs):
        raise AssertionError('专项测试不允许真实模型调用')

    service = type('Service', (), {
        'store': Store(tmp_path),
        'llm': type('LLM', (), {'complete': complete, 'model_for': lambda _, purpose: 'deepseek-flash'})(),
    })()
    return NewsIntelligence(service)


# ---------------------------------------------------------------------------
# 1. 默认 120 截断、quick 前 6 / 手选最多 6、边界拒绝与顺序
# ---------------------------------------------------------------------------

async def test_default_merge_caps_120_and_quick_selects_from_full_view(ni):
    specs = [(f'Tesla event {i:03d}', f'https://example.com/event/{i}', i,
              source('fixture', True)) for i in range(130)]
    rows = ingest(ni, specs)
    full = await ni.events('TSLA', with_labels=False)
    assert len(full) == 120
    # 最新在前，且截断发生在完整合并排序之后：00129..00010，00000..00009 被截掉。
    assert [e['event_id'] for e in full] == [rows[i]['event_id'] for i in range(129, 9, -1)]
    published = [e['published_at'] for e in full]
    assert published == sorted(published, reverse=True)
    required = {'id', 'event_id', 'title', 'url', 'published_at', 'published_at_raw',
                'time_precision', 'retrieved_at', 'source_id', 'source', 'source_primary',
                'scope', 'backfill', 'content_hash', 'risk_dimensions', 'matched_scope',
                'first_seen_at', 'last_seen_at', 'verification', 'sources',
                'source_status', 'tracking'}
    assert required <= set(full[0])
    assert all(e['sources'] and e['sources'][0]['source_id'] == 'fixture' for e in full)

    # quick 自动选择：完整 120 视图中最新的 6 条，而不是再次抽样或前 6 行原始行。
    symbol, auto, model, signature = await ni.quick_inputs('TSLA', [])
    assert symbol == 'TSLA' and model == 'deepseek-flash'
    assert [e['event_id'] for e in auto] == [e['event_id'] for e in full[:6]]
    assert all('stock_impacts' not in e for e in auto)

    # 手选乱序 ids：输出仍按合并后的原排序。
    wanted = [full[4]['event_id'], full[1]['event_id'], full[5]['event_id']]
    _, selected, _, _ = await ni.quick_inputs('TSLA', wanted)
    assert [e['event_id'] for e in selected] == [full[1]['event_id'], full[4]['event_id'], full[5]['event_id']]

    # 六条上限与选择合法性。
    with pytest.raises(ValueError):
        await ni.quick_inputs('TSLA', wanted + [full[0]['event_id'], full[2]['event_id'],
                                                full[3]['event_id'], full[6]['event_id']])
    with pytest.raises(TypeError):
        await ni.events('TSLA', select=True)
    with pytest.raises(TypeError):
        await ni.events('TSLA', select='event-id')
    with pytest.raises(ValueError):
        await ni.events('TSLA', select=-1)


async def test_events_beyond_120_and_partially_invalid_ids_are_rejected(ni):
    specs = [(f'Tesla boundary {i:03d}', f'https://example.com/boundary/{i}', i,
              source('fixture', True)) for i in range(130)]
    rows = ingest(ni, specs)
    full = await ni.events('TSLA', with_labels=False)
    assert len(full) == 120
    outside = rows[9]['event_id']  # 第 121 条：合并排序后落在截断外
    assert outside not in {e['event_id'] for e in full}
    # 单条第 121 事件：选择后为空，必须拒绝而不是静默返回空集或最近替代。
    with pytest.raises(ValueError):
        await ni.quick_inputs('TSLA', [outside])
    # 部分失效：合法 + 已截断/不存在，必须整体拒绝，不用剩余子集替代。
    with pytest.raises(ValueError):
        await ni.quick_inputs('TSLA', [full[0]['event_id'], outside])
    with pytest.raises(ValueError):
        await ni.quick_inputs('TSLA', [full[0]['event_id'], 'missing-event-id'])


# ---------------------------------------------------------------------------
# 2. mget 只读输出事件：来源状态与 tracking 绑定输出集合
# ---------------------------------------------------------------------------

async def test_mget_reads_only_output_event_tracking(ni, monkeypatch):
    specs = [(f'Tesla hydration {i:02d}', f'https://example.com/hydration/{i}', i,
              source('fixture', True)) for i in range(12)]
    ingest(ni, specs)
    ni.store.put('news-source-health:fixture',
                 {'id': 'fixture', 'status': 'ok', 'last_success': now(), 'last_attempt': now()},
                 time.time())
    full = await ni.events('TSLA', with_labels=False)  # 预热来源健康缓存
    for event in full:
        ni.store.put('event-state:TSLA:' + event['event_id'],
                     {'reviewed': True, 'event_id': event['event_id']}, time.time())

    original = ni.store.mget
    seen = []

    def spy(keys):
        keys = list(keys)
        seen.append(keys)
        return original(keys)

    monkeypatch.setattr(ni.store, 'mget', spy)
    selected = await ni.events('TSLA', with_labels=False, select=6)
    assert [e['event_id'] for e in selected] == [e['event_id'] for e in full[:6]]
    assert len(seen) == 1
    keys = seen[0]
    assert keys == ['event-state:TSLA:' + e['event_id'] for e in selected]
    assert len(keys) == len(set(keys)) == 6
    assert all(e['tracking'] == {'reviewed': True, 'event_id': e['event_id']} for e in selected)
    assert all(e['source_status'] == 'ok' for e in selected)

    # 默认全量视图只读 120/本集合内事件的 tracking，不读未输出事件。
    seen.clear()
    whole = await ni.events('TSLA', with_labels=False)
    keys = seen[0]
    assert len(keys) == len(set(keys)) == len(whole) == 12
    assert keys == ['event-state:TSLA:' + e['event_id'] for e in whole]


async def test_selected_events_keep_identical_fields_to_full_view(ni):
    specs = [(f'Tesla parity {i:02d}', f'https://example.com/parity/{i}', i,
              source('fixture', True)) for i in range(8)]
    ingest(ni, specs)
    ni.store.put('news-source-health:fixture', {'id': 'fixture', 'status': 'partial',
                                                'last_success': now(), 'last_attempt': now()},
                 time.time())
    full = await ni.events('TSLA', with_labels=False)
    for event in full:
        ni.store.put('event-state:TSLA:' + event['event_id'], {'seen': True}, time.time())
    full = await ni.events('TSLA', with_labels=False)
    selected = await ni.events('TSLA', with_labels=False, select=6)
    # 选择只裁剪集合，不改写字段；六条与完整视图对应条目逐字段一致。
    assert selected == full[:6]
    assert all(e['source_status'] == 'partial' for e in selected)


# ---------------------------------------------------------------------------
# 3. 多来源合并：官方来源绑定、来源顺序与状态聚合
# ---------------------------------------------------------------------------

async def test_late_official_source_binds_its_own_evidence(ni):
    title = 'Tesla announces quarterly update'
    official = make_row(ni, title, 'https://ir.tesla.com/press-release/q3?utm_source=feed', 660,
                        source('tsla-ir', True, name='Tesla IR'), excerpt='official body')
    media = make_row(ni, title, 'https://news.example.com/tesla-update', 720,
                     source('media-wire', False, name='Wire'), excerpt='media body')
    ni.store.ingest_news([official])  # 官方先被发现，但发布时间较旧，合并时后出现
    ni.store.ingest_news([media])

    ni.store.put('news-source-health:tsla-ir',
                 {'id': 'tsla-ir', 'status': 'ok', 'last_success': now(), 'last_attempt': now()},
                 time.time())
    ni.store.put('news-source-health:media-wire',
                 {'id': 'media-wire', 'status': 'unavailable', 'last_attempt': stamp(0)}, time.time())
    events = await ni.events('TSLA', with_labels=False)
    assert len(events) == 1
    event = events[0]

    # 官方链接 + 正文/哈希/发布时间/精度/来源 ID 必须作为同一组保留。
    assert event['url'] == 'https://ir.tesla.com/press-release/q3'
    assert event['id'] == hashlib.sha256('https://ir.tesla.com/press-release/q3'.encode()).hexdigest()[:24]
    assert event['source_id'] == 'tsla-ir' and event['source'] == 'Tesla IR'
    assert event['excerpt'] == 'official body'
    expected_hash = hashlib.sha256((title + '|official body').encode()).hexdigest()
    assert event['content_hash'] == expected_hash == official['content_hash']
    assert event['published_at'] == official['published_at'] == stamp(660)
    assert event['time_precision'] == 'timestamp'
    assert event['source_primary'] is True and event['verification'] == '原始公告'
    assert event['matched_scope'] == 'company'
    assert event['first_seen_at'] == min(official['retrieved_at'], media['retrieved_at'])
    assert event['first_seen_at'] == official['retrieved_at']

    # 所有来源按合并时的出现顺序保留，并各自带状态；ok 优先于 unavailable。
    assert [s['source_id'] for s in event['sources']] == ['media-wire', 'tsla-ir']
    assert [s['status'] for s in event['sources']] == ['unavailable', 'ok']
    assert event['source_status'] == 'ok'
    assert event['risk_dimensions'] == {'severity': '常规事件', 'reliability': '原始公告',
                                       'exposure': '直接名称关联'}

    # 来源健康即时变化，无需重建实例：ok、partial 优先聚合。
    ni.health['tsla-ir'] = {'id': 'tsla-ir', 'status': 'partial', 'last_success': now(),
                            'last_attempt': now()}
    assert (await ni.events('TSLA', with_labels=False))[0]['source_status'] == 'partial'
    ni.health['tsla-ir'] = {'id': 'tsla-ir', 'status': 'unavailable', 'last_attempt': stamp(0)}
    event = (await ni.events('TSLA', with_labels=False))[0]
    assert event['source_status'] == 'unavailable'
    assert [s['status'] for s in event['sources']] == ['unavailable', 'unavailable']


async def test_full_merge_not_pre_truncated_by_raw_row_count(ni):
    # 90 个事件 × 2 个来源 = 180 条原始行 >120；若先截原始行，最旧事件的官方来源会丢失。
    official_specs, media_specs = [], []
    for i in range(90):
        title = f'Tesla paired source {i:03d}'
        official_specs.append((title, f'https://ir.tesla.com/press-release/{i}', i * 2 - 1,
                               source('tsla-ir', True, name='Tesla IR'), f'official {i}'))
        media_specs.append((title, f'https://news.example.com/paired/{i}', i * 2,
                            source('media-wire', False, name='Wire'), f'media {i}'))
    official = ingest(ni, official_specs)
    media = ingest(ni, media_specs)
    events = await ni.events('TSLA', with_labels=False)
    assert len(events) == 90
    assert all(e['source_primary'] is True for e in events)
    assert all(e['url'].startswith('https://ir.tesla.com/press-release/') for e in events)
    assert all(len(e['sources']) == 2 for e in events)
    oldest = next(e for e in events if e['event_id'] == official[0]['event_id'])
    assert oldest['url'] == 'https://ir.tesla.com/press-release/0'
    assert oldest['excerpt'] == 'official 0'
    assert oldest['first_seen_at'] == official[0]['retrieved_at']
    assert media[0]['url'] in {s['url'] for s in oldest['sources']}


# ---------------------------------------------------------------------------
# 4. 动态配置 / 来源健康 / 正文更新时间生效；股票与 TSLL 底层关联隔离
# ---------------------------------------------------------------------------

async def test_config_and_health_changes_take_effect_without_symbol_leak(ni):
    ingest(ni, [
        ('Tesla quarterly earnings beat', 'https://example.com/tsla/earnings', 120,
         source('tsla-fixture', True, scope='TSLA')),
        ('Gigafactory expansion accelerates', 'https://example.com/macro/gigafactory', 110,
         source('macro-fixture', False, scope='macro')),
        ('TSLL distribution schedule update', 'https://example.com/tsll/distribution', 100,
         source('tsll-fixture', True, scope='TSLL')),
    ])
    # 关键词未配置时，主题事件与 TSLL 事件都不进入 TSLA 视图。
    before = await ni.events('TSLA', with_labels=False)
    assert [e['title'] for e in before] == ['Tesla quarterly earnings beat']

    # 关键词即时生效：无需重建实例或写配置。
    ni.config['terms'] = {'TSLA': ['gigafactory']}
    themed = await ni.events('TSLA', with_labels=False)
    theme = next(e for e in themed if e['title'].startswith('Gigafactory'))
    assert theme['matched_scope'] == 'theme'
    assert theme['risk_dimensions']['exposure'] == '间接关联待核对'
    assert '主题关键词关联' in theme['association_note']

    # 排除词即时生效；配置是每请求读取，不缓存合并结果。
    ni.config['excluded'] = {'TSLA': ['earnings']}
    after = await ni.events('TSLA', with_labels=False)
    assert 'Tesla quarterly earnings beat' not in {e['title'] for e in after}

    # 来源健康即时反映，且不改变其他股票的事件集合。
    ni.store.put('news-source-health:macro-fixture',
                 {'id': 'macro-fixture', 'status': 'ok', 'last_success': now(), 'last_attempt': now()},
                 time.time())
    theme = next(e for e in await ni.events('TSLA', with_labels=False)
                 if e['title'].startswith('Gigafactory'))
    assert theme['source_status'] == 'ok'
    ni.health['macro-fixture'] = {'id': 'macro-fixture', 'status': 'unavailable', 'last_attempt': stamp(0)}
    theme = next(e for e in await ni.events('TSLA', with_labels=False)
                 if e['title'].startswith('Gigafactory'))
    assert theme['source_status'] == 'unavailable'

    ni.config['terms'] = {}
    assert await ni.events('TSLA', with_labels=False) == []
    # TSLL 不受 TSLA 的排除词/关键词影响：TSLA 公司事件按底层关联 + TSLL 自身事件。
    tsll = await ni.events('TSLL', with_labels=False)
    assert {e['title'] for e in tsll} == {'Tesla quarterly earnings beat',
                                          'TSLL distribution schedule update'}
    underlying = next(e for e in tsll if e['title'].startswith('Tesla quarterly'))
    assert underlying['matched_scope'] == 'underlying'
    assert underlying['risk_dimensions']['exposure'] == '底层公司关联'
    assert underlying['association_note'] == '底层公司 TSLA 关联，财务数据不归属 ETF 本身'
    own = next(e for e in tsll if e['title'].startswith('TSLL'))
    assert own['matched_scope'] == 'company'


async def test_body_and_publication_updates_reflect_immediately(ni):
    title, url = 'Tesla content revision', 'https://example.com/tsla/revision'
    ingest(ni, [(title, url, 300, source('fixture', True), 'old body')])
    first = (await ni.events('TSLA', with_labels=False))[0]
    # 同一 URL 正文变化：内容哈希立即更新，事件ID仍由标题决定。
    ingest(ni, [(title, url, 300, source('fixture', True), 'new body')])
    second = (await ni.events('TSLA', with_labels=False))[0]
    assert second['event_id'] == first['event_id']
    assert second['excerpt'] == 'new body'
    assert second['content_hash'] == hashlib.sha256((title + '|new body').encode()).hexdigest()
    assert second['content_hash'] != first['content_hash']
    # 发布时间变化立即影响排序与字段；未知时间保持未知精度。
    ingest(ni, [(title, url, 600, source('fixture', True), 'new body')])
    third = (await ni.events('TSLA', with_labels=False))[0]
    assert third['published_at'] == stamp(600)
    assert third['time_precision'] == 'timestamp'
    # 历史修订保留，不被静默覆盖。
    assert ni.store.news_revisions(third['id'])


async def test_quick_signature_is_stable_and_tracks_evidence(ni):
    title, url = 'Tesla signature evidence', 'https://example.com/tsla/signature'
    ingest(ni, [(title, url, 100, source('fixture', True), 'body one')])
    _, _, _, signature = await ni.quick_inputs('TSLA', [])
    _, events, _, again = await ni.quick_inputs('TSLA', [])
    assert signature == again and len(signature) == 64
    int(signature, 16)
    for field in ('event_id', 'content_hash', 'published_at', 'verification',
                  'source_primary', 'matched_scope'):
        assert field in events[0]

    ingest(ni, [(title, url, 100, source('fixture', True), 'body two')])
    _, events, _, changed = await ni.quick_inputs('TSLA', [])
    assert changed != signature and events[0]['excerpt'] == 'body two'
    # 仅发布时间变化也改变签名；同证据重复请求保持稳定。
    ingest(ni, [(title, url, 200, source('fixture', True), 'body two')])
    _, events, _, moved = await ni.quick_inputs('TSLA', [])
    assert moved != changed and events[0]['published_at'] == stamp(200)
    _, _, _, stable = await ni.quick_inputs('TSLA', [])
    assert stable == moved


# ---------------------------------------------------------------------------
# 5. 新闻准入 LRU：精确 title+url 复用、改字段重判、上限与异常输入
# ---------------------------------------------------------------------------

@pytest.fixture
def admission(monkeypatch):
    from marketpilot import news_admission
    saved = list(news_admission._CACHE.items())
    news_admission._CACHE.clear()
    calls = []
    original = news_admission._rejection

    def counted(title, url):
        calls.append((title, url))
        return original(title, url)

    monkeypatch.setattr(news_admission, '_rejection', counted)
    yield news_admission, calls
    news_admission._CACHE.clear()
    news_admission._CACHE.update(saved)


def test_admission_reuses_exact_key_and_rejudges_on_change(admission):
    module, calls = admission
    item = {'title': 'Company earnings update', 'url': 'https://example.com/news/1'}
    assert module.rejection_reason(item) is None
    assert module.rejection_reason(dict(item)) is None
    assert len(calls) == 1  # 相同 title+url 命中精确缓存，不再执行规则
    assert module.rejection_reason({'title': 'Company earnings update',
                                    'url': 'https://example.com/news/2'}) is None
    assert module.rejection_reason({'title': 'Different title',
                                    'url': 'https://example.com/news/1'}) is None
    assert len(calls) == 3  # 任一字段变化必须重新判定
    # 缓存只保存不可变键和不可变值。
    assert all(isinstance(key, tuple) and len(key) == 2 and all(isinstance(x, str) for x in key)
               for key in module._CACHE)
    assert all(value is None or isinstance(value, str) for value in module._CACHE.values())


def test_admission_keeps_original_page_semantics(admission):
    module, _ = admission
    assert module.rejection_reason({'title': 'Tesla posts record deliveries',
                                    'url': 'https://example.com/news/tesla'}) is None
    cases = [
        ({'title': 'Tesla Inc', 'url': 'https://finance.yahoo.com/quote/TSLA'}, 'quotation_or_chart_page'),
        ({'title': 'NVDA', 'url': 'https://example.com/symbols/NVDA'}, 'quotation_or_chart_page'),
        ({'title': 'Interactive Stock Chart | Tesla', 'url': 'https://example.com/chart'}, 'quotation_or_chart_page'),
        ({'title': 'Tesla Stock Price, News, Quote', 'url': 'https://example.com/quote'}, 'quotation_or_chart_page'),
        ({'title': 'Convert TSLA tokenized to USD', 'url': 'https://example.com/convert'}, 'conversion_page'),
        ({'title': 'Tokenized gold to EUR conversion', 'url': 'https://example.com/x'}, 'conversion_page'),
    ]
    for item, expected in cases:
        assert module.rejection_reason(item) == expected


def test_admission_abnormal_and_oversized_inputs_do_not_occupy_cache(admission):
    module, calls = admission
    with pytest.raises(TypeError):
        module.rejection_reason({'title': 123, 'url': 'https://example.com/x'})
    assert module._CACHE == {}
    # None 标题保持原行为（按空标题判定），且不进入缓存。
    assert module.rejection_reason({'title': None, 'url': 'https://example.com/x'}) is None
    assert module.rejection_reason({'title': None, 'url': 'https://example.com/x'}) is None
    assert len(calls) == 3 and module._CACHE == {}
    long_title = 'x' * (module.MAX_CACHED_TITLE + 1) + ' interactive stock chart'
    for _ in range(2):
        assert module.rejection_reason({'title': long_title,
                                        'url': 'https://example.com/long'}) == 'quotation_or_chart_page'
    assert len(calls) == 5 and module._CACHE == {}
    long_url = 'https://example.com/' + 'y' * module.MAX_CACHED_URL
    for _ in range(2):
        assert module.rejection_reason({'title': 'Company earnings', 'url': long_url}) is None
    assert len(calls) == 7 and module._CACHE == {}


def test_admission_cache_bound_and_lru_eviction(admission):
    module, calls = admission
    keys = [(f'title {i}', f'https://example.com/{i}') for i in range(module.CACHE_LIMIT)]
    for title, url in keys:
        assert module.rejection_reason({'title': title, 'url': url}) is None
    assert len(module._CACHE) == module.CACHE_LIMIT
    assert len(calls) == module.CACHE_LIMIT
    # 命中会将键移到队尾；随后插入的新键淘汰真正最旧的一条。
    assert module.rejection_reason({'title': keys[0][0], 'url': keys[0][1]}) is None
    assert len(calls) == module.CACHE_LIMIT  # 命中不重判
    assert module.rejection_reason({'title': 'title overflow',
                                    'url': 'https://example.com/overflow'}) is None
    assert len(module._CACHE) == module.CACHE_LIMIT
    assert keys[0] in module._CACHE and keys[1] not in module._CACHE
    assert ('title overflow', 'https://example.com/overflow') in module._CACHE
    # 被淘汰的旧键必须可再次重判，不返回陈旧结果。
    assert module.rejection_reason({'title': keys[1][0], 'url': keys[1][1]}) is None
    assert len(calls) == module.CACHE_LIMIT + 2
