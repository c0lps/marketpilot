<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

<p align="center">
  <img src="docs/assets/reborn.png" width="100%" alt="重生之我在东印度炒美股｜MarketPilot · 加尔各答 19:00，纽约 09:30" />
</p>

<h1 align="center">重生之我在东印度炒美股</h1>

<p align="center">
  <strong>上辈子，我追过的每一条「突发」，点开原文都叫「上周四」。</strong><br>
  MarketPilot · 本地美股研究工作台 · 行情对照 / 新闻溯源 / AI 研判
</p>

<p align="center">
  <a href="#start"><strong>跳过剧情，直接开服</strong></a> ·
  <a href="#ai">召唤 DeepSeek</a> ·
  <a href="#agent">接入 MCP</a> ·
  <a href="docs/HANDBOOK.md">技术手册</a>
</p>

## 序章｜这次，我先看日期

我重生了。七月的加尔各答，当地时间傍晚六点五十九分，离纽约开盘还有一分钟。

季风雨敲着铁皮雨棚。我刚掀开一盒加尔各答香饭，勺子还没碰到那颗土豆，手机又震了。

> **美股交流群（免打扰）**　99+  
> 老王：突发！特斯拉重大利好！  
> 老王：图片.jpg  
> 老王：还有一分钟，来得及！

上一世，我问的是「代码多少」。这一世，我回了四个字。

**「原文发我。」**

群里安静了。纽约开盘了。

我没记住未来十年的股价，倒是记得上辈子每晚开十几个标签页，查完新闻忘了股价，查完股价忘了新闻。

这一世，我把它们塞进了同一块屏幕。

## 第一章｜涨了 1.70%，老王却说我输了

看这组**模拟行情**。TSLA 涨了 **1.70%**，同一时段 SPY 涨了 **2.40%**。

老王这次没说错。个股跑输大盘 **0.70 个百分点**。把窗口拉到近五个交易日，落后 **1.16 个百分点**。

![MarketPilot 实机界面，使用模拟行情：左侧切换自选股，中间显示报价和事件，右侧对照 TSLA 与 SPY 的分时、日线和相对涨幅](docs/assets/workspace.png)

*灰线是 SPY，彩线是 TSLA。切到 QQQ，再问一遍：到底是这只股票强，还是整个板块都在涨？*

## 第二章｜系统觉醒，没送我一分钱

它只给了我四个技能。

| 技能 | 今晚怎么用 |
| :--- | :--- |
| **破除幻觉** | 切换 SPY、QQQ、DIA、IWM，对照个股和基准，再看板块强弱与样本上涨家数。 |
| **旧闻鉴定** | 点回新闻原文，核对发布时间和采集时间。日历上写着「即将公布」的事，别急着当成已经发生。 |
| **时间回溯** | 断源后仍能回看旧图。过期分时和日线标明原获取时间，退出当前规则评分。 |
| **召唤反方** | 请 DeepSeek Pro 给出下一交易日和未来 3–5 个交易日的条件判断，再展开看反证、失效条件和缺了哪些证据。 |

**唯一被封印的技能：下单。** MarketPilot 只做研究，不接实盘交易。模型没给出有效结论时，页面会明确标出「本地规则」。

<a id="start"></a>
## 第三章｜重生点设在 localhost

准备好 **Python 3.12、uv、Node.js、npm**。以下命令适用于 macOS 终端。基础看盘无需 DeepSeek 密钥，行情覆盖与延迟取决于数据源。

```bash
git clone https://github.com/c0lps/reborn-trading-us-stocks-from-east-india.git
cd reborn-trading-us-stocks-from-east-india
uv sync --frozen --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
./scripts/start.sh
```

打开 **[TSLA 判断页](http://127.0.0.1:8787/?symbol=TSLA)**。先切一次基准，再找一条新闻对时间。按 `Alt + 1` 回到判断页，按 `?` 看快捷键。

<a id="ai"></a>
<details>
<summary><strong>支线一｜召唤 DeepSeek Pro，别把日预算也献祭了</strong></summary>

1. 首次配置运行 `cp -n .env.example .env && chmod 600 .env`。在本机 `.env` 填入 `DEEPSEEK_API_KEY`，确认 `DEEPSEEK_MODEL=deepseek-v4-pro`，重启服务。不要把密钥放进仓库、截图或 Issue。
2. 在「本机模型费用控制」设置人民币日额。全站共用额度，先检查新闻自动快析开关。日额为 `0` 时暂停收费请求。
3. 展开「证据」，检查当前快照，再点「生成研判」。有效证据会发送至 DeepSeek，按 API 用量计费。费用待核对时先查账单，本机预留金额不等于实际扣费。

</details>

<details>
<summary><strong>支线二｜解锁回测、财报和更多行情源</strong></summary>

- [策略与回测](docs/STRATEGIES.md) · 先核对标的、周期、参数和审核状态。历史成绩不代表未来表现。
- [数据源与权限](docs/SOURCES.md) · 逐笔、期权与披露数据各有口径，K 线成交量不等于逐笔成交。
- [部署说明](DEPLOYMENT.md) · FinBERT、Vibe 等可选功能需要额外依赖或独立配置。

</details>

<a id="agent"></a>
## 第四章｜给 AI 派活，自己去吃外卖

先跑一次趋势研究预检。它会列出研究所需的证据和已知缺口，**不调用模型，也不请求外部数据**。

```bash
curl -fsS 'http://127.0.0.1:8787/api/research-preflight/TSLA?research_profile=trend' \
  | python3 -m json.tool --no-ensure-ascii
```

保持后端运行，在另一个终端进入项目根目录，用 Codex 连接 [MCP 服务](docs/MCP.md)：

```bash
codex mcp add marketpilot -- "$PWD/scripts/mcp.sh"
```

把这句话发给助手：

> 对比 TSLA 和 QQQ 最近五个交易日的表现。先对齐交易日，再算涨跌幅差。每条数据标明来源和时间。缺了哪一天就告诉我，不要补数。最后给我一个能推翻当前判断的条件。

[本机 API](http://127.0.0.1:8787/docs) · [判断规则源码](frontend/src/lib/stockJudgment.ts) · [模型证据校验](backend/marketpilot/page_outlook.py) · [验收记录](docs/ACCEPTANCE.md)

---

## 尾声｜老王终于发来了原文

发布时间：上周四。

这一次，香饭还是热的。那颗土豆也是。

**如果你也有一个老王，点颗 Star，再把这个仓库发给他。**  
要是老王找到了 bug，欢迎他[带着标的、时间和基准来提 Issue](https://github.com/c0lps/reborn-trading-us-stocks-from-east-india/issues)。
