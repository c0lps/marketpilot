# HTTP 客户端环境隔离 · 2026-10-19

Codex 直接实施，修复既有审查中保留的全局环境竞态。不修改系统代理、shell 设置、Vibe 安装／配置、模型参数或业务金额，没有生产模型请求。

## 问题与修复

原 `external_client()` 在构造 HTTPX 客户端前临时改写 NO_PROXY／no_proxy，构造后恢复，以绕过括号 IPv6 的解析问题。单客户端结束后看似恢复正常，但交错构造时第二个线程可能保存第一个线程的中间值，最后把它写回进程环境；构造期间其他代码刚更新的策略也会被旧值覆盖。

本轮三个环境隔离反例分别确认：构造期间能观察到中间值、两个线程结束后环境不再是原值、外部更新被覆盖。没有据此声称生产已经发生代理误配。

现在使用每个客户端独立的路由映射：

- 调用标准库 getproxies 获取当前策略，保留大小写优先级、CGI 环境规则和平台代理回退；只在本地字符串中规范括号 IPv6。
- 通过 HTTPX 的公开 AsyncHTTPTransport／mounts 为当前客户端配置代理与绕过路由，不修改进程环境，不 monkeypatch HTTPX，不依赖私有子类钩子。
- HTTP／HTTPS／ALL_PROXY、NO_PROXY 星号、域名边界、端口、IPv4／IPv6以及协议限定规则按当前锁定版本的行为处理；没有增加默认代理绕过或改变显式本地直连策略。
- 显式 proxy、transport、trust_env 继续交给 HTTPX 原生处理；调用者 mounts 保留覆盖关系。TLS verify／cert／SSL_CERT_FILE／SSL_CERT_DIR、HTTP1／HTTP2、连接限制、超时、请求头、重定向等参数不丢失。
- 显式基底 transport 阻止 HTTPX 再次自动读取代理环境，而 transport 自己仍按原 trust_env 值处理 TLS 环境；默认验证证书，没有把全部外部请求改成 trust_env=false。
- 不记录代理地址、认证信息、证书路径或整个环境。代理设置在客户端创建时读取，已建立客户端不会因为外部环境后续改变而自动重建，这与原有生命周期一致。

公开接口与环境约定参考 [HTTPX transports / mounts](https://www.python-httpx.org/advanced/transports/#mounting-transports) 和 [HTTPX environment variables](https://www.python-httpx.org/environment_variables/)。实现及等价性检查以本机锁定的 **HTTPX 0.28.1** 源码／签名为准，不把官网当前页面等同本机安装版本，也没有升级依赖。既有 CIDR 等匹配能力不在本轮扩展范围，未宣称所有 NO_PROXY 语法都新增支持。

## 验证

改前相关基线 **38 passed**。首轮三个环境隔离反例失败；另补充平台 resolver、路由和参数保持验证。最终新增 27 项，完整后端 **639 passed，23 项既有 lxml 弃用提示**。

覆盖默认与显式 trust_env=false 的交错构造、外部环境更新、原 NO_PROXY 字符串保持、HTTP／HTTPS 的正确代理选择、ALL_PROXY 回退、大小写与 CGI 优先级、平台 resolver、域名／子域边界、协议和端口、IPv4／IPv6／星号、显式 proxy／transport／mounts、TLS 上下文、证书环境、超时和重定向。

真实 TCP 验证仅使用本机两个临时监听器和合成代理认证：绕过名单中的 127.0.0.1 直达目标，127.0.0.2 经代理响应，重定向后仍重新应用路由；代理认证只到代理，没有发送给直连目标。没有访问公共上游、读取真实代理认证头或提交模型请求。

当前任务进程的实际环境还做了无请求检查：新路由与“原规范化方式＋本机 HTTPX 解析”的映射完全一致，构造前后环境相同，TLS check_hostname／CERT_REQUIRED 保持开启；只保存布尔值与路由计数，不保存映射或环境内容。此检查不证明远端证书、交易所授权或供应商实时性。

## 部署与边界

通过既有启动器重载 MarketPilot，确认新托管进程启动并监听 127.0.0.1:8787。健康、情报、任务、金额接口正常；32 份快析／回测／workspace_task payload 哈希不变，用量仍 15 条，任务仍 16 条且无活动任务。业务金额仍未配置，auto_quick 保持 true、实际 budget_paused。

没有前端变更，未重复构建／布局检查。没有改变代理服务器、绕过访问拒绝、增加重试或新建外部账号；既有数据源权限与不可用状态仍按原规则展示。不是远端连接性能基准，也未声称 Flash 上游响应变快。

