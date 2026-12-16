# TradingView 本机接入可行性（2026-09-28）

## 已验证

- `/Applications/TradingView.app`，Desktop 3.3.0，bundle ID `com.tradingview.tradingviewapp.desktop`。
- 通过客户端可见界面检查 AAPL；状态弹窗显示“休市 · 每5秒更新一次 · 来自Cboe One的NASDAQ”。弹窗说明 Basic 方案每5秒更新，Cboe One 即时数据可能与 NASDAQ 官方数据不同。
- 未读取 cookie、token、钥匙串或客户端私有数据库。
- 官方 MCP 文档现已提供 Beta：https://www.tradingview.com/mcp/docs 。要求 Essential 及以上正式套餐，试用不包含；OAuth 2.1 授权。
- 对 `https://mcp.tradingview.com/mcp` 的无凭据 GET 探针返回 HTTP 401 和 OAuth protected-resource challenge；仅证明端点可达且要求授权，不证明账号有权限或报价延迟。

## 可选入口

1. 官方 MCP：get_ohlcv（单次最多5000根）、get_symbol_data_batch（最多50标的）、技术指标、新闻等。文档给出约100次/分钟/用户限制。适合做只读适配器候选，但文档未建立逐笔推流或延迟 SLA；须用获授权账号实测时间戳、数据源和交易所权限后才能替换默认行情。
2. CSV 图表导出：官方支持导出已经加载的图表/指标，适合历史导入、对照验证，不是实时链路。
3. 客户端屏幕读取：可辅助查看少数标的，依赖窗口/界面状态，未作为常驻数据源部署。

客户端显示权限、MCP 访问权限、市场数据交易所权限是不同层次。不能因为装了桌面端或界面显示 NASDAQ，就声称获得完整 NASDAQ/SIP 逐笔数据。当前界面提示的 Basic 档不满足文档所述 MCP 套餐门槛；账号付费资格尚未通过 OAuth 验证。

此次仅做可行性检查，未注册 TradingView MCP、未进行 OAuth 授权、未更换 MarketPilot 默认数据源。优先路径为官方 MCP 只读验证，避免复制登录态或依赖逆向 WebSocket。官方 MCP 的 Streamable HTTP 是工具传输协议，不等于行情连续推送。

## 官方来源

- https://www.tradingview.com/mcp/docs
- https://www.tradingview.com/support/solutions/43000473924-is-us-stock-market-data-free-by-default/
- https://www.tradingview.com/support/solutions/43000537255-how-to-export-chart-data/

旧 Widgets FAQ 的“没有数据 API”说法属于 widget/旧接口上下文，不能用来否定新官方 MCP；Widget 图表嵌入也不能自动继承用户付费实时行情权限。


## 2026-10-02：第三方 atilaahmettaner/tradingview-mcp 检查

- 检查 commit `a1e54b07e5c21b375363607920f297c5adfbeed4`，pyproject 版本 0.9.0、MIT。自托管免费，不需要 Essential；项目声明非 TradingView 官方产品。托管服务另收费。
- `stock_screener_service.fetch_stock_prices` 使用 tradingview-screener，按次获取 scanner 快照；该函数返回价格但未返回 update_mode 或成交源时间。
- 无登录、无 cookie 的小样本探针直接请求相同 scanner 服务，对 NASDAQ:NVDA、NASDAQ:AAPL、NASDAQ:MSFT 均返回 `delayed_streaming_900`，即15分钟延迟。HTTP 200只证明可取数，不证明实时。详见 `tradingview-community-mcp-probe.json`。本次没有安装/运行整个第三方 MCP。
- Yahoo 工具调用 Yahoo chart API，输出 timestamp 使用当前生成时间，不能把它当交易所成交时间。
- 部分 TA/screener 路径默认60秒缓存、错误回退缓存最长6小时；不是所有工具均走此缓存，尤其 stock_prices 直接查 scanner。
- 依赖库文档说明实时模式涉及登录会话及相应数据权限；这不能保证任意免费账号取得全部交易所实时数据。本次未读取、传递任何登录凭据。
- 结论：可以作为免费行情/筛选/技术分析 MCP 候选；默认无登录美股样本是15分钟延迟，不能直接宣传为 MarketPilot 的实时行情升级。现有数据源和 MCP 注册保持不变。

来源：
- https://github.com/atilaahmettaner/tradingview-mcp
- https://github.com/atilaahmettaner/tradingview-mcp/blob/a1e54b07e5c21b375363607920f297c5adfbeed4/src/tradingview_mcp/core/services/stock_screener_service.py
- https://github.com/atilaahmettaner/tradingview-mcp/blob/a1e54b07e5c21b375363607920f297c5adfbeed4/src/tradingview_mcp/core/services/yahoo_finance_service.py
- https://github.com/shner-elmo/TradingView-Screener#real-time-data-access

## 2026-10-02：现有桌面登录会话验证

用户要求验证已登录账号，不安装第三方 MCP。只读查询桌面应用自己的 SQLite cookie store，读取与 TradingView 同源的 `sessionid` / `sessionid_sign` 至进程内存；cookie 值仅随 HTTPS 请求发给 `scanner.tradingview.com`，不进入终端输出或验证 JSON。查询字段只包含 `name`、`close`、`exchange`、`update_mode`。查询后清空变量。未访问其他站点、未注册 MCP、未改客户端设置。

同一 scanner API、同一批 NASDAQ 标的对照结果：

| 标的 | 匿名会话 | 当前桌面会话 |
|---|---|---|
| NVDA | `delayed_streaming_900` | `streaming` |
| AAPL | `delayed_streaming_900` | `streaming` |
| MSFT | `delayed_streaming_900` | `streaming` |
| TSLA | `delayed_streaming_900` | `streaming` |

脱敏结果见 `tradingview-authenticated-probe.json`。这证明当前 TradingView 登录会话对这些 NASDAQ 股票获得 `streaming` 更新模式，且客户端界面本身也显示 Cboe One 实时数据。它不意味着获得完整 SIP/NASDAQ 官方全量逐笔，也不意味着 MCP 会自动传递桌面登录态。

第三方 MCP 的 `fetch_stock_prices` 是按工具请求调用 screener scanner 的快照接口，没有建立 WebSocket/SSE 长连接。因此，将其接入 MarketPilot 时必须由本地服务轮询，并分别记录 poll 时间和源 `update_mode`；不会自动成为推流链路。桌面客户端的 Basic “每5秒更新”描述客户端刷新，不代表该 MCP/接口 SLA。当前未更换 MarketPilot 数据源。

此前提到“免费会话必然15分钟延迟”的概括应更正：TradingView 登录会话可让 scanner 报告 `streaming`。该结果是本次直接测量；实际市场数据仍受标的、时段、交易所权限、客户端套餐、上游负载和该接口调用频率影响。

同一授权 session 的季度字段探针另见 `tradingview-quarterly-probe.json`：请求 `close|3M` 与 `change|3M` 时三只股票都返回 null，当前 screener 字段请求没有验证出季度统计值。本次验证结论针对更新模式，不代表 quarterly bars/returns 已打通。


## 2026-10-04：资金流向能力核验

本机指标搜索确认 Money flow index、Chaikin money flow、Volume delta、Cumulative volume delta 可被搜索。没有将它们加入图表或改变布局。匿名scanner对NASDAQ:NVDA的MoneyFlow返回82.37282068501385，ChaikinMoneyFlow返回-0.21652820304158793，update_mode为delayed_streaming_900；这是指标值而非美元流入/流出金额，未返回交易所源时间。候选字段buy_volume/sell_volume和large_order_inflow/large_order_outflow均返回null。候选字段失败并不证明所有接口都没有资金数据；结论是当前路线未验证出四档逐笔资金。脱敏原始观测见tradingview-flow-probe.json。

官方Volume Delta/Footprint文档明确按低周期价格方向分类成交量，因此不能由聚合结果恢复单笔金额档位。Pine request.footprint需要Premium/Ultimate；不满足用户不购买Essential的成本意图，也没有解决四档逐笔数据问题。官方MCP get_symbol_data支持任意筛选字段，但没有在公开工具中验证到四档资金接口。第三方atilaahmettaner仓库的当前stock_screener_service仍是screen_stocks/fetch_stock_prices快照接口，未提供对应逐笔分档数据。没有使用Cookie或安装MCP，没有更换MarketPilot源。

依据：
- https://www.tradingview.com/support/solutions/43000502348-money-flow-mfi/
- https://www.tradingview.com/support/solutions/43000501974-chaikin-money-flow-cmf/
- https://www.tradingview.com/support/solutions/43000725057-volume-delta/
- https://www.tradingview.com/pine-script-docs/concepts/other-timeframes-and-data/#requestfootprint
- https://www.tradingview.com/mcp/docs
- https://github.com/atilaahmettaner/tradingview-mcp/blob/main/src/tradingview_mcp/core/services/stock_screener_service.py

## 2026-10-04：个股报价启用

用户指定资金Futu、报价TradingView；本机`.env`设置QUOTE_PROVIDER=tradingview、MONEY_FLOW_PROVIDER=futu。US股票/ETF的Service.quote采用认证scanner快照与独立quote-v4缓存，15秒轮询/缓存，断源不静默换Yahoo；资金严格Futu不回退Polygon。只读取桌面同源sessionid/sessionid_sign到内存，HTTPS发给scanner.tradingview.com；不复制Cookie库、不输出或持久化Cookie值、不跟随重定向，429退避60秒。匿名或会话失效时可能转15分钟模式，按源update_mode显示。

实测NVDA/AAPL/XLK认证快照均ok/streaming，常规与扩展价格可用。Scanner不提供已验证最后成交时点；premarket_time/postmarket_time为时段锚点，不当成报价时间。timestamp为null，显示快照获取时间及源时间未提供，不假装当前成交。盘中使用常规快照，避免将之前盘前报价当成当前价。

K线及全球指数/期货/汇率等既有dashboard报价暂未更换，来源标签保持各自来源。59项测试与构建通过。期权独立模式已检查：近价六合约为delayed_streaming_900，见OPTIONS_DATA_SELECTION.md。
