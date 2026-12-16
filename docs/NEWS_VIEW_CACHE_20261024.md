# 新闻视图版本号与进程缓存（阶段记录）2026-10-24

## 结论

新增独立模块 `backend/marketpilot/news_view_cache.py`，为新闻完整扫描结果提供
**SQLite 新闻表变更版本号 + 进程内有限缓存**。本批只交付模块、测试和本记录，
**尚未接线**到 `NewsIntelligence` / 候选读取器，生产读取路径本次未改变；未做全量
回归、未构建、未部署、未重启服务。

## 范围与契约

- `init_news_generation(db)`：在调用方已打开的连接/事务内建
  `news_intelligence_generation(id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)`
  与初始行 `(1,0)`；为 `news_intelligence_items` 的 AFTER INSERT/UPDATE/DELETE 各建
  一个 `IF NOT EXISTS` 触发器，执行 `UPDATE ... SET version=version+1 WHERE id=1`。
  不 commit、不 close、不改 pragma、不读写新闻行；重复调用幂等——版本不重置、触发器
  不重复。新闻行变更与版本自增在同一 SQLite 事务内，回滚一起回滚。不用时间、`MAX`、
  `count` 推断变更。
- `read_news_generation(connect)`：`connect` 是零参连接工厂，由本函数新建并保证
  `close`。缺行、非非负整数（排除 `bool`）抛 `ValueError`；打开/查询异常原样传播，
  不猜 0、不写库、不回退旧缓存。
- `VersionedNewsCache(max_entries=8)`：`max_entries` 只接受非 `bool` 的 `int`，
  范围 `1..64`。`read(key, version_reader, builder)`：
  - 先 `await asyncio.to_thread(version_reader)`；**探测失败直接抛错，绝不返回已有
    缓存**。
  - 同 key 经既有 `KeyedLocks` 合并，版本相同则 LRU 移末并返回 `deepcopy`。
  - 版本不同才冷构建，冷构建共享本实例独立的 `Semaphore(2)`；`builder` 经既有
    `drain_accepted` 执行，取消时先等已接受的工作结束，再抛 `CancelledError`，且不写
    缓存、锁可复用。
  - 正常完成才保存 `deepcopy(data)`，条目记的是**构建前**探测到的版本号；builder
    期间新闻版本变化只会导致下次保守重建，不会把旧数据标成新版本。超容量逐出最旧项，
    返回独立副本。空数组等假值结果照常缓存。
  - 无 TTL、无跨进程缓存、无网络/模型调用、无存储写入；`max_entries=8` 与
    `Semaphore(2)` 为模块常量行为。
- 缓存只装原始 merged 视图（调用方本次范围内最多 120 事件）；来源健康、收藏/跟踪、
  报告标签与 `served_at` 仍由外部逐次计算。调用方须把 symbol、terms、excluded、
  Yahoo 公司别名、underlying 等纳入 key，任何匹配规则改动用新 key。

## 验证

- 单元测试：`tests/test_news_view_cache.py`，使用临时真实 SQLite 与纯 asyncio，
  覆盖：insert/update/delete/INSERT OR REPLACE 增版本；回滚不改版本与新闻行；无关
  cache 表写入不改版本；重复初始化保持版本且触发器不重复；新闻正文/first_seen/
  published 不被改动；`read_news_generation` 自建并关闭连接、在 worker 线程新建连接、
  缺行/缺失表/非法版本拒绝；缓存复用与版本变化重建、key 变化重建、冷/热返回
  mutation 隔离、空数组可缓存、LRU（命中移末 + 逐出最旧）、同 key 并发仅构建一次、
  不同 key 冷构建峰值不超过 2、版本探测失败不返回缓存、builder 失败不缓存且可重试、
  取消后先 drain 已接受 builder 再传播且不缓存/锁可复用；`max_entries` 与回调参数校验。
- 运行方式（仅记录，本批只跑一次）：
  `.venv/bin/python -m pytest tests/test_news_view_cache.py -q`
- 运行结果：见下方"测试结果"。

## 测试结果

DSH首轮30通过、2项连接计数断言失败；在20步检查点停止。Codex完成剩余计数断言修正及实际接线，61项模块/覆盖/接线针对性检查通过，完整1766项后端通过。没有重派该检查点任务。

## 未做与限制

- 未接线：`NewsIntelligence` 仍需在写新闻的事务里调用 `init_news_generation`，并把
  `read_news_generation` 包成 `version_reader`（内部新建/关闭连接），再以
  120 事件 merged 视图为 `builder`；这些改动属于 Codex 接线批次。
- 未做全量测试、前端构建、真实服务验证、部署或重启；未调用任何付费业务或生产模型。
- 版本号在单条语句修改多行时按行自增（只保证单调不减），不是"每语句 +1"的计数；
  调用方只应把版本当作失效标记，不要当作变更行数或事件数使用。
- 缓存是进程内的；多进程/重启后为空，只是回到完整扫描，不返回过期结果。条目只在
  同 key 同版本命中，key 粒度由调用方保证，key 过粗会共享不该共享的匹配上下文。
- SQLite 触发器 `IF NOT EXISTS` 不会升级已存在但定义不同的同名触发器；本次为全新
  对象，无升级场景。

## Codex完成接线与部署

以上正文保留DSH叶子模块交付时的阶段范围；现在已在Store初始化/读取及NewsIntelligence接线并托管重载，最终范围、冷/热对照、失效与元数据验收及实际限制以[完整验收](NEWS_CANDIDATE_SCOPE_20261024.md)为准。
