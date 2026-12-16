# MarketPilot 架构评审与实施记录（2026-10-08）

范围：只读美股行情与研究的本机架构修正 + 只读 Futu OpenD 快照降级补充。不产生研究/回测/模拟/交易/订阅收费行情；不修改真实自选、任务数据、账户/模型/权限、私密 `.env`。


## 一、审计产物修正

- `candidate-comparison.md` 与 `audit-baseline.json` 已复制到项目 `data/review-20261008/`（原件保留于 `~/Github/stock/data/review-20261008/`）。
- 修正的错误归因：
  1. calendar 不是「串行扇出 9 源」——源码本就是 `asyncio.gather` 并发；真正问题是 `Catalysts.view` 的**全局 `asyncio.Lock` 串行排队 + 无聚合期限 + 无重试退避 + 逐事件逐行 `store.get` 读 vintages**。
  2. signals 不是「全链串行」——`options`/`filings` 已 `asyncio.gather` 并发、`load_evidence` 为 `to_thread`；慢在**前置 `history`**（`market.history` 无整体 deadline，yfinance 回退可拖到 17.7s）。
  3. 「重复轮询」是审计误报——`useApi` 已是同 key 共享 Map + 单 timer，`main.tsx` 顶部指标折叠态已按需挂载；不重复修复。
  4. 浏览器导航数值单位是**毫秒**（`domContentLoaded 41.5ms / loadEventEnd 41.7ms`），不是 41.7 秒；拖慢整页的是 `/api/calendar/SPY` 长期 pending，与 DOM 加载耗时无关。
  5. 「冷/热」口径澄清：审计基准的「冷/热」是同一进程内「首次/重复」请求，**未清空缓存**，不代表清缓存后的真冷。

## 二、当前数据能力矩阵（多源契约 + 分层缓存 + 可核对证据）

| 能力 | 来源链（顺序） | 时间/口径边界 | 缓存层 |
|---|---|---|---|
| 美股个股/ETF 快照 | TradingView 认证快照 → **Futu OpenD 只读快照** → Finnhub/Yahoo | TradingView `streaming mode; latency unmeasured`；Futu `snapshot pull; latency unmeasured`，源时间按 America/New_York(DST) 解析；`ok`≠实时 | TradingView 进程内；Futu 进程内 TTL 10s；`quote-v4` 15s |
| 日/周/月 K 线 | Yahoo chart → yfinance 回退 | `provider delay unverified`；整体 12s deadline | `history-v3` 60s |
| 策略信号 | Yahoo 历史 + TradingView 期权 + SEC EDGAR + 本地证据 | options/filings 非关键，超时标 `evidence_gaps`；所有 stale 路径强制 HOLD/size0；整体 15s deadline | `signals-v1` 60s |
| 经济/财报日历 | BEA/BLS/Fed/Nasdaq/Trading Economics/Finnhub/IR | 9 源并行、每源 ~3.5s、整请求 ~4s 预算；慢源 unavailable 不丢整表；values vintages batch 读取 | 源级 1800s + `calendar-view` 60s |
| 全球市场/宏观指标 | Yahoo（VIX/VIX3M 加 Cboe 官方日收盘备用） | 每项保留真实 source/time/delay | `dashboard-latest-v2` 60s |
| 资金流 | Futu OpenD 资金（隔离 worker） | provider-native，常规时段 | `flow-v3` 30s |
| 期权 | TradingView scanner（15 分钟延迟） | 成交量/OI/逐笔方向不提供，不伪造 | `options-tv-v1` 90s |

不替代：指数/期货/外汇/债券的历史 K 线、逐笔成交、期权链、其他市场（HK 等）快照。未证实别名（如 BRK 类）走已有路径，不猜测转换。

## 三、本次改动与理由

### A. Futu 只读快照降级（新增）

- 新增 `backend/marketpilot/adapters/futu_snapshot.py` + `scripts/futu_snapshot_worker.py`。隔离 `data/futu-runtime/.venv`（futu-api 10.11.7108）一次 `get_market_snapshot` 取一批（**不是逐 symbol 各启一套 SDK**），无账户/交易/解锁/订阅。
- 批量合并（0.12s 窗口）+ 进程内缓存（TTL 10s）+ 单长活 worker 单飞（`pending` 排队 / `inflight` 派发中共享 Future，同 symbol 飞行期共享、跨窗口续批不重复启动）+ 有预算排队节流（0.5s 最小间隔，正常后一批不打 `source_backoff`）+ 整段 deadline（5s，超时 kill worker）；`close()` 取消并 await worker、settle 所有等待 Future（no unhandled task）；`cooldown_until` 仅真实失败；alias 不猜（worker 整批被拒时逐 symbol 隔离，`BRK-B` 等返回 `symbol_missing` 走已有市场路径）。
- 报价链：TradingView → Futu 快照 → market adapter；`QUOTE_PROVIDER=futu` 时 Futu 优先；`FUTU_SNAPSHOT_ENABLED` 可关。
- 口径：`price=last_price`（盘前/盘后 `pre_price`/`after_price` 仅保留为「最近一次记录」锚点，**不冒充当前**）；`prev_close_price` 求涨跌；`open/high/low/volume` 源口径；`update_time` 按 America/New_York(DST) → UTC；`session` 由源时间推导（regular/pre/post/off_hours）；`retrieved_at`=采集时刻；delay 恒为 `snapshot pull; latency unmeasured`。
- 类型：`asset_type` 取自官方 `get_stock_basicinfo` 的 `stock_type`（只读、同连接、不开订阅），`ETF→etf / STOCK→equity / 其它或缺失→unknown`；**不用** `equity_valid` 判 ETF（它只表示权益类字段是否有效，可能对多种非 ETF 证券为 False）；并带 `observation_basis=market_snapshot` 与源能力说明。
- 安全错误码：`opend_not_running / runtime_missing / login_required / permission_denied / provider_error / sdk_error / timeout / disabled`，`diagnostics` 只含安全码，不泄 URL/凭据。新 cachekey 与旧缓存回退均保留 source 原时间，不把 TradingView 旧数据换 Futu 名字。

### B. 日历去全局锁 + 4s 预算

`catalysts.py`：删除 `self.lock`；`source()` 用 `KeyedLocks` 按 source key 单飞；`view()` 按 `symbol:date` 单飞（`calendar-build:{symbol}:{day}`），60s view 缓存，缓存过期时先返 stale 并后台刷新一份（coalesced、bounded、自清理）。`_build` 用 `asyncio.wait` 并行保留完成源、慢源标 unavailable；`_merge_sync` 用 `Store.mget` 一次 batch 读 vintages（替代逐行 `store.get`），manual 事件/values vintages/当前 watchlist 影响标记保持正确。`market_completion.py` 三个源超时 12s→3.5s、http 超时 8s→3s。

### C. history/signals 各自 deadline

- `service.py`：完整 history 链（key-lock 排队 + fetch + enrichment）包进 `HISTORY_TIMEOUT=12s`，enrichment 前移到缓存写入前，超时回退保留旧 bars 的可用性标记与 indicators（非未标注原始 payload）。
- `signals` 整体 `SIGNALS_TIMEOUT=15s` + `signals-v1` 60s 缓存，options/filings 非关键 gather 超时标 `evidence_gaps`；**所有 stale 返回路径**（bounded 超时、lock 排队、失败冷却缓存回退、历史 stale）统一 `HOLD / size_pct=0 / entry/stop/take_profit=None / status='stale_price_evidence'`，不改写原缓存时间/元数据、不把 stale 变 ok。
- 通用失败退避：`cached`/`bounded` 按 key 有界短失败冷却（`FAILURE_COOLDOWN=2s`，ledger 上限 1024 自动剪枝过期项），过期 key 失败不连续重 fetch；stale 与无缓存 unavailable 都覆盖，冷却过期恢复、不同 key 不互堵、CancelledError 正常传播不当作失败。

### D. 前端连接状态与报价质量分离

- `main.tsx` header 新增 `quote-health`：自选 `ok/stale/missing` 计数（`ok`≠实时），连接在线但 `ok==0` 时显「连接在线 · 暂无新行情」。
- `MarketOverview`：benchmarks 显性「过期/不可用」标签 + 源时点标题；样本快照过期时在标题与排行注明源日期。
- `MarketTrends`（实际 GlobalMarkets 页面）：「每分钟更新」→「每分钟检查」，附「N 过期 · M 不可用」汇总；每个仪器保留真实源。
- `personalHome.ts`：`taskEngineLabel` 「本地证据推理」→「MarketPilot 证据深研」；新增 `taskKindLabel`（深研/回测/策略研究）；新增 `quoteHealth`。
- `api.ts`：`document.hidden` 时暂停轮询并 abort 在途请求，可见时恢复一次；保持共享 Map + 单 timer + 首个/最后 subscriber + 手动重试不重叠（原共享去重与折叠态挂载正确，未改）。
- 布局保持既有风格与自选顺序；`check_personal_home.cjs` 同步更新断言。

## 四、before / after（单位与源条件）

源条件说明：before 取自审计（上游 TradingView session 超时、外部日历源 TimeoutError）；after 在重启后实测，TradingView 会话已恢复为 streaming、日历上游（BEA/Fed/Nasdaq/TradingEconomics/dividends/splits）恢复为 ok。因此 before→after 的耗时改善是「代码改动 + 上游恢复」共同作用，**不能单独归为任一接口的纯代码提速**：calendar 的 ~4s 预算由 mock 单独验证（`tests/test_calendar_budget.py` 的 `SOURCE_BUDGET=3.5 / VIEW_BUDGET=4.0`），现场 1.39s 是上游恢复后的实测口径；history/signals 的 deadline 为代码兜底，但 0.36s/4.95s 同样含 Yahoo/TradingView 恢复成分。

| 接口 | before（审计，上游异常） | after（重启后实测） | after 源条件 |
|---|---|---|---|
| `/api/calendar/SPY` | 17.66s（全局锁串行+超时） | **1.39s 冷（清瞬态派生缓存）/ 0.027s 重复**，`partial`，343 events | 冷测=清瞬态派生缓存后实测，含上游恢复（BEA/Fed/Nasdaq/TradingEconomics/dividends/splits ok，BLS/IR unavailable，不丢整表）；~4s 预算由 mock 单独验证，非现场 1.39s 口径 |
| `/api/history/NVDA?interval=1d` | 17.77s | **0.36s 首次 / 0.60s 重复**，`ok` 252 bars | Yahoo 恢复；12s deadline 兜底（首次为重启后首个请求，未清缓存） |
| `/api/signals/NVDA` | 10.07s | **4.95s 首次 / 0.21s 重复**，`ok` | 首次含模块加载开销；15s deadline + 60s 缓存 |
| `/api/overview` | 5.48s | **1.55s**，`ok` | TradingView streaming 恢复 |
| `/api/sector-heatmap` | 9.03s | **0.73s**，`ok` | 权重缓存 + ETF 扇出 |
| `/api/quote/NVDA` | 5.48s（TimeoutError stale） | **0.002s**，`ok`，TradingView streaming | 会话恢复 |

Futu OpenD 只读实测（真实调用，非 mock）：`scripts/futu_snapshot_worker.py NVDA AAPL MSFT XLK` 一次 `get_market_snapshot` 0.48s（含 Python 启动），4 行 RET_OK；NVDA 236.83（前收 239.24、OHLC、成交量 53.8M）、XLK 201.27（官方 `get_stock_basicinfo` 返回 `stock_type='ETF'` 判 ETF）。适配器端到端：源时间 `2026-10-07 15:02:21 EDT → 19:02:21 UTC`（DST 正确），session regular，`after_anchor` 有值但不作当前价。样本源时间很新只能说明观测新鲜度，**不据此保证实时授权/0 延迟**；延迟始终未核验。

最新独立抽查（Codex，2026-10-08）：`/api/calendar/SPY` 现场 0.056s，`partial`，343 events；sources BEA/Fed/Nasdaq/Trading Economics/dividends/splits ok，BLS unavailable、SPY official IR unavailable（不丢整表）。此为最新重复请求抽查证据，先前实测 0.027s（重复）/ 1.39s（冷，清瞬态派生缓存）均保留、未删除。

### 冷测清缓存口径（仅瞬态派生 cache）

现场冷测仅清**瞬态派生缓存**，SQL 等价于：

```sql
DELETE FROM cache WHERE key LIKE 'calendar-view:%'
   OR key LIKE 'calendar-source:%' OR key LIKE 'earnings-schedule:%';
```

不触碰 `calendar-manual`（手工事件）、`calendar-values:%`（经济值 vintages）、`news-intelligence-config`（采集配置）与任务/历史库（`snapshots` / `observations`）。**禁止为复测再次清真实库**；后续冷测一律用隔离 store/fixture（如 `tests/test_calendar_budget.py` 的 `Store(tmp_path)`）。

## 五、确证缺陷 vs 未测边界

确证缺陷（已修）：
1. 日历全局锁串行 + 无预算 → 已去锁、单飞、4s 预算、batch vintages。
2. history 无整体 deadline（yfinance 回退可 17.7s）→ 加 12s；signals 加 15s。
3. TradingView 失败后只降 Yahoo、未用本机 OpenD → 插入只读 Futu 快照降级。
4. 前端把连接状态与报价质量混为一谈、`ok` 被误读为实时 → 分离显示 + 计数 + 「连接在线·无新行情」。

未测边界（保留、如实标注）：
- Futu 快照为拉取式，非逐笔/订阅级实时；盘前/盘后分段的实时推送能力、其他市场/粒度权限、资金流四周期的当前权限边界未复验。
- TradingView session 恢复是当前观察，不构成对上游可用性的长期结论。
- Vibe REST `127.0.0.1:8899` 仍 ConnectError，Vibe REST 研究链路与授权边界未审计（仅审计 `/api/tasks`、`/api/signals` 等本地链路，未推断 CLI 不可用）。
- options/filings/日历上游的付费/权限缺口（Finnhub key 未配置、SEC User-Agent 未提供等）未解决。

## 六、来源与竞品参考（8 个已核实项目，仅官方链接 + 已证实机制 + 许可边界）

| 参考 | 许可 | 仅借鉴（不照搬源码/不引入大型平台） |
|---|---|---|
| [OpenStock](https://github.com/Open-Dev-Society/OpenStock) | AGPL-3.0 | 「全员每小时刷新 vs 实时 15s」显式分级 |
| [daily_stock_analysis](https://github.com/ZhuLinsen/daily_stock_analysis) | MIT | 多源聚合 + 显式优先级/fallback |
| [Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) | MIT | 回测哈希绑定 + 公共源 canary（本机已复用） |
| [tick-stock-panel](https://github.com/shy3130/tick-stock-panel) | MIT | 能力路由矩阵、换源不改口径 |
| [TradingAgents](https://github.com/TauricResearch/TradingAgents) | Apache-2.0 | 多角色证据分层 |
| [TradingView-API](https://github.com/Mathieu2301/TradingView-API) | 无 license | 仅作契约参考，**不引入** |
| [Financial-API](https://github.com/HiThink-Tech/Financial-API) | MIT | 显式能力边界、缺数据不冒充 |
| [OpenBB](https://github.com/openbq-org/OpenBB) | NOASSERTION | 多源统一接口 + provider 元数据（顶层参照） |

未复制无许可或 AGPL 源码，未引入大型数据平台。

## 七、验证与测试

- 后端全量 `pytest tests -q`：**主验收结论 255 passed**（首轮实施 233 passed 标为首轮历史验收，改前 212、新增 21 项；独立验收修正再增 22 项后达 255，详见第九节）。首轮覆盖：同 key 并发单飞、失败冷却、期限覆盖锁、任务取消；calendar 部分源成功/慢源超时/不同 symbol 并行/manual+vintage+watchlist；Futu mock 0/NaN、ET/DST、当前段 vs 旧 after、worker 失败/权限、缓存原源时间、禁 trade（无真实收费交易）；signals 历史 stale HOLD/size0。独立验收新增覆盖：Futu 飞行期同 symbol 共享/close during active worker/跨窗口续批/异常与 payload 非法/alias 隔离/stock_type 分类；signals stale 缓存 timeout/lock/失败三路径；cached/bounded 冷却与恢复/并发/不同 key/取消传播；history 整体 deadline 与 enriched bars 保留。
- 前端 `npm --prefix frontend run build` 通过（入口 `assets/index-D72fpmvW.js`，gzip 97.96 kB）；`scripts/check_personal_home.cjs` 通过。
- 截图：`data/review-20261008/after-home-desktop.png`（1440×900）、`after-home-mobile.png`（390×844）、`after-market.png`（1440×900）。隔离浏览器拦截 `POST /api/intelligence/watch` 返回空成功，未写真实采集范围；浏览器无 console 错误。
- 重启经 `~/Github/tool/stock/marketpilot_local.py`：重启前确认 `active_tasks=0`、managed PID 持有 8787 监听；只重启 MarketPilot，未重启 Vibe/DSH/OpenD，未 kill 无关进程。

## 八、备份 / 产物位置

- 改前原样备份：`data/review-20261008/before/`（含 service.py、catalysts.py、storage.py、keyed_locks.py、market_completion.py、tradingview_quote.py、source_health.py、futu_quote_worker.py、main.tsx、api.ts、personalHome.ts、PersonalWorkspace.tsx、MarketOverview.tsx、MarketTrends.tsx、style.css、README/DEPLOYMENT/.env.example/ACCEPTANCE.md、futu-readiness.json）。
- 审计产物副本与修正：`data/review-20261008/candidate-comparison.md`、`audit-baseline.json`。
- 新增：`backend/marketpilot/adapters/futu_snapshot.py`、`scripts/futu_snapshot_worker.py`、`tests/test_futu_snapshot.py`、`tests/test_calendar_budget.py`、`tests/test_singleflight_and_signals.py`、`docs/ARCHITECTURE_REVIEW_20261008.md`。
- 独立验收改前备份：`data/review-20261008/before-final/`（session-825db46c 改前快照，含代码/docs/candidate-comparison.md/audit-baseline.json/after-measurements.json）。
- 本任务文档统一改前快照：`data/review-20261008/doc-before-final/`（ARCHITECTURE_REVIEW_20261008.md、ACCEPTANCE.md）。最终 manifest 与本任务 doc diff：`data/review-20261008/final-manifest.md`。

## 九、独立验收修正记录（历史附录，已并入正文）

独立验收 session-825db46c 定向修正以下确证问题（1-4 优先）；这些结论已并入上文正文一至八节，主验收结论 255 passed 已并入第七节，本节保留为历史记录供回查。改前原样备份 `data/review-20261008/before-final/`，无 git 操作、无私密 `.env`/凭据读取、无真实自选/任务/manual/vintage 删除、无依赖安装/上游重启/真实研究回测交易。

1. **Futu 单飞/close**：原 `_drain` 在 worker 开始前把 `wake=None`、`pending.clear()`，飞行中第二个同 symbol 请求不共享 Future，close 看不到运行中任务。改为单长活 worker + `pending`（排队）/`inflight`（派发中共享）双映射，同 symbol 飞行期共享、跨窗口新 symbol 续批且不重复启动同 symbol；close 取消并 await worker、清理/完成所有等待 Future、no unhandled task。节流改为「有预算的排队」（`_next_launch_at` 等待）而非把正常后一批打 `source_backoff`，`cooldown_until` 只用于真实失败。alias 不猜：worker 整批被拒时同连接逐 symbol 隔离，`BRK-B` 等不污染有效 symbol（返回 `symbol_missing` 走已有市场路径）。
2. **signals 安全**：所有 stale 返回路径（bounded 超时、lock 排队、失败冷却缓存回退）统一 `HOLD / size_pct=0 / entry/stop/take_profit=None / status='stale_price_evidence'`，不改写原缓存时间/元数据、不把 stale 变 ok。
3. **通用失败退避**：`Service.cached`/`bounded` 增加按 key 有界短失败冷却（`FAILURE_COOLDOWN=2s`，ledger 上限 1024 自动剪枝），过期 key 失败不再连续重 fetch；stale 与无缓存 unavailable 都覆盖，冷却过期恢复、不同 key 不互堵、CancelledError 正常传播不当作失败。
4. **history 整体 deadline**：完整 history 链（cache 锁等待 + fetch + enrichment）包进 `HISTORY_TIMEOUT`，enrichment 前移到缓存写入前，超时回退保留旧 bars 可用性标记与 indicators，不再返回未标注原始 payload。
5. **Futu 类型契约**：`normalize` 不再用 `equity_valid=False` 判 ETF；改为官方 `get_stock_basicinfo` 的 `stock_type`（只读、同连接、不开订阅）分类，`ETF→etf / STOCK→equity / 其它或缺失→unknown`，并加 `observation_basis=market_snapshot` 与源能力说明；delay 未核验、源 timestamp/retrieval 保持。`instruments.py` 经证实无需改动（权威来源是 SDK `stock_type`，不据本地注册表猜测）。

验证：`pytest tests -q` **255 passed**（前次 233，新增 22 项：Futu 飞行期同 symbol 共享/close during active worker/跨窗口续批/异常与 payload 非法/worker alias 隔离/stock_type 分类；signals stale 缓存 timeout/lock/失败三路径；cached/bounded 冷却与恢复/并发/不同 key/取消传播；history 整体 deadline 与 enriched bars 保留）。
