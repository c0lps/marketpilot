"""Local conservative LLM reservation ledger (NOT a platform hard cap).

This is a small, local, shared SQLite ledger that lives beside the cache store
(``cache.sqlite3``, its own tables). It exists so MarketPilot can refuse or
pre-reserve a paid model request *before* HTTP, and settle it afterwards from
the provider's real ``usage``. It is explicitly **not** a DeepSeek account
balance or a platform-enforced limit: the provider can always bill for requests
this ledger never saw (native Dexter, other tools), and the amounts here are
local estimates, not an invoice.

Persisted metadata only: model, purpose, amounts, day, timestamps and the
provider usage counters. Never prompts, responses, URLs or credentials.

Consistency rules enforced here:
  * one host request may ask for at most ``MAX_REQUEST_OUTPUT`` output tokens —
    this is a local per-request ceiling, not the model's official maximum;
  * only the official https DeepSeek host may be priced or called;
  * the whole reserve/settle/config path runs in one ``BEGIN IMMEDIATE``
    transaction, so two callers can never both consume the last of the day;
  * an open reservation from *any* day still occupies the day's amount, so a
    restart or day rollover cannot make committed money disappear;
  * a settlement that cannot be proven from real usage keeps the full
    reservation and flags review instead of pretending the call was cheap.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .config import DATA

SHANGHAI = ZoneInfo('Asia/Shanghai')
OFFICIAL_HOST = 'api.deepseek.com'
OFFICIAL_PATHS = ('', '/v1')
MONEY = Decimal('0.000001')
CURRENCY = 'CNY'
RESERVE_INPUT_FLOOR = 8192          # conservative token floor added to request bytes
# Host-side single-request ceiling. This is deliberately *not* the model's
# documented maximum (384K): the local ledger must stay small and verifiable.
MAX_REQUEST_OUTPUT = 8192
PRICING_CHECKED_AT = '2026-10-09'
PRICING_SOURCE = 'https://api-docs.deepseek.com/zh-cn/quick_start/pricing/'
MAX_DAILY_LIMIT = Decimal('1000')

# Peak CNY per 1M tokens, read from the official pricing page on 2026-10-09.
# Unknown models intentionally have no price so no call is estimated or made.
# ``max_output`` mirrors the local per-request ceiling, never the provider max.
PRICES = {
    'deepseek-v4-pro': {'cache_hit': Decimal('0.30'), 'cache_miss': Decimal('9'), 'output': Decimal('27'), 'max_output': MAX_REQUEST_OUTPUT},
    'deepseek-flash': {'cache_hit': Decimal('0.04'), 'cache_miss': Decimal('2'), 'output': Decimal('8'), 'max_output': MAX_REQUEST_OUTPUT},
}

FINAL_STATUSES = ('settled', 'uncertain', 'over_reserved')
# Unprovable-cost rows are reported across every day. The list stays bounded
# (the status payload must remain small) but its total count is queried
# separately, so a LIMIT can never make the real number disappear.
PENDING_STATUSES = ('uncertain', 'over_reserved')
PENDING_LIMIT = 50
KNOWN_REASONS = frozenset({
    'request_not_ok', 'usage_missing', 'usage_invalid', 'usage_inconsistent',
    'usage_incomplete_cache', 'unknown_model', 'exceeded_reservation',
})
REASON_UNKNOWN = 'unknown'

DISCLAIMER = '本机保守预留控制，非平台账户硬上限；金额为本地估算，不是账单。'
PRICING_BASIS = 'local_conservative_estimate_not_invoice'


class LLMBudgetError(RuntimeError):
    """A paid request was refused (or the ledger cannot prove room for it)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def today_key(moment=None):
    moment = moment or datetime.now(SHANGHAI)
    return moment.astimezone(SHANGHAI).date().isoformat()


def _money(value):
    return Decimal(value).quantize(MONEY, rounding='ROUND_HALF_UP')


def _as_decimal(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        if value != value or value in (float('inf'), float('-inf')):
            return None
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            parsed = Decimal(value.strip())
        except Exception:
            return None
        return parsed if parsed.is_finite() else None
    return None


def _non_negative_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _money_text(value):
    """Strict amount text: ``None`` for missing/invalid, never a made-up 0."""
    amount = _as_decimal(value)
    return None if amount is None else str(amount)


def _reason_code(detail):
    """Reduce persisted ``detail`` to a known reason code.

    Only a reason from :data:`KNOWN_REASONS` may leave this module. Raw JSON,
    arbitrary text, exception strings and any other marker degrade to
    :data:`REASON_UNKNOWN` and are never echoed into an API response.
    """
    if not isinstance(detail, str) or not detail:
        return REASON_UNKNOWN
    try:
        parsed = json.loads(detail)
    except (ValueError, TypeError):
        return REASON_UNKNOWN
    if not isinstance(parsed, dict):
        return REASON_UNKNOWN
    reason = parsed.get('reason')
    return reason if isinstance(reason, str) and reason in KNOWN_REASONS else REASON_UNKNOWN


def _text_only_content(content):
    """Only text content can be conservatively bounded from UTF-8 bytes.

    A string (or ``None`` for tool/assistant turns) is fine; an image/audio or
    any non-text content part cannot be estimated by bytes and is rejected.
    """
    if content is None or isinstance(content, str):
        return True
    if isinstance(content, list):
        for part in content:
            if not isinstance(part, dict) or part.get('type') != 'text' or not isinstance(part.get('text'), str):
                return False
        return True
    return False


def estimable(payload):
    """True only when the request is text-only and byte-estimable."""
    if not isinstance(payload, dict):
        return False
    messages = payload.get('messages')
    if not isinstance(messages, list):
        return False
    for message in messages:
        if not isinstance(message, dict):
            return False
        if not _text_only_content(message.get('content')):
            return False
    return True


def requested_output(payload, max_tokens=None):
    """Resolve the single-request output ceiling, or raise ``LLMBudgetError``.

    Rejects booleans, non-integers, non-positive values, anything above
    ``MAX_REQUEST_OUTPUT``, and a payload that carries both ``max_tokens`` and
    ``max_completion_tokens`` (or a parameter that contradicts the body).
    """
    if isinstance(payload, dict) and payload.get('max_completion_tokens') is not None:
        raise LLMBudgetError('max_tokens_conflict', 'max_tokens 与 max_completion_tokens 不能同时使用')
    supplied = max_tokens
    if isinstance(payload, dict) and payload.get('max_tokens') is not None:
        body = payload.get('max_tokens')
        if supplied is not None and supplied != body:
            raise LLMBudgetError('max_tokens_conflict', 'max_tokens 参数与请求体不一致')
        supplied = body
    if supplied is None:
        return MAX_REQUEST_OUTPUT
    if isinstance(supplied, bool) or not isinstance(supplied, int):
        raise LLMBudgetError('max_tokens_invalid', 'max_tokens 必须是整数')
    if supplied <= 0:
        raise LLMBudgetError('max_tokens_invalid', 'max_tokens 必须大于 0')
    if supplied > MAX_REQUEST_OUTPUT:
        raise LLMBudgetError('max_tokens_over_cap', f'本机单次 max_tokens 上限为 {MAX_REQUEST_OUTPUT}')
    return supplied


class LLMBudget:
    """Shared local reservation ledger.

    All public mutators are synchronous and safe to call from a worker thread
    (``asyncio.to_thread``). Every read/modify path opens exactly one
    ``BEGIN IMMEDIATE`` transaction so policy reads, room checks, the insert and
    the later settlement cannot interleave with another caller.
    """

    def __init__(self, directory=DATA):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db = self.directory / 'cache.sqlite3'
        with self._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS llm_budget_config (key TEXT PRIMARY KEY, value TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS llm_budget_ledger (id TEXT PRIMARY KEY, day TEXT, status TEXT, model TEXT, purpose TEXT, reserved TEXT, settled TEXT, created REAL, updated REAL, detail TEXT)')
            db.execute('CREATE INDEX IF NOT EXISTS llm_budget_ledger_day ON llm_budget_ledger(day)')

    def _connect(self):
        # isolation_level=None: this module opens explicit transactions.
        return sqlite3.connect(self.db, timeout=15, isolation_level=None)

    def _tx(self):
        db = self._connect()
        db.execute('BEGIN IMMEDIATE')
        return db

    @staticmethod
    def _close(db, commit=True):
        try:
            if commit:
                db.execute('COMMIT')
        finally:
            db.close()

    @staticmethod
    def _rollback(db):
        try:
            db.execute('ROLLBACK')
        except Exception:
            pass

    # ---------------------------------------------------------------- config
    @staticmethod
    def _config_db(db, key):
        row = db.execute('SELECT value FROM llm_budget_config WHERE key=?', (key,)).fetchone()
        return row[0] if row else None

    @staticmethod
    def _set_config_db(db, key, value):
        if value is None:
            db.execute('DELETE FROM llm_budget_config WHERE key=?', (key,))
        else:
            db.execute('INSERT OR REPLACE INTO llm_budget_config VALUES (?,?)', (key, str(value)))

    def _policy_db(self, db):
        limit = _as_decimal(self._config_db(db, 'daily_limit_cny'))
        review = self._config_db(db, 'needs_review') == '1'
        return limit, review

    def _policy(self):
        db = self._tx()
        try:
            limit, review = self._policy_db(db)
            self._close(db)
            return limit, review
        except BaseException:
            self._rollback(db)
            db.close()
            raise

    def daily_limit(self):
        """Configured daily amount in CNY, or ``None`` when the user never set one."""
        return self._policy()[0]

    def review_required(self):
        return self._policy()[1]

    def set_daily_limit(self, value):
        """User-explicit daily amount. Rejects bool/NaN/negative/>1000.

        ``0`` means paused. Setting a value is also the explicit user action that
        clears a pending ``needs_review`` flag left by a conservative settlement.
        The amount, the cleared flag and the timestamp change in one transaction
        so a concurrent reserve can never observe a half-applied policy.
        """
        if isinstance(value, bool) or value is None:
            raise ValueError('日金额必须是数字，不能是布尔值或空值')
        amount = _as_decimal(value)
        if amount is None:
            raise ValueError('日金额必须是有限数字')
        if amount < 0:
            raise ValueError('日金额不能为负数')
        if amount > MAX_DAILY_LIMIT:
            raise ValueError(f'日金额上限为 {MAX_DAILY_LIMIT} 元')
        db = self._tx()
        try:
            self._set_config_db(db, 'daily_limit_cny', _money(amount))
            self._set_config_db(db, 'needs_review', None)
            self._set_config_db(db, 'updated_at', datetime.now(SHANGHAI).isoformat())
            self._close(db)
        except BaseException:
            self._rollback(db)
            db.close()
            raise
        return self.status()

    # --------------------------------------------------------------- pricing
    @staticmethod
    def official_base(base):
        """Only the official https DeepSeek endpoint may be priced or called.

        Accepts exactly ``https://api.deepseek.com`` and
        ``https://api.deepseek.com/v1``: no http, userinfo, fragment, query,
        non-default port, subdomain look-alike or extra path.
        """
        if not base or not isinstance(base, str):
            return False
        try:
            parts = urlsplit(base.strip())
        except ValueError:
            return False
        if parts.scheme != 'https':
            return False
        if parts.hostname != OFFICIAL_HOST:
            return False
        if parts.username or parts.password:
            return False
        if parts.fragment or parts.query:
            return False
        if parts.port not in (None, 443):
            return False
        return parts.path in OFFICIAL_PATHS

    def pricing(self, model, base=None):
        if base is not None and not self.official_base(base):
            return None
        return PRICES.get(str(model or '').strip())

    def unknown_pricing(self, model, base=None):
        return self.pricing(model, base) is None

    def _amount(self, price, payload, output_tokens):
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        input_tokens = len(raw) + RESERVE_INPUT_FLOOR
        return _money((Decimal(input_tokens) * price['cache_miss'] + Decimal(output_tokens) * price['output']) / Decimal(1000000))

    def estimate(self, model, payload, max_tokens=None, base=None):
        """Conservative pre-request estimate at the cache-miss price.

        Input tokens are the exact UTF-8 byte length of the request JSON plus a
        fixed floor, because a byte is a conservative lower bound on a token for
        JSON/ASCII and the provider has not been asked yet. Output is reserved at
        the request's ``max_tokens`` (``MAX_REQUEST_OUTPUT`` when absent), never
        at cache-hit price and never beyond the local per-request ceiling.
        Returns ``None`` when the model/endpoint is not officially priced or the
        request is not text-only byte-estimable — such calls must not be
        estimated or attempted.
        """
        price = self.pricing(model, base)
        if price is None:
            return None
        if not estimable(payload):
            return None
        output_tokens = requested_output(payload, max_tokens)
        return self._amount(price, payload, output_tokens)

    # ---------------------------------------------------------------- ledger
    def _totals(self, db, day):
        rows = db.execute('SELECT status, reserved, settled FROM llm_budget_ledger WHERE day=?', (day,)).fetchall()
        charged = Decimal(0)
        reserved = Decimal(0)
        uncertain = Decimal(0)
        for status, estimated, settled in rows:
            estimated = _as_decimal(estimated) or Decimal(0)
            settled = _as_decimal(settled) or Decimal(0)
            if status == 'settled':
                charged += settled
            elif status == 'over_reserved':
                charged += settled or estimated
            elif status == 'reserved':
                charged += estimated
                reserved += estimated
            elif status == 'uncertain':
                charged += settled or estimated
                uncertain += settled or estimated
        return {'charged': _money(charged), 'reserved_open': _money(reserved), 'uncertain': _money(uncertain)}

    @staticmethod
    def _open_reserved(db, exclude_day=None):
        """Sum of still-open reservations; optionally excluding the current day."""
        if exclude_day is None:
            rows = db.execute("SELECT reserved FROM llm_budget_ledger WHERE status='reserved'").fetchall()
        else:
            rows = db.execute("SELECT reserved FROM llm_budget_ledger WHERE status='reserved' AND day<>?", (exclude_day,)).fetchall()
        total = Decimal(0)
        for (value,) in rows:
            total += _as_decimal(value) or Decimal(0)
        return _money(total)

    def reserve(self, model, purpose, payload, max_tokens=None, base=None):
        """Atomically check room and record a reservation. Returns its id.

        Raises :class:`LLMBudgetError` with a stable ``code`` when the request
        must not be sent: unknown model/endpoint, non-text input, an invalid or
        over-cap ``max_tokens``, unset amount, pause, pending review, or
        insufficient remaining amount.
        """
        price = self.pricing(model, base)
        if price is None:
            raise LLMBudgetError('unknown_pricing', '模型或接口不在官方定价表内，已拒绝估价与调用')
        if not estimable(payload):
            raise LLMBudgetError('unestimable_input', '请求含非文本内容，无法按字节保守估价，已拒绝')
        output_tokens = requested_output(payload, max_tokens)
        amount = self._amount(price, payload, output_tokens)
        day = today_key()
        reservation = str(uuid.uuid4())
        db = self._tx()
        try:
            limit, review = self._policy_db(db)
            if limit is None:
                raise LLMBudgetError('budget_unset', '尚未设置本机日金额，已拒绝所有收费请求；可在研究台显式设置')
            if limit == 0:
                raise LLMBudgetError('budget_paused', '本机日金额为 0，收费请求已暂停')
            if review:
                raise LLMBudgetError('needs_review', '存在无法核实的保守计费记录，需用户重新确认日金额后再继续')
            totals = self._totals(db, day)
            # Today's charged already includes today's open reservations; other
            # days' open reservations still occupy the amount after a restart.
            committed = totals['charged'] + self._open_reserved(db, exclude_day=day)
            if committed + amount > limit:
                raise LLMBudgetError('budget_exceeded', '当日额度不足，已拒绝请求（本机保守预留，不是平台硬限额）')
            now_ts = time.time()
            db.execute('INSERT INTO llm_budget_ledger VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (reservation, day, 'reserved', str(model), str(purpose or ''), str(amount), None, now_ts, now_ts,
                        json.dumps({'estimate_basis': 'request_bytes+floor+cache_miss_rate',
                                    'output_tokens': output_tokens,
                                    'pricing_basis': PRICING_BASIS}, ensure_ascii=False)))
            self._close(db)
        except BaseException:
            self._rollback(db)
            db.close()
            raise
        return reservation

    def _actual(self, price, usage, status):
        """Return ``(amount, reason)``; ``amount`` is ``None`` when unprovable."""
        if status != 'ok':
            return None, 'request_not_ok'
        if not isinstance(usage, dict):
            return None, 'usage_missing'
        prompt = usage.get('prompt_tokens')
        completion = usage.get('completion_tokens')
        hit = usage.get('prompt_cache_hit_tokens')
        miss = usage.get('prompt_cache_miss_tokens')
        total = usage.get('total_tokens')
        present = (prompt, completion, hit, miss, total)
        if any(f is not None and not _non_negative_int(f) for f in present):
            return None, 'usage_invalid'
        if prompt is None or completion is None:
            return None, 'usage_missing'
        if total is not None and total != prompt + completion:
            return None, 'usage_inconsistent'
        if hit is None and miss is None:
            # Both cache counters absent: conservatively bill the whole prompt
            # as a cache miss instead of inventing a cheaper split.
            hit, miss = 0, prompt
        elif hit is None or miss is None:
            return None, 'usage_incomplete_cache'
        if hit + miss != prompt:
            return None, 'usage_inconsistent'
        return _money((Decimal(hit) * price['cache_hit'] + Decimal(miss) * price['cache_miss'] + Decimal(completion) * price['output']) / Decimal(1000000)), None

    def settle(self, reservation, usage, status='ok'):
        """Settle a reservation from the provider's real ``usage``.

        Missing/invalid usage, a failed or cancelled request, or an actual amount
        above the reservation is never reported as ``0``: it keeps the
        conservative reservation, is marked ``uncertain``/``over_reserved``, and
        raises the review flag inside the same transaction so it blocks further
        charged requests instead of pretending to be a bill. Already-final rows
        are never rewritten to a smaller amount (idempotent).
        """
        db = self._tx()
        try:
            row = db.execute('SELECT model, reserved, settled, status FROM llm_budget_ledger WHERE id=?', (reservation,)).fetchone()
            if row is None:
                self._rollback(db)
                db.close()
                return None
            model, reserved_text, settled_text, current = row
            reserved = _as_decimal(reserved_text) or Decimal(0)
            if current in FINAL_STATUSES:
                # Idempotent: a duplicate settle keeps the original outcome.
                self._rollback(db)
                db.close()
                settled = _as_decimal(settled_text)
                return {'id': reservation, 'status': current,
                        'settled_cny': str(settled) if settled is not None else str(reserved),
                        'reserved_cny': str(reserved), 'idempotent': True}
            price = self.pricing(model)
            actual, reason = (None, 'unknown_model') if price is None else self._actual(price, usage, status)
            if actual is None:
                # Conservative: keep the whole reservation counted and block
                # further charged calls until the user re-confirms the amount.
                self._write(db, reservation, 'uncertain', reserved, reserved, {'reason': reason, 'pricing_basis': PRICING_BASIS})
                self._set_config_db(db, 'needs_review', '1')
                self._close(db)
                return {'id': reservation, 'status': 'uncertain', 'settled_cny': str(reserved), 'reason': reason}
            if actual > reserved:
                self._write(db, reservation, 'over_reserved', reserved, actual, {'reason': 'exceeded_reservation', 'pricing_basis': PRICING_BASIS})
                self._set_config_db(db, 'needs_review', '1')
                self._close(db)
                return {'id': reservation, 'status': 'over_reserved', 'settled_cny': str(actual), 'reserved_cny': str(reserved)}
            self._write(db, reservation, 'settled', reserved, actual, {'pricing_basis': PRICING_BASIS})
            self._close(db)
            return {'id': reservation, 'status': 'settled', 'settled_cny': str(actual), 'reserved_cny': str(reserved)}
        except BaseException:
            self._rollback(db)
            db.close()
            raise

    @staticmethod
    def _write(db, reservation, status, reserved, settled, detail):
        db.execute('UPDATE llm_budget_ledger SET status=?, settled=?, updated=?, detail=? WHERE id=?',
                   (status, str(settled), time.time(), json.dumps(detail, ensure_ascii=False), reservation))

    def release(self, reservation):
        """Unknown-cost safe release: never treats a cancelled call as free."""
        return self.settle(reservation, None, 'cancelled')

    def status(self):
        """Read-only snapshot: policy, today's totals/recent and every-dates pending.

        Policy, today's totals, the 50 most recent rows of today and the
        unprovable-cost records from *all* days are read inside one transaction,
        so the amounts and the review rows describe the same instant. Pending
        rows used to be filtered out of today's 50-row window: an older
        uncertain charge disappeared as soon as 50 newer rows existed, and a
        previous day's charge was never shown at all. The list is now selected
        directly and its global count is queried on its own, so
        ``pending_unknown_count`` stays truthful even when the returned list is
        truncated at :data:`PENDING_LIMIT`.
        """
        day = today_key()
        db = self._tx()
        try:
            limit, review = self._policy_db(db)
            totals = self._totals(db, day)
            reserved_open = self._open_reserved(db)
            committed = _money(totals['charged'] + self._open_reserved(db, exclude_day=day))
            rows = db.execute('SELECT id, status, model, purpose, reserved, settled, created, day FROM llm_budget_ledger WHERE day=? ORDER BY created DESC, id DESC LIMIT 50', (day,)).fetchall()
            pending_rows = db.execute(
                'SELECT id, day, status, model, purpose, reserved, settled, created, detail FROM llm_budget_ledger '
                'WHERE status IN (?, ?) ORDER BY created DESC, id DESC LIMIT ?',
                (*PENDING_STATUSES, PENDING_LIMIT)).fetchall()
            pending_count = db.execute(
                'SELECT COUNT(*) FROM llm_budget_ledger WHERE status IN (?, ?)',
                PENDING_STATUSES).fetchone()[0]
            self._close(db)
        except BaseException:
            self._rollback(db)
            db.close()
            raise
        charged = totals['charged']
        remaining = None if limit is None else max(Decimal(0), limit - committed)
        items = [{'id': row[0], 'status': row[1], 'model': row[2], 'purpose': row[3],
                  'reserved_cny': _money_text(row[4]), 'settled_cny': _money_text(row[5]),
                  'created': row[6], 'day': row[7]} for row in rows]
        pending = [{'id': row[0], 'day': row[1], 'status': row[2], 'model': row[3], 'purpose': row[4],
                    'reserved_cny': _money_text(row[5]), 'settled_cny': _money_text(row[6]),
                    'created': row[7], 'reason_code': _reason_code(row[8])} for row in pending_rows]
        return {
            'currency': CURRENCY,
            'day': day,
            'day_boundary': 'Asia/Shanghai',
            'configured': limit is not None,
            'daily_limit': None if limit is None else str(limit),
            'charged_today': str(charged),
            'committed': str(committed),
            'reserved_open': str(reserved_open),
            'uncertain_today': str(totals['uncertain']),
            'remaining': None if remaining is None else str(remaining),
            'paused': limit == 0,
            'needs_review': review,
            'max_request_output': MAX_REQUEST_OUTPUT,
            'pricing_basis': PRICING_BASIS,
            'pending_unknown_charges': pending,
            'pending_unknown_count': int(pending_count),
            'pending_unknown_limit': PENDING_LIMIT,
            'pending_unknown_truncated': int(pending_count) > len(pending),
            'recent': items,
            'pricing': {model: {k: str(v) for k, v in price.items()} for model, price in PRICES.items()},
            'pricing_checked_at': PRICING_CHECKED_AT,
            'pricing_source': PRICING_SOURCE,
            'disclaimer': DISCLAIMER,
        }

    def close(self):
        return None
