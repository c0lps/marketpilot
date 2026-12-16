"""Bounded public HTML/PDF document transport and pure HTML extraction.

The module never creates its own HTTP client, executor or process. Transport
reuses the shared ``Http`` client/semaphore/cooldowns when they are available,
and a lightweight injected ``get`` keeps its original single-request semantics.
Every failure is a fixed code/message pair; raw exceptions, headers and URLs are
never serialized into a diagnostic envelope.

MIME decides the body limit and the extraction path: HTML stays at 2 MiB with
the existing selector extraction, PDF is 8 MiB and only ever returns raw bytes
plus its canonical MIME so the caller can hand it to the isolated PDF worker.
"""
import hashlib
import math
import re
import time
from urllib.parse import urlsplit

import httpx
from scrapling import Selector

from .adapters.source_health import MESSAGES as SOURCE_MESSAGES
from .docx_documents import DOCX_MAX_BYTES
from .pdf_documents import PDF_MAX_BYTES

MAX_BYTES = 2 * 1024 * 1024
HTML_MIME = 'text/html'
PDF_MIME = 'application/pdf'
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
CHUNK_SIZE = 64 * 1024
REQUEST_TIMEOUT = 4.0
TEXT_LIMIT = 16000
MIN_TEXT = 100
# Official publishers can use an accessible main div rather than HTML5 main/article.
# The selector union deduplicates nodes nested under more than one supported root.
DOCUMENT_SELECTOR = ','.join(f'{root} {tag}' for root in ('main','article','[role="main"]','#article') for tag in ('p','h1','h2','td'))

DOCUMENT_MESSAGES = {
    **SOURCE_MESSAGES,
    'symbol_missing': '原文链接不存在或已撤下',
    'redirect': '来源返回重定向，未跟随跳转',
    'unsupported_pdf': '此读取入口未取得可读 PDF 文本，可打开原文或粘贴摘录',
    'unsupported_mime': '来源不是可提取的 HTML 或 PDF',
    'oversize': '来源正文超过体积上限（HTML 2 MiB / PDF 8 MiB）',
    'empty_extraction': '未提取到足够正文',
    # Fixed PDF diagnostics: the child never reaches the caller's vocabulary,
    # so every failure maps to one of these safe messages.
    'pdf_invalid': 'PDF 文件无法解析或已损坏，未取得正文',
    'pdf_encrypted': 'PDF 已加密，未取得文本层',
    'pdf_no_text': '未取得足够文本层，可能为扫描件；可粘贴公开摘录',
    'pdf_timeout': 'PDF 文本层解析超时，未取得正文',
    'pdf_resource_limit': 'PDF 解析触发资源限制或进程异常退出，未取得正文',
    'pdf_worker_unavailable': 'PDF 解析组件不可用，未取得正文',
    'pdf_output_invalid': 'PDF 解析结果不可信，已丢弃',
    # Fixed DOCX diagnostics: one canonical message per parser/transport failure.
    'docx_invalid': 'DOCX 文件无法解析或已损坏，未取得正文',
    'docx_unsupported': '来源不是可读取的 DOCX 文档，未取得正文',
    'docx_no_text': '未取得足够 DOCX 文本，可能为空白或纯图片文档',
    'docx_timeout': 'DOCX 文本提取超时，未取得正文',
    'docx_resource_limit': 'DOCX 解析触发资源限制或进程异常退出，未取得正文',
    'docx_worker_unavailable': 'DOCX 解析组件不可用，未取得正文',
    'docx_output_invalid': 'DOCX 解析结果不可信，已丢弃',
}
# Document-level codes carry an explicit diagnostic next to the shared source code.
DOCUMENT_CODES = frozenset({'redirect', 'unsupported_pdf', 'unsupported_mime', 'oversize', 'empty_extraction',
                            'pdf_invalid', 'pdf_encrypted', 'pdf_no_text', 'pdf_timeout', 'pdf_resource_limit',
                            'pdf_worker_unavailable', 'pdf_output_invalid',
                            'docx_invalid', 'docx_unsupported', 'docx_no_text', 'docx_timeout',
                            'docx_resource_limit', 'docx_worker_unavailable', 'docx_output_invalid'})


class DocumentError(Exception):
    """A fixed-code public-read failure; never carries a raw upstream message."""
    def __init__(self, code, retry_after_seconds=None):
        super().__init__(code)
        self.code = code
        self.retry_after_seconds = retry_after_seconds

    @property
    def message(self):
        return DOCUMENT_MESSAGES.get(self.code, '来源数据缺失或格式异常')


def supports_stream(transport):
    """Mirror the project's batch-capability detection.

    Only a shared ``Http`` exposes client/semaphore/cooldowns without an
    instance-level ``get`` override. A test/lightweight replacement that only
    has ``get`` (or overrides it) keeps the original single-request path.
    """
    return (all(hasattr(transport, name) for name in ('client', 'semaphore', 'cooldowns'))
            and callable(getattr(transport.client, 'stream', None))
            and 'get' not in getattr(transport, '__dict__', {}))


def retry_after_seconds(value):
    """Finite integer Retry-After clamped to 1..300 seconds, default 60."""
    if isinstance(value, bool):
        return 60
    try:
        seconds = float(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return 60
    if not math.isfinite(seconds):
        return 60
    return max(1, min(300, int(seconds)))


def _declared_length(value):
    try:
        length = int(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return None
    return length if length >= 0 else None


def _encoding(value, headers):
    if isinstance(value, str) and value.strip():
        return value.strip()
    content_type = headers.get('content-type', '') if hasattr(headers, 'get') else ''
    match = re.search(r'charset=([\w.-]+)', content_type, re.I)
    return match.group(1) if match else 'utf-8'


def _guard_cooldown(transport, host):
    cooldowns = getattr(transport, 'cooldowns', None)
    if not host or not isinstance(cooldowns, dict):
        return
    until = cooldowns.get(host, 0)
    if isinstance(until, (int, float)) and time.monotonic() < until:
        raise DocumentError('source_backoff', math.ceil(until - time.monotonic()))


def _status_error(transport, host, status, headers):
    if status == 429:
        wait = retry_after_seconds(headers.get('Retry-After') if hasattr(headers, 'get') else None)
        cooldowns = getattr(transport, 'cooldowns', None)
        if host and isinstance(cooldowns, dict):
            cooldowns[host] = time.monotonic() + wait
        return DocumentError('rate_limited', wait)
    if status == 404:
        return DocumentError('symbol_missing')
    if status in (401, 403):
        return DocumentError('access_denied')
    if 300 <= status < 400:
        return DocumentError('redirect')
    if status >= 400:
        return DocumentError('upstream_failure')
    return None


def _content_error(content_type, allow_pdf=False, allow_docx=False):
    """Canonical MIME or a fixed error.

    A DOCX read is strict: only the exact WordprocessingML MIME is accepted, so
    a ZIP/HTML/PDF body is refused before it can be labelled as DOCX evidence.
    The legacy entries keep HTML/PDF semantics unchanged.
    """
    value = (content_type or '').split(';',1)[0].strip().lower()
    if allow_docx:
        return None if value == DOCX_MIME else DocumentError('docx_unsupported')
    if value == HTML_MIME:
        return None
    if value == PDF_MIME:
        # The legacy HTML-only entry point keeps reporting PDF as unavailable
        # here, but that code never claims every PDF read is unsupported.
        return None if allow_pdf else DocumentError('unsupported_pdf')
    return DocumentError('unsupported_mime')


def _mime_of(content_type, allow_pdf=False, allow_docx=False):
    error = _content_error(content_type, allow_pdf, allow_docx)
    if error:
        raise error
    value = (content_type or '').split(';',1)[0].strip().lower()
    if allow_docx:
        return DOCX_MIME
    return PDF_MIME if value == PDF_MIME else HTML_MIME


def _byte_limit(mime):
    if mime == PDF_MIME:
        return PDF_MAX_BYTES
    if mime == DOCX_MIME:
        return DOCX_MAX_BYTES
    return MAX_BYTES


async def _stream_fetch(transport, url, host, allow_pdf=False, allow_docx=False):
    _guard_cooldown(transport, host)
    async with transport.semaphore:
        _guard_cooldown(transport, host)  # shared queue may have waited behind another request
        try:
            async with transport.client.stream('GET', url, timeout=REQUEST_TIMEOUT,
                                               follow_redirects=False) as response:
                headers = response.headers
                error = _status_error(transport, host, response.status_code, headers)
                if error:
                    raise error
                # MIME is decided before a single body byte for the DOCX entry.
                mime = _mime_of(headers.get('content-type'), allow_pdf, allow_docx)
                limit = _byte_limit(mime)
                declared = _declared_length(headers.get('content-length'))
                if declared is not None and declared > limit:
                    raise DocumentError('oversize')
                chunks, total = [], 0
                async for chunk in response.aiter_bytes(chunk_size=CHUNK_SIZE):
                    total += len(chunk)
                    if total > limit:
                        raise DocumentError('oversize')
                    chunks.append(chunk)
                encoding = _encoding(response.encoding, headers)
        except httpx.TimeoutException:
            raise DocumentError('timeout') from None
        except httpx.HTTPError:
            raise DocumentError('connection_failed') from None
    return b''.join(chunks), encoding, mime


async def _get_fetch(http, url, host, allow_pdf=False, allow_docx=False):
    _guard_cooldown(http, host)
    get = getattr(http, 'get', None)
    if not callable(get):
        raise DocumentError('upstream_failure')
    reply = await get(url, follow_redirects=False)
    status = getattr(reply, 'status_code', None)
    if isinstance(status, bool) or not isinstance(status, int):
        raise DocumentError('upstream_failure')
    headers = getattr(reply, 'headers', None)
    headers = headers if headers is not None else {}
    error = _status_error(http, host, status, headers)
    if error:
        raise error
    mime = _mime_of(headers.get('content-type') if hasattr(headers, 'get') else '',
                    allow_pdf, allow_docx)
    content = getattr(reply, 'content', None)
    if not isinstance(content, (bytes, bytearray)):
        text = getattr(reply, 'text', None)
        if not isinstance(text, str):
            raise DocumentError('upstream_failure')
        content = text.encode('utf-8', 'replace')
    if len(content) > _byte_limit(mime):
        raise DocumentError('oversize')
    return bytes(content), _encoding(getattr(reply, 'encoding', None), headers), mime


async def fetch_public_html(http, url):
    """Return (raw bytes, encoding) for one already-allow-listed public URL.

    HTML-only compatibility wrapper: a PDF source still reports its old
    ``unsupported_pdf`` code and its canonical MIME is discarded here.
    """
    host = urlsplit(url).hostname or ''
    if supports_stream(http):
        raw, encoding, _ = await _stream_fetch(http, url, host)
        return raw, encoding
    raw, encoding, _ = await _get_fetch(http, url, host)
    return raw, encoding


async def fetch_public_document(http, url):
    """Return (raw bytes, encoding, canonical mime) for one public URL.

    Only ``text/html`` and ``application/pdf`` pass; PDF bodies are bounded by
    ``PDF_MAX_BYTES`` while HTML keeps its original 2 MiB cap.
    """
    host = urlsplit(url).hostname or ''
    if supports_stream(http):
        return await _stream_fetch(http, url, host, allow_pdf=True)
    return await _get_fetch(http, url, host, allow_pdf=True)


async def fetch_public_docx(http, url):
    """Return (raw bytes, encoding, DOCX mime) for one public DOCX URL.

    Only the exact WordprocessingML MIME is accepted. With a shared streaming
    transport the response MIME is refused before any body byte is consumed and
    an 8 MiB cap bounds the package; the legacy HTML/PDF entries are unchanged.
    """
    host = urlsplit(url).hostname or ''
    if supports_stream(http):
        return await _stream_fetch(http, url, host, allow_docx=True)
    return await _get_fetch(http, url, host, allow_docx=True)


def extract_public_html(raw, encoding=None):
    """Pure extraction: selector/text/join/truncate/hash all happen in the caller's thread.

    No I/O, no dynamic code and no network. Returns (text, sha256(text)).
    """
    if isinstance(raw, (bytes, bytearray)):
        try:
            source = bytes(raw).decode(encoding or 'utf-8', 'replace')
        except (LookupError, TypeError):
            source = bytes(raw).decode('utf-8', 'replace')
    elif isinstance(raw, str):
        source = raw
    else:
        raise DocumentError('invalid_data')
    page = Selector(source)
    parts, total = [], 0
    for node in page.css(DOCUMENT_SELECTOR):
        value = node.get_all_text().strip()
        if not value:
            continue
        parts.append(value)
        total += len(value)
        # The joined prefix up to TEXT_LIMIT is unchanged by stopping early.
        if total >= TEXT_LIMIT:
            break
    text = '\n'.join(parts)[:TEXT_LIMIT]
    if len(text) < MIN_TEXT:
        raise DocumentError('empty_extraction')
    return text, hashlib.sha256(text.encode()).hexdigest()


def failure_code(exc):
    """Fixed diagnostic code for a source/extraction failure (never a raw message)."""
    code = getattr(exc, 'code', None)
    if isinstance(code, str) and code in DOCUMENT_MESSAGES:
        return code
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return 'timeout'
    if isinstance(exc, httpx.HTTPError):
        return 'connection_failed'
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return 'invalid_data'
    return 'upstream_failure'


def failure_envelope(event, exc):
    """Safe per-document unavailable envelope: type name plus fixed code/message."""
    code = failure_code(exc)
    envelope = {'event_id': event.get('event_id'), 'url': event.get('url'),
                'status': 'unavailable', 'reason': type(exc).__name__,
                'code': code, 'message': DOCUMENT_MESSAGES[code]}
    if code in DOCUMENT_CODES:
        envelope['document_code'] = code
    return envelope
