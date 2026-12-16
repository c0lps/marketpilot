# 官方财报 PDF 文档来源规则（2026-10-21）

## 检查点（先落盘）

- 目标：只做 URL 准入校验的可验证最小扩展，不改解析、预算、抓取、UI/传输/存储。
- 已核验事实：Apple 官网直链本机 HTTP 200、`application/pdf`、4 页、8895 文本字符；旧规则在抓取前就拒绝。
- 本批 4 个文件：`backend/marketpilot/public_document_policy.py`（新）、`backend/marketpilot/news_intelligence.py`（仅 import + wrapper）、`tests/test_public_document_policy.py`（新）、本文档（新）。
- 未完成：定向 pytest 结果（本文件末尾补记）；全部网络探测、独立验收、全量回归由 Codex 负责。

## 规则

纯 URL 校验，无网络请求、无缓存、无模型调用。通过校验仅代表"允许尝试抓取公开文档"，不等于 `source_primary`，也不构成事实已核验。

放行的第一方 issuer 精确 host：

| host | 路径限制 | 依据 |
| --- | --- | --- |
| `www.apple.com` | 仅 `/newsroom/pdfs/` 前缀 | Apple 新闻稿页面引用的官方 PDF |
| `assets-ir.tesla.com` | `/`（整站，第一方专属） | Tesla 官方 IR 季度表链接（2025Q3 起） |
| `digitalassets.tesla.com` | `/`（整站，第一方专属） | Tesla 官方 IR 季度表链接（2025Q1 及更早） |

provenance：

- Apple PDF：<https://www.apple.com/newsroom/pdfs/fy2025-q4/FY25_Q4_Consolidated_Financial_Statements.pdf>，由 <https://www.apple.com/newsroom/2025/10/apple-reports-fourth-quarter-results/> 引用。
- Tesla IR：<https://ir.tesla.com/> 季度表。本机直连 IR HTML 返回 403，因此**不断言**这些 host 当前的可用性，仅确认其为官方 IR 引用的一手 host。

明确**不**放行（不扩大规则）：

- NVIDIA 共享 q4 CDN 租户：未能由第一方动态页面确认，不因"看起来像官方"而放行共享 CDN/CDN 租户。
- Microsoft：2025 年报下载实际是 DOCX（`https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/2025_AnnualReport.docx`），不加入该域、不加入 DOCX MIME，也不声称可读。
- 任何通配符/后缀/子串匹配、未知 host、私网地址一律拒绝；财务覆盖范围的结论仍为未知。

## 校验顺序

1. 输入守卫（在 `urlparse` 之前）：非字符串、空串、超过 4096 字符、原始 ASCII 空白/控制字符/DEL/反斜杠 → 固定安全的 `ValueError`，不回显 URL 或凭据。
2. 解析：解析错误、非法端口、IPv6 括号错误 → 固定错误；必须 HTTPS，host 合法，端口为空或 443，不得含用户名/密码。
3. 凭据键：`social_material.CREDENTIAL_QUERY_KEYS` 加上 `client_secret`、`refresh_token`、`id_token`、`auth_token`、`session_token`、`sig`、`x-amz-signature`、`x-amz-credential`、`x-goog-signature`、`x-api-key`；对 query 用 `parse_qsl` 取 casefold 且已百分号解码的键名，fragment 仅按同样方式检查凭据式键（`#page=2` 这类良性片段保留）。凭据值从不读取、不输出。
4. 路径守卫：仅解码一次（`unquote(errors='strict')`），拒绝编码的嵌套百分号 `%25`、解码后的控制字符/反斜杠、`.`/`..` 点段、编码的斜杠/反斜杠（大小写不敏感 `%2f`/`%5c`），防止借编码逃出 issuer 前缀；普通 `%20` 文件名、正确编码的 Unicode 路径保留。
5. host 精确匹配（不做 `endswith`/子串）：命中旧 `ALLOWED_HOSTS` 直接放行；命中 issuer 规则后按**原始 path** 做前缀比较（`/newsroom/pdfs/` 必须带边界，`/newsroom/pdfsevil/` 拒绝）；其余拒绝。

原有行为保持：`public_document_url(url)` 的名称/签名/返回值不变（返回原 URL 字符串），11 个旧 host 集合不变，重定向不跟随、MIME/2MiB HTML/8MiB PDF/6s/worker 等抓取与解析参数不变。

## 验证

定向命令（不联网、不写库、不跑全量）：

```
.venv/bin/python -m pytest tests/test_public_document_policy.py tests/test_public_pdf_preview.py tests/test_news_documents.py tests/test_social_material.py -q
```

结果：见下方"结果"。

## 结果

```
.venv/bin/python -m pytest tests/test_public_document_policy.py tests/test_public_pdf_preview.py tests/test_news_documents.py tests/test_social_material.py -q
140 passed, 14 warnings in 2.73s
```

附加回归（单测，非全量）：`tests/test_news_intelligence.py -k public_document` → 1 passed，确认旧 wrapper 调用点行为未回退。

改动文件（仅 4 个）：

1. `backend/marketpilot/public_document_policy.py`（新增）
2. `backend/marketpilot/news_intelligence.py`（仅新增 1 行 import，`public_document_url` 改为 1 行 wrapper；`ALLOWED_HOSTS` 与其他代码未改）
3. `tests/test_public_document_policy.py`（新增）
4. `docs/ISSUER_DOCUMENT_POLICY_20261021.md`（本文件）

未做（按简报留待 Codex）：真实网络探测、独立验收、全量测试、构建与部署；`ir.tesla.com` 可用性、NVIDIA q4 CDN 与 Microsoft DOCX 结论保持未扩展、未声称。


## Codex 独立验收与实测

DSH在15步正常完成；独立边界测试先复现4失败/59通过，补齐带路径参数的目录逃逸与片段中凭据参数检查。定向144项通过；只读回放当前2000条已采集链接，旧规则和新规则均允许410条，结果无变化。临时Store＋项目真实HTTP＋PDF工作进程读取Apple历史财报成功：4919649bytes、4/4物理页、8895字符、2398.489ms，四类Store记录前后均0，未调用模型。

真实页面首次请求在6秒预算内超时，已保留失败记录，未填入草稿。诊断发现后台采集（单项最多25秒）与交互文档读取共用NI的两槽，慢采集可在下载前耗尽读取预算。Codex独立验收做局部两行逻辑修正：collection_slots和文档fetch_slots各自两槽，Http全局六槽／文档6秒／PDF3秒不变；采集吞吐上限也仍为两路。NI层可能同时有2路采集＋2路文档工作，总量有界，未改供应商或收费模型限制。

新增真实NI调度反例在旧队列下2失败；隔离后相关192项通过。验证慢采集仍在运行时文档可用、两类各自上限以及取消不释放另一类槽位。测试按实际进入的任务执行取消，避免假定SQLite线程读取后任务启动顺序固定。

新增材料表单“公开PDF来源说明”，含Apple 2025财年Q4历史示例和Tesla官网入口；来源规则放行不等于来源可访问或内容已独立核验。NVIDIA共享CDN动态页两次读取超时、Microsoft官网2025年报提供DOCX，均未扩展支持或宣称读取成功。Tesla官方IR页面本机403，资料host只确认官方引用，未声称所有PDF端到端可读。



## 最终结果

最终全量1380项通过，34条既有同类lxml弃用提示；前端4组真实TSX与构建通过。后端已托管重载，前端来源说明与历史示例已发布。队列修正后在服务重启后的真实页面有界复查成功：4/4物理页、8895字符已进入草稿，未保存／未调用模型，原始文本层／表格边界提示保留。1280／390px无横向溢出、控制台0错误，临时视口与标签恢复，无残留PDF解析进程。首轮超时仍保存，不从一次成功推出公共来源恒定延迟。

保存当次数据保护指纹：32历史payload、30归档原hash、业务用量15、任务16/active0、预算未设置和自动budget_paused均保持；常规新闻采集继续，未注入测试材料或改动旧报告。
