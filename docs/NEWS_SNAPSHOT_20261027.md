# 新闻快照按股票隔离：收尾说明（2026-10-27）

状态：夹具与验证收尾完成；生产代码未在本批改动。

## 1. 问题与修复边界

- 修复（前次已落盘）：快照显式绑定 `symbol`，仅接受 `data.ticker===symbol` 且 `events` 为数组的回执；渲染当次即屏蔽旧快照、旧 payload、旧 reader；当前股票首个 payload 立即显示，不被旧 `incoming` 阻挡；新消息计数改为 `Set<event_id>` 线性查询，同标题新 ID 计数、同 ID 改标题不计数；标题、来源、时间不当作身份。
- 这是组件的防御性修复：Codex 已确认生产 `frontend/src/components/StockWorkspace.tsx` 的挂载为 `<NewsIntelligence key={symbol} .../>`，整页交互中切股会重挂载，通常会遮蔽该缺陷。因此不能据此声称“主页面已证实会串股”，也不能声称主页面当前有可见故障。
- 性能只涉及新消息计数的复杂度（O(n×m) → O(n+m)），不代表 Flash 模型推理变快，也没有涉及模型调用。

## 2. 夹具改造（本批）

`scripts/check_news_snapshot.cjs`：

- 离线检查（默认运行）用 vm harness 直接渲染真实 TSX，覆盖 5 组断言：切股首帧即隔离、加载中/旧 ticker 回执/空列表诚实、A→B→A、`event_id` Set 计数、暂停与 reader 不跨 symbol。
- `--serve` 合成验收页改为**真实 React fixture wrapper**：wrapper 自己用 `useState` 持有 `symbol`/`scenario`，内部渲染真实 `NewsIntelligence`，**不加 key、不重挂载**；场景切换先 `GET /__scenario?name=...` 改服务器假场景，再设置 symbol 并调用真实的 `refreshApiPrefix('/intelligence/')` 让同一实例重读。不修改生产 api 模块，不改变原路由与单飞逻辑。
- 页面控件与状态可见：6 个切换按钮（TSLA 83 条 / AAPL 41 条 / 加载中 / 旧 ticker(TSLA) 回执 / 空列表 / 注入 1 条新消息），组件上方常驻显示 `当前 symbol`、`场景`、`GET 次数`、`POST 次数（全部 409 拒绝）`、`服务器场景`。
- `incoming` 场景修正为**83 条基线 + 1 条新 ID**（旧版是 84 条基线再 +1，等于 2 条新 ID）；每次切换场景清空命中计数，点击“注入 1 条新消息”后先读 83 条基线、再读 83+1 条，约 1.5 秒出现“查看 1 条新消息”。
- 所有日期与预算日界改为运行时生成（当前 ISO / 当前北京日），避免夹具 7 天后因窗口过滤失效；不改变任何生产值。
- 保持：仅 loopback、合成标识、沿用 `frontend/dist` 公共样式、所有 POST 409 拒绝并计数、不读真实 `data/`、不调用模型、不启停服务。
- 新增 `--build`：只构建合成页 bundle 并退出，用于不启动服务地验证夹具可构建。

## 3. 实际执行命令与结果（本机，2026-10-26T17:3xZ）

| 命令 | 结果 |
| --- | --- |
| `node scripts/check_news_snapshot.cjs` | PASS（5 组断言，含切股首帧隔离、诚实空态、A→B→A、Set 计数、暂停/reader 隔离） |
| `node scripts/check_news_snapshot.cjs --build` | PASS：`合成验收 bundle 可构建`（临时目录 `NewsSnapshot.js` + `NewsSnapshot.css`） |
| `node scripts/check_news_browsing.cjs` | PASS（83 条分页、搜索/筛选、六选、新消息冻结位置与 Set 计数、切股隔离、浏览路径无 API 变更） |
| `node scripts/check_news_actions.cjs` | PASS（async 归属/历史/费用/缓存保护等） |
| `node scripts/check_evidence_preview.cjs` | PASS（预览接线、四态面板、PDF/DOCX 收据、片段选择） |
| `node scripts/check_quick_handoff.cjs` | PASS 12/12 |
| `node scripts/check_quick_save.cjs` | PASS |
| `npm --prefix frontend run build` | PASS（`✓ built in 3.43s`，exit 0） |

`node scripts/check_news_source_quality.cjs` **失败（未修改该脚本，也未放宽生产归属判断）**：其夹具 `data` 对象缺少 `ticker` 字段（`{events:[...], sources:[...], ...}`），组件按新规则判定“当前 symbol 无有效回执”，事件列表为空，因而找不到 `来源部分可用`。属于该测试夹具缺字段，不是生产回归；需要 Codex 补一个 `ticker` 字段后重跑，不能通过放宽组件归属来凑通过。

## 4. 未运行 / 未验证

- 未用浏览器打开合成页做 1280px / 390px 视觉验收（按分工由 Codex 执行）；本批未启动 `--serve`，只验证 bundle 可构建。
- 合成页为本地假数据，不能证明真实数据源或付费模型链路可用；`ok` 只表示夹具返回成功。
- 前次遗留的本机合成监听 `127.0.0.1:57282`（PID 24857）仍保留给 Codex 关闭；本批未启动任何常驻服务。
- 结论仅覆盖本脚本离线断言与生产组件既有修复；未宣称主页面已证实串股，也未宣称模型侧性能提升。

## 5. Codex独立验收及费用更正（2026-10-27）

前述“收尾完成”为DSH文档初稿状态；两个批次首轮均到达检查点，随后后台命令完成事件自动触发了第二轮。Codex发现后在原生界面分别停止，最终状态均aborted/user；不是正常模型完结。原24/12步声明实际累计35/17次step/start（含被拒绝的请求），分别34/16条带usage模型回复。全部实际来源仍为官方Flash/Low，没有启动子代理（旧批次查询过list_agents）。未把这部分费用排除或重置。

按本轮采用的高峰单价（命中0.04、未命中2、输出8元/百万）逐回复汇总，两批估¥0.56648080、¥0.25042072，合计¥0.81690152。其中通知续跑两轮估¥0.11126400、¥0.03674968，合计¥0.14801368，约占本轮DSH估费18.1%。这不是平台账单；原生检查点按轮生效，不能证明会话总额被封顶。后台事件曾使旧包在收尾包期间重新读取同一文件；发现后已停止，写入审计未见旧包第二轮改写生产源文件。该工作流漏洞仍待修复，后续要求见NEXT_STEPS。

Codex完成以下独立验收：

- 新消息计数直接执行修改前/后实际表达式，以120条事件getter统计ID读取；相同列表14520→360，全部新ID 28800→360，结果均相同。仅是操作计数，不是时间/SLA实验。
- 两个实际组件离线脚本通过。旧来源质量夹具只补`ticker:'TSLA'`，原全部断言通过；没有放宽生产来源归属。其它开发检查的原始PASS/失败记录与构建exit 0均核对，保留旧失败。
- 真实React合成页同一实例：TSLA→AAPL显示40/41并可翻到41；打开AAPL阅读器后切TSLA关闭旧详情；加载中0条、旧TSLA回执在AAPL下0条且无新消息按钮、空列表0条；注入恰好1条新ID保留首条旧消息，点击后显示新消息并回40/84。合成POST=0。1280px及390px文档宽度均等于视口。
- 生产8787实际构建已加载：NVDA新闻40条，切AAPL后首条为AAPL新闻；1280/390宽度无整页横溢出。只改前端，无需重启后端。未验证模型提速，未运行付费业务请求。
- 服务health=ok，生产模型记录15条、任务16/active0、预算未配置、自动分析budget_paused；原32份快照、34份归档及archive_operations0保持。Vibe REST仍不可达，未将CLI就绪称为执行可用。
- 本批全部临时合成监听（57282、61628、62259）已停止；原生DSH已恢复用户原会话“实现新闻摘要投影任务”，Pro/High设置未改。

