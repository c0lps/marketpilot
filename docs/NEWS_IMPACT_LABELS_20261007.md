# 新闻逐股影响标记（2026-10-07）

2026-10-07，北京。新闻事件与日历事件对每只关注股票各自给出**条件性影响标记**，而不是对股价涨跌的预测。标记由“规则初筛”始终可见，模型快析完成后按内容 hash 回填为“模型摘要评估”；两条路径都保留方向、潜在程度、条件原因与时间尺度，程度不是价格幅度或概率。

## 逐股标记的范围

- 每条新闻事件按“当前查看 + 自选”逐一生成 `stock_impacts`，键为 `ticker`，各自独立的方向 / 程度 / 原因 / 时间尺度 / 关联方式。首页“我的市场”与情报收件箱通过 `/api/news-inbox?impact_symbols=NVDA,INTC,TSLA,TSLL` 一次取得多股标记，前端 `NewsImpactBadges` 按传入的观察范围过滤并逐只渲染，不会把一只股票的标记套到另一只上。
- 收件箱合并逻辑按 `event_id` 聚合同一事件的多个来源，并用 `tracking_by_symbol` 保留每只股票的收藏状态；`watchlist` 字段返回请求范围。影响范围最多 21 只股票。
- ETF（如 TSLL）的财务影响归底层公司（TSLA），标记为“底层公司关联”，并提示杠杆与路径依赖另行评估，不把强度乘以杠杆倍数。无底层公司的 ETF 不套用单家公司财报。

## 多公司标题的本地子句归属

标题同时出现多只股票时（例如 “AMD price target raised as NVIDIA ticks up, Intel slips”），`local_clause` 先把极性判断限定到该股票所在的子句，再查找目标价/评级词。因此 AMD 的目标价上调不会误传给 INTC/NVDA；INTC/NVDA 只保留“行情复述 / 待判断”的规则初筛。反向亦然：以 Intel 为主语的目标价上调只会标记 INTC 为正，不会波及 AMD/NVDA。未见该股票名称时按间接关联处理，不做方向断言。

## 内容 hash 失效与模型回填

- 标题+摘要的 `content_hash` 变化会写修订记录（`news_revisions`），新内容是新身份。模型快析的签名包含每只输入事件的 `event_id` 与 `content_hash`，内容变化后不命中旧缓存。
- `attach` 仅在报告 `status=completed`、`ticker` 匹配、证据事件的 `content_hash` 与当前事件一致时才用 `stock_impacts` 覆盖规则初筛为 `basis=model_excerpt`，并保留 `report_id` / `analyzed_at` / 低置信度。旧内容 hash 的评估不沿用；旧报告保持原样，不自动重跑。

## 模型任务按返回 id 跟踪

- `POST /api/intelligence/{symbol}/quick` 返回 `{id,...}`；`execute_quick` 以该 id 持续写 `queued → running → completed/failed/cancelled`，前端 `EventReader` 用返回 id 在 `quick_reports` 中定位同一条任务，完成/失败/取消都结束等待并提示，不因同名或缓存命中而张冠李戴。
- `quick_active` 与 `workers` 按 id 互斥：运行中拒绝并发快析，取消按 id 释放槽位，服务重启把遗留 `queued/running` 标记为 `interrupted`。

## 日历未来事件与来源时点

- 未来日程事件（`scheduled_at` 在未来、`actual=None`）只给“尚未发布 / 关注预期差”的 `uncertain` 方向与待定/高/中程度，**不断言涨跌**；仅日期精度给“不编造发布时点”，已过日程日但无结果给“结果未取得或状态待核实”，取得发布值后才转为“结合预期差判断方向”，仍不把预期差直接当股价幅度。宏观日程对多只关注股票分别给间接传导说明，原油/房贷等按“当前无直接暴露”降为低。
- 宏观影响目标优先包含当前查看股票并去重至最多 21 只（`catalysts.impact_targets`）；公司日程仍按 `related_symbols` 关联过滤，避免把无关股票塞入标记。
- 发布时点、检索时点、来源状态分开保留；缓存回退标 `stale` 并带原时点，不把采集时间冒充发布时间。

## 验证

- 后端全量离线测试 **212 passed**（`test_news_impact_labels.py` 覆盖多股子句归属、反向主语、日历不断言/不编造发布时点/结果未取得、宏观目标优先去重、收件箱逐股标记）。前端 `npm --prefix frontend run build` 通过，主入口 gzip 约 97 kB。
- 部署前用固定 loopback 接口确认 `/api/tasks` 无活跃任务、`/api/intelligence/{symbol}` 无活跃快析，再经 `marketpilot_local.py stop/start` 重载；未触碰 Desktop / Futu / TradingView 或其他服务。
- `/api/news-inbox?impact_symbols=NVDA,INTC,TSLA,TSLL` 实测返回逐股独立的 `direction/magnitude/reason` 与 `related_symbols`；日历接口的未来事件方向均为 `uncertain`，已过日程日事件显示“结果未取得/不编造发布时点”。未触发真实模型分析、回测或订单。

## 前端集成修正（2026-10-07）

- 首页「我的市场」把去重的本机自选 + 当前查看股票（`focus`，最多 21 只）作为 `/news-inbox?impact_symbols=` 传入，只扩大读取范围、不改后台采集；`related`/`all` 筛选仍由前端按自选过滤，行为不变，并修正初次加载时后台监测范围与本机自选不一致的问题。
- `readerSymbol` 在「全部已采集」模式读取非自选事件、且无自选匹配时，先取 `event.related_symbols[0]` 再回退自选首只 / SPY，避免把 TSLA 消息提交给 NVDA 快析。
- `NewsImpactBadges` compact 分支按实际 `basis` 显示说明：全部 `rule_screen` →「规则初筛，未证实」，全部 `model_excerpt` →「模型摘要评估，低置信度」，混合 →「规则初筛 + 模型摘要评估混合」，不再一律误标为规则初筛；每股标记与完整详情入口保留。

验证：`npm --prefix frontend run build` 通过（含 `tsc -b` 类型检查）；固定 loopback `/api/news-inbox?impact_symbols=<21只>` 返回 HTTP 200 且 `watchlist` 长度 21，22 只返回 HTTP 422「影响范围最多21只股票」，未触发真实模型分析。

## 边界

规则初筛是标题/摘要层面的可解释条件判断，不是事实核实，也不能证明标题内容可信；模型回填是低置信度摘要评估，仍需结合原文与市场预期核验。`impact_symbols` 只扩大读取范围，不改变后台采集范围；长时间监测需把股票加入自选。完整财报、发布前共识与受限平台接入仍未补齐。
