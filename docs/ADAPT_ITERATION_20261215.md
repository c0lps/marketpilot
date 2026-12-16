# MarketPilot 5 小时适配迭代（2026-12-15）

## 循环

- 开始：2026-12-15 02:17 +0800
- 时长：5 小时（至约 07:17）
- 节奏：每 20 分钟一轮，发现 1–3 点并落地验证

## 进度快照

- 已完成 Round 1–18（看盘路径/情绪/宏观脉搏/模型只读/相对强弱/量能/区间位置等）
- 循环每 20 分钟哨兵续跑至约 07:17 +0800
- 约束：不下单、不自动付费 LLM、不重做 Flash 压缩

## 轮次记录

### Round 1 · 判断页看盘 + 情绪（约 02:18–02:20）

- 判断页接入日线 `/history?interval=1d`：迷你 sparkline + 近5日/近20日收盘涨跌
- 接入 `/news/{ticker}` FinBERT 标题情绪（有 score 才展示；SPY 等无个股情绪时诚实空缺）
- `eventBriefs` 优先用已确认 `stock_impacts` 方向，未确认标「尚不能判断」
- `synthesizeJudgment` 纳入路径与情绪证据
- 验收：`node scripts/check_stock_judgment.cjs` ok；`npm run build` ok；8787 已服务新 `StockJudgment` 资源；浏览器可见 sparkline 涨跌与 FinBERT

### Round 2 · URL 锚定 + 模型只读参考（约 02:20–02:25）

- `?symbol=` 优先于 localStorage；切换股票 `replaceState` 同步 URL；`popstate` 回读
- 无自选时侧栏仍显示「当前」票 +「加入自选」
- 判断页「模型涨跌参考」：只读回放 `quick_reports`/`deep_reports`；展示 `/llm-budget` 就绪态；**不自动收费调用**
- 验收：浏览器 `?symbol=AAPL` → AAPL；deepseek 历史解析可见；check + build ok

### Round 3 · 市场脉搏常驻（约 02:25–02:28）

- 判断页独立拉 `/market-sentiment`：VIX / 期限 / HYG，顶部收起时仍可见
- `synthesizeJudgment` 纳入 VIX；告诫去重（filings 等不再双写）
- 验收：浏览器市场背景显示 VIX 24.35；走势参考含 VIX 句；check + build ok

### Round 4 · 分时 + 临近日历（约 02:28–02:32）

- 判断页接 `/history?interval=1m` 近段分时 sparkline + 涨跌
- 接 `/calendar/{ticker}` 展示临近 3 条（优先非 macro；否则诚实标明宏观）
- 验收：AAPL 分时约 -2.07%；临近大事 3 条；check + build ok

### Round 5 · 源时间诚实 + 搜索即自选

- 报价无源时间时展示「本机取得 retrieved_at」与来源名
- 搜索「判断」默认 `addStock`（自选满时回退 viewStock）
- 验收：TSLA 显示本机取得时间 + TradingView 来源；加入自选后侧栏计数 1

### Round 6 · 相对 SPY 强弱

- `relativeStrength`：个股近5日 − SPY 近5日；纳入走势参考
- 判断页路径区展示「相对SPY」与标签
- 验收：TSLA 相对SPY +1.33%、「与基准大致同步」；check + build ok

### Round 7 · 降噪与自选视觉

- 事件「还需确认」改为折叠 details，减少无笔记用户噪音
- 自选行增加涨跌幅度色条（仅用已有报价，不额外请求）
- 展示 intelligence.automation.message（如预算暂停）诚实状态

### Round 8 · 事件方向计数诚实化

- 走势参考改为「已确认偏利多/偏利空 / 未确认方向」；「尚不能判断」不再误计入利空
- 验收：TSLA 显示未确认方向 5；「还需确认」已折叠

### Round 9 · 近20日均价位置

- `maContext`：收盘相对近20日简单均价；纳入路径区与走势参考
- 对齐星标里 TradingView/看盘偏好，但不引入缠论/复杂指标噪音

### Round 10 · 个股事件优先 + 分时高低

- `eventBriefs` 优先 company/underlying/unlabeled，避免宏观噪音挤占大事小事
- 分时摘要增加近段 high/low（TradingView 日区间观感）

### Round 11 · 标题情绪近况轨迹

- `newsSentimentBrief` 读取 `trend_7d`/`trend_24h` 分数序列
- 判断页大事小事区展示迷你情绪轨迹（有 ≥2 点才画）
- 模型参考区：无已存解析时默认折叠，减少无笔记噪音

### Round 12 · 日线量能相对均值

- `pathSummary.volume_ratio`：最近一日量 / 近20日均量
- 路径区与走势参考可见；缺量则诚实为 —

### Round 13 · 分时相对 SPY + 加载态

- 非 SPY 时拉 SPY 1m，展示「分时相对SPY」
- 日线/分时未返回前不向走势参考塞「未就绪」告诫，减少切换闪烁

### Round 14 · 加载态再收敛

- 新闻/市场脉搏未返回前，不向走势参考写入「情绪不可用」类告诫
- 减少切票瞬间的「证据不足」误报

### Round 15 · 近段高低区间位置

- 报价相对近段 high/low 的位置百分比（TradingView 日区间观感）
- 写入路径区与走势参考

### Round 16 · 模型参考手动入口

- 判断页模型区增加「去行情图手动发起解析」；明确不自动扣费
- 对齐 DeepSeek/本机模型偏好：可看历史、可手动，不擅自开自动付费

### Round 17 · 事件新鲜度扫描

- `ageLabel`：N 分钟/小时前；事件按发布时间倒序
- 大事小事更易扫「今天发生了什么」
- 验收：TSLA 事件显示「32 分钟前」等；CTA「去行情图核对事件原文」可见

### Round 18 · 报价补取提示

- 判断页展示 `useQuote.notice`（推送静默/断线时 HTTP 补取说明）

### Round 18 · 报价传输诚实提示

- 判断页展示 `useQuote.notice`（推送静默/断线时已 HTTP 补取）
- 与「本机取得 / 源时间未提供」一起构成报价诚实链路

### Round 19 · 宏观 vs 个股对照句

- 当 regime 与近5日涨跌同向/背离时，走势参考追加一句「对照」说明（非因果）

### Round 20 · 走势参考首屏折叠

- 依据默认展示前 4 条，其余收入「更多依据」
- 注意默认前 2 条，其余收入「更多注意」——降低无笔记用户扫读负担

### Round 21 · 修复重复报价提示

- 去掉判断页 `quoteLive.notice` 双写

### Round 22 · 自选/宏观入口文案对齐判断路径

- 自选卡片 aria：进入个股判断
- MacroImpact 按钮改为进入/回到判断页（不暗示另开研究笔记流）

### Round 23 · 设置文案去「研究笔记」味

- 布局预设改为「看盘判断 / 宽阅读判断主路径」
- 默认分组名改为重点观察 / 自选跟踪 / 待确认

### Round 24 · 走势依据排序

- 首屏优先报价/路径/事件情绪/宏观对照；量能 VIX 宽度等后置（配合「更多依据」折叠）

### Round 25 · 页脚对齐主路径

- footer 改为「看盘判断 · 大事小事 + 市场对照 · 无笔记 · 无下单」

### Round 26 · 侧栏文案

- 判断页侧栏标题改为「自选切换」，强调切票即判断


## 窗口结束前状态

- 主路径：看盘判断（分时/日线/相对SPY/量能/区间）+ 大事小事（情绪/新鲜度）+ 市场脉搏 + 模型只读
- 约束保持：不下单、不自动付费 LLM、诚实缺数
- 验收：`node scripts/check_stock_judgment.cjs`；`frontend npm run build`；本机 8787

## 最终汇总（5h 窗口结束）

- 轮次：约 26 轮落地（看盘路径、情绪、宏观脉搏/对照、模型只读、相对强弱、量能、区间、新鲜度、加载态、自选/导航文案）
- 验收：`check_stock_judgment` ok；前端 build 通过；8787 health ok
- 未做：自动付费 LLM、下单、已拒绝的 Flash 压缩重做
- 记录：`docs/ADAPT_ITERATION_20261215.md`
