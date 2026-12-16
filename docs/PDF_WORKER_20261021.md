# PDF text-layer worker (2026-10-21)

Status: implemented and verified by targeted tests; independent parser only. No
route/UI/backend integration in this batch (Codex owns later transport/NI/UI work).

## Scope

- `backend/marketpilot/pdf_worker.py` — standalone child process, stdlib + `pypdf`
  only, no MarketPilot imports, reads raw PDF from stdin, writes one bounded JSON
  object to stdout. No network, no filesystem output, no model calls, no DB writes.
- `backend/marketpilot/pdf_documents.py` — async parent runner (`extract_public_pdf`),
  fixed constants, `PDFReadError(code)` with safe enum codes.
- `tests/test_pdf_documents.py` — transport tests with fake children plus real-child
  parse tests against the synthetic fixture.
- `tests/fixtures/pdf-text-layer.pdf` — byte-identical copy of the public synthetic
  fixture (2 pages, 125.50 / 12.25 / 22.75 / 5.25). Not private material.
- Existing backend/UI/tests/deps/storage untouched. `pypdf==6.21.1` already locked.

## Fixed contract

- Constants: `PDF_MAX_BYTES=8 MiB`, `PDF_MAX_PAGES=30`, `PDF_TEXT_LIMIT=16000`,
  `PDF_MIN_TEXT=100`, `PDF_MAX_OUTPUT=256 KiB`.
- Parent input checks before spawn: non-bytes, empty/over-limit, missing `%PDF-`
  signature.
- Spawn: absolute `sys.executable`, `-I`, absolute worker path, `shell=False`,
  `stdin=PIPE`, `stdout=PIPE`, `stderr=DEVNULL`, child cwd = worker dir, env allowlist
  locale/TZ only.
- Timeout default 3.0 s wall clock. Timeout, cancellation, oversized/invalid stdout,
  and nonzero exit all kill (if running), close stdin, await reaping, and
  cancel/gather the reader before returning or re-raising.
- Worker output: `{ok:true, text, text_sha256, pdf_page_count, pdf_pages_examined,
  pdf_text_pages, pdf_truncated}` or `{ok:false, code}`.
- Parent returns only `text`, `text_sha256`, `pdf_page_count`,
  `pdf_pages_examined`, `pdf_text_pages`, `pdf_truncated`; never echoes raw
  stdout/stderr/exception text/PDF bytes.
- Worker rejects encrypted PDFs (even empty password), invalid documents, and
  image-only/blank/text-under-100-body-chars documents. Text-layer only
  (`extract_text()`), physical page markers `[PDF p.N]`, aggregate truncation to
  16000 including markers, `pdf_truncated` when page/text budget omits content.
- Worker best-effort rlimits: CPU 2/3 s, address space 768 MiB, core 0. Parent
  wall-clock timeout is mandatory regardless. macOS already carried a lower
  address-space limit, so the worker only lowers limits and never raises them.

## Result

Command: `.venv/bin/python -m pytest tests/test_pdf_documents.py -q`

```
..................                                                       [100%]
18 passed in 0.88s
```

Covered: real child parses the 2-page fixture with exact values, page markers,
digest and `pdf_truncated=False`; malformed / encrypted / blank image-only PDFs are
rejected with `pdf_invalid` / `pdf_encrypted` / `pdf_no_text`; non-bytes, oversized
and signature-less input is rejected before spawn; spawn arguments, `-I` isolation,
locale/TZ-only env and `DEVNULL` stderr are asserted; timeout and cancellation kill,
close stdin and reap the child; invalid JSON, oversized stdout, wrong digest, bool
page counts, unknown fields, marker/page mismatch and unknown failure codes map to
`pdf_output_invalid`; worker failure codes pass through; nonzero exit maps to
`pdf_resource_limit`; successful child is reaped.

## Notes / remaining

- Over-budget truncation (page count >30 or text >16000) is implemented in the
  worker but the copied fixture has only 2 short pages, so the emitted
  `pdf_truncated=True` branch is not exercised by this batch's fixture.
- Downstream integration must present this as text-layer-only with table/layout
  limitations and must not claim full document coverage.
- No full suite, build, deploy or other agent runs were performed for this batch.

## Codex 独立验收

DSH在12步正常完成。独立补测先复现5失败/18通过：截断页数被预填总预算、worker不可用错误映射、过短/伪完整回执、创建中取消、重复取消提前结束。已修正实际检查页计数、严格正文/覆盖验证、创建阶段shield与完整回收、非有限超时和JSON深度/数字边界；父进程暴露valid_pdf_document供缓存复核，仍不导入pypdf。最终27项通过，原断言保留并纠正成功stub过短的测试输入。

真实公开Fed PDF（2024-09-18、115977bytes）离线解析218.588ms，物理页4/4、文本5447字符、指纹一致。不是完整财报或布局/表格验证；BLS样本本机HTTP403如实保留，不据网页工具成功宣称后端可读。公开与合成样本首页已渲染检查。
