# DOCX 财报片段解析器与共享进程 runner（2026-10-23）

## DSH 检查点状态（历史，最终验收见文末）

检查点：实现已落盘，定向测试待跑（`tests/test_pdf_documents.py` + `tests/test_docx_documents.py`）。本批不接入 NI/API/传输/前端/存储，未跑全量、未联网、未读写生产库。

## 改动路径（仅 6 个）

| 路径 | 类型 | 说明 |
| --- | --- | --- |
| `backend/marketpilot/document_process.py` | 新增 | 通用有界异步子进程 runner |
| `backend/marketpilot/pdf_documents.py` | 修改 | PDF 编排改走共享 runner，公开契约不变 |
| `backend/marketpilot/docx_worker.py` | 新增 | 独立 `-I` 子进程 DOCX 解析器 |
| `backend/marketpilot/docx_documents.py` | 新增 | DOCX 父进程校验 + `docx_passages` |
| `tests/test_docx_documents.py` | 新增 | 定向测试（ZIP/XML 全部在 pytest 内生成） |
| `docs/DOCX_PARSER_20261023.md` | 新增 | 本文件 |

## 共享 runner 契约

`run_document_process(raw, worker_path, *, timeout=3.0, max_output=256KiB, worker_args=()) -> bytes`

- 绝对 `sys.executable -I <absolute worker> [fixed argv]`；仅 locale/TZ 环境；cwd 为 worker 目录；`stdin/stdout=PIPE`、`stderr=DEVNULL`、`shell=False`。
- 截止时间覆盖 spawn 与交换；超时/取消/重复取消/输出超限均 kill + wait 回收；成功子进程同样 wait。
- 固定错误码 `timeout` / `unavailable` / `output_invalid` / `resource_limit`；后者仅表示非零退出（限额**或**异常退出，不声称具体原因）。
- 只返回不透明字节；JSON/业务校验留在各父进程。

## DOCX 契约

- 输入：签名 `PK`、≤8 MiB；ZIP ≤1000 项、声明展开 ≤32 MiB、`word/document.xml` ≤8 MiB、`[Content_Types].xml` ≤128 KiB；拒绝加密、重复部件名、路径穿越、绝对路径、宏（`vbaProject.bin` / macroEnabled 主类型）、坏 CRC、超限；不 `extractall`。
- 只读 `word/document.xml`；`defusedxml` 拒绝 DTD/实体；主命名空间仅 Word 2006/transitional；忽略 `sectPr`。
- 正文块 = body 直属 `w:p`/`w:tbl`；段落锚点 `[DOCX bN] text`，表格行锚点 `[DOCX bN rM] cell1 | cell2`（`w:t` 原序，不做财务计算/合并单元格推断）。
- `focus=financial`：精确标题匹配 → 后 8 个合格块内首个表格 → 标题至表格 + 其后 2 个非空段落；否则 `document_start`。最多扫描 2000 块。
- 输出 7 字段：`text`(≤16000)、`text_sha256`、`docx_block_count`、`docx_blocks_examined`、`docx_text_blocks`、`docx_selection_mode`、`docx_truncated`；父进程严格校验键集、纯文本≥100、摘要、计数、块序号与文字锚点一致。
- 不声称页码、完整覆盖、OCR 或表格数值准确性。

## 已知范围

- 仅支持常规 `word/document.xml` 部件布局。
- 页眉/页脚/脚注/尾注/图片/附件/外部关系一律不读取、不执行。
- 微软 2025 官方样本仅作为验收示例（1,044,155 bytes、7,048,698 bytes 主 XML、金融段落位于 482..502），未在本批测试中读取。

## 验证结果

待补：定向测试实际输出（PDF 旧基线 28 passed；DOCX 新增用例）。


## Codex 独立最终验收

DSH 会话在28步检查点停止，已落盘代码并非整项正常结束。定向先53项通过，独立三反例暴露裸DTD、多段单元格空白和用户补充丢失，修复后56项通过。真实Microsoft样本解析418.173ms，选16块/11508字符，扫描1016块，含三张报表及原年份/单位；明确截断，不等于完整年报。后续API、前端及全量1418项验收见 [总记录](DOCX_LINK_IMPORT_20261023.md)，以上“待跑/未接入”为原批检查点描述。
