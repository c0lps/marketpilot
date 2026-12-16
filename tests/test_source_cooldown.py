"""单元测试：source_retry_remaining 的纯计算边界。"""
import copy, math, time
from datetime import datetime, timezone

import pytest

from marketpilot.source_cooldown import source_retry_remaining

BASE = datetime(2026, 10, 24, 0, 0, 0, tzinfo=timezone.utc)
BASE_EPOCH = BASE.timestamp()


def health(**overrides):
    value = {
        'status': 'unavailable',
        'error': 'rate_limited',
        'backoff_seconds': 60,
        'last_attempt': '2026-10-24T00:00:00Z',
    }
    value.update(overrides)
    return value


@pytest.mark.parametrize('code', ['access_denied', 'rate_limited', 'source_backoff'])
def test_three_cooldown_errors_are_counted(code):
    assert source_retry_remaining(health(error=code), at=BASE_EPOCH + 10) == 50.0


@pytest.mark.parametrize('elapsed,expected', [
    (0, 60.0),
    (10, 50.0),
    (59.5, 0.5),
    (60, 0.0),
    (120, 0.0),
])
def test_partial_exact_and_past_expiry(elapsed, expected):
    assert source_retry_remaining(health(), at=BASE_EPOCH + elapsed) == expected


def test_z_and_offset_forms_are_equivalent():
    zulu = health(last_attempt='2026-10-24T00:00:00Z')
    utc = health(last_attempt='2026-10-24T00:00:00+00:00')
    shifted = health(last_attempt='2026-10-24T08:00:00+08:00')
    at = BASE_EPOCH + 10
    assert source_retry_remaining(zulu, at=at) == 50.0
    assert source_retry_remaining(utc, at=at) == source_retry_remaining(zulu, at=at)
    assert source_retry_remaining(shifted, at=at) == source_retry_remaining(zulu, at=at)


def test_future_last_attempt_is_capped_at_full_backoff():
    future = datetime.fromtimestamp(BASE_EPOCH + 30, tz=timezone.utc).isoformat()
    assert source_retry_remaining(health(last_attempt=future), at=BASE_EPOCH) == 60.0


@pytest.mark.parametrize('overrides', [
    {'status': 'ok'},
    {'status': 'unknown'},
    {'status': 'unavailable', 'error': 'timeout'},
    {'error': 'invalid_data'},
    {'status': None},
])
def test_non_cooldown_status_or_error_is_zero(overrides):
    assert source_retry_remaining(health(**overrides), at=BASE_EPOCH) == 0.0


def test_non_dict_health_is_zero():
    for value in (None, [], (), '', object(), 'unavailable'):
        assert source_retry_remaining(value, at=BASE_EPOCH) == 0.0


@pytest.mark.parametrize('delay', [True, False, None, '60', float('nan'),
                                   float('inf'), float('-inf'), 0, 0.0, -60, -0.5])
def test_invalid_backoff_seconds_is_zero(delay):
    assert source_retry_remaining(health(backoff_seconds=delay), at=BASE_EPOCH) == 0.0


@pytest.mark.parametrize('delay,expected', [(0.5, 0.5), (1800, 1800.0), (60.0, 60.0)])
def test_valid_backoff_seconds(delay, expected):
    assert source_retry_remaining(health(backoff_seconds=delay), at=BASE_EPOCH) == expected


@pytest.mark.parametrize('attempt', [
    None,
    '2026-10-24',
    '2026-10-24T00:00:00',
    'not-a-time',
    '',
    1761264000,
    datetime(2026, 10, 24, 0, 0, 0),
    {'iso': '2026-10-24T00:00:00Z'},
])
def test_missing_naive_or_bad_last_attempt_is_zero(attempt):
    assert source_retry_remaining(health(last_attempt=attempt), at=BASE_EPOCH) == 0.0


def test_missing_last_attempt_is_zero():
    value = health()
    value.pop('last_attempt')
    assert source_retry_remaining(value, at=BASE_EPOCH) == 0.0


@pytest.mark.parametrize('at', [True, False, float('nan'), float('inf'),
                                float('-inf'), '2026-10-24T00:00:00Z'])
def test_invalid_at_is_zero(at):
    assert source_retry_remaining(health(), at=at) == 0.0


def test_default_at_uses_current_time(monkeypatch):
    monkeypatch.setattr(time, 'time', lambda: BASE_EPOCH + 10)
    assert source_retry_remaining(health()) == 50.0


def test_input_health_is_not_mutated():
    value = health()
    snapshot = copy.deepcopy(value)
    source_retry_remaining(value, at=BASE_EPOCH + 10)
    assert value == snapshot
    assert source_retry_remaining(health(error='rate_limited', backoff_seconds=60),
                                  at=float('nan')) == 0.0


def test_result_is_float_and_bounded():
    result = source_retry_remaining(health(), at=BASE_EPOCH - 1000)
    assert isinstance(result, float)
    assert 0.0 <= result <= 60.0
    assert math.isfinite(result)
