import copy
import json
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from marketpilot.analytics.mtf_backtest import Settings, simulate, run
from marketpilot.analytics.multi_timeframe import study
from marketpilot.storage import Store
from marketpilot import workstation
from test_multi_timeframe import bars, frames


def bar(index, opening=100, high=101, low=99, close=100, volume=100000, stamp=None):
    t = index*300 if stamp is None else stamp
    return {'time':t,'available_at':t+300,'open':opening,'high':high,'low':low,'close':close,'volume':volume}


def signal(row, direction='up', id='signal'):
    return {'id':id,'formed_at':row['time'],'confirmed_at':row['available_at'],
            'direction':direction,'atr':1.,'evidence_hash':'controlled-source-hash'}


def settings(**values):
    return Settings(initial_cash=10000,commission_bps=0,slippage_bps=0,**values)


def source(count=600):
    env,clock = frames(bars(count))
    for f in env:
        f['data']['meta']={'currency':'USD'}
        for row in f['data']['bars']:row['volume']=100000
    return env,clock


def test_decision_close_is_not_used_as_entry_and_final_signal_has_no_fill():
    rows=[bar(0),bar(1,opening=110,high=111,low=109,close=110)]
    result=simulate(rows,[signal(rows[0])],settings())
    p=result['open_position']
    assert p['entry_time']==300 and p['entry_raw']==110 and p['signal_confirmed_at']==300
    assert p['entry_available_at']==600 and result['metrics']['closed_trades']==0
    last=simulate(rows,[signal(rows[1])],settings())
    assert last['trades']==[] and last['open_position'] is None
    assert last['skipped'][0]['reason']=='no_next_bar'


def test_fixed_target_hand_calculation_and_undefined_pf():
    rows=[bar(0),bar(1,high=105,close=104)]
    result=simulate(rows,[signal(rows[0])],settings())
    trade=result['trades'][0]
    assert trade['quantity']==50 and trade['entry_price']==100 and trade['exit_price']==104
    assert trade['net_pnl']==200 and trade['r']==2
    assert result['metrics']['ending_equity']==10200 and result['metrics']['win_rate_pct']==100
    assert result['metrics']['profit_factor'] is None
    json.dumps(result,allow_nan=False)


def test_fee_and_adverse_slippage_are_not_charged_twice():
    rows=[bar(0),bar(1,high=105,close=104)]
    cfg=Settings(initial_cash=10000,commission_bps=5,slippage_bps=10)
    result=simulate(rows,[signal(rows[0])],cfg);trade=result['trades'][0]
    assert trade['entry_price']==pytest.approx(100.1)
    assert trade['exit_price']==pytest.approx(103.9959)
    assert trade['commission_cost']==pytest.approx(5.1023975)
    assert trade['slippage_cost']==pytest.approx(10.205)
    assert trade['net_pnl']==pytest.approx(189.6926025)
    assert trade['gross_pnl']-trade['commission_cost']-trade['slippage_cost']==pytest.approx(trade['net_pnl'])
    assert result['metrics']['ending_equity']==pytest.approx(10189.6926025)


@pytest.mark.parametrize('side',['up','down'])
def test_same_bar_double_touch_is_stop_first(side):
    rows=[bar(0),bar(1,high=105,low=95)]
    result=simulate(rows,[signal(rows[0],side)],settings(allow_short=True,borrow_apr_pct=0))
    trade=result['trades'][0]
    assert trade['exit_reason']=='stop_first_ambiguous' and trade['net_pnl']==-100
    assert trade['exit_price']==(98 if side=='up' else 102)
    assert result['metrics']['max_drawdown_pct']==pytest.approx(1)


def test_gap_stop_fills_at_open_not_the_stop_price():
    rows=[bar(0),bar(1),bar(2,opening=80,high=81,low=79,close=80)]
    result=simulate(rows,[signal(rows[0])],settings())
    trade=result['trades'][0]
    assert trade['stop_price']==98 and trade['exit_price']==80
    assert trade['exit_reason']=='stop_gap' and trade['net_pnl']==-1000


def test_sizing_decision_does_not_see_future_volume_or_open_price():
    rows=[bar(0),bar(1,opening=300,high=301,low=299,close=300)]
    large=simulate(rows,[signal(rows[0])],settings())['open_position']
    rows[1]['volume']=100
    small=simulate(rows,[signal(rows[0])],settings())['open_position']
    assert large['desired_quantity']==small['desired_quantity']==50
    assert large['quantity']==33 and small['quantity']==1
    assert large['notional']<=10000 and small['notional']<=10000


@pytest.mark.parametrize('direction',['up','down'])
@pytest.mark.parametrize('commission_bps',[0,5])
def test_gap_fill_rechecks_the_configured_allocation_limit(direction,commission_bps):
    rows=[bar(0),bar(1,opening=200,high=201,low=199,close=200)]
    cfg=Settings(initial_cash=10000,allocation_pct=10,commission_bps=commission_bps,slippage_bps=0,allow_short=True)
    result=simulate(rows,[signal(rows[0],direction)],cfg)
    pos=result['open_position']
    assert pos['desired_quantity']==(10 if commission_bps==0 else 9)
    assert pos['quantity']==(5 if commission_bps==0 else 4)
    assert pos['entry_allocation_budget']==1000
    assert pos['notional']+pos['entry_commission']<=1000


def test_entry_and_exit_share_a_single_bar_participation_budget():
    rows=[bar(0),bar(1,high=105,low=95,volume=5000),bar(2)]
    result=simulate(rows,[signal(rows[0])],settings())
    trade=result['trades'][0]
    assert trade['quantity']==50 and trade['entry_time']==300
    assert trade['exit_bar_time']==600 and trade['exit_reason']=='liquidity_deferred_stop_first_ambiguous'
    assert trade['exit_trigger_volume_limit']==50 and trade['exit_trigger_volume_used']==50
    for p in result['equity_curve']:
        if 'volume_limit' in p:assert p['executed_shares']<=p['volume_limit']


def test_same_bar_round_trip_is_allowed_only_when_total_volume_fits():
    rows=[bar(0),bar(1,high=105,low=95,volume=10000)]
    result=simulate(rows,[signal(rows[0])],settings())
    trade=result['trades'][0]
    assert trade['entry_bar_time']==trade['exit_bar_time']==300
    assert trade['exit_volume_limit']==100 and trade['exit_volume_used_before']==50
    assert result['equity_curve'][-1]['executed_shares']==100


def test_exit_volume_constraint_defers_market_exit_instead_of_fabricating_fill():
    rows=[bar(0),bar(1),bar(2,high=101,low=95,close=96,volume=100),bar(3,opening=90,high=91,low=89,close=90)]
    trade=simulate(rows,[signal(rows[0])],settings())['trades'][0]
    assert trade['exit_time']==900 and trade['exit_price']==90
    assert trade['exit_trigger_available_at']==900
    assert trade['exit_reason']=='liquidity_deferred_stop'


def test_borrow_fee_uses_elapsed_calendar_time_and_short_is_opt_in():
    rows=[bar(0),bar(1),bar(2,opening=99,high=100,low=98,close=99,stamp=86400)]
    off=simulate(rows,[signal(rows[0],'down')],settings())
    assert off['skipped'][0]['reason']=='short_disabled'
    trade=simulate(rows,[signal(rows[0],'down')],settings(allow_short=True,max_hold_bars=2,borrow_apr_pct=3))['trades'][0]
    assert trade['borrow_cost']==pytest.approx(5000*.03/365)
    assert trade['net_pnl']==pytest.approx(50-5000*.03/365)


def test_open_tail_is_marked_and_never_counted_as_a_closed_win():
    rows=[bar(0),bar(1,high=102,close=101)]
    result=simulate(rows,[signal(rows[0])],settings())
    assert result['open_position']['unrealized_net']==50
    assert result['metrics']['closed_trades']==0 and result['metrics']['win_rate_pct'] is None
    assert result['metrics']['total_pnl']==50 and result['metrics']['realized_net_pnl']==0


def test_zero_volume_is_not_mislabeled_as_missing_evidence():
    rows=[bar(0,volume=0),bar(1)]
    result=simulate(rows,[signal(rows[0])],settings())
    assert result['skipped'][0]['reason']=='zero_signal_volume' and result['open_position'] is None


def test_holdout_starts_with_independent_capital_and_only_boundary_or_later_signals():
    rows=[bar(i,high=102,close=101) for i in range(8)]
    signals=[signal(rows[0],id='train'),signal(rows[3],id='boundary')]
    whole=simulate(rows,signals,settings(max_hold_bars=200))
    held=simulate(rows,signals,settings(max_hold_bars=200),start=1200)
    assert whole['open_position']['signal_id']=='train'
    assert held['open_position']['signal_id']=='boundary'
    assert held['open_position']['entry_time']==1200


def test_full_run_uses_all_signals_not_the_public_last_fifty_and_can_be_reproduced():
    env,clock=source(1500)
    report=run('TEST','5m','15m',env,Settings(),clock=clock)
    assert report['status']=='completed' and report['signals_count']>50
    visible=study('TEST','5m','15m',env,clock=clock)
    assert len(visible['signals'])==50
    ids={t['signal_id'] for t in report['result']['trades']}|{s['signal_id'] for s in report['result']['skipped']}
    if report['result']['open_position']:ids.add(report['result']['open_position']['signal_id'])
    assert len(ids)==report['signals_count']
    replay=[{'source':s['source'],'status':s['status'],'timestamp':s['source_timestamp'],
             'retrieved_at':s['retrieved_at'],'delay':s['delay'],
             'data':{'meta':{'currency':s['currency']},'bars':s['bars']}} for s in report['source_evidence']]
    again=run('TEST','5m','15m',replay,report['parameters'],as_of=report['as_of'],clock=clock)
    assert again['id']==report['id'] and again['result']==report['result']
    assert again['validation']==report['validation']


@pytest.mark.parametrize('kind',['volume','currency','stale'])
def test_missing_execution_evidence_returns_unavailable(kind):
    env,clock=source()
    if kind=='volume':del env[0]['data']['bars'][3]['volume']
    elif kind=='currency':env[1]['data']['meta']['currency']='CAD'
    else:env[0]['status']='stale'
    report=run('TEST','5m','15m',env,Settings(),clock=clock)
    assert report['status']=='unavailable' and 'result' not in report


@pytest.mark.parametrize('change',[{'initial_cash':float('inf')},{'commission_bps':-1},{'max_hold_bars':0},{'allocation_pct':101},{'unknown':1}])
def test_settings_fail_closed(change):
    with pytest.raises(ValidationError):Settings(**change)


@pytest.mark.asyncio
async def test_saved_reports_reuse_snapshot_and_export_exact_inputs_without_model_calls(tmp_path,monkeypatch):
    env,clock=source();frozen=copy.deepcopy(env);calls=[]
    async def get(symbol,interval,**kwargs):
        calls.append(interval);return env[0 if interval=='5m' else 1]
    store=Store(tmp_path)
    monkeypatch.setattr(workstation,'service',lambda:SimpleNamespace(history=get,store=store))
    body=workstation.MTFBacktestRequest(as_of=clock)
    first=await workstation.mtf_backtest_run('TEST',body)
    second=await workstation.mtf_backtest_run('TEST',body)
    assert first['status']=='completed' and second['cache_hit'] is True
    assert second['created_at']==first['created_at'] and second['dataset_hash']==first['dataset_hash']
    assert all('bars' not in s for s in first['source_evidence'])
    assert len(store.history('mtf_backtest','TEST'))==1
    exported=await workstation.mtf_backtest_report(first['id'],True)
    original=json.loads(exported.body)
    assert len(original['source_evidence'][0]['bars'])==600
    assert original['result']==first['result'] and env==frozen
    assert len(calls)==4  # Two cached-market reads per user run; never a model.


@pytest.mark.asyncio
async def test_legacy_report_is_readable_flagged_and_exported_without_mutation(tmp_path,monkeypatch):
    store=Store(tmp_path)
    identifier='mtf-bt-'+'a'*24
    legacy={'id':identifier,'ticker':'TEST','engine':'mtf-execution-v1','status':'completed',
            'source_evidence':[{'source':'fixture','bars':[]}],'result':{'metrics':{}}}
    store.save(identifier,'mtf_backtest','TEST',legacy)
    monkeypatch.setattr(workstation,'service',lambda:SimpleNamespace(store=store))
    visible=await workstation.mtf_backtest_report(identifier,False)
    assert '旧撮合规则' in visible['compatibility_warning']
    assert visible['engine']=='mtf-execution-v1'
    assert (await workstation.mtf_backtest_history('TEST'))['items'][0]['engine']=='mtf-execution-v1'
    export=await workstation.mtf_backtest_report(identifier,True)
    assert json.loads(export.body)==legacy and store.snapshot(identifier)==legacy
