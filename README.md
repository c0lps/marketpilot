<p align="center">
  <img src="docs/assets/flight-deck.svg" width="100%" alt="MarketPilot — 本地优先的美股研究工作台" />
</p>

<h1 align="center">一根阳线，休想骗我。</h1>

<p align="center">
  <strong>MarketPilot</strong> 把个股走势、市场基准、新闻原文和 AI 研判放到同一块屏幕上。<br>
  A local-first research terminal for US equities. Compare the move, inspect the evidence, challenge the AI.
</p>

<p align="center">
  <a href="#quickstart"><strong>快速启动</strong></a> · 
  <a href="#agent"><strong>接入 MCP</strong></a> · 
  <a href="docs/SOURCES.md">数据来源</a> · 
  <a href="docs/HANDBOOK.md">技术手册</a>
</p>

## TSLA +1.70%，算强吗？

看一组模拟行情。同一时段，SPY 涨了 **2.40%**。TSLA 跑输了 **0.70 个百分点**。把窗口拉到近五个交易日，它落后了 **1.16 个百分点**。

先别急着找一条利好解释涨幅。**把基准换成 QQQ，结论会变吗？**

![MarketPilot 个股判断页：左侧自选，中间报价与事件，右侧叠加 TSLA 和 SPY 的分时及日线走势](docs/assets/workspace.png)

*项目实机界面 · 模拟行情与事件。灰线是 SPY，彩线是 TSLA。图中「本地规则」不是模型预测。*

## 三个问题，拆穿一个漂亮的故事

| 先问 | 在 MarketPilot 里怎么查 |
| :--- | :--- |
| **是它强，还是整个市场都在涨？** | 在 SPY、QQQ、DIA、IWM 之间切换基准。对照分时与日线，再看板块和样本中有多少股票上涨。 |
| **是新消息，还是旧闻又上了热搜？** | 从事件回到原文，核对来源和发布时间。把日历上的预定事项、已经发生的事实和标题情绪分开看。 |
| **什么情况会证明我错了？** | 按需调用 DeepSeek Pro，先看下一交易日和未来 3–5 个交易日的条件判断。展开依据，检查反证、失效条件和证据缺口。 |

**数据断了，时间戳还在。** 退回缓存时，页面保留源时间和原获取时间。过期分时、日线仍可回看，但不参与当前规则评分。模型没有返回有效结果时，页面会明确标出本地规则。

<a id="quickstart"></a>
## 快速启动

准备好 **Python 3.12、uv、Node.js 和 npm**。以下命令在 macOS 终端执行。基础看盘不要求 DeepSeek 密钥，具体行情覆盖和延迟取决于数据源。

```bash
git clone https://github.com/c0lps/marketpilot.git
cd marketpilot
uv sync --frozen --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
./scripts/start.sh
```

打开 **[TSLA 判断页](http://127.0.0.1:8787/?symbol=TSLA)**，把基准从 SPY 切到 QQQ，看看同一只股票的相对强弱有没有反转。按 `Alt + 1` 回到判断页，按 `?` 查看快捷键。

<details>
<summary><strong>启用 DeepSeek Pro，先看它会收到什么</strong></summary>

1. 首次配置时执行 `cp -n .env.example .env && chmod 600 .env`。在本机 `.env` 填入 `DEEPSEEK_API_KEY`，确认 `DEEPSEEK_MODEL=deepseek-v4-pro`，重启服务。
2. 展开「本机模型费用控制」，设置人民币日额。额度由全站共用，开启前检查新闻自动快析。日额为 `0` 时暂停收费请求。
3. 展开「证据」检查当前快照，再点「生成研判」。有效证据会发送到 DeepSeek，按 API 用量计费。本机预留金额不是供应商账单。

页面研判按次触发。若费用待核对，先核对用量，不要反复点击。不要把密钥写进仓库、截图或 Issue。

</details>

<details>
<summary><strong>需要回测、披露数据或更多行情源？</strong></summary>

- [策略与回测](docs/STRATEGIES.md) · 核对标的、周期、参数和审核状态。历史成绩不代表未来表现。
- [数据源与权限](docs/SOURCES.md) · 逐笔成交、期权和披露数据各有口径，K 线成交量不等于逐笔成交。
- [部署说明](DEPLOYMENT.md) · 可选的 FinBERT、Vibe 和其他服务需要额外依赖或独立配置，基础启动不会替你安装全部上游服务。

</details>

<a id="agent"></a>
## 给 AI 助手装一块仪表盘

先试一条**不调用模型、不请求外部数据**的研究预检。它会列出研究 TSLA 量价趋势需要哪些证据，以及还缺什么。

```bash
curl -fsS 'http://127.0.0.1:8787/api/research-preflight/TSLA?research_profile=trend' \
  | python3 -m json.tool --no-ensure-ascii
```

保持后端运行，在另一个终端进入项目根目录，用 Codex 连接 [MCP 服务](docs/MCP.md)：

```bash
codex mcp add marketpilot -- "$PWD/scripts/mcp.sh"
```

然后问它：

> 对比 TSLA 和 QQQ 最近五个交易日的表现。先把交易日对齐，再算涨跌幅差。标出每个数据源的时间；缺了哪天就告诉我，不要补数。

[本机 API 文档](http://127.0.0.1:8787/docs) · [判断规则源码](frontend/src/lib/stockJudgment.ts) · [研判证据校验](backend/marketpilot/page_outlook.py) · [验收记录](docs/ACCEPTANCE.md)

---

**MarketPilot 只做研究，不连接实盘下单。** 如果它帮你识破了一次「涨了就是强」的错觉，给项目一颗 **Star**。如果你发现一个反例，欢迎[带着标的、时间和基准来提 Issue](https://github.com/c0lps/marketpilot/issues)。
