"""新闻视图的版本号与进程内有限缓存。

本模块只服务一个目标：重复读取同一匹配上下文下的原始 merged 新闻视图时，避免每次都
完整扫描 ``news_intelligence_items``。它不做匹配、不组装来源健康/收藏/报告标签/
``served_at``，也不写入任何新闻数据。

- ``news_intelligence_generation`` 只有一行 ``id=1``，由新闻表上的 AFTER
  INSERT/UPDATE/DELETE 触发器在同一条 SQLite 事务里自增；新闻行变更回滚时版本号
  一起回滚，反复初始化不重置。
- ``read_news_generation`` 自建并关闭连接读取版本，错误原样传播，不用时间、
  ``MAX``、``count`` 猜测变更，也不把读不到当成 0。
- ``VersionedNewsCache`` 按 ``(key)`` 与 ``version`` 缓存 builder 返回的原始结果：
  LRU 最多 8（可配 1..64）项、存/取都做 ``deepcopy``、不同 key 的本地冷构建共享
  一个 ``Semaphore(2)``、同一个 key 用 ``KeyedLocks`` 合并为一次构建、取消后先用
  ``drain_accepted`` 等已接受的 builder 结束再传播 ``CancelledError``。
- 缓存条目只保存探测到的版本号与原始数据。builder 执行期间新闻版本发生变化时，
  条目仍是旧版本号，下一次读取会保守重建，不会把旧数据标成新版本。
"""
import asyncio
import copy
import sqlite3
from collections import OrderedDict

from .accepted_work import drain_accepted
from .keyed_locks import KeyedLocks

MAX_ENTRIES_LIMIT = 64
COLD_BUILD_LIMIT = 2

_TABLE_SQL = (
    'CREATE TABLE IF NOT EXISTS news_intelligence_generation ('
    'id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)'
)
_ROW_SQL = (
    'INSERT OR IGNORE INTO news_intelligence_generation (id, version) VALUES (1, 0)'
)
_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS news_intelligence_items_{op}_generation
AFTER {op} ON news_intelligence_items
BEGIN
    UPDATE news_intelligence_generation SET version = version + 1 WHERE id = 1;
END
"""


def init_news_generation(db):
    """在调用方现有连接/事务里建立版本行与三个新闻表触发器。

    只执行 CREATE TABLE / INSERT OR IGNORE / CREATE TRIGGER IF NOT EXISTS，不
    commit、不 close、不改 pragma、不读写新闻数据。重复调用幂等：版本不重置，
    触发器不重复创建；任何一步失败都由调用方事务决定回滚。
    """
    if not hasattr(db, 'execute'):
        raise TypeError('db must be an open sqlite3 connection')
    db.execute(_TABLE_SQL)
    db.execute(_ROW_SQL)
    for op in ('INSERT', 'UPDATE', 'DELETE'):
        db.execute(_TRIGGER_SQL.format(op=op))


def read_news_generation(connect):
    """用新连接读取当前新闻版本，读完一定关闭。

    ``connect`` 是零参同步工厂（例如 ``lambda: sqlite3.connect(path)``），
    由本函数创建并拥有连接。缺少版本行、版本不是非负整数（排除 ``bool``）时
    抛 ``ValueError``；打开或查询失败的原异常直接传播，不回退为 0 或旧值。
    """
    if not callable(connect):
        raise TypeError('connect must be a zero-argument sqlite3 connection factory')
    conn = connect()
    try:
        row = conn.execute(
            'SELECT version FROM news_intelligence_generation WHERE id = 1'
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError('news generation row is missing')
    version = row[0]
    if not isinstance(version, int) or isinstance(version, bool) or version < 0:
        raise ValueError(f'invalid news generation version: {version!r}')
    return version


class VersionedNewsCache:
    """进程内、按匹配上下文 key 与新闻版本号失效的原始结果缓存。"""

    def __init__(self, max_entries=8):
        if (
            not isinstance(max_entries, int)
            or isinstance(max_entries, bool)
            or not 1 <= max_entries <= MAX_ENTRIES_LIMIT
        ):
            raise ValueError(
                f'max_entries must be an int in 1..{MAX_ENTRIES_LIMIT}'
            )
        self._max_entries = max_entries
        self._entries = OrderedDict()
        self._locks = KeyedLocks()
        self._cold = asyncio.Semaphore(COLD_BUILD_LIMIT)

    def __len__(self):
        return len(self._entries)

    @property
    def max_entries(self):
        return self._max_entries

    async def read(self, key, version_reader, builder):
        """返回该 key 在当前新闻版本下的原始结果。

        ``key`` 是不可变的匹配上下文；``version_reader`` 是零参同步回调（在 worker
        线程执行，SQLite 场景必须自己在内部创建/关闭连接）；``builder`` 是零参
        async 回调。同 key 并发共享一次版本探测与构建。版本探测失败直接抛错，
        不返回已有缓存；builder 失败/被取消不写缓存。
        """
        if not callable(version_reader):
            raise TypeError('version_reader must be callable')
        if not callable(builder):
            raise TypeError('builder must be callable')
        async with self._locks.hold(key):
            version = await asyncio.to_thread(version_reader)
            cached = self._entries.get(key)
            if cached is not None and cached[0] == version:
                self._entries.move_to_end(key)
                return copy.deepcopy(cached[1])
            # 冷构建独立限流：只限制本进程内的本地构建，不跨进程共享。
            async with self._cold:
                data, interrupted = await drain_accepted(builder())
            if interrupted:
                raise asyncio.CancelledError
            # 保存探测到的版本号；builder 期间版本变化时下一次读取会保守重建。
            self._entries[key] = (version, copy.deepcopy(data))
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
            return copy.deepcopy(data)
