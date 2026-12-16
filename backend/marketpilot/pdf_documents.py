"""Async parent runner for the isolated PDF text-layer worker.

One ``extract_public_pdf`` call spawns one short-lived child process through the
shared :mod:`marketpilot.document_process` runner, so it maps one-to-one onto an
existing future/network fetch slot.  No global pool, no thread-based parser, and
no duplicate process orchestration here.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re

from .document_process import DocumentProcessError, run_document_process

PDF_MAX_BYTES = 8 * 1024 * 1024
PDF_MAX_PAGES = 30
PDF_TEXT_LIMIT = 16000
PDF_MIN_TEXT = 100
PDF_MAX_OUTPUT = 256 * 1024
PDF_TIMEOUT_SECONDS = 3.0

PDF_READ_ERROR_CODES = frozenset(
    {
        "pdf_invalid",
        "pdf_encrypted",
        "pdf_no_text",
        "pdf_timeout",
        "pdf_resource_limit",
        "pdf_worker_unavailable",
        "pdf_output_invalid",
        "oversize",
    }
)
_WORKER_FAILURE_CODES = frozenset(
    {"pdf_invalid", "pdf_encrypted", "pdf_no_text", "pdf_resource_limit", "oversize", "pdf_worker_unavailable", "pdf_output_invalid"}
)
_SUCCESS_KEYS = frozenset(
    {
        "ok",
        "text",
        "text_sha256",
        "pdf_page_count",
        "pdf_pages_examined",
        "pdf_text_pages",
        "pdf_truncated",
    }
)
_WORKER_FILENAME = "pdf_worker.py"
_WORKER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), _WORKER_FILENAME)
_MARKER_RE = re.compile(r"\[PDF p\.(\d+)\]")
_PROCESS_ERROR_MAP = {
    "timeout": "pdf_timeout",
    "unavailable": "pdf_worker_unavailable",
    "output_invalid": "pdf_output_invalid",
    "resource_limit": "pdf_resource_limit",
}


class PDFReadError(Exception):
    """Fixed-code PDF read failure; never carries child output or exception text."""

    def __init__(self, code: str) -> None:
        self.code = code if code in PDF_READ_ERROR_CODES else "pdf_invalid"
        super().__init__(self.code)


def _raise_failure(payload: dict) -> None:
    if set(payload) != {"ok", "code"} or payload.get("ok") is not False:
        raise PDFReadError("pdf_output_invalid")
    code = payload.get("code")
    if not isinstance(code, str) or code not in _WORKER_FAILURE_CODES:
        raise PDFReadError("pdf_output_invalid")
    raise PDFReadError(code)


def validate_pdf_result(payload: dict) -> dict:
    if set(payload) != _SUCCESS_KEYS or payload.get("ok") is not True:
        raise PDFReadError("pdf_output_invalid")
    text = payload.get("text")
    if (not isinstance(text, str) or len(text) > PDF_TEXT_LIMIT
            or len(_MARKER_RE.sub('', text).strip()) < PDF_MIN_TEXT):
        raise PDFReadError("pdf_output_invalid")
    digest = payload.get("text_sha256")
    if not isinstance(digest, str) or digest != hashlib.sha256(text.encode("utf-8")).hexdigest():
        raise PDFReadError("pdf_output_invalid")
    total = payload.get("pdf_page_count")
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        raise PDFReadError("pdf_output_invalid")
    examined = payload.get("pdf_pages_examined")
    if (
        isinstance(examined, bool)
        or not isinstance(examined, int)
        or not 1 <= examined <= PDF_MAX_PAGES
        or examined > total
    ):
        raise PDFReadError("pdf_output_invalid")
    raw_pages = payload.get("pdf_text_pages")
    if not isinstance(raw_pages, list):
        raise PDFReadError("pdf_output_invalid")
    pages: list[int] = []
    for page in raw_pages:
        if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= examined:
            raise PDFReadError("pdf_output_invalid")
        if page in pages:
            raise PDFReadError("pdf_output_invalid")
        pages.append(page)
    if not pages or pages != sorted(pages):
        raise PDFReadError("pdf_output_invalid")
    truncated = payload.get("pdf_truncated")
    if not isinstance(truncated, bool) or (examined < total and not truncated):
        raise PDFReadError("pdf_output_invalid")
    markers = [int(value) for value in _MARKER_RE.findall(text)]
    if markers != pages:
        raise PDFReadError("pdf_output_invalid")
    return {
        "text": text,
        "text_sha256": digest,
        "pdf_page_count": total,
        "pdf_pages_examined": examined,
        "pdf_text_pages": pages,
        "pdf_truncated": truncated,
    }


async def extract_public_pdf(raw: bytes, *, timeout: float = PDF_TIMEOUT_SECONDS) -> dict:
    """Extract the text layer of one public PDF through an isolated child process."""
    if not isinstance(raw, bytes):
        raise PDFReadError("pdf_invalid")
    if len(raw) > PDF_MAX_BYTES:
        raise PDFReadError("oversize")
    if len(raw) < 5 or not raw.startswith(b"%PDF-"):
        raise PDFReadError("pdf_invalid")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive number")

    worker = _WORKER_PATH
    try:
        payload = await run_document_process(raw, worker, timeout=timeout, max_output=PDF_MAX_OUTPUT)
    except DocumentProcessError as exc:
        raise PDFReadError(_PROCESS_ERROR_MAP[exc.code]) from None

    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise PDFReadError("pdf_output_invalid") from None
    if not isinstance(parsed, dict):
        raise PDFReadError("pdf_output_invalid")
    if parsed.get("ok") is False:
        _raise_failure(parsed)
    if parsed.get("ok") is not True:
        raise PDFReadError("pdf_output_invalid")
    return validate_pdf_result(parsed)


def valid_pdf_document(document) -> bool:
    """Validate bounded cached PDF text/coverage without importing the parser."""
    if not isinstance(document, dict):
        return False
    payload = {key: document.get(key) for key in _SUCCESS_KEYS if key != 'ok'}
    try:
        validate_pdf_result({'ok': True, **payload})
    except PDFReadError:
        return False
    return True
