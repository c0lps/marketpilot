# TradingView 可选历史行情后端（2026-10-19）

本批只新增后端可选来源、隔离 worker 与显式 API 分派。默认 `provider=yahoo` 的
`Service.history`、Yahoo 缓存、历史快照、回测与全局历史均未改动；不启动 worker、
不自动 fallback、不静默替换任何默认来源。图表/UI 的来源切换留给下一批。

## 既有证据与本批结论

- 基线（Codex，2026-10-19）：相关 58 passed；`@mathieuc/tradingview@4.0.0`
  已安装在独立私有 runtime 中实测，12 组 AAPL/NVDA/SPY × 5m/15m/1h/1d 全部成功。
- 匿名连接下请求 `NASDAQ:AAPL` 实际返回 `full_name=BATS:AAPL`、
  `exchange=Cboe One`、`pro_name=NASDAQ:AAPL`，时区 `America/New_York`，
  `session=0400-2000`、`subsession_id=extended`。
- NVDA 2024-06 拆股样本的日线与 Yahoo close 差 < 5e-6，但 5 分钟 OHLC 差异
  明显。因此本来源只作为**显式可选的参考历史**，不能当作 Yahoo 同源替代。
- 直连 6s 超时；使用本机已有 HTTP(S) 代理后成功，不能禁用 TLS。
- 数据延迟未知：不从匿名 scanner 的 15 分钟推导 WebSocket 延迟。

（`initial-probe.json`、`matrix-probe.json`、`yahoo-comparison.json`）。

## 新增/修改文件

| 文件 | 说明 |
| --- | --- |
| `workers/tradingview-history/package.json` | private ESM worker，精确依赖 `@mathieuc/tradingview@4.0.0`，Node >= 20；无脚本/无 bin 调用 |
| `workers/tradingview-history/worker.mjs` | JSONL 串行 worker：匿名 WS、固定交易时段/复权/时区、watchCandles 首次快照 |
| `backend/marketpilot/adapters/tradingview_history.py` | 惰性启动 Node 子进程、单信号量、协议校验、代理/环境白名单与回收 |
| `backend/marketpilot/service.py` | 构造 adapter；新增 `reference_history`；`close` 回收；原 `history` 不变 |
| `backend/marketpilot/app.py` | `/api/history/{symbol}` 增加 `provider: Literal['yahoo','tradingview']='yahoo'` |
| `tests/test_tradingview_history.py` | 真实 fake 子进程验证协议/取消/超时/环境/协议失败重建；Service/API 分派 |
| `.gitignore` | 追加 `workers/tradingview-history/node_modules/` |

## Worker 协议

stdin 每行一个请求：

```json
{"id":"<uuid-hex>","symbol":"NASDAQ:AAPL","interval":"5m"}
```

- `id`：`^[A-Za-z0-9_-]{1,64}$`。
- `symbol`：仅 `NASDAQ/NYSE/AMEX/CBOE` + 合法 US ticker（`[A-Z][A-Z0-9.-]{0,9}`）。
- `interval`：仅 `1m/5m/15m/1h/1d/1wk`，映射 `1/5/15/60/D/W`。
- `count`：1m=600；5m/15m/1h=1500；1d/1wk=260。
- 固定 `timezone=America/New_York`、`session=extended`、`adjustment=splits`。
- 连接 6s、单次查询 6s；一个惰性创建、可复用的 `TradingViewClient`，
  `authToken='unauthorized_user_token'`、`debug=false`、无 credentials。
- 已关闭连接在下次请求重建；不做无限重试。
- 仅当存在 `MARKETPILOT_TV_PROXY` 且为 http/https 时 `createProxy`；不记录 URL。
- stdin 关闭 / SIGTERM / SIGINT 时停止 watcher、关闭 client 后退出。

stdout 每请求严格一行：

```json
{"id":"...","status":"ok","symbol":"NASDAQ:AAPL","interval":"5m","bars":[...],"symbol_info":{...}}
{"id":"...","status":"error","symbol":"NASDAQ:AAPL","interval":"5m","code":"TIMEOUT"}
```

只输出白名单 `symbol_info`（name/full_name/pro_name/exchange/listed_exchange/
currency_code/timezone/session/subsession_id/type）；错误只输出白名单安全码，
不输出原始 error/details/stack、调试包或 stderr 原文（stderr 为 DEVNULL）。

## Adapter 行为

- 默认不启动进程；首次 `history()` 才启动一个 Node 子进程，`asyncio.Semaphore(1)`
  串行化 stdin/stdout，无 shell。
- 固定 worker 路径 `workers/tradingview-history/worker.mjs`；检查本地 `node` 与
  `node_modules/@mathieuc/tradingview/package.json`，缺失返回
  `unavailable(runtime_missing)`，不安装、不下载。
- 子进程环境仅 `PATH/TMPDIR/LANG/LC_ALL/SSL_CERT_FILE/SSL_CERT_DIR`（+ 可选
  `MARKETPILOT_TV_PROXY`）；不继承模型密钥、cookie、HOME 等。代理只在本机择取
  http/https（优先 https，其次 all，遵守 `proxy_bypass`），拒绝其他 scheme 而不直连；
  代理值只进入子进程环境，不进入返回、日志或 `os.environ`。
- 整次请求 10s 预算（含信号量排队）。持锁请求被取消时先终止并 await worker，再
  传播 `CancelledError`；排队者取消不会杀掉其他正在进行的请求。
- 单行上限 2 MiB；响应必须携带匹配的 id/symbol/interval。坏 JSON、EOF、坏 id、
  非法状态/数据、超时或 worker 错误都会丢弃当前协议流并重建，下一次请求可用新进程。
- `close()` 幂等：拒绝新请求，terminate → 短暂等待 → kill，`close` 不吞外部取消。
- 结果校验：time 为合理整秒且严格递增无重复；OHLC 有限正数且
  `low <= open/close <= high`；volume 为有限非负或 `None`（未知不造 0）。空数据、
  `pro_name` 与请求不一致、`full_name` 的 ticker 不一致、币种非 USD、时区非纽约
  都会整体降级为 unavailable；实际 `BATS:` 前缀允许并在 `meta.actual_symbol`
  明确保留。
- `meta`：currency、requested_symbol、actual_symbol、listing_exchange、
  market_data_exchange、exchangeTimezoneName、requested_adjustment='splits'、
  requested_session='extended'、returned_session、subsession_id、
  authentication='anonymous'。
- `source='TradingView reference (anonymous; <实际市场>)'`；
  `delay_level='unknown'`；`timestamp` 为最后 bar 开盘 ISO，
  `timestamp_basis='last_bar_open'`；不把历史价混入 quote。
- 每个 bar 计算 `available_at`/`availability_basis`/`closed_when_fetched`；
  未完成 bar 保留并明确标记 `closed_when_fetched=false`。

## Service 与 API

- `Service.reference_history(symbol, interval)`：先校验 ticker；独立缓存键
  `history-tv-reference-v1:<symbol>:<interval>:anonymous:splits:extended:America_New_York`，
  TTL 60，全链 12s。先用现有 scanner（`self.tradingview.quote`）最多 2s 解析
  `tradingview_symbol`，必须为合法美国交易所且精确匹配 ticker；解析失败明确
  unavailable，不猜 NASDAQ、不走 `Service.quote` 的 fallback。再调用新 adapter，
  成功时复用 `indicators(bars)`，不写 `price_history` 快照或历史报告。
- `GET /api/history/{symbol}?interval=5m&provider=tradingview` 才走上述来源；
  `provider` 缺省 yahoo 时与原 `history` 完全一致；非法 provider 由 FastAPI 返回 422。
- `Service.__init__` 仅构造 adapter（无进程）；`Service.close` 正常回收。

## 安装与真实验收（由 Codex 执行，本批未做）

本批**未**安装依赖、未启动真实 worker、未调用供应商。后续由 Codex 独立验收：

```bash
cd workers/tradingview-history
npm --ignore-scripts install   # 生成 package-lock.json；禁止运行其 bin/CLI
```

然后显式请求（需本地已有可用代理或可直连）：

```bash
curl -s 'http://127.0.0.1:8787/api/history/AAPL?interval=5m&provider=tradingview' | jq '{status,source,delay_level,meta:.data.meta,bars:(.data.bars|length)}'
curl -s 'http://127.0.0.1:8787/api/history/AAPL?interval=5m' | jq '{source,status}'   # 必须仍是 Yahoo
```

验收要点：默认路径不出现新进程；`provider=tradingview` 的 `meta.actual_symbol`
保留实际市场（如 `BATS:AAPL` / `Cboe One`），不能宣称为实时或 Yahoo 同源；
代理未配置/不可用时明确 unavailable，不静默直连。

## 本批验证

```bash
.venv/bin/python -m pytest tests/test_tradingview_history.py \
  tests/test_quote_degradation.py tests/test_mtf_snapshot.py tests/test_mtf_backtest.py -q
# 92 passed

.venv/bin/python -m pytest tests -q > /tmp/mp-tv-history-tests.log
# 756 passed, 23 warnings；退出码 0
```

测试全部使用临时 fake 子进程，不访问真实来源、不依赖下载运行时；覆盖：
同一 pid 复用、超时/取消/close 回收、EOF/坏 id/坏 JSON/oversize、排队取消不杀
活请求、失败后重建、环境无 key/cookie/HOME、代理只进子进程、OHLC/时序/元数据、
BATS 标记、未完成 bar、None volume、默认 history 不触达新源、显式来源才启用、
代码不确定不请求、缓存分离、无历史快照写入、API 422。

## 已知限制

- 匿名数据延迟未经验证，`delay_level=unknown`；短周期与 Yahoo 存在实际差异。
- 仅支持 6 个周期、最多 1500 根 bar；不支持自定义 symbol、区间、指标或自动重试。
- 本批无 UI；前端来源切换、真实 worker/npm/curl 验收由下一批与 Codex 负责。


## Codex 独立后端验收与局部修复

第一批 DSH 在30步检查点结束，已有756项基线回归通过。Codex 固定依赖安装完成（`npm install --prefix workers/tradingview-history --ignore-scripts --no-fund --no-audit`），生成 package-lock.json；真实产品 worker 的 AAPL 日线260根、5分钟1500根、周线260根、1分钟600根均成功，同一个进程连续复用，关闭后已回收。各样本约416–1390ms，数据量不同，不用作提速比例。

独立事件 gate 复现了 spawn/close 交叠后仍返回ok且遗留进程的缺陷。第二个 DSH 修复批次15步结束时只保存了回归反例，产品补丁未应用，独立检查当时10项失败。Codex据既定方案直接补齐局部修复，没有重派原任务：启动任务shield与明确所有权、取消/重复取消等待取得进程句柄后回收、spawn后再次检查closed；返回session与subsession分开；实际市场前缀和上市归属校验；代理策略读取失败明确降级；错误码使用安全白名单；非法周期在scanner之前拒绝。

事件控制的7个独立回放均通过（含启动中关闭／取消／重复取消均无孤儿进程），相关测试103项通过。DSH新增测试时误合并的原超时测试已恢复为独立用例，保留原断言；另补非法周期零来源IO验证。完整最终后端回归由Codex在UI实现期间单独执行，后续填入真实结果。

## UI：独立「TradingView对照」页签（2026-10-19 本批）

本批只新增独立页签与离线交互检查，未触碰 backend / worker / 旧图表 / 全局 api hook。

新增与改动：
- `frontend/src/components/TradingViewHistory.tsx`（新）：本地 interval 状态默认 `1d`，
  六个周期按钮；`useApi('/history/<symbol>?interval=<i>&provider=tradingview', 60000)`
  仅在该组件挂载时订阅，不写 fetch/轮询/缓存。只在回执 `ticker` 与 `interval`
  同时匹配当前选择时绘图；跨股票/跨周期回执一律丢弃并显示明确错误。
- `frontend/src/components/tradingViewHistory.css`（新）：`tv-history` 前缀局部样式，
  1280/390px 不横向溢出，周期按钮支持键盘焦点。
- `frontend/src/components/StockWorkspace.tsx`：新增 lazy 页签 `TradingView对照`
  （`chartTab='tv-reference'`，`key={symbol}`）；该页签不挂 `NewsSummary` 与主
  `ChartWorkbench`，默认 Yahoo history 订阅暂停（与 `multi` 一致）。默认首屏仍为
  `price`，不加载 TV 组件、不发 TV 请求；切走即卸载。
- `scripts/check_tradingview_history.cjs`（新）：transpile 真实 TSX + React/useApi stub。
- 图表复用 `StockChart` 与回执自带的 `indicators`；`key` 含 symbol+interval+回执
  `timestamp`；不向 `StockChart` 传 `symbol`，因此不会写入默认
  `chart-viewport:<symbol>:<interval>:live` 布局键，也不涉及 `/chart-view`。

常显源信息：请求代码、实际代码、行情数据交易所、上市交易所、计价币种、认证方式、
请求复权 `splits`、请求时段 `extended`、返回时段、子时段、延迟、获取时间。
`delay_level=unknown` 显示「延迟未核验」；K线说明明确「最后K线起始时间」与
`retrieved_at`（北京），并注明不是最后成交时间；BATS/Cboe One 只作为实际行情数据
交易所展示，不标成 NASDAQ 主市场；请求口径与元数据注明不构成授权/审计证明。
未完成 bar（`closed_when_fetched=false`）计数并注明不能视为已完成；缺少该标记时
显示「未核验」，不默认已收盘。错误、空数组、`unavailable` 有明确原因；网络错误
保留上次合法回执时显示「刷新失败，显示上次结果」；`status=stale` 明确标注过期缓存。

## 本批验证（离线）

```bash
node scripts/check_tradingview_history.cjs
# PASS: TV tab mounts on demand only; six intervals request distinct provider paths;
# cross-symbol/interval receipts are dropped; BATS/anonymous/unknown-delay/last-bar-start
# copy; empty/unavailable reasons; stale cache and refresh-error retention labelled;
# no TV request on first screen and no /chart-view; unmount on tab switch
node scripts/check_client_requests.cjs   # PASS
node scripts/check_chart_viewport.cjs    # PASS
node scripts/check_storage_status.cjs    # PASS（既有脚本回归）
npm --prefix frontend run build > /tmp/mp-tv-history-ui-build.log
# tsc -b 通过；vite 产出 TradingViewHistory-*.js(4.52 kB) 与 .css(1.40 kB)；退出码 0
```

检查是真实组件逻辑的 transpile 运行（组件函数被实际调用、真实按钮 `onClick`
被触发、真实分支被渲染），不是源码字符串匹配；但它不等于浏览器验收，也不替代
`tsc` 生产构建。真实浏览器交互（1280/390px、键盘、真实 provider 回执）仍由 Codex
执行。

## 检查点

- 已完成：上述 4 个 UI/检查文件 + 本文件；离线检查与生产构建通过；无后端改动。
- 未完成：真实浏览器验收、真实网络 provider 回执展示（本批明确未联网）、
  Codex 的独立完整后端回归结果回填。


## 最终独立验收与生效（北京时间2026-10-19）

- 完整后端 **767 passed，23 条既有 lxml 警告，29.37s**；相关103项。后端通过后只改前端与记录，文件hash核对无新增后端变更，未重复全量测试。
- 前端实际TSX检查、原client request/viewport检查通过；生产 `tsc -b` / Vite 构建通过。Codex补齐两处局部问题：新bar不通过timestamp重建整张图而重置视口；拒绝跨股票／周期回执时不展示旧元数据。额外真实组件断言验证新bar更新保持同一图表key。
- 产品真实worker六周期均取得样本（1m600／日周各260／其余1500根）；NASDAQ／AMEX／NYSE与dotted代码均有成功样本。后续矩阵首次1m发生一次约6秒TIMEOUT，其余五周期成功；失败进程已回收，后续请求重新创建并成功。仅对失败1m做一次有界复查，约1184ms取回600根。原失败和恢复分别留档，不把矩阵改写为全通过，不承诺恒定可用或实时。
- 浏览器实际AAPL默认日线、鼠标5分钟与键盘15分钟切换成功，BATS:AAPL／Cboe One、上市NASDAQ、anonymous、0400-2000／extended、延迟未核验、最后K线起点与未完成bar可见。1280／390px均无横向溢出，19个图表canvas已渲染，控制台0错误；切回默认页签后对照组件卸载。临时视口已reset，验收tab已关闭，用户原tab未操作。
- 已托管重载并核验旧worker进程回收。最初进程计数使用了macOS截断的comm列，不能作为进程数量证据；最终改用完整command列、精确Node与脚本参数匹配，并重载重新核验：启动时0、默认Yahoo GET后仍0、显式SPY/5m请求后1、重复读取仍同一PID。该次真实首次约1308ms，60秒独立缓存命中约100ms，retrieved_at保持原样；它们是单次样本，不是新旧源速度对照或长期SLA。
- 健康正常，32份历史快析／回测／任务payload、21个原归档hash不变；后台另新增4个news-revisions归档，未删除／改写。业务LLM用量15条、历史任务16条／active0；业务预算未配置、auto_quick标志true／实际budget_paused保持，archive_operations=0／pending0。未调用生产业务模型、下单、上传／推送或改账号。

当前实现支持显式对照，不自动将不同市场的OHLC替换默认源，也不改变已保存报告。HTTP客户端卸载会停止订阅；后端请求仍受全链12s上限约束，adapter收到取消时回收worker；未宣称所有ASGI客户端断连都会立即取消服务器处理。单worker串行读取，无跨进程池；闲置连接可复用，服务关闭统一回收。

## 执行与本机证据


按执行时北京时间20点后的[官方空闲时段价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)逐类输入／输出复算，三批主循环约 **¥0.5986**；不含标题／后台请求，不等于账单。用户授权不限额，启动前正余额在一小时内核验；后续浏览器取数没有模型调用。



## 2026-10-20后续：HTTP断连衔接与保留暖连接

显式TradingView GET现已监听客户端断连；快速切换／离开页面时仅取消该读取，先按请求id协作停止会话、保留共享连接，超时／协议不确定才回收worker。默认Yahoo和共享付费任务不接入该helper。794项回归、真实TCP与匿名worker验证见[取消与暖连接记录](REFERENCE_COOPERATIVE_CANCEL_20261020.md)。前文关于HTTP卸载不保证触发服务器取消的限制是上一版本记录，本次仅补齐了该参考GET入口。
