# 公开 PDF 链接入口与覆盖面板（2026-10-21 批次）

本批只补齐“用户可点击的公开 PDF 入口”与覆盖面板，不重做已验收的后端 worker / 存储 / 传输。
后端只新增两个最小入口，前端只在既有材料草稿表单上加一个显式按钮。

## 边界（只读，不重做）

- `backend/marketpilot/pdf_documents.py`（worker）、`public_documents.py`（抓取/传输）、
  `frontend/src/lib/transport`、Store、pytest、其他 UI 组件一律只读。
- 不调用模型、不占用预算、不写生产库、不联网抓取真实样本；不 build / deploy。
- 读取结果只填入或追加到**当前材料草稿框**，明确“尚未保存、待核实”；保存仍走用户既有
  “保存摘录”显式按钮，绝不会因为读取 PDF 自动保存。

## 改动范围（6 个文件）

1. `backend/marketpilot/news_intelligence.py`
   - `_fetch_document(event, pdf_only=False)`：仅新增可选关键字；`pdf_only=True` 且
     MIME 不是 PDF 时抛 `DocumentError('unsupported_pdf')`。原 PDF/HTML 分支与 slot 归属不变。
   - 新增 `preview_public_pdf(symbol,url,title='公开PDF材料')`：临时事件（`sha256(symbol,url,title)`
     派生 id/content_hash），只调 `_fetch_document`，**不** store/get/cas/ingest。返回
     `read_only/llm_calls/task_started/storage_written` 全为固定值，`status` 仅
     `available` / `unavailable`，失败走 `failure_envelope` 固定安全码。
2. `backend/marketpilot/app.py`：新增
   `GET /api/intelligence/{symbol}/pdf-preview`（`url` Query 1..2000，`title` Query 默认
   “公开PDF材料” 1..1000），走 `serve_until_disconnect`。不改其他路由。
3. `frontend/src/components/NewsIntelligence.tsx`：材料表单内新增
   “从公开PDF提取摘录（不调用模型）”按钮，复用既有 `ActionOwner`/`beginAction`/`owns`/
   `finishAction`；`AbortController` 在股票/URL/标题/正文/卸载变化时中止；旧回执按
   owner + 捕获上下文 + 即时上下文三重校验丢弃；成功只追加到草稿（`>60000` 不截断、保留原文），
   旁边显示“已填入/追加，尚未保存，待核实；非OCR”。
4. `frontend/src/components/EvidencePreview.tsx`：`PreviewDocument` 增 4 个 PDF 字段；
   新增纯 helper `pdfMetadataValid` / `validatePdfImportReceipt` / `pdfReadMessage`；
   PDF 面板补“已检查 X/Y 个物理页”与固定限制说明。不改 CSS/布局。
5. `scripts/check_evidence_preview.cjs`：新增纯 PDF 面板与导入回执用例（合成 PDF 回执、
   `[PDF p.N]` 标记、原始读取时点），并保留既有断言与 harness。
6. 本文件（检查点/结果）。

## 验证方式

- `node scripts/check_evidence_preview.cjs`
- `node scripts/check_news_actions.cjs`
- 新路由 pytest 与独立异步根导入用例由 Codex 验收；本批不跑全量测试、不 build。

## 状态

实现与两条 node 检查结果见本文件末尾“实际结果”一节。

## Codex 独立收尾

本批在28步检查点停止，代码／脚本已落盘，原文结果章节未填；四组脚本独立通过。补测复现全页检查但文本截断被错误拒绝；现仅要求“尚未检查完全部页时必须标截断”，并允许字符截断。补上PDF正文URL／标题绑定，草稿精确上下文键、覆盖说明首帧失效，规范化请求标题同时保留用户原题名，已有文字时也填入缺失的默认题名。提取失败回执先验归属／flags再显示固定诊断，不显示原始异常。

新路由独立11项通过，包括实际sleeping子进程的HTTP断连回收；完整验证见[联合记录](PDF_EVIDENCE_20261021.md)。本批未自动保存任何生产材料，也未启动付费分析。
