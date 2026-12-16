"""Pure URL admission policy for public issuer documents.

No network access, no cache, no model call. Passing this policy only means
"a fetch of a public document may be attempted"; it never means the source is
primary or that any fact is verified.

Verified first-party hosts (provenance recorded in
docs/ISSUER_DOCUMENT_POLICY_20261021.md):
- www.apple.com: newsroom PDFs only, linked from
  https://www.apple.com/newsroom/2025/10/apple-reports-fourth-quarter-results/
  Dated network/parser results are kept in the acceptance record.
- assets-ir.tesla.com / digitalassets.tesla.com: exact issuer-exclusive hosts
  linked by the https://ir.tesla.com/ quarterly table (2025Q3+ / 2025Q1 and
  earlier). Availability is NOT claimed: the local IR HTML returned 403.
- cdn-dynmedia-1.microsoft.com: only the exact ``/is/content/microsoftcorp/``
  path prefix, linked by the
  https://www.microsoft.com/investor/reports/ar25/download-center/index.html
  download page (2025 annual report DOCX, 1044155 bytes, verified 2026-10-22).
  Other tenants/paths on that CDN are refused; Office Online and aka.ms
  redirects are not admitted.

Not admitted on purpose: the NVIDIA shared q4 CDN tenant (unconfirmed from a
primary dynamic page). No wildcard, suffix or substring host matching.
"""
import re
from urllib.parse import parse_qsl, unquote, urlparse
from .social_material import CREDENTIAL_QUERY_KEYS as _SOCIAL_CREDENTIAL_QUERY_KEYS

MAX_DOCUMENT_URL_LENGTH = 4096

INVALID_DOCUMENT_URL = '材料链接格式无效'
CREDENTIAL_DOCUMENT_URL = '不接收带凭据的材料链接'
RESTRICTED_DOCUMENT_HOST = '仅支持已列出的公开官方/新闻站点；不抓取Bloomberg、X、Reddit受限内容'
INVALID_DOCUMENT_PATH = '材料链接路径无效'

EXTRA_CREDENTIAL_QUERY_KEYS = frozenset({
    'client_secret', 'refresh_token', 'id_token', 'auth_token', 'session_token',
    'sig', 'x-amz-signature', 'x-amz-credential', 'x-goog-signature', 'x-api-key',
})
CREDENTIAL_QUERY_KEYS = _SOCIAL_CREDENTIAL_QUERY_KEYS | EXTRA_CREDENTIAL_QUERY_KEYS

# Exact issuer hosts only. `path_prefix` is compared against the raw URL path.
ISSUER_DOCUMENT_RULES = {
    'www.apple.com': {
        'issuer': 'Apple',
        'path_prefix': '/newsroom/pdfs/',
        'source': 'https://www.apple.com/newsroom/2025/10/apple-reports-fourth-quarter-results/',
    },
    'assets-ir.tesla.com': {
        'issuer': 'Tesla',
        'path_prefix': '/',
        'source': 'https://ir.tesla.com/',
    },
    'digitalassets.tesla.com': {
        'issuer': 'Tesla',
        'path_prefix': '/',
        'source': 'https://ir.tesla.com/',
    },
    'cdn-dynmedia-1.microsoft.com': {
        'issuer': 'Microsoft',
        'path_prefix': '/is/content/microsoftcorp/',
        'source': 'https://www.microsoft.com/investor/reports/ar25/download-center/index.html',
    },
}

_HOSTNAME = re.compile(r'^(?!-)[A-Za-z0-9-]{1,63}(?<!-)(?:\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$')
_FORBIDDEN_RAW = re.compile(r'[\x00-\x20\x7f\\]')
_FORBIDDEN_DECODED = re.compile(r'[\x00-\x1f\x7f\\]')


def _invalid(message):
    raise ValueError(message)


def _credential_key(key):
    return str(key or '').strip().casefold() in CREDENTIAL_QUERY_KEYS


def _has_credential_pairs(pairs):
    # Only the key is inspected; credential values are never read or echoed.
    return any(_credential_key(key) for key, _ in pairs)


def _safe_path(raw_path):
    path = raw_path or '/'
    lowered = path.casefold()
    if '%25' in path or '%2f' in lowered or '%5c' in lowered:
        return False
    try:
        decoded = unquote(path, errors='strict')
    except (UnicodeDecodeError, ValueError):
        return False
    if ';' in decoded or _FORBIDDEN_DECODED.search(decoded):
        return False
    return not any(segment in ('.', '..') for segment in decoded.split('/'))


def validate_public_document_url(url, legacy_hosts):
    """Return `url` unchanged when it is an allowed public document URL."""
    if not isinstance(url, str) or not url or len(url) > MAX_DOCUMENT_URL_LENGTH:
        _invalid(INVALID_DOCUMENT_URL)
    if _FORBIDDEN_RAW.search(url):
        _invalid(INVALID_DOCUMENT_URL)
    try:
        parsed = urlparse(url)
    except ValueError:
        _invalid(INVALID_DOCUMENT_URL)
    try:
        port = parsed.port
    except ValueError:
        _invalid(INVALID_DOCUMENT_URL)
    if parsed.username or parsed.password:
        _invalid(CREDENTIAL_DOCUMENT_URL)
    if _has_credential_pairs(parse_qsl(parsed.query, keep_blank_values=True)):
        _invalid(CREDENTIAL_DOCUMENT_URL)
    fragment_query = parsed.fragment.split('?', 1)[-1].lstrip('?')
    if _has_credential_pairs(parse_qsl(fragment_query, keep_blank_values=True)):
        _invalid(CREDENTIAL_DOCUMENT_URL)
    if parsed.scheme != 'https' or port not in (None, 443):
        _invalid(RESTRICTED_DOCUMENT_HOST)
    host = parsed.hostname or ''
    if not host or not _HOSTNAME.match(host):
        _invalid(RESTRICTED_DOCUMENT_HOST)
    if parsed.params:
        _invalid(INVALID_DOCUMENT_PATH)
    path = parsed.path or '/'
    if host in legacy_hosts:
        if not _safe_path(path):
            _invalid(INVALID_DOCUMENT_PATH)
        return url
    rule = ISSUER_DOCUMENT_RULES.get(host)
    if rule is None:
        _invalid(RESTRICTED_DOCUMENT_HOST)
    if not _safe_path(path) or not path.startswith(rule['path_prefix']):
        _invalid(INVALID_DOCUMENT_PATH)
    return url
