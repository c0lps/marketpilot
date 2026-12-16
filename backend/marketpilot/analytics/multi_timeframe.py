"""Public, causal study rules. No inference, orders, or fabricated fills."""
import bisect
import hashlib
import json
import math
import time
from datetime import datetime, timezone

from .replay import bar_end

VERSION = 'public-mtf-v1'
PAIRS = {('5m', '15m'), ('15m', '1h'), ('1h', '1d')}
PARAMETERS = {'ema': [21, 55, 144], 'atr': 14, 'fractal_left': 2,
              'fractal_right': 2, 'buffer_atr': .1, 'reference_atr': 2}
SECONDS = {'5m': 300, '15m': 900, '1h': 3600}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False).encode()).hexdigest()


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def moment(value):
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return dt.timestamp() if dt.tzinfo else None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def seeded_ema(values, period):
    result = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period]) / period
    result[period - 1] = current
    alpha = 2 / (period + 1)
    for i in range(period, len(values)):
        current += alpha * (values[i] - current)
        result[i] = current
    return result


def wilder_atr(bars, period=14):
    ranges = [max(b['high'] - b['low'],
                  abs(b['high'] - bars[i - 1]['close']),
                  abs(b['low'] - bars[i - 1]['close'])) if i else b['high'] - b['low']
              for i, b in enumerate(bars)]
    result = [None] * len(bars)
    if len(bars) >= period:
        current = sum(ranges[:period]) / period
        result[period - 1] = current
        for i in range(period, len(bars)):
            current = (current * (period - 1) + ranges[i]) / period
            result[i] = current
    return result


def alignment(values):
    if any(v is None for v in values):
        return 'insufficient'
    a, b, c = values
    return 'up' if a > b > c else 'down' if a < b < c else 'neutral'


def confirmed_fractals(bars, interval):
    points = []
    for i in range(2, len(bars) - 2):
        window = bars[i - 2:i + 3]
        # Do not bridge absent intraday bars or overnight gaps to invent a pattern.
        if interval in SECONDS and any(b['time'] - a['time'] != SECONDS[interval]
                                       for a, b in zip(window, window[1:])):
            continue
        for kind, key, compare in [('high', 'high', max), ('low', 'low', min)]:
            neighbours = [window[j][key] for j in (0, 1, 3, 4)]
            value = bars[i][key]
            if (value > compare(neighbours) if kind == 'high' else value < compare(neighbours)):
                points.append({'kind': kind, 'price': value, 'pivot_at': bars[i]['time'],
                               'confirmed_at': bars[i + 2]['available_at']})
    return points


def _source_frame(envelope, interval, as_of, clock):
    """Copy source data; retain original envelope times and never enrich its cache in place."""
    envelope = envelope if isinstance(envelope, dict) else {}
    captured = moment(envelope.get('retrieved_at'))
    cutoff = min(as_of, captured if captured is not None else clock)
    payload = envelope.get('data')
    meta = payload.get('meta') if isinstance(payload, dict) else None
    currency = meta.get('currency') if isinstance(meta, dict) else None
    raw = payload.get('bars', []) if isinstance(payload, dict) else []
    raw = raw if isinstance(raw, list) else []
    bars, rejected, duplicates = [], 0, 0
    seen = set()
    for row in raw:
        if not isinstance(row, dict) or not number(row.get('time')):
            rejected += 1
            continue
        stamp = row['time']
        if stamp != int(stamp) or stamp < 0:
            rejected += 1
            continue
        try:
            available, basis = bar_end(int(stamp), interval)
        except (ValueError, OverflowError, OSError):
            rejected += 1
            continue
        if available > cutoff or row.get('closed_when_fetched') is False:
            continue
        if not all(number(row.get(k)) and row[k] > 0 for k in ('open', 'high', 'low', 'close')):
            rejected += 1
            continue
        if row['low'] > min(row['open'], row['close']) or row['high'] < max(row['open'], row['close']) or row['low'] > row['high']:
            rejected += 1
            continue
        if stamp in seen:
            duplicates += 1
            continue
        seen.add(stamp)
        bars.append({k: row[k] for k in ('time', 'open', 'high', 'low', 'close')})
        bars[-1].update(available_at=available, availability_basis=basis)
        volume = row.get('volume')
        bars[-1]['volume'] = volume if number(volume) and volume >= 0 else None
    bars.sort(key=lambda b: b['time'])
    warnings = []
    if captured is None:
        warnings.append('抓取时点缺失，无法核验历史截面，观察候选已暂停。')
    if rejected or duplicates:
        warnings.append(f'排除 {rejected} 条异常K线、{duplicates} 条重复时点；不补造缺口，观察候选已暂停。')
    if len(bars) < 144:
        warnings.append(f'EMA144需144根已完成K线，当前仅{len(bars)}根。')
    return {'interval': interval, 'currency': currency if isinstance(currency, str) else None,
            'source': envelope.get('source'), 'status': envelope.get('status', 'unavailable'),
            'source_timestamp': envelope.get('timestamp'), 'retrieved_at': envelope.get('retrieved_at'),
            'delay': envelope.get('delay'), 'as_of': cutoff, 'bars': bars,
            'quality_ok': captured is not None and not rejected and not duplicates,
            'warnings': warnings}


def prepare(envelope, interval, as_of, clock):
    frame = _source_frame(envelope, interval, as_of, clock)
    bars = frame['bars']
    closes = [b['close'] for b in bars]
    emas = {str(n): seeded_ema(closes, n) for n in PARAMETERS['ema']}
    directions = [alignment([emas[str(n)][i] for n in PARAMETERS['ema']]) for i in range(len(bars))]
    prefix_hashes, accumulator = [], hashlib.sha256()
    for bar in bars:
        # Signal rules use OHLC; retain their existing evidence schema. Volume
        # is separately fingerprinted by the execution simulator.
        signal_bar = {k: v for k, v in bar.items() if k != 'volume'}
        accumulator.update(json.dumps(signal_bar, sort_keys=True, separators=(',', ':')).encode())
        prefix_hashes.append(accumulator.hexdigest())
    return {**frame, 'emas': emas, 'atr': wilder_atr(bars), 'alignments': directions,
            'fractals': confirmed_fractals(bars, interval), 'prefix_hashes': prefix_hashes}


def condition(key, label, passed, detail):
    return {'key': key, 'label': label, 'status': 'unknown' if passed is None else 'pass' if passed else 'fail',
            'detail': detail}


def evaluate(base, higher, i, high_index, levels, sources_ok):
    bar = base['bars'][i]
    previous = base['bars'][i - 1] if i else None
    atr = base['atr'][i - 1] if i else None
    own = base['alignments'][i]
    other = higher['alignments'][high_index] if high_index >= 0 else 'insufficient'
    timely = None
    if high_index >= 0:
        high_end = higher['bars'][high_index]['available_at']
        duration = SECONDS.get(higher['interval'])
        if duration:
            count = duration // SECONDS[base['interval']]
            window = base['bars'][max(0, i-count+1):i+1]
            contiguous = len(window) == count and all(b['time']-a['time'] == SECONDS[base['interval']]
                                                       for a, b in zip(window, window[1:]))
            # Overnight gaps alone are not missing data; a complete contiguous
            # lower-period window proves another high-period close was due.
            timely = not (contiguous and bar['available_at']-high_end >= duration)
        else:
            session_end = bar_end(bar['time'], '1d')[0]
            timely = session_end > bar['available_at'] or high_end >= session_end
    result = {}
    for direction, key in [('up', 'high'), ('down', 'low')]:
        level = levels.get(key)
        threshold = level['price'] + (.1 * atr if direction == 'up' else -.1 * atr) if level and atr is not None else None
        crossed = None
        if previous and threshold is not None:
            crossed = previous['close'] <= threshold < bar['close'] if direction == 'up' else previous['close'] >= threshold > bar['close']
        checks = [condition('source', '来源与数据质量', sources_ok, '来源需为ok且抓取时点、OHLC与重复时点检查通过；ok不代表实时。'),
                  condition('base_trend', '基础周期EMA排列', None if own == 'insufficient' else own == direction, own),
                  condition('confirm_trend', '确认周期EMA排列', None if other == 'insufficient' else other == direction, other),
                  condition('confirm_time', '确认周期完成范围', timely, '已有足够基础K线，但确认周期对应完成数据缺失。' if timely is False else '仅使用当时已完成的数据。' if timely else '暂无已完成确认周期。'),
                  condition('atr', '上一根ATR14预热', None if atr is None else atr > 0, '缺失' if atr is None else f'{atr:.6g}'),
                  condition('level', '此前已确认关键位', None if level is None else True, '尚无已确认关键位' if level is None else f"{level['price']:.6g}"),
                  condition('cross', '收盘跨越同一固定阈值', crossed, '阈值缺失' if threshold is None else f'{threshold:.6g}')]
        result[direction] = {'conditions': checks, 'matched': all(c['status'] == 'pass' for c in checks),
                             'level': level, 'threshold': threshold, 'atr': atr,
                             'reference_distance': 2 * atr if atr is not None else None}
    return result


def public_frame(frame):
    bars = frame['bars']
    shown = bars[-500:]
    start = shown[0]['time'] if shown else None
    return {k: frame[k] for k in ('interval', 'currency', 'source', 'status', 'source_timestamp', 'retrieved_at', 'delay', 'as_of', 'warnings')} | {
        'bars': shown, 'bars_count': len(bars), 'displayed_count': len(shown),
        'history_start': bars[0]['time'] if bars else None,
        'completed_through': bars[-1]['available_at'] if bars else None,
        'alignment': frame['alignments'][-1] if bars else 'insufficient',
        'ema': {n: [{'time': b['time'], 'value': value} for b, value in zip(bars, values)
                    if value is not None and b['time'] >= start] for n, values in frame['emas'].items()},
        'atr': frame['atr'][-1] if bars else None,
        'fractals': [p for p in frame['fractals'] if start is not None and p['pivot_at'] >= start][-60:],
        'levels': {kind: next((p for p in reversed(frame['fractals']) if p['kind'] == kind), None) for kind in ('high', 'low')},
        'evidence_hash': frame['prefix_hashes'][-1] if bars else None}


def study(symbol, base_interval, confirm_interval, envelopes, as_of=None, clock=None, *, internal=False):
    if (base_interval, confirm_interval) not in PAIRS:
        raise ValueError('仅支持5m/15m、15m/1h、1h/1d周期组合')
    clock = time.time() if clock is None else clock
    if as_of is not None and (not number(as_of) or as_of < 0):
        raise ValueError('无效回放时点')
    captured = [moment(e.get('retrieved_at')) for e in envelopes if isinstance(e, dict)]
    common_capture = min([clock] + [v for v in captured if v is not None])
    requested = common_capture if as_of is None else min(as_of, common_capture)
    base = prepare(envelopes[0], base_interval, requested, clock)
    higher = prepare(envelopes[1], confirm_interval, requested, clock)
    # Timeline includes available base history so replay can move forward again.
    # Forward navigation needs completed source times, not another full set of
    # indicators, fractals and evidence hashes. Keep exactly the same validator.
    full = base if as_of is None else _source_frame(envelopes[0], base_interval, common_capture, clock)
    high_ends = [b['available_at'] for b in higher['bars']]
    sources_ok = all(f['status'] == 'ok' and f['quality_ok'] for f in (base, higher))
    signals, levels, pivot_index, latest = [], {}, 0, {'up': {}, 'down': {}}
    for i, bar in enumerate(base['bars']):
        previous_end = base['bars'][i - 1]['available_at'] if i else -1
        while pivot_index < len(base['fractals']) and base['fractals'][pivot_index]['confirmed_at'] <= previous_end:
            point = base['fractals'][pivot_index]
            levels[point['kind']] = point
            pivot_index += 1
        high_index = bisect.bisect_right(high_ends, bar['available_at']) - 1
        latest = evaluate(base, higher, i, high_index, levels, sources_ok)
        for direction, result in latest.items():
            if not result['matched']:
                continue
            identity = {'symbol': symbol, 'version': VERSION, 'parameters': PARAMETERS,
                        'base': base_interval, 'confirm': confirm_interval, 'direction': direction,
                        'formed_at': bar['time'], 'confirmed_at': bar['available_at'], 'threshold': result['threshold']}
            signals.append({**identity, 'id': digest(identity)[:24], **result,
                            'confirm_bar_available_at': high_ends[high_index],
                            'evidence_hash': digest([base['source'], higher['source'], base['prefix_hashes'][i], higher['prefix_hashes'][high_index]]),
                            'note': '公开规则观察候选；成本回测需单独运行，不是订单或收益预测。'})
    result = {'ticker': symbol, 'version': VERSION, 'parameters': PARAMETERS,
            'status': 'ok' if sources_ok and base['bars'] and higher['bars'] else 'partial' if base['bars'] or higher['bars'] else 'unavailable',
            'as_of': requested, 'requested_as_of': as_of, 'generated_at': datetime.fromtimestamp(clock, timezone.utc).isoformat(),
            'frames': [public_frame(base), public_frame(higher)], 'conditions': latest,
            'signals': signals[-50:], 'signals_count': len(signals),
            'timeline': [b['available_at'] for b in full['bars']],
            'limitations': ['公开公式组合未经收益验证；不生成成交、胜率、PF或仓位。',
                            '仅使用已取得的OHLC与已完成K线；有限历史、历史价格修订及复权变化不等于当时可获得的数据版本。',
                            '分型须右侧两根完成后确认；盘中缺口窗口不识别分型；高周期使用当时已完成的最后一根。',
                            '所有计算在本地完成，不调用模型；来源ok仅表示取得数据，不代表实时。']}
    if internal:
        result['_calculation'] = {'base': base, 'higher': higher, 'signals': signals}
    return result
