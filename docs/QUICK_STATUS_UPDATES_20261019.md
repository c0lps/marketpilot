# 快析状态长等待（2026-10-19）

## 目标与合同

- 旧 `GET /api/intelligence-job/{id}` 响应字段与 404 判定保持不变。
- 新增只读 `GET /api/intelligence-job/{id}/updates?after=<64位小写hex>&wait=0..10`：
  状态变化立即返回；无变化最多等待 `wait` 秒；超时 `changed=false` 仍 200；
  坏参数 422；未初始化长等待能力 503；未知 job 404。
- 投影固定为 `id,ticker,status,model,created_at,finished_at,error,timings,
  persistence_status,persistence_note`，不含 result/evidence；revision 为该投影
  稳定 JSON 的 SHA256。
- 后台模型任务不因进度请求、取消等待、切股或隐藏页面而取消。

## 定点修复（本批）

Codex 独立复核后端 10 项通过并做了真实 HTTP 合成对照，随后给出三个明确反例；
本批只修这三个反例与测试 gate，未改后端产品代码。

- [x] `frontend/src/lib/quickProgress.ts`：状态白名单固定为
      queued/preparing/running/stopping/completed/failed/cancelled/interrupted。
      未知状态不再被当成终态（此前 `invented-status` 会得到 `done=true`）。
      当前请求的坏回执（未知状态、非 64 位小写 hex revision、非 bool changed、
      非法对象）返回可重试 error，保留最后一个同 id 同股票的合法状态，不切换
      cursor、不取消后台模型任务；下一次合法回执清掉校验错误；空 data 在加载中
      不算格式错误；错 id/股票静默忽略；换 job/股票不继承旧数据或旧错误。
      保留 `useApi(path,1000)` 生命周期/隐藏暂停、wait=0 与 after+wait=10 协议，
      终态 path=null，不新增 fetch 循环。
- [x] `scripts/check_quick_progress.cjs`：fixture 不再把 `useApi(null)` 计成网络
      请求（`requests` 只收非 null 订阅，`last()` 单独记录路径）。新增未知状态
      不能 done、坏 revision 有 error 且保留 cursor、合法回执恢复并清 error、
      换 job 清旧 error 的实际状态迁移断言；旧断言未弱化。
- [x] `scripts/check_news_actions.cjs`、`check_news_browsing.cjs`、
      `check_quick_save.cjs`：已含 `../lib/quickProgress` stub，本批复核仍通过，
      未删改原有 TSX 行为断言。
- [x] `tests/test_quick_updates.py`：`test_real_worker_notifies_running_to_completed`
      用 `asyncio.Event` 门控合成 complete，先确知 running 并建立订阅后再放行，
      不再依赖 SQLite/线程 IO 速度；其他后端测试未改。
- [x] `docs/QUICK_STATUS_UPDATES_20261019.md`：记录实际结果。

## 验证记录

- 基线（Codex 提供）：`38 passed in 1.43s`（见同批 `baseline.txt`）。
- 定向后端：`.venv/bin/python -m pytest tests/test_quick_updates.py -q` →
  `10 passed in 1.33s`。
- 前端状态检查（均为真实 hook/TSX，无网络、无模型）：
  `check_quick_progress`、`check_news_actions`、`check_news_browsing`、
  `check_quick_save`、`check_client_requests` 全部 PASS。
- 完整回归与构建：见下方追加结果。

## 未完成 / 不做

- 未部署、未重启服务、未切换真实 Flash；不在本批验收真实供应商提速。
- 未读凭据、正式 data 或调用业务模型/供应商。
- 后端 10 项通过为 Codex 独立结果，本批只复跑完整 pytest，未改产品后端。

## Codex 独立收尾与上线结果

上述“未部署”描述的是 DSH 交接阶段。Codex 随后读取真实输出：完整后端 **704 passed，23 项既有 lxml 提示**，退出码 0；前端第一次构建为 TS7006（reject 回调参数未标注类型），未通过。Codex 仅补 `message:string`，再次生产构建成功，没有用转译检查替代 TypeScript 检查。五项前端检查通过；独立探测确认未知状态不会再成为 done，坏 revision 返回可重试错误，旧合法状态和 cursor 保留。

后端 AST 对照确认原有 NewsIntelligence 方法仅初始化、状态写入和终态收尾增加通知接线；模型执行、接纳、预算、取消及持久化算法未改变。前端修复批期间三份已审阅的后端产品文件哈希不变。旧状态 GET 仍使用同一投影和判定；新接口的 revision/changed 只描述状态读取，没有分析结果或原事件正文。

## 完成通知的独立 HTTP 对照

Codex 启动独立的临时 loopback HTTP 服务，关闭正式 lifespan，注入合成任务而不使用正式数据库／模型。每种任务分别走旧每秒状态 GET 和新 updates 接口；不是仅统计函数调用，也没有修改生产任务以制造结果。

| 合成任务时长 | 旧完成发现额外等待 | 新完成发现额外等待 | HTTP 请求数：旧→新 |
|---|---:|---:|---:|
| 0.35 秒 | 663.144ms | 3.024ms | 2→2 |
| 1.35 秒 | 663.488ms | 1.897ms | 3→2 |
| 3.20 秒 | 823.799ms | 2.835ms | 5→2 |

两条路径最终返回的整个状态投影一致；合成响应均无 result/evidence，每个新响应约 345 字节。数字为任务**完成之后被客户端发现**的额外等待，不是任务执行、模型生成、真实供应商网络或浏览器绘制耗时。仅三组合成任务，不作为长期 SLA。已有长等待期间状态变化会立即唤醒；无变化最长等待 10 秒，超时或网络错误后仍保留原 1 秒重试间隔，不能声称任何时刻都没有等待。10 秒是通知等待预算，不是含数据库／网络开销的硬端到端 deadline。

只使用一个可替换 Event 唤醒等待者，不创建按任意 job ID 增长的注册表；捕获 Event 在状态读取前，避免读与进入等待之间丢失唤醒。取消一个等待者不会取消其他等待或后台模型；finalizing 保存未结束时仍显示 running，pending 保存结果不被冒充已落库。前端复用现有 useApi 的单飞、取消和隐藏暂停机制，终态订阅为空路径；没有新建 fetch 循环或 cancel POST。服务器请求本身有等待截止时间，不承诺断开浏览器连接后服务端等待协程立即结束。

## 生产部署与页面兼容性

重载前确认 active=0，使用既有托管启动器 stop/start；重载后健康正常。实际历史完成任务的新／旧投影相等，新响应 377 字节，携带相同 revision 再查 wait=10 仍立即返回（一次样本 0.914ms）；未知任务404、坏 revision 与 wait=11 均422。生产验证只有 GET，没有新分析 POST。

独立临时浏览器标签加载新的新闻页：120 条资料的首批40条、已有快析与模型标签、本机日金额未设置提示正常；1280px 下无横向溢出，控制台错误0。原用户页面未重载，临时标签验收后关闭。没有创建收费任务来展示进度；活跃状态与终态迁移由合成 worker、真实本机HTTP和真实hook离线检查覆盖。截图在本机证据目录 news-ui.png。浏览器受限只读环境不提供 performance 资源条目，因此没有把浏览器网络请求计数列为本轮实测证据。

32 份历史快析／回测／workspace_task payload 哈希、21 个原归档文件哈希保持不变，业务用量15条、历史任务16条／active0；业务日金额未配置、auto_quick=true 且有效状态仍 budget_paused。用户对 DSH 实施的不限额授权没有改变本系统的业务计费门控。

## 执行与证据


按已核验的[官方 Flash 高峰价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)复算，主循环命中3,099,008、未命中73,867、输出38,119 token，合计约 **¥0.57664632**，不含标题等额外开销，不是平台账单。原始模型正文或凭据不公开。

