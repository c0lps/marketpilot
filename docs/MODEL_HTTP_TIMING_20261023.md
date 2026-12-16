# 模型HTTP等待分段与单次问答断连清理（2026-10-23）

## 已部署结果

模型调用在已有总HTTP计时之外新增`response_headers_ms`与`response_body_ms`：前者从HTTP阶段开始到收到响应头，后者从响应头到完整响应/失败/取消。通过HTTPX异步response hook与每请求私有extensions关联，公开记录只有有限非负耗时数值；URL、鉴权、请求/响应内容及单调时钟起点不入台账。没有执行hook/未收到响应头的调用保持缺失，不补0。

原调用行为保持：相同消息/payload/模型选择、输出与thinking配置、HTTPtimeout、双席位、60秒连接复用、无自动重试、摘要cache键、一次reserve/record/settle。私有extensions不成为HTTP header或JSON字段。失败/取消计时只到中止，不代表完成；已有未知用量保守预留与复核策略不变。

研究页面“本机模型请求token记录”保留原手动展开/60秒本地查询和token表，每行新增耗时详情，展示排队、预留、客户端准备、响应头/体、HTTP总时、解析与记录总时。HTTP子段不可与父总时重复加总；已知queue_to_response_before_accounting口径不含本行持久化/结算。未知统计边界与缺失值保持—，已记录0保留0，缓存命中/未命中只是原始计数，不换算费用。

## 口径与官方依据

[HTTPX event hooks](https://www.python-httpx.org/advanced/event-hooks/)说明response hook在读取body之前运行，异步client使用async hook；本轮保持非流式API响应，不新增SSE消费。[HTTPX timeouts](https://www.python-httpx.org/advanced/timeouts/)的read timeout针对数据块间隔，不是整次请求墙钟上限。[DeepSeek保活说明](https://api-docs.deepseek.com/quick_start/rate_limit/)确认非流式等待中可能收到空行。

因此，响应头等待可能含连接与服务端等待，响应体等待可能含保活、排队、生成与传输；它们不能分别当作纯网络/纯模型耗时，也不是首token。原35/80秒HTTP参数和各调用方既有墙钟预算保持，未通过缩短超时或裁剪输出制造“提速”。

## 修复真实冗余：单次问答断连后仍运行

发现/api/ask虽然有180秒总期限和单问答锁，但没有监听HTTP断连。取消前端fetch后，服务端可能继续后续工具/模型轮次并持有qa_lock，重试会被429挡住。

原始真实ASGI模拟反例1失败/2通过：输入体已解析后送入http.disconnect，旧handler没有停止或释放锁。现使用已有serve_until_disconnect只取消该请求自己的run协程，等QA与记账清理完成后释放锁。独立后台Workspace任务仍按原设计运行，不被本改动取消。已发送提供商请求的费用不保证可撤销：未知用量仍遵循原保守预留/复核规则；本次只避免后续本地轮次与无效占锁。

POST与GET的readiness不同：FastAPI已消费Question正文，不能等待下一条初始http.request，否则会死锁。request_lifetime新增默认false的body_consumed可选参数，POST显式true后监听器直接声明已进入监测；不重放/丢弃正文。所有既有GET保持原默认行为。新测试覆盖正常POST无需额外消息即可200、忙时429、超时504和断连及时清理，无更改180秒上限/Question结构/收费准入。

## 非收费验证

- 改前模型相关42项通过；新增实际HTTPX分段/私有数据/并发/失败/取消/无hook与问答断连检查，最终相关53项通过。
- 完整后端 **1530 passed、35 warnings、55.63s**（同前34条lxml提示＋重复ZIP夹具1条）。
- 真实本机TCP模拟两次POST复用一连接：响应头约21/24ms，响应体约66/67ms；先发HTTP响应头，再间隔空行和JSON。消息/usage正确、两次预留与结算、没有私有trace上网。来源是127.0.0.1模拟服务，不是DeepSeek性能样本，提供商业务调用0。
- 新真实TSX检查覆盖token表/关闭不订阅/展开GET周期、8字段白名单、缺失/负/布尔/NaN、已知0、未知scope不推边界、失败取消不当完成、缓存原计数与用途安全回退。旧实验/收费动作回归与生产构建通过。
- DSH完成hook与独立组件，未接入旧内联消费者；Codex完成ResearchDesk仅删除旧内联组件并import新组件，字节级比对其余内容不变。LLM已有方法仅_shared_client/_complete改变，其他模型/缓存/账本方法与配置不变。

## 真实界面与历史边界

托管重载后API与页面正常。当前MarketPilot保留15条业务记录，均旧deepseek-v4-pro且没有timings；新增界面真实显示“未记录计时”与—，不推测其年代或回填0。DSH等外部工具不在本台账，不能据此断言全账户没有Flash调用。

真实1280px页面宽1280；390px页面宽390，记录表在364px区域内横向滚动772px，展开项仍保留请求时间/用途/模型上下文；控制台0错误。已恢复NVDA/我的市场、默认视口并关闭临时页，未编辑问题或启动研究。生产旧15记录、32历史payload、34归档hash、任务16/active0、archive_operations0、业务预算未设置/budget_paused保持。

真实Flash业务端到端实验预算已通过异步问题请求，**截至本轮尚无用户答复，未执行收费业务调用**。DSH的不限额授权不被转换成业务API额度；本轮不能报告Flash实际延迟改善比例。

## DSH成本与证据


主循环未命中28821／命中1076608／输出16471 token，按预检假设2/0.04/8元每百万估价 **¥0.23247432**（规划¥0.30，非硬限额），非账单、不含辅助调用。没有充值或改动业务日金额。

