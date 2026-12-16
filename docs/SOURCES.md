# 复用与选型记录

先读取本机 `~/Github/starred-repos-archive/stars/repositories.json`，没有重复克隆金融终端。

- Vibe-Trading 0.1.13 / MIT：现有隔离部署、公用 REST/CLI、回测产物。
- Dexter 1.0.4：复用现有 `src/vibe-runner.ts` 的研究工具白名单和有界子进程设计。
- FinanceDatabase：候选标的元数据；现阶段只有固定板块 ETF 映射，不宣称部署了整个数据库。
- global-stock-data：SEC/FINRA 等接口选型参考；未直接复制代码。
- OpenBB：可扩展数据层候选；当前任务不需要再部署完整平台。
- FinceptTerminal/OpenStock/gloomberb：交互设计参考；不复制许可证不明确或 AGPL 项目代码。
- TradingAgents：与 Vibe 已有研究编排重叠，不重复部署。
- TradingView-API：非官方接口；不作为默认数据管道。图表使用正式 Lightweight Charts 包。

官方资料：

- [TradingView v5 series](https://tradingview.github.io/lightweight-charts/docs/series-types)
- [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/)
- [DeepSeek Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)
- [ProsusAI FinBERT 模型卡](https://huggingface.co/ProsusAI/finbert)
- [Tradier Market Data](https://docs.tradier.com/docs/market-data)
- [Codex MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

数据探针：

- 新闻：初始 Yahoo/RSS 样本混有泛财经和重复转载，已修复。新版 Yahoo + Google News RSS 按公司名/代码过滤并按标题去重，NVDA 样本保留 30 条，排除 55 条无关标题；旧版情绪与新版隔离。单次样本不证明任意 ticker 恒有 ≥5 条。
- Eastmoney：对 `105.NVDA`、`105.AAPL`、`105.MSFT` 收到 JSON，但 f62 分别是 2/3/4，未验证单位、逐笔记录或方向；不能据“接口返回数字”认定覆盖美股真实资金流。结果记录在 `eastmoney-probe.json`，未采用为资金流兜底。
- 缺 Polygon/Tradier/Finnhub/SEC 联系配置的路径仅验证离线解析和不可用状态，没有声称完成真实供应商验收。

MCP SDK 初次安装解析到 2.x，FastMCP 接口已变更；本项目锁定 `mcp>=1.26,<2`，已验证 1.30.0。其余版本以 `uv.lock` / `frontend/package-lock.json` 为准。


2026-09-28 更新：发现官方 TradingView MCP Beta，并检查本机 Desktop 3.3.0 的 Cboe One / Basic 每5秒行情提示。详见 [TradingView 接入可行性](TRADINGVIEW.md)。未授权、未更换默认源。

2026-10-02 authenticated TradingView probe: same-session cookie call to the TradingView scanner returned `streaming` for NASDAQ:NVDA/AAPL/MSFT/TSLA; anonymous returned `delayed_streaming_900`. Cookies were read only in memory, sent only to the TradingView endpoint, and excluded from evidence files. See `TRADINGVIEW.md` and `tradingview-authenticated-probe.json`. MCP integration itself remains a separate polling/streaming engineering task.
