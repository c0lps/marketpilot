# MarketPilot 本机部署记录

- 名称：MarketPilot 0.1.0
- 用途：独立美股可视化、新闻情绪、策略证据、MCP。
- 来源：本任务本地实现；复用 <https://github.com/HKUDS/Vibe-Trading> 已有 0.1.13 和 Dexter 1.0.4。没有重新克隆/升级上游。
- 安装目录：`<PROJECT_ROOT>`
- 环境：Python 3.12.13 / 项目 `.venv`；Node 26.7.0；npm 项目依赖；FinBERT 模型在用户 Hugging Face 缓存。
- 安装：`uv sync --all-extras --frozen`；`npm --prefix frontend ci`；`npm --prefix frontend run build`。
- 前台启动：`./scripts/start.sh`。管理启动：`python3 scripts/marketpilot_local.py start` 或双击 `MarketPilot.command`。启动终端需保持打开；Ctrl+C 停止。
- 停止：前台 Ctrl+C；管理启动的进程用 `python3 scripts/marketpilot_local.py stop`。
- 地址：UI/API `127.0.0.1:8787`；可选 HTTP MCP `127.0.0.1:8788/mcp`；上游 REST `127.0.0.1:8899`。
- 测试：`.venv/bin/python -m pytest tests -q`；`npm --prefix frontend run build`；三份 `scripts/verify*/probe_live.py`。
- 输入：美股代码、公开市场数据、可选供应商密钥、本地既有回测产物。
- 输出：交互页面、JSON API、MCP JSON/Markdown、SQLite、DuckDB、Parquet、决策回放。运行数据位于 `data/` 并忽略提交。
- 密钥：项目 `.env` 权限 0600；复用私有 DeepSeek 配置只选择需要的键，没有打印或打包。
- 是否长期保留：建议。行情插件逐步补充，不以大型重复平台替代已有 Vibe。

## 常见错误与修复

| 现象 | 原因 / 修复 |
|---|---|
| localhost httpx 返回空 502 | 本机代理劫持回环；本地 API/MCP/Vibe 客户端使用 `trust_env=False` |
| `mcp.server.fastmcp` 不存在 | SDK 2.x 破坏性变更；本项目锁定 MCP 1.x，执行 frozen sync |
| 首次新闻情绪 pending | 模型下载/初始化与 LLM 有冷启动；先展示原始新闻，稍后自动刷新；不声称冷启动满足 10 秒 SLA |
| 日期旧但 status=ok | 请求成功不代表成交发生在当前时刻；查看 timestamp、数据年龄、最后成交时段 |
| 日涨跌幅异常 | 必须用 `previousClose`；多日 `chartPreviousClose` 是区间基准价 |
| 资金流/期权/SEC unavailable | 缺相应凭据或 SEC 联系 User-Agent；在本地 `.env` 设置后重启 |
| 回测有结果但 HOLD | 未匹配审核，或真实表现权重很低；看各子策略证据和拒绝原因 |
| Vibe REST unavailable | 打开既有 Vibe Trading.app；当前公开 CLI 与产物读取可独立工作 |
| MCP 已注册但聊天没有工具 | 新会话/重新加载客户端后发现工具；后端也必须运行 |

## 上游验证

2026-09-26 已执行用户指定 `vibe_phase1_verify.py`：Yahoo/DeepSeek/回归回测 `core_chain=pass`。Finnhub、Alpaca 凭据缺失。这个既有验证脚本会刷新回归产物，但未修改上游代码或配置。

新增回测首先通过既有包装 CLI 验证；随后改为调用同一安装的公共 `.venv/bin/vibe-trading`，使用独立 `data/vibe` 运行目录和环境白名单。没有导入 Vibe 内部 Python 包。原始上游部署和新项目之间只有明确契约。

## 接入与沉淀

- Codex 注册 `marketpilot`（stdio），修改前有权限 0600 的配置备份；没有输出原配置内容。
- `scripts/marketpilot_local.py` 和工具 README 已更新。
- `AGENTS.md`、策略文档、MCP 文档、验收报告和依赖锁文件在项目内。
- Docker Compose 为可选项，本次按需求默认裸跑，未提供未经验证的 Docker 配置。

LightGBM 回测附加包位于本项目 `data/vibe-deps`，通过子进程 PYTHONPATH 单独提供给既有 Vibe 引擎，未修改上游环境。复现：`uv pip install --target data/vibe-deps --no-deps lightgbm==4.6.0`。

## 2026-10-03 联合前端

统一入口见 [UNIFIED_WORKSPACE.md](docs/UNIFIED_WORKSPACE.md)。新增任务层、Vibe/Dexter 表单、任务历史与真实 run 报告；模型报告使用 react-markdown/remark-gfm 渲染，未启用原始 HTML。修复 macOS libomp 段错误：FinBERT 独立 worker；Vibe 子进程采用已有 OpenAI-compatible 适配器，保持模型/推理质量并解决工具多轮协议错误。新增验证脚本默认不调用模型。

## 2026-10-08 Futu 快照降级与架构修复

- 新增只读 Futu OpenD 美股/ETF 快照降级源 `backend/marketpilot/adapters/futu_snapshot.py` + `scripts/futu_snapshot_worker.py`（隔离 `data/futu-runtime/.venv`，批次合并一次 `get_market_snapshot`，无账户/交易/解锁/订阅）。需 OpenD 登录并监听 `127.0.0.1:11111`；未启用/断线时快速降级，安全错误码不泄密。
- 报价链：TradingView → Futu 快照（可关闭 `FUTU_SNAPSHOT_ENABLED`）→ market adapter；显式 `QUOTE_PROVIDER=futu` 时 Futu 优先。
- 日历 `/api/calendar/{symbol}` 去全局锁、按 symbol/date 单飞、约 4s 预算；慢源标 unavailable 不丢整表；vintages 改 batch 读取。
- `history`/`signals` 各加整体 deadline；signals 历史 stale 时保持 HOLD/size0。
- 证据、before/after 与限制见 [docs/ARCHITECTURE_REVIEW_20261008.md](docs/ARCHITECTURE_REVIEW_20261008.md)。

## PDF 文本层读取

项目环境通过 `uv sync` 安装锁定的 `pypdf==6.21.1`；无需系统Poppler或OCR服务参与业务读取。解析子进程使用当前项目Python的 `-I` 隔离模式及现有AnyIO清理设施，公共链接白名单／6秒预算保持。Poppler仅用于本轮样本视觉验收，不是服务运行依赖。受限来源、扫描件或加密PDF不会自动改用外部模型。参见 [PDF验收](docs/PDF_EVIDENCE_20261021.md)。


## 2026-10-23 DOCX 文本读取

无需新增依赖，复用项目现有 defusedxml 与 Python 标准库；PDF/DOCX 共用有界隔离子进程 runner。严格 DOCX MIME、8MiB 下载、32MiB 声明展开、3秒解析及6秒读取预算，断连回收。仅支持常规主文档与精确允许的官方来源，读取不调用模型、不保存。前端构建后已使用托管 launcher 重载并实际页面验收。完整限制、日志与复现入口见 [DOCX_LINK_IMPORT_20261023.md](docs/DOCX_LINK_IMPORT_20261023.md)。


## 2026-10-23 Vibe健康检查

原公开OpenAPI REST探测改为目标URL隔离的5秒成功/1秒失败内存缓存与并发合并；1.2秒协作预算、512KiB响应上限。`checked_at`是原探测时点，`cache_hit/cache_age_ms/cache_ttl_ms`说明复用；纯队列超时不代表访问过上游。CLI就绪状态仍独立读取，REST离线不禁用可用CLI。无新依赖、无上游改动，托管重载即可。验收与恢复窗口见[记录](docs/VIBE_HEALTH_20261023.md)。


## 2026-10-23 财务研究证据

新增GET `/api/research-financial-context/{symbol}`，复用原Service.financials及缓存/worker，无新依赖；只读、不调用模型、不创建任务，但缓存可能更新。显式financial研究模式并发准备2FY/4FQ参考，业务日金额准入不变。原研究预检仍纯本地，前端无变动；使用原托管launcher重载。数据/时间/单位与取消边界见[记录](docs/FINANCIAL_RESEARCH_20261023.md)。


## 2026-10-23 模型HTTP计时与问答连接生命期

HTTPX既有共享client加本请求response hook，记录header/body等待，网络/模型/输出/HTTPtimeout与账本语义不变；旧用量无字段保持未知。前端“本机模型请求token记录”可展开耗时。单次问答POST已解析正文后使用body_consumed监听断连并等待自身清理，后台Workspace作业不受此行为影响。无新依赖；后端托管重载与前端构建均已完成。[范围与边界](docs/MODEL_HTTP_TIMING_20261023.md)。


## 2026-10-23 同轮问答工具去重

Service.qa每个assistant轮次局部复用相同工具/股票的序列化结果，保留所有tool_call_id回复；不跨轮、不改变报价源时点/模型/预算/后台作业。无新依赖或UI修改，沿用托管launcher重载后端。[验证和模拟收益边界](docs/QA_BATCH_DEDUP_20261023.md)。

## 2026-10-23 问答工具并行

新qa_tool_batch模块将同一模型轮次的独立读取有界并行，最多3个外层adapter任务；原顺序/去重/证据准入/源时点保持。非法批次先拒绝，普通失败与断连回收本批任务，底层共享刷新保持原所有权。无新依赖/配置/UI，使用原托管launcher重载后端。[验收、收益及限制](docs/QA_PARALLEL_TOOLS_20261023.md)。

## 2026-10-23 快析输入范围

新增纯quick_input模块记录实际发送的标题/摘要片段及用户材料覆盖，稀疏标记提供给Flash、完整计数保存在本地审计。新导入材料长度随原事务保存，无表结构迁移，旧数据不回填。快析版本/签名变化只影响未来显式请求，预算/自动分析保持原状态。无新依赖、前端或模型配置变动，沿用托管launcher重载。[范围、请求开销及验收](docs/QUICK_INPUT_SCOPE_20261023.md)。

## 2026-10-23 已完成问答复用

Service.qa在同一证据上已返回符合最终契约且无待执行工具时，直接复用该答复；未完成/非法内容仍原单次收尾，原约束在工具阶段明确条件后前置。模型配置、数据/工具、记账和超时不变，无新依赖或UI变动，托管重载后端生效。[模型调用减少条件及模拟限制](docs/QA_FINAL_REUSE_20261023.md)。

## 2026-10-23 研究台共享轮询

当前main挂载ResearchDesk使用现有共享useApi读取工作区状态、任务列表、RUN列表及活跃任务；与ReportCatalog共用任务列表。隐藏/卸载管理仅影响订阅GET，不取消后台研究。无依赖/后端变化，生产前端已构建发布；后端不需重启。[实际界面、行为及请求对比](docs/RESEARCH_SHARED_POLLING_20261023.md)。

## 2026-10-23 研究回执归属

ResearchDesk将回执绑定页面上下文和视图代次，分离POST在途锁与可取消GET；拒绝迟到回写和不匹配报告，保持跨股票历史阅读及后台研究。原POST payload/JSX/后端/业务预算不变，生产前端构建发布即可，无需后端重启。[验收、任务继续运行与幂等性边界](docs/RESEARCH_RECEIPT_OWNERSHIP_20261023.md)。

### 2026-10-24 快析报告交接

通过现有`npm --prefix frontend run build`原子构建更新本地前端，后台终态到完整报告读取之间显示真实状态和只读重试，未重启后端或改生产预算。12场景、既有前端回归及实际组件合成浏览器验收通过；原用户页未强制刷新。[记录](docs/QUICK_REPORT_HANDOFF_20261024.md)。

### 2026-10-24 来源失败退避

1647项后端检查通过后，通过已有marketpilot_local.py stop/start受管理重载；collect_due在刷新/设置/重启后继续遵守已存来源退避，页面显示剩余等待。实际BLS失败时间保留、剩余秒数递减，业务预算未改。未改前端或上游Vibe。[记录](docs/SOURCE_COOLDOWN_IMPLEMENTATION_20261024.md)。

### 2026-10-24 采集队列与刷新唤醒

完整后端1678项及前端构建通过后，经现有管理器stop/start重载：采集排队最多5秒、排队加fetch共25秒协作式预算、未开始来源下一轮重试，保留采集中刷新信号。前端仅增加排队原因中文映射。HTTP健康/实际新闻页面与保护检查通过，生产预算未改。[详细记录](docs/COLLECTION_DEADLINE_20261024.md)。

### 2026-10-24 摘要轻量读取

1705后端检查和冻结新旧API字节等价验证后，经已有管理器重载后端；摘要跳过事件跟踪与完整任务视图，保留原范围/状态/引擎口径。生产接口读取与保护检查通过；前端未改未构建，生产模型预算保持暂停。[验收](docs/SUMMARY_READ_PATH_20261024.md)。

### 2026-10-24 新闻完整匹配与版本缓存

1766后端检查及冻结14774行全库参考等价后，通过原marketpilot_local.py stop/start托管重载。Store首次初始化仅新增新闻generation表和三个同事务触发器；不重写旧新闻正文或历史报告。完整匹配结果保留120事件上限，进程8项LRU随新闻/规则变化失效，重启或失效首读约0.33–0.41秒，热读复用。来源健康/跟踪仍逐次读，预算状态不变，无收费业务请求。前端未改未构建；实际摘要/完整GET、health、历史数据保护检查通过。[验收与限制](docs/NEWS_CANDIDATE_SCOPE_20261024.md)。

### 2026-10-24 新闻冷读准入顺序

1788后端检查与冻结九代码完整结果等价后，通过原管理器stop/start重载。仅NI先筛关联、再做原utility准入，无数据库迁移、依赖、来源/模型/预算或前端变更；相关utility仍拒。实际API/health/历史保护通过，首读仍受语料/采集/负载影响。[实验与验收](docs/NEWS_MATCH_ORDER_20261024.md)。

### 2026-10-24 收件箱监测范围

前端TypeScript/生产构建通过并原子更新dist，NewsInbox按watchlist集合绑定阅读实例归属；新入口引用的NewsInbox-BXJjC0-K.js与HTTP服务内容哈希一致。真实组件合成浏览器1280/390px通过，临时验收入口已清理。后端未改未重启、预算门控及历史记录保持。[验收](docs/INBOX_SCOPE_20261024.md)。

### 2026-10-24 事件详情操作与缓存读取

23场景及前端回归/构建通过后，本地dist原子更新；当前index-DrP7bTJL.js包含新的事件详情缓存入口，HTTP哈希一致。真实组件合成浏览器1280/390通过，生产只读cache查询与历史保护通过；临时验收入口已清理。后端、模型、预算与来源权限均未改，已有页面需刷新载入新前端。[验收](docs/EVENT_READER_ACTIONS_20261024.md)。

### 2026-10-24 保存版本与当前草稿

前端回归与TypeScript/生产构建通过，当前index-CGLLl56U.js的HTTP哈希已核对；事件详情区分已提交版本与当前未保存草稿，原后端API/预算保持。真实组件合成1280/390通过、临时入口已清理；用户已有页面需刷新载入新构建。[验收](docs/EVENT_NOTE_SAVE_20261024.md)。

### 2026-10-24 财务期间质量提示

最终1840后端检查、财务前端回归与生产构建通过后，按原管理器托管重载；新/旧财务参考返回统一追加归属歧义提示，不迁移或重写缓存。前端不可用诊断可见；实际NVDA/TSLL接口、HTTP构建哈希、历史保护通过，临时合成入口清理。预算、模型、Vibe与外部权限未改。[完整验收](docs/FINANCIAL_PERIOD_QUALITY_20261024.md)。


### 2026-10-24 财务研究预览期间提示

前端类型检查、22 新边界场景、原预览回归和生产构建通过；index-Ceinoi5S.js HTTP 哈希一致。全来源期间提示现可进入免费预览，真实组件合成 1280/390px 验收通过，临时入口已清理。后端和业务预算保持，已有页面刷新后加载新前端。[完整验收](docs/FINANCIAL_PREVIEW_PERIODS_20261024.md)。


### 2026-10-24 新闻匹配预编译上下文

1859后端测试及冻结内容一致性通过后，经原管理器托管重载，当前PID68550/启动句柄46014。实际摘要/完整资讯GET正常，历史保护、15业务usage/16任务与budget_paused保持。前端73源码不变、未重建；模型/生产预算/来源权限保持。[配对计时与完整验收](docs/NEWS_MATCH_PREPARATION_20261024.md)。
