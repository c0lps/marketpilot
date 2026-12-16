# 直接 LLM 连接空闲保留期（2026-10-19）

状态：实施完成，本机 TCP 行为已实测。未做供应商 TLS 与真实付费模型验证。

## 目标与改动

`backend/marketpilot/adapters/llm.py` 的 `LLM._shared_client` 复用同一个 `httpx.AsyncClient`，
但创建时未传 `limits`，因此用 HTTPX 0.28.1 的默认空闲保留期 5 秒。本机真实 HTTP/1.1 反例：
同一客户端、两个完全相同的请求间隔 6.2 秒，实际用了 2 条 TCP 连接。

补丁（唯一源码改动）：

- 新增常量 `MODEL_KEEPALIVE_SECONDS=60.0`；
- `_shared_client` 构造客户端时传 `httpx.Limits(max_connections=100,
  max_keepalive_connections=20, keepalive_expiry=MODEL_KEEPALIVE_SECONDS)`。

池上限仍是 HTTPX 本机标准默认值（100 / 20），只有空闲保留期从 5 秒变为 60 秒。

## 范围（未改动）

全局 httpx 默认、`network.external_client`、Vibe bridge、两条并发 lane、重试、超时、
payload、提示词、`model_for`、凭据读取与请求头、取消/记账/持久化行为均未改动，也未新增业务配置开关。

测试侧只修了 `tests/test_flash_path.py` 的四处 factory stub 签名（改为接受 `**kwargs`），
旧断言全部保留；`tests/test_flash_speed.py` 的 stub 本已接受 kwargs，无需改。

## 实测证据（本机 TCP）

`tests/test_llm_keepalive.py`，全部走真实本机 socket 与合成 key，不访问供应商：

| 场景 | 结果 |
| --- | --- |
| 两个请求间隔 6.2 秒，服务端 keep-alive | 1 条 TCP 连接、2 个 HTTP 请求，路由 `/chat/completions`、`Authorization: Bearer <synthetic>`、body 与 `model` 均正确 |
| 同一场景换成 5 秒空闲期（负对照，临时脚本） | 2 条连接、2 个请求，说明该测试能区分新旧行为 |
| 服务端返回 `Connection: close` | 2 条连接、恰好 2 个请求，尊重上游关闭，无自动重发 |
| 惰性 factory、限额取值、客户端复用、close | 首次 `complete` 前不建客户端；两次调用只建 1 个；`max_connections=100`、`max_keepalive_connections=20`、`keepalive_expiry=60.0` |

测试结果：

- 针对性：`tests/test_llm_keepalive.py tests/test_flash_speed.py tests/test_flash_path.py
  tests/test_llm_cancellation.py tests/test_network_policy.py -q` → **69 passed**（8.12s）。
- 完整回归：`.venv/bin/python -m pytest tests -q` → **694 passed**，退出码 0，
  日志 `/tmp/mp-llm-keepalive-tests.log`。

## 事实边界

- 60 秒只是客户端空闲保留上限；上游随时可主动断开，届时下一个请求会重新建连（不自动重发）。
- 未验证供应商 TLS 会话复用、真实 key 或 Flash 端到端延迟改善；这些不在本批范围。

## Codex 独立验收与部署

本机安装版本与[HTTPX 官方资源限制说明](https://www.python-httpx.org/advanced/resource-limits/)均确认标准客户端的空闲保留期为 5 秒。Codex 用改前备份／改后实际 LLM 类，独立执行真实本机 TCP 对照：同一客户端、两次相同请求间隔 6.2 秒时，连接数 **2→1**，HTTP 请求数始终 2；服务端声明 Connection:close 或在没有该头时直接关闭连接，均正常新建第二条连接，且恰为两个请求。所有客户端最终关闭。JSON、路由和合成授权在本机服务端核验，没有接触生产凭据、数据库或供应商。

AST 对照确认 LLM 原有方法仅 `_shared_client` 改变，模型路由、请求、预算、取消、记账与持久化方法一致；既有 test_flash_speed 原文件哈希不变，test_flash_path 仅四处 stub 签名调整。没有新增自动模型请求重试。


通过既有托管启动器重载 MarketPilot 前确认 active=0；重载后健康正常。32 份历史快析／回测／workspace_task payload 哈希、21 个原归档文件哈希不变，业务模型用量仍 15 条、历史任务仍 16 条且无活动任务。业务日金额未配置，auto_quick=true 且有效状态仍 budget_paused；没有执行生产分析 POST。客户端仍在预算接纳后惰性创建，部署验证未为了构造连接池而发起收费请求。

无前端修改，未重复构建或做布局验收。新保留期只应用于本系统直接 LLM 调用，不改变 Vibe 桥、DSH 自身或其他 HTTP 客户端，也不保证供应商会保持连接 60 秒；真实 TLS／代理路径与模型端到端收益仍未测量。本机毫秒延迟受调度和冷启动影响，不用于宣称整体提速比例。

