"""Shared bounded async child-process runner for document parsers.

Both the PDF and DOCX parents spawn exactly one short-lived, isolated child per
call.  This module owns that single orchestration path: an absolute interpreter
with ``-I``, a locale/timezone-only environment, the worker directory as cwd,
bounded stdin/stdout exchange, a deadline that covers spawn *and* exchange, and
kill-and-reap cleanup on timeout, cancellation, or output overflow.

The payload is opaque bytes; schema and value validation stay with each parent.
"""

from __future__ import annotations

import asyncio
import math
import os
import sys

from .accepted_work import complete_cleanup, drain_accepted

DOCUMENT_PROCESS_MAX_OUTPUT = 256 * 1024
DOCUMENT_PROCESS_TIMEOUT_SECONDS = 3.0
DOCUMENT_PROCESS_ERROR_CODES = frozenset(
    {"timeout", "unavailable", "output_invalid", "resource_limit"}
)
_ENV_KEYS = ("LC_ALL", "LANG", "LC_CTYPE", "TZ")


class DocumentProcessError(Exception):
    """Fixed-code child-process failure; never carries child output text.

    ``resource_limit`` means the child exited non-zero (a resource limit *or*
    an abnormal exit); it is a diagnostic bucket, not a claimed cause.
    """

    def __init__(self, code: str) -> None:
        self.code = code if code in DOCUMENT_PROCESS_ERROR_CODES else "unavailable"
        super().__init__(self.code)


class _OutputOverflow(Exception):
    pass


def bounded_process_env() -> dict:
    """Locale/timezone only; no credentials, provider keys, or Python path hooks."""
    return {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}


def _validate_arguments(timeout: float, max_output: int) -> tuple[float, int]:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive number")
    if isinstance(max_output, bool) or not isinstance(max_output, int) or max_output <= 0:
        raise ValueError("max_output must be a positive integer")
    return float(timeout), max_output


async def _read_stdout(stream, max_output: int) -> bytes:
    buffer = bytearray()
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            return bytes(buffer)
        buffer.extend(chunk)
        if len(buffer) > max_output:
            raise _OutputOverflow


async def _exchange(proc, raw: bytes, max_output: int) -> tuple:
    reader = asyncio.create_task(_read_stdout(proc.stdout, max_output))
    try:
        try:
            if proc.stdin is not None:
                proc.stdin.write(raw)
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except (OSError, RuntimeError):
                    pass
        payload = await reader
        await proc.wait()
        return payload, proc.returncode
    finally:
        if not reader.done():
            reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)


async def _kill_and_reap(proc) -> None:
    if proc.stdin is not None:
        try:
            proc.stdin.close()
        except (OSError, RuntimeError):
            pass
    if proc.returncode is None:
        try:
            proc.kill()
        except (ProcessLookupError, OSError):
            pass
    await proc.wait()


async def _finish_despite_cancellation(task):
    result, _ = await drain_accepted(task)
    return result


async def _reap_safely(proc) -> None:
    await complete_cleanup(_kill_and_reap(proc))


async def run_document_process(
    raw: bytes,
    worker_path: str,
    *,
    timeout: float = DOCUMENT_PROCESS_TIMEOUT_SECONDS,
    max_output: int = DOCUMENT_PROCESS_MAX_OUTPUT,
    worker_args: tuple = (),
) -> bytes:
    """Run one isolated worker, feed ``raw`` on stdin, return bounded stdout bytes.

    ``worker_args`` is appended verbatim to the argv after the absolute worker
    path.  It exists only for fixed enum switches chosen by the parent; callers
    must not pass user-controlled paths or shell text.
    """
    if isinstance(worker_path, os.PathLike):
        worker_path = os.fspath(worker_path)
    if not isinstance(worker_path, str) or not worker_path:
        raise ValueError("worker_path must be a non-empty string")
    if not os.path.isabs(worker_path):
        raise ValueError("worker_path must be absolute")
    if isinstance(worker_args, (str, bytes)) or not isinstance(worker_args, (tuple, list)):
        raise ValueError("worker_args must be a sequence of strings")
    argv_tail = tuple(worker_args)
    if not all(isinstance(argument, str) for argument in argv_tail):
        raise ValueError("worker_args must be a sequence of strings")

    timeout, max_output = _validate_arguments(timeout, max_output)

    worker = os.path.abspath(worker_path)
    if not os.path.isfile(worker):
        raise DocumentProcessError("unavailable")

    argv = [sys.executable, "-I", worker, *argv_tail]
    deadline = asyncio.get_running_loop().time() + timeout
    try:
        spawning = asyncio.create_task(asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=os.path.dirname(worker),
            env=bounded_process_env(),
            shell=False,
        ))
        try:
            proc = await asyncio.shield(spawning)
        except asyncio.CancelledError:
            try:
                proc = await _finish_despite_cancellation(spawning)
            except Exception:
                pass
            else:
                await _reap_safely(proc)
            raise
    except (OSError, ValueError, NotImplementedError):
        raise DocumentProcessError("unavailable") from None

    try:
        remaining = max(0.0, deadline - asyncio.get_running_loop().time())
        payload, returncode = await asyncio.wait_for(_exchange(proc, raw, max_output), remaining)
    except asyncio.TimeoutError:
        await _reap_safely(proc)
        raise DocumentProcessError("timeout") from None
    except _OutputOverflow:
        await _reap_safely(proc)
        raise DocumentProcessError("output_invalid") from None
    except asyncio.CancelledError:
        await _reap_safely(proc)
        raise
    except BaseException:
        await _reap_safely(proc)
        raise

    if returncode != 0:
        raise DocumentProcessError("resource_limit")
    if len(payload) > max_output:
        raise DocumentProcessError("output_invalid")
    return payload
