# 公开正文读取边界与缓存归属（2026-10-21）

状态：检查点（实现前落盘）。设计已由 Codex 固定，本批只做 5 个路径内的实现与定向测试。


- 同一事件 10 个并发读取 → 10 次相同 GET（Mock 源 30ms，总 164ms），无键控合并。
- 共享 2 个抓取席位被占用后，`documents()` 没有总排队/总时限，外部 200ms 上限仍在等待。
- 先发起、后完成的旧普通 HTML 抓取会覆盖 `add_material` 刚提交的用户摘录，之后用户读取正文不可用。

基线：`baseline-tests.log` 79 项通过（`tests/test_public_documents.py tests/test_news_documents.py tests/test_material_transactions.py tests/test_social_material.py`，其中新文件当时不存在）。

## 本批目标

1. `public_documents.py`：每文档 6s 协作式总时限（锁/缓存/席位/网络/解析/发布），流式读取上限 2MiB，复用共享 `Http.client/semaphore/cooldowns`；纯提取函数全部离线执行。
2. `news_intelligence.documents()`：按文档 id 复用 `KeyedLocks` 合并并发读取，获取锁后重查缓存；2s/256 条的失败短缓存；解析席位所有权转移给 shielded 离线任务，取消不提前释放 CPU 席位、也不发布其后续结果。
3. `storage.publish_news_document()`：`BEGIN IMMEDIATE` + CAS 快照比较，禁止覆盖较新缓存、用户摘录或上下文已变化的事件行。
4. 定向测试：并发合并、失败合并、期限、流式上限、提取离线程、取消后席位保留、CAS 冲突，以及旧抓取不得覆盖用户摘录。

## 明确不做

- 不新增 API/前端/依赖/PDF 提取；不新增外部抓取、业务模型、生产写入、重载或 Git 操作。
- 不改动 URL 白名单、人工材料策略、原有事务/归档/身份/预算/提示词语义。
- 全量测试、实验与部署由 Codex 在本批之后执行。

## 实际结果

实现（仅简报 5 个路径）：

- `backend/marketpilot/public_documents.py`（新增）：`fetch_public_html`（共享 `Http.client/semaphore/cooldowns`，GET `follow_redirects=False`，单请求超时 4s，64KiB 分块，2MiB 解码上限，`Content-Length` 可提前拒绝；429 用 `Retry-After` 整数钳制 1..300/默认 60 写入同源冷却；3xx/非 HTML/PDF/超限均为固定诊断码）；注入式 `get` 保留原单请求语义并在缓冲后做同样校验；`extract_public_html(raw,encoding)` 纯函数（同选择器、首 16000 字符、最少 100，未知编码回退 UTF-8 replace）；`failure_envelope` 只输出异常类型 + 固定 code/message。
- `backend/marketpilot/news_intelligence.py`：`DOCUMENT_TIMEOUT=6.0`（调用时读取）与 2s/256 条失败短缓存常量；`__init__` 增加 `document_locks`（复用 `KeyedLocks`）、失败缓存与解析任务跟踪；`documents()` 逐文档 6s 协作式总期限（含锁/缓存/席位排队/网络/解析/发布），按文档 id 合并并发，取锁后重查指纹缓存，失败在持锁期间写入短缓存；解析在默认线程池执行，席位所有权转移给 shielded future，取消或超时不提前释放占用的 CPU 席位、也不发布其结果；CAS 发布失败时仍返回本次正确归属的抓取快照，但绝不覆盖较新/手工缓存。人工摘录与旧版本回退逻辑保持原语义。
- `backend/marketpilot/storage.py`：新增 `publish_news_document(event,document,expected_cache,updated)`，`BEGIN IMMEDIATE` 内先比对调用方取快照，再拒绝用户摘录/旧格式正文与上下文变化的事件行，最后才写 cache；不新增 schema，不改旧方法，无归档/费用副作用。
- `tests/test_public_documents.py`（新增 22 例）：10 并发=1 次抓取、失败突发=1 次、换输入指纹不复用失败、失败缓存过期；共享席位排队与总期限、超时不拖累兄弟文档且保序；流式 2MiB 上限与 `Content-Length` 提前拒绝、302 不跟随、PDF 不解析、429 共享冷却；提取离事件循环（线程不同 + 心跳推进）、截断/最短/未知编码；取消调用方后解析席位保留到真实线程结束、锁与缓存不泄漏；旧抓取不得覆盖新摘录（原始复现）；快照 CAS/用户摘录/旧正文/上下文变化/坏缓存修复、写入失败转 unavailable、人工摘录过期不抓取、缺少输入指纹不发起网络。

验证命令与结果：

```
.venv/bin/python -m pytest tests/test_public_documents.py tests/test_news_documents.py \
  tests/test_material_transactions.py tests/test_social_material.py -q
# 101 passed（基线 79 + 新增 22）
```

修复前后复现对比（Mock HTTP + 临时 Store/NI，脚本 `/tmp/after-reproduction.py`，仅本次运行，不写入证据目录）：

| 场景 | 修复前 | 修复后 |
| --- | --- | --- |
| 10 并发同一事件 | 10 次 GET，164ms | 1 次 GET，39ms，10 份可用 |
| 2 席被占后的排队 | 外部 200ms 仍等待 | 6.0s 返回 per-document unavailable，未发起抓取 |
| 旧抓取 vs 用户摘录 | 摘录被覆盖，读取 unavailable | 摘录保留（cache origin=user_excerpt），读取 ok |

## 待确认 / 交回 Codex

- 全量 `pytest tests -q`、隔离基准与部署验证不在本批范围，由 Codex 执行。
- 纯解析线程在调用方超时/取消后仍会自然结束（无硬性 CPU 终止），这是设计内行为；期间占用 1 个共享抓取席位。
- 未新增 PDF 解析、前端/API、依赖或外部抓取；PDF 与未知 MIME 只返回固定不可用诊断。

## Codex 独立修正、最终验收与部署

DSH在38步正常completed，未触发检查点。独立补测先复现3个边界失败：用字符串包含判断会把`application/text/html`/`text/html-not-really`误认成HTML；兼容get传输没有在调用前遵守已存在的主机退避。现使用准确媒体类型判断并补齐兼容退避。另明确验证文档键锁、共享HTTP槽位的等待都算入工作预算。

真实公网验收只取了一个已采集Fed官方条目：
[Federal Reserve Board announces termination of enforcement actions](https://www.federalreserve.gov/newsevents/pressreleases/enforcement20261016a.htm)。
HTTP200、text/html、83073字节，却因旧选择器只覆盖main/article而提取为空；不是请求成功就取得了正文。实际页面采用role=main和#article。新增两个反例先失败后修复，现在覆盖这两种语义容器，并验证嵌套容器不会重复提取、不会引入外部导航和页脚。对同一份真实HTML离线回放得到695字符，原输入指纹和正文SHA匹配；没有为回放再次请求公网，也没有运行模型。只验证这个源样本，不能推为全部站点可用。

还复现了本地摘录被旧网络锁拖住的情况：用户已成功保存正文，读取却仍等此前的远程任务。手工正文/版本既已原子提交，读取不需要网络锁，现直接校验本地缓存/版本；测试在旧HTTP读取仍被刻意挂起时，已保存摘录能立即读回，旧抓取随后也不能覆盖它。

最终`.venv/bin/python -m pytest tests -q`：**1179 passed，34条同类lxml弃用提示，51.85秒**。本专题新增30项；提示数量随新增解析用例增加，未屏蔽告警。所有既有材料事务、社交入口及其他测试通过。只有后端读取内部改变，无新增前端界面或REST路由、无新依赖；既有字段保留，失败结果增加安全code/message诊断。未重复构建前端。

## 最终性能对照

真实NI/Store、临时数据库、相同合成HTML和HTTP延迟，三轮交替before/after，无模型/生产写入。最终代码实验文件为证据目录benchmark.py/benchmark.json，旧首次结果保留为benchmark-first.json。

| 场景 | 原读取器 | 最终读取器 |
| --- | --- | --- |
| 同原文10并发，源100ms，三轮中位 | 517.201ms | 108.151ms |
| 各轮源请求次数 | 10 / 10 / 10 | 1 / 1 / 1 |
| 各轮可用结果 | 每轮10/10 | 每轮10/10 |
| 3个不同正文，2个30ms/1个500ms，工作预算仅测试时缩为150ms | 504.762ms，3份可用 | 151.795ms，2份可用、1份明确超时 |

同原文并发场景中位降低79.09%，不代表Flash模型生成、整个深研或真实来源SLA。慢源场景是完整性与等待的取舍，不能把2份可用说成3份完整；事件、来源和缺失标记保留。

独立回放原3个缺陷：10个并发现在1次GET/10份可用；占满抓取席位时，测试缩放60ms预算后约61ms返回timeout且没有发起HTTP；旧HTML任务晚结束后，用户摘录仍可读，缓存origin仍为user_excerpt。原始失败JSON未覆盖，改后证据在after-reproduction.json。

## 数据、资源与版本边界

使用原Http client/semaphore/cooldowns，不扩大白名单、不跟随重定向、不添加登录/cookie/平台采集；生产路径流式读取， decoded正文最多2MiB。只保存最多16000字符的HTML片段，仍不保证完整财报表格/全文。PDF自动提取尚未实现，可用已有公开摘录入口；未把HTML限时优化冒充PDF接入。

整体6秒为协作式读取预算，包含键/采集席位/HTTP排队和处理。已经开始的纯解析线程不能硬杀；它保留席位直到完成，最多占用现有两个共享席位之一，不会由迟到回调写缓存。已开始的SQLite发布也不能被等同于可撤销操作，但事务内仍执行当前事件与缓存快照检查，保护较新正文和手工摘录。未变更1小时缓存时长或把旧retrieved_at改成当前时刻。

AST对照确认所有原Store方法（包括原子材料保存/归档恢复）逐一未改，NI除构造器/文档读取及新私有辅助方法外不变；原提示、预算、身份与URL规则不变。已托管重载，health=ok、无真实下单。原32份历史payload、30份归档hash保持，业务用量15、任务16/active0、归档操作0；业务预算未配置、auto标志与有效budget_paused状态保持。未在生产提交测试材料/调用业务模型。

## 执行与费用



