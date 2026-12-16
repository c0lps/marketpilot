"""Offline security directory name search backed by a pinned FinanceDatabase export.

The directory is a **reference snapshot**, not a security master: directory
classification, currency, MIC and exchange codes never confirm tradability,
listing status, real-time availability or local research identity. Nothing here
opens a network connection, reads the store, touches the heatmap/Service/market
data or invokes a model. The JSON file is read at most once, lazily, under a
thread lock; the module import itself reads no files.

A wrong, missing, oversized or internally inconsistent file yields one stable
``unavailable`` result with a reason code. The raw path, URL and exception text
are never included in responses.
"""
from __future__ import annotations

import hashlib
import copy
import json
import re
import threading
import unicodedata
from pathlib import Path

SCHEMA_VERSION = 'security-directory-v1'
MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 30000
MAX_RESULTS = 12
ASSET_TYPES = ('equity', 'etf')
EXCHANGES = ('NMS', 'NGM', 'NCM', 'NYQ', 'ASE', 'PCX', 'BTS')
NAME_MAX = 200
SYMBOL_PATTERN = re.compile(r'[A-Z][A-Z0-9.\-]{0,9}\Z')
MIC_PATTERN = re.compile(r'[A-Z]{4}\Z')
CURRENCY_PATTERN = re.compile(r'[A-Z]{3}\Z')
COMMIT_PATTERN = re.compile(r'[0-9a-f]{40}\Z')
SHA256_PATTERN = re.compile(r'[0-9a-f]{64}\Z')
RECORD_FIELDS = {'symbol', 'name', 'directory_asset_type', 'directory_exchange', 'mic', 'currency'}

SOURCE = 'FinanceDatabase pinned directory reference (offline)'
DATA_BASIS = 'directory_reference'
REFERENCE_STATUS = 'reference_only'
NOTE = '离线目录参考；分类/币种/交易所不代表可交易、实时或身份已确认。'
DEFAULT_PATH = Path(__file__).resolve().with_name('reference') / 'finance_directory.json'


class DirectoryUnavailable(Exception):
    """A validation failure carrying only a stable reason code."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _fail(reason):
    raise DirectoryUnavailable(reason)


def _read_bytes(path):
    """Single read hook; tests patch this to prove one read under concurrency."""
    with path.open('rb') as stream:
        return stream.read(MAX_BYTES + 1)


def _normalize(value):
    """NFKC + casefold + collapsed whitespace, for matching only."""
    text = unicodedata.normalize('NFKC', value).casefold()
    return ' '.join(text.split())


def _text(value, limit=NAME_MAX):
    return isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()


def _validate_records(records):
    entries = []
    seen = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != RECORD_FIELDS:
            _fail('directory_record_invalid')
        symbol = record['symbol']
        name = record['name']
        asset_type = record['directory_asset_type']
        exchange = record['directory_exchange']
        mic = record['mic']
        currency = record['currency']
        if not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol):
            _fail('directory_record_invalid')
        if not isinstance(name, str) or len(name) > NAME_MAX or any(c in name for c in '\t\r\n\x00'):
            _fail('directory_record_invalid')
        if not name.strip() or name != name.strip():
            _fail('directory_record_invalid')
        if asset_type not in ASSET_TYPES:
            _fail('directory_record_invalid')
        if exchange not in EXCHANGES:
            _fail('directory_record_invalid')
        if not isinstance(mic, str) or not MIC_PATTERN.fullmatch(mic):
            _fail('directory_record_invalid')
        if not isinstance(currency, str) or not CURRENCY_PATTERN.fullmatch(currency):
            _fail('directory_record_invalid')
        key = (symbol, asset_type, exchange)
        if key in seen:
            _fail('directory_duplicate_key')
        seen.add(key)
        entries.append({
            'symbol': symbol,
            'name': name,
            'directory_asset_type': asset_type,
            'directory_exchange': exchange,
            'mic': mic,
            'currency': currency,
            'candidate_id': symbol + ':' + asset_type + ':' + exchange,
            'symbol_key': symbol.casefold(),
            'name_key': _normalize(name),
        })
    return entries


def _validate(payload_bytes, max_bytes, max_records):
    if not isinstance(payload_bytes, (bytes, bytearray)) or not payload_bytes:
        _fail('directory_unreadable')
    if len(payload_bytes) > max_bytes:
        _fail('directory_too_large')
    try:
        root = json.loads(bytes(payload_bytes).decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        _fail('directory_invalid_json')
    if not isinstance(root, dict) or set(root) != {'metadata', 'records'}:
        _fail('directory_schema_mismatch')
    metadata = root['metadata']
    records = root['records']
    if not isinstance(metadata, dict) or not isinstance(records, list):
        _fail('directory_schema_mismatch')
    if metadata.get('schema_version') != SCHEMA_VERSION:
        _fail('directory_schema_mismatch')
    commit = metadata.get('commit')
    if not isinstance(commit, str) or not COMMIT_PATTERN.fullmatch(commit):
        _fail('directory_commit_invalid')
    for field in ('repository_commit_at', 'source_retrieved_at'):
        if not _text(metadata.get(field), 64):
            _fail('directory_schema_mismatch')
    source_as_of = metadata.get('source_as_of')
    # The snapshot never infers an effective date for a security record.
    if source_as_of is not None:
        _fail('directory_schema_mismatch')
    limitations = metadata.get('limitations')
    if not isinstance(limitations, list) or not limitations or not all(_text(x, 400) for x in limitations):
        _fail('directory_schema_mismatch')
    if not _text(metadata.get('source'), 200):
        _fail('directory_schema_mismatch')
    expected_hash = metadata.get('records_sha256')
    if not isinstance(expected_hash, str) or not SHA256_PATTERN.fullmatch(expected_hash):
        _fail('directory_hash_mismatch')
    counts = metadata.get('counts')
    if not isinstance(counts, dict) or type(counts.get('exported_rows')) is not int or counts['exported_rows'] != len(records):
        _fail('directory_count_mismatch')
    if not records:
        _fail('directory_schema_mismatch')
    if len(records) > max_records:
        _fail('directory_too_many_records')
    canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    if hashlib.sha256(canonical).hexdigest() != expected_hash:
        _fail('directory_hash_mismatch')
    entries = _validate_records(records)
    by_symbol = {}
    for entry in entries:
        by_symbol.setdefault(entry['symbol'], []).append(entry)
    ambiguous = sorted(symbol for symbol, rows in by_symbol.items() if len(rows) > 1)
    if 'ambiguous_symbols' in counts and (type(counts['ambiguous_symbols']) is not int or counts['ambiguous_symbols'] != len(ambiguous)):
        _fail('directory_count_mismatch')
    meta_out = {
        'source': metadata['source'],
        'source_commit': commit,
        'repository_commit_at': metadata['repository_commit_at'],
        'source_retrieved_at': metadata['source_retrieved_at'],
        'source_as_of': source_as_of,
        'data_basis': DATA_BASIS,
        'limitations': list(limitations),
    }
    return meta_out, entries, by_symbol, ambiguous


def _unavailable(reason):
    return {
        'items': [],
        'source': SOURCE,
        'status': 'unavailable',
        'source_count': 0,
        'data_basis': DATA_BASIS,
        'reason': reason,
        'metadata': {},
        'ambiguous_symbols': [],
        'note': '离线证券目录不可用；未回退到联网来源，可直接输入代码。',
    }


class SecurityDirectory:
    """Lazy, thread-safe, read-only view of one fixed directory file."""

    def __init__(self, path=DEFAULT_PATH, max_bytes=MAX_BYTES, max_records=MAX_RECORDS):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.max_records = max_records
        self._lock = threading.Lock()
        self._loaded = False
        self._metadata = {}
        self._entries = ()
        self._by_symbol = {}
        self._ambiguous = ()
        self._reason = None

    def _ready(self):
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            try:
                payload = _read_bytes(self.path)
            except FileNotFoundError:
                self._reason = 'directory_missing'
            except OSError:
                self._reason = 'directory_unreadable'
            else:
                try:
                    meta, entries, by_symbol, ambiguous = _validate(payload, self.max_bytes, self.max_records)
                except DirectoryUnavailable as error:
                    self._reason = error.reason
                except Exception:
                    self._reason = 'directory_load_failed'
                else:
                    self._metadata = meta
                    self._entries = tuple(entries)
                    self._by_symbol = by_symbol
                    self._ambiguous = tuple(ambiguous)
            self._loaded = True

    def snapshot(self):
        """Return validated metadata and row count without exposing records."""
        self._ready()
        if self._reason:
            return {'status': 'unavailable', 'reason': self._reason, 'source_count': 0}
        return {'status': 'ok', 'metadata': copy.deepcopy(self._metadata), 'source_count': len(self._entries),
                'ambiguous_symbols': list(self._ambiguous)}

    def search(self, q, aliases=None):
        """Pure substring search over the in-memory index (no regex, no eval)."""
        self._ready()
        if self._reason:
            return _unavailable(self._reason)
        query = _normalize(q) if isinstance(q, str) else ''
        if len(query) < 2:
            return self._response([], query)
        alias_hits = self._alias_hits(query, aliases)
        scored = []
        for entry in self._entries:
            rank = self._rank(entry, query, alias_hits)
            if rank is not None:
                scored.append((rank, entry['symbol'], entry['name'], entry['directory_exchange'], entry))
        scored.sort(key=lambda row: row[:4])
        return self._response([row[4] for row in scored[:MAX_RESULTS]], query)

    @staticmethod
    def _alias_hits(query, aliases):
        hits = {}
        if not isinstance(aliases, dict):
            return hits
        for code, names in aliases.items():
            if not isinstance(code, str):
                continue
            if not isinstance(names, (list, tuple)):
                continue
            for name in names:
                if not isinstance(name, str) or not name.strip():
                    continue
                normalized = _normalize(name)
                if query == normalized:
                    rank = 4
                elif normalized.startswith(query):
                    rank = 7
                elif query in normalized:
                    rank = 8
                else:
                    continue
                symbol = code.strip().upper()
                if rank < hits.get(symbol, 99):
                    hits[symbol] = rank
        return hits

    @staticmethod
    def _rank(entry, query, alias_hits):
        symbol = entry['symbol_key']
        name = entry['name_key']
        if symbol == query:
            return 0
        if name == query:
            return 1
        if symbol.startswith(query):
            return 2
        if name.startswith(query):
            return 3
        alias = alias_hits.get(entry['symbol'])
        if alias is not None:
            return alias
        if query in symbol:
            return 5
        if query in name:
            return 6
        return None

    def _response(self, entries, query):
        items = []
        ambiguous_hit = set()
        for entry in entries:
            candidates = self._by_symbol.get(entry['symbol'], ())
            ambiguous = len(candidates) > 1
            item = {
                'symbol': entry['symbol'],
                'name': entry['name'],
                'directory_asset_type': entry['directory_asset_type'],
                'directory_exchange': entry['directory_exchange'],
                'currency': entry['currency'],
                'mic': entry['mic'],
                'candidate_id': entry['candidate_id'],
                'selectable': not ambiguous,
                'directory_reference_status': REFERENCE_STATUS,
                'listing_verified': False,
            }
            if ambiguous:
                ambiguous_hit.add(entry['symbol'])
                item['ambiguity'] = {
                    'symbol': entry['symbol'],
                    'candidate_count': len(candidates),
                    'candidate_ids': [row['candidate_id'] for row in candidates],
                    'note': '同代码在离线目录中有多条分类/交易所候选；需人工核对，不能直接加入。',
                }
            items.append(item)
        return {
            'items': items,
            'source': SOURCE,
            'status': 'ok',
            'source_count': len(self._entries),
            'data_basis': DATA_BASIS,
            'metadata': {
                **{key: (list(value) if isinstance(value, list) else value) for key, value in self._metadata.items()},
            },
            'ambiguous_symbols': sorted(ambiguous_hit),
            'note': NOTE,
        }


_default_lock = threading.Lock()
_default_directory = None


def directory():
    """Return the process-wide fixed-path directory singleton."""
    global _default_directory
    if _default_directory is None:
        with _default_lock:
            if _default_directory is None:
                _default_directory = SecurityDirectory()
    return _default_directory
