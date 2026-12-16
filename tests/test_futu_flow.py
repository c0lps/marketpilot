import ast,json
from pathlib import Path
import pytest
from marketpilot.adapters.futu_flow import normalize,FutuFlowAdapter
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

def payload():
    dist={'update_time':'2026-10-02 15:59:00'}
    for key in ('super','big','mid','small'):dist.update({f'capital_in_{key}':100,f'capital_out_{key}':40})
    rows=[{'capital_flow_item_time':'2026-10-02 09:30:00','last_valid_time':'2026-10-02 15:59:00','in_flow':10,'super_in_flow':1,'big_in_flow':2,'mid_in_flow':3,'sml_in_flow':4}]
    return {'distribution':[dist],'flows':{'intraday':rows,'day':[{'capital_flow_item_time':'2026-10-01 00:00:00','in_flow':9},{'capital_flow_item_time':'2026-10-02 00:00:00','in_flow':5}]}}

def test_broker_native_buckets_and_source_time():
    result=normalize('NVDA',payload());d=result['data']
    assert result['status']=='ok' and d['net']==240
    assert len(d['distribution'])==4 and d['distribution']['small']['unknown'] is None
    assert d['curve'][0]['small']==4 and d['curve'][0]['net']==10
    assert result['timestamp']=='2026-10-02T19:59:00+00:00'
    assert d['bucket_thresholds'] is None and d['provider_native']
    json.dumps(result,allow_nan=False)

def test_historical_net_is_not_cumulative_or_fake_distribution():
    d=normalize('NVDA',payload())['data']['views']['day']
    assert [r['net'] for r in d['curve']]==[9,5]
    assert d['distribution']=={} and d['net'] is None
    assert d['curve'][0]['extra_large'] is None

def test_missing_buckets_and_source_time_are_not_zero_or_now():
    result=normalize('NVDA',{'reason_code':'opend_not_running'})
    assert result['status']=='unavailable' and result['timestamp'] is None
    assert result['data']['net'] is None and not result['data']['distribution']
    assert 'OpenD' in result['data']['reason']
    p=payload();p['distribution'][0]['capital_in_super']=float('nan')
    assert len(normalize('NVDA',p)['data']['distribution'])==3

def test_curve_only_is_usable_partial():
    p=payload();p['distribution']=None
    result=normalize('NVDA',p)
    assert result['status']=='partial' and result['data']['curve']
    assert result['timestamp']=='2026-10-02T19:59:00+00:00'

@pytest.mark.asyncio
async def test_service_does_not_overwrite_native_history(tmp_path):
    service=Service(Store(tmp_path))
    async def sample(_):return normalize('NVDA',payload())
    service.activity.money_flow=sample
    try:
        result=await service.flow('NVDA')
        assert [r['net'] for r in result['data']['views']['day']['curve']]==[9,5]
        assert service.store.history('flow_day','NVDA')==[]
    finally:await service.close()

def test_worker_uses_only_quote_context_and_allowlisted_methods():
    root=Path(__file__).resolve().parents[1];tree=ast.parse((root/'scripts/futu_quote_worker.py').read_text())
    imports=[name.name for node in ast.walk(tree) if isinstance(node,ast.ImportFrom) and node.module=='futu' for name in node.names]
    assert imports==['OpenQuoteContext','RET_OK','PeriodType']
    calls={node.func.attr for node in ast.walk(tree) if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='context'}
    assert calls=={'get_capital_distribution','get_capital_flow','set_sync_query_connect_timeout','close'}

@pytest.mark.asyncio
async def test_disconnected_service_preserves_login_reason_without_source_time(tmp_path):
    service=Service(Store(tmp_path))
    async def disconnected(_):return normalize('NVDA',{'reason_code':'opend_not_running'})
    service.activity.money_flow=disconnected
    try:
        result=await service.flow('NVDA')
        assert result['data']['reason_code']=='opend_not_running'
        assert result['timestamp'] is None and result['age_seconds'] is None
    finally:await service.close()
