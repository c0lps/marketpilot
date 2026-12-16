# TradingView 报价并发合并（2026-10-19）

实现范围：`backend/marketpilot/adapters/tradingview_quote.py` 内部合并并发报价请求。
Service 接口、`parse_quote` 字段与时间/延迟/盘前盘后语义、fallback/预算/TTL 均未改动。

## 协议依据

  4 只 `AAPL/NVDA/SPY/BRK.B` 一次 HTTP 200 返回 `NASDAQ/NYSE/AMEX` 4 行，`totalCount=4`，20 列，`delayed_streaming_900`。
- 请求体使用 `filter2` 的 `or` 操作数（`left=name, operation=equal`），`range=[0,20*批内代码数]`；
  单代码批次仍使用原有 `filter` 请求体。未使用/猜测 `in`、`in_range`。
- DSH 实施只使用 `httpx.MockTransport` + mock cookie。Codex 另行执行匿名公开协议和重载后的本机只读 HTTP 验收，结果见下文；不据此声称实时数据授权。

## 行为设计

- 10ms 合并窗口（`MERGE_WINDOW`）；每批最多 20 个 unique ticker；并发 HTTP 由可注入的 `semaphore`（默认 3）约束。
- 每个 unique ticker 一个共享 `_Entry` future 与引用计数。窗口内重复代码合并；已进入 inflight 的晚到调用同样复用该 entry。
- 每调用在 `await asyncio.shield(entry.future)` 后 `deepcopy` 结果，彼此修改互不影响。
- 总跟踪 unique 上限 256（pending+inflight）。满额立即返回 unavailable，不创建无界 task。
- 单个短期 flush task 每 10ms 取走有限批；队列空时自然退出，不常驻空转。多个批次由 semaphore 限制。
- 调用方取消只传播 `CancelledError`，不取消共享 future；一批内所有引用归零时才取消 HTTP/排队 task。
- 未提交且引用归零的 entry 直接从队列移除，不消耗请求；最后一名同代码调用取消后，新调用可重新排队。
  清理按对象 identity 校验，不会误删同代码的新 entry。
- 获取 semaphore 后再次校验 60s cooldown，再读一次 cookie（`to_thread`）、发一次 HTTP。
  429 在释放 semaphore 之前设置 cooldown，排队批次不再发请求。
- 非 200 / 连接错误 / JSON 或结构错误：整批返回 unavailable。
- 坏行局部隔离（无 `s`、无 `d`、非法 price 只影响对应代码）；未返回的代码返回 unavailable。
  `totalCount > 返回行数` 视为分页截断，整批保守 unavailable，交由 Service 既有 fallback，不做额外分页或重试。
- 交易所优先级保持 `NASDAQ > NYSE > AMEX > CBOE`，OTC 不接受；dotted ticker（如 `BRK.B`）按 `s` 的代码段精确匹配。
- `close` 幂等：先置 `closed`，settle 所有 pending/inflight 等待者为 unavailable，取消并 await flush/batch task，
  清空状态，最后关闭 client；`closed` 后 `quote` 立即 unavailable 且无 IO。
- cookie 只存在于批任务局部变量，`finally` 清理；不写入 adapter/client 默认 headers、日志、异常或回执。
  redirect 关闭与固定主机保持不变。
- `_run_batch` 最外层兜底：`CancelledError` 原样传播（取消语义不变）；其余 `Exception`（如 cookie reader
  的 `OSError`、未预期 transport 异常）以通用 `CONNECTION_REASON` settle 该批所有剩余 Future，并通过
  `finally` 清理 cookie/header。异常文本不进任何结果，也不捕获 `BaseException`。

## 验证

```
.venv/bin/python -m pytest tests/test_tradingview_quote.py tests/test_quote_degradation.py tests/test_tradingview_batching.py -q
# 39 passed（最终独立复验）
```

新增 `tests/test_tradingview_batching.py` 覆盖：10 代码一次 HTTP/一次 cookie 读取、重复与晚到同代码去重及返回值隔离、
NYSE/AMEX/dotted/优先级、21 代码按 20 分组且 range 不截断、缺失/坏行不污染合法代码、坏 JSON/结构/非 200、
`totalCount` 截断、429 冷却与排队批次零第二请求、单取消存活同/异代码、全部取消真的取消 HTTP 并可重新排队、
256 上限、close 在窗口/HTTP 中/等 semaphore 三阶段与幂等及关闭后无 IO、认证标记与 cookie 不泄漏。

## 已知限制

- 合并只发生在单进程单 adapter 实例内；多个进程各自合并。
- 首批合并窗口约 10ms；当前 flush 每批再次等待该窗口，超过 20 个代码时等待可叠加，另有 semaphore 排队时间。单只查询会有额外等待；不保证真实供应商或整站持续提速。
- 批次内某代码被取消但同批仍有其他等待者时，不会为省流量拆分请求。
- `totalCount` 截断采取整批 unavailable 的保守策略，可能放弃仍完整返回的代码。

上述新增测试使用隔离 mock；完整独立验收与样本限制如下。


## Codex 独立验收与已部署状态

DSH Flash/Low 实现，Codex 设计与独立验收。首批全量 720 项通过后，Codex 发现新的明确反例：cookie reader 抛 OSError 时 worker 已结束，但 Future 与 entry 残留，调用只能等外层超时。DSH 定点修复外层异常结算并新增两项故障回归。修复批次在 10 步费用检查点结束，未完成最终汇报和全量回归；Codex 据实际产物接手验证与文档，没有重派原任务。异常正文不进入报价，取消仍原样传播。

最终相关测试 **39 passed**；完整 `.venv/bin/python -m pytest tests -q` **722 passed，23 条既有 lxml 警告，25.40s**。新增 18 项测试。Codex 另外用事件控制验证：旧批次结束不误删同代码新 entry，全部重复／不同代码引用取消会实际取消 HTTP，原 cookie-reader 反例立即返回安全 unavailable。`parse_quote` 与 `session_cookies` AST 和改前完全一致。

同一冻结报价样本、固定每次上游 80ms 的 MockTransport，对新旧各交替运行 5 次；去除 retrieved_at 后每个完整回执相同：

| 并发股票数 | 改前 HTTP／cookie 读取 | 改后 HTTP／cookie 读取 | 改前整批中位 ms | 改后整批中位 ms |
|---|---|---|---:|---:|
| 1 | 1／1 | 1／1 | 81.591 | 92.896 |
| 10 | 10／10 | 1／1 | 328.315 | 93.553 |
| 21 | 21／21 | 2／2 | 574.580 | 103.850 |

10 代码样本请求数减少 90%，合成耗时减少约 71.5%；单代码多约 11.3ms。另一组经过实际 `Service.quote_rows`、每次新建临时 SQLite、真实本机 TCP 连接的 10 代码合成对照各交替 3 次：中位 **358.862→163.989ms（约 54.3%）**，请求与 cookie 读取均 **10→1**。它们说明在给定延迟和并发下合并有效，不是实际市场链路、Flash 模型或长期 SLA 的节省比例。

匿名真实新适配器验收：AAPL／SPY／BRK.B 一次 HTTP 返回 3 个 ok，分别 NASDAQ／AMEX／NYSE；单样本约 721.6ms，均 delayed_streaming_900、延迟 15 分钟、timestamp=null，未读账户 cookie。不同真实探针不可直接当作前后速度对比。

2026-10-19T12:01Z 已通过托管启动器重载服务；健康正常。本机实际 `/api/quote/{symbol}` 三个 GET 均 200／ok，来源为认证 TradingView scanner，模式 streaming、延迟 unknown、timestamp=null；其中 AAPL 命中已有缓存，因此不据该样本推断生产上游请求数量或耗时提升。streaming 不构成交易所实时授权已验证。

重载前后 32 份历史快析／回测／任务 payload、21 个原归档哈希不变，业务 LLM 用量仍 15 条，16 条历史任务／active0；业务预算未配置，自动标志保持 true、实际预算暂停；archive_operations=0。无生产模型调用、交易、依赖安装、前端改动或构建；未改 Service、原有测试或历史报告。

## DSH 与证据


