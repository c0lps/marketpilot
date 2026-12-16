# 验收记录（2026-09-27）

### 2026-12-16 README 与演示数据

[首页](../README.md) 的示例由项目编译后的前端在隔离浏览器中渲染，HTTP 与 WebSocket 使用合成输入，未调用付费模型。示例 TSLA +1.70%、SPY +2.40%，相差 −0.70 个百分点，非实际行情。验证了前端构建、首页和[原技术手册](HANDBOOK.md)的相对链接、GitHub Markdown 转换以及 860 / 390 像素宽预览。没有修改运行时代码或数据源。

### 2026-12-16 研判结论置顶

[TSLA](http://127.0.0.1:8787/?symbol=TSLA) → [PageOutlook](../frontend/src/components/PageOutlook.tsx)：成功默认显示下一交易日和 3–5 日方向、生成时间；依据和证据按需展开。没有 Pro 结果时明确标识「本地规则」，不把历史回放当新结论。待复核时「核对费用」只打开原面板，不保存、不重试。
- 现场：一次 page_outlook 返回 HTTP 502，usage 缺失，本机标为 uncertain、needs_review，非已知实扣。另用相同客户端匿名访问模型列表观察到 TLS EOF，未确认原请求失败的具体网络原因。未改网络、5 元日额或复核标记。

### 2026-12-16 DeepSeek 下一步研判（手动）

打开 [TSLA 判断页](http://127.0.0.1:8787/?symbol=TSLA)，在行情卡片下查看「DeepSeek 下一步研判」→「证据预览」。未设置日金额时保留规则判断和历史回放。只有用户主动设置了有效额度且证据可用时，才可点击「生成下一步研判」。**本机模型费用控制为全站共用，不是该按钮专属额度**，请先检查新闻自动分析等其他付费任务。取消已发出的请求不保证免扣费。

- [判断页](../frontend/src/components/StockJudgment.tsx) 选择本票报价、日线、分时、基准和相对强弱、最近事件、日历、标题情绪、宏观环境、宽度、板块、指数、市场脉搏和策略复盘等 14 类证据。仅使用已加载的摘要，不传整页、个人自选、手工私有材料、账户、API 密钥或整篇历史报告。不是全站抓取；历史缓存、未加载、来源异常和样本不足可能影响覆盖。
- [结果卡](../frontend/src/components/PageOutlook.tsx) 捕获点击时快照，提交到 [POST /api/page-outlook](../backend/marketpilot/app.py)。[研判服务](../backend/marketpilot/page_outlook.py) 过滤无效行、校验本票和基准，要求正数报价及另一个有效证据组；复用预算台账与现有 DeepSeek JSON 适配器。单次调用，不调用工具、不自动重试、不下单。结果包含下一交易日与 3–5 个交易日的条件方向、反证、触发和失效条件、风险、缺口及可核对的证据编号。切票或切基准清除旧结果。置信度不是胜率。
- [专项测试](../tests/test_page_outlook.py) 28 项通过。全套后端 2085 passed、35 warnings；前端构建、规则检查、四档屏宽浏览器检查通过。修复了报价状态变长时顶栏日期在 1024px 下短暂越界。构建保留资源超过 64 MiB 告警线，未清理受保护版本。

### 2026-12-16 个股判断页修复与工程入口

**运行方式**：本地只读入口 [TSLA](http://127.0.0.1:8787/?symbol=TSLA)。[启动脚本](../scripts/start.sh) 运行 FastAPI，8787 提供编译后的 frontend/dist 和 API；改前端源码后须在仓库根目录执行 `npm --prefix frontend run build`，刷新核对入口 HTML。不要用 Vite 开发服务器的截图代替 8787 验收。

| 从哪里查 | 负责什么 | 本轮核对 |
|---|---|---|
| [main.tsx](../frontend/src/main.tsx) → [全局样式](../frontend/src/style.css) | URL 股票代码、当前页签、自选、推送订阅、页面外壳 | 恢复页签限定在现有导航；淘汰的页签回判断。77px 顶栏样式仅作用于外壳，平板宽度换行。 |
| [StockJudgment](../frontend/src/components/StockJudgment.tsx) → [局部样式](../frontend/src/components/stockJudgment.css) | 判断页展示、分时日线、基准、历史解析 | 报价不再裁切，窄屏报价在自选前。收起快捷键和过期解析，去掉重复标题按钮。保留行情图、事件、市场入口。 |
| [API hooks](../frontend/src/lib/api.ts) → [路由](../backend/marketpilot/app.py) → [服务缓存](../backend/marketpilot/service.py) → [行情适配器](../backend/marketpilot/adapters/market.py) | 报价来自 /ws 或 HTTP 补取；历史来自 /api/history/{symbol}；模型回放来自 /api/intelligence/{symbol} | 历史的 stale 或刷新失败留存旧值只回看，显示源时间和原获取时间（北京），不混入当前基准对照。HTTP 200 不代表最新。后端未改。 |
| [stockJudgment.ts](../frontend/src/lib/stockJudgment.ts) | 规则合成 synthesizeJudgment 和模型回放 modelReferenceBrief 分开 | 过期日线、分时及其派生指标退出判断评分。历史报告按标的取方向，无匹配为 null，不取数组首项；统一年龄文案。不是模型预测验证。 |

**回归**：在仓库根目录运行 `node scripts/check_stock_judgment.cjs`、`node scripts/check_home_dashboard.cjs`、`node scripts/check_personal_home.cjs`，均通过。首页渲染测试加载真实 PathCtas 和 SoftPathExits。新加 [浏览器检查](../scripts/check_judgment_layout.cjs) 用 Node 可解析的 playwright 和已安装的 Chrome；执行 `node scripts/check_judgment_layout.cjs`。隔离浏览器存储，拦截写请求，固定合成的历史样本。1440/1024/768/390 宽度无报价卡裁切和文档横溢，验证废弃页签、TSLA 旧快照 → MSFT 正常样本的标题、地址、图线与基准恢复。不要仅按源码字符串断言判定页面可用。

**实际环境**：构建通过，入口 HTML 与 8787 返回一致。另用不替换行情 GET 的浏览器在相同四档宽度复核。1440 宽报价卡原高 77px、内容高 728px；修正后完整显示。旧解析可展开；行情图打开、Alt+1 返回通过。监测写请求在浏览器检查中隔离，未验证真实监测写入或收费模型。后端专项 `.venv/bin/python -m pytest -q tests/test_quote_degradation.py tests/test_market_quote_details.py tests/test_market_dashboard_cache.py tests/test_watchlist_pulse.py`：45 passed；本次非全套后端验收。


### 2026-12-15 判断路径精简

默认体验收成「自选 → 个股判断（大事小事+市场背景+走势参考）→ 市场趋势/日历」；期权/回测/工作流等进入「更多工具」。用户无需写笔记。`check_stock_judgment`、首页检查、前端构建、8787 实页（SPY 判断页）通过。详见 [JUDGMENT_FOCUS_20261215.md](JUDGMENT_FOCUS_20261215.md)。

### 2026-12-13 十大研究辅助优化

落地自选 Pulse、研究质量门禁、风险熔断建议、样本宽度、宏观 Regime、信号 Postmortem、Vol-target、统一源健康、MCP 只读扩展、preflight `quality_summary`。专项与路由冒烟通过；全量后端 **2037 passed**；前端 `npm --prefix frontend run build` 通过。另将 `test_news_poll` 夹具时点改为相对当前 UTC（原固定 10-27 超出 summary 7 日窗）。不触发业务 LLM、不下单。详见 [OPTIMIZATIONS_20261213.md](OPTIMIZATIONS_20261213.md)。

### 2026-10-26 来源保真修复与V3真实筛选

V3仅改实验首行类型/正文别名规则，独立169项通过；实际筛选34次，两个数组格式社交保守性失败后自动跳过，ids_only的七组配对完成但正文2次别名未遵守约束，耗时比值中位0.989，不批准候选、不运行confirm、不切换生产。人工发现Discord已存source未进入输入，DSH随后补有界source_label及截断审计，真实quick_inputs缓存签名回归、quick_input实验依赖摘要；相关51项/实验170项/全后端1971项通过，Codex独立20项通过并核对实际日志。受控重载后健康，生产预算仍未设，既有业务/任务/归档保持。1次真实原格式单例传入Reddit/Discord且输出不再泛称全部Reddit，3.29秒、缓存命中0新增模型；不作为总体准确率/提速结论。当前隔离累计134条/保守¥0.668712，原取消未知记录保留。详见[来源修复](QUICK_SOURCE_LABELS_20261026.md)与[V3结果](FLASH_PROTOCOL_V3_20261026.md)。

### 2026-10-26 跨日费用诊断与人工授权恢复隔离实验

DSH Flash/Low交付跨日pending独立查询/计数、单事务只读快照、两个费用GET的to_thread、共享费用组件、8项真实SQLite/异步测试及合成验收工具。原始执行记录确认1951项后端测试通过、前端构建通过。Codex独立追加101条新记录仍显示昨天待核项且台账不变；修复合成工具没有React挂载/未用公共样式，及缺失计数误说为0、估价文案、小屏ID过窄，重新构建通过。真实8787页面和带明确合成标签的独立组件在1280/390px检查，文档宽等于视口，表格仅局部横滚；合成页浏览POST0，只有人工模拟保存出现1次被拒绝POST，生产无写入。服务已通过受控launcher重载，生产预算仍未配置、业务usage15/任务16/活跃0保持。


### 2026-10-25 收费前契约预检

新增preflight.py、prepare/循环契约检查和CLI/confirm全接线；DSH新增61项开发测试，Codex修一行missing_dir夹具条件并独立实跑两份测试，131项通过。实际CLI新计划通过/legacy退出1；5种直接execute_phase篡改反例均在配置、余额、预算、Store或模型初始化前拒绝，spy调用0。暖进程纯预检中位0.746ms，不是供应商响应时间。原账本99条/needs_review=true保持，没有新增业务模型调用或修改生产格式。两批DSH均到检查点、规划估价均被超过，未宣称委派效率改善。详见[预检实现、验证与费用](FLASH_PREFLIGHT_20261025.md)。

### 2026-10-25 收尾续验与真实筛选终态

已按用户授权正常重启并验证首步路由，用户随后明确改用DSH Flash/Low。DSH交齐费用统计、逐候选资格、开发测试与README，最终验证包66项通过；Codex修复真实实验发现的对象校验不等价、候选解码失败未淘汰及阶段异常不封存，新增4项反例后70项通过，8个独立反例通过。两次真实筛选分别11/36次，均未完成；确认未运行，未采用新格式，不能宣称提速通过。本轮业务保守记账¥0.243065，共享¥50账本累计¥0.511118，含取消项¥0.034768待核，needs_review=true，后续收费暂停。171份生产源码、32个目标快照、34份归档及生产usage/任务数保持，自动分析仍budget_paused。详见[完整记录](FLASH_FORMAT_CLOSEOUT_20261025.md)。

### 2026-10-25 Flash实验室Pro收尾（尚未最终验收）

DSH Pro/High交齐analyze.py、test_lab.py、README.md后达24步检查点；初次25通过/12失败。Codex局部修补统计字段访问与两项错误测试假设，并独立修正阶段/数值完整性边界，37项开发测试通过；7个统计异常反例拒绝，1个真实NI/MockTransport在途取消保留费用与cancelled用量，阶段结束且拒绝重放。无新增业务模型请求，生产自动分析仍budget_paused。尚缺usage费用统计与逐候选资格修订；两次修订派发首步实际模型不符已取消。已定位router在真人输入尚未落盘时误回退Flash，小补丁48项离线测试通过，等待正常重启授权与实际首步验证，不能宣称已在运行进程生效。详见[检查点、费用及剩余项](FLASH_FORMAT_LAB_CHECKPOINT_20261025.md)。

2026-10-06 剩余 TradingVane 项目续验：原52项清单现在48项实施完成、4项部分完成（14公司日程、15完整经济值覆盖、36全市场历史铺设、47原生工作流金融验收）。本轮新增我的市场、布局/指标配置、自选分组排序别名、同窗口指标联动、底部行情条、自动成分及后台历史更新。199项后端测试与前端构建通过，实际来源及UI已核对。全市场5442只股票的后台历史采集正在进行，不能把2只小样本当全量验收；Jev仍demo、MiroFish缺Zep。另已优化批量采集开销和增加缺口重试。详见 [本轮实施记录](WORKSTATION_COMPLETION_20261006.md) 与 `tradingvane-review/completion-status.json`。

交付为可运行的本地研究平台。以下按原始验收标准分别记录，**没有宣称全部 M0–M7 完成**。

| 里程碑 | 实际验证 | 当前结论 / 剩余条件 |
|---|---|---|
| M0 骨架/复用 | FastAPI + WS + React 可运行；既有 `vibe_phase1_verify.py` core_chain=pass；公开 CLI 生成真实回测，页面读取指标 | CLI/产物链通过。Vibe REST 8899 未启动，因此 REST 连通验收待用户打开既有 App |
| M1 看盘 | AAPL/MSFT/NVDA 报价与持续 WS 消息；指数/板块 ETF；来源、日期、延迟显示；心跳与重连实现 | 本机 WS 传输低于 2 秒。当前为非交易时段，尚未验证盘中真实变化及供应商实时权限；Yahoo 延迟未知 |
| M2 K 线/指标 | 多周期、MA/EMA、MACD、RSI、布林、ATR、VWAP、支撑压力、量价背离；flat/rising fixture 通过 | 已通过现有 API/离线样本。指标使用 pandas/numpy 实现，未引入 pandas-ta；日线 VWAP 只是典型价格，UI 有注明 |
| M3 新闻/情绪 | 新版 NVDA 30 条去重且标题提及公司的新闻；本地 FinBERT 与 DeepSeek 成功；每条有链接/发布时间；事实与推断区分 | 新版实测请求 3.76 秒（模型已预热、任务已有进展）；另有 8.56 秒完整样本。不能据此承诺任意 ticker/冷模型恒定 10 秒或 ≥5 条。7 日趋势从部署后积累 |
| M4 异动 | Lee–Ready fixture、未来报价排除、stale quote tick rule、金额分档、完整历史门槛通过；Polygon 分页、Tradier、Form 4 XML 解析已实现 | 缺 Polygon/Tradier/SEC 配置，真实外部链路未通过验收；5/20 日曲线没有完整历史；13F 仅申报主体文件，不是全市场机构持仓反向检索 |
| M5 策略建议 | 六类候选接口；4 个新 Vibe run 有真实指标；趋势/动量经代码与参数检查，哈希绑定；弱回测不会放大到100%置信度；保存 replay | 均值回归状态/RSI 边界、ML 训练历史/暖启动口径尚需统一后批准；事件/期权无历史数据回测。因此“六类全部有匹配已验证回测”未完成。当前 HOLD 不是假造的买卖价位 |
| M6 MCP/问答 | stdio 与 Streamable HTTP initialize/list/call 通过；11 个工具；已注册 Codex；当前聊天直接调用 quote/news/flow 成功；DeepSeek 问答成功；Dexter 只读封装测试成功 | 可用。缺逐笔时自然语言答案明确说明无法判断大单，不假装知道。MCP run_backtest 如实标记本地产物/额度副作用 |
| M7 运维/告警 | 15 个离线测试通过；前端生产构建通过；缓存 stale 测试、来源时间保留、告警 CRUD、origin/host 控制、Parquet 导出、一键启动 | Webhook/邮件未配置收件人，未向外发送；未做长时间压测。启动终端需保持打开，没有安装开机常驻服务 |

## 证据文件

- `live-verification.json`：HTTP、数据量、模型结果和 WebSocket 实测。
- `mcp-verification.json`、`mcp-http-verification.json`：协议 SDK 结果。
- `codex-mcp-verification.json`：当前 Codex 对真实工具的调用摘要。
- `qa-verification.json`：最新自然语言问答、工具轨迹；按源时间和美国东部交易日区分常规收盘/盘后报价。
- `dexter-verification.json`：只读工具白名单、安全状态（测试上下文为合成集成样例，没有用假数据作为线上行情）。
- `backtest-evidence.json`、`additional-backtests.json`、`ml-backtest-retry.json`：真实 run 数据与生成/回测完成状态。
- `eastmoney-probe.json`：美股资金流探针；接口返回数字不足以证明资金流覆盖，未采用。
- `dashboard.png`：实际页面截图；当前浏览器为窄屏，宽屏与窄屏都有响应式布局。

## 关键修复

1. 日涨跌幅使用前一交易日 `previousClose`，不使用多日区间起点 `chartPreviousClose`。
2. Yahoo/RSS 混入无关新闻、重复转载的问题通过标题相关性过滤、跨 URL 标题去重、补充 RSS 修复；情绪 pipeline v2 排除旧快照，避免污染历史。
3. 问答使用明确 UTC/美国东部时间；结构化输出校验；盘后 price 和日线 close 不混用。
4. 仅有 CLI exit=0/run_id 不算回测完成，必须存在 metrics 产物；ML 初次未完成，重试后成功。
5. 回测绑定不接受手填表现数值，要求真实 CSV、配置/代码/指标/验证哈希、符号和周期匹配。
6. 本机代理导致 localhost 502，已对本地 API/MCP/Vibe 禁用环境代理。
7. 后台启动过程曾消失且无应用 traceback，无法确认根因；管理脚本改为持有子进程并保持启动终端，已验证新的启动会话。

## 待补条件

- Finnhub 权限：报价源实时性验证；Alpaca paper 不是必需，真实下单始终不在范围。
- Polygon 权限：逐笔成交/报价、完整分页和历史 20 个交易日回填。
- Tradier Sandbox token：延迟期权链真实样本测试。
- SEC_USER_AGENT：真实联系身份；目前未提供，不伪造邮箱。
- 上游 Vibe App：验证 REST 契约/认证与运行目录，而非猜测路由。
- 策略口径审核：均值回归与 ML 一致性、事件/期权点时历史证据、完整 13F 反向持仓覆盖。
- 通知目的地：如要实际发送 Webhook/邮件，需本地配置并启用；目前只有本地告警。

## 复现

```bash
./scripts/setup.sh
./scripts/start.sh
# 第二终端
.venv/bin/python -m pytest tests -q
.venv/bin/python scripts/probe_live.py
.venv/bin/python scripts/verify_mcp.py
# HTTP MCP 可选第三终端 ./scripts/mcp.sh --http
.venv/bin/python scripts/verify_mcp_http.py
```


## 2026-10-03 联合工作台增量

- 新增 Vibe/Dexter 表单、异步任务、停止、历史恢复、真实 run 资金曲线/报告、Markdown 渲染。
- 五模块入口与全平台历史：MiroFish 原生 iframe 与项目记录；Jev 原 MCP 角色 API 批处理，不修改原安全头和 demo 设置。
- Vibe 多轮协议桥验证成功（3次模型请求中修复3条历史消息）；Vibe简短实测151秒，Dexter8.1秒。没有降低模型推理模式或更新上游。
- FinBERT 独立 worker 后，Web服务与 LightGBM/新闻/研究同时运行通过；单次稳定性检查不能当长期压测。
- Jev实际本地fixture：16行全处理、0失败、4待复核、12缓存命中，暂停/继续、原序和16行CSV导出通过。该验证不代表真实模型效果。
- 前端构建通过，24项测试通过。MiroFish服务及项目列表在线，Zep缺失，完整推演仍未验收；TradingView持续行情接入仍是独立待完成项。

详见 UNIFIED_WORKSPACE.md、workspace-verification.json、local-workflows-verification.json。

### 2026-10-03 一键回测按钮

行情观察的“等待回测证据”旁新增“进行回测”：使用当前股票提交 `POST /api/tasks`（backtest / trend），跳转 Vibe 任务结果并恢复策略回测表单。提交期间禁用按钮，接口错误显示通知；原有引擎并发限制继续生效。

验证：修改前 workspace 9 项测试通过；修改后前端构建通过，真实本地页面检查按钮位置与股票标签；隔离模拟 API 验证 AAPL 提交内容、任务结果跳转和策略表单恢复。本次未新运行付费回测，不将模拟接口验证视为真实回测完成。回测完成仍需审核才能成为加权证据。

### 2026-10-03 板块市值热力图

29项测试通过，前端构建通过。真实来源读取11个官方指数板块权重（2026-10-01）并与11个ETF行情合并；面积按权重，颜色按涨跌，缺失涨跌灰色。严格拒绝不完整、重复、未知板块或异常总权重，沿用过期缓存标记。浏览器已验证窄屏显示、完整明细与点击信息技术方块切换XLK。范围为标普500流通市值占比；非全美股板块绝对总市值。

### 2026-10-03 自选添加/删除

前端构建通过，浏览器验证添加、去重、删除当前股票、刷新持久化；独立来源验证删除最后一只后空状态不恢复默认列表。原有自选保留。无后端/交易行为变更。最多20只，添加超限显示通知且不删除旧记录。

### 顶部三行指标（2026-10-03）

32项测试和构建通过，16项真实报价接口均有值；UI确认说明删除、期货/货币两行新增、横向滚动。只用最新可得报价，不混入周/月频数据。休市时保留最近交易日源日期，未宣称交易所实时；同日计算对齐、报价单位与利率bp变化已验证。

### 2026-10-03 页面标题精简

删除行情页的LOCAL WORKSPACE标题、市场脉搏及介绍文字；日期与时段提示移到header最右侧，日期使用Asia/Shanghai。构建通过，真实窄屏检查删除内容不存在且右上角日期可见；截图header-time-layout.png。

### 2026-10-03 指标折叠与热力图独立页

35项测试与构建通过。UI验证Alt+M折叠三行、按钮展开、刷新保留折叠；行情页无热力图，专用页筛选/下钻/搜索空结果/分页有效，NVDA明细点击返回行情。完整行业源只加载在热力图页。来源时间未知与市值缺失不伪造；图表面积为证券样本市值，非全市场公司市值。

### 三行指标对齐

左侧行标题与等权相对涨跌删除；35项测试/构建通过，实际API无breadth。UI验证三行列宽、起点和共用横向滚动，删除文字无匹配。

### 指标栏紧凑化与补齐

35项测试、构建通过；ZN=F和CHF=X实际报价可用，API两行各7项。UI验证顶部来源时间文字已删除、三行各7项、约50px行高、末列滚动对齐；元数据仍在悬停标题中，源时间未改成检索时间。

### VIX/VIX3M涨跌着色

数值、单位和变化量使用同一涨跌颜色：上升绿色、下降红色、持平默认色。构建通过；真实页面验证0.850倍及-0.032倍均为红色。截图vix-term-change-color.png。

### 全部指标涨跌着色

统一顶部三行21项指标的数值、单位和变化量：上升绿色、下降红色、持平或缺失默认色；VIX不再采用反向风险颜色。构建通过；浏览器逐项检查21项数值和变化量颜色一致，含指数、VIX、期货、美元汇率和利率。截图all-indicator-change-colors.png。

### 删除左侧图标导航

删除rail及对应固定宽度/边距，保留顶部9个标签入口。构建通过，浏览器确认侧栏0项、workspace左边界0且占满319px可用宽度。截图workspace-without-sidebar.png。

### 2026-10-03 市场趋势页

38项测试与构建通过，36个目录标的真实报价和36条分钟走势可用；道琼斯分时/日K/周K及黄金日K通过API验证。地图127个真实陆地轮廓、17个指数点；浏览器检查地图选点、区域筛选、分类切换、星标撤回，宽屏右栏与窄屏纵向图表正常。未执行交易，未宣称交易所实时。缺失开盘/成交量不生成假数，图表数据绑定当前标的/周期。截图market-trends.png和market-trends-assets.png。

### 券商界面参照优化

参照本机老虎、moomoo、富途六个实际视图，重排5个一级工作目的及二级模块；个股分层报价、主图/成交量、紧凑自选和按需资料；美股概览与发现路径、全球和热力图保留。41项测试和构建通过，四屏宽、键盘、搜索查看与显式收藏、完整导航、隔离回测请求/空错误状态均核验。源时点与数据缺口明确，未声称券商实时权限或Level2。详细依据与审计见BROKER_UI_REVIEW.md及broker-ui-completion-audit.json。

### 2026-10-04 个股 CRSI / VOL / KDJ 与资金流向

新增联动的三层副图与独立资金标签；四档分布、净额条形、累计趋势及周期控制已实现。47项测试和前端构建通过；NVDA日K实际指标可用，资金真实接口为unavailable，不伪造资金数值。合成样例单独端口/横幅验证图表、日及分时、周/月缺口；320/768/1024/1440布局无水平溢出。实际数据接入受逐笔源配置/权限限制，未购买或回填。见STOCK_INDICATORS_FLOW.md及对应截图。

### 资金流向参考图布局修订

按用户参考图改为左侧实心八块饼图、流入/流出色条与净额横条，右侧累计曲线和四周期选择，单位亿美元。正式缺源时仍显示圆形和趋势网格占位，不填充模拟占比/曲线；独立合成样例核验有数据的完整视觉效果。使用来源时间作为更新时间。

### 富途 OpenD 真实资金数据

官方OpenD和隔离SDK已部署，用户登录后NVDA/AAPL真实只读接口均ok；NVDA四档完整、391分时点、250日/52周/12月历史点，最近交易日2026-10-02，净流入2.57亿美元。54项测试和构建通过；真实资金页及四周期切换核验。历史只使用源净额，未伪造历史分布。没有购买行情、读取持仓或调用交易。见FUTU_FLOW.md、futu-flow-live-probe.json及futu-flow-live.png。

### TradingView个股报价 + Futu资金分流

US个股/ETF报价已切认证TradingView scanner快照，资金固定Futu。NVDA/AAPL/XLK实测ok/streaming，盘前盘后价可用；不伪造源成交时间，显示获取时点。K线/全球其他dashboard报价保留原源。59项测试与构建通过。期权小样本：富途权限不足；TradingView六个近价合约15分钟延迟，IV/Greeks有值、成交量/OI本次未获得；未宣称期权正式接通，未购买权限。

### TradingView 个股期权工作台

新增自选与个股→个股期权，提供期权链/异动/分析/排行四入口；NVDA 4071和AAPL3448个未到期期权真实完整取数，15分钟延迟。链支持到期、Call/Put、价内/价外、行权区间、顺序、扩展价格和详情；IV微笑/期限和IV/Gamma/价差排行真实可用。成交量/OI/最新成交和原始逐笔feed未由该接口提供，不伪造分布或成交量榜；异动为本机快照变化。65项测试与构建通过，见OPTIONS_WORKSPACE.md及options-*.png。

### 可靠性和性能改造

前端请求预算/取消/共享轮询、WS主通道、研究异步统一并发、代理环境规范、缺量与未知源年龄保守处理、可恢复观察记录归档、键锁清理、行情响应瘦身及图表复用已实施。76项后端测试在普通与括号IPv6代理环境均通过，前端构建和请求生命周期脚本通过；热力图与期权链浏览器载荷分别约减少93%和96%。旧研究接口现在返回异步任务202，兼容查询见RELIABILITY_IMPROVEMENTS.md。不自动跨源报价、不改变资金配色、不购买权限。

### 二轮小修与状态提示

Favicon及37个原生表单id/name已补齐，地图与任务恢复失败可见可重试，排行跨源、研究费用非封顶、价格提醒未知源时间暂停判定均有明确说明。77项测试、构建及请求脚本通过；隔离故障界面验证恢复和提示，未执行付费研究。见UI_POLISH.md。

## 2026-10-04 审查优先项修复

一次性期权刷新、异动源状态、新闻摘要指纹缓存/共享并发/token记录、图表滚动与纽约跨日窗口、股票级静默HTTP补取已实现。修改前77项、修改后87项后端测试通过；两项客户端专项脚本及production build通过。正式页面验证刷新按钮、异动观察状态、用量面板与四个宽度；没有付费模型调用。用量统计不覆盖Vibe/Dexter原生调用、未设金额预算；未盘中验证跨日和断流。详情见 [REVIEW_FIXES.md](REVIEW_FIXES.md)。

## 2026-10-05 报价故障与聚合等待复检

TradingView 报价异常/超时可降级至既有 Finnhub/Yahoo adapter；源时间、检索时间、延迟和市场时段随真实来源保留。聚合接口限制每分支等待，超时使用原时点 stale 缓存或明确 unavailable，避免整页被慢源拖住。修复 WS 首次推送断开异常，补报价冷却检查和前端 memo/稳定回调。

完整离线测试 **103 passed**，前端构建通过；本地实测 overview/sector-heatmap 均约 1.62s/200。实测时上游正常，跨源成功和双源失败通过故障注入覆盖，不能据此声称付费源或实时权限已验证。细节、保留限制及备份路径见 [报价与聚合复检](QUOTE_DEGRADATION_REVIEW.md)。

## 2026-10-05 宏观备用源与遗留体验收尾

VIX/VIX3M 增加 Cboe 官方同日期日收盘备用，HYG 等已有股票适配器支持的 ETF 可降级 TradingView。页面明确日期/口径，传递限流、缺代码与连接错误；不把旧日与盘中值混算。另补列表回测指标、11px 辅助字号与次级页面懒加载，首页入口 JS 约 1.31 MB → 445 kB，无大包警告。

完整离线测试 **126 passed**；TypeScript/Vite 构建及两项客户端验证脚本通过。真实页面期限结构已显示 **0.850，2026-10-02 日收盘**，390px 窄屏回测库无横向溢出。付费权限、金额预算及其他宏观品种备用覆盖仍有边界，Vibe 8899 当前未启动。详情和源证据见 [本轮复检](MACRO_FALLBACK_REVIEW.md)。

## 2026-10-05 个股新闻事件与证据深研

后台持续采集、URL/事件存储、源健康、关键词与固定网页设置、自动/手动快析、个股深研与报告恢复已接到前端。TSLA真实快析和两次证据深研完成；一次原生Dexter超时保留，当前外部财务Key缺失时明确采用已采集证据包解析。146项测试及前端构建通过，四个宽度及切股隔离/重启恢复验证。BLS/Tesla IR访问受限，完整财报/共识/电话会和Bloomberg/X/Reddit接入尚未完成。见 [STOCK_NEWS_INTELLIGENCE.md](STOCK_NEWS_INTELLIGENCE.md)。

## 2026-10-06 个股两栏布局

移除独立右侧资料栏，主内容扩宽；简明数据移至顶部右侧两行四列，策略候选/回测入口新增中央“策略回放”页签。正式TSLL数据和策略候选已验证，四种宽度无横向溢出，production build通过；未发起回测/研究。见 [布局记录](STOCK_LAYOUT_20261006.md)。


## 2026-10-06 TradingVane 对照后的第一批可信度修复

完成新闻准入及旧缓存过滤、源状态过期判定、TSLL→TSLA 关联与 ETF 模板、研究标的冲突校验、实际引擎/证据缺口展示、旧构建资源保留和期权能力限制。162 项离线测试通过，production build 通过但入口仍有 >500 kB 警告。真实页面与拒绝冲突的 API 验证完成，未手动发起模型研究或回测；来源访问和付费字段缺口继续保留。资产登记为有限本地表，过滤不等于事实核实。见 [修复记录](TRADINGVANE_PRIORITY_FIXES_20261006.md)。


## 2026-10-06 六模块后续优化

39 项都有实现或可用性改进；34 项在现有数据范围内实现，14/15/35/36/47 五项仍有数据或原生服务缺口。182 项测试及 production build 通过，保留 JS 体积和 lxml 警告。真实回放按纽约收市前进一根，真实 Nasdaq 财报 EPS 保持预期/实际分离，日历四种宽度无横向溢出，提醒只试算不创建通知。未手动收费模型/回测/仿真，未公开发布。见 [交付与逐项边界](WORKSTATION_PHASE2_20261006.md)。


## 2026-10-06 工程收敛

188项测试、TypeScript/Vite构建通过；表单实例ID/name/标签检查0缺失重复，监测同步故障及重试实测通过。入口约654kB降至268kB，真实gzip约86kB；新闻摘要轻量接口、冷热旧构建原URL兼容、可恢复新闻版本归档已验证。本机归档预览0候选，未删除生产历史。见 [工程收敛交付](ENGINEERING_FINISH_20261006.md)。

## 2026-10-07 新闻逐股影响标记

新闻与日历事件对每只关注股票各自给出条件性影响标记（方向/潜在程度/原因/时间尺度），规则初筛始终可见，模型快析完成后按内容 hash 回填为低置信度摘要评估，程度不是价格幅度或概率。多公司标题按本地子句归属极性：AMD 目标价上调不误传给 INTC/NVDA；`/api/news-inbox?impact_symbols=…` 一次返回逐股独立标记，当前自选与关注股在首页各自显示；内容 hash 变化后旧评估不沿用、签名缓存不命中；模型快析按返回 id 跟踪完成/失败/取消。日历事件不断言涨跌：未来事件给“尚未发布”的 `uncertain`，仅日期精度给“不编造发布时点”，已过日程日但无结果给“结果未取得”，宏观影响目标优先当前股票并去重至 21 只，保留来源时点。

后端全量离线测试 **212 passed**，前端 production build 通过（主入口 gzip 约 97 kB）。部署前确认无活跃任务/快析后经 `marketpilot_local.py stop/start` 重载，`/api/news-inbox?impact_symbols=NVDA,INTC,TSLA,TSLL` 实测返回逐股独立方向/程度/原因。未触发真实模型分析、回测或订单。见 [逐股影响标记](NEWS_IMPACT_LABELS_20261007.md)。

## 2026-10-07 我的市场首页 UX 复查

仅改前端首页（`PersonalWorkspace.tsx`、`NewsImpactBadges.tsx`、`style.css`，新增 `lib/personalHome.ts` 与 `scripts/check_personal_home.cjs`），不碰后端/上游/凭据/本地数据。自选新增按代码/名称搜索、分组筛选与排序（原始/代码/涨幅/跌幅，缺失值末尾），不改 `symbols` 原顺序与持久数据；卡片分开源/源时间/获取时间，`stale/unavailable/partial` 显性、`missing` 保留「—」、`ok` 不标实时、未知源时间写「源时间未提供」；短期事件新增「仅自选相关/全部已采集」切换（按实际 `related_symbols`/`stock_impacts` 判定；原首页无相关筛选、直接展示已采集前几条，请求带的 `impact_symbols` 参数并未被前端当作过滤保证），失败用 `refreshApiPrefix('/news-inbox')` 轻量重试；「接下来关注」明确北京时间、date 精度仅显日期、exact 过期过滤、60 秒 clock 刷新；`NewsImpactBadges` 增加 `compact`（其他调用默认不变）；任务独立区统计活跃/待核验/失败；风险区显性展示来源元数据。

改前既有三脚本 + 基线构建通过；改后 `npm --prefix frontend run build` 通过、`scripts/check_personal_home.cjs` 通过（0/缺失/NaN 排末尾、不改输入数组、date-only 今天、exact 过期、时区、daily_close/未知源时间）；Playwright 无头 1440/390/320 三档实测搜索/分组/排序/空状态/事件切换/卡片跳转，无 console 错误、无页面级水平溢出，截图 `data/ux-review-20261007/after-desktop.png`、`after-mobile.png`；8787 已托管新 bundle（与 `frontend/dist` 逐字节一致）。仍受限：TradingView 快照无已验证成交时间、Vibe REST unavailable 不能推断 CLI 不可用、日历仅按 `symbols[0]`、影响标记为初筛而非证实。未发起任何模型/交易/回测。见 [UX 复查](UX_REVIEW_20261007.md)。

### 2026-10-07 我的市场首页收尾修正（二轮）

Codex 独立检查新 bundle 后的确证问题修复（改动前备份 `data/ux-review-20261007/before-final/`，保留所有并发改动，无 git 操作）：

1. **未分组筛选**：统一 `__none__` 哨兵；`groupOptions(groups, symbols)` 只从当前自选实际组生成、去重未分组。回归覆盖 groups 缺省/空串/显式「未分组」；UI 实测唯一「未分组」选项且选它返回全部 3 种未分组。
2. **新闻/风险/日历/任务空态与重试**：新闻 0 相关但全局有条时按 `allEvents.length` 正确提示「可切换全部 N 条」；无自选另给清晰提示；风险 loading 用 `!risk.data`（成功空数组显示「暂无可用风险指标」），风险/日历/任务失败均加 `refreshApiPrefix` 轻量重试。
3. **来源展示**：去「源时间 源时间未提供」重复；日收盘按 `as_of`/`observation_basis` 显示「交易日 YYYY-MM-DD + 日收盘（非盘中）」，纯日期不造时刻；`scanner_snapshot` 改「行情快照」；已知 delay 短状态中文映射、未知长文收敛且原文留 title；源名短显示、原始 source 留 title；`unknown` 保持「未核验」。
4. **任务**：卡片显示中文引擎/执行状态（结果已返回·资料缺口/证据未审核、失败、已停止、中断、运行中）；`结果待复核`=所有 completed（本系统无已审核状态，不假称已验收），cancelled/interrupted 不计入；该统计仅执行结果，不代表验证成功。
5. **compact/日历**：注记改「初筛/摘要评估，待核实」；首页日历 `<details>` 可展开完整逐股影响。
6. **截图**：隔离 context 种 4 只 NVDA/AAPL/MSFT/XLK（声明展示用，不写真实用户存储），拦截 `POST /api/intelligence/watch` 返回空成功，重拍 1440x900 / 390x844。

验证：`npm --prefix frontend run build` 通过（入口 `assets/index-D7iYVuRY.js`，gzip 97.54 kB）、`scripts/check_personal_home.cjs` 通过；隔离 UI 实测见 `data/ux-review-20261007/verification-20261007-fixes.json`，无 console 错误、无页面级水平溢出。

## 2026-10-08 只读 Futu 快照降级 + 架构/延迟修正

- 新增只读 Futu OpenD 美股/ETF 快照降级（`adapters/futu_snapshot.py` + `scripts/futu_snapshot_worker.py`）：隔离 `data/futu-runtime/.venv` 一次 `get_market_snapshot` 取一批，进程内缓存/单飞/节流 + 整段 deadline；进入 TradingView → Futu → market adapter 降级链，可配置开关、尊重显式 `QUOTE_PROVIDER`；源时间按 America/New_York(DST) 解析，`pre/after` 仅作「最近一次记录」锚点不冒充当前，安全错误码不泄密。实测 4 标的（NVDA/AAPL/MSFT/XLK）真实只读快照 RET_OK，XLK 判 ETF；不替代历史 K 线/逐笔/期权/其他市场。
- 日历去全局锁、按 symbol/date 单飞、约 4s 预算：冷 17.66s → 1.39s（`partial`，343 events，慢源 unavailable 不丢整表），温 0.027s；vintages 改 batch 读取。
- history/signals 各自 deadline（12s/15s）+ 缓存；signals 历史 stale 仍强制 HOLD/size0，options/filings 超时标 evidence_gaps。
- 前端：header 分离连接状态与报价质量（自选 ok/过期/缺失计数，「连接在线 · 暂无新行情」）；MarketOverview/MarketTrends 显性 stale 与源日期；「每分钟更新」→「每分钟检查」；engine「本地证据推理」→「MarketPilot 证据深研」，task.kind 中文（深研/回测）；`document.hidden` 暂停/恢复轮询。
- 修正审计产物错误归因与单位（calendar 非串行而是全局锁、signals 非全链串行而是 history 前置、重复轮询为误报、导航 41.7 是 ms、冷/热未清缓存）。

验证：改前相关测试 43 passed；改后 `pytest tests -q` **233 passed**（新增 21 项边界测试：并发单飞/冷却/期限覆盖锁/取消、calendar 部分源+不同 symbol+manual+vintage+watchlist、Futu 0/NaN+ET/DST+旧 after+worker 失败+缓存原源时间+禁 trade、signals stale HOLD/size0）。`npm --prefix frontend run build` 通过、`scripts/check_personal_home.cjs` 通过。重启经 `marketpilot_local.py`（重启前 `active_tasks=0`、managed PID 持有 8787），只重启 MarketPilot。隔离浏览器截图 `data/review-20261008/after-home-desktop.png` / `after-home-mobile.png` / `after-market.png`，拦截 `POST /api/intelligence/watch`，无 console 错误。真实限制与未测边界见 [架构评审](ARCHITECTURE_REVIEW_20261008.md)：Futu 快照为拉取式非实时推送、延迟未核验、Vibe REST 8899 仍不可用、付费/权限缺口保留。

## 2026-10-08 独立验收后的必要修正（新会话）

前次实施 session-825db46c 已 completed、233 tests 通过，但 Codex 故障模拟发现漏项；本会话定向修正（改前原样备份 `data/review-20261008/before-final/`，保留并发改动与既有产物，无 git、无私密 `.env`/凭据读取、无真实自选/任务/manual/vintage 删除、无依赖安装/上游重启/真实研究回测交易）：

1. **Futu 单飞/close**：单长活 worker + `pending`/`inflight` 双映射，飞行期同 symbol 共享 Future、跨窗口新 symbol 续批不重复启动、close 取消并 await worker 且完成所有等待 Future（no unhandled task）；节流改有预算排队，`cooldown` 仅真实失败；worker 整批被拒时逐 symbol 隔离，`BRK-B` 等不污染有效 symbol（`symbol_missing` 走已有市场路径）。
2. **signals 安全**：所有 stale 返回路径统一 `HOLD / size_pct=0 / entry/stop/take_profit=None / stale_price_evidence`，不改写原缓存时间/元数据、不把 stale 变 ok。
3. **通用失败退避**：`cached`/`bounded` 按 key 有界短失败冷却（2s，ledger 有界），过期 key 失败不连续重 fetch，冷却过期恢复、不同 key 不互堵、取消正常传播。
4. **history 整体 deadline**：完整链（锁排队+fetch+enrichment）包进 deadline，超时回退保留旧 bars 可用性标记与 indicators。
5. **Futu 类型契约**：`asset_type` 改官方 `get_stock_basicinfo.stock_type`（只读、同连接、不开订阅）分类，`equity_valid=false` 不再判 ETF；缺失/其它保持 `unknown`，加 `observation_basis=market_snapshot` 与源能力说明。

验证：`pytest tests -q` **255 passed**（前次 233，新增 22 项边界测试）；本次无前端改动，故不重复 build。详情见 [架构评审](ARCHITECTURE_REVIEW_20261008.md) 第九节。

## 2026-10-08 文档统一（仅文档，无代码修改 / 未重跑测试 / 未重启服务）

将架构评审主报告正文统一为最终实现（此前仅第九节独立修正、正文仍保留部分旧表述），无代码修改、未重跑测试、未重启服务、未新测 API/行情/模型、未读凭据、未装依赖、无 git/上传/删除/付款动作。改动仅限 `docs/ARCHITECTURE_REVIEW_20261008.md`、`docs/ACCEPTANCE.md` 本条、`data/review-20261008/final-manifest.md` 与文档改前快照 `data/review-20261008/doc-before-final/`：

1. **Futu 类型**：正文实测句改为官方 `get_stock_basicinfo.stock_type='ETF'` 判 ETF，`equity_valid` 不再作类型枚举（只表示权益类字段是否有效）。
2. **Futu 单飞**：正文改为单长活 worker + `pending` 排队 / `inflight` 派发中共享、运行中 `close()` 取消并 await worker、有预算排队节流（正常后一批不打 source_backoff）、通用失败冷却（`FAILURE_COOLDOWN=2s`、ledger 上限 1024）。
3. **history/signals**：history 完整链（key-lock 排队 + fetch + enrichment）12s；signals 所有 stale 路径统一 `HOLD / size_pct=0 / entry/stop/take_profit=None / status='stale_price_evidence'`。
4. **测试口径**：233 passed 标为首轮历史验收；主验收结论清晰为 255 passed。
5. **benchmark 措辞**：history 冷/温改首次/重复（未清缓存）；calendar 保留阶段记录、明确「代码改动+上游恢复」共同影响、现场 1.39s 与 mock ~4s 预算分开表述。
6. **新增 Codex 现场抽查证据**：`/api/calendar/SPY` 0.056s、`partial`、343 events，BEA/Fed/Nasdaq/Trading Economics/dividends/splits ok，BLS/IR unavailable；保留先前 0.027s（重复）/ 1.39s（冷）。
7. **归档/快照一致性**：GitHub 归档 private=true/visibility=private、8 个上游项目公开、根 `stock/data/review-20261008/` 原始快照保留不删。

主验收结论不变：255 passed。详见 [架构评审](ARCHITECTURE_REVIEW_20261008.md)。


## 2026-10-09 归档金融方案对比与隐藏请求修正

127项归档范围逐项核对，51核心+22外围形成73份详细比较，54排除项保留理由；4个当前404仅历史证据。报告与方法见 FINANCE_SOLUTIONS_COMPARISON.md。当前后端基线255项通过（9项既有lxml弃用警告）。修正隐藏页面新挂载/强制刷新仍发HTTP请求；针对性客户端检查和生产构建通过。数据权限与竞品真实性能未统一运行验证，不将文档声明当实测。

同轮收尾：新增复现快速隐藏/切回的中止结算竞态，原代码检查失败；修正resumeAll的单次立即重试标记后通过，前端再次构建通过。没有放大为重复或重叠请求。报告检索/来源绑定/73与127计数/4截图与319-390px窄屏已实际检查。

## 2026-10-09 三批改进部署与文档收尾（仅文档与重构建，未改代码/测试）

三批代码改动已由独立验收；本会话只做部署与文档收尾，未改业务代码或测试、未读凭据值、未发布、未发送/交易/付款。改进内容、测试口径、生效范围与回滚见 [Flash 改进批次记录](FLASH_IMPROVEMENTS_20261009.md)。

- **部署**：重启前 `GET /api/tasks` active=0（16 条历史：completed 10 / failed 4 / cancelled 1 / interrupted 1；不输出任何用户问题）；用既有 `marketpilot_local.py stop`（先校验 PID 10887 归属 `-m uvicorn marketpilot.app:app` 才发 SIGTERM，端口 2 次检查内释放）再 `start`。先以 PID **47023** 监听 `127.0.0.1:8787`；12:15:47 该进程被 SIGTERM 优雅退出（server.log 记录 `Finished server process [47023]`），同一 `start` 命令随即重启为 PID **47980**（当前唯一监听者，pidfile 一致）。`/api/health` 200（`vibe` 仍 `unavailable/ConnectError` 8899，`paper_orders_enabled=false`）。未重启 DSH/Vibe/Jev/MiroFish，未编辑安装/配置/凭据。
- **只读探针**（均为 GET，未启动研究/回测/下单/发送）：
  - `GET /api/data-capabilities` 200，按数据集给出 asset_scope/endpoints/时间语义/权限与 gaps；`exchange_realtime=unknown`，公开回退不等于交易所实时授权。
  - `GET /api/research-preflight/XLK?research_profile=financial` 200：`read_only=true`、`llm_calls=false`、`external_requests=false`、`task_started=false`；identity `asset_type=etf`、`company_financials_owner=null`、`company_financials=not_applicable`、`currency=null`、`exchange=null`；`cost.status=unknown`，ETF 发行人/费用为 `gap`（确认：ETF 无单一财务公司、费用未知）。
  - `GET /api/research-preflight/TSLL?research_profile=financial` 200：`asset_type=etf`、`underlying=TSLA`、`company_financials_owner=TSLA`、`underlying_company_financials=applicable`；币种/交易所仍 `null`、费用 `unknown`。
  - `GET /api/market-dashboard?min_cap=1e9` 冷 **2.965s**（在 6s 源预算 + 1s 收尾、总上限 7s 含排队之内，且为首次慢源但 `status=ok`）→ 同 `min_cap` 复取 **0.006s / 0.037s** 命中 5s TTL，`retrieved_at`（…56.437254）与 `timestamp`（…56.437250）保持不变；换 `min_cap=5e10` 得到独立条目（`retrieved_at=…00.667787`），证明按 `min_cap` 隔离。
  - 探针后再次 `GET /api/tasks` active 仍为 0，确认未启动任务。
- **复验**：`.venv/bin/python -m pytest tests -q` → **290 passed, 9 warnings in 9.62s**（9 项均为既有 lxml `strip_cdata` DeprecationWarning，无隐藏警告）。报告 `reports/finance-solutions-20261009` 按报告内 AGENTS.md 命令 `data-app.mjs build --project-dir … --separate-data` 构建成功（`buildKind=separate-data-v1`、`moduleCount=6`、`assetCount=4`、`htmlSha256=872bf3d9…`、`snapshotSha256=d850459c63410788…`）；`http://127.0.0.1:8791/` 静态服务直接读 `dist/`，实测 `GET /` 200、sidecar 875237B 的 sha256 与构建 `snapshotSha256` 一致，内容已含更新后的 290 passed 与研究准备条目。

## 2026-10-09 报价语义文案修正、字号下限与重新部署（291 基线）

上一条记录三批改进的部署收尾；本条记录最终收尾：**仅一处必要代码文案修正**，其余为前端已落地项的重构建、重启与只读复验。未改业务模型、未新增业务实现、未读凭据值、未发送/交易/付款/删除。

- **代码改动（唯一）**：`backend/marketpilot/capabilities.py` 的 `us_monetary` 记录把 `"本机没有官方宏观数据源"`（过宽断言——本机另有经济日历与官方日程入口）改为 `"本报价模块不提供 CPI/非农/利率决议发布值；经济日历与官方日程为独立入口，不用报价替代统计"`。**保留** 7 项报价（DX-Y.NYB 美元指数/点、EURUSD=X 欧元/美元、GBPUSD=X 英镑/美元、JPY=X 美元/日元、^TNX 美债10年、^IRX 13周、CHF=X 美元/瑞郎）及单位、Yahoo Finance chart 来源、`regularMarketTime` 源侧时刻与时段语义、非周月序列声明，且**不宣称实时**。
- **字号与配置文案（上节已落地，本节复验未再改）**：能力目录可见正文 **13px**、次级/键名/徽标 **12px**、卡片标题 14px（`frontend/src/components/dataCapabilities.css` 为 12/13/14 三档）；`DataCapabilities.tsx` 写明"未显式配置（默认/上游来源未探测）"并注明**"未显式配置"不等于不可用**（Futu 等有默认值、LLM 有上游配置回退），"已显式配置"也不等于授权或实时，页面不显示配置值。
- **测试**：`tests/test_capabilities.py` → **13 passed**；本批次声明的全量基线为 **291 passed**（290 → 291，新增报价语义回归检查）。收尾实测时工作区已被并行的情报审计批次扩充（新增 `tests/test_intelligence_acceptance.py`、`tests/test_vibe_run_discovery.py` 等），`pytest tests -q` 当前实测 **337 passed, 9 warnings**（9 项均为既有 lxml `strip_cdata` DeprecationWarning）；291 是本批次声明基线，337 是收尾时工作区总数，两个口径不同、不互相覆盖。
- **构建与部署**：`npm --prefix frontend run build` 生产构建通过（`frontend/dist`）；部署前 `GET /api/tasks` active=0（16 条历史：completed 10 / failed 4 / cancelled 1 / interrupted 1；不输出用户问题内容）；既有 `marketpilot_local.py stop`（校验托管 PID 归属 `-m uvicorn marketpilot.app:app` 后才 SIGTERM，1s 内端口释放）→ `start`，首轮 PID **47980**；承载该 `start` 的后台收尾作业被宿主结束后进程退出（`server.log`：`Finished server process [47980]`），用**同一脚本**再次 `start`，最终 PID **52572** 监听 `127.0.0.1:8787`（分离运行，存活已跨命令复验），`/api/health` 200。仅重启 MarketPilot，未重启 DSH/Vibe/Jev/MiroFish，未编辑安装/配置/凭据。
- **只读复验（GET，未跑研究/回测/下单）**：`GET /api/data-capabilities?dataset=us_monetary` 200 且返回新文案（旧断言不再出现）、`code_contract=...market_sentiment.py:MONETARY`；全目录 11 条记录里带 `required_config` 的 7 个数据集，API 返回的 `value` **全部为 `null`**（源码 getter 不导出配置值）；`GET /api/research-preflight/XLK?research_profile=financial` 仍 `read_only=true / llm_calls=false / external_requests=false / task_started=false`；探针后 `GET /api/tasks` active 仍为 0。
- **成本口径**：本轮预算 **¥5**；当前已记录完成回复按高峰价**保守估算 ¥2.33345744**（不含 title 生成与后台开销，**非发票、非硬限额**；金额是声明值，本机桥无实时硬金额计费器）。本轮不触发业务 LLM/研究/交易，收尾通过收费 DSH Flash 执行。
- **真实限制**：供应商实时授权与延迟、逐笔/机构持仓、点时基本面、付费源可用性未验证；本轮金额为估算而非发票。Vibe 8899 在本轮首次复验时 `unavailable/ConnectError`，15:01 复测时上游已自行恢复 `status=ok`（外部变化，非本轮改动），仍应按上游可用性单独验收。

## 2026-10-09 情报链路修复：独立上线验收

上方同日审计/验收内容属于改前或前批历史。本节为修复后现场结果，代码由 DSH Flash/Low 执行，Codex 独立验收。

- 后端全量 **337 passed, 9 warnings**；9 项为既有 lxml 弃用警告。新增独立契约覆盖费用并发、跨日与重启、取消/缺用量、桥接记录、新闻 GET 不收费、ETF 来源时间及未计量原生引擎禁止执行。前端生产构建与 `check_client_requests.cjs` 通过。
- 已用既有启动器重载 MarketPilot；只读新接口、生产 UI 与费用入口已现场核验。预算未配置，`daily_limit=null`，页面深研按钮禁用；新闻采集与历史读取正常，不自动设置业务预算。
- Futu 真实样本 `2026-10-09 03:12:21.115` 正确转换为 `2026-10-09T07:12:21.115000+00:00`；仍保持 `delay_level=unknown`，毫秒时间正确不等于完成实时延迟验证。
- Vibe REST `127.0.0.1:8899` 已恢复（health/OpenAPI 正常）；调度研究与消息通道关闭。CLI就绪、REST在线、实际研究执行验证分别展示，没有发起新回测或研究。原有本地9份历史产物与REST目录合并后10份，原metrics与code_sha256全部保持。
- 共享本机预留账本覆盖 MarketPilot 模型与 Vibe 桥；不包含其他工具/平台账户全部消费。默认未设金额时拒绝收费；缺用量/取消保守保留，跨日未结占额度，原生Dexter暂停直连，深研使用明确标记的受控证据引擎。此为本机保守预留控制，不是平台账户硬上限。业务默认模型仍 `deepseek-v4-pro`。
- 情绪分析复用已有事件，浏览GET不生成付费摘要；无事件返回pending。原有15次模型记录仍保留，现场最近记录为2026-10-09T04:12:46Z，修复期间没有新增业务模型请求。
- BLS官方RSS仍被本机访问拒绝，已展示access_denied和增加至少900秒退避，未绕过限制。SEC真实联系身份尚未提供，未编造User-Agent。DCF与通用组合数值模块未新增；上游DCF playbook不等于已验收的数值服务。

## 2026-10-10 Flash快析链路优化

快析Flash、深研Pro；去除前置行情、复用预算通过后创建的HTTP连接，短提示保留证据并采用按需深研；活动状态每秒轻量轮询，空闲10秒。342 passed / 9既有lxml warnings，生产构建和客户端检查通过。5条相同材料单次Flash对照7.855s→2.806s，引用有效并覆盖5/5；不同输出深度和冷/热连接混合，非SLA。详情见FLASH_RESPONSE_OPTIMIZATION_20261010.md。

## 2026-10-15 事件组装批读与来源归属

SQLite逐条元数据读取改为批量，同来源状态请求内只算一次；官方链接和正文/哈希/时间绑定，保留组首次发现和跟踪状态，官方无摘要不冒用媒体摘要。冻结2000条输入，旧新各5次NVDA结果120条哈希一致，查询325→3，中位约80→43ms，仅本地组装。348 passed / 9既有lxml warnings；未改前端、未付费调用，生产重载health200。日期敏感的宏观测试改为固定时钟并覆盖fresh/stale，不修改生产过期策略。详情见EVENT_READ_OPTIMIZATION_20261015.md。

## 2026-10-15 历史快析读取容错

已修复：历史报告结构不完整、影响字段缺失、方向/强度值非法或类型错误时，跳过坏记录，事件回退为原有规则初筛；不删除或改写原始历史报告。新增7项形态回归，完整生产测试 **355 passed, 9既有lxml warnings**。未改前端，无模型/DSH费用。仅重载MarketPilot，未开启生产模型预算。


## 2026-10-15 快析候选、规则分流与覆盖提示

已实施并重载：候选方向独立保留，未知/未来/观点进入待核实，已知旧材料归历史；逐事件影响标签缺失时规则补位，不自动重试收费。历史报告只读补算覆盖，输入范围缺失不显示完整，摘要/情景不计入标签覆盖；坏历史记录及最新报告漏标签不借旧模型判断。原始报告与来源时点保留。

完整后端369 passed（9既有warnings），独立契约25 passed；最终文案相关82项复查和前端构建通过。健康、TSLA/TSLL接口200；343px实际页面无横向溢出，旧摘要与标签覆盖提示可同时阅读。生产模型日预算仍未配置，无生产付费研究。本批DSH完成回复峰价估费约0.864038元（新增授权2元，非最终账单）。详情见[本批验收记录](QUICK_DECISION_GUARDS_20261015.md)。

## 2026-10-15 公开公式多周期研究台

新增个股“多周期研究”：EMA21/55/144（SMA种子）、严格五根延后确认分型、ATR14与固定缓冲的关键位突破观察候选。5m/15m、15m/1h、1h/1d共同时点计算；两个来源抓取时点取早，未完成bar不参与，来源时间/延迟/币种独立展示。双图同步十字线/窗口与回放，少量标记及逐项条件解释，旧单图保留。全部本地计算，无新增DSH/Flash调用；未实现成交收益回测，不展示虚构PF/胜率。

完整后端384 passed（9既有warnings），新增15项反例/手算/时序检查；前端构建、MTF时间同步、原图表视口及客户端请求脚本通过。TSLA三个周期组合接口200；真实历史截面无未来K线，343px及1280px布局无横向溢出，原生拖拽、缩放、游标清理、逐根/自动回放和候选定位已检查。详见[公式与验收记录](PUBLIC_MULTI_TIMEFRAME_SPEC_20261015.md)。


## 2026-10-16 金融数据与量化平台改进

参考既有 73 方案比较及新核对的 14 个相关高 Star 平台，落地只读量化实验工作台：10 个真实 run、筛选排序、最多 3 项输入/指标对照、代码哈希、资金曲线、对照 JSON 导出与研究配置入口；不同标的/期间明确提示，币种/滑点/复权/数据版本未知不补造。回测目录跨根去重、坏指标逐字段置 null、REST 公开元数据白名单已加固。改前 384 passed，改后 **388 passed, 9 既有 lxml warnings**；实验 helper/真实 TSX 和共享请求检查、前端生产构建、桌面与390px窄屏验收通过。服务已由既有启动器重启为 PID32951，重启前后无活跃任务，保存任务仍16条，无新增模型/回测任务。详见 [本轮记录](PLATFORM_IMPROVEMENTS_20261016.md) 与 data/finance-platform-review-20261016/live-verification.json。历史run仍缺部分输入版本信息和独立样本外/前视偏差验收，不能把记录存在视为策略有效。

## 2026-10-16 本地逐笔成本回测

已部署：多周期研究新增本地成本回测，使用完整候选，下一根开盘模拟、成交量限制、双触止损优先、跳空与借券费、未平仓盯市、固定参数时间留出、逐笔与权益曲线、不可变输入快照及JSON导出。报告与草稿参数、图表时点分离，切换周期隔离旧请求。多周期无指标缓存返回单图后会补算指标，保留来源时间。

完整后端411 passed（9既有warnings），前端构建和客户端检查通过；真实TSLA报告、完整快照重放、浏览器下载哈希、理论做空费用及343/1280pxUI已检查。默认仅做多固定快照12笔、净收益约-3.42%、PF约0.27，后段仅2笔，不能作为策略有效性证明。无新增DSH/Flash调用、订单或付费Vibe任务。详见[本批验收](MTF_COST_BACKTEST_20261016.md)。

## 2026-10-16 撮合资金与共享成交量约束

修复跳空开盘后未重检配置资金占比、同根进出独立重复使用参与率额度的问题。撮合升级v2，意图仅缩量、含费资金复核、逐根共享量预算；v1历史报告可读且有旧规则警示，原导出不变。新逐笔/权益记录保留预算与执行量证据，不改变信号公式或优化收益。

专项29、全量418项后端测试通过（9既有warnings），前端构建和客户端请求检查通过。真实v2运行及约束复核通过，旧1.42MB导出SHA256未变；UI新旧标签及预算详情已检查。原冻结默认样本亏损-3423.14不变。无新增DSH/Flash调用。详情见[约束修复验收](MTF_EXECUTION_GUARDS_20261016.md)。

## 2026-10-16 多周期报告冻结输入复核

修复逐笔定位使用当前历史行情而导致原报告输入漂移的问题。新增只读快照图表接口，定位、逐根和末尾回放全部绑定保存输入，校验数据与参数指纹、公式版本及逐根完成口径；异常停止复核，不自动换源。复核中禁用当前数据新回测，取消并隔离迟到响应；退出与切换报告恢复当前数据模式，上方当前报价独立标识。

完整后端431 passed（9既有warnings）、生产构建及四项前端检查通过。实测同一时点原输入522／174根，当前源515／171根，证实旧路径不等价；修复后原价、完成时点、候选与证据哈希一致，原1.42MB导出哈希未变。浏览器逐根请求只走快照接口，报告切换、末尾截止、343／1280px及控制台验收通过。已重载本地服务；本批Codex直接执行，无DSH／Flash付费调用。保存输入可复现不等于旧交易时点的数据可用性已验证。详情见[冻结复核验收](MTF_SNAPSHOT_REPLAY_20261016.md)。

## 2026-10-19 多周期回放计算去重

历史回放完整时间轴不再重复计算全量EMA、ATR、分型与证据哈希，复用原有来源校验，保持指标和快照完整性。冻结TSLA四个历史位置及最新截面各旧新交替7次，全部输出含内部字段相等；历史位置本地复核中位耗时降低约10%～48%，最新截面基本不变，不能当成端到端或Flash提速比例。

完整后端435 passed（9既有warnings）；实际生产四个快照位置200且与原实现响应一致，原导出哈希未变，health正常。本批后端修改，无前端改动，未重复构建；使用原启动器重载，无DSH／Flash调用。详见[实验与验收记录](MTF_REPLAY_PERFORMANCE_20261019.md)。

## 2026-10-19 回放拖动请求合并与连续显示

修复滑块变化立即请求、等待期间图表及控件卸载的问题。滑块180ms停顿或松手／键盘释放后提交，隐藏及切换上下文取消草稿；等待时保留同上下文已校验的上一截面并明确标注旧图与目标时间，错误／不匹配响应停止显示，增加回放游标归属检查。

真实TSX受控测试20次输入合并1次提交，隐藏、卸载、失焦去重及迟到响应隔离通过；其余四项前端检查与生产构建通过。真实页面2500ms临时延迟下保图提示正确，原生拖动只有一个快照请求，逐根／键盘回放、343／1280px与控制台检查通过，临时设置已恢复。无后端改动、无新增模型调用；未重复后端全量测试。详见[交互验收](MTF_REPLAY_INTERACTION_20261019.md)。

## 2026-10-19 情报正文归属与摘录保留

深研正文限定在实际输入事件集合内；网页缓存绑定事件、URL、标题、输入与正文指纹，旧／损坏缓存不冒充当前正文。用户摘录按完整内容指纹保留，不受网页一小时缓存期限影响，不以当前网页静默替换。HTTP错误页不可作为公告正文；最多两槽共享HTTP并行，保持顺序与失败隔离。

新增12项，相关69项、完整447项后端测试通过；23项警告均为既有lxml弃用提示，新正文解析用例增加14次触发。模拟两份各100ms正文等待，旧新各7次中位206→103ms，仅为受控正文准备环节结果。已重载MarketPilot，health／情报GET 200，16份既有快析及多周期回测快照payload哈希不变；无生产模型或额外正文抓取，无前端改动。详见[正文证据验收](NEWS_DOCUMENT_EVIDENCE_20261019.md)。

## 2026-10-19 Flash 快析缓存复用

快析缓存改为股票＋完整签名的SQLite索引查询，不再受最近12份历史窗口限制；复用前校验结果结构、模型及输入归属、引用与重复标签，坏候选保留并跳过。新旧结果共享引用校验，原签名及报告保持。

新增13项，完整460项后端测试通过（23项既有lxml提示）。旧报告后新增15份无关报告，再重复请求5次，离线模型桩额外调用由1次变0次，新流程均返回原报告；非整体费用节省比例。已重载，生产签名索引实际生效、健康／情报GET正常，16份既有快析及回测payload哈希不变，模型记录仍15条。无生产付费调用、无前端修改。详见[缓存复用验收](QUICK_CACHE_REUSE_20261019.md)。

## 2026-10-19 情报标签证据版本一致性

标签挂接与快析缓存使用共享归属校验，不再仅凭ID／文字哈希把旧模型判断转移到日期、来源或关联角色已变的材料。资料不全、重复输入／标签回到规则初筛并说明原因，不借旧标签或自动重试；缺字段的新快析在调用前拒绝，单纯抓取／健康更新仍可复用相符标签。原报告保留。

新增19项，完整479项后端测试通过（23项既有lxml提示）；合成媒体→官方来源对照消除错误候选迁移。已重载，当前120条TSLA资料字段完整，新状态在生产GET返回；16份既有快析／回测payload哈希不变，用量记录仍15条，无生产模型调用。无前端代码改动，未重复构建／布局检查。详见[标签归属验收](NEWS_LABEL_LINEAGE_20261019.md)。

## 2026-10-19 快析取消与终态恢复

修复未开始即取消、终态保存失败导致占位不释放，以及后台状态线程写入覆盖取消终态的问题。终态原子恢复副本、pending内存读取、启动重存与存储专用重试入口已补齐；保存重试不调用模型，不把新采集材料当原任务重推理。两处存储均不可写时明确提示仅内存保留。

新增15项，完整494项后端测试通过（23项既有lxml提示），前端构建、请求检查、真实TSX保存按钮检查通过。故障对照由queued／running卡住变为正确取消或completed＋pending可读，重存模型桩次数不增加。已重载，健康及情报接口正常、343／1280px与控制台检查通过；16份既有快析／回测payload哈希不变，用量记录仍15条，无生产模型调用。详见[任务恢复验收](QUICK_TASK_RECOVERY_20261019.md)。

## 2026-10-19 自动快析接纳与采集隔离

采集成功先独立保存，自动调度失败不再改写来源健康或套用模型限流退避。单实例自动接纳加锁并先持久化滚动一小时次数，写入失败不调度；缓存／任务合并释放预留，不确定失败保守保留，缺账本／未配置额度／需复核时暂停。情报接口单独解释自动状态，既有来源缺口入口显示原因。

新增17项，完整511项后端测试通过（23项既有lxml提示）。隔离对照消除模型错误导致的假来源故障，计数写入失败的任务桩接纳由1次变0次。已重载，原自动开关true保持、预算仍未配置，实际API／页面显示budget_paused；历史16份快析／回测payload与15条模型用量记录不变。无生产模型调用、无前端代码改动，实际343／1280px和控制台检查通过。详见[自动接纳验收](AUTO_QUICK_ADMISSION_20261019.md)。

## 2026-10-19 情报前端异步操作隔离

阻止已卸载／换股／切换模式后的迟到深研响应强制切页，保留后台任务；手选历史报告优先，旧回调不清掉新的停止状态。重复提交同步抑制、回执校验股票与编号，保存／停止异常统一处理，示例文字改为当前股票。

真实TSX延迟响应、保存按钮、共享请求三项脚本及生产构建通过；TSLA手选报告跨模式保留，AAPL不带入TSLA历史，343／1280px与控制台验收通过。无后端改动或重启，未重复后端全量测试；32份既有快析／回测／任务payload哈希不变，用量记录仍15条，无生产模型调用。详见[操作隔离验收](NEWS_ACTION_ISOLATION_20261019.md)。

## 2026-10-19 情报费用状态与只读缓存

费用状态在主流程可见，已知不可用／未知时阻止新快析与深研，后台也在接纳前核验；自动快析共用余额判断。保留免费缓存GET，命中显示原报告、未命中不创建任务；采集、历史、停止与重存不受新分析门控影响。选择不完整不冒用子集，快析单次最多六条明确检查，预算不自动设置。

新增13项，完整524项后端测试通过（23项既有lxml提示）；四项前端检查与生产构建通过。实际未配置金额时深研禁用、缓存可读，未命中GET明确零任务／零模型；完整网络片段无分析POST，343／1280px与控制台验收通过。已重载，32份既有快析／回测／任务payload哈希不变、用量仍15条、业务预算仍未配置。详见[费用入口验收](NEWS_BUDGET_ENTRY_20261019.md)。

## 2026-10-19 新闻逐条准入与发布时间口径

Yahoo／RSS／Finnhub 坏条目单独计数、有效新闻继续入库，部分可用与整源失败／非新闻过滤分开显示。拒绝将无时区日期解释为本机时间，缺失／非法／未来日期保留未知及原始文本；未知日期不冒充新突发。部分可用状态随周期过期，事件合并保留最佳真实来源状态，部分批次不启动自动快析。

新增26项，完整550项后端测试通过（23项既有lxml提示）；生产构建、实际TSX状态检查和既有异步操作检查通过。已重载，实际AAPL来源面板、343／1280px和控制台检查通过；32份既有报告／回测／任务payload哈希不变，用量仍15条，业务金额仍未配置。未在生产注入坏条目；异常路径通过隔离样本验证。未追溯改写旧发布时间或验证新增付费／社交来源。详见[新闻准入验收](NEWS_INGESTION_QUALITY_20261019.md)。

## 2026-10-19 情绪增量计算与统计口径

本地FinBERT按精确标题缓存纯评分，批内／并发去重，只算变化；保留当前证据字段，LRU最多2048项，worker关闭／退出／取消清空，完整核验响应后接纳。新闻热度支持v2／v3，按真实发布时间窗口统计并分开报告观察时间；跨版本标题去重、异常／冲突分数不冒充确定值。情绪趋势仅比较v3范围，不混入旧v2基线。

新增28项，完整578项后端测试通过（23项既有lxml提示）。离线真实模型20标题暖样本：重复评分约63–64ms降为0.04–0.06ms，改一条约65ms降为14ms，逐条差低于1e-6；仅代表本地评分阶段，不外推Flash或整站速度。已重载，只读热度API明确标注7份旧快照stale；v3接纳和趋势范围由隔离样本／真实Service调用验证。32份历史报告／回测／任务payload哈希不变，用量仍15条，业务金额未配置，无生产模型调用。无前端改动，未重复构建／布局检查。详见[情绪管线验收](SENTIMENT_PIPELINE_20261019.md)。

## 2026-10-19 Flash准备与情报读取

快析准备跳过旧报告／列表标签，完整页历史单读，摘要不再依赖报告、标签和不返回的费用状态；费用接纳门控保留。为新闻实际COALESCE排序增加表达式索引，消除全表临时排序。补充接纳、输入、写状态、请求预留／连接／解析阶段耗时，失败／取消保留已发生HTTP耗时；区分用量行的记账前计时与成功任务的完整客户端等待，不补造旧计时或纯模型时长。

新增12项，完整590项后端测试通过（23项既有lxml提示）。冻结9222行新闻各10次暖样本：快析输入63.467→32.232ms、摘要64.547→31.925ms、完整页63.959→40.805ms，输入签名／证据／完整标签与报告一致。已重载，实际索引生效；各5次HTTP样本摘要68.435→37.828ms、完整76.146→52.351ms，不外推Flash或长期SLA。32份历史payload哈希不变，用量仍15条，业务金额未配置；无生产模型调用或前端改动。详见[Flash准备验收](FLASH_PREPARATION_20261019.md)。

## 2026-10-19 模型取消与账本衔接

直接LLM与本地Vibe桥在取消时等待已接纳的预留／用量写入／结算完成，再传播取消；预留取消后不发送HTTP，未知费用仍保守复核。修正COMMIT错误被吞导致未确认预留仍可出站的问题，结算失败保留原占额；新记录关联预留编号和HTTP尝试状态。流式断连、响应头失败、未消费流及桥关闭完成清理和记账，保留原错误状态；资源关闭卡住不再无限阻塞结算。

新增22项，完整612项后端测试通过（23项既有lxml提示），包含真实ASGI断连和两路径提交故障。首批六个失败反例全部修复；有用量按真实计数结算，无用量不自动归零。AnyIO补为直接依赖，离线锁更新未改变118个锁定包版本。已重载，32份历史payload哈希不变，用量仍15条、账本仍0行且指纹不变，业务金额未配置；未触发生产模型或注入生产故障。无前端改动，未重复构建／布局验收。详见[取消与记账验收](LLM_CANCELLATION_20261019.md)。

## 2026-10-19 新闻阅读范围与来源搜索

修复实际统计120条却仅能查看40条的问题：保留首批40条，支持逐批追加及已显示数量，筛选／主动查看新消息时重置，跨批次保留选择并维持六事件限制。来源搜索覆盖合并来源，支持大小写与首尾空格；明确检索仅覆盖当前已加载资料。

新增实际TSX阅读检查及五项既有前端检查、生产构建通过。实际AAPL页40→80→120可访问，非主来源搜索返回目标事件；1280／343px无横向溢出，键盘追加／焦点和控制台检查通过，视口已恢复。32份历史payload哈希不变，用量仍15条；业务金额和自动开关未改，无新模型调用。无后端改动／重启，未重复后端测试。详见[新闻阅读验收](NEWS_BROWSING_20261019.md)。

## 2026-10-19 HTTP客户端环境隔离

消除external_client构造期间临时改写NO_PROXY／no_proxy的进程竞态，改用标准库策略解析和每客户端公开transport／mounts；保留原代理、绕过规则、平台回退、TLS、超时、连接限制及显式配置。不修改系统环境或禁用外部代理／证书校验。

新增27项，完整639项后端测试通过（23项既有lxml提示）。交错构造、外部环境更新、实际本机TCP代理／直连／重定向及认证边界通过；当前任务环境映射与旧规范化参考一致，TLS校验开启且环境原样保持。已重载新托管进程，接口正常；32份历史payload哈希不变，用量仍15条，业务金额和自动开关未改，无模型调用或前端改动。详见[HTTP环境隔离验收](NETWORK_POLICY_20261019.md)。

## 2026-10-19 观察归档完整性与中断恢复

观察归档先生成并验证 manifest／条数／hash，再从主库移出；恢复完整校验且拒绝覆盖不同现有记录，使用临时磁盘库控制内存。SQLite 与 DuckDB 之间保留可重放的 pending 操作，镜像失败可按 ID 重试；存在 pending 时暂停 Parquet 导出。CLI 默认只读，真正恢复／重试需 `--apply`，旧观察归档明确标记 legacy_crc_only。

新增24项，完整663项后端测试通过（23项既有lxml提示），含真实CLI预览、双库失败注入与幂等重试。已重载托管服务，健康正常，新操作表总数0／pending0；32份历史payload、21个原归档文件哈希不变，用量仍15条、历史任务16条／active0。无生产清理、恢复、模型调用或前端改动。跨库共同事务、普通保存全路径日志、批次合并及容量监测未宣称完成。详见[观察归档验收](OBSERVATION_ARCHIVES_20261019.md)。

## 2026-10-19 存储与归档状态诊断

新增只读 `GET /api/storage-status` 与前端默认折叠面板，展示磁盘可用、固定数据库/导出文件逻辑大小、归档分类数量与大小、待同步操作及最早时点。修正 SQL 三值逻辑导致的 NULL 状态漏判：`state IS NULL OR state!='completed'` 现同时用于诊断、导出阻断、pending 列表与 CLI 预览；未知状态单列计数并告警。created_at 为 BLOB/不可解析时仅降级时间字段并告警，不再丢失待同步数量。

针对性测试 39 项通过；完整后端 678 项通过（23 项既有 lxml 提示）；前端 `npm --prefix frontend run build` exit 0；离线交互检查 `node scripts/check_storage_status.cjs` 通过（折叠不订阅、展开/关闭、unknown 与 0、partial 下限、错误保留上次结果）。DSH 实施阶段未部署、未重启服务，未调用业务模型；实施本身使用了 DSH Flash。扫描不是 data 目录递归总量，也不是归档正文完整性校验；不自动清理或停机。详见[存储与归档状态](STORAGE_STATUS_20261019.md)。

Codex 后续独立审阅、交互检查及托管服务重载完成，真实接口正常；1280／390px 页面展开、关闭再展开和无横向溢出通过，控制台无错误。32 份历史 payload、21 个原归档哈希、15 条业务用量与 16 条历史任务不变，active=0，业务预算未改。本轮通过现有 DSH Desktop 的经典 Agent 会话执行，未回退或重启 DSH；MCP 桥接仍不可用。模型循环按官方高峰价复算约 ¥0.42，排除标题等额外调用，非账单；DSH 在20步检查点退出，Codex凭实际产物与验证接收本批结果。

## 2026-10-19 快析输入选择与状态读取

先完整合并、排序并限定120个事件，再选择快析的最多6个输入并补齐跟踪／来源状态；保留全部字段、官方来源绑定及失效事件拒绝。准入检查按精确标题与URL有界缓存，动态事件／配置不缓存，原提示、签名、模型、预算与存储方法不变。

新增13项，完整691项后端测试通过（23项既有lxml提示）。同一9324行冻结资料、交替各10次：自动输入38.657→21.069ms、手选38.310→21.171ms，跟踪键158→6；摘要／完整准备39.552→22.530ms、49.976→31.675ms，整个返回内容与签名一致。已托管重载，真实只读缓存查询／摘要／完整HTTP中位46.811→26.186ms、50.434→27.446ms、71.544→45.659ms；改后首个查询102.229ms，不宣称冷启动或Flash整体提速。32份历史payload、21个归档哈希不变，用量仍15条、任务16条／active0，业务预算与开关未改，无生产模型调用。DSH Flash/Low实现与测试，Codex独立验收和补齐文档；两批主循环按官方价复算约¥0.68，排除标题等开销，非账单。无前端改动，未重复构建。详见[本批验收](FLASH_HYDRATION_20261019.md)。

## 2026-10-19 Flash 事件选择与水合专项测试

本批只补测试与文档，未改产品代码（`news_intelligence.py` 与 `news_admission.py` 的 sha256 与本批冻结记录一致）。新增 `tests/test_flash_event_selection.py` 13 项：默认合并排序截 120、quick 自动/手选 6 条来自完整视图、第 121 与部分失效 ID 整体拒绝、乱序 ID 保序、`mget` 只读输出事件 tracking、同事件多来源官方证据整组绑定与状态聚合、180 条原始行不经预截断、关键词/排除词/来源健康/正文与发布时间即时生效、TSLL 底层关联不串、签名随证据变化、准入 LRU 复用/重判/上限淘汰/异常输入不占缓存。

专项 **13 passed**；完整后端 **691 passed, 23 warnings，EXIT_CODE=0**（23 项均为既有 lxml 提示，日志 `/tmp/mp-flash-hydration-tests.log`）。自动、手选、摘要与完整视图冻结返回值一致；前后指标待 Codex 补充，不宣称提速。未部署、未重启、未构建前端、未调用业务模型或上游 API。详见 [Flash 事件选择与水合专项](FLASH_HYDRATION_20261019.md)。

## 2026-10-19 直接LLM空闲连接保留

直接LLM客户端继续惰性复用，空闲保留期由HTTPX默认5秒改60秒，保留100／20池上限；未改并发lane、请求参数、模型、鉴权、预算、取消与记账方法。新增3项真实本机TCP／生命周期回归，针对性69项、完整694项通过（23项既有lxml提示）。独立改前／后真实TCP对照：相隔6.2秒的两次相同请求连接数2→1；明确关闭及无关闭头的服务端断开均用2连接／2请求，无自动重发。已托管重载，健康正常；32份历史payload和21个归档哈希不变，用量15、任务16／active0，业务预算／开关未改，无生产模型调用或前端修改。DSH Flash/Low实现，Codex独立验收；主循环按官方价估算约¥0.16，不含标题等开销，非账单。供应商TLS／代理／Flash端到端收益尚未实测。详见[本批验收](LLM_KEEPALIVE_20261019.md)。

## 2026-10-19 快析进度长等待与回执校验

新增只读updates接口，以单Event在状态落盘/终态收尾后唤醒等待，保留旧状态投影、404及轻量响应。前端用现有useApi包装长等待，严格校验状态/revision，未知状态不当完成，错误保留同任务合法状态、切股和迟到回执隔离，终态停止订阅。取消进度等待不取消模型。

新增10项后端合同，完整704项通过（23项既有lxml提示），5项前端检查与生产构建通过。独立验收先挡下未知状态误判、脚本空订阅计数错误；DSH修复后再补一行TypeScript类型，未隐藏首次构建TS7006失败。真实本机HTTP三组合成任务：额外完成发现延迟663～824ms→1.9～3.0ms，3.2秒任务请求5→2，最终状态投影一致；不解释为Flash生成或真实页面绘制提速。

已托管重载，实际历史任务新旧投影一致、同revision终态立即返回，错误参数422、未知任务404。真实新闻页正常、控制台无错误，未创建收费任务演示；32份历史payload及21个归档哈希不变，用量仍15、任务16／active0，业务预算/开关未改。DSH Flash/Low实现与定点修复，Codex独立验收；已记录主循环按官方价估约¥0.58，不含标题等额外开销，非账单。详见[本批验收](QUICK_STATUS_UPDATES_20261019.md)。


## 2026-10-19 星标方案复用：TradingView 报价合并

基于已核验的 tvscreener OR 过滤协议，在现有适配器内部合并同时到达的报价；10ms 窗口、每批最多20代码、3个在途HTTP、256个跟踪代码上限。保留代码／交易所优先级、来源时间与延迟；重复请求共享，单取消不影响其他等待者，全取消中断IO，429排队复查、截断保守降级。Codex 验收发现并由 DSH 修复异常 worker 退出导致 Future 悬挂的问题。

DSH Flash/Low 实现，Codex 独立相关39项、全量722项通过（23条既有lxml警告）；原解析器与cookie reader AST不变。固定80ms上游的10代码对照请求10→1、整批中位328.315→93.553ms；真实本机TCP／Service／临时SQLite合成对照358.862→163.989ms，各3次，非供应商或Flash端到端提速承诺。单只样本多约11ms等待。匿名真实3代码一请求成功，标记延迟15分钟；重载后本机3个报价GET均200／ok，认证scanner模式streaming、延迟unknown、timestamp=null，不等于实时授权核验。

已托管重载，32份历史payload、21个原归档哈希不变，用量15条、任务16条／active0、归档操作0，业务预算与自动开关未变，无生产模型调用。无前端改动，未重复构建。主循环按官方空闲价复算约¥0.2142，排除标题等额外调用，非账单；修复批次步数检查点后由Codex完成余下验收。详见[报价合并记录](TRADINGVIEW_BATCHING_20261019.md)。


## 2026-10-19 星标方案落地：TradingView K线对照

新增“个股行情→TradingView对照”，显式provider接口、匿名Node worker、六周期、独立缓存和同源指标；标明实际BATS/Cboe One、上市交易所、请求复权／时段、bar起点与未完成标志、延迟未知。由于实测日内OHLC与Yahoo存在差异，保留默认图表和全部回测口径。默认不启动worker，手动进入才读取。

DSH Flash/Low主实现与测试，Codex独立验收并补齐局部竞态／元数据／图表key修复。后端767项通过（23条既有lxml提示）、前端交互检查及生产构建通过；真实1280／390px、键盘周期切换、来源展示、切走卸载与控制台0错误。产品六周期均有真实样本；一次1m超时后正确回收，有界复查恢复，保留失败证据，不宣称恒定可用。重载验明旧进程回收、默认Yahoo零worker、显式请求才创建并复用同PID，缓存保持原retrieved_at。

32份历史payload、21个原归档hash保持，后台新增4个news-revisions归档未改写；业务用量15、任务16／active0，业务预算和自动开关未改，归档操作0。三批DSH主循环空闲价估算约¥0.5986（排除标题等额外调用，非账单）。[完整验收与已知边界](TRADINGVIEW_HISTORY_20261019.md)。


## 2026-10-20 TradingView参考读取断连与暖连接取消

显式TradingView历史GET监听ASGI断连，事件ready避免固定等待；只取消当前读取并等待清理，默认Yahoo／其他任务不接入。worker新增按id协作cancel，先清会话再唯一回执、保留共享client；250ms无可信确认才强制回收，排队取消不影响其他请求，异常／旧帧不进入下一股票。新增会话stop失败反例，改为安全PROTOCOL_ERROR并回收，防止把清理失败当成功。

DSH Flash/Low主体实施，Codex补局部边界、独立相关110项和全量794项通过（23条既有lxml提示）。经Service／临时SQLite／真实TCP的合成控制样本，快源后继等待225.869→88.089ms、慢源2084.982→77.837ms，均保留PID、无失败冷却／残留锁／历史快照写；不外推整站或Flash延迟。真实匿名一次取消约1.043ms，同PID后续MSFT成功、关闭回收。已托管重载，健康、默认Yahoo无参考worker、显式读取同源／缓存、非法provider422通过。

32份历史payload、28个原归档hash保持（后台另新增1个归档），业务用量15、任务16／active0，业务预算和自动标志保持，归档操作0。无前端改动，未重复构建。两个DSH主循环空闲价复算约¥0.2969，排除标题等开销，非账单。[完整验收与限制](REFERENCE_COOPERATIVE_CANCEL_20261020.md)。

## 2026-10-20 星标方案落地：标准化财务参考

借鉴tvscreener公开财务协议，复用已固定的TradingView Node 4.0.0，新增独立one-shot适配器和“财务参考”懒加载页面，一次读取FY/FQ的9项金额。独立缓存/超时/排队/断连回收，默认首屏及Flash热路径不读取，ETF不代查底层。AAPL/NVDA年度金额样本与发行人原表相符，但来源锚点不等于真实报告期；BABA为partial（396/423，27个缺值），供应商USD不充当原始报告币种或FX。原始日期/币种未知保持null，PIT/DCF eligibility为false。

DSH Flash/Low主体实施，页面批在30步检查点停止；Codex独立修正管道flush/尾随帧、指标契约/hash及回执/文案边界后完成上线。后端全量855项通过（23条既有lxml提示），实际TSX交互检查、客户端请求/图表检查和生产构建通过。真实浏览器切周期/分组新增财务GET为0，全部32季度/周期重置、ETF显式底层跳转、卸载恢复默认history、1280/390px无页面溢出、控制台0错误均已核验。生产NVDA首次约1.09秒/缓存约6毫秒，仅是小样本。

32份历史payload、29个原归档hash保持，后台另新增1个归档；业务用量15、任务16/active0、预算和自动标志保持、归档操作0。两批DSH主循环空闲价估算¥0.55084，非账单。SEC原始申报/PIT/DCF仍未完成。[详细验收与证据](FINANCIAL_REFERENCE_20261020.md)。

## 2026-10-20 财务读取的新鲜报价标识复用

页面已有同源新鲜报价时，财务冷读取可省去重复scanner。只读当前TradingView报价缓存，严格核对源/status、ticker/qualified/listing_exchange、缓存updated与来源retrieved_at双15秒；不合格或读取失败走原scanner，不把报价金额/币种/时间当财务，不写报价缓存。ETF、财务缓存、预算、请求取消和默认数据源行为保持。

DSH Flash/Low主体实现，到20步检查点停止；Codex修正测试时钟/线程收尾，并新增先失败的坏source列表/超大时间戳保护后验收。全量909项通过（23条既有lxml提示）。固定等待/6并发样本中位164.949→45.018ms；真实AAPL每组3样本中位777.654→355.644ms，额外scanner1→0、财务hash一致；仅适用于合格新鲜报价命中的冷财务，不外推整站或Flash提速比例。

已托管重载。生产AMZN冷财务623.958ms、FY20/FQ32、quote缓存不改写，SPY本地不适用；默认Yahoo日K保持可读。32份历史payload、30个归档hash、业务用量15、任务16/active0、预算和自动标志保持，无新增归档/归档操作。无前端改动，未重复构建。DSH主循环峰值价估算¥0.23497，非账单。[实现、实验与完整边界](FINANCIAL_LISTING_REUSE_20261020.md)。

## 2026-10-20 星标目录落地：离线证券名称搜索

替换名称查找中重复读取行业热力图的联网路径。FinanceDatabase固定提交7a441e3导出13个美国交易所分片：18110行排除5548个来源标记退市、367个不兼容代码，保留12195候选（6421股票类/5774ETF），MIT许可与原始分片hash保留。懒加载校验/线程锁、8MiB有界读取、稳定排序和12条上限、同代码歧义不可选，查询不触碰Service/行情/Store/LLM；目录分类与本地身份分开，source_as_of未知，目录币种不当财报币种。能力目录新增partial入口。

DSH Flash/Low主体实现到30步检查点停止，Codex新增先失败的5项边界并修复、补齐旧回执保护和局部滚动列表。相关65项、全量937项通过（23条既有lxml提示），实际TSX/客户端检查、最终构建及1280/390px浏览器通过；无页面溢出、内部滚动、自选不自动添加、已有中文别名/空结果/控制台0错误已核验。生产Vanguard热查询10次中位2.715ms，最多12条；不据此宣称整站提速。Alibaba/BABA可查，“阿里巴巴”暂无别名；VTI仍保持unknown/unconfirmed。

已托管重载，32份历史payload、30份归档hash、业务用量15、任务16/active0、预算和自动标志保持，无新增归档/归档操作。DSH主循环峰值估算¥0.47431，非账单。[来源、质量核验、重建与完整边界](SECURITY_DIRECTORY_20261020.md)。

## 2026-10-20 官方日度国债平价收益率曲线

新增独立官方XML适配器与GET /api/official/treasury-curve、30分钟缓存、9秒源/12秒服务预算、流式2MiB上限、429退避、请求断连取消和线程解析。14期限含1.5个月；日期、百分数和bp严格区分，同日/上一观测日对齐，缺值不补零。不会替代^TNX/^IRX报价，也不进入Flash/回测或原有行情缓存。能力目录新增partial入口；页面在债券分类显式展开才读取，按实际期限画曲线，比较纯本地，手机按容器重绘。

DSH Flash/Low主体实现到40步检查点，Codex修正跨年条件、测试预期、空日期/数值溢出、解析线程和页面回执/移动刻度并完成验收。最终978项通过（23条既有lxml提示）、真实TSX/客户端请求检查、生产构建及1280/390px浏览器通过。冻结源与真实产品一致：2026-10-19/上一条10-16，10年−2年38bp、10年−3月88bp，10年变化+6bp。源读取单样本554ms，5次生产缓存读中位2.35ms；不外推稳定提速比例。

已托管重载。展开前0个官方GET、展开1个、比较新增0个、关闭与切走卸载；表格键盘滚动可达30年行，控制台0错误。32份历史payload、30个归档hash、业务用量15、任务16/active0、预算/自动标志保持，无新增归档/归档操作。DSH主循环峰值估算¥0.68427，非账单。旧^IRX日高低0占位另待核验。[完整验收与边界](TREASURY_CURVE_20261020.md)。

## 2026-10-20 全球报价日区间与辅助字段

修复Yahoo ^IRX主报价4.075而日高低均0.0被原样显示0.00的问题。解析器校验辅助字段类型/有限性、负成交量、反序或不包含主报价的区间，异常字段null并带辅助诊断，不从分钟线或官方曲线补数；主报价、前收、涨跌和时点保持。返回层对旧新鲜/过期缓存同样幂等校验，不删key或改写旧payload；页面显示—和说明，合法零值保留。

首轮新回归15 failed/1 passed，修复后相关48项、全量994项通过（23条既有lxml提示）；真实TSX/客户端/Treasury检查、构建、1280/390px浏览器与生产API通过。36个旧全球回执回放仅4个辅助区间受影响（^FCHI/^IRX/^FVX/^TNX），所有主值与源时间不变。实际页面日高低—、前收4.07、源成交量0、主报价仍4.08%（原始4.075），控制台0错误。

已托管重载。32份历史payload、30个归档hash、业务用量15、任务16/active0、预算和自动标志保持，无新增归档/归档操作。本批按Codex小补丁规则直接完成；DSH余额核验过期，未新增付费委派。[完整记录](MARKET_QUOTE_DETAILS_20261020.md)。

## 2026-10-20 利率报价有效域、前收与精度

修复^IRX/^FVX/^TNX被普通价格value>0规则误拒的问题，按现有bonds/%目录闭集接受有限零/负利率；其他价格正值规则不变。前收非正时保留bp变化、相对涨跌幅为null并说明；无合格源时点的零值仍拒绝。合法全零利率区间不当占位丢弃，派生溢出不输出非法JSON。

利率卡片/详情/前收/顶部货币条及图轴统一3位，4.075%与前收4.070、+0.50bp一致；原始正值data与timestamp回放完全保持。图轴精度晚到2→3不重建/不平移。离线零负样本/聚合通过，不宣称生产已观测到零负利率或修改财政部名义CMT方法。

新有效域首轮11 failed/14 passed，相关74项、另8个来源时间边界纳入最终全量1028项通过（23条既有lxml提示）；真实TSX、宏观指标/视窗检查、构建及1280/390px浏览器通过。主值4.075、前收4.070、轴3位与顶部指标一致，无溢出/控制台错误；恢复顶部收起和临时视口。最终后端已托管重载，32份历史payload、30个归档hash、业务用量15、任务16/active0、预算/自动标志保持。无新增DSH调用，余额预检仍等待更新。[完整语义与验收](MARKET_QUOTE_DETAILS_20261020.md)。
# 2026-10-20 全球行情批量传输与缩略线时间间距

DSH官方Flash/Low主体实现，Codex独立修正取消后再加入重复请求及非有限Retry-After退避边界。Yahoo最新报价10ms合并、18只/批、最多2活动任务；流式2MiB、符号双重身份绑定、单飞/深拷贝/取消回收、同源Chart剩余预算回退。保持原1.5秒主源/4秒外层预算、缓存键/60秒TTL、历史OHLC与业务模型预算。缩略线按真实时间间隔绘制，不把供应商稀疏样本宣称为完整分钟序列。

全量1046项通过（23条既有lxml提示），UI构建及真实1280/390px、来源时点/图形、控制台0错误通过。真实Service/临时Store/350ms模拟源三轮中位1509.842→490.229ms，可用24/36→36/36；仅传输实验。真实首轮18/36及生产stale失败已保留；一次有界复查2个源请求36/36约652ms、生产36/36约911ms（1只同源Chart回退），不保证公共来源稳定小于1秒。已托管重载；32历史payload、30归档hash、业务用量15、任务16/active0及业务预算状态保持。DSH主循环空闲价估算约¥0.268，非账单。[详细记录与限制](YAHOO_QUOTE_BATCHING_20261020.md)。

## 2026-10-21 全球历史图表：超时、断连回收、数据校验与布局

历史读取复用6秒工作预算（含键锁/HTTP队列），同键同周期stale兜底保留原时点；路由复用断连监听，切走后取消本请求并等待回收。DSH官方Flash/Low完成解析器实施，Codex独立修正null身份/整列坏成交量/去重复杂度、加入质量提示并扩大分类页图表。1280px图表290→625.46px，手机334px，总览布局保留。

改动前生命周期反例4失败/2通过，最终后端1082通过（23条既有lxml提示），前端真实TSX及构建、1280/390px实机/周期提示切换/控制台0错误通过。真实TCP拥堵实验后继中位473.192→25.632ms，取消源/槽位回收正确；只证明该合成拥堵场景收益。真实^IRX分时283条/partial跳过1条、日K128条/ok均成功，来源时点保留。已托管重载。32历史payload、30归档hash、业务用量15、任务16/active0及业务预算状态保持；DSH16步正常完成，主循环空闲价约¥0.082（非账单）。[联合验收与限制](GLOBAL_HISTORY_LIFETIME_20261021.md)。

## 2026-10-21 X／Reddit 公开帖文摘录入口

用户暂无平台API权限，先完善手工摘录。现短期事件/深研均能保存公开原帖文本，只写本地，不抓社交网站或串联模型。按目标股票＋平台＋postID稳定绑定，别名去重、同标题不同帖分开、全文/版本指纹、ETF同帖不重复确认，未知时间/作者/互动量保持未知，始终待核实。切股票清草稿与迟到回执隔离，正文编辑框全宽多行。

DSH Flash/Low主体到26步检查点，Codex独立修正和收尾；原白名单、付费准入/提示、数据库及历史记录不变。全量1140项通过（23条既有lxml提示），X/Reddit实际API/临时Store＋禁用HTTP/LLM桩均零外部调用、零模型调用；前端交互/构建、1280/390px实机及控制台0错误通过。已托管重载，生产未注入测试材料。32历史payload、30归档hash、业务用量15、任务16/active0及预算状态保持。DSH主循环空闲估价约¥0.169，非账单。[支持格式、用法与边界](SOCIAL_MATERIAL_20261021.md)。

## 2026-10-21 摘录原子保存与完整旧正文

修复并发saved却混配事件/正文、SQL失败孤立事件、旧版本仅含500字摘要三个已复现问题。新增BEGIN IMMEDIATE单事务写事件/正文/旧版本，失败整体回滚；合法旧全文嵌入原revision，读取旧快照必须匹配原指纹，不补造、不回抓。DSH官方Flash/Low在30步内正常完成，Codex独立补齐旧追踪链接/标题空格兼容。原Store方法/schema/归档恢复、模型提示和预算均未改变。

最终1149项通过（23条既有lxml提示）。SQL故障/双Store并发/标题改稿/幂等重存/完整旧正文/篡改拒绝/归档恢复及旧记录兼容均通过；实际API临时Store故障500无孤儿、保存修改200、回读1768字符原文，外部及模型调用0。仅后端变更，未重复构建前端。已托管重载、health=ok；32历史payload、30归档hash、业务用量15、任务16/active0及预算状态保持。官方登录页刷新余额后按现金42.50元保守预检，主循环高峰估价¥0.3166（非账单）。[完整验收与升级前全文缺失边界](MATERIAL_TRANSACTIONS_20261021.md)。

## 2026-10-21 原始正文读取：限时、合并、发布保护与真实源修复

修复10同事件并发重复下载、无总排队超时、迟到HTML覆盖新摘录三个复现问题。整体6秒协作预算含键/共享槽位等待，流式2MiB、解析移出事件循环，保留CPU席位直至实际结束；同文重查缓存并合并抓取，短失败记忆防连击。新SQLite条件发布不能覆盖变化后的事件/缓存或手工摘录，本地摘录不再等待远程锁。

DSH Flash/Low在38步正常完成，Codex补齐准确MIME/兼容退避/队列边界。真实Fed HTTP200但无main/article标签导致旧解析为空，现支持role=main/#article且不重复包含导航；同份真实HTML回放提取695字符并匹配指纹。最终1179通过（34条同类lxml提示），已托管重载、健康ok。三轮100ms源/10同文并发中位517.201→108.151ms、下载10→1，10份均可用；慢源超时样本只返2/3份且明确缺失，不等同模型或整站加速。32历史payload、30归档hash、业务用量15、任务16/active0及预算保持，主循环高峰估价约¥0.691非账单。PDF/完整财报仍未接入。[证据、性能口径与边界](PUBLIC_DOCUMENT_READER_20261021.md)。


## 2026-10-21 免费材料核对：公开摘录与证据准备

短期事件／深研新增“核对材料（不调用模型）”。默认当前筛选6条或显式选择，最多2份原文片段，四种读取状态；保留原始时间／来源／待核实标记，不把仅标题说成全文或事实确认。无业务模型预算也可用，HTTP断连回收；模型分析仍需另行发起。修复切股票／选择／正文变化的旧快照首帧、错误正文版本与异常ID回执，测试加载器使用真实新模块。

后端57项定向、最终1197项全量通过（34条既有lxml提示），四组真实TSX与生产构建通过。首轮1项既有通知测试时序失败，改为模拟模型实际进入后读取游标，取消用例同步修正，保留失败记录；未削弱通知判断。DSH两批在24／36步检查点停止，Codex完成小修和独立收尾；主循环高峰估价约¥1.03，非账单。

已托管重载后端并原子发布前端。真实AAPL预览32.213ms、6条均headline_only，页面如实显示；1280／390px无横向溢出，控制台0错误，切选择立即隐藏旧面板、深研入口可用；修复全局header继承造成的空白。临时浏览器页已关闭、视口已恢复。未向生产库注入合成摘录，模型用量15、任务16/active0、32历史payload、30归档hash及业务预算状态保持。120条同包实验元数据键123→9、无用标签历史1→0、准备中位12.780→2.457ms，仅限该局部场景。PDF／自动社交采集／完整财报与独立事实核验仍未接入。[详细边界](EVIDENCE_PREVIEW_20261021.md)／[界面验收](EVIDENCE_PREVIEW_UI_20261021.md)。

## 2026-10-21 宏观新闻关联质量

不再把attack/fraud/war等标题种类直接视为宏观关联；新增纯标题宏观通道候选（政策／经济数据／贸易能源航运／系统金融／明确军事冲突等），公司/底层/手工社交/主题/排除优先级保留。返回macro_channel并说明“规则候选，尚未确认公司直接暴露”，不增加模型判断或分数。

DSH官方Flash/Low四路径实施，在28步检查点停止，Codex独立补测3失败/12通过后修正战争纪念语境、英国央行/ECB、航运地名与关键矿产等边界；最终175定向、1261全量通过（34条既有同类lxml提示）。没有放宽既有测试或重派绕过检查点。

冻结2000行（宏观源61）回放5标的，既有company/underlying/theme与非macro行匹配不变；移除7条误关联，保留关税消息，新增1条明确导弹袭击地缘候选。这是本地样本，不声称普遍准确率。2000行纯匹配中位9.169→12.492ms，多约3.3ms开销；不宣称本轮Flash延迟或费用下降比例。

已托管重载，health=ok；真实AAPL接口112条、宏观候选2条，误关联刑案不再返回。1280／390px真实页面无横向溢出，传导候选说明可见，控制台0错误；恢复临时视口并关闭验收页。本轮仅后端/测试/文档变动，未重复构建前端。32历史payload、30归档hash、用量15、任务16/active0、业务预算未配置及budget_paused保持。DSH主循环按预检假设单价估算约¥0.301，非账单。[完整证据与局限](MACRO_RELEVANCE_20261021.md)。

## 2026-10-21 公开PDF文本层与用户链接入口

支持明确MIME的公开PDF（8MiB／30物理页／16000字符），文本层隔离子进程3秒预算、超时／断连／重复取消均回收后放槽；HTML2MiB／原6秒总预算保持。实际检查页数、文本页／指纹／截断和读取时点明确，自动事件证据片段仍1200字符且保留物理页。用户可输入白名单PDF链接，提取只追加草稿，核对后另行保存为待核实用户摘录，不调用模型／预算或自动存库。

DSH Flash/Low三批：worker12步正常完成、接入36步及入口28步在检查点停止；Codex独立修正页数误报、创建及重复取消、输出／缓存校验、覆盖字段白名单、全页字符截断、来源归属／标题归一化、首帧旧说明和草稿保护。后端最终1315项通过（34条既有lxml提示），四组真实TSX、构建、真实1280/390px验收通过。首轮8个新路由测试失败因客户端使用未允许的test主机，改用127.0.0.1后11项通过，不改变应用主机限制。

真实Fed 4页115977bytes，离线解析218.588ms，项目HTTP到只读链接预览925.797ms；临时Store四类记录前后0。浏览器实际追加到已有草稿5479字符、4/4物理页／来源日期保留，未保存，控制台0错误，无横向溢出；更换URL旧覆盖说明消失、草稿保留。已托管重载后端、原子发布前端；临时页/视口恢复、无残留PDF进程。32历史payload、30归档hash、业务用量15、任务16/active0及budget_paused保持。

BLS PDF本机403仍不可用；OCR、结构化表格／单位财报口径核验未接入。三批主循环按预检假设单价估价合计约¥0.975，非账单；用户后续确认¥50已单独记入本轮证据，不改变业务预算。[完整记录与来源限制](PDF_EVIDENCE_20261021.md)。

## 2026-10-21 公司财报来源与交互读取队列

修复Apple官网财务报表PDF被旧主机表误拒，新增精确www.apple.com/newsroom/pdfs/及Tesla两第一方资料host规则；不匹配子域后缀／共享CDN。统一URL凭据、片段参数、控制符与路径逃逸校验；ALLOWED_HOSTS原集合和既有调用点保持。DSH Flash/Low在15步正常完成；Codex补4个独立边界反例并通过。当前2000已采集URL，旧／新均允许410条，未意外改变合法现有链接。

Apple官方历史示例4919649bytes、4页、8895字符，项目真实HTTP到预览2398.489ms；临时库4类记录前后0。真实页面首轮超时，排查发现25秒采集和6秒交互读取共用两槽；Codex小补丁将collection_slots／文档fetch_slots分别限2路，共享HTTP6和读取6秒／PDF3秒保持。新增旧队列2个失败反例，隔离后相关192项通过，验证慢采集不挡下载、各类上限与取消互不放槽。NI层总活动上界从共享2变为2+2，仍有界，不扩大HTTP总上限。

最终1380项全量通过（34条既有lxml提示），4组真实TSX及构建通过；托管重载后真实页面有界复查成功，4/4页8895字符填入草稿、未保存／调用模型。1280/390px无横向溢出、控制台0错误，保留首轮失败，不宣称公共源恒定2.4秒。界面增加来源说明和明确标为历史的Apple财报示例。32历史payload、30归档hash、用量15、任务16/active0、业务预算状态保持，临时页/视口复原，无PDF孤儿进程。

Tesla官网IR本机403、资料域名只确认官方引用；NVIDIA动态来源读取两次超时，共享CDN未扩展；Microsoft2025官方年报下载为DOCX，未冒充PDF。DSH主循环按预检假设估价约¥0.153，非账单。[完整来源台账与验收](ISSUER_DOCUMENT_POLICY_20261021.md)。


## 2026-10-23 公开DOCX财报片段与共享解析进程

新增只读DOCX链接入口，优先匹配财务章节及相邻表格，保留正文块锚点、年份/单位与截断声明。严格8MiB下载/32MiB展开、6秒读取/3秒解析及断连回收，PDF共用runner但旧契约保留；精确允许微软官方租户路径，不开放共享CDN通配。用户核对后另行保存为待核实摘录，读取不调用模型/存库。

DSH official Flash/Low三批均在28/32/20步检查点终止；第二批仅完成传输/策略部分，Codex完成薄API/NI及独立验收小修，第三批限定前端。独立三反例修复裸DTD、单元格段落粘连及用户补充丢失；保留首轮失败。最终1418项通过（35警告：34既有lxml＋1重复ZIP夹具），四组真实TSX与构建通过。

真实Microsoft FY2025历史DOCX1044155bytes、1016正文块，输出16块11508字符，含利润/资产负债/现金流表及原年份单位；离线418.173ms，实际HTTP预览834.07ms，仅单样本。临时Store四类记录0→0。真实页面追加草稿共11542字符，换URL旧覆盖说明立即隐藏；1280/390px无横向溢出、控制台0错误，未保存/分析。已托管重载，恢复原AAPL与视口、关闭临时页，无PDF/DOCX残留进程。32历史payload、34归档hash、业务用量15、任务16/active0、archive_operations0及未设业务预算/budget_paused保持。

本次是主文档财务章节片段，不包含完整年报、OCR、合并表格/单位附注或独立事实核验。DSH三批主循环按预检假设估价约¥1.281，非官方账单、不含辅助调用；未改变业务分析额度。[完整来源、成本与验收](DOCX_LINK_IMPORT_20261023.md)。


## 2026-10-23 已保存PDF／混合财报摘录上下文

修复PDF核对后保存为user_excerpt进入研究时丢失页码/年份/单位，以及混合PDF/DOCX仅走单一格式的问题。严格行锚点、同格式段上下文与匹配用户前言按原序保留，合计1200字符；普通文字/社交与fetched_pdf旧分支保持，材料仍待核实，原文/哈希/时间不变。

DSH Flash/Low在20步检查点停止、文档未交付；Codex依据真实苹果第5行年份补齐PDF六行上下文，修正一项自相矛盾测试夹具及零序号标记。相关69项、完整1447项通过（35条同前警告）。六场景临时真实Store完整比对和免费核对一致，除片段外审计字段保持，普通/社交整包不变。已托管重载、health与AAPL情报正常；32历史payload、34归档hash、用量15、任务16/active0及budget_paused保持。本轮后端变动未重复构建前端，未调用业务模型或保存验收材料。DSH主循环预检假设估价约¥0.242，非账单。1200字符截断、表格结构、跨页/脚注与判断质量仍有限制。[完整结果](REVIEWED_PASSAGES_20261023.md)。


## 2026-10-23 财务标签相邻值、完整文本行与片段范围

修复命中冒号标签后相邻Basic/Diluted数值行遗漏，以及1200字符直接截半行。共享有界选择保留同页定位/头部并优先完整文本行，不能容纳完整首行时如实标记部分文字；普通文字/社交选择不变。成功研究包/免费核对新增6字段范围回执，UI区分保存摘录/已提取文字与本次片段，不声称完整原文件；旧回执兼容，emoji按Unicode码点计数，非法字段固定拒绝。

定向81、全量1459通过（35条同前警告），四组真实TSX与构建通过。苹果真实历史样本8895字符，片段1200→1153，加入Basic/Diluted值且末行不再被字符上限截断；纯选择中位0.185→0.202ms，仅本地阶段。实际ASGI/PDF临时Store回执200、一次受控下载、无模型调用；真实组件回放1280/390px通过，明确不是生产材料全流程。已托管重载health正常，历史/归档/用量/任务/预算保持；临时页、视口、8793服务与解析进程已清理。

DSH Flash/Low两批到20/16步检查点，Codex完成薄回执/独立测试与收尾，主循环假设估价约¥0.457，非账单。核心批次实际提交22:13Z却沿用18:30Z余额，超一小时，Codex漏做即时核验；前端22:17Z已重新刷新核验后提交。此流程偏差保留，不用后续余额追认。完整文本行不证明表格逻辑行或财报单位已核验，1200字符仍有遗漏。[详细记录](PASSAGE_SELECTION_20261023.md)。


## 2026-10-23 Vibe健康探测合并与预算

health/workspace状态共用REST探测，成功5秒/失败1秒缓存，目标URL隔离、原checked_at/缓存年龄明确、响应深拷贝；1.2秒协作预算含排队、解码后拒绝迟到ok、512KiB流式上限及契约校验。排队未访问源时checked_at=null且不发布共享故障；取消释放锁与连接。CLI状态独立重读、execution_verified=false保持。

DSH Flash/Low在20步检查点停止、文档未落；Codex独立反例2失败后修复队列误写及迟到发布，补递归解码保护；相关41、全量1480项通过（35条同前警告）。实际ASGI两路6并发仅一探测，CLI即时变化/REST故障不串状态；受控100ms源下载6→1、暖101.541→0.003ms，真实连续health中位12.996→1.272ms，首查询13.135ms；不是Flash推理或普遍冷启动提速。

托管重载后health正常、REST0.1.13、CLI ready；32历史payload、34归档hash、用量15、任务16/active0及预算暂停保持，无前端变动未重建。官方余额发送前即时校验，终态审计年龄68.132秒符合规则；主循环假设估价¥0.222，非账单。[完整边界与证据](VIBE_HEALTH_20261023.md)。


## 2026-10-23 标准化财务参考接通财报基本面研究

修复financial研究模式未读取现有财务源：与quote/history并发准备2FY/4FQ九项金额，保留币种/未知披露日期/源时点/stale及原始和选段指纹；ETF不代查底层，错误归属/无币种金额/非法期间等拒绝。新增免费GET research-financial-context，不启动模型/任务，缓存可能更新。financial_reference引用仅工具存在时合法，报告正确标签与系统限制明确，不能用于DCF/估值/PIT。一般/快析/回测不新增财务读取，收费准入与模型参数保持。

相关71、完整1506通过（35条同前警告）；临时Workspace旧读取0→新1且带证据，假模型引用/错误归属/原参数通过。实际AAPL源20FY/32FQ共468格，冻结选段2/4行54格逐字段不变，JSON27572→5542仅是上下文控制而非旧模型费用下降。托管重载新免费入口暖AAPL6.528ms、TSLL1.421ms；原retrieved_at与新prepared_at分开，ETF无代查。未运行真实收费财务深研，无前端变更未重建。历史/归档/用量/任务/预算保持。

DSH Flash/Low在28步检查点停止，Codex完成引用/校验/取消加固与独立测试/文档；即时余额时效审计32.745秒合规，主循环估价¥0.337非账单。新闻阶段仍在市场准备之后，财务冷读可能增加总等待，不宣称整条Flash链路加速或财务判断效果已验证。[完整记录](FINANCIAL_RESEARCH_20261023.md)。


## 2026-10-23 核心证据准备并行与取消收尾

quote/history/可选financial与新闻证据两个独立组同时准备；读取范围/次数、ID对象与顺序、成功证据列表及模型参数不变。普通Vibe无news_request不读新闻、非财务不读财务、回测不变。新增job.timings.core_evidence_prepare_ms，不送入模型、不回填历史。

独立反例复现gather自动取消后收尾二次取消打断finally；保留并shield原聚合Future，统一取消并同时消费聚合结果，重复取消无未处理Future警告。专项首次缺测试文件及pytest保留参数收集失败记录保留，最终75相关、1519全量通过（35条同前警告）。7组交替同源回放进入假引擎前236.535→129.280ms（约45.3%），14份完整模型evidence逐字段/指纹相等，每次四来源各1读；不是Flash推理或实盘SLA结论。

DSH Flash/Low在20步检查点停止，Codex完成取消边界/测试/文档；发送前余额即时核验合规，主循环假设估费¥0.175非账单。已托管重载health/AAPL正常，历史/归档/用量/任务/预算保持；无前端变化未重建。[详细证据与限制](PARALLEL_RESEARCH_EVIDENCE_20261023.md)。


## 2026-10-23 研究台免费财务证据核对UI

财报基本面预检增加显式“核对财务参考（不调用模型）”，挂载不读、点击一次GET，FY/FQ本地切换；预算暂停仍可用且收费按钮禁用。9项指标按2/4个期间显示原值，0/负值/null保留，币种/源时点/准备时点/选段数量/质量/双指纹分开，ETF无表且不代查。模式/股票/卸载取消与迟到回执隔离，预检加载/失败不隐藏免费入口，数据刷新可能改变未来研究输入的边界明确。

真实TSX与纯校验、既有财务/实验/收费动作回归及生产构建通过。Codex修复错误码原型成员、非法日期、模式与计数边界、极小非零显示，以及手机横滑指标名丢失；测试脚手架首轮子组件遍历问题记录保留。真实AAPL54/54格、FY2/20/FQ4/32，XLK not_applicable/0表格；1280/390px无页面横溢、固定指标列有效，控制台0错误。恢复NVDA/我的市场与默认视口、关闭临时页。

DSH Flash/Low三产品文件在20步检查点停止，验收由Codex独立完成；后端89源码哈希不变，未重跑pytest，沿用1519项后端验收。后端未重启，前端已发布。历史/归档/业务用量/任务/预算保持，未运行生产收费研究。余额即时核验合规，主循环假设估费¥0.357非账单，规划¥0.35非硬限额。[完整界面/数据与费用记录](FINANCIAL_RESEARCH_PREVIEW_UI_20261023.md)。


## 2026-10-23 模型HTTP分段与单次问答断连

新增响应头/响应体等待，本请求私有HTTPX extensions关联，不上传或持久化私有trace/headers/正文；无hook/未收header保持缺失。模型/提示/超时/并发/缓存/预留结算不变，UI每行记录分段与未知口径，不当首token或纯网络/推理时间。消费者从ResearchDesk内联抽出，其他内容字节级保持。

另复现单次/api/ask断连后仍继续/持锁（原ASGI1失败2通过），接既有清理并为已解析POST新增body_consumed显式readiness；不改180秒/429/504或后台研究策略，已发送调用费用仍保守计量。最终相关53、全量1530通过（35同前警告）；本地TCP两请求一连接、header约21/24ms和body约66/67ms、无私有trace入线。真实TSX及回归/构建通过。

已托管重载；真实15记录均旧Pro且无分段，界面如实显示未知；1280/390px无整页横溢、控制台0错误，恢复原视图/视口并关闭临时页。历史/归档/台账/任务/预算保持。真实Flash实验等待用户临时预算答复，未执行收费业务请求；不能据此宣称Flash提速。DSH20步检查点停止，Codex完成接线/QA小修/验收；即时余额合规、主循环假设估费¥0.232非账单。[详细口径、官方依据与证据](MODEL_HTTP_TIMING_20261023.md)。


## 2026-10-23 单次问答同轮工具去重

原同工具/规范化股票重复读取并占证据门槛，专项反例6失败2通过。DSH官方Flash/Low只改Service.qa，局部缓存完整raw，每call ID保持完整回复；跨轮/跨问题/强制前置报价不复用，时点/状态、压缩及取消不变。新增10项加断连3项共13通过，全量1540通过（35既有警告）。7组冻结假模型配对，重复读取7→3、耗时中位92.102→39.530ms（模拟约57.08%）；无重复对照读取仍3，重复挤占造成新闻0→1次读取。不是Flash推理/费用结论，完整工具回复仍发送，输入token未减少。无前端变化未重建。

DSH8步正常完成，发送前官方余额guard合规，主循环假设估价¥0.05218非账单。托管重载及生产历史/用量/任务/预算保护验收见[详细记录](QA_BATCH_DEDUP_20261023.md)，真实Flash实验仍等待临时业务预算。

## 2026-10-23 同轮独立工具有界并行

Service.qa本轮不同只读工具改为最多3个外层adapter调用并行，先规划去重/12条准入门槛、按原顺序回全部call ID。保留原始证据/时间/完整回复和后续轮次刷新；非法参数在启动本轮读取前拒绝。普通失败及时取消兄弟任务，保留已完成证据；shield原gather与既有清理收尾，重复cancel/ASGI断连完整回收，底层共享新闻刷新不抢占。失败时其它独立来源可能已经开始，旧串行测试假设已相应更新。

修改前反例5失败14通过；DSH初验2失败21通过，Codex补齐成功证据保留及唯一键序列化后专项23通过，全量1550通过（35同前警告）。7组假模型固定来源回放111.309→59.269ms（模拟约46.75%），来源读取4/模型调用3均不变，全部工具回复及额外原始证据指纹相等。不代表Flash生成或费用下降。

DSH Flash/Low20步检查点停止，未重派绕过；主循环假设估费¥0.193694非账单，官方余额发送时guard合规。记录了范围外临时自检文件与重复自检开销。无前端变更未构建，托管部署/保护验收见[详细记录](QA_PARALLEL_TOOLS_20261023.md)及外部deployment/protected-after记录；真实业务实验仍待独立预算。

## 2026-10-23 Flash快析实际输入范围

保持6事件、标题300/摘要600字上限与原文本/ID/日期/身份，增加实际截断及来源/用户材料范围。新材料在原事务内记录全文/预览长度，历史未知不猜测回填；报告审计/coverage记录发送计数，现有“证据缺口”显示说明。完整用户摘录不代表完整原帖；原模型10条限制说明保留，结果仍最多12条、缓存可复用。签名纳入实际规范化输入与新版本，来源或范围变化使缓存失效，旧报告不改。

151相关、1569全量通过（35既有警告）；真实TSX以合成新报告渲染所有说明、显示时无收费动作，旧动作回归通过，无前端变化未重建。原compact字段逐项相等；稀疏标记减少初版重复元数据，但相比旧请求仍有新增开销：六条短材料messages3211→4104字节，不宣称提速或费用下降，真实Flash质量/延迟未验证。

DSH Flash/Low12步检查点停止，模块及import落盘，Codex完成接线和验收；没有重派/临时脚本/收费业务调用。余额发送时年龄1224.810秒合规，主循环按既定假设估费¥0.129506非账单。托管重载及历史/预算保护记录见[详细验收](QUICK_INPUT_SCOPE_20261023.md)。

## 2026-10-23 已完成结构化问答复用

Service.qa无待执行工具且内容通过原ResearchAnswer校验时复用结果，省去固定重复生成；初始报价、工具并行/上限、日期/时点、最终校验、失败及取消保持。原完整最终指令前置并明确仍需证据时按需取工具，未完成/非法内容及3轮工具耗尽沿原收尾，失败不自动修复/重试。默认模型、目的、预算不变，新增初始schema/条件文字仍计入实际请求估算。

78相关、1591全量通过（35同前警告）。真实HTTPX/MockTransport覆盖Flash与Pro、一次预留预算、429/503/read失败：该记账的仍记账，无多余重试。7组固定响应配对首轮已就绪2→1次HTTP（61.868→32.970ms模拟）、工具后3→2（95.832→66.148ms模拟），完整data与来源读取不变。适用比例、真实判断质量、延迟和费用降幅仍未验证。

DSH Flash/Low5步正常完成，Codex补充工具阶段条件并独立验收；发送时余额年龄2442.320秒合规，主循环假设估费¥0.070350非账单。无前端改动未构建，托管重载/保护记录见[详细验收](QA_FINAL_REUSE_20261023.md)，生产业务用量与预算保持。

## 2026-10-23 实际研究台共享轮询

引用核验确认遗留StockInfo未挂载；已更正前次API优化的界面适用描述。本轮改main实际挂载ResearchDesk：全局三GET及活动任务改用既有共享useApi，父/ReportCatalog同tasks路径合并，慢读取不叠加，隐藏暂停、最后退订取消读取，活动结束通知一次并退订。提交/取消/恢复/选择/JSX及后台任务逻辑保持。

真实TSX+ReportCatalog+api.ts固定时钟/fetch的5个原失败场景全通过，既有客户端回归通过；首次构建2处TS2358字符串错误类型已修正，生产构建通过。受控未决响应的两次interval触发前后，tasks首次2→1、总请求5→11改为4→4；不等于墙钟延迟或模型费用结论。91个后端源码哈希不变，未重跑pytest、沿用1591项。

真实1280/390px公司深研页面无整页横溢、控制台0错误、收费按钮仍禁用；恢复NVDA/我的市场与原视口并关闭临时页。原快照/归档/业务用量/任务/预算保持，前端已发布、后端未重启。DSH Flash/Low6步完成，发送时余额年龄414.070秒合规，主循环假设估费¥0.054717非账单。[完整记录及限制](RESEARCH_SHARED_POLLING_20261023.md)。

## 2026-10-23 研究台回执归属与过期读取

页面owner/视图代次隔离创建、停止、恢复及报告读取回执，分离同步POST锁防同render重复提交；手选历史后旧操作仍正确释放自身busy。过期GET取消且防A-B-A/旧错误/finally回写，POST不因切页abort、不自动停止/重试后台任务。创建/停止/GET校验对应标的/引擎/编号，合法跨股票历史阅读和任务页恢复保持。轮询加owner代次及读/写忙守卫，避免缓存完成结果回写新页面。

21回执场景原19失败2通过、DSH版5失败16通过，Codex修正后21通过；5轮询、客户端/情报动作回归及生产构建通过。JSX/创建payload未变、后端91源码哈希不变，未重跑pytest沿用1591项。真实1280/390页面无横溢、控制台0错误、费用启动禁用，恢复原视图；原快照/归档/用量/任务/预算保持。

DSH Flash/Low20步检查点停止，无重派；余额发送时年龄1832.011秒合规，主循环假设估价¥0.291512高于规划¥0.25，非硬上限/非账单。前端已发布，后端未重启。未运行生产收费请求，不将UI防重提交等同于后端幂等或杜绝重复计费。[详细证据及剩余边界](RESEARCH_RECEIPT_OWNERSHIP_20261023.md)。

## 2026-10-24 Flash 真实付费链路与证据边界

完成18次官方Flash请求，使用独立临时存储/同一实验账本，实验授权¥50；按usage和当前空闲价估算¥0.05080144，高峰价保守账本¥0.101605，全部结清。12次冗余Schema交叉对照显示输入减少33.2%，中位数4.030秒对4.209秒，但短提示均值受20.161秒长尾影响更慢，不能承诺稳定提速；该对照不是历史整条旧方案。计时仅覆盖冻结已有材料到后端落盘，采集网络、实际资讯库规模和页面呈现未测。

DSH Flash/Low修正提示证据边界；8步检查点后未重派，24项针对性检查通过。Codex更新缓存版本为impact-labels-v5-evidence-boundaries，并确认其他后端AST相同。新旧提示各3次真实复验，新提示未再称摘录已确认，但仍1次出现条件化的未提供需求归因，不能宣称语义问题已全部修复。完整后端1591 passed、35项既有lxml警告。受管理后端已重载、health正常，生产32个目标快照及34个归档哈希、15条usage和16任务保持不变，活动0；生产日预算未设，自动快析budget_paused。详见[实验与计费记录](FLASH_REAL_EXPERIMENT_20261024.md)和[边界修正](FLASH_EVIDENCE_BOUNDARIES_20261024.md)。


## 2026-10-24 我的市场首页优化

自选与风险桌面分栏，事件/日历/任务三列，手机单列；强化报价与涨跌幅显示、增加情报/当前股票入口及可见的延迟说明。风险来源可展开，日收盘交易日与非盘中在折叠摘要保持可见。未改后端或付费逻辑。生产构建、首页/共享请求/宏观指标三组检查及真实TSX来源语义渲染通过；1280/390px无整页横溢、控制台无错误，筛选/排序/来源展开/情报导航验证通过。未重跑后端pytest；无收费研究/回测调用。仅本地生效，未上传Sites。详见[实施、原件与验收](HOME_DASHBOARD_20261024.md)。

## 2026-10-24 快析终态与报告交接

修复后台已结束、完整页读取慢/失败时仍显示分析中的交接缺口。保留同任务/同股票已知终态到完整记录到达，自动完整页刷新一次、终态hook不再轮询；只读重读、真实失败/取消/中断状态、隐藏过期停止按钮、禁止用重复模型调用解决读取问题，其他历史报告状态不被覆盖。

真实TSX12场景原2通过10失败、修正后12通过；5组既有前端回归和生产构建通过。真实组件/合成回执浏览器1280/390无横溢、控制台0错误；生产新闻页另行只读加载正常、预算仍暂停。91后端源码、其他72前端源码和13既有命名回调不变，未重跑pytest沿用上一轮1591。32目标快照/34归档、15业务usage/16任务保持，无新增业务模型调用；前端dist已更新，未重启后端。

DSH Flash/Low12步检查点只完成初步结构，Codex未重派并完成接线验收。DSH主循环高峰价估算¥0.196665，高于计划估价¥0.15，独立不限额授权有效，不是账单。不宣称生成提速或模型费用下降；本轮付费任务端到端未测。[完整记录与限制](QUICK_REPORT_HANDOFF_20261024.md)。

## 2026-10-24 来源退避独立于刷新调度

修复手动刷新/force_symbol/保存设置清空due及重启时可提前重试失败来源的问题。采集前批量恢复已存失败健康，按原last_attempt+backoff_seconds门控，不影响其他健康来源；页面只读返回递减剩余秒数，保留原失败/成功时间。

8项实际采集/ASGI接口集成原7失败1通过、修正后全通过；48纯函数单元、122相关和1647完整后端通过，35既有lxml警告。托管重载后实际BLS两条拒绝访问记录的失败/成功时间不变，剩余130→66秒。32目标快照、34归档、15业务usage、16任务及预算门控保持，无业务模型调用。前端73源码及其他90后端源码不变，未重建前端。

DSH Flash/Low12步检查点停止，独立模块/单元/阶段文档完整落盘；Codex按计划接线验收，无重派。主循环高峰价估算0.08475208元，非账单/固定节省承诺。仅修复采集退避，不宣称权限恢复或模型提速。[详细记录](SOURCE_COOLDOWN_IMPLEMENTATION_20261024.md)。

## 2026-10-24 采集排队与刷新信号

单源25秒协作式预算包含席位排队+fetch，另设最多5秒席位等待，为健康来源保留实际抓取时间。未调用fetch的超时保留原失败/成功时点，已有数据stale/新来源pending，标注排队原因并下一轮立即重试；fetch超时另行记录。wake在本轮开始前清理，采集中刷新/配置消息不丢，不额外空等15秒。并发保持2，访问退避与收费门控保持。

23 helper单元、8采集集成及退避/文档回归合计41项通过；完整1678 passed/35既有警告。真实TSX来源提示/12快析交接及前端构建通过；托管重载、生产新闻页和来源面板加载正常，控制台0错误。32历史目标快照/34归档、15业务usage/16任务/预算门控保持，无业务模型调用。受限来源权限未恢复、不将延期当采集完成、不声称整条链路硬SLA或Flash提速。

DSH Flash/Low12步正常完成独立模块，Codex接线并补充健康来源保护，未重派。主循环高峰价估算0.11067560元/非账单，计划0.12元。详见[实现、证据与限制](COLLECTION_DEADLINE_20261024.md)。

完成审查补充：风险来源折叠摘要保留旧数据/部分/不可用状态，新增真实首页TSX来源状态回归 `check_home_dashboard.cjs`；最终构建与四组前端检查通过，1600/1024/768/390px页面无横向溢出，当前股票快捷入口实际导航验证通过，控制台无错误。[完整证据](HOME_DASHBOARD_20261024.md#完成审查补充)。

## 2026-10-24 摘要读取跳过重元数据与报告视图

摘要保留完整合并/120条范围/7天窗口/来源质量和原七字段，跳过逐事件跟踪hydrate与全局100任务的详细证据计算，直接投影最新新闻任务五字段；来源健康仍完整批量读，完整页/Workspace.list语义保留。新6集成原4失败2通过、修正后全通过，21纯投影、75相关及1705完整后端通过（35既有警告）。冻结合成20摘要响应字节一致，完整API另12537字节响应一致。

合成冷/暖中位16.877→2.462ms、15.134→2.234ms，事件状态键120→0、详细任务视图100→0；这不是整站/Flash或独立业务样本收益。生产5次NVDA摘要改后27.070ms，仅为运行检查，非因果对照；TSLA深研摘要与完整页一致。后端已托管重载，前端73源码不变未构建；32目标快照/34归档、15业务usage/16任务/预算门控保持，无业务模型请求。

DSH Flash/Low12步检查点完成约定叶子产物，Codex按计划接线验收，无重派；主循环高峰价估算0.11518168元，非账单。[方法与证据](SUMMARY_READ_PATH_20261024.md)。

## 2026-10-24 完整股票匹配与新闻版本缓存

去除匹配前全局2000条截断，完整扫描轻量元数据、只读匹配正文，保持原匹配/去重/原始来源/直接社交摘录/120事件上限。新闻表事务版本与匹配上下文控制8项LRU，重复请求复用原始合并；动态状态逐次读取，错误不回退缓存，取消drain、冷构建并发2。

61针对性及1766完整后端通过（35既有警告）。冻结14774行SPY/INTC/NVDA结果与全库参考逐字段一致；本地合并热读中位1.523/1.754/1.843ms，冷读329.551/333.367/405.374ms，明确比原错误截断首读更贵。实际摘要重复中位2.658/2.901/2.568ms，仅运行验收，非Flash或整站提速承诺。托管后端已重载；前端73和其余92后端源码不变。32目标快照/34归档、15业务usage/16任务和预算门控保持，无业务模型请求。

DSH官方Flash/Low叶子实现，缓存批次20步检查点停止，Codex未重派并完成收尾/接线/独立验收。两批主循环高峰价估算合计¥0.44461568，非账单。[方法、来源覆盖、冷读限制及部署证据](NEWS_CANDIDATE_SCOPE_20261024.md)。

## 2026-10-24 新闻冷读准入顺序

先用原规则识别关联候选，再对候选做原utility准入，减少无关URL/标题的重复解析；上游准入、相关utility拒绝、社交归属、证据来源与完整覆盖保持。61既有、86针对性及1788全后端通过（35既有警告）；AST证明关联策略除移去前置准入项完全一致，其余168源码哈希保持。冻结14774行九个代码完整JSON新旧一致，三个样本首读中位343/312/340→169/166/182ms，耗时下降约46–51%；重复同语料、非Flash/整站SLA，热合并读取无明显改变。

后端已托管重载、health/只读GET/历史快照与归档/预算检查通过，前端未改未构建。DSH Flash/Low生产重构后16步检查点停止，Codex未重派、完成测试/文档/独立验收，主循环规划单价估算¥0.11183440非账单。额外只读探索偏多，已记录流程不足。[完整证据和限制](NEWS_MATCH_ORDER_20261024.md)。

## 2026-10-24 收件箱阅读状态归属

监测集合改变时，NewsInbox按集合key重建内部阅读实例，避免旧新闻/reader/暂停/移除股票筛选沿用；同集合重排保留，同范围新消息手动接纳保持。原state/effects/JSX尾部逐字相同，唯一共享GET不变。8真实TSX场景原4失败、改后全通过；分页/动作/12交接回归和前端构建通过。实际React合成浏览器1280/390px无横溢、重排与切范围验证通过、无控制台错误或业务API。临时入口已清理，生产新bundle哈希核对。

其它168源码（96后端/72前端）、历史快照/归档/15业务usage/16任务与预算状态保持，未重启后端、未重跑pytest。DSH官方FlashLow单文件4步正常完成，主循环规划价估算¥0.03431016非账单。[完整记录和交互重置范围](INBOX_SCOPE_20261024.md)。

## 2026-10-24 事件详情费用与回执归属

EventReader按股票/事件绑定内部实例，同步锁抑制重复提交，晚回执/关闭回调不跨文章更新；使用共享预算就绪并在回调核对最新状态。四个活跃态与四个真终态分开，任务/股票/未知回执校验。新增独立GET读取已有评估，未命中不创建任务，命中保留原时间/摘要而不强行发布原始模型方向。

强化异步检查器后23场景完整通过（增加超时和数量核对，纠正原退出0但只跑7项的问题）；收件箱、新闻动作、12交接回归及前端构建通过。真实组件合成浏览器1280/390无横溢/控制台错误，真实生产只读cache miss/无模型/无任务另验。其它168源码与历史快照/归档/15业务usage/16任务/预算门控保持；后端未改未重启未跑pytest。DSH FlashLow15步正常完成主要实现，Codex补严门控和独立验收；规划价主循环估算¥0.19906824非账单。[完整证据与限制](EVENT_READER_ACTIONS_20261024.md)。

## 2026-10-24 追踪保存回执与编辑版本

保存时从同步draftRef取提交快照，成功只更新确认基线，不覆盖后续编辑；当前新稿未保存时明确提示，旧成功通知随新编辑清除，失败保持草稿，未自动保存。9前后场景原8失败、改后9完整通过；原23操作/8收件箱/新闻动作回归及生产构建通过。真实React合成1280/390px确认A已存/B保留且未保存，无横溢/console错误。另168源码、历史/usage/任务/预算保持，未重启后端或跑pytest。DSH FlashLow9步单文件完成，主循环规划价估算¥0.06309720非账单。[完整记录与范围](EVENT_NOTE_SAVE_20261024.md)。

## 2026-10-24 财务期间归属歧义

新纯检查标记重复FY/FQ标签及与日期锚点倒序的归属歧义，保留所有原行/值/配对与时间/币种，不将其当作已证实财务错误。新adapter、旧缓存读取与研究证据统一应用；full_source_snapshot提示进入selection_hash。前端在不可用时仍展示诊断，错ticker不泄漏；DCF/PIT仍未就绪。

45纯模块+7接线等最终1840后端通过（35既有警告）；3新增前端、原财务互动与生产构建通过，真实组件合成1280/390无横溢/console错误。冻结5回执255期间参考JSON前后一致，研究上下文除准备时间一致，非今日数据核实。托管重载，实际NVDA可读、TSLL不套公司财务/不代查底层；历史快照/归档/15业务usage/16任务/预算门控保持。DSH FlashLow11步叶子实现，Codex接线验收；主循环估价¥0.24571840高于0.20计划，非账单、不限额授权有效。[证据、已执行Notebook和限制](FINANCIAL_PERIOD_QUALITY_20261024.md)。


## 2026-10-24 财务研究预览全快照期间提示

修复客户端白名单丢弃后端 source_period_issues 的断点；有界校验并单独展示全来源范围，保留旧回执、选段质量、原值与时点语义。22 场景原 21 失败，修复后独立 22/22 通过，既有预览回归与生产构建通过。真实组件合成 1280/390px 无横溢/控制台错误，期间切换无额外 GET，stale 原时点和错股票拒绝通过。另 168 源码、历史保护、15 业务 usage/16 任务与 budget_paused 保持；无后端修改、重启或新增业务模型调用，临时入口已清理。DSH 官方 Flash/Low 两文件 14 步完成，规划价用量估算 ¥0.10697456，非账单。[证据与限制](FINANCIAL_PREVIEW_PERIODS_20261024.md)。


## 2026-10-24 新闻冷匹配上下文预备

将同股票公司/主题字面量正则与底层信息在冷builder内准备一次，保留唯一关联规则与社交scope/准入/完整覆盖/来源/排序。冻结14774行九代码所有阶段JSON哈希相同，三个样本首次构建中位下降21.6–26.0%，失效重建下降21.1–28.3%；热读无改善结论，非Flash/整站提速。新19及相关201通过，独立全量1859 passed/35既有警告；其它168源码不变，现有管理器托管重载，真实只读摘要/完整页、历史保护与预算门控通过。DSH官方FlashLow两文件实现，请求14实际16步、额外只读自查的偏差已记录；主循环规划价估算¥0.12643336高于0.12计划，非账单。[完整证据和限制](NEWS_MATCH_PREPARATION_20261024.md)。


## 2026-10-24 Flash 流式隔离对照

新离线消费器复用httpx-sse，23协议检查与实际LLM/取消/费用适配合计56 passed；八次真实Flash经原快析准入/预算/校验/保存，出站与预算payload哈希一致。普通/流式完整中位4.546/4.526秒，差0.45%不足以证明稳定提速；流式首content分片中位0.856秒，未作为判断或浏览器显示。40事件标签及24社交不确定标记完整，仍有条件性未提供归因风险。新增业务usage闲时估价¥0.02174032，同一50元实验账本共26次保守累计¥0.145085、无未结；生产170源码/历史/15业务usage/16任务/预算状态保持，无生产切流式、重启或前端构建。DSH官方FlashLow单脚本5步，主循环规划价估算¥0.09054888，非账单。免费可逆编码仅减少16.8–19.0%字节，不当作tokens/速度收益。[方法、限制及下一阶段](FLASH_STREAM_EXPERIMENT_20261024.md)。


## 2026-10-24 Flash 可逆编码真实对照与质量门槛

新增实验quick_wire codec，v1数字编号真实探针失败即停并保存原件；v2严格e1短字符串经61模块/87独立及1943全量检查通过（35既有警告）。24次三组真实对照全部解码完成，输出tokens中位减少24.7–30.0%，完整后端中位减少10.1–22.3%，但社交保守标签由原28/28降为25/28，含1条positive/low，未通过本轮质量门槛，未接入生产。既有170源码/历史/15生产usage/16任务/budget_paused保持，无重启或前端构建。新增业务26次usage闲时估价¥0.06148356，共享50元账本累计52次保守¥0.268053、无未结；DSH FlashLow5+10步主循环规划价估算¥0.16326056，非账单。已准备未执行的最小格式因素候选。[完整结果、失败与不投产依据](FLASH_WIRE_EXPERIMENT_20261024.md)。

## 2026-10-27 新闻快照与计数

DSH Flash/Low交付组件快照/阅读器股票归属、Set新消息计数及完整离线/合成夹具。7个相关前端检查脚本与构建通过；Codex独立验证同组件切股、旧ticker/加载/空列表、阅读器隔离、新消息保留位置，真实及合成1280/390无整页溢出。生产原key重挂载通常遮蔽组件缺陷，不宣称主页面已证实串股或Flash推理提速。来源质量旧夹具仅补ticker字段后通过。生产模型记录/任务/原快照/归档不变，预算仍未设。DSH后台完成通知绕过单轮检查点的问题已发现并停止，尚待根治；额外续跑费用包含在估费¥0.816902中。详见[本批完整验收](NEWS_SNAPSHOT_20261027.md)及[NEXT_STEPS](NEXT_STEPS.md)。

## 2026-10-27 DSH检查点磁盘修补（重启前历史阶段，续验见后）

DSH Flash/Low完成跨轮成本状态及授权seq防重放实现；Codex独立发现并补齐一处快照重建接线、对齐旧断言并固化两项反例。68项测试与8组独立插件验收通过，测试网络0、业务模型新增调用0；两批DSH高峰估费¥0.83545640，均未发生后台通知续跑。**当前Desktop尚未重启，不能称运行时已生效**；等待一次已发出的重启确认。详见[完整记录](DSH_CHECKPOINT_20261027.md)。

## 2026-10-27 快析进度断连释放（已部署）

`intelligence_job_updates`接入已有serve_until_disconnect，只释放离线客户端自己的waiter，保留共享模型和其它连接。DSH交付路由、开发回归与说明；Codex执行相关16项、全后端1977项及前端进度合同检查，均通过（全量35条已有警告）。同一ASGI受控单例断连后清理10001.416ms→0.401ms，模型worker仍运行；不代表Flash提速或网络SLA。托管服务重载后health与已有生产快析/404/422冒烟通过，生产模型/任务/原快照/归档保持。DSH三批含一次只读空包估费合计¥0.39046288，业务模型新增调用0。详见[完整验收](QUICK_DISCONNECT_20261027.md)。

## 2026-10-27 DSH正常重启与运行时检查点（已验证）

用户明确授权一次正常重启后，新进程与插件apply日志核对。旧到限会话负例新增模型/工具均0；全新cap1受控会话仅1次官方Flash/Low调用和1次只读6秒后台命令，命令exit0后原生tool-jobs通知触发turn2，被检查点拦截，settled后模型/工具新增0。任务均已结束，原会话Pro/High与视图恢复；运行验收agent执行链按高峰单价估¥0.01271984，另有1条宿主标题请求缺usage未计入，不是总价；业务模型0，MarketPilot健康及生产台账/任务/历史快照/归档保持。此前“Desktop未重启、运行时未验”是历史阶段，现已完成该验收；不等于全账户金额硬限额。[完整运行时证据](DSH_CHECKPOINT_20261027.md)。

## 2026-10-27 新闻轮询事件修订传输（已部署）

新poll传输按ticker/完整投影事件数组绑定修订，事件未变时保留所有当前metadata、仅省略事件数组；客户端保留完整120条并防无base/错ticker/坏修订、legacy回退与原型污染。源/时点/标签/收藏改变会换修订并重传，原full/summary合同保持。19项专项、全后端1996项（35旧警告）、21组真实api.ts/useApi、7个既有前端入口及构建通过。真实浏览器130响应中43完整/87省略，稳定单包示例340206→8687B（约97.45%，不是全窗口或模型速度）；120/120、切股、1280/390与console0验收通过。托管后端及前端已更新，生产台账/任务/快照/归档/预算保持，业务模型0。DSH两批执行链估¥0.91243968，不含2条缺usage的标题请求，非账单。[完整验收](NEWS_POLL_20261027.md)。

## 2026-10-27 Flash具名去冗余探针（未上线）

DSH交实验控制器/开发回归/说明，Codex补独立阶段门槛与响应耗时统计后冻结；20项新测试及170项旧实验回归通过，181份生产及旧实验源码未变，未重复运行生产全量检查。真实4次探针schema/覆盖/保守标签及cache0额外调用通过；人工发现候选添加材料未支持的关联交易条件，拒绝后续24/42次并保持原生产提示。公司/社交控制各1对耗时减少2.52%/28.20%，不是总体或SLA。业务保守新增¥0.020462，跨日累计¥0.689174/原¥50，134条旧记录哈希未变；DSH执行链估¥0.57352920，不含标题缺usage。服务/生产台账/快照/归档保持，无生产模型调用。[完整实验记录](FLASH_NAMED_EXPERIMENT_20261027.md)。
# 2026-10-28 事件详情快析通知

已发布前端：EventReader复用轻量进度通知，完整新闻恢复30秒刷新；模型终态与完整标记交接分开显示，失败/取消/中断、只读重取、重复收费保护和草稿/股票/任务隔离通过。原23组+新增17组专项、相关7个现有前端检查入口及build通过，1280/390实际与合成页无横向溢出，实际页面console error/warn为0。

同浏览器真实组件+合成fetch单次对照，后台完成到提示2398.40ms→1.90ms；不是付费Flash生成测量或稳定SLA。业务调用0，生产usage15/任务16/active0/预算未设、原32快照/34归档保持，隔离账本138条/保守¥0.689174未增加。后端未改，未重跑旧1996项，不报告本次全后端通过。DSH核心实施和测试由两批Flash/Low交付，均到检查点；执行链估¥0.61180608另有2条标题usage缺口。Codex仅做独立测试夹具小修、一个终态错误文案守卫和3个反例，详见[事件详情记录](EVENT_READER_PROGRESS_20261028.md)。

# 2026-10-28 个股三页简化

短期事件/深度解析已换为结论优先默认页，TSLL以明确的TSLA底层事件组织材料，影响标签仍对应TSLL；当前最多3事件、0表单、1个主动作。策略回放只给历史参考结论，六策略/筛选/JSON与原工作台移至显式折叠。高级工具关闭后0可见表单且保留已输入草稿，未来/无日期/错ticker/错任务/过期状态不提升为已确认结论。

13个前端检查入口、含tsc的构建通过，1280/390无横向溢出，正式页面console error/warn为空。源和报告不足按实际状态显示；本轮业务调用0、生产预算未设，原15usage/16任务/32受保护快照/34归档保持。只在合成夹具验收费门控与异步交接，没有生产付费实测，未改后端或重复旧全后端。DSH三批中最后一批无产物，不报告为完整交付；Codex收尾范围、费用及限制见[完整记录](SIMPLE_STOCK_VIEWS_20261028.md)。


## 2026-10-28 首页/说明/研究联动/热力图/日历精简（已发布）

七项连续UI要求已交付：首页只留股票，三页解释收进可访问提示；重复侧栏搜索、指定费用句和批量历史更新区删除；研究/回测/量化实验同步当前股票；热力图图内钻取与折叠设置；日期分组日历替代窄列徽章。20个相关检查入口最终通过（一次财务周期检查补上必需的既有夹具环境后通过），含tsc构建发布，正式NVDA→研究/MSFT回测及实验筛选、1280/600/390日历、390热力图、提示开关和console验收通过。预览另验证真实canvas钻取及提示鼠标/键盘/手机操作。

业务模型新增0；生产15usage/16任务/0active、预算未设/budget_paused、32保护快照/34归档保持，隔离138行/保守¥0.689174不增。99后端摘要保持，未重复旧全后端测试。Vibe REST仍不可用，来源仍可能stale，不称付费引擎执行或实时供应能力通过。DSH七批执行估¥2.16562312排除七条标题usage缺口，五批到限的不完整交付与Codex有界独立修补均记录。[完整验收](UI_CLEANUP_20261028.md)。
