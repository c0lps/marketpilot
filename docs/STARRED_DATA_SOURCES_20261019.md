# 星标数据方案与 MarketPilot 采用判断 · 2026-10-19

结论：优先试验 tvscreener 的筛选／财务能力，以及 TradingView-API 的 K线旁路；FinanceDatabase 适合补标的目录，global-stock-data 适合挑选官方宏观／披露／做空数据代码。没有一个社区封装能自动补齐交易所权限或变成完整实时数据源。

本轮以本机星标**历史归档139项**为入口，筛出“金融数据与行情终端”16项；重点复核5项的当前上游文档／元数据，其中 tvscreener 与 global-stock-data 还定向阅读了源码／技能中的数据实现。其余项目按归档定位初筛，不宣称逐一安装运行。此前更广泛的金融方案比较见 [FINANCE_SOLUTIONS_COMPARISON.md](<PROJECT_ROOT>/docs/FINANCE_SOLUTIONS_COMPARISON.md)，当时127项的快照与今天139项口径不同。实际当前 Star 列表未重新同步，本轮没有改变 Star、点赞、仓库设置或推送。

## 当前系统接入事实

- TradingView 股票报价已通过本地登录态 scanner 适配器接入；期权也有 scanner 适配器。因此不是从零接 TradingView。
- 个股历史K线仍走 Yahoo chart／既有 yfinance 可选恢复路径，尚没有 TradingView K线适配器。两条 Yahoo 路径共享上游，不能视为独立数据源。
- scanner 没有经确认的最后成交时刻，当前 quote 的 timestamp 保持 null；取数成功、登录态存在、streaming 模式、实时数据权限是不同事实。期权适配器保留逐笔不可用、成交时刻未知及字段缺失状态。
- 当前代码证据：[报价适配器](<PROJECT_ROOT>/backend/marketpilot/adapters/tradingview_quote.py)、[期权适配器](<PROJECT_ROOT>/backend/marketpilot/adapters/tradingview_options.py)、[历史行情](<PROJECT_ROOT>/backend/marketpilot/adapters/market.py)。这不代表重新验过本机账户订阅或所有品种权限。

## 五项优先候选

| 方案 | 建议用途 | 对现有系统的价值 | 本轮结论 |
|---|---|---|---|
| [deepentropy/tvscreener](https://github.com/deepentropy/tvscreener) | Python筛选、字段发现、财务与事件查询 | 补批量选股、估值／行业字段及财务输入候选 | 优先隔离试点；不直接替换已登录报价 |
| [Mathieu2301/TradingView-API](https://github.com/Mathieu2301/TradingView-API) | K线、持续报价、指标读取 | 给Yahoo历史行情增加不同上游的备选 | 优先做K线小样本旁路，不立即切主源 |
| [JerBouma/FinanceDatabase](https://github.com/JerBouma/FinanceDatabase) | 股票／ETF／交易所／币种目录 | 改善搜索、资产识别与代码映射 | 可建立本地目录候选；不是实时行情或财务库 |
| [simonlin1212/global-stock-data](https://github.com/simonlin1212/global-stock-data) | 官方宏观、SEC、FINRA等适配示例 | 补披露、宏观、做空指标输入 | 有选择抽取，逐源核验，不整体运行SKILL |
| [OpenBB／ODP](https://github.com/openbq-org/OpenBB) | 数据集成与统一消费接口 | 跨provider的数据模型、Python／REST／MCP | 按需桥接选定接口，暂不替换整个后端 |

### tvscreener：扩展能力有价值，实时性不能照 README 推断

当前源码版本0.8.1；README／文档列出筛选、财务、日历、新闻与文件查询功能。[财务接口文档](https://deepentropy.github.io/tvscreener/docs/guide/fundamentals/)说明年度、季度等口径及报告币种；本轮没有运行这些函数获取完整财报，不能把已列函数当作全部字段已可用。

源码的 WebSocket Connection 使用固定匿名 token `unauthorized_user_token`，构造参数只有超时；[实现](https://github.com/deepentropy/tvscreener/blob/main/tvscreener/_websocket.py)未直接接上我们现有登录态。不能把这个默认流直接替换认证报价。同步 requests／WebSocket 操作应放在有内部超时的独立worker或线程中，财务与文件查询留在后台采集，不能塞进 Flash 快析热路径。

许可声明需确认：[LICENSE](https://github.com/deepentropy/tvscreener/blob/main/LICENSE)与GitHub检测为Apache-2.0，但[pyproject.toml](https://github.com/deepentropy/tvscreener/blob/main/pyproject.toml)写MIT；采用发布物前固定版本并核对声明。这里记录不一致，不给出已完成许可审查的结论。

### TradingView-API：最贴近目前K线缺口

当前 README 与 npm 注册表核验：默认 latest 已为 **4.0.0**，不是旧专题所说的“默认V3、仓库V4预览”。[当前文档](https://github.com/Mathieu2301/TradingView-API/blob/main/README.md)提供 getCandles／watchCandles 与 timeout、AbortSignal、共享client等入口；V4是破坏性API变化，应固定版本，不能混用V3 Client示例。

建议用独立、可关闭的持久Node worker对接Python后端，复用连接／批量订阅，凭据只留本机，不入日志或模型提示。先比较AAPL、NVDA和ETF的5m／15m／1h／1d，核对交易时段、复权、币种、缺口、完成bar和来源时刻。新源缓存键与输入指纹应带provider／口径，已冻结回测输入不得被当前行情替换。不是验证通过就自动做主源切换。

npm与package.json声明ISC；本次仓库根LICENSE请求404，不能说已经核对了完整许可文本。CLI向导会提供托管Agent／启动编程CLI等路径，试验时直接采用库模块，不需要运行这些向导或引入新的外部Agent。

### global-stock-data：挑数据适配代码，不能照搬“流”的解释

[README](https://github.com/simonlin1212/global-stock-data)与已阅读SKILL包含SEC、FINRA、央行／财政宏观及Cboe期权适配。优先审阅官方宏观和披露数据；SEC仍需符合官方访问要求，不假定零鉴权等于无使用条件。

Cboe期权代码是延时链，作者亦标需授权；本轮未测试该端点或确认使用权，不能作为立即可用的免费OPRA实时方案。其 unusual_activity 使用成交量／持仓量比等筛选；该比值不能直接证明新建仓，更不能确认主动买卖方向。FINRA每日短售成交量也不能混成未平仓做空余额。已有[期权选型记录](<PROJECT_ROOT>/docs/OPTIONS_DATA_SELECTION.md)的权限／字段缺口仍需实际核验。

### FinanceDatabase 与 OpenBB：目录和集成层

[FinanceDatabase](https://github.com/JerBouma/FinanceDatabase)明确定位于标的分类信息，非最新财务或股价；可离线建立轻量目录，保留来源日期，处理NMS／NASDAQ等交易所映射、重复代码和退市标的，不能把目录元数据直接当成当前交易状态。不能据此给未知ETF自动套公司财报。

[OpenBB当前README](https://github.com/openbq-org/OpenBB)定位于连接公开、许可和私有数据，再供Python／REST／MCP等消费；旧OpenBB-finance地址当前会跳转openbq-org。它是集成层，仍取决于具体provider的账号、覆盖和口径，不是替代数据授权。先复用特定数据模型／provider接口，避免为几个字段部署另一套重型研究平台。

## 小样本协议实测

只发送一次**匿名** TradingView america scanner 请求，未读账号cookie、未安装候选库，AAPL／NVDA各返回一行：name、close、currency、sector、market_cap_basic、price_earnings_ttm、update_mode这7个字段均非空，两者模式均为 **delayed_streaming_900**。HTTP200、约399.7ms，只是本次单样本。

取数时刻为2026-10-19T11:37:38Z，**不是行情成交时刻**。这只证明底层scanner本次可返回指定字段，既不是tvscreener包运行验收，也不是完整财报、K线、WebSocket或实时权限验证。当前已登录链路的模式可能不同，没有把匿名结果外推为本机全部账号权限。

TradingView官方说明：[数据API并非公开行情开发接口](https://www.tradingview.com/support/solutions/43000474413-i-need-access-to-your-api-in-order-to-get-data-or-indicator-values/)；[默认美股图表可使用Cboe替代市场数据](https://www.tradingview.com/support/solutions/43000473924-is-us-stock-market-data-free-by-default/)；[付费计划不自动覆盖交易所额外数据费用](https://www.tradingview.com/support/solutions/43000471705-how-to-purchase-additional-market-data/)。因此要区分数据市场、延迟、快照／逐笔、显示／后端使用及具体字段，而不能仅检查是否Premium或是否登录。

## 16项数据／行情项目初筛全表

“重点”表示本轮有当前上游文档／元数据复核；其中tvscreener、global-stock-data另有源码片段审阅。“归档”仅依据已整理历史信息判断适用范围，未重新验证运行、性能或许可。

| 仓库 | 采用判断 | 证据层级 |
|---|---|---|
| deepentropy/tvscreener | 筛选／财务候选，优先隔离试点 | 重点＋局部源码＋底层匿名协议样本 |
| Mathieu2301/TradingView-API | K线备选，固定V4再做旁路 | 重点＋npm版本／包元数据 |
| JerBouma/FinanceDatabase | 本地标的分类与代码映射 | 重点，未安装 |
| simonlin1212/global-stock-data | 选择官方源实现，过滤不成立的流向推断 | 重点＋局部源码，未运行整套Skill |
| OpenBB-finance/OpenBB | 数据集成层按需桥接，现跳转openbq-org | 重点，未部署 |
| Fincept-Corporation/FinceptTerminal | 参考估值／组合功能，不当直接行情源 | 归档 |
| gloom-sh/gloomberb | 参考终端交互及插件设计 | 归档 |
| Open-Dev-Society/OpenStock | 参考看板／关注列表；widgets不等于行情API | 归档 |
| theBigGavin/marketingdashboard | 参考多市场／产业链信息布局 | 归档 |
| middletoo/US_Stock_Crash_Monitor | 参考风险指标组织，需单独校准评分 | 归档 |
| HiThink-Tech/Financial-API | A股扩展候选，非当前美股主链优先项 | 归档 |
| handsomejustin/easy_tdx | 通达信生态候选，暂不引入美股链 | 归档 |
| Micro-sheep/efinance | 国内股票／基金数据候选，先核对市场覆盖 | 归档 |
| shidenggui/easyquotation | A股／港股轻量行情候选，不补美股核心缺口 | 归档 |
| simonlin1212/a-stock-data | A股数据工具参考，当前目标优先级较低 | 归档 |
| hzm0321/real-time-fund | 国内基金估值工作流，非本系统当前核心 | 归档 |

另有one-quant-doc、chan.py、nautilus_trader等归档，分别更接近指标文档／算法／回测引擎；不应把它们归为行情数据源。本轮没有重新验证这些实现。

## 推荐接入顺序与验收

1. 筛选／财务旁路：先定义需要的字段与财务口径，按20个自选以内批量取数，保留缺失字段、币种、财年／季度、报告期与披露时刻。报告期结束不等于当时已披露；披露日未知的数据不能用于点时财务回测，也不能据此直接生成可靠DCF。
2. TradingView K线旁路：固定V4，核对账号权限；与Yahoo同标的／同完成时点对照，独立worker、限流、超时、取消和断流恢复；验证后再决定是否作为备用源。旧报告与冻结输入保持原样。
3. 扩展官方披露／宏观：从global-stock-data挑当前缺口，按每个上游独立适配，保留真实发布日期／修订／统计口径。FinanceDatabase用于目录，OpenBB用于确有需要的provider整合。

建议数据链路：候选适配器 → 来源／时间／币种／完整性校验 → 本地缓存与证据保存 → 页面／规则计算／Flash解释。不要让Flash直接携带cookie抓取行情，也不要把新财务慢查询加入现有快析热路径。

## 本轮边界与证据



## 后续已落地：并发报价合并

选型后的首个实施批次已完成：复用经实测的 OR-name scanner 协议，在原有 TradingView 适配器内合并并发报价，未安装／复制 tvscreener 包或切换主数据源。10代码合成样本请求10→1；独立相关39项、全量722项通过，已托管重载。实测范围、单代码额外等待、取消／限流保护和实时权限限制见[报价合并验收](TRADINGVIEW_BATCHING_20261019.md)。财务、K线、目录等候选仍按上表区分未验证／待接入。


## 后续已落地：TradingView K线对照

Mathieu2301/TradingView-API 的 npm 4.0.0 已固定安装并实测，加入独立worker、显式history provider和页面“TradingView对照”，六周期可读；默认Yahoo与回测保持原样。匿名实际市场为BATS/Cboe One，日内OHLC与Yahoo有差异，不能据成功取数认定同源或实时。767项后端、构建、真实浏览器与取消／回收验收见[实施记录](TRADINGVIEW_HISTORY_20261019.md)。财务、目录等其余候选仍保持各自未接入状态。

## 后续已落地：标准化财务参考（2026-10-20）

tvscreener的公开财务协议已验证并抽取为本机独立入口，复用现有Node 4.0.0，无新增tvscreener依赖。按需展示FY/FQ九项金额，AAPL/NVDA真实样本可读，BABA保留27个缺值，ETF不自动代查底层。期间锚点≠原始报告结束日，供应商金额币种≠已核验的发行人报告币种，原始披露日期/币种/FX仍未知；不进入Flash热路径或点时回测。后端855项、前端构建及浏览器验收通过并已部署；细节见[实施与数据质量验收](FINANCIAL_REFERENCE_20261020.md)。FinanceDatabase标的目录、官方SEC结构化补充等仍按各自状态待接入，不能据此认定所有候选已落地。

## 后续已落地：FinanceDatabase离线名称目录（2026-10-20）

已采用固定提交的美国交易所股票类/ETF分片，筛掉来源退市标记与当前不支持代码后，生成12195条离线候选。名称搜索不再联网读取行业热力图；保留现有中文别名、本地身份与目录分类分列、原始交易所代码、未知记录时点和目录来源。无需安装FinanceDatabase包/MCP或新依赖，MIT许可已随参考数据保留。

937项后端、构建和真实桌面/手机验收通过并已重载，生产热查询小样本中位约2.7ms。目录不是实时行情、当前可交易证券清单或财务数据；本地unknown不因目录匹配而升级。官方SEC补充、PIT/DCF等仍未由本批解决。[实施与数据质量验收](SECURITY_DIRECTORY_20261020.md)。本报告前半部是10/19选型快照，后续采用状态以各实施记录为准。

## 后续已落地：官方Treasury日度平价收益率曲线（2026-10-20）

采用global-stock-data中官方源优先的选型思路，直接核验财政部官方年度XML，未运行上游整套SKILL或据第三方分级宣称授权。独立读取14期限、同日点差/上一观测日变化，保留未知发布时间，不作为盘中^TNX/^IRX替代。默认不请求，债券分类显式展开才读；流式有界/缓存/退避/取消/线程解析与移动端图表均已验收。

全量978项、构建与真实浏览器通过并已重载。它补充官方日度宏观参考，未补齐SEC/PIT/DCF，也不把短售成交量、利率报价与原始申报混为一谈。[实施与数据核验](TREASURY_CURVE_20261020.md)。
# 2026-10-20 后续采用：同源最新行情批量化

Yahoo最新报价增加Spark批量传输，复用既有Http和缓存；Chart作为同源接口回退及完整历史来源。没有新增交易所许可或实时承诺，Spark close样本属于稀疏采样。实际代码受控对照中位约1.51→0.49秒、可用24/36→36/36；真实来源首次超时及复查成功均留存。后端1046项、UI构建和桌面/手机验收通过并托管重载。原候选比较及SEC/PIT/DCF未完成状态仍成立。[实施与证据](YAHOO_QUOTE_BATCHING_20261020.md)。

