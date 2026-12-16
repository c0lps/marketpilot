# 跨日待核费用诊断与非阻塞读取

2026-10-26独立验收与部署完成，新增记录见末节；以下保留DSH原实施与自检事实。

本批只做本机保守台账的可核验诊断与读取路径：不调用真实模型、不联网、不改预算、
不清 `needs_review`、不重启服务。金额与「待核」都仍是本机估算，不是平台账单。

## 问题（已复现，非推测）

旧 `LLMBudget.status()` 先在独立事务读 `_policy()`，再开第二个事务读当日 totals 和
`day=` 当日最近 50 行，`pending_unknown_charges` 只是这 50 行里
`uncertain/over_reserved` 的过滤结果。真实临时 SQLite 复现两种翻车：

1. 昨日 `uncertain` + 今日 51 条 `settled`：昨日记录不在当日窗口，待核列表为空，
   但 `needs_review=true`；
2. 今日较早的 pending 被今日最近 50 条挤出窗口：同样 `needs_review=true`、
   待核列表为空。

因此“待核记录 0 条”可能只是窗口副作用，不是没有待核费用。

## 改动

- `backend/marketpilot/llm_budget.py`
  - `status()` 改为单个 `_tx()` 事务：policy、当日 totals、当日最近 50 行、全日期
    pending 一起读，快照一致，只读不写（不改 ledger/config/日额/`needs_review`）。
  - `pending_unknown_charges` 独立查询全日期 `status in ('uncertain','over_reserved')`，
    `ORDER BY created DESC, id DESC`，上限 50；新增 `pending_unknown_count`
    （独立 `COUNT(*)`，不受 LIMIT 影响）、`pending_unknown_limit=50`、
    `pending_unknown_truncated`。
  - 诊断行字段：`id/day/status/model/purpose/reserved_cny/settled_cny/created/reason_code`。
    `detail` 只经安全解析取白名单 reason（`request_not_ok`、`usage_missing`、
    `usage_invalid`、`usage_inconsistent`、`usage_incomplete_cache`、`unknown_model`、
    `exceeded_reservation`），坏 JSON/未知 reason 统一 `unknown`，原始 detail 与异常
    文本不外传。金额缺失/非法返回 `null`（不是 0），真实 0 保留 `0.000000`。
  - `recent` 仍为当日最近 50 行，原字段保留（新增 `day`）；reserve/settle/release/
    `set_daily_limit` 算法未动，无 schema/索引迁移。
- `backend/marketpilot/app.py`
  - 仅 `GET /api/llm-usage` 的 `budget` 与 `GET /api/llm-budget` 改成
    `await asyncio.to_thread(_budget_status)`；`_budget_status` 仍同步，响应结构不变，
    POST/预算策略未动，GET 不产生任何写入。
- `frontend/src/lib/llmBudget.ts`（新，纯展示辅助）
  - `amountText`：空串/空白/null/bool/NaN/Infinity/非法文本→`—`，真实 0→`¥0.00`；
  - `beijingTime`：仅接受 epoch 秒，转 ms 后按 Asia/Shanghai 显示含年份的
    `YYYY-MM-DD HH:mm:ss 北京`；缺时点/毫秒值/非法→`—`，不使用抓取时间；
  - `reasonText`/`statusText` 白名单映射，其余回退“未知原因”/`—`；
  - `pendingMeta`：按全局 `pending_unknown_count` 输出“展示 N / 共 M 条”和截断标记，
    不修改入参。
- `frontend/src/components/LLMBudget.tsx`
  - 指标区分“当日已计 / 当日保守未知 / 未结预留”，另设“所有日期待核记录”区，
    显示本机请求 ID（非供应商 request-id）、北京时间、账本日、模型、用途、状态、
    保守预留、本机记录金额、中文原因；超限提示“共 M 条，仅列出最近 50 条”。
  - `needs_review` 时按钮文案为“按保守记账保存日金额”，并说明保存只表示接受保守
    记账、允许按日额恢复请求，不表示已核实平台账单、不改写历史条目；明确本面板仅
    显示 MarketPilot 服务当前台账，不合并 DSH/其他工具/隔离实验账本。
  - 保留原保存按钮与手动输入，无弹窗、无自动 POST、无自动清 `needs_review`。
- `frontend/src/components/llmBudget.css`（新）：待核表格横向滚动、长 ID/原因换行，
  窄屏收紧列宽，不撑破页面。
- `tests/test_llm_budget_review.py`（新，8 项）：真实临时 SQLite 覆盖昨日 uncertain、
  今日 pending 被 50 条挤出、>50 条（返回 50 / count 63 / truncated 真）、over_reserved、
  坏 detail 与敏感 marker 不外泄、金额真 0 与缺失、单事务且只读、原 recent 与当日
  totals 保留；并用真实线程阻塞 `status()` 验证两个 GET 期间 asyncio 心跳仍推进
  （`threading.Event` 控制 + 看门狗释放，防死锁；不是 mock `to_thread`）。
- `scripts/check_llm_budget_review.cjs`（新）
  - 默认：用项目 `typescript` transpile + `vm` 跑纯 helper 断言（金额边界、北京跨日、
    原因回退、全局计数/截断、入参不可变）；
  - `--serve`：用已有 `frontend/node_modules/esbuild` 把真实 `LLMBudget.tsx` 打成
    IIFE bundle（只写 `os.tmpdir()`），在 `127.0.0.1:0` 起隔离合成页并打印实际 URL；
    `GET /api/llm-budget` 返回标明合成的跨日/超 50/长 ID/坏 detail 夹具，
    `POST /api/llm-budget` 一律 409 拒绝并计数，`GET /__counts` 可读计数。
    页面顶部明确“合成验收，非生产账本”。

## 本机验收（实际执行，未隐藏退出码）

```bash
# 相关后端测试（含既有 llm 取消/验收用例）
.venv/bin/python -m pytest tests/test_llm_budget_review.py tests/test_llm_cancellation.py \
  tests/test_intelligence_acceptance.py tests/test_review_fixes.py -q
# → 79 passed in 1.85s（含本批新增 8 项；首轮一处期望金额算错，修正后复跑通过）

# 全后端
.venv/bin/python -m pytest tests -q
# → 1951 passed, 35 warnings in 58.47s（exit 0；旧 1943 + 新 8）

# 前端 helper 确定性检查
node scripts/check_llm_budget_review.cjs
# → PASS: 金额（真0/空/空白/布尔/NaN/Infinity）、北京跨日时间、原因枚举回退、全局计数与截断、输入不可变

# 前端构建（tsc -b + vite + 发布脚本）
npm --prefix frontend run build
# → ✓ built in 2.99s，exit 0；dist 产出 LLMBudget-*.js/.css
```

## 未做 / 边界

- 未启动合成页 `--serve`（按要求留给 Codex），未启动或重启 8787 真实服务；
  未截图桌面/390px。Codex 可用 `node scripts/check_llm_budget_review.cjs --serve`
  取实际 URL 验收合成页，再对照真实 8787 页面。
- 未产生真实模型调用或平台账单核对；余额/账单以平台为准，本台账只是本地估算。
- 未修改任何日预算、`needs_review`、生产 `data/`、隔离实验账本或历史证据；
  合成夹具全部在内存，临时 bundle 在 `os.tmpdir()`。
- 前端构建按项目要求重建了 `frontend/dist`（构建产物，非源码）。

## 2026-10-26独立验收与部署

DSH在30步检查点结束，交齐8个目标文件并实跑全后端1951项/前端构建；并非正常最终回复。Codex核对实际工具输出与源码范围，后端仅status诊断和两个GET接线改动；再次运行新增8项测试通过，并用“昨日uncertain+今日101条新记录”验证仍显示该项、总数1、recent50且原ledger不改。

真实浏览器发现合成脚本只打包未createRoot挂载，初页为空；Codex小修挂载真实组件并从已构建dist提供同版公共样式。另修缺失/不完整pending计数被说成0、超预留文案被称实际金额、窄屏ID列被压成逐字竖排。纯helper检查和最终前端构建通过。1280px合成页、390px合成页及真实8787页面均检查；390px文档宽390，表格宽920在局部滚动，ID列约140px，原因可横滚读取。保存了桌面/窄屏截图。

合成页加载与展开不发POST；人工模拟填50并点保存只向隔离server产生1次POST，服务409拒绝并显示明确文案，真实预算不受影响。实际8787仅查看未填/未提交，服务预算仍configured=false、pending_count=0。通过既有launcher重载API服务并再次检查保护状态，原生产业务用量/任务/归档保持。

用户随后明确“继续调用，不用看账单”：这是对原隔离实验额度的人工重确认，Codex仅调用该隔离账本set_daily_limit(50)，解除review执行闸门。全部99条ledger逐列比较完全不变，累计保守¥0.511118、取消项¥0.034768和uncertain状态保留；不代表平台账单核实，不启用生产自动分析，不改变跨日¥50总额。

