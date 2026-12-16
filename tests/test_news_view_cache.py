"""``news_view_cache`` 的真实 SQLite 触发器和异步 LRU/版本缓存测试。"""
import asyncio
import sqlite3
import threading

import pytest

from marketpilot.news_view_cache import (
    VersionedNewsCache,
    init_news_generation,
    read_news_generation,
)

ITEMS_SCHEMA = (
    'CREATE TABLE IF NOT EXISTS news_intelligence_items ('
    'id TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT, published TEXT, payload TEXT)'
)
OTHER_SCHEMA = 'CREATE TABLE IF NOT EXISTS unrelated_cache (id TEXT PRIMARY KEY, value TEXT)'


def make_db(path):
    conn = sqlite3.connect(path)
    try:
        conn.execute(ITEMS_SCHEMA)
        init_news_generation(conn)
        conn.commit()
    finally:
        conn.close()
    return path


@pytest.fixture
def db_path(tmp_path):
    return make_db(tmp_path / 'news.sqlite3')


def version_of(path):
    return read_news_generation(lambda: sqlite3.connect(path))


def add_item(conn, ident='a', payload='{"title":"a"}', published=None):
    conn.execute(
        'INSERT INTO news_intelligence_items (id, first_seen, last_seen, published, payload)'
        ' VALUES (?, ?, ?, ?, ?)',
        (ident, '2026-10-24T00:00:00Z', '2026-10-24T00:00:00Z', published, payload),
    )


class RecordingConnection:
    """记录 execute/close 与创建线程，用于证明读取器拥有连接。"""

    def __init__(self, path, log):
        self._conn = sqlite3.connect(path)
        self._log = log

    def execute(self, sql, *params):
        self._log.append(('execute', sql))
        return self._conn.execute(sql, *params)

    def close(self):
        self._log.append(('close', None))
        self._conn.close()


class RecordingFactory:
    def __init__(self, path):
        self.path = path
        self.thread_ids = []
        self.logs = []

    def __call__(self):
        log = []
        self.logs.append(log)
        conn = RecordingConnection(self.path, log)
        self.thread_ids.append(threading.get_ident())
        return conn

    @property
    def created(self):
        return self.logs

    @property
    def closed(self):
        return [log for log in self.logs if any(entry[0] == 'close' for entry in log)]


# ---------------------------------------------------------------- SQLite 版本号


def test_insert_update_delete_replace_bump_version(db_path):
    conn = sqlite3.connect(db_path)
    try:
        assert version_of(db_path) == 0

        add_item(conn)
        conn.commit()
        assert version_of(db_path) == 1

        conn.execute('UPDATE news_intelligence_items SET payload=? WHERE id=?', ('{"title":"b"}', 'a'))
        conn.commit()
        assert version_of(db_path) == 2

        conn.execute('DELETE FROM news_intelligence_items WHERE id=?', ('a',))
        conn.commit()
        assert version_of(db_path) == 3

        add_item(conn, ident='r', payload='{"title":"r1"}')
        conn.commit()
        assert version_of(db_path) == 4
        conn.execute(
            'INSERT OR REPLACE INTO news_intelligence_items (id, payload) VALUES (?, ?)',
            ('r', '{"title":"r2"}'),
        )
        conn.commit()
        assert version_of(db_path) == 5
    finally:
        conn.close()


def test_rollback_reverts_version_and_news_rows(db_path):
    conn = sqlite3.connect(db_path)
    try:
        add_item(conn, ident='keep')
        conn.commit()
        before = version_of(db_path)

        conn.execute('BEGIN IMMEDIATE')
        add_item(conn, ident='new')
        conn.execute('UPDATE news_intelligence_items SET payload=? WHERE id=?', ('{"title":"x"}', 'keep'))
        conn.execute('DELETE FROM news_intelligence_items WHERE id=?', ('keep',))
        conn.rollback()

        assert version_of(db_path) == before
        assert conn.execute('SELECT count(*) FROM news_intelligence_items').fetchone()[0] == 1
        assert conn.execute(
            'SELECT payload FROM news_intelligence_items WHERE id=?', ('keep',)
        ).fetchone()[0] == '{"title":"a"}'
    finally:
        conn.close()


def test_unrelated_table_writes_do_not_bump_version(db_path):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(OTHER_SCHEMA)
        conn.commit()
        before = version_of(db_path)
        conn.execute('INSERT INTO unrelated_cache (id, value) VALUES (?, ?)', ('k', 'v'))
        conn.execute('UPDATE unrelated_cache SET value=? WHERE id=?', ('w', 'k'))
        conn.execute('DELETE FROM unrelated_cache WHERE id=?', ('k',))
        conn.commit()
        assert version_of(db_path) == before
    finally:
        conn.close()


def test_reinit_keeps_version_and_does_not_duplicate_triggers(db_path):
    conn = sqlite3.connect(db_path)
    try:
        add_item(conn, ident='a')
        add_item(conn, ident='b')
        conn.commit()
        before = version_of(db_path)
        assert before == 2

        init_news_generation(conn)
        conn.commit()
        assert version_of(db_path) == before

        add_item(conn, ident='c')
        conn.commit()
        assert version_of(db_path) == before + 1

        triggers = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
            " AND name LIKE 'news_intelligence_items_%_generation' ORDER BY name"
        ).fetchall()
        assert [row[0] for row in triggers] == [
            'news_intelligence_items_DELETE_generation',
            'news_intelligence_items_INSERT_generation',
            'news_intelligence_items_UPDATE_generation',
        ]
    finally:
        conn.close()


def test_news_row_content_is_not_changed(db_path):
    conn = sqlite3.connect(db_path)
    try:
        add_item(conn, ident='a', payload='{"title":"原始正文","events":[1,2]}', published='2026-10-23T12:00:00Z')
        conn.commit()
        conn.execute('UPDATE news_intelligence_items SET last_seen=? WHERE id=?', ('2026-10-24T01:00:00Z', 'a'))
        conn.commit()
        row = conn.execute(
            'SELECT id, first_seen, last_seen, published, payload FROM news_intelligence_items'
        ).fetchone()
        assert row == (
            'a',
            '2026-10-24T00:00:00Z',
            '2026-10-24T01:00:00Z',
            '2026-10-23T12:00:00Z',
            '{"title":"原始正文","events":[1,2]}',
        )
    finally:
        conn.close()


def test_read_news_generation_owns_and_closes_new_connection(db_path):
    factory = RecordingFactory(db_path)
    assert read_news_generation(factory) == 0
    assert len(factory.created) == 1
    assert len(factory.closed) == 1
    assert any(
        'SELECT version FROM news_intelligence_generation' in entry[1]
        for entry in factory.logs[0]
        if entry[0] == 'execute'
    )


@pytest.mark.parametrize('bad_version', ['-3', '-1', 'abc', 3.5])
def test_read_news_generation_rejects_unknown_versions(tmp_path, bad_version):
    path = tmp_path / 'bad.sqlite3'
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            'CREATE TABLE news_intelligence_generation ('
            'id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)'
        )
        conn.execute('INSERT INTO news_intelligence_generation (id, version) VALUES (1, ?)', (bad_version,))
        conn.commit()
    finally:
        conn.close()
    factory = RecordingFactory(path)
    with pytest.raises(ValueError):
        read_news_generation(factory)
    assert len(factory.closed) == 1


def test_read_news_generation_rejects_missing_row_and_missing_table(tmp_path):
    path = tmp_path / 'empty.sqlite3'
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            'CREATE TABLE news_intelligence_generation ('
            'id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)'
        )
        conn.commit()
    finally:
        conn.close()
    factory = RecordingFactory(path)
    with pytest.raises(ValueError):
        read_news_generation(factory)
    assert len(factory.closed) == 1

    missing = tmp_path / 'missing.sqlite3'
    with pytest.raises(sqlite3.OperationalError):
        read_news_generation(lambda: sqlite3.connect(missing))


def test_read_news_generation_validates_factory():
    with pytest.raises(TypeError):
        read_news_generation(None)
    with pytest.raises(TypeError):
        read_news_generation(sqlite3.connect(':memory:'))


# ---------------------------------------------------------------- 异步缓存


async def test_same_key_same_version_reuses_and_isolates_mutations():
    cache = VersionedNewsCache()
    calls = []

    async def builder():
        calls.append('build')
        return {'events': [{'id': 1, 'tags': ['a']}]}

    first = await cache.read(('AAPL', ('earnings',)), lambda: 7, builder)
    first['events'][0]['tags'].append('mutated')
    second = await cache.read(('AAPL', ('earnings',)), lambda: 7, builder)

    assert calls == ['build']
    assert second == {'events': [{'id': 1, 'tags': ['a']}]}
    assert second is not first
    assert second['events'][0] is not first['events'][0]
    assert len(cache) == 1


async def test_empty_list_is_cacheable():
    cache = VersionedNewsCache()
    calls = []

    async def builder():
        calls.append('build')
        return []

    first = await cache.read(('EMPTY',), lambda: 0, builder)
    first.append('x')
    second = await cache.read(('EMPTY',), lambda: 0, builder)

    assert calls == ['build']
    assert second == []
    assert len(cache) == 1


async def test_version_change_rebuilds():
    cache = VersionedNewsCache()
    version = {'value': 1}
    calls = []

    async def builder():
        calls.append(version['value'])
        return {'version': version['value']}

    assert (await cache.read(('k',), lambda: version['value'], builder)) == {'version': 1}
    assert (await cache.read(('k',), lambda: version['value'], builder)) == {'version': 1}
    assert calls == [1]

    version['value'] = 2
    assert (await cache.read(('k',), lambda: version['value'], builder)) == {'version': 2}
    assert calls == [1, 2]
    assert len(cache) == 1


async def test_key_change_rebuilds_same_version():
    cache = VersionedNewsCache()
    calls = []

    async def builder(key):
        calls.append(key)
        return [key]

    a = await cache.read(('AAPL',), lambda: 1, lambda: builder('AAPL'))
    b = await cache.read(('MSFT',), lambda: 1, lambda: builder('MSFT'))
    again = await cache.read(('AAPL',), lambda: 1, lambda: builder('AAPL'))

    assert a == ['AAPL'] and b == ['MSFT'] and again == ['AAPL']
    assert calls == ['AAPL', 'MSFT']
    assert len(cache) == 2


async def test_lru_evicts_least_recently_used():
    cache = VersionedNewsCache(max_entries=2)
    counts = {'a': 0, 'b': 0, 'c': 0}

    async def builder(key):
        counts[key] += 1
        return {'key': key}

    await cache.read(('a',), lambda: 1, lambda: builder('a'))
    await cache.read(('b',), lambda: 1, lambda: builder('b'))
    # a 命中并移到最后，b 成为最旧。
    await cache.read(('a',), lambda: 1, lambda: builder('a'))
    await cache.read(('c',), lambda: 1, lambda: builder('c'))
    assert len(cache) == 2
    assert counts == {'a': 1, 'b': 1, 'c': 1}

    # a 仍命中；此时读到 b 会重建并逐出最旧的 a。
    await cache.read(('a',), lambda: 1, lambda: builder('a'))
    assert counts == {'a': 1, 'b': 1, 'c': 1}
    await cache.read(('b',), lambda: 1, lambda: builder('b'))
    assert counts == {'a': 1, 'b': 2, 'c': 1}
    assert len(cache) == 2


async def test_same_key_concurrent_reads_build_once():
    cache = VersionedNewsCache()
    calls = []
    started = asyncio.Event()
    release = asyncio.Event()

    async def builder():
        calls.append('build')
        started.set()
        await release.wait()
        return {'events': [1, 2, 3]}

    tasks = [asyncio.create_task(cache.read(('AAPL',), lambda: 3, builder)) for _ in range(3)]
    await asyncio.wait_for(started.wait(), timeout=5)
    release.set()
    results = await asyncio.gather(*tasks)

    assert calls == ['build']
    assert results == [{'events': [1, 2, 3]}] * 3
    assert len({id(result) for result in results}) == 3
    assert len(cache) == 1


async def test_different_keys_cold_build_peak_at_most_two():
    cache = VersionedNewsCache()
    active = 0
    peak = 0
    counts = {key: 0 for key in ('a', 'b', 'c', 'd')}
    release = asyncio.Event()

    async def builder(key):
        nonlocal active, peak
        counts[key] += 1
        active += 1
        peak = max(peak, active)
        await release.wait()
        active -= 1
        return [key]

    tasks = [
        asyncio.create_task(cache.read((key,), lambda: 1, lambda key=key: builder(key)))
        for key in counts
    ]
    for _ in range(200):
        if peak >= 2:
            break
        await asyncio.sleep(0)
    assert peak == 2
    release.set()
    results = await asyncio.gather(*tasks)

    assert peak <= 2
    assert results == [['a'], ['b'], ['c'], ['d']]
    assert counts == {'a': 1, 'b': 1, 'c': 1, 'd': 1}


async def test_version_probe_failure_propagates_without_cached_fallback():
    cache = VersionedNewsCache()
    calls = []
    state = {'fail': False}

    def version_reader():
        if state['fail']:
            raise RuntimeError('version probe failed')
        return 4

    async def builder():
        calls.append('build')
        return {'events': [42]}

    assert await cache.read(('k',), version_reader, builder) == {'events': [42]}
    state['fail'] = True
    with pytest.raises(RuntimeError):
        await cache.read(('k',), version_reader, builder)

    # 之前的缓存条目仍在，且探测恢复后可命中，不会因失败被清空或标成新版本。
    assert len(cache) == 1
    state['fail'] = False
    assert await cache.read(('k',), version_reader, builder) == {'events': [42]}
    assert calls == ['build']


async def test_builder_failure_is_not_cached_and_can_retry():
    cache = VersionedNewsCache()
    calls = []
    fail = {'value': True}

    async def builder():
        calls.append('build')
        if fail['value']:
            raise ValueError('builder failed')
        return {'events': []}

    with pytest.raises(ValueError):
        await cache.read(('k',), lambda: 1, builder)
    assert len(cache) == 0

    fail['value'] = False
    assert await cache.read(('k',), lambda: 1, builder) == {'events': []}
    assert calls == ['build', 'build']
    assert await cache.read(('k',), lambda: 1, builder) == {'events': []}
    assert calls == ['build', 'build']
    assert len(cache) == 1


async def test_cancel_drains_accepted_builder_then_propagates_and_reuses_lock():
    cache = VersionedNewsCache()
    started = asyncio.Event()
    release = asyncio.Event()
    state = {'finished': False, 'builds': 0}

    async def slow_builder():
        state['builds'] += 1
        started.set()
        await release.wait()
        state['finished'] = True
        return {'events': [1]}

    task = asyncio.create_task(cache.read(('AAPL',), lambda: 1, slow_builder))
    await asyncio.wait_for(started.wait(), timeout=5)
    task.cancel()
    for _ in range(20):
        await asyncio.sleep(0)
    # 已接受的 builder 还在跑，所以取消先不传播。
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert state['finished'] is True
    assert len(cache) == 0
    assert len(cache._locks) == 0

    async def fast_builder():
        state['builds'] += 1
        return {'events': [2]}

    assert await cache.read(('AAPL',), lambda: 1, fast_builder) == {'events': [2]}
    assert state['builds'] == 2
    assert len(cache) == 1


async def test_version_reader_runs_in_worker_with_own_connection(db_path):
    cache = VersionedNewsCache()
    factory = RecordingFactory(db_path)
    main_thread = threading.get_ident()
    calls = []
    payload = {'value': 1}

    async def builder():
        calls.append(payload['value'])
        return {'value': payload['value']}

    reader = lambda: read_news_generation(factory)

    assert await cache.read(('AAPL',), reader, builder) == {'value': 1}
    assert factory.thread_ids and all(ident != main_thread for ident in factory.thread_ids)
    assert len(factory.closed) == len(factory.created) == 1

    conn = sqlite3.connect(db_path)
    try:
        add_item(conn, ident='fresh', payload='{"title":"new"}')
        conn.commit()
    finally:
        conn.close()

    payload['value'] = 2
    assert await cache.read(('AAPL',), reader, builder) == {'value': 2}
    assert calls == [1, 2]
    assert len(factory.closed) == len(factory.created)

    assert await cache.read(('AAPL',), reader, builder) == {'value': 2}
    assert calls == [1, 2]
    assert len(factory.closed) == len(factory.created)


@pytest.mark.parametrize('bad', [0, -1, 65, 1.5, '8', True, False, None])
def test_max_entries_validation(bad):
    with pytest.raises(ValueError):
        VersionedNewsCache(bad)


async def test_read_validates_callbacks():
    cache = VersionedNewsCache()
    with pytest.raises(TypeError):
        await cache.read(('k',), None, lambda: asyncio.sleep(0))
    with pytest.raises(TypeError):
        await cache.read(('k',), lambda: 1, None)
    assert len(cache) == 0
