# 快速更新断连修复（2026-10-27）

## 结论

新闻快析任务的长轮询（`GET /api/intelligence-job/{id}/updates`）现在会在客户端断开时立即结束本次等待：返回 499、取消并收尾本次 waiter 与 disconnect monitor，且**不会取消模型 worker**。若结果在断开被观察到之前已完成，仍优先返回 200。

## 修复内容

- 路由 `intelligence_job_updates` 不再自行轮询：每次请求构造独立的 `wait_for_update` factory，交给 `request_lifetime.serve_until_disconnect`。
- `serve_until_disconnect` 监听 `http.disconnect`，取消并 drain 本次 factory，返回 499；已完成结果优先。
- `updates` 服务不可用时立即 503；job 不存在（含 `event_ids` 非 list）时 404，与旧 GET 校验一致。
- 等待语义仍由 `QuickUpdates.wait` 提供：投影只含固定轻量字段（不含 `result`/`evidence`/`event_ids`），共享 `asyncio.Event` 在 `notify()` 时先替换再 set，避免 waiter 漏唤醒；单请求取消不影响其它 waiter 或共享事件。
- 全程不触碰模型取消接口；模型 worker 的生命周期仍由任务自身管理。

## 覆盖场景

新测试 `tests/test_quick_updates_disconnect.py` 走真实 app ASGI（含路由、校验与 local-origin 中间件），用事件而非 sleep 控制断连：

1. 等待中断连：499、本次 active waiter 归零、读取次数停止增长、模型 worker 仍运行。
2. 两个请求等同一 job：断开一个后另一个仍等待；`status=completed` + `notify()` 后另一请求返回 200、`changed=true`、revision 正确，且响应不含 `result`/`evidence`/`event_ids`；worker 未被取消。
3. 客户端已断开（`Gone`）时不调用 job 读取；`wait=0` 仍返回快照合同（`changed=false`）。
4. 未知 job 保持 404。
5. `quick_updates` 缺失保持 503。
6. 父请求取消：waiter 与 monitor 清理完成，无 asyncio 任务泄漏，模型 worker 未被取消；重复 cancel 也安全。

## 实测前后

同一断连脚本的初始两次实际运行（无网络、模型 worker 均继续运行）：

| 阶段 | 等待结束耗时 | job lookup 次数 | HTTP 状态 |
| --- | --- | --- | --- |
| 修复前 `before.json` | 10001.416 ms | 3 | 200 |
| 修复后 `after.json` | 0.386 ms | 1 | 499 |

最终 `after.json` 由 Codex 用同一脚本复跑回填；本文件不预填复跑数字。

## 验证状态（如实）

- DSH 本批**未执行** pytest、ASGI 脚本或任何测试命令；本包只交付测试与本文档。
- 原有 `tests/test_quick_updates.py` 的 10 项由 Codex 验证通过。
- 新测试文件与全项目 `pytest` 由 Codex 执行验收；测试复用 `test_reference_disconnect` 的 `Channel`/`Recorder`/`_scope`/`assert_clean`/`Gone`，已确认同一项目内可导入。

## 非目标

- 这不是模型或 Flash 推理速度的改善；属于请求生命周期与等待/唤醒机制修复，不改变分析质量与模型耗时。
- 不涉及网络、凭据、前端或数据源行为变化。

## 文件

- `tests/test_quick_updates_disconnect.py`（新增回归）
- `docs/QUICK_DISCONNECT_20261027.md`（本文）

## Codex验收与上线（2026-10-27）

- 相关16项测试通过（旧10项+新增6项）；全后端 **1977 passed，35条已有警告，56.73秒**。前端`check_quick_progress.cjs`通过：首次wait=0、游标长轮询、终态停止读取、错误和股票/任务归属合同保持。未改UI，未重复前端构建。
- 同一独立ASGI脚本最终复测：**0.401ms、1次lookup、499**，本连接waiter清理为0，独立模型worker继续运行。初始after.json的0.386ms保留，最终结果为after-final.json；这只是受控单例的断连清理测量，不是网络SLA或Flash生成时间。
- 双连接、已断连、父请求反复取消、404/503及结果投影均由真实FastAPI+middleware测试验证。生产断连时共享模型仍运行的情景未用付费任务重跑；业务模型新增调用0。
- MarketPilot托管服务已正常重载（PID4792→32995），health=ok。生产已有TSLA已完成快析的legacy与updates?wait=0投影一致，revision正确，未泄漏正文；未知job404及非法wait422通过。磁盘路由SHA与验收回执已保存。
- 原生产模型记录15条、任务16/active0、预算未设、自动快析budget_paused；原32份快照、34份归档、archive_operations0保持。request_lifetime.py、quick_updates.py及前端源文件未改。

### DSH完整交付与费用记录



