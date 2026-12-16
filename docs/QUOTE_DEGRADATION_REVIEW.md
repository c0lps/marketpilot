# 2026-10-05 报价与聚合接口复检

依据用户提供的 `~/Github/DS/marketpilot-优化方向.md` 三轮复检记录，重新核对现有代码后实施。原报告保留不改；本记录区分历史报告、当前实测与故障注入。

## 复核结论

- 薄热力图、请求共享、研究任务互斥、favicon、表单标识、错误重试与缓存归档已有实现，本次保留。
- TradingView→备用源、聚合等待预算和 WS 首次推送断开处理确实仍缺失，本次补齐。
- `source_time_available=false` /「源时间未提供」是 TradingView scanner 不提供已验证成交时点的设计，不能据此断言 cookie 失效。匿名报价也可能成功；只有不可用、异常或超时才尝试备用源。
- 资金流「流入红、流出绿」是已有参考图要求，本次保持。
- 收益率后端 `change = value - previous_close`，单位为百分点，前端乘 100 转为 bp；当前两处展示口径一致，不做重复转换。

## 落实的改动

1. **报价故障降级**：TradingView 单次等待 2.5 秒（包括适配器信号量排队），失败后给 market adapter 2.5 秒预算。其既有逻辑为配置 Finnhub 时先尝试 Finnhub，再 Yahoo；没有新增权限、付费源或密钥。返回的 `source/timestamp/retrieved_at/delay/session` 保留实际提供方语义；新增 `fallback` 与页面来源提示。Yahoo 盘前盘后报价不会误用 TradingView 常规时段修正。
2. **整体等待与部分返回**：单股包括缓存锁等待的异步响应预算 6 秒；overview 所有股票并发，各分支预算 6 秒，慢项取消后读取旧缓存并标 stale，无缓存则 price=null/unavailable，保留标的及列表顺序；overview 有缺项时外层 partial。SQLite 回读、市场日历处理及系统调度不属于硬实时 SLA。
3. **其他聚合保护**：dashboard quote 每项 4 秒，Nasdaq 快照 6 秒；这些分支覆盖全球市场、情绪、期货、货币与市场总览。板块权重等待 3 秒，其后股票并发最多约 6 秒，端点网络等待约 9 秒而非 11 项逐批串行。没有权重时返回 unavailable，不伪造等面积权重。
4. **遵守限流**：Yahoo 报价失败不再启动 yfinance 历史下载来绕过 HTTP cooldown；历史接口保留原有 recovery。HTTP 与 TradingView 等待信号量后再次检查 cooldown，避免已经排队的请求继续轰击刚返回 429 的源。
5. **WS 断开处理**：首次报价推送捕获 Starlette disconnect、websockets ConnectionClosed、socket/已关闭状态错误及发送超时，退订后不再发 pong；保留真实进程取消传播。
6. **前端收尾**：StockWorkspace、OptionsDesk 与 StockChart 加 memo；稳定添加/移除自选及跳转/回测回调。行情变化仍按需更新自选与个股，图表数据未变时避免跟随报价重渲染。期权页标的报价来源改为响应实际来源；总览错误和部分缺项有中文提示。未做渲染次数或 FPS 定量性能结论。

## 验证

- 修改前：87 passed；修改后：**103 passed**，默认环境，完整 `tests/`。
- 新增 16 个故障路径测试用例：主源不可用/异常/超时、成功时不降级、双源失败保留缓存时点或明确无数据、锁等待期限、15 项部分返回和取消、权重超时、全球市场慢源、请求取消不启动备用源、两类适配器 429 排队冷却、三类 WS 断开。
- 前端 TypeScript + Vite production build 成功；现有约 1.31 MB 单包的 chunk-size 警告仍在。
- 服务使用已有本地 launcher 重启，继续监听 127.0.0.1:8787。
- 2026-10-05 17:09（Asia/Shanghai）本地并发只读探测：overview **1.617s / 200 / 15 项 ok**；sector-heatmap **1.618s / 200 / 11 项 ok**；SPY quote **0.408s / 200**；global-markets **1.031s / 200**；market-dashboard **1.423s / 200**。原始精简记录见 [QUOTE_DEGRADATION_PROBE.json](QUOTE_DEGRADATION_PROBE.json)。情绪接口 200/partial（VIX 比值暂不可用），没有伪造值。
- 此次上游已恢复，实时探测没有触发跨源切换；备用源成功与双源失败以离线故障注入验证，不声称付费源权限已验收，也不把历史 40s 与当前 1.6s 的差异全部归因于代码。
- 真实 WS 连续 3 次订阅后立即关闭，等待 6 秒后的新增日志无 traceback/ASGI error。探测需 `proxy=None`，避免本机环境代理影响 loopback。见 [WS_DISCONNECT_PROBE.json](WS_DISCONNECT_PROBE.json)。
- 真实浏览器检查个股图表、指数行情、期权页动态来源；恢复原有指标折叠状态。未触发研究、回测、LLM 或订单任务。

## 保留限制与后续意见

自动 fallback 提升可用性，不保证两个源同时故障时有新报价，也不把延迟源提升成实时源。多源之间价格可能不同，必须继续以各项源时间与 delay 为准。金额预算、付费期权 volume/OI、全局 CSS/字号与类型治理、拆包和按 ticker 订阅不纳入此次故障修复；后续优先考虑独立页面懒加载，再按 UI 实测处理字号，避免盲目大规模 CSS 重写。

## 变更与恢复边界

本次未推送 GitHub。项目当前源文件整体为 Git untracked，无法借 git diff 分离既有工作；修改前对应文件备份于 `data/review-20261005-backup/`（保留在本机，不入库）。备份平铺文件名均唯一，恢复时按原目录逐个还原，再构建前端与重启服务。测试新增文件为 `tests/test_quote_degradation.py`；原有测试替身只适配新增 history 参数。不要用全库 reset 覆盖用户既有工作。
