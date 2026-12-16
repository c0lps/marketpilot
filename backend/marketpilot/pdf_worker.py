"""Standalone PDF text-layer worker.

Spawned only by :mod:`marketpilot.pdf_documents` as an isolated child process.
Reads one raw PDF from stdin and writes exactly one bounded JSON object to stdout.
No network, no filesystem output, no MarketPilot imports, no model calls.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys

PDF_MAX_BYTES = 8 * 1024 * 1024
PDF_MAX_PAGES = 30
PDF_TEXT_LIMIT = 16000
PDF_MIN_TEXT = 100
PDF_MAX_OUTPUT = 256 * 1024

_WORKER_ERROR_CODES = frozenset(
    {
        "pdf_invalid",
        "pdf_encrypted",
        "pdf_no_text",
        "pdf_resource_limit",
        "oversize",
        "pdf_output_invalid",
        "pdf_worker_unavailable",
    }
)


class _Reject(Exception):
    """Internal rejection carrying one of the fixed public codes."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _write(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > PDF_MAX_OUTPUT:
        data = b'{"ok":false,"code":"pdf_output_invalid"}'
    try:
        stream = sys.stdout.buffer
        stream.write(data)
        stream.write(b"\n")
        stream.flush()
    except (OSError, ValueError):
        pass


def _fail(code: str) -> int:
    _write({"ok": False, "code": code if code in _WORKER_ERROR_CODES else "pdf_invalid"})
    return 0


def _apply_limits() -> None:
    """Best-effort resource caps; failures are ignored (parent enforces wall time)."""
    try:
        import resource
    except (ImportError, AttributeError):  # pragma: no cover - non-POSIX
        return
    infinity = getattr(resource, "RLIM_INFINITY", None)

    def lower(name: str, soft_target: int, hard_target: int | None = None) -> None:
        limit = getattr(resource, name, None)
        if limit is None:
            return
        try:
            current_soft, current_hard = resource.getrlimit(limit)
        except (OSError, ValueError):
            return
        new_soft = soft_target if current_soft == infinity else min(soft_target, current_soft)
        if hard_target is None:
            new_hard = current_hard
        else:
            new_hard = hard_target if current_hard == infinity else min(hard_target, current_hard)
        if new_hard != infinity:
            new_soft = min(new_soft, new_hard)
        try:
            resource.setrlimit(limit, (new_soft, new_hard))
        except (OSError, ValueError):
            return

    lower("RLIMIT_CPU", 2, 3)
    lower("RLIMIT_AS", 768 * 1024 * 1024)
    lower("RLIMIT_CORE", 0, 0)


def _extract(raw: bytes) -> dict:
    if not raw or not raw.startswith(b"%PDF-"):
        raise _Reject("pdf_invalid")
    if len(raw) > PDF_MAX_BYTES:
        raise _Reject("oversize")

    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(raw), strict=True)
        if reader.is_encrypted:
            raise _Reject("pdf_encrypted")
        page_count = len(reader.pages)
    except _Reject:
        raise
    except MemoryError:
        raise _Reject("pdf_resource_limit")
    except Exception:
        raise _Reject("pdf_invalid")

    if page_count <= 0:
        raise _Reject("pdf_invalid")

    page_budget = min(page_count, PDF_MAX_PAGES)
    examined = 0
    truncated = page_count > page_budget
    parts: list[str] = []
    text_pages: list[int] = []
    used = 0
    body_chars = 0

    for index in range(page_budget):
        page_number = index + 1
        examined = page_number
        try:
            page_text = reader.pages[index].extract_text() or ""
        except MemoryError:
            raise _Reject("pdf_resource_limit")
        except Exception:
            # Unreadable page: keep going, but never claim full coverage.
            truncated = True
            continue
        body = page_text.strip()
        if not body:
            continue
        marker = f"[PDF p.{page_number}]\n"
        remaining = PDF_TEXT_LIMIT - used
        if remaining <= len(marker):
            truncated = True
            break
        block = marker + body + "\n"
        if len(block) > remaining:
            parts.append(block[:remaining])
            text_pages.append(page_number)
            body_chars += max(0, remaining - len(marker))
            used = PDF_TEXT_LIMIT
            truncated = True
            break
        parts.append(block)
        text_pages.append(page_number)
        body_chars += len(body)
        used += len(block)

    if not parts or body_chars < PDF_MIN_TEXT:
        raise _Reject("pdf_no_text")

    text = "".join(parts)
    return {
        "ok": True,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pdf_page_count": page_count,
        "pdf_pages_examined": examined,
        "pdf_text_pages": text_pages,
        "pdf_truncated": truncated,
    }


def main() -> int:
    _apply_limits()
    try:
        import pypdf  # noqa: F401 - availability probe only
    except Exception:
        return _fail("pdf_worker_unavailable")

    try:
        raw = sys.stdin.buffer.read(PDF_MAX_BYTES + 1)
    except MemoryError:
        return _fail("pdf_resource_limit")
    except Exception:
        return _fail("pdf_invalid")

    try:
        result = _extract(raw)
    except _Reject as exc:
        return _fail(exc.code)
    except MemoryError:
        return _fail("pdf_resource_limit")
    except Exception:
        return _fail("pdf_invalid")

    _write(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
