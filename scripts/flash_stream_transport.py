"""Isolated consumer for an already-decoded chat-completion SSE stream.

The experimental Flash streaming comparison needs the same non-streaming body
shape the existing quick-analysis ledger expects, so this module only
reconstructs one chat body from ``httpx_sse`` events.  It performs no network
access, no retries, no cost accounting, no source fetching and no business
schema validation (the caller still runs ``validate_quick_result``).

Every rejection uses :class:`StreamContractError` with a fixed message that
never echoes the offending payload or any private text.
"""
from __future__ import annotations

import json
import time

__all__ = ['StreamContractError', 'collect_chat_stream']

_DONE = '[DONE]'
_MAX_DATA_CHARS = 1 << 20
_USAGE_FIELDS = (
    'prompt_tokens',
    'completion_tokens',
    'total_tokens',
    'prompt_cache_hit_tokens',
    'prompt_cache_miss_tokens',
)


class StreamContractError(ValueError):
    """The stream does not satisfy the agreed chat-completion contract."""


def _fail(reason):
    # ``reason`` is always a literal from this module: no payload is echoed.
    return StreamContractError('invalid chat stream: ' + reason)


def _clean_usage(raw):
    """Keep only known, non-boolean, non-negative integer usage counters."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _fail('usage is not an object')
    kept = {}
    for key in _USAGE_FIELDS:
        if key not in raw:
            continue
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            continue
        kept[key] = value
    return kept


async def collect_chat_stream(events, *, started_at=None, max_chars=65536):
    """Consume decoded SSE events into ``(body, metrics)``.

    ``events`` is an async iterable of objects exposing a ``data`` string.
    ``started_at`` is a ``time.monotonic()`` origin; it defaults to now.
    The returned body mirrors a non-streaming chat completion with the full
    concatenated text, the ``stop`` finish reason and the whitelisted usage.
    """
    if started_at is None:
        started_at = time.monotonic()
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise _fail('invalid max_chars')

    parts = []
    total = 0
    deltas = 0
    first_ms = None
    model = None
    usage = None
    finish_seen = False
    done = False

    async for event in events:
        data = getattr(event, 'data', None)
        if data is None:
            continue
        if not isinstance(data, str):
            raise _fail('event data is not text')
        if len(data) > _MAX_DATA_CHARS:
            raise _fail('event data too large')
        if done:
            # Keep draining to EOF so the HTTPX connection stays reusable, but
            # nothing is allowed to follow the terminator.
            if data.strip():
                raise _fail('event after [DONE]')
            continue
        text = data.strip()
        if not text:
            continue
        if text == _DONE:
            done = True
            continue
        try:
            payload = json.loads(text)
        except ValueError:
            raise _fail('malformed JSON') from None
        if not isinstance(payload, dict):
            raise _fail('payload is not an object')
        if 'error' in payload:
            raise _fail('provider error object')

        if model is None:
            candidate = payload.get('model')
            if isinstance(candidate, str) and candidate:
                model = candidate

        usage_raw = payload.get('usage')
        if usage_raw is not None and not isinstance(usage_raw, dict):
            raise _fail('usage is not an object')

        choices = payload.get('choices')
        if not isinstance(choices, list):
            raise _fail('choices is not a list')

        if len(choices) == 0:
            # Legacy independent usage-only chunk.
            cleaned = _clean_usage(usage_raw)
            if cleaned is None:
                raise _fail('empty choices without usage')
            usage = cleaned
            continue
        if len(choices) != 1:
            raise _fail('multiple choices')

        choice = choices[0]
        if not isinstance(choice, dict):
            raise _fail('choice is not an object')
        index = choice.get('index')
        if isinstance(index, bool) or not isinstance(index, int) or index != 0:
            raise _fail('non-zero choice index')

        delta = choice.get('delta')
        if not isinstance(delta, dict):
            raise _fail('delta is not an object')

        finish = choice.get('finish_reason')
        if finish is not None and finish != 'stop':
            raise _fail('unsupported finish_reason')
        if finish is not None and finish_seen:
            raise _fail('duplicate finish_reason')

        for key in ('reasoning_content', 'refusal'):
            value = delta.get(key)
            if value is None or value == '':
                continue
            raise _fail('unsupported ' + key)
        if delta.get('tool_calls'):
            raise _fail('unsupported tool_calls')

        role = delta.get('role')
        if role is not None and role != 'assistant':
            raise _fail('unexpected role')

        content = delta.get('content')
        if content is not None and not isinstance(content, str):
            raise _fail('content is not text')

        if usage_raw is not None:
            usage = _clean_usage(usage_raw)

        if content:
            if finish_seen:
                raise _fail('content after finish_reason')
            deltas += 1
            total += len(content)
            if total > max_chars:
                raise _fail('content exceeds max_chars')
            parts.append(content)
            if first_ms is None:
                first_ms = (time.monotonic() - started_at) * 1000.0

        if finish is not None:
            finish_seen = True

    if not done:
        raise _fail('missing [DONE]')
    if not finish_seen:
        raise _fail('missing stop finish_reason')
    if not parts:
        raise _fail('empty assistant output')
    if not usage:
        raise _fail('missing usage')

    body = {
        'choices': [{
            'message': {'role': 'assistant', 'content': ''.join(parts)},
            'finish_reason': 'stop',
        }],
        'usage': usage,
    }
    if model is not None:
        body['model'] = model
    metrics = {
        'first_content_ms': first_ms if first_ms is not None else 0.0,
        'content_deltas': deltas,
        'content_chars': total,
    }
    return body, metrics
