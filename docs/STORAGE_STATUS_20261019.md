# 存储与归档状态（2026-10-19）

本批新增只读的“存储与归档状态”诊断入口：后端 `GET /api/storage-status`、前端研究与回测页默认折叠面板、离线交互检查脚本。目的只是让本机磁盘、固定数据库/导出文件与归档清单的状态可核验，不改变归档格式、留存策略或正常保存路径。

## 已实施

1. **NULL/未知归档状态不再被漏判。** 原 SQL `state!='completed'` 在 `state IS NULL` 时结果为 NULL，行被过滤，诊断会误报 `pending_operations=0`/`status=ok`。现在统一使用 `state IS NULL OR state!='completed'`，并把既非 `pending` 也非 `completed` 的状态单独统计为 `unknown_state_operations`，计入待同步并输出 `archive_operations_unknown_state` 告警。同步修正的过滤位置：
   - `backend/marketpilot/storage_status.py`（诊断查询）
   - `backend/marketpilot/storage.py`（`export()` 导出阻断、`archive_operations(pending_only=True)`）
   - `backend/marketpilot/observation_archives.py`（`read_operations` CLI 只读预览的计数与列表）
2. **created_at 为 BLOB/不可解析时只降级时间。** 待同步数量仍按实际行数统计，`oldest_pending_at` 为 null 并附加 `archive_pending_timestamp_unknown` 告警，不再把整段诊断降为不可用。
3. **前端面板** `frontend/src/components/StorageStatus.tsx` + `storageStatus.css`，在 `ResearchDesk.tsx` 中位于费用记录之后、默认折叠：
   - 只有展开时 `useApi('/storage-status',60000)`；折叠时请求路径为 `null`，不订阅、不轮询，关闭时取消订阅（由既有 `useApi` 清理逻辑执行 abort）。
   - 显示磁盘可用、固定 DB/导出文件逻辑大小、归档分类条目数与大小、待同步操作数、状态未知数、最早待同步时点。
   - 未知值显示 `—`；真实 0 显示 `0`；扫描不完整时明确写“已统计下限”；读取失败保留上次结果并注明时点与“不代表当前健康”。
   - 低容量阈值（1 GiB 或 5%）仅作诊断提示，不自动清理、压缩、删除或停机。
4. **离线交互检查** `scripts/check_storage_status.cjs`：用本地 TypeScript 转译真实 TSX，stub React/`useApi`/图标，不请求后端、不调用模型。覆盖折叠不订阅、展开订阅 60 秒、关闭取消订阅、unknown 与 0 的区分、partial 下限、pending/未知状态与低容量文案、失败保留上次结果。
5. **文档**：本文件、`README.md`、`docs/ACCEPTANCE.md`、`docs/CURRENT_SCHEME_REVIEW.md` 诚实更新。

## 验证（本批实测）

- 针对性测试：`.venv/bin/python -m pytest tests/test_storage_status.py tests/test_observation_archives.py -q` → 39 passed。
- 新增回归：NULL/未知状态计入待同步并告警；不可解析 created_at 只降级时间；NULL 状态阻断 Parquet 导出并出现在 `read_operations` 预览；原 lifespan 夹具改为不进入 lifespan 的 `TestClient`，仍断言 I/O 在工作线程且不在事件循环内。
- 离线交互检查：`node scripts/check_storage_status.cjs` → PASS。
- 完整后端测试：`.venv/bin/python -m pytest tests -q` → 678 passed，23 项既有 lxml 提示。
- 前端构建：`npm --prefix frontend run build` → exit 0（tsc -b + dist 构建完成）。
- DSH 实施阶段未部署、未重启服务，未调用业务模型；实施本身使用了 DSH Flash。Codex 上线结果见下节。

## DSH 退出前检查点（历史阶段）

- 已完成：后端 NULL/未知状态修复与回归、前端面板与 CSS、ResearchDesk 接入、离线交互检查、本文件与 README/ACCEPTANCE/SCHEME_REVIEW 更新。
- 已完成：完整 `pytest tests -q`（678 passed）与 `npm --prefix frontend run build`（exit 0）。
- 未完成/不在本批：部署、浏览器实测、真实 data 目录容量统计、归档正文完整性校验、自动清理策略。
- 下一步：交由 Codex 独立验收与部署。

## Codex 独立验收与上线


执行前另修复了 DSH 本机个性化提示词中的不受支持 `{{cwd}}` 变量：两处 suffix 改为使用会话工作目录并先核对 pwd，原文件私密备份、YAML 语法检查通过。旧会话缓存仍报错，新会话已实际执行；不把仅写入配置当作运行成功。没有修改模型凭据、审批策略或访问权限。

重载 MarketPilot 前确认任务 active=0；通过现有托管启动器 stop/start，服务正常，新接口返回 ok，pending=0、unknown_state=0。现场清单为观察归档 1 个、新闻版本 20 个，共 1,334,760 逻辑字节；旧观察归档无 manifest 保持原样。首次只读 HTTP 请求约 4.77ms，随后 8 个并发缓存请求均共享同一 observed_at，最慢约 49.54ms。这是本机小样本，不代表持续 SLA 或 Flash 端到端提速。

真实页面默认折叠、展开及关闭后再展开通过；1280px 和 390px 视口下 documentWidth 均等于视口宽度，390px 的面板宽度 366px；控制台错误 0，临时视口已恢复。32 份 news_impact／mtf_backtest／workspace_task 原 payload 哈希、21 个原归档文件哈希、15 条业务模型用量和 16 条历史任务保持不变。业务日金额仍未配置、自动快析开关不变且有效状态为 budget_paused；用户对 DSH 实施的不限额授权没有改成业务自动模型预算。


## 边界（不要误读）

- 只读扫描**不是** data 目录递归总容量：范围仅固定数据库/导出文件与 `archives/` 直接子文件，不含缓存、运行环境、子目录，字节为逻辑大小而非磁盘实际占用。
- **不是**归档正文完整性校验：不打开 gzip、不读 DuckDB、不计算内容 hash。无 manifest 的旧归档只表示缺少校验记录，**不代表损坏**；有 manifest 也不表示正文已校验。
- **不是**磁盘清理或压缩功能，也不宣称 Flash 响应提速或磁盘占用减少。
- pending/未知计数来自本机 SQLite 只读快照，缓存 30 秒；30 秒内的重复请求共享同一结果。

## 复现命令

```bash
cd marketpilot
.venv/bin/python -m pytest tests/test_storage_status.py tests/test_observation_archives.py -q
node scripts/check_storage_status.cjs
npm --prefix frontend run build
```
