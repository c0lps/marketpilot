"""Tests for the isolated DOCX excerpt worker, its parent runner, and helper.

Every ZIP/XML fixture is generated in-process; no binary fixture is checked in and
no real Microsoft report is read.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import zipfile
from xml.sax.saxutils import escape

import pytest

from marketpilot import docx_documents
from marketpilot.document_process import DocumentProcessError
from marketpilot.docx_documents import (
    DOCX_MAX_BYTES,
    DOCXReadError,
    docx_passages,
    extract_public_docx,
    valid_docx_document,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
MACRO_TYPE = "application/vnd.ms-word.document.macroEnabled.main+xml"
XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
FILLER = (
    "Filler introduction paragraph number {number} describing the annual report narrative "
    "in plain prose so the document start exceeds the excerpt budget without any financial "
    "table or statement label."
)
# Blocks 1..130 intro, 131 income heading, 132 income table, 133-134 paragraphs,
# 135 balance heading, 136 balance table, 137 cash heading, 138 cash table.
FINANCIAL_TOTAL_BLOCKS = 138
FINANCIAL_TEXT_BLOCKS = list(range(131, 139))


# ------------------------------------------------------------------ builders


def _paragraph(text: str) -> str:
    return f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def _table(rows) -> str:
    parts = ["<w:tbl>"]
    for row in rows:
        parts.append("<w:tr>")
        for cell in row:
            parts.append(f'<w:tc><w:p><w:r><w:t xml:space="preserve">{escape(cell)}</w:t></w:r></w:p></w:tc>')
        parts.append("</w:tr>")
    parts.append("</w:tbl>")
    return "".join(parts)


def _document_xml(blocks) -> str:
    body = "".join(blocks) + "<w:sectPr/>"
    return f'{XML_DECL}<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'


def _content_types(main_type: str = MAIN_TYPE) -> str:
    return (
        f'{XML_DECL}<Types xmlns="{CT_NS}">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{main_type}"/></Types>'
    )


def _docx(
    blocks=None,
    *,
    main_xml=None,
    content_types=None,
    include_content_types: bool = True,
    include_document: bool = True,
    extra_entries=(),
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        if include_content_types:
            archive.writestr(
                "[Content_Types].xml",
                content_types if content_types is not None else _content_types(),
            )
        if include_document:
            archive.writestr(
                "word/document.xml",
                main_xml if main_xml is not None else _document_xml(blocks or []),
            )
        for name, data in extra_entries:
            archive.writestr(name, data)
    return buffer.getvalue()


def _financial_blocks() -> list:
    blocks = [_paragraph(FILLER.format(number=number)) for number in range(1, 131)]
    blocks.append(_paragraph("CONSOLIDATED STATEMENTS OF INCOME"))
    blocks.append(_table([
        ["(In millions, except per share amounts)", "", ""],
        ["", "2025", "2024"],
        ["Revenue", "125,500", "118,000"],
        ["Operating income", "40,000", "38,000"],
    ]))
    blocks.append(_paragraph("Revenue increased 6% on strong cloud demand."))
    blocks.append(_paragraph("See accompanying notes to the financial statements."))
    blocks.append(_paragraph("CONSOLIDATED BALANCE SHEETS"))
    blocks.append(_table([
        ["(In millions)", "", ""],
        ["", "2025", "2024"],
        ["Total assets", "512,000", "498,000"],
    ]))
    blocks.append(_paragraph("CONSOLIDATED CASH FLOWS STATEMENTS"))
    blocks.append(_table([
        ["(In millions)", "", ""],
        ["", "2025", "2024"],
        ["Net cash from operations", "98,000", "92,000"],
    ]))
    return blocks


def _success_payload() -> dict:
    text = (
        "[DOCX b1] Consolidated statements of income (in millions) 2025 2024\n"
        "[DOCX b2 r1] Revenue | 125,500 | 118,000\n"
        "[DOCX b2 r2] Operating income | 40,000 | 38,000\n"
    )
    return {
        "ok": True,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "docx_block_count": 2,
        "docx_blocks_examined": 2,
        "docx_text_blocks": [1, 2],
        "docx_selection_mode": "financial_sections",
        "docx_truncated": True,
    }


def _json_bytes(payload) -> bytes:
    return json.dumps(payload).encode("utf-8")


async def _error_code(coro) -> str:
    with pytest.raises(DOCXReadError) as excinfo:
        await coro
    return excinfo.value.code


# --------------------------------------------------------------- real child


@pytest.mark.asyncio
async def test_real_worker_financial_focus_finds_headings_after_long_intro():
    result = await extract_public_docx(_docx(_financial_blocks()))

    assert set(result) == {
        "text",
        "text_sha256",
        "docx_block_count",
        "docx_blocks_examined",
        "docx_text_blocks",
        "docx_selection_mode",
        "docx_truncated",
    }
    text = result["text"]
    assert result["docx_selection_mode"] == "financial_sections"
    assert result["docx_block_count"] == FINANCIAL_TOTAL_BLOCKS
    assert result["docx_blocks_examined"] == FINANCIAL_TOTAL_BLOCKS
    assert result["docx_text_blocks"] == FINANCIAL_TEXT_BLOCKS
    assert result["docx_truncated"] is True
    assert len(text) <= 16000
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == result["text_sha256"]
    assert "Filler introduction" not in text
    assert text.index("CONSOLIDATED STATEMENTS OF INCOME") < text.index("CONSOLIDATED BALANCE SHEETS")
    assert text.index("CONSOLIDATED BALANCE SHEETS") < text.index("CONSOLIDATED CASH FLOWS STATEMENTS")
    for value in ("[DOCX b131] CONSOLIDATED STATEMENTS OF INCOME", "[DOCX b132 r3] Revenue | 125,500 | 118,000",
                  "2025 | 2024", "(In millions)", "Total assets | 512,000 | 498,000",
                  "Net cash from operations | 98,000 | 92,000", "See accompanying notes"):
        assert value in text
    assert "[DOCX b133]" in text and "[DOCX b134]" in text
    markers = [int(block) for block, _ in docx_documents._MARKER_RE.findall(text)]
    assert markers == sorted(markers)
    assert set(markers) == set(result["docx_text_blocks"])


@pytest.mark.asyncio
async def test_real_worker_start_focus_returns_truncated_intro():
    result = await extract_public_docx(_docx(_financial_blocks()), focus="start")

    text = result["text"]
    assert result["docx_selection_mode"] == "document_start"
    assert text.startswith("[DOCX b1] Filler introduction paragraph number 1")
    assert len(text) <= 16000
    assert result["docx_truncated"] is True
    assert result["docx_blocks_examined"] < result["docx_block_count"]
    assert "Revenue | 125,500" not in text
    assert result["docx_text_blocks"] == sorted(set(result["docx_text_blocks"]))
    assert result["docx_blocks_examined"] >= result["docx_text_blocks"][-1]
    assert result["docx_blocks_examined"] - result["docx_text_blocks"][-1] <= 1


@pytest.mark.asyncio
async def test_real_worker_caps_block_scan_at_2000():
    blocks = ["<w:p><w:r><w:t>CONSOLIDATED BALANCE SHEETS</w:t></w:r></w:p>"]
    blocks.append(_table([["(In millions)"], ["2025"], ["Total assets", "512,000"]]))
    blocks.extend(_paragraph(f"Trailing narrative paragraph {number} after the selected section.") for number in range(3, 2006))
    assert len(blocks) == 2005

    result = await extract_public_docx(_docx(blocks))
    assert result["docx_block_count"] == 2005
    assert result["docx_blocks_examined"] == 2000
    assert result["docx_text_blocks"] == [1, 2, 3, 4]
    assert result["docx_truncated"] is True


@pytest.mark.asyncio
async def test_real_worker_small_document_is_fully_covered():
    blocks = [_paragraph("Short annual report note one with enough characters."),
              _paragraph("Short annual report note two with enough characters."),
              _paragraph("Short annual report note three with enough characters.")]
    result = await extract_public_docx(_docx(blocks))

    assert result["docx_selection_mode"] == "document_start"
    assert result["docx_truncated"] is False
    assert result["docx_block_count"] == 3
    assert result["docx_blocks_examined"] == 3
    assert result["docx_text_blocks"] == [1, 2, 3]


@pytest.mark.asyncio
async def test_real_worker_heading_without_nearby_table_falls_back_to_start():
    blocks = [_paragraph("CONSOLIDATED STATEMENTS OF INCOME")]
    blocks.extend(_paragraph(f"Narrative continuation line {number} with enough prose to pass the floor.") for number in range(12))
    result = await extract_public_docx(_docx(blocks))

    assert result["docx_selection_mode"] == "document_start"
    assert result["docx_text_blocks"] == list(range(1, 14))


@pytest.mark.asyncio
async def test_real_worker_rejects_tiny_or_empty_documents():
    assert await _error_code(extract_public_docx(_docx([_paragraph("Tiny body.")]))) == "docx_no_text"
    assert await _error_code(extract_public_docx(_docx(["<w:p/>", "<w:p/>"]))) == "docx_no_text"
    assert await _error_code(extract_public_docx(_docx([], include_document=False))) == "docx_unsupported"


@pytest.mark.asyncio
async def test_real_worker_rejects_invalid_zip_and_ole_containers():
    assert await _error_code(extract_public_docx(b"PK\x03\x04" + b"not really a zip")) == "docx_invalid"
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512
    assert await _error_code(extract_public_docx(ole)) == "docx_unsupported"
    assert await _error_code(extract_public_docx(b"plain text")) == "docx_unsupported"


@pytest.mark.asyncio
async def test_real_worker_rejects_missing_or_wrong_parts():
    assert await _error_code(extract_public_docx(_docx(include_content_types=False))) == "docx_unsupported"
    assert await _error_code(extract_public_docx(_docx(content_types=_content_types(MACRO_TYPE)))) == "docx_unsupported"
    assert await _error_code(extract_public_docx(_docx(extra_entries=[("word/vbaProject.bin", b"macro")]))) == "docx_unsupported"
    wrong_ns = _document_xml([]).replace(W, "http://purl.oclc.org/ooxml/wordprocessingml/main")
    assert await _error_code(extract_public_docx(_docx(main_xml=wrong_ns))) == "docx_unsupported"


@pytest.mark.asyncio
async def test_real_worker_rejects_entity_expansion():
    hostile = (
        f'{XML_DECL}<!DOCTYPE foo [<!ENTITY xxe "boom">]><w:document xmlns:w="{W}">'
        "<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>"
    )
    assert await _error_code(extract_public_docx(_docx(main_xml=hostile))) == "docx_unsupported"


@pytest.mark.asyncio
async def test_real_worker_rejects_duplicate_and_traversing_entries():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types())
        archive.writestr("word/document.xml", _document_xml([_paragraph("Duplicate part body text.")]))
        archive.writestr("word/document.xml", _document_xml([_paragraph("Duplicate part body text.")]))
    assert await _error_code(extract_public_docx(buffer.getvalue())) == "docx_invalid"
    assert await _error_code(extract_public_docx(
        _docx([_paragraph("Body long enough for the traversal fixture to reach the entry guard.")],
              extra_entries=[("../evil.xml", b"x")])
    )) == "docx_invalid"
    assert await _error_code(extract_public_docx(
        _docx([_paragraph("Body long enough for the absolute entry fixture.")], extra_entries=[("/evil.xml", b"x")])
    )) == "docx_invalid"


@pytest.mark.asyncio
async def test_real_worker_rejects_invalid_crc():
    body = _document_xml([_paragraph("CRC fixture body text long enough to be parsed on its own.")])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("[Content_Types].xml", _content_types())
        archive.writestr("word/document.xml", body)
    raw = bytearray(buffer.getvalue())
    index = raw.find(b"CRC fixture")
    assert index > 0
    raw[index] ^= 0x01
    assert await _error_code(extract_public_docx(bytes(raw))) == "docx_invalid"


@pytest.mark.asyncio
async def test_real_worker_rejects_expanded_and_main_xml_limits():
    inflated = b"\x00" * (33 * 1024 * 1024)
    assert await _error_code(extract_public_docx(
        _docx([_paragraph("Body text for the expanded-size fixture with enough characters.")],
              extra_entries=[("word/padding.bin", inflated)])
    )) == "docx_resource_limit"
    huge_main = b"<x>" + b"junk" * (3 * 1024 * 1024)
    assert len(huge_main) > 8 * 1024 * 1024
    assert await _error_code(extract_public_docx(_docx(main_xml=huge_main))) == "docx_resource_limit"


@pytest.mark.asyncio
async def test_oversized_input_rejected_before_spawn(monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("spawn must not be called for oversized input")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", forbidden)
    oversized = b"PK\x03\x04" + b"0" * DOCX_MAX_BYTES
    assert await _error_code(extract_public_docx(oversized)) == "oversize"
    assert await _error_code(extract_public_docx("not bytes")) == "docx_invalid"  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_invalid_focus_and_timeout_rejected_before_spawn(monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("spawn must not be called")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", forbidden)
    with pytest.raises(ValueError):
        await extract_public_docx(_docx([_paragraph("Body long enough.")]), focus="everything")
    for timeout in (float("nan"), float("inf"), 0, -1, True):
        with pytest.raises(ValueError):
            await extract_public_docx(_docx([_paragraph("Body long enough.")]), timeout=timeout)


# --------------------------------------------------------------- parent paths


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("process_code", "expected"),
    [
        ("timeout", "docx_timeout"),
        ("unavailable", "docx_worker_unavailable"),
        ("output_invalid", "docx_output_invalid"),
        ("resource_limit", "docx_resource_limit"),
    ],
)
async def test_parent_maps_shared_runner_errors(monkeypatch, process_code, expected):
    async def failing(*args, **kwargs):
        raise DocumentProcessError(process_code)

    monkeypatch.setattr(docx_documents, "run_document_process", failing)
    assert await _error_code(extract_public_docx(_docx([_paragraph("Body long enough.")]))) == expected


@pytest.mark.asyncio
async def test_parent_passes_fixed_focus_argv_and_bounds(monkeypatch):
    captured: list = []

    async def fake(raw, worker_path, **kwargs):
        captured.append((raw, worker_path, kwargs))
        return _json_bytes(_success_payload())

    monkeypatch.setattr(docx_documents, "run_document_process", fake)
    raw = _docx([_paragraph("Body long enough.")])
    result = await extract_public_docx(raw)

    assert result["docx_text_blocks"] == [1, 2]
    args, worker_path, kwargs = captured[0]
    assert args == raw
    assert worker_path == docx_documents._WORKER_PATH
    assert kwargs["worker_args"] == ("financial",)
    assert kwargs["timeout"] == 3.0
    assert kwargs["max_output"] == docx_documents.DOCX_MAX_OUTPUT

    captured.clear()
    await extract_public_docx(raw, focus="start", timeout=1.5)
    assert captured[0][2]["worker_args"] == ("start",)
    assert captured[0][2]["timeout"] == 1.5


@pytest.mark.asyncio
async def test_real_worker_timeout_is_enforced_by_shared_runner(monkeypatch):
    class FakeStdin:
        def __init__(self):
            self.data = bytearray()
            self.closed = False

        def write(self, chunk):
            self.data.extend(chunk)

        async def drain(self):
            return None

        def close(self):
            self.closed = True

    class BlockingStdout:
        async def read(self, size=-1):
            await asyncio.Event().wait()
            return b""

    class FakeProc:
        def __init__(self):
            self.stdin = FakeStdin()
            self.stdout = BlockingStdout()
            self.returncode = None
            self.killed = False
            self.waited = False

        def kill(self):
            self.killed = True
            self.returncode = -9

        async def wait(self):
            self.waited = True
            if self.returncode is None:
                self.returncode = 0
            return self.returncode

    proc = FakeProc()

    async def fake_spawn(*args, **kwargs):
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)
    assert await _error_code(extract_public_docx(_docx([_paragraph("Body long enough.")]), timeout=0.05)) == "docx_timeout"
    assert proc.killed is True and proc.waited is True


@pytest.mark.asyncio
async def test_parent_rejects_malformed_worker_output(monkeypatch):
    good = _success_payload()

    wrong_digest = dict(good, text_sha256="0" * 64)
    bool_count = dict(good, docx_block_count=True)
    bad_block = dict(good, docx_text_blocks=[1, 9])
    unsorted_blocks = dict(good, docx_text_blocks=[2, 1])
    unknown_field = dict(good, raw_docx="should-not-be-accepted")
    bad_mode = dict(good, docx_selection_mode="whole_document")
    false_complete = dict(good, docx_block_count=5, docx_blocks_examined=2, docx_truncated=False)
    marker_mismatch = dict(good, docx_text_blocks=[1, 3])
    missing_ok = {key: value for key, value in good.items() if key != "ok"}
    bad_examined = dict(good, docx_blocks_examined=0)
    short_text = dict(good, text="[DOCX b1] short\n", text_sha256=hashlib.sha256(b"[DOCX b1] short\n").hexdigest())

    payloads = [wrong_digest, bool_count, bad_block, unsorted_blocks, unknown_field, bad_mode,
                false_complete, marker_mismatch, missing_ok, bad_examined, short_text]
    for payload in payloads:
        async def fake(raw, worker_path, **kwargs):
            return _json_bytes(payload)

        monkeypatch.setattr(docx_documents, "run_document_process", fake)
        assert await _error_code(extract_public_docx(_docx([_paragraph("Body long enough.")]))) == "docx_output_invalid"

    for raw in (b"{not json", b"[1,2,3]", b"[" * 2000 + b"]" * 2000):
        async def fake(raw, worker_path, **kwargs):
            return raw

        monkeypatch.setattr(docx_documents, "run_document_process", fake)
        assert await _error_code(extract_public_docx(_docx([_paragraph("Body long enough.")]))) == "docx_output_invalid"


@pytest.mark.asyncio
async def test_parent_worker_failure_codes(monkeypatch):
    async def fake(raw, worker_path, **kwargs):
        return _json_bytes({"ok": False, "code": "docx_no_text"})

    monkeypatch.setattr(docx_documents, "run_document_process", fake)
    assert await _error_code(extract_public_docx(_docx([_paragraph("Body long enough.")]))) == "docx_no_text"

    for payload in ({"ok": False, "code": "bogus"}, {"ok": False}, {"ok": False, "code": "docx_no_text", "extra": 1}):
        async def fake(raw, worker_path, **kwargs):
            return _json_bytes(payload)

        monkeypatch.setattr(docx_documents, "run_document_process", fake)
        assert await _error_code(extract_public_docx(_docx([_paragraph("Body long enough.")]))) == "docx_output_invalid"


def test_public_cache_validator_uses_seven_field_subset():
    document = _success_payload()
    document.pop("ok")
    document["source_url"] = "https://example.invalid/report"
    assert valid_docx_document(document)
    assert not valid_docx_document({**document, "docx_blocks_examined": True})
    assert not valid_docx_document({**document, "docx_selection_mode": "whole_document"})
    assert not valid_docx_document({})
    assert not valid_docx_document(None)


# ------------------------------------------------------------- docx_passages


def test_docx_passages_keeps_heading_units_and_matching_rows():
    text = (
        "[DOCX b1] Intro narrative that must not be pulled into the excerpt.\n"
        "[DOCX b2] CONSOLIDATED BALANCE SHEETS\n"
        "[DOCX b3 r1] (In millions)\n"
        "[DOCX b3 r2] 2025 | 2024\n"
        "[DOCX b3 r3] Cash and equivalents | 20,000 | 18,000\n"
        "[DOCX b3 r4] Total assets | 512,000 | 498,000\n"
        "[DOCX b4] Notes follow.\n"
    )
    out = docx_passages(text, ["total assets"])

    assert out.startswith("[DOCX b2] CONSOLIDATED BALANCE SHEETS\n")
    for value in ("[DOCX b3 r1] (In millions)", "[DOCX b3 r2] 2025 | 2024",
                  "[DOCX b3 r3] Cash and equivalents | 20,000 | 18,000",
                  "[DOCX b3 r4] Total assets | 512,000 | 498,000"):
        assert value in out
    assert "[DOCX b1]" not in out and "[DOCX b4]" not in out
    assert len(out) <= 1200
    assert out.index("CONSOLIDATED BALANCE SHEETS") < out.index("Total assets")


def test_docx_passages_falls_back_to_leading_anchored_text():
    text = "[DOCX b1] " + "A" * 500 + "\n[DOCX b2] " + "B" * 900 + "\n"
    assert docx_passages(text, ["missing term"]) == text[:1200]
    assert len(docx_passages(text, ["missing term"], limit=50)) == 50
    assert docx_passages(text, []) == text[:1200]
    assert docx_passages("", ["revenue"]) == ""
    assert docx_passages(text, ["AAAA"], limit=1200).startswith("[DOCX b1] AAAA")
    with pytest.raises(ValueError):
        docx_passages(text, ["revenue"], limit=0)
    with pytest.raises(ValueError):
        docx_passages(text, ["revenue"], limit=True)

# Independent format boundaries after the delegated batch.
@pytest.mark.asyncio
async def test_plain_dtd_is_rejected_even_without_an_entity():
    source=_document_xml([_paragraph('Public main document text for a parser boundary test. '*8)])
    source=source.replace('<w:document','<!DOCTYPE document><w:document',1)
    with pytest.raises(DOCXReadError) as caught:
        await extract_public_docx(_docx(main_xml=source))
    assert caught.value.code=='docx_unsupported'

@pytest.mark.asyncio
async def test_multiple_paragraphs_in_cell_preserve_text_boundaries():
    cell='<w:tc>'+_paragraph('USD')+_paragraph('millions')+'</w:tc>'
    table='<w:tbl><w:tr>'+cell+'</w:tr><w:tr><w:tc>'+_paragraph('Revenue 125.50 in 2025, original row text retained. '*4)+'</w:tc></w:tr></w:tbl>'
    result=await extract_public_docx(_docx([_paragraph('INCOME STATEMENTS'),table]))
    assert 'USD millions' in result['text'] and 'USDmillions' not in result['text']

def test_selected_excerpt_keeps_matching_user_preface_with_table_context():
    prefix='User provided revenue context remains unverified.'
    source=prefix+'\n[DOCX b2] INCOME STATEMENTS\n[DOCX b3 r1] (USD millions)\n[DOCX b3 r2] 2025 | 2024\n[DOCX b3 r3] Revenue | 125.50 | 118.00\n'
    result=docx_passages(source,['revenue'])
    assert result.startswith(prefix) and '(USD millions)' in result and '2025 | 2024' in result
