# 六类候选信号与证据约束

统一对象 `Signal` 含 action、confidence、entry_low/high、stop_loss、take_profit、size_pct、horizon、rationale、evidence、validation、backtest_run。`Strategy(name).compute_signal(ticker,data)` 为统一调用入口；共享计算由 `compute_signals` 完成。

| 策略 | 当前候选逻辑 | 主要失效场景 |
|---|---|---|
| trend | 日线 SMA20>SMA50 候选持有，否则退出；long-only | 横盘反复、跳空；模型信号与最终风险仓位不同 |
| mean_reversion | RSI14<30 入场候选，>55 退出，区间内 HOLD；EWM Wilder-style 平滑 | 单边下跌、RSI 初始化口径/持仓状态差异 |
| momentum | 20 日收益>5% 持有候选，否则退出 | 反转、拥挤交易、参数敏感 |
| event | 最近 5 个日历日披露 Form 4 非衍生品 P/S 净额超过 ±$100k | 披露滞后、预设交易计划、销售动机不等同看空；尚无 PEAD surprise 数据 |
| options_flow | volume/OI>3 且估计权利金>$100k；异常 call/put 活动金额偏向超过 2:1 | 卖出 call/put、对冲、开平仓未知；这是活动代理，不是已识别主动方向 |
| ml_factor | LightGBM，滞后收益/波动/量比/均线偏离；未来 5 日标签，最后 5 根不参与训练；60 树、7 叶、固定种子 | 样本小、概念漂移；在线概率不等于样本外准确率；需匹配滚动训练回测 |

候选置信度是明确的规则参数，不是概率校准结果。未审核的候选不参与聚合。

## 真实历史指标

历史记录来自 Vibe，不由 MarketPilot 重新回测或编造。

- 原回归组合：`phase1_ma_20_50_yahoo`（TSLA/NVDA/SPY/QQQ），只用于上游回归验证，不能绑定全部个股策略。
- 新 NVDA 趋势 run：`20260926_220533_74_fc6f6b`，2024-09-26 至 2026-09-26，日线，初始 100000，佣金 0.0005。已阅读生成代码，核对 SMA20/50 和 0.95/0 目标状态。
- 新 NVDA 均值回归 run：`20260927_013128_74_96e712`，相同区间。只有 1 笔交易；生成代码的 RSI 零损失处理和持仓状态与候选接口边界不完全相同，**不自动批准**。
- 动量 run `20260927_013636_87_f70961` 已核对代码并绑定；ML run `20260927_013721_74_564f4c` 初次只有代码、重试后产生指标（见 `ml-backtest-retry.json`）。ML 在线训练历史长度/暖启动与回测尚未完全对齐，因此不加入加权。事件/期权没有合格历史证据，未编造回测数字。

完整数值在页面与 `backtest-evidence.json`，字段含年化、Sharpe、Sortino、MaxDD、胜率、盈亏比、平均换手、walk-forward。上游未提供的指标保持 null。五个分段诊断不应一律描述为 ML 重新训练的严格样本外回测。

## 审核与绑定

`data/validated-runs.json` 是本地审核清单，不入库。每次生成建议都重新校验：

1. 策略名称、参数/实现版本指纹；
2. 唯一标的与日线周期；
3. 代码、配置、metrics、validation 四个文件 SHA256；
4. 所需指标有限且存在 walk-forward 窗口。

CSV 数值从真实 run 读取，清单不能自行填写业绩。文件被改动或策略升级会拒绝旧绑定。审核验证的是可追溯性，不是保证盈利。

## 聚合与仓位

表现权重 = clamp(Sharpe,0,1) / (1+10×|MaxDD|) × walk-forward 盈利分段比例。

方向分数 = Σ(方向×候选置信度×表现权重) / max(1,Σ表现权重)。低表现单策略不会因归一化而得到 100% 置信度。分数 >0.25 BUY，<−0.25 SELL，其余 HOLD。

BUY 参考价以日线末收和 ATR14 计算：入场 ±0.25 ATR，止损 2 ATR，止盈 4 ATR。仓位上限取 10%、单笔风险预算 0.5%/止损比例、回撤预算 3%/历史 MaxDD 的最小值。SELL 只表示减持/退出参考，不建立空头。HOLD 不显示可执行价位，仓位为零。

当前 NVDA 趋势历史仅 7 笔交易、2/5 分段盈利，权重很低，不能宣传为高置信买入。所有建议保存输入时间、参数、子策略理由、回测证据与 replay_id；`/api/replay/{id}` 可回放当时快照。
