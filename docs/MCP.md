# MCP / Codex / Claude Code / Cursor

先启动 MarketPilot 后端。工具进程只调用本地 API；不需要把密钥写进 MCP 配置。

## Codex

本机已执行（修改前备份了原配置）：

```bash
codex mcp add marketpilot -- <PROJECT_ROOT>/scripts/mcp.sh
```


```toml
[mcp_servers.marketpilot]
command = "<PROJECT_ROOT>/scripts/mcp.sh"
```

选择 HTTP 时，在独立终端执行 `./scripts/mcp.sh --http`，用下列配置**替换**同名 stdio 条目：

```toml
[mcp_servers.marketpilot]
url = "http://127.0.0.1:8788/mcp"
```

不要在同一条目同时配置 command 和 url。当前聊天的工具清单可能不会热加载；在支持 MCP 的新聊天/重载客户端后检查 `marketpilot`。本次已通过 MCP SDK 测试 initialize、tools/list 和 tools/call；2026-09-27 在当前 Codex 聊天中也发现并直接调用了 get_quote、get_news_sentiment、get_money_flow，获得带来源、日期和缺失说明的结果。

## Claude Code

```bash
claude mcp add --transport stdio marketpilot -- <PROJECT_ROOT>/scripts/mcp.sh
# 或（不要与上面重复）
claude mcp add --transport http marketpilot http://127.0.0.1:8788/mcp
```

## Cursor

项目 `.cursor/mcp.json` 或用户 MCP 配置：

```json
{"mcpServers":{"marketpilot":{"command":"<PROJECT_ROOT>/scripts/mcp.sh"}}}
```

HTTP 形式：`{"mcpServers":{"marketpilot":{"url":"http://127.0.0.1:8788/mcp"}}}`。

## 工具

`get_quote`、`get_price_history`、`get_news_sentiment`、`get_money_flow`、`get_unusual_activity`、`get_insider_trades`、`run_strategy_signals`、`run_backtest`、`get_backtest_status`、`compare_tickers`、`get_market_overview`。

所有工具返回 JSON 与 Markdown，并附 timestamp/source/delay。`run_backtest` 只运行研究仿真，但会写本地产物并消耗模型额度，因此 MCP 注解是 `readOnlyHint=false`、`destructiveHint=false`；不把它虚标为完全无副作用。其他工具不提交交易。

例：“使用 MarketPilot 查询 NVDA 最近交易日的价格变化，有哪些新闻证据，大单数据是否可用？分别注明日期、来源、延迟、事实与推断。”

## 协议验证

```bash
.venv/bin/python scripts/verify_mcp.py
.venv/bin/python scripts/verify_mcp_http.py
```

预期：11 个工具，`call_error/is_error=false`。HTTP 测试前必须运行 HTTP MCP 服务。

参考：[OpenAI MCP 文档](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)、[OpenAI Docs MCP 客户端示例](https://developers.openai.com/learn/docs-mcp)。
