"""Standalone DOCX excerpt worker.

Spawned only by :mod:`marketpilot.docx_documents` as an isolated child process.
Reads one raw DOCX from stdin and writes exactly one bounded JSON object to
stdout.  No network, no filesystem output, no MarketPilot imports, no model
calls.  Only the conventional ``word/document.xml`` main part is read: external
relationships, headers, footers, footnotes, images and attachments are never
opened or executed.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import zipfile

DOCX_MAX_BYTES = 8 * 1024 * 1024
DOCX_MAX_ENTRIES = 1000
DOCX_MAX_TOTAL_EXPANDED = 32 * 1024 * 1024
DOCX_MAX_MAIN_XML = 8 * 1024 * 1024
DOCX_MAX_CONTENT_TYPES = 128 * 1024
DOCX_TEXT_LIMIT = 16000
DOCX_MIN_TEXT = 100
DOCX_MAX_BLOCKS = 2000
DOCX_MAX_OUTPUT = 256 * 1024

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_MACRO_MAIN_TYPE = "application/vnd.ms-word.document.macroEnabled.main+xml"
_OLE_HEADER = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_MARKER_RE = re.compile(r"\[DOCX b\d+(?: r\d+)?\]")
_FOCUS_VALUES = frozenset({"financial", "start"})

_HEADING_RE = re.compile(
    r"^(?:CONSOLIDATED\s+)?(?:"
    r"INCOME\s+STATEMENTS?|COMPREHENSIVE\s+INCOME\s+STATEMENTS?|BALANCE\s+SHEETS?|"
    r"CASH\s+FLOWS?\s+STATEMENTS?|STOCKHOLDERS'?\s+EQUITY\s+STATEMENTS?|"
    r"STATEMENTS?\s+OF\s+(?:INCOME|OPERATIONS|CASH\s+FLOWS?|STOCKHOLDERS'?\s+EQUITY|COMPREHENSIVE\s+INCOME)"
    r")(?:\s*\(UNAUDITED\))?\s*[:.]?$"
)

try:  # pragma: no cover - availability probe, exercised by the child only
    from defusedxml import ElementTree as _ElementTree
    from defusedxml.common import DefusedXmlException
except Exception:  # pragma: no cover
    _ElementTree = None

    class DefusedXmlException(Exception):
        pass

_WORKER_ERROR_CODES = frozenset(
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


class _Reject(Exception):
    """Internal rejection carrying one of the fixed public codes."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _write(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > DOCX_MAX_OUTPUT:
        data = b'{"ok":false,"code":"docx_output_invalid"}'
    try:
        stream = sys.stdout.buffer
        stream.write(data)
        stream.write(b"\n")
        stream.flush()
    except (OSError, ValueError):
        pass


def _fail(code: str) -> int:
    _write({"ok": False, "code": code if code in _WORKER_ERROR_CODES else "docx_invalid"})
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


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _normalize_heading(text: str) -> str:
    value = (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    return _normalize(value).upper()


def _is_financial_heading(text: str) -> bool:
    if not text:
        return False
    return bool(_HEADING_RE.match(_normalize_heading(text)))


def _element_text(element) -> str:
    parts = []
    for node in element.iter():
        if node.tag in ('{' + _W + '}p', '{' + _W + '}tab', '{' + _W + '}br'):
            parts.append(' ')
        if node.tag == '{' + _W + '}t':
            parts.append(node.text or '')
    return _normalize(''.join(parts))


def _table_rows(table) -> list:
    """Direct rows only; row numbers follow direct ``w:tr`` order (1-based)."""
    tr_tag = "{" + _W + "}tr"
    tc_tag = "{" + _W + "}tc"
    rows: list = []
    for number, row in enumerate((child for child in table if child.tag == tr_tag), start=1):
        cells = [_element_text(child) for child in row if child.tag == tc_tag]
        text = " | ".join(cells).strip(" |")
        rows.append((number, text))
    return rows


def _collect_blocks(body) -> tuple:
    paragraph_tag = "{" + _W + "}p"
    table_tag = "{" + _W + "}tbl"
    total = 0
    blocks: list = []
    for child in body:
        if child.tag == paragraph_tag:
            total += 1
            if total <= DOCX_MAX_BLOCKS:
                blocks.append({"kind": "p", "text": _element_text(child)})
        elif child.tag == table_tag:
            total += 1
            if total <= DOCX_MAX_BLOCKS:
                blocks.append({"kind": "tbl", "rows": _table_rows(child)})
    return total, blocks


def _has_text(block: dict) -> bool:
    if block["kind"] == "p":
        return bool(block["text"])
    return any(text for _, text in block["rows"])


def _block_lines(block: dict, number: int) -> list:
    if block["kind"] == "p":
        if not block["text"]:
            return []
        return [f"[DOCX b{number}] {block['text']}"]
    return [
        f"[DOCX b{number} r{row}] {text}"
        for row, text in block["rows"]
        if text
    ]


def _financial_selection(blocks: list) -> set:
    selected: set = set()
    for index, block in enumerate(blocks):
        if block["kind"] != "p" or not _is_financial_heading(block["text"]):
            continue
        table_index = None
        for candidate in range(index + 1, min(index + 8, len(blocks) - 1) + 1):
            if blocks[candidate]["kind"] == "tbl":
                table_index = candidate
                break
        if table_index is None:
            continue
        selected.update(range(index, table_index + 1))
        added = 0
        cursor = table_index + 1
        while cursor < len(blocks) and added < 2:
            following = blocks[cursor]
            if following["kind"] == "tbl" or _is_financial_heading(following["text"]):
                break
            if following["text"]:
                selected.add(cursor)
                added += 1
            cursor += 1
    return selected


def _render(blocks: list, selected) -> tuple:
    parts: list = []
    emitted: set = set()
    used = 0
    cut = False
    visited = 0
    for index in selected:
        visited = index + 1
        for line in _block_lines(blocks[index], index + 1):
            line_text = line + "\n"
            remaining = DOCX_TEXT_LIMIT - used
            if remaining <= 0:
                cut = True
                break
            if len(line_text) > remaining:
                prefix_end = line.find("] ") + 2
                prefix = line[:prefix_end]
                if remaining <= len(prefix) + 4:
                    cut = True
                    break
                parts.append(prefix + line[prefix_end:][: remaining - len(prefix)])
                used = DOCX_TEXT_LIMIT
                emitted.add(index + 1)
                cut = True
                break
            parts.append(line_text)
            used += len(line_text)
            emitted.add(index + 1)
        if cut:
            break
    return "".join(parts), emitted, cut, visited


def _extract(raw: bytes, focus: str) -> dict:
    if focus not in _FOCUS_VALUES:
        raise _Reject("docx_invalid")
    if len(raw) > DOCX_MAX_BYTES:
        raise _Reject("oversize")
    if not raw.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        # OLE containers or anything non-ZIP: unsupported, never "definitely encrypted".
        raise _Reject("docx_unsupported")
    if _ElementTree is None:
        raise _Reject("docx_worker_unavailable")

    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise _Reject("docx_invalid")
    except RuntimeError:
        raise _Reject("docx_unsupported")
    except MemoryError:
        raise _Reject("docx_resource_limit")

    with archive:
        infos = archive.infolist()
        if len(infos) > DOCX_MAX_ENTRIES:
            raise _Reject("docx_resource_limit")
        by_name: dict = {}
        expanded = 0
        for info in infos:
            name = info.filename
            if not name or "\\" in name or name.startswith("/") or (len(name) >= 2 and name[1] == ":"):
                raise _Reject("docx_invalid")
            if any(part == ".." for part in name.split("/")):
                raise _Reject("docx_invalid")
            key = name.lower()
            if key in by_name:
                raise _Reject("docx_invalid")
            by_name[key] = info
            if key.endswith("vbaproject.bin"):
                raise _Reject("docx_unsupported")
            if info.flag_bits & 0x1:
                raise _Reject("docx_unsupported")
            expanded += info.file_size
            if expanded > DOCX_MAX_TOTAL_EXPANDED:
                raise _Reject("docx_resource_limit")

        content_types = by_name.get("[content_types].xml")
        document_info = by_name.get("word/document.xml")
        if content_types is None or document_info is None:
            raise _Reject("docx_unsupported")

        try:
            with archive.open(content_types) as stream:
                types_xml = stream.read(DOCX_MAX_CONTENT_TYPES + 1)
        except zipfile.BadZipFile:
            raise _Reject("docx_invalid")
        except RuntimeError:
            raise _Reject("docx_unsupported")
        except MemoryError:
            raise _Reject("docx_resource_limit")
        if len(types_xml) > DOCX_MAX_CONTENT_TYPES:
            raise _Reject("docx_resource_limit")

        try:
            types_root = _ElementTree.fromstring(types_xml, forbid_dtd=True)
        except DefusedXmlException:
            raise _Reject("docx_unsupported")
        except (SyntaxError, ValueError):
            raise _Reject("docx_invalid")

        main_type = None
        for override in types_root.iter("{" + _CT + "}Override"):
            if str(override.get("PartName", "")).lower() != "/word/document.xml":
                continue
            content_type = str(override.get("ContentType", ""))
            if content_type == _MACRO_MAIN_TYPE:
                raise _Reject("docx_unsupported")
            main_type = content_type
            if content_type == _MAIN_TYPE:
                break
        if main_type != _MAIN_TYPE:
            raise _Reject("docx_unsupported")

        if document_info.file_size > DOCX_MAX_MAIN_XML:
            raise _Reject("docx_resource_limit")
        try:
            with archive.open(document_info) as stream:
                main_xml = stream.read(DOCX_MAX_MAIN_XML + 1)
        except zipfile.BadZipFile:
            raise _Reject("docx_invalid")
        except RuntimeError:
            raise _Reject("docx_unsupported")
        except MemoryError:
            raise _Reject("docx_resource_limit")
        if len(main_xml) > DOCX_MAX_MAIN_XML:
            raise _Reject("docx_resource_limit")

    try:
        root = _ElementTree.fromstring(main_xml, forbid_dtd=True)
    except DefusedXmlException:
        raise _Reject("docx_unsupported")
    except (SyntaxError, ValueError):
        raise _Reject("docx_invalid")

    if root.tag != "{" + _W + "}document":
        raise _Reject("docx_unsupported")
    body = root.find("{" + _W + "}body")
    if body is None:
        raise _Reject("docx_invalid")

    total, blocks = _collect_blocks(body)
    if total <= 0:
        raise _Reject("docx_no_text")

    financial = _financial_selection(blocks) if focus == "financial" else set()
    if financial:
        selection_mode = "financial_sections"
        selected = sorted(financial)
        examined = len(blocks)
    else:
        selection_mode = "document_start"
        selected = list(range(len(blocks)))
        examined = 0

    text, emitted, cut, visited = _render(blocks, selected)
    if selection_mode == "document_start":
        examined = visited

    nonempty = {index + 1 for index, block in enumerate(blocks) if _has_text(block)}
    omitted = bool(nonempty - emitted)
    truncated = bool(cut or omitted or total > len(blocks) or examined < total)

    if not emitted or not text:
        raise _Reject("docx_no_text")
    body_chars = len(_MARKER_RE.sub("", text).strip())
    if body_chars < DOCX_MIN_TEXT:
        raise _Reject("docx_no_text")

    return {
        "ok": True,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "docx_block_count": total,
        "docx_blocks_examined": examined,
        "docx_text_blocks": sorted(emitted),
        "docx_selection_mode": selection_mode,
        "docx_truncated": truncated,
    }


def main() -> int:
    _apply_limits()
    focus = sys.argv[1] if len(sys.argv) > 1 else "financial"
    if focus not in _FOCUS_VALUES:
        return _fail("docx_invalid")

    try:
        raw = sys.stdin.buffer.read(DOCX_MAX_BYTES + 1)
    except MemoryError:
        return _fail("docx_resource_limit")
    except Exception:
        return _fail("docx_invalid")

    try:
        result = _extract(raw, focus)
    except _Reject as exc:
        return _fail(exc.code)
    except MemoryError:
        return _fail("docx_resource_limit")
    except Exception:
        return _fail("docx_invalid")

    _write(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
