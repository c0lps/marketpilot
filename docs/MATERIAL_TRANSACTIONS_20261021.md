# 手工材料原子保存与旧正文完整版本（2026-10-21）

## 背景


- 两个并发 `add_material` 都返回 `saved`，事件 B 却配到文档 A，读取时文档不可用；
- 文档插入触发 SQL 失败后，事件已落库成为孤儿；
- 1358 字旧正文只在 `news_revisions` 里留下 500 字摘录，旧版本无法还原。

## 设计

1. `Store.save_news_material(item,document,updated)`：单连接、`BEGIN IMMEDIATE` 先于任何读取，
   在同一事务内写旧版本、事件、新文档；失败整体回滚。跨 Store 实例由 SQLite 写锁串行化。
2. 旧版本沿用既有 `news_revisions` 格式（opaque JSON），把旧事件整份 payload 原样存入，
   并附加 `material_document`（旧正文全文、原 hash、原 title/url/retrieved_at）。
   旧文档缺失或指纹不符时不补造，只写 `material_document_missing` 标记。
3. 只有语义字段（content_hash/event_id/title/url/scope/source_id/source_primary/user_material）
   变化才记版本；仅 `retrieved_at/last_seen` 或别名元数据变化不记版本。
4. `NewsIntelligence.documents()` 当前缓存指纹不符时，回查 `store.news_revisions(id)`（最多 20 条），
   只返回通过既有 `document_matches` 的旧 `material_document`，保留原 `retrieved_at` 与用户摘录 scope。
   仍无有效旧正文则维持 `unavailable`，不回抓网页、不据 500 字摘录重建。
5. 事务提交后才做有界的既有 20/90 天版本归档维护；归档失败不回写已提交的保存结果。

## 检查点（实现前，2026-10-21T01:52Z）

- 已完成：核对 cwd、读取简报与复现证据；复制种子到 `tests/test_material_transactions.py`（内容未改）。
- 待完成：`storage.py` 原子写方法、`news_intelligence.py` 接入与旧版本回退、定向测试、本文件结果段。
- 实现前独立基线为6失败/1通过；缺少旧全文时不补造的用例沿用原有安全行为。新增档案用例也已保留失败证据。

## 定向验收结果（2026-10-21T01:57Z）

- 改动路径（仅简报授权 4 项）：
  - `backend/marketpilot/storage.py`：新增 `save_news_material` 与材料校验/旧文档指纹校验辅助函数；唯一删除行是 import 行（加 `hashlib`）。
  - `backend/marketpilot/news_intelligence.py`：`add_material` 改为一次原子调用；`documents` 增加旧版本回退（仅两处）。
  - `tests/test_material_transactions.py`：由提供的种子逐字复制（7 例），另新增 1 例「旧版本正文被篡改不得暴露」。
  - `docs/MATERIAL_TRANSACTIONS_20261021.md`：本文件。
- 定向命令：`.venv/bin/python -m pytest tests/test_material_transactions.py tests/test_social_material.py tests/test_news_documents.py tests/test_observation_archives.py -q`
  结果：**103 passed**（新增 8 + 既有 95 中的定向子集；基线全量 95 passed 未改旧测试）。
- 种子用例逐项通过，证明：新保存文档写失败无孤儿事件/版本；编辑失败整体回滚（事件、正文、版本都不变）；
  1358 字旧正文完整进入 `material_document` 且旧事件可按原指纹读出（保留原 `retrieved_at`）；
  仅标题变化也记版本、同内容别名重存不加版本；两个独立 Store 被 SQLite 写锁串行化且最终事件/文档成对；
  旧版本无全文时不补造不回抓（`unavailable`）、被篡改的旧正文不暴露；既有 gzip 归档/恢复保留旧全文。
- 未做：新 schema/表/键命名空间（复查建表清单与基类一致）、快照与用量写入、外部抓取、模型调用、服务重载、Git、子代理。
- 环境说明：`data/cache.sqlite3`、`logs/server.log` 的更新来自本批次开始前 01:39:49Z 已运行的本地服务（PID 73763，127.0.0.1:8787），非本批次写入；未重启该服务。
- 待 Codex：全量套件与独立 API 验收。

## Codex 独立验收与部署

DSH在30步内正常completed，未触发检查点错误。主体8项回归通过后，独立发现一项兼容缺口：旧摘录链接带utm追踪参数、标题含多余空格时，原文档校验原本认可它，但新归档校验只比原始URL，导致新改稿仍可能丢掉有效的旧全文。新增反例先失败，再按原有URL/标题等价规则修正，保留原始旧正文及retrieved_at；此规范化仅用于指纹匹配，没有扩大抓取权限。最终该专题9项回归通过。

最终`.venv/bin/python -m pytest tests -q`：**1149 passed，23条既有lxml提示，51.70秒**。实际FastAPI/ASGI路由＋临时Store验证：SQL触发器故障返回500且孤立事件0；解除故障后保存/修改均200、ID保持、当前正文与事件hash匹配；旧事件可读回1768字符全文及原始retrieved_at。外部HTTP/模型调用均0，业务用量/任务快照均0。未在生产库注入测试材料。

AST对照证明所有原Store方法逐一未变，未新增schema或修改已有ingest/归档/恢复；NewsIntelligence仅改add_material/documents。既有模型提示、预算、URL准入、事件身份、股票归属、抓取与定价均未改动。本批无前端变更，因此未重复前端构建。

托管launcher重载完成，health=ok、paper_orders_enabled=false。原32份历史payload、30个归档hash保持；业务用量15、任务16/active0、归档操作0、业务预算未配置及有效自动状态budget_paused保持。

## 使用与已知限制

页面仍使用原“保存摘录”入口，无需额外操作。从本次升级后发生的改稿开始，合法旧全文随原事件版本存入既有news_revisions，延续20条/90天的归档策略；正文尚存在且指纹有效的旧缓存也能在后续改稿时完整保留。归档/恢复已验证包含完整material_document。读旧快照时只在当前缓存或最近20个热版本中找能匹配原事件的正文，不会自动恢复冷归档或回抓网页。

升级前已经只有500字摘要的记录无法凭空补回全文。请求被取消或客户端没收到回执，也不等同于取消后台SQLite事务；事务仍应全部提交或回滚。同内容重试不会重复制造版本。没有把本批描述为PIT财报历史重建或实时社交采集。

## 余额与费用

首次余额记录过期，原生插件面板可回退缓存，未据此启动模型。之后在已有Chrome登录会话中刷新官方`platform.deepseek.com/usage`，2026-10-21T01:49:53Z读到充值¥42.50、赠送¥33.42，保守只按充值余额¥42.50预检，并恢复原标签页；没有读取凭据、充值或修改账户权限。无需用户再次手填该次余额。



