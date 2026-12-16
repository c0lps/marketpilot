# MarketPilot

> 本仓库仅包含源码、依赖锁、测试及技术文档。历史运行报告、截图、私有数据与本机设置未收录。文档中的本机路径和验收记录仅作历史参考。

**新环境**：在仓库根目录运行 `cp .env.example .env && chmod 600 .env`。密钥默认留空；通过本地环境变量或私有配置文件设置。DeepSeek 研判使用 `deepseek-v4-pro`，需在本机显式设置日预算才可调用。请勿提交凭据、个人数据或真实账单。

独立的本地美股观察台：行情、K 线、技术指标、新闻情绪、研究证据、Vibe 回测和 MCP。

2026-10-09：[归档金融方案完整对比与优化记录](docs/FINANCE_SOLUTIONS_COMPARISON.md)覆盖127个仓库，形成73项分层比较。可检索报告源项目在 `reports/finance-solutions-20261009/`，本机预览 `http://127.0.0.1:8791/`；详细Markdown和来源证据保留于 `data/finance-comparison-20261009/`。

**仅提供数据与信息参考，不构成投资建议。没有真实交易/下单接口。**

2026-10-20：新增“个股行情 → 财务参考”，按需读取 TradingView 标准化年度/季度9项金额指标，周期和报表切换在本地完成。明确区分供应商期间锚点、金额币种与发行人原始披露口径，缺值不补零；ETF仅提供显式底层公司入口。[实施、数据核验与限制](docs/FINANCIAL_REFERENCE_20261020.md)。

2026-10-23：公开材料入口新增 DOCX 财报章节片段读取，支持 Microsoft 官方 FY2025 历史示例；追加草稿后另行核对保存，不调用模型。仅主文档片段，表格/单位/附注尚未核验。[使用、真实源与验收](docs/DOCX_LINK_IMPORT_20261023.md)。

2026-10-23：研究类型“财报基本面”已接入有界标准化财务参考（2FY/4FQ），预检页可点击免费核对，支持年度/季度本地切换与手机固定指标列；仍不适用于DCF/估值/点时回测，ETF不代查底层。[使用与验收](docs/FINANCIAL_RESEARCH_20261023.md)。

## 启动

```bash
cd marketpilot
uv sync --all-extras --frozen
uv pip install --target data/vibe-deps --no-deps lightgbm==4.6.0
npm --prefix frontend ci
npm --prefix frontend run build
./scripts/start.sh
```

打开 <http://127.0.0.1:8787>；API 文档 <http://127.0.0.1:8787/docs>。

- Python 3.12，项目 `.venv`；React/TypeScript/Vite/Tailwind；Lightweight Charts + ECharts。
- 首次 FinBERT 下载与加载可能超过 10 秒。下载后本地 CPU 推理；前端展示已采集新闻，模型结果完成后更新。
- 修改配置：复制 `.env.example` 为 `.env` 并 `chmod 600 .env`。启动时读取配置，修改后重启。
- 上游 Vibe REST 默认 `127.0.0.1:8899`。请自行打开既有 Vibe Trading.app；MarketPilot 不修改或启动上游配置。
- 本地网络调用明确禁用环境代理；外部数据源沿用本机代理设置。


## 联合前端

2026-10-03 已增加 Vibe 策略、Dexter 深研、MiroFish 推演、Jev 工作流和跨平台历史入口。可在同一界面提交研究/回测、查看阶段、停止任务和打开真实 run 的资金曲线与报告。详见 [联合工作台说明](docs/UNIFIED_WORKSPACE.md)。

## 架构

```mermaid
flowchart LR
  Browser[React 看板] <-->|REST / WebSocket| API[FastAPI 本地服务]
  API --> Adapters[可替换数据适配器]
  Adapters --> Yahoo[Yahoo / Finnhub]
  Adapters --> Optional[Polygon / Tradier / SEC]
  API --> NLP[本地 FinBERT + DeepSeek]
  API --> Vibe[Vibe 公共 REST / CLI]
  Vibe --> Runs[既有回测引擎和真实 run]
  API --> Dexter[既有 Dexter 只读 runner]
  API --> Store[SQLite 缓存 + DuckDB / Parquet]
  MCP[MCP stdio / Streamable HTTP] --> API
  Codex[Codex / Claude Code / Cursor] --> MCP
```

回测、因子库和上游研究编排不在本平台重新实现。`adapters/vibe.py` 只通过 HTTP、公开 CLI 和只读产物契约访问上游，没有 `src.agent.*` 等内部导入。回测生成物写入 `data/vibe/`；进程只接收明确列出的模型配置，不接收券商凭据，禁用自动 dotenv 加载与 shell 工具。

## 数据来源与诚实降级

| 能力 | 来源 | 时间与覆盖边界 |
|---|---|---|
| 报价 | TradingView 认证快照 → Futu OpenD 只读快照 → Finnhub/Yahoo | Yahoo 延迟无法验证时显示 `provider delay unverified`；绝不统一写成实时或固定 15 分钟。Futu 快照为拉取式、延迟未验证，源时间按 America/New_York(DST) 解析 |
| 推送 | 本地 WebSocket | 心跳、指数退避重连；默认 15 秒拉源；收到数据后广播。传输时延不等于交易所数据时延 |
| 默认K线 | Yahoo chart，保留现有可选yfinance恢复路径 | 时刻为K线起点；默认历史、回测与缓存口径保持，延迟未验证 |
| 可选K线对照 | TradingView 匿名 WebSocket，固定 @mathieuc/tradingview 4.0.0 | 个股行情→TradingView对照；实际市场可为 BATS/Cboe One，延迟未核验；独立缓存，不改变默认Yahoo或回测输入。六周期与验收见 [说明](docs/TRADINGVIEW_HISTORY_20261019.md) |
| 盘前盘后 | Yahoo `includePrePost` | session 指最后观察到的成交时段，不是当前时段；日涨跌幅使用 `previousClose`，不用多日 `chartPreviousClose` |
| 新闻 | Yahoo search + RSS + Google News RSS、可选 Finnhub、可选 SEC 8-K | 公司名/代码过滤、标题去重；保留 URL、发布时间；Google 聚合链接单独标记；标题关联不能证明因果 |
| 情绪 | ProsusAI/finbert + DeepSeek | FinBERT 为 P(positive)−P(negative)，范围 −1～1；摘要只以给定标题为证据并校验引用 ID |
| 大额成交 | Polygon trades + quotes 插件 | Lee–Ready 报价规则 + tick test；推断主动方向；无法识别机构身份。Yahoo OHLCV 不能替代逐笔成交 |
| 期权 | Tradier Sandbox | 15 分钟延迟；最近四个到期日。premium=成交量×last×100 是成交名义金额近似，不是已观测大单权利金 |
| 内部人 | SEC Form 4 | 解析最近最多 5 份 Form 4 的非衍生品 P/S；约两工作日披露滞后；其他交易代码不当成买卖 |
| 13F | SEC filer submissions | 最长 45 天滞后；这里是该申报主体的文件，**不是完整的该股票机构持仓清单** |
| 策略历史表现 | Vibe CSV/JSON 产物 | 保留 run、参数、区间、哈希和 walk-forward 信息；缺失值显示未知 |

响应包含 `timestamp`（数据/结果时间）、`retrieved_at`、`source`、`delay`、`delay_level`、`status`。报价源故障时保留缓存原时间并标为 `stale`。未知行情不能成为 0 价格；缺失资金流不能成为净流入 0。历史 5/20 日资金流只有在所需交易日全部完整时计算。

## 当前交付状态

请先看 [验收记录](docs/ACCEPTANCE.md)；这不是声称所有 M0–M7 原始验收条件均已满足的生产版本。

已实现：可运行的看盘/研究/告警页面、数据适配层、技术指标、情绪双路、六类候选策略、真实回测读取/生成/审核绑定、回放、MCP、工具问答、DuckDB/Parquet 与 SQLite、离线测试。

需要外部条件或后续数据积累：有权限的实时/逐笔数据、SEC 联系标识、期权历史、完整机构持仓反向检索、全部六类策略逐一匹配的回测与样本外审核、全新标的冷请求的 10 秒情绪 SLA。未完成的部分不会用演示数据补齐。

## 常用命令

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python scripts/probe_live.py
.venv/bin/python scripts/verify_mcp.py
./scripts/mcp.sh --http  # 独立终端，127.0.0.1:8788/mcp
.venv/bin/python scripts/verify_mcp_http.py
.venv/bin/python scripts/export_history.py
# 配置 Polygon 权限后，可选，可能产生供应商 API 用量：
.venv/bin/python scripts/backfill_flow.py NVDA --sessions 20
```

开发：后端 `./scripts/start.sh`；另一终端 `npm --prefix frontend run dev`（5173 代理 API/WS）。

## 告警

价格、涨跌幅绝对值、量比、大额成交、情绪变化规则保存在 SQLite。30 秒检测，边沿触发 + 5 分钟冷却；超过 30 分钟的数据不会触发新告警。默认仅本地记录；Webhook/邮件只有配置目的地并设置 `ALERT_DELIVERY_ENABLED=true` 才发送。没有配置收件人，本次未发送任何外部通知。

## 文档

- [部署记录](DEPLOYMENT.md)
- [策略、参数与回测审核](docs/STRATEGIES.md)
- [MCP 接入指南](docs/MCP.md)
- [逐里程碑验收与限制](docs/ACCEPTANCE.md)
- [选型与外部资料](docs/SOURCES.md)

`data/`、`.env`、日志、模型缓存、依赖目录均不入库。`tests/fixtures/` 中的合成数据只用于离线测试，线上没有模拟报价开关。

### 全球市场趋势

统一前端新增“市场趋势”，支持全球指数地图、多市场行情卡片和分时/日K/周K联动。覆盖与验证详见[联合工作台说明](docs/UNIFIED_WORKSPACE.md)。

### 交互结构

常用路径为“市场发现 → 查看个股 → 按需研究/提醒”。一级导航是自选与个股、市场、研究与回测、工作流、任务与提醒；查找股票不自动修改自选。详细对比、交互约定和验证见[券商界面评审](docs/BROKER_UI_REVIEW.md)。

个股图表现支持 CRSI(3,2,100)、VOL、KDJ(9,3,3) 联动副图及独立资金流向标签。资金四档分布与趋势使用券商原生接口或逐笔成交/报价源，缺失时明确不可用。计算、接入限制和隔离验证方法见 [docs/STOCK_INDICATORS_FLOW.md](docs/STOCK_INDICATORS_FLOW.md)。

2026-10-04：富途OpenD资金源已实际打通，NVDA/AAPL四档分布及分时/日/周/月资金趋势取数成功。需要OpenD保持登录运行；源日期、历史分布限制与复现说明见 [docs/FUTU_FLOW.md](docs/FUTU_FLOW.md)。

当前US个股/ETF报价使用TradingView本地登录会话认证快照，资金固定富途；K线及全球其他dashboard源保留现状。股票streaming模式不等于期权实时权限；期权数据比较与实测见 [docs/OPTIONS_DATA_SELECTION.md](docs/OPTIONS_DATA_SELECTION.md)。

新增 [个股期权工作台](docs/OPTIONS_WORKSPACE.md)：自选与个股→个股期权，TradingView延迟链、IV/Greeks分析、报价异动观察和合约排行。源未提供成交量/OI/逐笔方向时明确缺口，不生成假数据。

可靠性与性能改造已实施：请求共享/取消、研究任务统一、薄热力图/到期链、缺失数据处理及可恢复归档。兼容性变化、验证与恢复命令见 [docs/RELIABILITY_IMPROVEMENTS.md](docs/RELIABILITY_IMPROVEMENTS.md)。

2026-10-19：观察归档增加 manifest/hash 校验、现有记录冲突保护和双库中断重试；恢复脚本默认只读预览，写入需 `--apply`。完整后端 663 项通过，原归档和历史报告保持不变，本轮未清理生产数据。命令、验证与剩余边界见 [观察归档恢复](docs/OBSERVATION_ARCHIVES_20261019.md)。

二轮小修已完成：favicon/表单标识、可重试错误与费用/提醒状态说明。见 [docs/UI_POLISH.md](docs/UI_POLISH.md)。每日/月费用金额封顶尚未配置；并发限制不是金额预算。

2026-10-05：补齐报价跨源降级、聚合等待预算/部分返回、429 排队冷却和 WS 首次推送断开处理；完整测试 103 项通过。来源语义、实测与恢复边界见 [报价与聚合复检](docs/QUOTE_DEGRADATION_REVIEW.md)。

2026-10-05 后续：VIX/VIX3M 官方日收盘备用、来源限流诊断、回测库完整指标、辅助字号及页面懒加载已实施；完整测试 126 项通过，首页 JS 445 kB。来源范围、真实/注入验证及恢复方式见 [宏观与遗留缺陷收尾](docs/MACRO_FALLBACK_REVIEW.md)。UI 检查可运行 `node scripts/check_macro_indicators.cjs` 和 `node scripts/check_client_requests.cjs`（使用 frontend 本地 npm 依赖）。

个股新增 **短期事件 / 深度解析**：后台采集自选及当前股票，网页/订阅关键词设置、来源状态、快析与保存报告。操作与真实覆盖见 [个股新闻工作流](docs/STOCK_NEWS_INTELLIGENCE.md)。来源权限和完整财报缺口在前端展示；模型场景不是经过验证的价格预测。

短期事件支持每次追加显示40条及合并来源搜索，筛选范围为当前已加载事件。离线阅读交互检查：`node scripts/check_news_browsing.cjs`（复用 frontend 本地 npm 依赖，不调用后端／模型）；验证分页可达、筛选重置、六事件选择和新消息快照。详见[新闻阅读验收](docs/NEWS_BROWSING_20261019.md)。

2026-10-09：新增只读能力目录 `GET /api/data-capabilities`（按数据集声明权限、时间语义与缺口，`exchange_realtime` 保持 unknown）与研究准备 `GET /api/research-preflight/{symbol}?research_profile=`（不调用 LLM、不启动任务、不产出 DCF 或组合数值；板块 ETF 的公司财务不适用，杠杆 ETF 关联底层公司，币种/交易所未确认保持 null、费用 unknown），并接入 ResearchDesk。市场聚合改为源预算 6s + 外层收尾 1s（总上限 7s 含排队）、首次慢源保留 stale 行且源时间戳/检索时间戳不变；`market-dashboard` 按 `min_cap` 隔离 5s TTL、single-flight 与响应副本。后端 291 passed。内容、测试口径、生效范围与回滚见 [Flash 改进批次记录](docs/FLASH_IMPROVEMENTS_20261009.md) 与 [验收记录](docs/ACCEPTANCE.md)。

2026-10-08：Futu OpenD 只读美股/ETF 快照接入报价降级链（TradingView 失败后、market adapter 之前），隔离 worker 按批次合并一次 `get_market_snapshot`（非逐 symbol 启 SDK），进程内缓存/单飞/节流、整段 deadline；日历去全局锁、按 symbol/date 单飞、约 4s 预算、慢源标 unavailable 不丢整表、vintages batch 读取；history/signals 各自 deadline，signals 历史 stale 仍强制 HOLD/size0；前端 header 分离连接状态与报价质量、GlobalMarkets 文案与 stale 汇总、engine 文案「MarketPilot 证据深研」。证据与 before/after 见 [架构评审](docs/ARCHITECTURE_REVIEW_20261008.md)。


2026-10-16：新增「研究与回测 → 量化实验」：真实 run 的筛选、最多三项比较、口径差异与缺口、资金曲线和对照导出；加固回测目录去重及异常指标处理。后端 388 项测试、前端检查/构建、桌面与 390px 窄屏验收通过。选型、来源快照、验证及恢复见 [金融数据与量化平台改进](docs/PLATFORM_IMPROVEMENTS_20261016.md)。

2026-10-19：研究与回测页新增默认折叠的「存储与归档状态」（后端 `GET /api/storage-status`），只在展开时按 60 秒订阅，折叠即取消。显示本机磁盘可用、固定数据库/导出文件逻辑大小、归档分类数量与大小、待同步归档操作与最早时点；未知显示 —，扫描不完整标已统计下限。修正 `state IS NULL` 被 `state!='completed'` 漏判的问题：NULL/未知状态现在计入待同步并告警，同时阻断 Parquet 导出。只读文件元数据与只读 SQLite，不递归统计 data 目录、不读/不校验归档正文、不自动清理或停机。验证与边界见 [存储与归档状态](docs/STORAGE_STATUS_20261019.md)。

2026-10-19：Flash 快析先完成原来源合并／排序与120事件边界，再只补齐实际最多6个输入的状态；纯新闻准入检查增加有界精确缓存。冻结资料自动输入准备38.657→21.069ms，全部返回证据与签名一致；完整691项后端测试通过并重载。该结果仅为本地准备阶段，不代表模型整体提速。详见[输入选择与状态读取验收](docs/FLASH_HYDRATION_20261019.md)。

2026-10-19：新闻事件选择与水合补齐专项验收：新增 13 项合同，覆盖 120 条截断、quick 自动/手选 6 条、第 121 与部分失效 ID 拒绝、`mget` 只读输出 tracking、官方来源整组绑定、准入 LRU 上限与异常输入。专项 13 passed，完整后端 691 passed（23 项既有 lxml 提示，退出码 0）；本批只写测试与文档，未改产品代码、未部署，前后指标待 Codex 补充。详见 [Flash 事件选择与水合专项](docs/FLASH_HYDRATION_20261019.md)。

2026-10-19：直接 LLM 连接池的空闲保留期5→60秒，其余池上限／请求／记账行为不变；真实本机TCP验证间隔6.2秒的两个请求连接数2→1，服务端主动断开仍正常新建且不自动重发。完整694项后端测试通过并重载，不代表供应商TLS或Flash端到端延迟已改善。详见[连接保留期验收](docs/LLM_KEEPALIVE_20261019.md)。

2026-10-19：快析进度使用只读长等待接口，有状态变化即返回，空等最多10秒，减少每秒空查询；旧状态GET兼容，终态停止订阅，复用隐藏暂停和取消等待。新增10项后端回归、完整704项通过，前端构建和5项检查通过并重载。真实本机HTTP合成任务中完成发现额外延迟663～824ms→约2～3ms，不代表模型生成提速；详见[进度通知验收](docs/QUICK_STATUS_UPDATES_20261019.md)。


2026-10-19：新增只读“个股行情 → TradingView对照”，六周期可选，明确请求代码／实际市场、请求拆股复权与扩展时段、K线起点、未完成bar和延迟未知。Node >=20；部署时执行 `npm ci --prefix workers/tradingview-history --ignore-scripts`，默认不启动worker，显式 `GET /api/history/AAPL?interval=5m&provider=tradingview` 才启用，默认路径仍为Yahoo。767项后端与生产构建、真实浏览器验收见[实施记录](docs/TRADINGVIEW_HISTORY_20261019.md)。


2026-10-20：TradingView对照快速切换周期／关闭读取时，后端会取消对应请求，并优先保留暖连接供下一次查询；取消无应答或协议不确定再回收进程。默认Yahoo和共享分析任务保持原行为。794项回归及控制样本见[验收记录](docs/REFERENCE_COOPERATIVE_CANCEL_20261020.md)。

## 离线证券名称目录

“个股行情 → 分组与名称查找”支持代码/英文名称及已有中文别名，从固定版本FinanceDatabase参考目录检索股票类和ETF候选，不再为名称查找读取行业热力图。2026-10-20快照为12195条，单次最多12条，候选列表独立滚动；目录分类与本地研究身份分开，交易状态未核验。

来源、许可、筛选、验收及离线重建命令见[证券目录说明](docs/SECURITY_DIRECTORY_20261020.md)。`scripts/build_finance_directory.py`以审核后的source-profile.json和raw/为输入，先`--dry-run`校验哈希/格式/退市标志，再生成JSON与MIT许可；不自行下载或运行远程代码。目录没有自动更新，缺失结果仍可直接输入代码查看。

## 官方国债日度曲线

“市场 → 全球市场 → 债券利率 → 展开官方曲线”按需读取美国财政部日度平价收益率，覆盖14期限、上一观测日比较及10年−2年/10年−3个月点差。默认不请求，精确发布时间未知，不替代盘中收益率报价；查询接口`GET /api/official/treasury-curve`。[来源、测试与限制](docs/TREASURY_CURVE_20261020.md)。

全球报价的日内辅助字段会校验类型和区间一致性，异常显示—，合法零值保留；旧缓存无需重写。可运行`node scripts/check_market_quote_details.cjs`检查真实页面组件的缺失值、主报价与零值展示（使用现有frontend本地TypeScript）。[2026-10-20修复与验收](docs/MARKET_QUOTE_DETAILS_20261020.md)。

同日后续：^IRX/^FVX/^TNX按已登记的百分数利率类型支持有限零/负值，前收非正时只计算绝对/bp变化；来源时间缺失仍不可用。利率卡片、顶部指标和图轴采用3位，原始4.075不再显示成4.08；不放宽普通价格或混用财政部CMT。[有效域、精度与1028项验收](docs/MARKET_QUOTE_DETAILS_20261020.md)。

全球最新报价现使用同一Yahoo来源的Spark批量传输（18只/批，最多2批并发），保留原预算和缓存/Chart回退；完整历史K线仍走原接口。缩略线按实际时间间隔显示稀疏采样，来源延迟未知不称实时。[实现、1046项测试、性能对照及真实超时记录](docs/YAHOO_QUOTE_BATCHING_20261020.md)。
全球历史图表读取有独立6秒工作预算并在浏览器切换/断连时回收当前请求。坏时间戳/OHLC跳过、异常成交量保持缺失、冲突重复点排除，页面显示清洗提示；桌面分类页扩大图表区域，手机单列。[生命周期、数据校验、1082项测试及布局验收](docs/GLOBAL_HISTORY_LIFETIME_20261021.md)。
“个股行情 → 短期事件／深度解析 → 添加公开材料 / X、Reddit 摘录”支持把公开原帖文本保存为当前股票证据；保存不调用模型、不抓取平台，缺失日期/作者/互动量不补造，内容仍待核实。正文有指纹和版本，切股票清草稿。支持原帖URL格式及[用法、1140项验收与限制](docs/SOCIAL_MATERIAL_20261021.md)。
公开材料保存已统一到SQLite原子事务：事件、正文、版本同时提交或回滚；改稿会保留合法旧全文，旧快照按原指纹读取。早先仅剩摘要的历史不能凭空恢复。[原子保存与完整版本的1149项验收](docs/MATERIAL_TRANSACTIONS_20261021.md)。
原始公开正文读取现有6秒工作预算、同文请求合并与条件缓存发布，避免旧网页覆盖手工摘录；支持Fed等使用role=main/#article的网页结构。HTML保留有界片段读取，现已接入有界PDF文本层提取（非OCR、表格未核验）。[1179项测试、真实源及性能验收](docs/PUBLIC_DOCUMENT_READER_20261021.md)。

公开摘录／新闻现在可先点“核对材料（不调用模型）”：按当前筛选或选择核对最多6条、2份正文片段，区分正文可读／未取得／仅标题／未核对，保留来源、日期与待核实标记。无模型预算也能预览，保存摘录与模型分析分开。[1197项测试与使用边界](docs/EVIDENCE_PREVIEW_20261021.md)。

宏观来源消息按明确经济／市场通道作候选关联，不再仅凭“袭击／欺诈／战争”等泛词进入每只股票；个股事件标注候选通道并保留待核实说明。[1261项测试与冻结样本回放](docs/MACRO_RELEVANCE_20261021.md)。

公开PDF可在“添加公开材料 / X、Reddit 摘录”中填链接后点击“从公开PDF提取摘录（不调用模型）”。最多8MiB／30物理页／16000字符，只追加到草稿，核对后另行保存；已有PDF事件材料核对／深研片段保留物理页码。扫描件／加密／拒绝访问明确不可用。[1315项测试、使用与限制](docs/PDF_EVIDENCE_20261021.md)。

公开财报来源现支持Apple财务报表目录及经官网核验的Tesla资料域名，材料表单附历史示例／来源说明；后台采集与交互正文读取分别限流，避免慢采集先耗尽PDF读取预算。仍不保证公共来源可用、表格结构正确或完整财报覆盖。[1380项验收与已知来源缺口](docs/ISSUER_DOCUMENT_POLICY_20261021.md)。

2026-10-24：优化“我的市场”首页的桌面分栏、手机布局、报价层级与风险来源展开，新增情报与当前股票快捷入口。生产构建及前端/浏览器检查通过；保持本地运行，未部署Sites。[实施与验收](docs/HOME_DASHBOARD_20261024.md)。


### Flash 流式实验辅助（2026-10-24）

`scripts/flash_stream_transport.py` 消费已由 `httpx_sse` 解码的事件，返回完整消息与首内容分片计时；不联网、不重试、不计费，未接入生产快析。依赖项目既有 venv / httpx-sse，验证：`.venv/bin/python -m pytest tests/test_flash_stream_transport.py -q`。输入为异步 SSE 事件，输出 `(body, metrics)`，异常流拒绝；不能将未校验分片当分析结果。[真实配对结果、费用与限制](docs/FLASH_STREAM_EXPERIMENT_20261024.md)。


实验 codec `backend/marketpilot/quick_wire.py` 提供输入长ID→请求局部e1短字符串、固定数组输出→原字段/原ID的严格恢复，纯stdlib、无网络或计费；检查：`.venv/bin/python -m pytest tests/test_quick_wire.py -q`。当前未接入生产，原因是[真实对照的社交证据质量门槛未通过](docs/FLASH_WIRE_EXPERIMENT_20261024.md)，不能把保存的加速样本当作可直接启用的生产方案。
