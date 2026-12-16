<p align="center"><strong>English</strong> · <a href="README.md">简体中文</a></p>

<p align="center">
  <img src="docs/assets/reborn-en.png" width="100%" alt="Reborn: Trading US Stocks from East India | MarketPilot · Kolkata 19:00, New York 09:30" />
</p>

<h1 align="center">Reborn: Trading US Stocks from East India</h1>

<p align="center">
  <strong>In my first life, every “breaking story” I chased was dated last Thursday.</strong><br>
  MarketPilot brings price charts, original sources and AI analysis to one screen.
</p>

<p align="center">
  <a href="#start"><strong>Skip the story. Run the app.</strong></a> ·
  <a href="#ai">Enable DeepSeek</a> ·
  <a href="#agent">Connect MCP</a> ·
  <a href="docs/HANDBOOK.md">Handbook (中文)</a>
</p>

## Prologue · This time, I check the date

I got a second shot at life. Kolkata, one July evening. It was 6:59 p.m. local time, one minute before the opening bell in New York.

Monsoon rain rattled the tin awning. I’d just opened a box of Kolkata biryani. My spoon was inches from the potato when my phone buzzed.

> **US Stocks Group Chat (muted)**　99+ unread  
> Wang: BREAKING. Huge news for Tesla.  
> Wang: image.jpg  
> Wang: One minute till the bell. You can still get in!

Last time, I asked for the ticker. This time, I typed four words.

**“Send me the link.”**

The chat went quiet. New York opened.

I hadn’t brought ten years of future stock prices back with me. I did remember juggling a dozen tabs every night. By the time I found the original story, I’d forgotten the price. By the time I checked the price, I’d lost the story.

So I built **MarketPilot**, a local research desk for US stocks.

## Chapter 1 · Up 1.70% and still losing?

In this **simulated session**, TSLA gained **1.70%**. SPY gained **2.40%** over the same period. Tesla trailed the benchmark by **0.70 percentage points**. Over five trading days, the gap widened to **1.16 points**.

![MarketPilot with synthetic data: watchlist on the left, price and events in the middle, TSLA and SPY charts on the right](docs/assets/workspace.png)

The gray line is SPY. The colored line is TSLA. Switch the benchmark to QQQ. Does the story change?

## Chapter 2 · Four powers unlocked. Still broke.

| Power | What it does |
| :--- | :--- |
| **See through the rally** | Switch between SPY, QQQ, DIA and IWM. Check sector performance and the share of stocks advancing in the sample. |
| **Spot recycled news** | Open the original article. Compare publication time with collection time. Keep scheduled events separate from confirmed news. |
| **Rewind the tape** | When a feed falls back to cached data, inspect the original timestamps. Stale intraday and daily series stay visible but drop out of the current rule score. |
| **Summon a skeptic** | Ask DeepSeek Pro for a conditional outlook for the next session and the next 3–5 trading days. Inspect the counterarguments, missing evidence and what would invalidate the view. |

**One power stays locked: placing trades.** MarketPilot is for research only. If the model returns no valid conclusion, the interface labels the local rules separately.

<a id="start"></a>
## Chapter 3 · Respawn at localhost

You’ll need **Python 3.12, uv, Node.js and npm**. These commands target macOS. Basic charting doesn’t require a DeepSeek key. Market data coverage and delays depend on the provider.

```bash
git clone https://github.com/c0lps/reborn-trading-us-stocks-from-east-india.git
cd reborn-trading-us-stocks-from-east-india
uv sync --frozen --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
./scripts/start.sh
```

Open the **[TSLA dashboard](http://127.0.0.1:8787/?symbol=TSLA)**. Switch benchmarks, then pick a headline and check its timestamp. Press `Alt + 1` to return to the dashboard or `?` for shortcuts.

The interface is in Chinese. Look for **个股判断** (stock overview), **行情图** (charts) and **市场** (markets).

<a id="ai"></a>
<details>
<summary><strong>Side quest: Enable DeepSeek Pro without sacrificing the daily budget</strong></summary>

1. On first setup, run `cp -n .env.example .env && chmod 600 .env`. Set `DEEPSEEK_API_KEY` in your local `.env`, check that `DEEPSEEK_MODEL=deepseek-v4-pro`, then restart the service. Keep credentials out of commits, screenshots and issues.
2. Open **本机模型费用控制** (local model budget) and set a daily limit in CNY. All model tasks share it, so check the automatic news analysis setting first. A limit of `0` pauses paid requests.
3. Open **证据** (evidence) to inspect the snapshot. Click **生成研判** (generate outlook) to send eligible evidence to DeepSeek. API usage is billable. If a charge needs review, check the provider’s bill before retrying. A local reservation is not a confirmed charge.

</details>

<details>
<summary><strong>Side quest: Add backtests, filings and more data sources</strong></summary>

These reference guides are in Chinese:

- [Strategies and backtests](docs/STRATEGIES.md) · Match the ticker, interval, parameters and review status. Past performance does not predict future returns.
- [Data sources and permissions](docs/SOURCES.md) · Trades, options and filings have different reporting windows. Candle volume is not a trade tape.
- [Deployment](DEPLOYMENT.md) · Optional integrations such as FinBERT and Vibe need additional dependencies or separate setup.

</details>

<a id="agent"></a>
## Chapter 4 · Give the agent a job. Eat dinner.

Try a trend research preflight. It lists the evidence you need and known gaps **without calling a model or requesting external data**.

```bash
curl -fsS 'http://127.0.0.1:8787/api/research-preflight/TSLA?research_profile=trend' \
  | python3 -m json.tool --no-ensure-ascii
```

Leave the backend running. In a second terminal, open the project directory and connect the [MCP server](docs/MCP.md) to Codex:

```bash
codex mcp add marketpilot -- "$PWD/scripts/mcp.sh"
```

Then ask:

> Compare TSLA and QQQ over the last five trading days. Align the dates before calculating the difference in returns. Cite each source and timestamp. Flag missing days instead of filling them in. Give me one condition that would overturn your conclusion.

[Local API](http://127.0.0.1:8787/docs) · [Rule engine](frontend/src/lib/stockJudgment.ts) · [Evidence validation](backend/marketpilot/page_outlook.py) · [Test notes](docs/ACCEPTANCE.md)

---

## Epilogue · Wang finally sent the link

Published: last Thursday.

This time, the biryani was still hot. So was the potato.

**If there’s a Wang in your group chat, star this repo and send him the link.**  
If he spots a bug, [ask him for the ticker, timestamp and benchmark](https://github.com/c0lps/reborn-trading-us-stocks-from-east-india/issues).
