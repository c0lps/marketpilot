# 片段范围回执展示（UI 消费已冻结后端字段）2026-10-23

## 范围

只消费后端已冻结的 `document.passage_selection` 回执，前端只做展示与校验，不重新采集、不改后端、不改存储、不增加请求、不调用模型。

本批改动 3 个路径：

- `frontend/src/components/EvidencePreview.tsx`
- `scripts/check_evidence_preview.cjs`
- `docs/PASSAGE_SELECTION_UI_20261023.md`（本文件）

## 后端冻结的回执字段（唯一契约）

研究包与免费 `evidence-preview` 的每个成功 document 可新增可选 `passage_selection`，恰好 6 个字段：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `source_text_chars` | 整数（Python Unicode 码点数） | 0..60000 |
| `returned_chars` | 整数（`len(passages)` 码点数） | 0..1200 |
| `limit_chars` | 整数 | 必须为 1200 |
| `full_text_returned` | 布尔 | `true` 时必须 `source_text_chars == returned_chars` |
| `complete_lines` | 布尔 | 行是否都来自原文整行 |
| `source_scope` | 枚举 | `saved_excerpt`（origin=`user_excerpt`）或 `extracted_text`（其它 origin） |

该字段只描述「已保存摘录 / 已提取文本」相对本次 1200 码点片段的覆盖关系，**不是**原文件总字数、**不是**原文完整覆盖、**不是**已核实。

### Unicode 码点计数（本次修复点）

后端用 Python `len()` 计数，等价于 JS `Array.from(text).length`（码点），不等价于 `text.length`（UTF-16 码元）。纯 emoji/星形平面字符（如 `🧪`）在 `text.length` 中算 2，会导致 1200 个 emoji 的合法社交媒体摘录被误判超限。

- 新增 `passageChars(text) = Array.from(text).length`。
- `validatePreviewReceipt` 的 1200 上限判断由 `document.passages.length > 1200` 改为 `passageChars(document.passages) > PASSAGE_LIMIT_CHARS`。
- PDF / DOCX 导入的 16000 字校验与其它文件不变。

## 前端实现

### 类型

```ts
export type PassageSelection={
 source_text_chars:number;returned_chars:number;limit_chars:number;
 full_text_returned:boolean;complete_lines:boolean;
 source_scope:'saved_excerpt'|'extracted_text';
};
// PreviewDocument 末尾新增可选字段
passage_selection?:PassageSelection;
```

### 纯函数 `passageSelectionValid(document): boolean`

- 缺 `passage_selection` → `true`（旧回执兼容，不拒绝旧版本）。
- 存在则严格校验：非数组对象；键集合恰好为 6 个已知字段（含原始正文字段在内的任何未知键 → 拒绝）；两个计数为安全整数且在范围内；`limit_chars===1200`；两个布尔为真布尔；`source_scope` 在枚举内；`source_text_chars>=returned_chars`；`returned_chars===Array.from(passages).length`；`full_text_returned===true` 时两计数相等；`origin==='user_excerpt'` 要求 `saved_excerpt`，否则要求 `extracted_text`。

### `validatePreviewReceipt` 接入

在既有 document 检查（归属、内容版本、无原始正文、passages 类型、PDF 页标记、1200 上限）之后追加：

```ts
if(!passageSelectionValid(document))return reject('核对回执的片段范围记录无法核验，已丢弃；未调用模型。');
```

固定中文拒绝，不打印原始 metadata；既有来源 / 版本 / 超长 / 身份校验一条未删。

### 展示文案 `passageCoverageText(document)`

固定安全文案，不拼接任何上游自由文本：

- 正常：`本次片段 {returned_chars} / 已保存摘录|已提取文本 {source_text_chars} 字符（上限 1200） · 有选段/省略，不代表完整原文件；仍待核实`
- `full_text_returned=true`：`… · 本次已返回全部保存/提取的文字，不表示完整原文件；仍待核实`（不出现“全文”“完整年报”）
- `complete_lines=false` 追加：`；存在截断行，数值需回看原文`
- 缺字段（旧回执）：`片段范围记录缺失；本次仅展示有界片段，不代表完整材料，仍待核实。`
- metadata 非法：`片段范围未能核验；本次仅展示有界片段，不代表完整材料，仍待核实。`（不回显恶意值）

### 面板位置

`status==='available'` 且存在 document 时，在正文片段 `<details>` 之前插入：

```tsx
<p className="source-note evidence-preview-range">{passageCoverageText(direct)}</p>
```

复用现有 `source-note` 样式，未新增 CSS；费用、动作、请求、草稿、选择逻辑均未改动。

## 验证

只跑两个既有的 node 检查（不跑 build，不跑全量）：

```
$ node scripts/check_evidence_preview.cjs
PASS: root preview wiring (free GET, filtered/selected IDs, single call, abort/stale isolation, paid actions intact).
PASS: pure panel (four read states, honest times, history mark, bounded escaped evidence) and receipt validation.
PASS: PDF text-layer helpers, panel coverage note and root import (one explicit GET, draft preserved, oversize/failure/stale isolated, no auto-save).
PASS: DOCX receipt helpers (block anchors, safe codes, no pages), form button, one explicit GET, busy-effect keeps DOCX, draft/oversize/stale isolated, no auto-save).
PASS: passage_selection (six bounded fields, codepoint counting 1200/1201, both scopes, full/partial, truncation, legacy) and fixed panel range note.

$ node scripts/check_news_actions.cjs
PASS: async ownership/history/fee/cache guards; social excerpts in news/deep, fee-free save only, ticker-bound drafts and late receipts.
```

新增用例覆盖（`passageChecks()`，真实 TSX + `renderToStaticMarkup`）：

1. 码点计数：1200 个 emoji 的摘录 UTF-16 长度为 2400 仍判合法并被回执校验接受；1201 个码点被拒绝。
2. 两种 scope 的文案与计数（`已保存摘录` / `已提取文本`，`上限 1200`）。
3. 部分选段（`有选段/省略，不代表完整原文件`）与全部返回（`本次已返回全部保存/提取的文字，不表示完整原文件`，且不含“全文”“完整年报”）。
4. `complete_lines=false` 追加“存在截断行”。
5. 旧回执无字段：回执仍 `ok`，面板显示“片段范围记录缺失”。
6. 18 类 malformed（原始正文字段、未知键、字符串/数组/null、缺字段、非整数、负数、越界、字符串布尔、数字布尔、未知枚举、source<returned、returned 不一致、limit≠1200、full_text 但计数不等、origin 与 scope 矛盾）：纯函数判非法、回执固定中文拒绝、面板只显示“片段范围未能核验”，payload 从不回显。
7. 既有断言（渲染惰性、六条事件、PDF/DOCX 导入、草稿保护、abort/过期隔离、无自动保存）全部保留并通过。

## 已知边界

- 前端只校验自洽性与字段集合；不重新计算 `complete_lines`（需要原文，前端不持有）。
- 旧回执（无字段）不显示字符计数，只给出“记录缺失”的固定说明，不推断任何计数。


## Codex独立最终验收

DSH到16步检查点停止，非正常完整收尾。补null/undefined/数组等非法参数反例并修复文案助手空对象异常；四组真实TSX、生产构建通过，后端冻结哈希保持。使用真实组件与临时Store回执作1280/390px布局回放，无横向溢出、控制台0错误；生产库不添加验收摘录，临时页/视口/8793服务已清理。完整部署、费用及核心批次余额时效偏差见 [总记录](PASSAGE_SELECTION_20261023.md)。
