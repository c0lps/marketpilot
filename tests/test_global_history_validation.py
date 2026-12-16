import copy
import math

import pytest

from marketpilot.adapters.global_markets import parse_history


def _payload(timestamps, quote=None, meta=None, error=None, result=None):
    quote = quote or {}
    body = {'timestamp': timestamps, 'indicators': {'quote': [quote]}}
    if meta is not None:
        body['meta'] = meta
    if result is not None:
        return {'chart': {'result': result, 'error': error}}
    return {'chart': {'result': [body], 'error': error}}


def _ohlc(opens, highs, lows, closes, volumes=None, timestamps=None):
    quote = {'open': opens, 'high': highs, 'low': lows, 'close': closes}
    if volumes is not None:
        quote['volume'] = volumes
    return _payload(timestamps if timestamps is not None else list(range(1, len(opens) + 1)), quote)


def test_bool_ohlc_is_not_a_price_and_does_not_crash_series():
    payload = _ohlc([True, 11, 13], [True, 11, 13], [9, 9, 11], [10, 11, 12],
                    timestamps=[10, 11, 12])
    bars = parse_history(payload, '^DJI', '1d')['data']
    assert [bar['time'] for bar in bars['bars']] == [11, 12]
    assert bars['history_validation']['invalid_bar_rows'] == 1
    assert parse_history(payload, '^DJI', '1d')['status'] == 'partial'


def test_bool_only_series_raises_safely():
    payload = _ohlc([True], [True], [True], [True])
    with pytest.raises(ValueError, match='^no_valid_market_bars$'):
        parse_history(payload, '^DJI', '1d')


def test_bad_volume_does_not_crash_or_void_valid_series():
    payload = _ohlc([10, 10.5], [11, 11.5], [9, 9.5], [10.2, 10.7], ['bad', 5])
    bars = parse_history(payload, '^DJI', '1d')['data']
    assert len(bars['bars']) == 2
    assert bars['bars'][0]['volume'] is None and bars['bars'][1]['volume'] == 5
    assert bars['history_validation']['invalid_volume_rows'] == 1
    assert parse_history(payload, '^DJI', '1d')['status'] == 'partial'


def test_empty_or_string_timestamps_are_safe():
    quote = {'open': [10], 'high': [11], 'low': [9], 'close': [10]}
    with pytest.raises(ValueError, match='^no_valid_market_bars$'):
        parse_history(_payload([], quote), '^DJI', '1d')
    with pytest.raises(ValueError, match='^invalid_market_history$'):
        parse_history(_payload('not-a-list', quote), '^DJI', '1d')


def test_conflicting_duplicate_timestamp_is_excluded_entirely():
    payload = _payload([10, 10, 20], {'open': [10, 10.1, 20], 'high': [11, 11, 21],
                                      'low': [9, 9, 19], 'close': [10.5, 10.6, 20.5],
                                      'volume': [1, 2, 3]})
    result = parse_history(payload, '^DJI', '1d')
    assert [bar['time'] for bar in result['data']['bars']] == [20]
    assert result['data']['history_validation']['conflicting_timestamps'] == 1
    assert result['data']['history_validation']['duplicate_rows'] == 0
    assert result['status'] == 'partial'


def test_identical_sanitized_duplicates_collapse_and_stay_ok():
    payload = _payload([10, 10], {'open': [10, 10], 'high': [11, 11], 'low': [9, 9],
                                  'close': [10.5, 10.5], 'volume': [None, None]})
    result = parse_history(payload, '^DJI', '1d')
    assert len(result['data']['bars']) == 1
    assert result['data']['history_validation']['duplicate_rows'] == 1
    assert result['data']['history_validation']['conflicting_timestamps'] == 0
    assert result['status'] == 'ok'
    assert result['timestamp'] == '1970-01-01T00:00:10+00:00'


def test_invalid_duplicate_does_not_overwrite_valid_bar():
    payload = _payload([10, 10], {'open': [10, False], 'high': [11, 11], 'low': [9, 9],
                                  'close': [10.5, 10.5], 'volume': [1, 2]})
    result = parse_history(payload, '^DJI', '1d')
    assert len(result['data']['bars']) == 1
    assert result['data']['history_validation']['invalid_bar_rows'] == 1
    assert result['data']['history_validation']['duplicate_rows'] == 0


def test_out_of_order_rows_sort_without_payload_mutation():
    payload = _payload([30, 10, 20], {'open': [30, 10, 20], 'high': [31, 11, 21],
                                      'low': [29, 9, 19], 'close': [30.5, 10.5, 20.5]})
    before = copy.deepcopy(payload)
    result = parse_history(payload, '^DJI', '1d')
    assert [bar['time'] for bar in result['data']['bars']] == [10, 20, 30]
    assert payload == before


def test_zero_and_negative_ohlc_are_preserved_exactly():
    payload = _payload([10, 20], {'open': [0.0, -2.0], 'high': [0.0, -1.0],
                                  'low': [0.0, -2.2], 'close': [-0.0, -1.5]})
    bars = parse_history(payload, '^DJI', '1d')['data']['bars']
    assert bars[0]['open'] == 0 and math.copysign(1, bars[0]['open']) == 1
    assert bars[0]['close'] == -0.0 and math.copysign(1, bars[0]['close']) == -1
    assert bars[1]['open'] == -2.0 and bars[1]['low'] == -2.2 and bars[1]['close'] == -1.5


def test_inconsistent_range_skips_only_that_bar():
    payload = _payload([10, 20], {'open': [10, 20], 'high': [11, 19],
                                  'low': [9, 21], 'close': [10.5, 20.5]})
    bars = parse_history(payload, '^DJI', '1d')['data']['bars']
    assert [bar['time'] for bar in bars] == [10]


def test_volume_missing_is_unavailable_not_invalid_and_zero_is_kept():
    payload = _payload([10, 20, 30], {'open': [10, 20, 30], 'high': [11, 21, 31],
                                      'low': [9, 19, 29], 'close': [10.5, 20.5, 30.5],
                                      'volume': [None, 0, -3]})
    result = parse_history(payload, '^DJI', '1d')
    volumes = [bar['volume'] for bar in result['data']['bars']]
    assert volumes == [None, 0, None]
    assert result['data']['history_validation']['invalid_volume_rows'] == 1

    no_volume = _payload([10], {'open': [10], 'high': [11], 'low': [9], 'close': [10.5]})
    result = parse_history(no_volume, '^DJI', '1d')
    assert result['data']['bars'][0]['volume'] is None
    assert result['data']['history_validation']['invalid_volume_rows'] == 0
    assert result['status'] == 'ok'


def test_malformed_volume_arrays_never_invalidate_ohlc():
    payload = _payload([10, 20], {'open': [10, 20], 'high': [11, 21], 'low': [9, 19],
                                  'close': [10.5, 20.5], 'volume': 'bad'})
    result = parse_history(payload, '^DJI', '1d')
    assert len(result['data']['bars']) == 2
    assert all(bar['volume'] is None for bar in result['data']['bars'])
    assert result['data']['history_validation']['invalid_volume_rows'] == 2
    assert result['status'] == 'partial'

    container_volume = _payload([10], {'open': [10], 'high': [11], 'low': [9], 'close': [10.5],
                                       'volume': [[7]]})
    result = parse_history(container_volume, '^DJI', '1d')
    assert result['data']['bars'][0]['volume'] is None
    assert result['data']['history_validation']['invalid_volume_rows'] == 1


def test_huge_int_nonfinite_and_bad_timestamps_are_skipped():
    payload = _payload([10, 10 ** 30, float('nan'), 'x', True, -5, 0, 20],
                       {'open': [10, 10, 10, 10, 10, 10, 10, 20],
                        'high': [11, 11, 11, 11, 11, 11, 11, 21],
                        'low': [9, 9, 9, 9, 9, 9, 9, 19],
                        'close': [10.5, 10.5, 10.5, 10.5, 10.5, 10.5, 10.5, 20.5]})
    result = parse_history(payload, '^DJI', '1d')
    assert [bar['time'] for bar in result['data']['bars']] == [10, 20]
    assert result['data']['history_validation']['invalid_bar_rows'] == 6

    huge_price = _payload([10], {'open': [10 ** 400], 'high': [10 ** 400],
                                 'low': [10 ** 400], 'close': [10 ** 400]})
    with pytest.raises(ValueError, match='^no_valid_market_bars$'):
        parse_history(huge_price, '^DJI', '1d')


def test_nonfinite_ohlc_values_are_skipped():
    payload = _payload([10, 20, 30], {'open': [10, 20, 30], 'high': [11, float('inf'), 31],
                                      'low': [9, 19, float('nan')], 'close': [10.5, 20.5, 30.5]})
    bars = parse_history(payload, '^DJI', '1d')['data']['bars']
    assert [bar['time'] for bar in bars] == [10]


@pytest.mark.parametrize('payload', [
    [],
    {},
    {'chart': None},
    {'chart': {'result': []}},
    {'chart': {'result': [None]}},
    {'chart': {'result': [{'timestamp': [1], 'indicators': None}]}},
    {'chart': {'result': [{'timestamp': [1], 'indicators': {'quote': []}}]}},
    {'chart': {'result': [{'timestamp': [1], 'indicators': {'quote': [None]}}]}},
    {'chart': {'result': [{'indicators': {'quote': [{'open': [1]}]}}]}},
    {'chart': {'result': [{'timestamp': [1], 'indicators': {'quote': [{'open': [1], 'high': [2], 'low': [0], 'close': [1]}]}}], 'error': {'code': 'Not Found'}}},
])
def test_malformed_structure_raises_invalid_market_history(payload):
    with pytest.raises(ValueError) as exc:
        parse_history(payload, '^DJI', '1d')
    assert str(exc.value) == 'invalid_market_history'
    assert '{\'' not in str(exc.value)


@pytest.mark.parametrize('wrong_symbol', ['^TNX', None, False, []])
def test_symbol_mismatch_is_rejected_not_misbound(wrong_symbol):
    payload = _payload([10], {'open': [10], 'high': [11], 'low': [9], 'close': [10.5]},
                       meta={'symbol': wrong_symbol, 'exchangeTimezoneName': 'America/New_York'})
    with pytest.raises(ValueError, match='^invalid_market_history$'):
        parse_history(payload, '^DJI', '1d')


def test_matching_symbol_and_optional_meta_are_accepted():
    payload = _payload([10], {'open': [10], 'high': [11], 'low': [9], 'close': [10.5]},
                       meta={'symbol': '^DJI'})
    assert parse_history(payload, '^DJI', '1d')['data']['exchange_timezone'] is None

    payload = _payload([10], {'open': [10], 'high': [11], 'low': [9], 'close': [10.5]},
                       meta={'exchangeTimezoneName': 'America/New_York'})
    assert parse_history(payload, '^DJI', '1d')['data']['exchange_timezone'] == 'America/New_York'


def test_latest_retained_bar_sets_source_timestamp():
    payload = _payload([10, 20, 30], {'open': [10, 20, 30], 'high': [11, 21, 31],
                                      'low': [9, 19, 29], 'close': [10.5, 20.5, 30.5]})
    payload['chart']['result'][0]['indicators']['quote'][0]['close'].append(False)
    payload['chart']['result'][0]['timestamp'].append(40)
    result = parse_history(payload, '^DJI', '1d')
    assert result['timestamp'] == '1970-01-01T00:00:30+00:00'
    assert result['data']['bars'][-1]['time'] == 30
