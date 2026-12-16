"""Async parent runner and validation for the isolated DOCX excerpt worker.

One ``extract_public_docx`` call spawns one short-lived, isolated child through
the shared :mod:`marketpilot.document_process` runner.  This module performs the
bounded input guards, strict receipt validation, and the pure ``docx_passages``
excerpt helper.  It never imports an XML or ZIP parser: only the child parses
the package.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re

from .document_process import DocumentProcessError, run_document_process

DOCX_MAX_BYTES = 8 * 1024 * 1024
DOCX_TEXT_LIMIT = 16000
DOCX_MIN_TEXT = 100
DOCX_MAX_BLOCKS = 2000
DOCX_MAX_OUTPUT = 256 * 1024
DOCX_TIMEOUT_SECONDS = 3.0
DOCX_PASSAGE_LIMIT = 1200

DOCX_READ_ERROR_CODES = frozenset(
    {
        "docx_invalid",
        "docx_unsupported",
        "docx_no_text",
        "docx_timeout",
        "docx_resource_limit",
        "docx_worker_unavailable",
        "docx_output_invalid",
        "oversize",
    }
)
_WORKER_FAILURE_CODES = frozenset(
    {
        "docx_invalid",
        "docx_unsupported",
        "docx_no_text",
        "docx_resource_limit",
        "docx_output_invalid",
        "docx_worker_unavailable",
        "oversize",
    }
)
_SUCCESS_KEYS = frozenset(
    {
        "ok",
        "text",
        "text_sha256",
        "docx_block_count",
        "docx_blocks_examined",
        "docx_text_blocks",
        "docx_selection_mode",
        "docx_truncated",
    }
)
_SELECTION_MODES = frozenset({"financial_sections", "document_start"})
_FOCUS_VALUES = frozenset({"financial", "start"})
_WORKER_FILENAME = "docx_worker.py"
_WORKER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), _WORKER_FILENAME)
_MARKER_RE = re.compile(r"\[DOCX b(\d+)(?: r(\d+))?\]")
_PROCESS_ERROR_MAP = {
    "timeout": "docx_timeout",
    "unavailable": "docx_worker_unavailable",
    "output_invalid": "docx_output_invalid",
    "resource_limit": "docx_resource_limit",
}


class DOCXReadError(Exception):
    """Fixed-code DOCX read failure; never carries child output or exception text."""

    def __init__(self, code: str) -> None:
        self.code = code if code in DOCX_READ_ERROR_CODES else "docx_invalid"
        super().__init__(self.code)


def _raise_failure(payload: dict) -> None:
    if set(payload) != {"ok", "code"} or payload.get("ok") is not False:
        raise DOCXReadError("docx_output_invalid")
    code = payload.get("code")
    if not isinstance(code, str) or code not in _WORKER_FAILURE_CODES:
        raise DOCXReadError("docx_output_invalid")
    raise DOCXReadError(code)


def validate_docx_result(payload: dict) -> dict:
    if set(payload) != _SUCCESS_KEYS or payload.get("ok") is not True:
        raise DOCXReadError("docx_output_invalid")
    text = payload.get("text")
    if (
        not isinstance(text, str)
        or len(text) > DOCX_TEXT_LIMIT
        or len(_MARKER_RE.sub("", text).strip()) < DOCX_MIN_TEXT
    ):
        raise DOCXReadError("docx_output_invalid")
    digest = payload.get("text_sha256")
    if not isinstance(digest, str) or digest != hashlib.sha256(text.encode("utf-8")).hexdigest():
        raise DOCXReadError("docx_output_invalid")
    total = payload.get("docx_block_count")
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        raise DOCXReadError("docx_output_invalid")
    examined = payload.get("docx_blocks_examined")
    if (
        isinstance(examined, bool)
        or not isinstance(examined, int)
        or not 1 <= examined <= DOCX_MAX_BLOCKS
        or examined > total
    ):
        raise DOCXReadError("docx_output_invalid")
    raw_blocks = payload.get("docx_text_blocks")
    if not isinstance(raw_blocks, list) or not raw_blocks:
        raise DOCXReadError("docx_output_invalid")
    blocks: list[int] = []
    for block in raw_blocks:
        if isinstance(block, bool) or not isinstance(block, int) or not 1 <= block <= examined:
            raise DOCXReadError("docx_output_invalid")
        if blocks and block <= blocks[-1]:
            raise DOCXReadError("docx_output_invalid")
        blocks.append(block)
    if payload.get("docx_selection_mode") not in _SELECTION_MODES:
        raise DOCXReadError("docx_output_invalid")
    truncated = payload.get("docx_truncated")
    if not isinstance(truncated, bool) or (examined < total and not truncated):
        raise DOCXReadError("docx_output_invalid")
    markers = [(int(block), row) for block, row in _MARKER_RE.findall(text)]
    if not markers or set(block for block, _ in markers) != set(blocks):
        raise DOCXReadError("docx_output_invalid")
    if [block for block, _ in markers] != sorted(block for block, _ in markers):
        raise DOCXReadError("docx_output_invalid")
    return {
        "text": text,
        "text_sha256": digest,
        "docx_block_count": total,
        "docx_blocks_examined": examined,
        "docx_text_blocks": blocks,
        "docx_selection_mode": payload["docx_selection_mode"],
        "docx_truncated": truncated,
    }


async def extract_public_docx(
    raw: bytes, *, focus: str = "financial", timeout: float = DOCX_TIMEOUT_SECONDS
) -> dict:
    """Extract one bounded financial excerpt from a public DOCX package."""
    if not isinstance(raw, bytes):
        raise DOCXReadError("docx_invalid")
    if len(raw) > DOCX_MAX_BYTES:
        raise DOCXReadError("oversize")
    if not raw.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        raise DOCXReadError("docx_unsupported")
    if focus not in _FOCUS_VALUES:
        raise ValueError("focus must be 'financial' or 'start'")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive number")

    worker = _WORKER_PATH
    try:
        payload = await run_document_process(
            raw,
            worker,
            timeout=timeout,
            max_output=DOCX_MAX_OUTPUT,
            worker_args=(focus,),
        )
    except DocumentProcessError as exc:
        raise DOCXReadError(_PROCESS_ERROR_MAP[exc.code]) from None

    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise DOCXReadError("docx_output_invalid") from None
    if not isinstance(parsed, dict):
        raise DOCXReadError("docx_output_invalid")
    if parsed.get("ok") is False:
        _raise_failure(parsed)
    if parsed.get("ok") is not True:
        raise DOCXReadError("docx_output_invalid")
    return validate_docx_result(parsed)


def valid_docx_document(document) -> bool:
    """Validate bounded cached DOCX excerpt metadata without importing the parser."""
    if not isinstance(document, dict):
        return False
    payload = {key: document.get(key) for key in _SUCCESS_KEYS if key != "ok"}
    try:
        validate_docx_result({"ok": True, **payload})
    except DOCXReadError:
        return False
    return True


def docx_passages(text: str, terms, limit: int = DOCX_PASSAGE_LIMIT) -> str:
    """Select anchored lines around matching financial table blocks.

    For every matching table block, keep the nearest preceding paragraph heading
    plus the first three non-empty table lines (units/year context) and every
    matching row, in original order.  Paragraph matches keep their own lines.
    Falls back to the first ``limit`` characters; never returns unanchored or
    invented context.
    """
    if not isinstance(text, str) or not text:
        return ""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive integer")
    fallback = text[:limit]
    if isinstance(terms, str):
        raw_terms = [terms]
    elif isinstance(terms, (list, tuple, set, frozenset)):
        raw_terms = list(terms)
    else:
        raise ValueError("terms must be a string or an iterable of strings")
    needles: list[str] = []
    for term in raw_terms:
        if not isinstance(term, str):
            raise ValueError("terms must be strings")
        value = " ".join(term.upper().split())
        if value:
            needles.append(value)
    if not needles:
        return fallback

    groups: list[dict] = []
    current: dict | None = None
    for index, line in enumerate(text.splitlines()):
        match = _MARKER_RE.match(line)
        if not match:
            current = None
            continue
        block_id = int(match.group(1))
        is_table_row = match.group(2) is not None
        if current is None or current["id"] != block_id:
            current = {"id": block_id, "lines": [], "table": is_table_row}
            groups.append(current)
        current["lines"].append((index, line))
        current["table"] = current["table"] or is_table_row

    chosen: set[int] = {index for index, line in enumerate(text.splitlines())
                        if not _MARKER_RE.match(line) and any(needle in line.upper() for needle in needles)}
    for position, group in enumerate(groups):
        upper_lines = [line.upper() for _, line in group["lines"]]
        matching = [offset for offset, upper in enumerate(upper_lines) if any(needle in upper for needle in needles)]
        if not matching:
            continue
        if group["table"]:
            heading = None
            for previous in reversed(groups[:position]):
                if not previous["table"] and previous["lines"]:
                    heading = previous["lines"][-1]
                    break
            if heading is not None:
                chosen.add(heading[0])
            chosen.update(index for index, _ in group["lines"][:3])
        chosen.update(group["lines"][offset][0] for offset in matching)

    if not chosen:
        return fallback
    lines = text.splitlines()
    return "\n".join(lines[index] for index in sorted(chosen))[:limit]
