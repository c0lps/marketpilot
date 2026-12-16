# MarketPilot 十大研究辅助优化（2026-12-13）

依据星标仓库与金融 skill，补齐 10 个只读研究辅助能力。不重复已否决的 Flash 压缩实验，不下单，不自动调用业务 LLM。

## 方向与来源

| # | 方向 | 依据 | 入口 |
|---|---|---|---|
| 1 | 自选股每日 Pulse | SilentFleetKK/ai-market-pulse | `GET /api/watchlist-pulse` |
| 2 | 研究数据质量门禁 | tradermonty `data-quality-checker` | `GET /api/research-quality` |
| 3 | 研究风险熔断建议 | riskguard + `drawdown-circuit-breaker` | `GET /api/risk-circuit` |
| 4 | 样本市场宽度 | `market-breadth-analyzer` | `GET /api/market-breadth` |
| 5 | 宏观 Regime 标签 | `macro-regime-detector` | `GET /api/macro-regime` |
| 6 | 信号 Postmortem | `signal-postmortem` | `GET /api/signals/{symbol}/postmortem` |
| 7 | Vol-target 仓位建议 | `volatility-target-sizer` | `GET /api/vol-target/{symbol}` |
| 8 | 统一源健康 | OpenBB 能力目录风格 + source_health | `GET /api/source-health` |
| 9 | MCP 工具扩展 | OpenBB MCP / QuantDinger 工具面 | `mcp_server.py` 新增只读工具 |
| 10 | Preflight 质量汇总 | TradingAgents 研究准备 | `quality_summary` 字段 |

## 实现要点

- 纯函数模块：`backend/marketpilot/analytics/{watchlist_pulse,data_quality,risk_circuit,market_breadth,macro_regime,signal_postmortem,vol_target_size}.py`
- 聚合：`source_health_api.py`、`research_aids.py`（FastAPI 路由）
- 前端：`ResearchAids.tsx`（折叠区，挂在使用指引旁）
- 语义：`advisory` / 样本非全市场 / 缺数不补 0 / 不回传密钥

## 验证

```bash
.venv/bin/python -m pytest tests/test_watchlist_pulse.py tests/test_data_quality.py tests/test_risk_circuit.py tests/test_market_breadth.py tests/test_macro_regime.py tests/test_signal_postmortem.py tests/test_vol_target_size.py tests/test_source_health_api.py tests/test_research_preflight.py -q
.venv/bin/python -m pytest tests/test_ten_optimizations_20261213.py tests/test_research_aids_routes_20261213.py -q
npm --prefix frontend run build
.venv/bin/python -m pytest tests -q
```

后端路由挂在 `research_aids.router`（`app.include_router`），响应统一为 `envelope(data, source, delay, status=…)`。`vol-target` 载荷含 `recommendation` / `rules_triggered` / `data_quality` / `size_fraction`。前端 `ResearchAids.tsx` 与信封 `data` 对齐：Pulse 含 `flat`；宽度同时展示 `counts` 与 `advance_decline`；源健康展示 `cooling_count`/`configured`/`read_only`；Postmortem 单独展示 `evidence_gaps`。本批专项与路由冒烟通过；全量后端测试以当次运行日志为准。另修复 `tests/test_news_poll.py` 夹具时点相对化（原固定 2026-10-27 已超出 summary 7 日窗口，与本批功能无关）。

## 明确不做

- Flash wire/数组/短 ID 压缩重跑
- IB / nautilus 下单
- 生产自动分析预算与外发告警
- 将样本 breadth / regime 宣传为全市场或实盘风控

