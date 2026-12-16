# 离线证券目录名称搜索（2026-10-20）

## 结论

自选名称查找不再读取行业热力图（联网快照），改为读取固定版本的 FinanceDatabase
离线目录 `backend/marketpilot/reference/finance_directory.json`。目录只作**参考快照**：
分类、币种、交易所码不确认可交易、实时行情或本地研究身份。目录不可用时返回稳定
`unavailable` 与原因码，不回退联网来源，用户仍可直接输入代码。

DSH主体范围：6个文件（见下）；该阶段未改动 profile/身份清单/ALIASES、数据 JSON、构建器、
worker/Service/预算/旧测试/全局样式/配置，无安装依赖、无联网抓取、无重启、无生产写、
无推送。

## 数据来源与固定版本

| 项 | 值 |
| --- | --- |
| 文件 | `backend/marketpilot/reference/finance_directory.json`（1,787,595 bytes，≤ 8 MiB） |
| 来源 | FinanceDatabase（MIT），仓库提交 `7a441e3faa4df27a8e67c212c9db95e9e828a1b8` |
| schema | `security-directory-v1`，`{metadata, records}` |
| 记录 | 12,195 行；equity 6,421 / etf 5,774；无重复 composite key；来源排除 delisted 5,548、不兼容代码 367 |
| 记录哈希 | `records_sha256 = a2707055bd3e2ed970a924d8df3aaaaeef1e075f6c40cce2061e5133c79b5615`（对 `json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode('utf-8')` 复算一致） |
| 时点 | `source_as_of = null`；`repository_commit_at`/`source_retrieved_at` 只是仓库提交与抓取时刻，不代表证券记录有效时点 |
| 许可 | `backend/marketpilot/reference/FINANCEDATABASE_LICENSE.txt`（MIT） |

数据由 Codex 采集并确定性导出，本次未重新联网抓取或重建。

## 实现

**`backend/marketpilot/security_directory.py`（新）**

- `SecurityDirectory(path=固定 reference 路径)`：构造不读文件；`threading.Lock` 双检懒加载，
  进程内只读一次；模块 import 不读文件。最大 8 MiB / 30,000 行。
- 校验：schema/commit 40hex/metadata 必需字段与类型/`counts.exported_rows` 与实际行数/
  `records_sha256` 复算/每行必填字段、代码 regex、分类与交易所枚举、MIC、币种、名称长度与
  空白/`(symbol,type,exchange)` 重复键（重复即整份无效）/`counts.ambiguous_symbols` 一致。
  失败只返回稳定原因码（`directory_missing`、`directory_too_large`、`directory_hash_mismatch`、
  `directory_count_mismatch`、`directory_record_invalid`、`directory_duplicate_key` 等），
  不含本机路径、URL 或异常原文。
- 内存小索引（不做大 JSON 响应）：NFKC + casefold + 空白整理后纯子串匹配（无 regex、无 eval）；
  排序 `(rank, symbol, name, exchange)` 稳定，最多 12 条；rank 依次为代码完全一致、名称完全
  一致、代码前缀、名称前缀、本地别名完全一致、代码子串、名称子串、别名前缀、别名子串。
- 别名仅匹配目录中已存在的同代码记录，不参与身份确认。
- 同 symbol 多条候选（跨分类/交易所）不合并、不静默选一条：每条都有唯一 `candidate_id`、
  `selectable=false` 和 `ambiguity` 提示；`candidate_id = symbol:type:exchange`。
- 响应保留 `items/source/status/source_count`；item 含 `symbol/name/directory_asset_type/
  directory_exchange/currency/mic/candidate_id/selectable/directory_reference_status/
  listing_verified=false`；metadata 仅返回 `source/source_commit/repository_commit_at/
  source_retrieved_at/source_as_of/data_basis='directory_reference'/limitations`。

**`backend/marketpilot/market_completion.py`（仅 symbol_search 路由与所需 import）**

- `GET /api/symbol-search` 保持 `q` 2–100、最多 12 条；`await asyncio.to_thread(...search...)`，
  传入 `COMPANY_NAMES` 与 `ALIASES` 的本地别名；为 item 补本地 `asset_type=profile(symbol)['asset_type']`
  与 `identity_state`（未知保持 `unknown/unconfirmed`，目录分类单独展示）。不调用
  Service/热力图/行情/Store/任务/模型；目录失败直接返回 `unavailable`，无联网回退。

**`frontend/src/components/WatchTools.tsx`（仅名称搜索结果/来源/空状态呈现）**

- 保留 400ms debounce、`useApi('/symbol-search?q=...', 60000)`、长度 ≥ 2 与分组逻辑。
- 结果展示名称、代码、目录分类（股票/ETF · 目录参考）与原始目录交易所码；始终显示
  “离线目录参考，交易状态未核验”，源版本只称“仓库提交 <sha12>”。
- `selectable=false` 按钮 `disabled` 且不调用 `onAdd`；未知身份显示“本地身份未确认”；
  `unavailable` 与空结果文案分别说明可直接输入代码；源字符串按 React 文本渲染，无
  `dangerouslySetInnerHTML`；不自动添加候选、不切换分组。

**测试与检查**

- `tests/test_security_directory.py`（新）：有效 fixture/hash、缺失/坏 JSON/schema/commit/count/
  hash/root/非法字段/重复键/超限/来源时点类型、并发首载仅一次读、精确与前缀排序、中文别名、
  空白大小写、12 条上限、歧义不可选、响应副本不可改缓存、真实固定数据 AAPL/BABA/VTI/SPY/TSLL、
  HTTP 路由 patch service 为 forbidden + 禁 socket 仍成功、q 边界 422、VTI 本地身份仍 unknown、
  目录损坏明确 unavailable。
- `scripts/check_security_directory.cjs`（新）：用本地 TypeScript 转译真实 `WatchTools.tsx`，
  stub React/useApi/FormFields，驱动真实状态变化，验证目录提示、unknown 与目录分类区分、
  歧义 disabled/不 `onAdd`、正常点击仅一次、未自动添加、空/不可用文案不同、分组逻辑保持。

## 验证记录（实际执行）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 后端测试 | `.venv/bin/python -m pytest tests/test_security_directory.py tests/test_market_completion.py tests/test_research_preflight.py -q` | `46 passed`，exit 0（日志 `/tmp/mp-security-directory-tests.log`） |
| TSX 交互检查 | `node scripts/check_security_directory.cjs` | `check_security_directory: all assertions passed`，exit 0 |
| 前端构建 | `npm --prefix frontend run build` | `✓ built in 2.03s`，exit 0（日志 `/tmp/mp-security-directory-build.log`） |

DSH阶段未执行全量、部署与浏览器；Codex最终验收见下节。

## 检查点

- 已完成：离线目录模块、路由切换、WatchTools 呈现、测试、TSX 检查、文档；三组验证均通过。
- DSH终态：达到30步检查点后以error停止，并非正常完成；前述相关检查结果已留证。Codex独立修正并完成本批上线，见下节。

## 限制与未决

- 目录为美国交易所分片参考，非完整证券主数据；`delisted=False` 不证明当前可交易。
- 目录币种/分类/交易所不替代行情确认、发行人报告币种或实时权限；`source_as_of=null`，
  不推断任何证券记录有效日期。
- 真实导出当前无同代码多候选；歧义逻辑仅由合成 fixture 覆盖，若未来导出出现冲突，
  需人工核对后再加入。
- 目录更新需替换固定 JSON 并同步 metadata（commit、counts、records_sha256），无自动下载。

## 改动文件

1. `backend/marketpilot/security_directory.py`（新）
2. `backend/marketpilot/market_completion.py`（仅 symbol_search 路由与 import）
3. `frontend/src/components/WatchTools.tsx`（仅名称搜索结果/来源/空状态）
4. `tests/test_security_directory.py`（新）
5. `scripts/check_security_directory.cjs`（新）
6. `docs/SECURITY_DIRECTORY_20261020.md`（新，本文件）

回滚：还原 2/3 两处改动并移除 1/4/5/6 即可；数据 JSON 与许可文件保持不动。


## Codex独立修正与最终验收

独立构造5个反例先得到5 failed：读取函数先read_bytes再判8MiB，无法真正限量；snapshot浅拷贝会泄漏内部limitations列表；校验器允许11–15字符代码而当前代码输入只接受至多10字符；v1元数据可填自造source_as_of；一行计数True可冒充整数1。现改为read(MAX_BYTES+1)、快照深拷贝、统一10字符、强制未知source_as_of=null与严格整数计数。补上新页面遇到旧版热力图回执时的data_basis检查，不把旧源标成目录参考。没有放宽实际校验。

相关65项通过，最终全量 **937 passed，40.79秒**（23条既有lxml弃用提示）；实际TSX检查及客户端请求检查通过。新回执校验曾暴露一个旧fixture缺data_basis，已按真实unavailable回执格式修正；旧版回执现在单独覆盖。最终生产构建通过（2.13秒）。后续仅UI布局与说明变化，未无理由重复后端全量。

实机看到12条长名称会拉高整个侧栏，Codex新增局部watchTools.css及结果容器：桌面280px、手机300px内部滚动；代码/名称/来源层次、两行视觉截断与完整名称title、键盘焦点和12条上限提示。真实1280px文档宽1280，390px文档宽390；桌面结果内容高1419px但容器280px，手机VTI结果内容345px/容器300px。没有页面横向溢出，自选仍4只；中文“英伟达”→NVDA、VTI精确结果、无结果状态及控制台0错误已核验。正常添加/歧义不可点击由真实转译TSX离线驱动，不在生产修改用户自选。临时QA页已关闭、视口已恢复。

已用既有marketpilot_local.py托管重载。生产查询Vanguard返回12个候选（BIV、BLV、BND等），热查询10次中位 **2.715ms**；目录12195行但单次响应最多12条，不下载整个JSON到浏览器。修改前Vanguard首次约4015.896ms，来源Nasdaq Stock Screener的5432行热力图，仅匹配AVD；BABA后续暖查询28.386ms。两组缓存条件与数据覆盖不同，不能据此宣称整站固定提速比例。新实现的无网络路径由HTTP测试阻断socket及service()仍能成功证明。

生产探测最初因错误假设“现有中文别名包括阿里巴巴”而中断，未保留首次目录加载HTTP耗时；没有把后续暖查询冒充冷启动。修正后确认Alibaba/BABA可检索，“阿里巴巴”未匹配；中文仅覆盖已存在本地别名，不宣称全目录已中文化。VTI目录分类ETF，但profile仍unknown/unconfirmed；未自动补公司财务模板。

Codex补充security_directory数据能力记录（partial、本地只读、无密钥/网络、来源时点未知），没有升级证券身份或权限。新数据由Codex已审核公开分片导出，不安装FinanceDatabase包或其MCP。源目录与固定版本定位见[上游说明](https://github.com/JerBouma/FinanceDatabase)，MIT原文已保留；仓库提交日期不冒充记录更新时间。

重载与浏览器后：32份历史payload、30个原归档哈希保持，无新增归档；业务用量15、任务16/active0、归档操作0；预算仍未配置，自动标志true/effective budget_paused保持。其余20个已记录的已有代码/数据/来源文件hash与之前交付一致。没有付费业务模型、真实交易、修改账号、推送或发布。



## 本地重建

构建器scripts/build_finance_directory.py只处理已审核的本地输入，不下载、不执行远程代码；需要source-profile.json和raw/中的13个固定分片及LICENSE，先dry-run，再原子输出JSON和MIT许可。当前固定commit在脚本中，更新源应先重新核验版本、字段、退市标志与筛选规则，再更新固定版本、测试和文档；替换目录后需重启服务以加载新快照。source_as_of仍未知，不自动排程更新。

```bash
.venv/bin/python scripts/build_finance_directory.py \
  --source-dir /path/to/reviewed-financedatabase-source \
  --output backend/marketpilot/reference/finance_directory.json --dry-run
```

通过后去掉--dry-run生成。缺源、hash不符、文件集合或schema不一致会停止，保留已有目录。该目录只覆盖本次美国交易所分片和兼容代码，不能替代完整证券主数据、实时上市状态、财报/SEC/PIT/DCF。
