# 依赖、数据权限与情报处理链路核实（2026-10-09）

核实方式：本地源码、只读HTTP接口、OpenD当前窗口及既有SDK快照、既有Vibe运行产物。未启动研究/回测、未调用付费模型、未启动或重启上游服务，未修改业务配置。本文为核实记录，不代表完成下列缺口的修复。

## 核实结论

- MarketPilot API正常；Vibe REST 8899端口无监听，health报ConnectError。Vibe应用存在于既有部署的outputs目录，但当前没有Vibe进程。应用启动器存在，源码在应用打开后才启动serve --port 8899；最新可定位app启动标记为2026-08-16，未取得足够证据判断历史退出原因。
- Vibe不是整体不可用：/api/workspace/status显示CLI环境与模型配置存在，available=true（配置就绪，不是本次执行成功）；/api/runs实际通过只读文件回退返回9份历史运行产物，有收益、回撤及组合风险字段。REST缺失不阻断该历史回退，也不能据此宣称新回测已验证可运行。
- OpenD进程已连接，端口11111；当前窗口显示美股股票LV2，美股指数、期权及所列期货权限为无权限。未输出账号身份、未购买或订阅。直接只读AAPL、TSLL快照返回ok；权限事实不等同于所有供应商/市场的实时授权，也未测得端到端延迟。
- 本次AAPL市场API实际来源为TradingView authenticated scanner、timestamp=null、delay_level=unknown；来源会按当前路径变化，不能固定描述成Futu。
- 新发现可复现缺陷：Futu返回update_time含毫秒，例如2026-10-09 00:55:44.592；parse_update_time只接受整秒或分钟，返回None，normalize丢失timestamp。整秒对照正常。该解析缺陷尚未修复，不应靠retrieved_at替代来源时间。
- AAPL SEC公告接口实际unavailable，reason=Set SEC_USER_AGENT to a real contact identity。此字段是SEC要求的真实联系身份，不是购买行情权限；目前未提供，未代填。
- AAPL/XLK研究准备接口实际read_only=true，组合computed_values=null，成本unknown。本机没有已验收的结构化DCF计算服务或通用组合计算入口；上游Dexter有财务与估值数据工具，财务/搜索服务未完整配置，且未证明可复现DCF。既有Vibe组合回测产物不等于通用组合分析器。

## 当前情报处理责任

| 层 | 负责模块 | 实際职责 |
|---|---|---|
| 采集调度 | app.lifespan + NewsIntelligence.run/collect_due | 服务启动后持续后台采集，15秒检查到期任务；公司源间隔按当前配置180秒，来源抓取并发2；不依赖页面开着 |
| 接入 | NewsAdapter、NewsIntelligence.rss/webpage | Yahoo搜索/RSS、Google RSS、Fed/BLS/BBC及发行人网页；行情/SEC另由各自adapter接入 |
| 标准化与存储 | normalize + Store.ingest_news | URL清洗、来源/发布时间/首次发现时间、内容哈希、SQLite条目与修订记录 |
| 事件归并与关联 | events/matches | 当前主要按标准化标题哈希归并，同标题多来源优先原始公告；不是语义理解或独立事实核查；映射股票、ETF底层与宏观事件 |
| 快速影响分析 | execute_quick + MarketPilot LLM.complete | 小批事件及报价 -> Pro结构化分析，验证事件引用、落盘与缓存；推断与事实须分开 |
| 深研任务 | Workspace | 组织新闻、行情、历史、标的身份及可选日历/期权证据，调用Dexter/Vibe或MarketPilot证据推理；记录实际引擎、证据与任务状态 |
| 另一路情绪流程 | Service._news_full/sentiment | 按需再次取新闻与可选SEC 8-K、孤立FinBERT工作进程和LLM摘要，10分钟结果缓存/内容摘要缓存；尚未完全复用事件库 |

## 当前状态及收费触发

TSLL只读情报接口本次返回82个关联事件；其11个启用源9个可用，BLS CPI/就业两源SourceError，不能推断具体HTTP原因。auto_quick=true。自动快速解析只在非回填的新高优先级、原始来源或BBC候选到达时触发，当前实现最多3次/滚动小时、单快速任务，并有内容签名复用；这是次数保护，不是人民币预算上限。

业务模型仍deepseek-v4-pro，与编程执行DSH Flash不同。本地LLM记录本次显示15次成功：news_impact 13、news_deep 2；最近为2026-10-09T04:12:46Z。此统计仅MarketPilot LLM.complete，排除原生Dexter及Vibe桥，不能当作全账户账单。按需情绪GET也可能触发LLM摘要；读取intelligence视图自身不发起该分析。

## 架构判断与优先级

已有集中新闻链和统一业务协调层，尚非所有情报单一流水线：新闻事件、情绪、SEC和行情处理路径不同；完整原文、财务数值与发布前共识缺口仍在。

建议顺序：修复来源毫秒时间解析；区分REST在线、CLI就绪及实际可执行；补真实SEC联系身份并诊断BLS源；集中全部模型的预算/用量记录；让情绪分析复用事件库与证据版本；最后补可复现DCF及组合计算。以上需分别验证，不能靠能力目录声明代替实现。

---

## 2026-10-09 修复验收节（改前审计在上）

**上文第 1–37 行是改前审计原文，保留不动**：其中“核实结论”记录的 Futu 毫秒时间解析缺陷、Vibe REST 8899 无监听、BLS 两源 SourceError、情绪未复用事件库、金额记录分散等，都是修复前的证据快照，不代表当前状态。本节记录同日的修复与再次核实。

- **来源时间**：Futu `update_time` 现同时接受整秒、毫秒与微秒，并按纽约时区（含 DST）解析为**来源时间**；不再用 `retrieved_at` 冒充来源时刻。整秒对照仍正常。
- **Vibe REST**：8899 已由 Codex 恢复。本次只读复核：`GET /health` → 200 `{"status":"healthy","service":"Vibe-Trading API"}`，`GET /openapi.json` → **57 paths**。但 `/api/workspace/status` 的 scheduler 与 channels 仍为 `false`（未启用）——REST 在线不等于调度或渠道已启用。
- **三类状态分开**：REST 在线、CLI 就绪、实际可执行分别记录、分别验证，不用其一推断其二。
- **历史产物**：历史 REST 目录与本地 9 份 artifact 已去重合并，保留各自原始指标、content hash 与时间；不重算、不覆盖、不提升为已验收回测。
- **来源可用性**：BLS 官方 RSS 在本机为 `access_denied`（安全拒绝），保留安全错误码并采用 >=900s 退避；**不谎称已恢复**。SEC 仍缺用户真实 User-Agent（SEC 要求的真实联系身份），维持 unavailable，未代填。
- **情绪链路**：情绪分析复用事件库与证据版本；`GET` 情报视图不生成收费摘要；关联事件缺失时为 `pending`。读取视图本身不触发 LLM。
- **预算/用量**：共享 SQLite 记录本机日金额，默认**未设置**（¥5 是 DSH 实现预算，不是业务研究预算）。未设置、金额为 0、单价未知的请求一律拒绝；跨日与进程重启保留未结记录；usage 缺失或请求被取消时按 **unknown 保守保留**（不写 0）；Vibe 桥计数并入同一 ledger，状态见 `GET /api/llm-budget`（`backend/marketpilot/app.py:180`）。
- **研究准备接口**：`research_preflight` 的 `cost.note` 更新为“本准备接口不调用模型、不估算研究总费用，保持 unknown；实际本机日金额与保守预留状态见 /api/llm-budget，预留控制不是平台账户硬限额”。字段 schema 未变，接口仍为纯 local（`llm_calls=false`、`external_requests=false`、`task_started=false`），不读取凭据。
- **执行引擎**：原生 Dexter 的硬编码直连暂不执行；受控 MarketPilot 证据深研标注**实际 engine**。业务模型仍 `deepseek-v4-pro`（与编程执行 DSH Flash 不同）。
- **限额性质**：本机预留控制不是平台账户硬上限。
- **价格快照**：成本估算所用日期价格快照为官方 **2026-10-09 peak** 价表，金额是声明值，不是实时计费器读数。
- **未新增数值计算**：本轮未新增 DCF / 组合数值计算；上游虽存在 DCF playbook，但不等同于本机已验收的计算器，仍按“未验收”对待。

**验收证据**：`.venv/bin/python -m pytest tests -q` → **337 passed, 9 warnings in 10.25s**（9 项均为既有 lxml `strip_cdata` DeprecationWarning，无隐藏警告）；`tests/test_intelligence_acceptance.py` 单独 **39 passed**，含新增“桥请求被取消时保留 unknown 成本并记录 usage”用例，未弱化既有断言。前端前一批次的独立 `npm --prefix frontend run build` 与 `check_client_requests` 已通过，本轮未改前端，故未重复执行。

**未宣称**：本次未部署 MarketPilot、未重启任何服务；现场核验与独立重启由 Codex 后续执行。Vibe 8899 的可用性为本次 `GET /health` 的现场观测，不是 SLA。

## 2026-10-09 情报链路修复：独立上线验收

上方同日审计/验收内容属于改前或前批历史。本节为修复后现场结果，代码由 DSH Flash/Low 执行，Codex 独立验收。

- 后端全量 **337 passed, 9 warnings**；9 项为既有 lxml 弃用警告。新增独立契约覆盖费用并发、跨日与重启、取消/缺用量、桥接记录、新闻 GET 不收费、ETF 来源时间及未计量原生引擎禁止执行。前端生产构建与 `check_client_requests.cjs` 通过。
- 已用既有启动器重载 MarketPilot；只读新接口、生产 UI 与费用入口已现场核验。预算未配置，`daily_limit=null`，页面深研按钮禁用；新闻采集与历史读取正常，不自动设置业务预算。
- Futu 真实样本 `2026-10-09 03:12:21.115` 正确转换为 `2026-10-09T07:12:21.115000+00:00`；仍保持 `delay_level=unknown`，毫秒时间正确不等于完成实时延迟验证。
- Vibe REST `127.0.0.1:8899` 已恢复（health/OpenAPI 正常）；调度研究与消息通道关闭。CLI就绪、REST在线、实际研究执行验证分别展示，没有发起新回测或研究。原有本地9份历史产物与REST目录合并后10份，原metrics与code_sha256全部保持。
- 共享本机预留账本覆盖 MarketPilot 模型与 Vibe 桥；不包含其他工具/平台账户全部消费。默认未设金额时拒绝收费；缺用量/取消保守保留，跨日未结占额度，原生Dexter暂停直连，深研使用明确标记的受控证据引擎。此为本机保守预留控制，不是平台账户硬上限。业务默认模型仍 `deepseek-v4-pro`。
- 情绪分析复用已有事件，浏览GET不生成付费摘要；无事件返回pending。原有15次模型记录仍保留，现场最近记录为2026-10-09T04:12:46Z，修复期间没有新增业务模型请求。
- BLS官方RSS仍被本机访问拒绝，已展示access_denied和增加至少900秒退避，未绕过限制。SEC真实联系身份尚未提供，未编造User-Agent。DCF与通用组合数值模块未新增；上游DCF playbook不等于已验收的数值服务。
