"""Reuse one already-fresh TradingView quote row as the financial listing identity.

The service may already hold a same-symbol quote in ``quote-v4:tradingview:<symbol>``
that the current page just read. A standardized-financials read only needs the
confirmed listing (``NASDAQ:AAPL``); re-asking the scanner is redundant while that
row is still fresh *and* proves the same identity.

Everything here is a pure validator: no I/O, no cache write/delete, no fallback
chain, no price/currency/timestamp carried into financial facts. It accepts the
exact ``Store.get`` result so the caller never has to open the cache twice, and
returns the qualified symbol or ``None`` (miss -> caller keeps its original
bounded scanner path).
"""
import math
from datetime import datetime

EXCHANGES = ('NASDAQ', 'NYSE', 'AMEX', 'CBOE')
FRESH_SECONDS = 15
SOURCES = frozenset({
    'TradingView authenticated scanner',
    'TradingView scanner (anonymous)',
})


def _finite(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _aware_epoch(value):
    """Parse an ISO-8601 instant, rejecting naive/unparseable/out-of-range text."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    try:
        return parsed.timestamp()
    except (OverflowError, OSError, ValueError):
        return None


def fresh_listing_qualified(cached, symbol, now_epoch):
    """Return the confirmed ``EXCHANGE:SYMBOL`` from a fresh same-source quote row.

    ``cached`` is the raw ``(payload, updated)`` pair from ``Store.get``. Only a
    row the provider itself stamped as an authoritative TradingView scanner
    answer for this exact symbol, written less than 15s ago and retrieved less
    than 15s ago, qualifies. Anything missing, future-dated, stale, malformed,
    mismatched or degraded returns ``None``.
    """
    if not isinstance(cached, (tuple, list)) or len(cached) != 2:
        return None
    payload, updated = cached
    if not _finite(now_epoch) or not _finite(updated):
        return None
    age = now_epoch - updated
    if not 0 <= age < FRESH_SECONDS:
        return None
    if not isinstance(payload, dict):
        return None
    # Only a genuine scanner answer is listing evidence. A fallback to another
    # provider keeps that provider's identity and must not be reused here.
    if payload.get('status') not in ('ok', 'partial'):
        return None
    if not isinstance(payload.get('source'), str) or payload['source'] not in SOURCES:
        return None
    if 'fallback' in payload or payload.get('error'):
        return None
    data = payload.get('data')
    if not isinstance(data, dict):
        return None
    if data.get('ticker') != symbol:
        return None
    qualified = data.get('tradingview_symbol')
    parts = qualified.split(':') if isinstance(qualified, str) else []
    if len(parts) != 2:
        return None
    exchange, listed = parts
    if exchange not in EXCHANGES or listed != symbol:
        return None
    if data.get('listing_exchange') != exchange:
        return None
    retrieved = _aware_epoch(payload.get('retrieved_at'))
    if retrieved is None:
        return None
    if not 0 <= now_epoch - retrieved < FRESH_SECONDS:
        return None
    return qualified
