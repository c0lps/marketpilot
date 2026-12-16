# 2026-10-05 宏观备用源与遗留缺陷收尾

依据 `~/Github/DS/marketpilot-优化方向.md` 的第四轮复检，以及前几轮仍列出的体验/性能项，核对现有实现后修改。原始优化方向文档未改动。

## 本轮落实

| 缺陷 | 改进 | 验证与边界 |
|---|---|---|
| VIX/VIX3M 只有 Yahoo 单源 | Yahoo 失败时使用 Cboe 官方日收盘；比值按共同交易日期对齐，前次比值也使用共同日期 | 实际官方文件 HTTP 200；不把日收盘当盘中价格，不拼接盘中 VIX 与旧日 VIX3M |
| Yahoo 限流不可见 | `diagnostics` 区分 429/退避、代码缺失、权限不足、超时、连接失败、格式错误；携带观察到的退避秒数 | 旧缓存保留原 source/timestamp/retrieved_at，但附当前失败原因；不序列化原始异常 URL 或凭据 |
| HYG 等 ETF 宏观报价缺备用 | HYG/SPY/RSP 复用已接入 TradingView scanner | 使用常规报价，精确源时间未知就保留 null；不伪造日期或分钟走势 |
| 首页 JS 单包约 1.31 MB | 期权/研究/市场/工作流/提醒与资金流按需加载，增加加载占位和页面失败提示 | 首页入口 JS **445,123 B**，原 **1,308,140 B**，减少约 **66%**；构建无 >500 kB chunk 警告，没有修改警告阈值 |
| 回测资料库列表只显示 Sharpe | 列表同时显示年化、最大回撤、胜率、平均换手 | 取现有 run 绑定字段，复用详情页单位格式；缺失保持 —，没有重算/推广策略 |
| 辅助字号 8–10px、来源提示偏暗 | 164 个 CSS 字号声明提高到 11px；研究正文/任务描述/策略说明 12px；来源提示提升对比度 | 390px 窄屏无页面横向溢出，指标自动换行；保留既有响应式规则和数据图表配色 |
| 联合历史仍直接 fetch/setInterval | 改用已有 useApi 共享请求、超时、取消与不重叠轮询 | 使用现有请求回归脚本通过；没有新建另一套请求工具 |
| 宏观卡片依赖 any | 为卡片、输入证据、来源诊断与备用信息补局部 TypeScript 类型 | strict 编译通过；不声称全项目动态 API 类型已完全治理 |

## 数据正确性与成本

- 本机 `FINNHUB_API_KEY` 未配置，未按参考文档“Finnhub 已确认可用”的说法假定本项目具有权限。未新增 Key、开通账户或付费数据。
- Cboe 公开文件提供日级日期/OHLC，不提供精确成交时点。响应保留 `timestamp=null`、`as_of=交易日期`、`observation_basis=daily_close`、`delay=historical daily close; not intraday`，页面显示“备用来源 · 日期 日收盘”。
- 两个官方文件以共享缓存按小时获取，仅保留最近 12 个有效日的解析结果；同时请求 VIX/VIX3M 不重复下载。没有可比证据时仍返回 unavailable。
- Yahoo 主调用包括排队预算 1.5 秒，备用调用 2 秒，单项外层保留已有 4 秒预算；期限结构需要额外对齐时最多再等 2 秒。取消请求会取消异步工作、释放缓存锁。
- 尊重 429 `Retry-After` 的数字秒数（1–300 秒，无有效数字时 60 秒）。页面显示的是**该次诊断观察到的退避时间**，不是实时倒计时。
- 期货、汇率、国债收益率与其他海外指数没有在本轮加入未验证备用映射。不同连续合约、汇率方向或收益率口径不能随意互换；这些项目仍按原源、缓存和诊断降级。

官方来源：[Cboe 波动率历史数据](https://www.cboe.com/tradable-products/vix/vix-historical-data/)、[VIX3M 官方介绍](https://www.cboe.com/us/indices/dashboard/vix3m/)、[VIX CSV](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv)、[VIX3M CSV](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv)。本机实际下载验证了两份文件的 DATE/OPEN/HIGH/LOW/CLOSE 结构。

## 验证证据

- 修改前 **103 passed**；修改后完整离线测试 **126 passed**（23 个新增用例）。覆盖日期/口径/前次日期对齐、非法/未来/冲突数据、备用成功/失败/取消、缓存诊断、真实适配器 429/404/403、HYG 常规价和来源、比值备用来源传播。
- `npm --prefix frontend run build`：TypeScript + Vite 成功，最大单个 chunk 约 445 kB，无大包警告。
- `node scripts/check_macro_indicators.cjs`：渲染真实 TSX，验证备用日期、限流/代码缺失、缓存来源、非有限值不显示；`node scripts/check_client_requests.cjs`：请求共享、超时、取消与无重叠轮询通过。
- [真实接口探测](MACRO_FALLBACK_PROBE.json)：市场情绪/期货/货币/overview 均 200。市场情绪已 ok，期限结构 **0.850083287...**，来源为 Cboe **2026-10-02 日收盘**，两个输入分别为 15.31 与 18.01。当前实测 Yahoo 可取，发生的是输入日期不一致，不声称此次自然环境仍持续 429。
- [混合故障验证](MACRO_FAILURE_PROBE.json)：只注入 Yahoo 429（HYG 为 fixture），Cboe 仍走真实官方 HTTP；约 **0.41 秒**返回，VIX 与比值可用，带实际备用来源和 rate_limited 诊断。使用独立临时数据库，未给生产缓存写入合成数据。
- 真实浏览器验收：宏观卡片、策略/研究/期权/行业热力图/资金图表懒加载成功；回测列表真实 run 的五项指标可见；控制台 error 列表为空。390×844 窄屏研究页 `clientWidth=scrollWidth=390`，辅助文字/指标为 11px。查看页面未提交研究、回测或通知。
- [宏观页面截图](macro-fallback-live.jpg)、[回测库窄屏截图](run-library-mobile.jpg)。
- 本地服务已通过已有 launcher 重启，127.0.0.1:8787 健康正常；Vibe 8899 当前不可连接，仍可只读现有回测文件，没有代为启动上游。

## 对其余文档缺陷的处置

前几轮已修的薄热力图、报价降级、研究互斥、API 超时、缓存锁清理、归档、WS 断开、memo、favicon/表单、吞错和 bp 口径保持现有实现，完整回归通过。资金流颜色按参考图保留，不按首轮已撤销的误判反转。

付费期权成交量/OI、全量实时行情需要账号权限与预算；本轮不购买或把缺项补成 0。金额预算需覆盖 Dexter/Vibe 原生调用及定价/用量来源，现有局部 token 账不能拿来充当账号金额封顶，未设置武断额度。全局死 CSS 删除、全 API 类型化与按 ticker 外部订阅仍是结构性后续工作；本轮已降低初始加载体积、补局部类型并保持图表 memo，未将这些事项标成彻底完成。

## 文件与恢复

修改前文件以原目录结构备份至 `data/macro-review-20261005-backup/`。新增后端文件为 `adapters/cboe_daily.py` 与 `adapters/source_health.py`，测试为 `tests/test_macro_fallback.py`，UI 验证脚本为 `scripts/check_macro_indicators.cjs`。恢复时逐个复制对应备份文件，再构建前端并重启，避免覆盖上轮成果或用户其他工作。

项目仍整体为 Git untracked，本次没有 commit/push；不把附带资料、数据缓存或凭据上传。原始优化方向文件与用户原始数据保持不变。
