import copy
import math
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from marketpilot import workstation
from marketpilot.analytics.multi_timeframe import seeded_ema, wilder_atr, prepare, study

START = int(datetime(2026, 10, 1, 13, 30, tzinfo=timezone.utc).timestamp())


def history(rows, captured, status='ok'):
    return {'status': status, 'source': 'controlled fixture', 'timestamp': 'original source time',
            'retrieved_at': datetime.fromtimestamp(captured, timezone.utc).isoformat(),
            'delay': 'not measured', 'data': {'bars': rows}}


def bars(count=600, down=False):
    rows = []
    for i in range(count):
        close = 100 + .1 * i + math.sin(i * .9) * .55
        # Distinct extrema exercise strict fractals; repeated equal highs are
        # separately tested as non-signals above.
        opening = close - .05
        rows.append({'time': START + 300 * i, 'open': opening, 'close': close,
                     'high': max(opening, close) + .2, 'low': min(opening, close) - .2})
    if down:
        rows = [{**b, 'open': 400-b['open'], 'close': 400-b['close'],
                 'high': 400-b['low'], 'low': 400-b['high']} for b in rows]
    return rows


def aggregate(rows):
    return [{'time': rows[i]['time'], 'open': rows[i]['open'], 'close': rows[i+2]['close'],
             'high': max(b['high'] for b in rows[i:i+3]), 'low': min(b['low'] for b in rows[i:i+3])}
            for i in range(0, len(rows)-2, 3)]


def frames(rows):
    captured = rows[-1]['time'] + 300
    return [history(rows, captured), history(aggregate(rows), captured)], captured


def test_seeded_ema_matches_hand_calculation_and_warmup():
    assert seeded_ema([1, 2, 3, 4, 5], 3) == [None, None, 2, 3, 4]
    assert seeded_ema([1, 2], 3) == [None, None]
    assert seeded_ema([8]*150, 144) == [None]*143+[8]*7


def test_wilder_atr_seed_recurrence_and_gap():
    rows = [{'high': 12, 'low': 9, 'close': 11}, {'high': 16, 'low': 13, 'close': 15},
            {'high': 18, 'low': 14, 'close': 17}, {'high': 19, 'low': 15, 'close': 18}]
    assert wilder_atr(rows, 2) == [None, 4, 4, 4]
    assert wilder_atr(rows) == [None]*4


def test_fractal_waits_for_two_right_bars_and_rejects_ties_and_gaps():
    rows = [{'time': START+i*300, 'open': 2, 'close': 2, 'low': 1, 'high': high}
            for i, high in enumerate([3, 4, 8, 5, 3])]
    h = history(rows, START+1500)
    before = prepare(h, '5m', START+1499, START+1500)
    after = prepare(h, '5m', START+1500, START+1500)
    assert before['fractals'] == []
    assert after['fractals'] == [{'kind': 'high', 'price': 8, 'pivot_at': START+600, 'confirmed_at': START+1500}]
    tied = copy.deepcopy(rows); tied[1]['high'] = 8
    assert prepare(history(tied, START+1500), '5m', START+1500, START+1500)['fractals'] == []
    gap = copy.deepcopy(rows); gap[-1]['time'] += 300
    assert prepare(history(gap, START+1800), '5m', START+1800, START+1800)['fractals'] == []


def test_open_bar_never_becomes_a_confirmed_fractal_from_frozen_snapshot():
    rows = [{'time': START+i*300, 'open': 2, 'close': 2, 'low': 1, 'high': high}
            for i, high in enumerate([3, 4, 8, 5, 3])]
    rows[-1]['closed_when_fetched'] = False
    assert prepare(history(rows, START+1800), '5m', START+1800, START+1800)['fractals'] == []


def test_higher_period_never_uses_1000_to_1015_bar_at_1010():
    rows = bars(12); env, clock = frames(rows)
    env[0]['data']['meta'] = {'currency': 'USD'}
    result = study('TEST', '5m', '15m', env, START+40*60, clock)
    assert result['frames'][1]['completed_through'] == START+30*60
    assert all(b['available_at'] <= START+40*60 for f in result['frames'] for b in f['bars'])
    assert result['frames'][1]['source_timestamp'] == 'original source time'
    assert result['frames'][0]['currency']=='USD' and result['frames'][1]['currency'] is None


@pytest.mark.parametrize('down', [False, True])
def test_signals_are_symmetric_and_use_previous_confirmed_levels(down):
    rows = bars(down=down); env, clock = frames(rows)
    frozen = copy.deepcopy(env)
    result = study('TEST', '5m', '15m', env, clock=clock)
    assert result['signals'], 'controlled series must exercise actual candidate generation'
    expected = 'down' if down else 'up'
    assert {s['direction'] for s in result['signals']} == {expected}
    lookup = {b['time']: i for i, b in enumerate(rows)}
    for signal in result['signals']:
        i = lookup[signal['formed_at']]
        assert signal['level']['confirmed_at'] <= rows[i-1]['time']+300
        assert signal['confirm_bar_available_at'] <= signal['confirmed_at']
        assert all(c['status']=='pass' for c in signal['conditions'])
        threshold = signal['threshold']
        assert (rows[i-1]['close'] <= threshold < rows[i]['close']) if not down else (rows[i-1]['close'] >= threshold > rows[i]['close'])
    assert env == frozen


def test_future_append_does_not_change_past_study_or_evidence_hashes():
    prefix, before_clock = frames(bars(510))
    extended, after_clock = frames(bars(600))
    before = study('TEST', '5m', '15m', prefix, before_clock, before_clock)
    after = study('TEST', '5m', '15m', extended, before_clock, after_clock)
    assert before['signals'] and before['signals'] == after['signals']
    assert before['conditions'] == after['conditions']
    for left, right in zip(before['frames'], after['frames']):
        for key in ('bars', 'ema', 'atr', 'fractals', 'levels', 'alignment', 'evidence_hash'):
            assert left[key] == right[key], key


def test_unaligned_or_stale_higher_period_has_no_candidate():
    env, clock = frames(bars())
    env[1]['status'] = 'stale'
    result = study('TEST', '5m', '15m', env, clock=clock)
    assert result['status']=='partial' and result['signals']==[]
    assert result['frames'][1]['status']=='stale'
    env[1] = frames(bars(down=True))[0][1]
    assert study('TEST', '5m', '15m', env, clock=clock)['signals']==[]


def test_short_history_bad_ohlc_and_duplicate_times_are_explicit():
    env, clock = frames(bars(30)); env[0]['data']['bars'][0]['close'] = float('nan')
    env[0]['data']['bars'].append(copy.deepcopy(env[0]['data']['bars'][1]))
    result = study('TEST', '5m', '15m', env, clock=clock)
    assert result['status']=='partial' and not result['signals']
    assert result['frames'][0]['alignment']=='insufficient'
    assert any('异常' in x for x in result['frames'][0]['warnings'])
    assert any('144' in x for x in result['frames'][0]['warnings'])


def test_fresh_fetch_cannot_hide_missing_completed_higher_periods():
    env, clock = frames(bars())
    last_completed = env[1]['data']['bars'][150]['time']+900
    env[1]['data']['bars'] = env[1]['data']['bars'][:151]
    result = study('TEST','5m','15m',env,clock=clock)
    check = next(c for c in result['conditions']['up']['conditions'] if c['key']=='confirm_time')
    assert check['status']=='fail'
    assert all(s['confirmed_at']<last_completed+900 for s in result['signals'])


def test_daily_confirmation_respects_nyse_early_close():
    start = int(datetime(2026, 11, 27, 14, 30, tzinfo=timezone.utc).timestamp())
    close = int(datetime(2026, 11, 27, 18, tzinfo=timezone.utc).timestamp())
    row = {'time': start, 'open': 100, 'high': 102, 'low': 99, 'close': 101}
    assert prepare(history([row], close), '1d', close-1, close)['bars']==[]
    assert prepare(history([row], close), '1d', close, close)['bars'][0]['available_at']==close


@pytest.mark.asyncio
async def test_endpoint_only_reads_two_histories_and_handles_source_failure(monkeypatch):
    calls=[]
    async def get(symbol, interval, **kwargs):
        calls.append((symbol,interval,kwargs))
        if interval=='15m': raise TimeoutError('untrusted provider details')
        env,_ = frames(bars()); return env[0]
    monkeypatch.setattr(workstation,'service',lambda:SimpleNamespace(history=get))
    result = await workstation.multi_timeframe('TSLA','5m','15m',None)
    assert len(calls)==2 and all(x[2]=={'include_indicators':False} for x in calls)
    assert result['status']=='partial' and not result['signals']
    assert 'untrusted provider' not in str(result)
    with pytest.raises(HTTPException) as err:
        await workstation.multi_timeframe('TSLA','5m','1d',None)
    assert err.value.status_code==422 and len(calls)==2


def test_empty_data_and_future_asof_are_not_fabricated():
    empty = {'status':'unavailable','data':{'bars':[]}}
    result = study('TEST','5m','15m',[empty,empty],as_of=START+999999,clock=START)
    assert result['status']=='unavailable' and result['as_of']==START
    assert result['timeline']==[] and result['signals']==[]


def test_both_periods_share_the_earlier_capture_cutoff():
    env, clock = frames(bars())
    env[1]['retrieved_at'] = datetime.fromtimestamp(clock-600,timezone.utc).isoformat()
    result = study('TEST','5m','15m',env,as_of=clock,clock=clock)
    assert result['as_of']==clock-600
    assert all(f['as_of']==clock-600 for f in result['frames'])
    assert max(result['timeline'])<=clock-600
    assert all(b['available_at']<=clock-600 for f in result['frames'] for b in f['bars'])


@pytest.mark.parametrize('interval', ['5m', '15m', '1h', '1d'])
def test_forward_timeline_keeps_source_validation_without_future_indicator_use(interval):
    from marketpilot.analytics.replay import bar_end
    pairs={'5m':'15m','15m':'1h','1h':'1d','1d':None}
    step={'5m':300,'15m':900,'1h':3600,'1d':86400}[interval]
    rows=[{'time':START+i*step,'open':100,'high':102,'low':99,'close':101} for i in range(7)]
    # Source order, duplicate times, invalid OHLC and fetched-open bars must
    # never create extra slider positions, even beyond the displayed prefix.
    rows[3]['high']=98
    rows[4]['closed_when_fetched']=False
    rows.append(copy.deepcopy(rows[2]))
    rows.reverse()
    clock=bar_end(START+8*step,interval)[0]
    env=history(rows,clock)
    expected=[bar_end(START+i*step,interval)[0] for i in [0,1,2,5,6]]
    frame=prepare(env,interval,clock,clock)
    assert [b['available_at'] for b in frame['bars']]==expected
    if interval=='1d':
        # Daily is the higher frame in supported pairs; verify its normalizer
        # retains exchange-calendar completion times rather than fixed days.
        return
    higher=history([],clock)
    result=study('TEST',interval,pairs[interval],[env,higher],expected[1],clock)
    assert result['timeline']==expected
    assert result['frames'][0]['bars']==frame['bars'][:2]
    assert result['frames'][0]['alignment']=='insufficient'
    assert result['signals']==[]
