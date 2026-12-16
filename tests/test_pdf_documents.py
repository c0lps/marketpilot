"""Tests for the isolated PDF text-layer worker and its async parent runner."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import sys
from pathlib import Path

import pytest

from marketpilot import pdf_documents
from marketpilot.pdf_documents import (
    PDF_MAX_BYTES,
    PDF_MAX_OUTPUT,
    PDFReadError,
    extract_public_pdf,
)

FIXTURE = Path(__file__).parent / "fixtures" / "pdf-text-layer.pdf"


# --------------------------------------------------------------------------- fakes


class FakeStdin:
    def __init__(self) -> None:
        self.data = bytearray()
        self.closed = False

    def write(self, chunk: bytes) -> None:
        self.data.extend(chunk)

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True


class FakeStdout:
    def __init__(self, chunks=(), block: bool = False) -> None:
        self._chunks = list(chunks)
        self._block = block

    async def read(self, size: int = -1) -> bytes:
        if self._block:
            await asyncio.Event().wait()
        if self._chunks:
            return self._chunks.pop(0)
        return b""


class FakeProc:
    def __init__(self, stdout: FakeStdout, final_returncode: int = 0) -> None:
        self.stdin = FakeStdin()
        self.stdout = stdout
        self.returncode: int | None = None
        self._final_returncode = final_returncode
        self.killed = False
        self.waited = False

    def kill(self) -> None:
        self.killed = True
        if self.returncode is None:
            self.returncode = -9

    async def wait(self) -> int:
        self.waited = True
        if self.returncode is None:
            self.returncode = self._final_returncode
        return self.returncode


def _patch_spawn(monkeypatch, proc):
    captured: list[tuple] = []

    async def fake_spawn(*args, **kwargs):
        captured.append((args, kwargs))
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)
    return captured


def _success_payload(text: str = "[PDF p.1]\nRevenue 125.50\n") -> dict:
    if len(text) < 100:
        text += 'Synthetic text-layer fixture content for validated receipts. ' * 3
    pages = [int(value) for value in pdf_documents._MARKER_RE.findall(text)]
    return {
        "ok": True,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pdf_page_count": 2,
        "pdf_pages_examined": 2,
        "pdf_text_pages": pages,
        "pdf_truncated": False,
    }


def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload).encode("utf-8")


async def _error_code(coro) -> str:
    with pytest.raises(PDFReadError) as excinfo:
        await coro
    return excinfo.value.code


# ------------------------------------------------------------------ input guards


@pytest.mark.asyncio
async def test_non_bytes_and_bad_inputs_rejected_before_spawn(monkeypatch):
    async def exploding_spawn(*args, **kwargs):
        raise AssertionError("spawn must not be called for rejected input")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", exploding_spawn)

    assert await _error_code(extract_public_pdf("not bytes")) == "pdf_invalid"  # type: ignore[arg-type]
    assert await _error_code(extract_public_pdf(bytearray(b"%PDF-1.4"))) == "pdf_invalid"
    assert await _error_code(extract_public_pdf(b"not a pdf")) == "pdf_invalid"
    assert await _error_code(extract_public_pdf(b"")) == "pdf_invalid"
    oversize = b"%PDF-" + b"0" * PDF_MAX_BYTES
    assert len(oversize) > PDF_MAX_BYTES
    assert await _error_code(extract_public_pdf(oversize)) == "oversize"


# ------------------------------------------------------------------ real child


@pytest.mark.asyncio
async def test_real_worker_parses_synthetic_text_layer():
    raw = FIXTURE.read_bytes()
    result = await extract_public_pdf(raw)

    assert set(result) == {
        "text",
        "text_sha256",
        "pdf_page_count",
        "pdf_pages_examined",
        "pdf_text_pages",
        "pdf_truncated",
    }
    assert result["pdf_page_count"] == 2
    assert result["pdf_pages_examined"] == 2
    assert result["pdf_text_pages"] == [1, 2]
    assert result["pdf_truncated"] is False
    text = result["text"]
    assert len(text) <= 16000
    assert text.startswith("[PDF p.1]\n")
    assert "[PDF p.1]" in text and "[PDF p.2]" in text
    for value in ("125.50", "12.25", "22.75", "5.25"):
        assert value in text
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == result["text_sha256"]


@pytest.mark.asyncio
async def test_real_worker_rejects_malformed_document():
    raw = b"%PDF-1.4\nthis is not a real pdf body\n"
    assert await _error_code(extract_public_pdf(raw)) == "pdf_invalid"


def _pdf_with_blank_page() -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _encrypted_pdf() -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("user-secret", "owner-secret")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.asyncio
async def test_real_worker_rejects_blank_image_only_document():
    assert await _error_code(extract_public_pdf(_pdf_with_blank_page())) == "pdf_no_text"


@pytest.mark.asyncio
async def test_real_worker_rejects_encrypted_document():
    assert await _error_code(extract_public_pdf(_encrypted_pdf())) == "pdf_encrypted"


# ----------------------------------------------------------------- parent paths


@pytest.mark.asyncio
async def test_spawn_arguments_are_isolated_and_sanitized(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "should-not-leak")
    proc = FakeProc(FakeStdout([_json_bytes(_success_payload())]))
    captured = _patch_spawn(monkeypatch, proc)

    result = await extract_public_pdf(b"%PDF-1.4\nfake-body", timeout=1.0)
    assert result["pdf_page_count"] == 2
    assert proc.waited is True
    assert proc.stdin.closed is True
    assert proc.stdin.data == b"%PDF-1.4\nfake-body"

    args, kwargs = captured[0]
    assert args[0] == sys.executable
    assert args[1] == "-I"
    assert args[2] == str(Path(pdf_documents._WORKER_PATH))
    assert os.path.isabs(args[2])
    assert kwargs["stdin"] is asyncio.subprocess.PIPE
    assert kwargs["stdout"] is asyncio.subprocess.PIPE
    assert kwargs["stderr"] is asyncio.subprocess.DEVNULL
    assert kwargs["cwd"] == str(Path(args[2]).parent)
    assert kwargs.get("shell") is False
    env = kwargs["env"]
    assert "OPENAI_API_KEY" not in env
    assert set(env) <= {"LC_ALL", "LANG", "LC_CTYPE", "TZ"}


@pytest.mark.asyncio
async def test_timeout_kills_and_reaps_child(monkeypatch):
    proc = FakeProc(FakeStdout(block=True))
    _patch_spawn(monkeypatch, proc)

    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody", timeout=0.05)) == "pdf_timeout"
    assert proc.killed is True
    assert proc.waited is True
    assert proc.returncode is not None
    assert proc.stdin.closed is True


@pytest.mark.asyncio
async def test_cancellation_kills_reaps_and_reraises(monkeypatch):
    proc = FakeProc(FakeStdout(block=True))
    _patch_spawn(monkeypatch, proc)

    task = asyncio.create_task(extract_public_pdf(b"%PDF-1.4\nbody", timeout=30.0))
    for _ in range(50):
        await asyncio.sleep(0.01)
        if proc.stdin.data:
            break
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert proc.killed is True
    assert proc.waited is True
    assert proc.returncode is not None


@pytest.mark.asyncio
async def test_invalid_json_stdout_is_rejected(monkeypatch):
    proc = FakeProc(FakeStdout([b"{not-json"]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"
    assert proc.waited is True


@pytest.mark.asyncio
async def test_oversized_stdout_is_rejected_and_child_reaped(monkeypatch):
    proc = FakeProc(FakeStdout([b"x" * (PDF_MAX_OUTPUT + 1)]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"
    assert proc.killed is True
    assert proc.waited is True


@pytest.mark.asyncio
async def test_wrong_digest_is_rejected(monkeypatch):
    payload = _success_payload()
    payload["text_sha256"] = "0" * 64
    proc = FakeProc(FakeStdout([_json_bytes(payload)]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"


@pytest.mark.asyncio
async def test_bool_page_counts_are_rejected(monkeypatch):
    payload = _success_payload()
    payload["pdf_page_count"] = True
    proc = FakeProc(FakeStdout([_json_bytes(payload)]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"


@pytest.mark.asyncio
async def test_unknown_fields_are_rejected(monkeypatch):
    payload = _success_payload()
    payload["raw_pdf"] = "should-not-be-accepted"
    proc = FakeProc(FakeStdout([_json_bytes(payload)]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"


@pytest.mark.asyncio
async def test_worker_failure_code_passes_through(monkeypatch):
    proc = FakeProc(FakeStdout([_json_bytes({"ok": False, "code": "pdf_no_text"})]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_no_text"


@pytest.mark.asyncio
async def test_unknown_worker_failure_code_is_output_invalid(monkeypatch):
    proc = FakeProc(FakeStdout([_json_bytes({"ok": False, "code": "traceback: boom"})]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"


@pytest.mark.asyncio
async def test_nonzero_exit_maps_to_resource_limit(monkeypatch):
    proc = FakeProc(FakeStdout([_json_bytes(_success_payload())]), final_returncode=1)
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_resource_limit"
    assert proc.waited is True
    assert proc.returncode == 1


@pytest.mark.asyncio
async def test_successful_child_is_reaped_and_markers_validated(monkeypatch):
    payload = _success_payload("[PDF p.1]\nRevenue 125.50\n")
    proc = FakeProc(FakeStdout([_json_bytes(payload)]))
    _patch_spawn(monkeypatch, proc)
    result = await extract_public_pdf(b"%PDF-1.4\nbody")
    assert result["pdf_text_pages"] == [1]
    assert proc.waited is True
    assert proc.returncode == 0


@pytest.mark.asyncio
async def test_marker_and_page_list_mismatch_is_rejected(monkeypatch):
    payload = _success_payload("[PDF p.1]\nRevenue 125.50\n")
    payload["pdf_text_pages"] = [2]
    proc = FakeProc(FakeStdout([_json_bytes(payload)]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b"%PDF-1.4\nbody")) == "pdf_output_invalid"

# Codex independent boundary checks: coverage and cancellation receipts.
@pytest.mark.asyncio
async def test_text_budget_reports_only_pages_actually_examined():
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject
    source = PdfReader(FIXTURE)
    writer = PdfWriter()
    for _ in range(10):
        writer.add_page(source.pages[0])
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 40 700 Td (' + b'X' * 22000 + b') Tj ET')
    writer.pages[0].replace_contents(stream)
    buffer = io.BytesIO(); writer.write(buffer)
    result = await extract_public_pdf(buffer.getvalue())
    assert result['pdf_page_count'] == 10
    assert result['pdf_pages_examined'] == 1
    assert result['pdf_text_pages'] == [1]
    assert result['pdf_truncated'] is True and len(result['text']) == 16000

@pytest.mark.asyncio
async def test_worker_unavailable_is_not_misreported_as_bad_output(monkeypatch):
    proc = FakeProc(FakeStdout([_json_bytes({'ok':False,'code':'pdf_worker_unavailable'})]))
    _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b'%PDF-1.4 body')) == 'pdf_worker_unavailable'

@pytest.mark.asyncio
async def test_tiny_body_and_false_complete_receipts_are_rejected(monkeypatch):
    tiny = _success_payload('[PDF p.1]\nshort\n')
    tiny['text'] = '[PDF p.1]\nshort\n'
    tiny['text_sha256'] = hashlib.sha256(tiny['text'].encode()).hexdigest()
    false_complete = _success_payload('[PDF p.1]\n'+'Content '*30)
    false_complete.update(pdf_page_count=38, pdf_pages_examined=1, pdf_truncated=False)
    for payload in (tiny, false_complete):
        proc = FakeProc(FakeStdout([_json_bytes(payload)])); _patch_spawn(monkeypatch, proc)
        assert await _error_code(extract_public_pdf(b'%PDF-1.4 body')) == 'pdf_output_invalid'

@pytest.mark.asyncio
async def test_cancel_while_spawning_still_reaps_created_child(monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()
    proc = FakeProc(FakeStdout(block=True)); spawn_cancelled = []
    async def delayed_spawn(*args, **kwargs):
        entered.set()
        try: await release.wait()
        except asyncio.CancelledError: spawn_cancelled.append(True); raise
        return proc
    monkeypatch.setattr(asyncio, 'create_subprocess_exec', delayed_spawn)
    task = asyncio.create_task(extract_public_pdf(b'%PDF-1.4 body'))
    await entered.wait(); task.cancel(); release.set()
    with pytest.raises(asyncio.CancelledError): await task
    assert spawn_cancelled == []
    assert proc.killed and proc.waited

@pytest.mark.asyncio
async def test_repeated_cancellation_cannot_escape_before_reaping(monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()
    class SlowReap(FakeProc):
        async def wait(self):
            entered.set(); await release.wait()
            return await super().wait()
    proc = SlowReap(FakeStdout(block=True)); _patch_spawn(monkeypatch, proc)
    task = asyncio.create_task(extract_public_pdf(b'%PDF-1.4 body'))
    await asyncio.sleep(.01); task.cancel(); await entered.wait(); task.cancel()
    await asyncio.sleep(.01)
    assert not task.done(), 'cancellation must wait until the child is reaped'
    release.set()
    with pytest.raises(asyncio.CancelledError): await task
    assert proc.waited

@pytest.mark.asyncio
async def test_nonfinite_timeout_rejected_before_spawn(monkeypatch):
    async def forbidden(*args, **kwargs): raise AssertionError('unexpected spawn')
    monkeypatch.setattr(asyncio, 'create_subprocess_exec', forbidden)
    for timeout in (float('nan'), float('inf'), float('-inf')):
        with pytest.raises(ValueError): await extract_public_pdf(b'%PDF-1.4 body', timeout=timeout)

@pytest.mark.asyncio
@pytest.mark.parametrize('raw', [b'['*1500+b'0'+b']'*1500, b'{"ok":true,"pdf_page_count":'+b'9'*5000+b'}'])
async def test_decoder_depth_and_numeric_limits_have_safe_codes(monkeypatch, raw):
    proc = FakeProc(FakeStdout([raw])); _patch_spawn(monkeypatch, proc)
    assert await _error_code(extract_public_pdf(b'%PDF-1.4 body')) == 'pdf_output_invalid'

def test_public_cache_validator_rejects_missing_or_short_pdf_metadata():
    good = _success_payload(); good.pop('ok')
    assert pdf_documents.valid_pdf_document(good)
    assert not pdf_documents.valid_pdf_document({**good,'pdf_pages_examined':True})
    assert not pdf_documents.valid_pdf_document({})

@pytest.mark.asyncio
async def test_anyio_level_cancellation_drains_child(monkeypatch):
    import anyio
    proc = FakeProc(FakeStdout(block=True)); _patch_spawn(monkeypatch, proc)
    with anyio.CancelScope() as scope:
        asyncio.get_running_loop().call_later(.01, scope.cancel)
        await extract_public_pdf(b'%PDF-1.4 body')
    assert proc.killed and proc.waited
