import copy
import json
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from marketpilot import workstation
from marketpilot.storage import Store
from marketpilot.analytics.mtf_backtest import run,Settings
from marketpilot.analytics.multi_timeframe import digest,study
from marketpilot.analytics.mtf_snapshot import replay,SnapshotError
from test_mtf_backtest import source

@pytest.fixture
def report():
    env,clock=source()
    return run('TEST','5m','15m',env,Settings(),clock=clock)

def reseal(report):
    sources=report['source_evidence']
    report['dataset_hash']=digest([{k:v for k,v in s.items() if k not in ('retrieved_at','as_of','source_timestamp')} for s in sources])
    report['signature']=digest([report['ticker'],report['base'],report['confirm'],report['engine'],report['signal_version'],report['signal_parameters'],report['parameters'],report['dataset_hash']])
    report['id']='mtf-bt-'+report['signature'][:24]
    return report

def test_saved_prefix_matches_original_inputs_and_keeps_report_unchanged(report):
    original=copy.deepcopy(report);env,clock=source()
    as_of=env[0]['data']['bars'][500]['time']+300
    expected=study('TEST','5m','15m',env,as_of,clock)
    frozen=replay(report,as_of)
    assert report==original
    assert frozen['frames']==expected['frames'] and frozen['signals']==expected['signals']
    assert frozen['snapshot']['id']==report['id'] and frozen['snapshot']['basis']=='saved_inputs'
    assert frozen['snapshot']['external_requests'] is False and frozen['snapshot']['llm_calls'] is False

def test_future_request_is_capped_by_original_horizon(report):
    result=replay(report,report['as_of']+86400*10)
    assert result['as_of']==report['as_of']
    assert max(result['timeline'])<=report['as_of']
    assert all(b['available_at']<=report['as_of'] for frame in result['frames'] for b in frame['bars'])

@pytest.mark.parametrize('change',['price','cost','id','missing','version','formula','cutoff','availability'])
def test_incompatible_or_modified_snapshot_stops_without_live_fallback(report,change):
    if change=='price':report['source_evidence'][0]['bars'][2]['close']+=.1
    elif change=='cost':report['parameters']['commission_bps']+=1
    elif change=='id':report['id']='mtf-bt-'+'a'*24
    elif change=='missing':report['source_evidence'][0].pop('bars')
    elif change=='version':report['signal_version']='not-installed-v9'
    elif change=='formula':report['signal_parameters']={**report['signal_parameters'],'ema':[20,50,144]}
    elif change=='cutoff':report['as_of']+=86400
    else:
        report['source_evidence'][0]['bars'][0]['available_at']+=60
        reseal(report)
    with pytest.raises(SnapshotError):replay(report)

def test_v1_execution_uses_its_original_price_inputs_without_repricing_trades(report):
    report['engine']='mtf-execution-v1';reseal(report)
    before=copy.deepcopy(report)
    result=replay(report)
    assert result['snapshot']['engine']=='mtf-execution-v1'
    assert report==before and result['snapshot']['dataset_hash']==report['dataset_hash']

@pytest.mark.asyncio
async def test_endpoint_never_calls_provider_and_ignores_later_market_revisions(tmp_path,monkeypatch,report):
    store=Store(tmp_path);store.save(report['id'],'mtf_backtest','TEST',report)
    calls=[]
    async def forbidden(*args,**kwargs):
        calls.append(1);raise AssertionError('Frozen replay must not use a live market or model')
    monkeypatch.setattr(workstation,'service',lambda:SimpleNamespace(store=store,history=forbidden,llm=SimpleNamespace(complete=forbidden)))
    before=store.snapshot(report['id'])
    expected=replay(report)
    first=await workstation.mtf_snapshot_study(report['id'],None)
    market,_=source()
    for b in market[0]['data']['bars']:
        for key in ('open','high','low','close'):b[key]*=2
    async def revised(*args,**kwargs):calls.append(1);return market[0]
    monkeypatch.setattr(workstation,'service',lambda:SimpleNamespace(store=store,history=revised))
    second=await workstation.mtf_snapshot_study(report['id'],None)
    assert calls==[]
    assert first['frames']==second['frames']==expected['frames']
    assert store.snapshot(report['id'])==before
    exported=await workstation.mtf_backtest_report(report['id'],True)
    assert json.loads(exported.body)==before

@pytest.mark.asyncio
async def test_missing_or_corrupt_report_returns_clear_error(tmp_path,monkeypatch,report):
    store=Store(tmp_path)
    monkeypatch.setattr(workstation,'service',lambda:SimpleNamespace(store=store))
    with pytest.raises(HTTPException) as err:await workstation.mtf_snapshot_study('mtf-bt-'+'f'*24,None)
    assert err.value.status_code==404
    report['source_evidence'][0]['bars'][0]['close']+=1
    store.save(report['id'],'mtf_backtest','TEST',report)
    with pytest.raises(HTTPException) as err:await workstation.mtf_snapshot_study(report['id'],None)
    assert err.value.status_code==409 and '指纹' in err.value.detail
