# 保留暖连接的按请求取消（TradingView reference worker）

日期：2026-10-20
范围：`workers/tradingview-history/worker.mjs`、`backend/marketpilot/adapters/tradingview_history.py`

## 1. 背景与问题

上一批的 HTTP 断连处理会在客户端离开时强制回收 Node worker，从而释放慢源占用的连接。真实 Uvicorn TCP ＋ 实际 adapter/合成子进程的独立对照（证据目录

- 慢源 2s：断连释放后，下一请求从 2014ms 降到 62ms；
- 快速源 150ms ＋ 子进程冷启动 500ms：杀 worker 丢掉暖 WebSocket/客户端，202.662ms 退化到 613.546ms。

因此只做"断连即杀进程"是错的。本批把取消改为**按请求协作取消**：通知 worker 只 abort 当前这一条查询，原请求仍收到唯一的
`ABORTED` 回执，共享 `TradingViewClient` 保持开启，从而保留暖连接；协作失败再回退到强制回收。

## 2. 新协议（worker.mjs）

输入（每行一个 JSON）：

```
{"id":"<1..64 字符>","symbol":"NASDAQ:AAPL","interval":"5m"}   # 正常查询，格式不变
{"kind":"cancel","id":"<要取消的请求 id>"}                       # 取消命令
```

输出（每行一个 JSON，与旧格式兼容）：

```
{"id","status":"ok","symbol","interval","bars","symbol_info"}
{"id","status":"error","symbol","interval","code"}              # 取消时 code 为 ABORTED
```

规则：

- 取消命令**不产生任何 stdout 帧**；只 abort `id` 与当前活查询完全一致的 `AbortController`。
- 不匹配（含过期、未知、非法）的 cancel id 一律忽略，不会误取消下一请求，也不会留下旧 ACK。
- 读取循环不再 `await` 查询：每行命令同步派发，查询在独立 promise 中执行，所以慢查询期间仍能读到取消命令。
- 同一时刻最多一个活查询；重叠的正常查询返回安全错误码 `INVALID_STATE`，不并发开图。
- 每个查询各自把 `AbortController.signal` 传给 `watchCandles`。正常完成或 abort 都先 `stop()` 该 watcher/session、
  清空 active job，**然后**才写那一行响应，父进程读到回执后立刻发新请求不会撞 BUSY。
- 共享 `TradingViewClient` 不随请求关闭；原有 `isClosed` 重建逻辑不变。
- 查询超时 `timeoutMs=6000` 保留；无重试、无 debug/凭据/代理泄漏。
- stdin EOF / SIGTERM / SIGINT：abort 当前活查询，等待清理，关闭共享 client 后退出。

## 3. 父进程 adapter 的协作流程

`_request` 记录本请求的 `proc`、`id`、以及是否已把 JSON 写入 stdin（`write()` 返回即算已发，不等 drain）。

被取消时（仍持有 semaphore）：

1. 仅当 `proc` 就是当前 `self._proc`、未 closed、未退出、stdin 未关闭、且请求已发出时，写一行 cancel 并等待原请求的唯一回执；
2. `cancel` 写入 ＋ drain ＋ 读回执的**总预算 0.25s**（`COOPERATIVE_CANCEL_BUDGET`）；
3. 回执必须 id/symbol/interval 全部匹配：
   - `status=error, code=ABORTED`：协作成功；
   - `status=ok`（回执抢先，属竞态）：仍按正常响应完整校验后**丢弃**；
4. 成功则保留进程，结果不写 cache、不返回给已取消的调用者；
5. 超时、EOF、坏 JSON、错 id、非 ABORTED 错误码、不支持协议（旧 worker 把 cancel 当普通请求）、closed、
   请求未发出、以及任何异常，一律回到原有 `_reset_worker()` 强制回收并丢弃旧流，绝不让下一请求读到旧响应；
6. 无论协作成功还是回收成功，调用者收到的 `CancelledError` 原样传播（不伪装 unavailable、不写失败 cooldown）。

其他边界保持原样：

- 排队中被取消的请求不发送 cancel、不杀别人的进程（它在 semaphore 之外被取消）；
- `close()` 仍强制回收，不保留连接；
- spawn 期间取消仍回收新子进程；
- 父请求重复 cancel 不会跳过 ACK 等待或最终 kill（清理跑在独立 task 内被 shield，直到真正结束）。

## 4. 验证

真实退出码与日志：

```
.venv/bin/python -m pytest tests/test_reference_cooperative_cancel.py \
  tests/test_reference_disconnect.py tests/test_tradingview_history.py \
  tests/test_quote_degradation.py tests/test_llm_cancellation.py -q
> /tmp/mp-reference-cooperative-targeted.log   # EXIT=0, 109 passed in 16.21s
```

单独基线（改动前同一命令）：`tests/test_tradingview_history.py` 45 passed；旧断连 helper 测试与新文件不得放宽断言。

新增 `tests/test_reference_cooperative_cancel.py`（14 项，全部通过）：

- 协作取消后同一 pid 继续服务下一股票，每请求恰好一帧回执，ABORTED 保留匹配 id/symbol/interval；
- 晚到的 cancel 被忽略且不产生多余帧；
- 正常 ok 回执抢先到达时排空并保留进程；
- `ignore` / `wrongid` / `wrongsymbol` / `wronginterval` / `badcode` / `legacy` 六种不可用 ACK 均强制回收，
  旧 pid 确认退出、下一请求用新 pid 重建；
- 排队取消不发送 cancel、不杀活请求；
- 协作取消后 `close()` 仍回收；
- 重复取消仍等待协作 ACK（保留进程），ACK 永不到达时重复取消仍最终回收；
- 可选的**真实 worker.mjs 离线验证**（本机有 Node，未 skip）：把真实 worker 拷到临时目录，旁放 fake
  `@mathieuc/tradingview` 包（`FakeClient` / `watchCandles` 尊重 `signal`），证明读取循环不被慢查询阻塞、
  只 abort 指定查询、共享 client 未关闭（`client-close` 只在 adapter.close 后出现一次）、每查询唯一回执。

未做/未声明：

- 本批**没有**运行真实市场数据、真实供应商或完整 pytest 全量；这些由 Codex 独立验证。
- 本批**没有**部署、重启服务或修改依赖，也**不声称**真实市场端到端提速；上述 2014→62ms / 203→614ms
  是前批独立 TCP 对照的观测值，本批只是消除杀 worker 的退化路径，实际收益需真实数据复测。

## 5. 回退方式

若真实环境发现协议不兼容，回退这两个文件即可：父 adapter 的协作分支会自动走强制回收兜底，因此即使 worker 仍是旧版
（不认识 cancel、把 cancel 当普通请求并返回不匹配帧），行为也只回到"断连即回收"，不会读错帧或串响应。


## Codex最终独立验收与生效

HTTP断连接入与本协议一起完成。Codex在DSH的14项新测试之外，增加真实worker＋fake包的stop失败反例：原实现吞掉watcher.stop错误并仍回ok，可能让父进程误保留不确定会话。已局部改为安全PROTOCOL_ERROR，父进程明确降级并回收；异常正文不外泄。反例先失败后修复通过，相关新增协议测试共15项。

最终相关 **110 passed（16.35s）**；完整后端 **794 passed，23条既有lxml警告（40.09s）**。完整测试在新增stop反例修复后执行；没有用初版通过数代替最终版本。无前端改动，不重复构建／布局测试。

实际Service、临时SQLite、真实Uvicorn TCP与真实adapter/合成协作worker的控制样本：

| 场景 | 原接口后续请求等待 | 新链路等待 | 新链路行为 |
|---|---:|---:|---|
| 首请求源延迟150ms，连接冷启动500ms | 225.869ms | 88.089ms | 旧请求取消；同PID／暖连接继续 |
| 首请求源延迟2000ms，连接冷启动500ms | 2084.982ms | 77.837ms | 旧请求取消；同PID／暖连接继续 |

两场景都验证正常新请求返回MSFT、failure_cooldowns=0、残留key lock=0、历史快照写入=0。原接口/adapter从本机冻结文件加载；新链路用当前实现。此前“只杀worker”的快源203→614ms退化也保留在证据中，未选择性删去。上述是控制样本，不是供应商、Flash模型或整站SLA的节省比例。

真实匿名TradingView worker小样本：先取AAPL日线暖连接，再取消AAPL/5m进行中的请求，约 **1.043ms** 完成；CancelledError正常传播，worker PID保留；随后MSFT日线成功，实际BATS:MSFT、延迟unknown、仍同PID；关闭后进程回收，父环境未改。这是一次样本，不能当固定延迟承诺。

2026-10-20北京时间已通过托管启动器重载，新服务健康正常，旧生产worker确认回收；默认Yahoo请求没有启动参考worker，显式MSFT/15m返回1500根、BATS:MSFT／unknown／last_bar_open，重复读取保持retrieved_at且复用同一worker，非法provider仍422。正常HTTP缓存与来源口径保持；没有改变真实交易、付费分析、默认Yahoo、原回测或前端配置。

本轮起始32份历史payload与28个既有归档hash不变，业务用量仍15条、历史任务16条／active0，业务预算未配置、auto_quick标志true且实际budget_paused保持；归档操作0／pending0。后台另新增1个归档，未删除原件。未调用生产业务模型或发布／推送。

## 执行、成本与证据


请求头白名单均核验为 deepseek-official／deepseek-flash／low。主循环未命中输入52,814、命中输入2,356,864、输出49,237 token；按[官方空闲价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)复算约 **¥0.2969**，排除标题／后台与Codex用量，不等于账单。用户授权不限额；两次委派均使用一小时内官方正余额核验。


边界：协作确认的I/O等待预算250ms，超时或协议不确定仍强制回收；spawn和强制回收必须完成清理，不能将250ms误读为端到端取消硬上限。当前仅显式TradingView参考GET监听断连，不将此helper用于已有共享收费模型Task。源自身中断仍可能需要重连，匿名源实时授权继续未知。
