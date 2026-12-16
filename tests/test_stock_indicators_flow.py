import pytest
from marketpilot.analytics.indicators import indicators,wilder_rsi
from marketpilot.analytics.flow import classify_trades,aggregate_flow
from marketpilot.adapters.flow_history import period_flow
import pandas as pd

def bars(values):
    return [dict(time=1700000000+i*60,open=v,high=v+1,low=v-1,close=v,volume=100) for i,v in enumerate(values)]

def test_wilder_seed_and_recursive_update():
    result=wilder_rsi(pd.Series([100.,101.,99.,103.,102.]),3)
    assert result.iloc[:3].isna().all()
    assert result.iloc[3]==pytest.approx(100-100/(1+5/2))
    assert result.iloc[4]==pytest.approx(100-100/(1+10/7))

def test_crsi_strict_rank_and_warmup():
    assert indicators(bars([100]*101))['latest']['crsi'] is None
    result=indicators(bars([100]*102))
    assert result['latest']['crsi']==pytest.approx(100/3,abs=1e-6)
    assert len(result['series']['crsi'])==1
    prices=[100.]
    # strictly increasing percent returns => rank 100 and both short RSIs 100.
    for i in range(1,103):prices.append(prices[-1]*(1+i/10000))
    assert indicators(bars(prices))['latest']['crsi']==100

def test_kdj_recurrence_flat_and_unbounded_j():
    result=indicators(bars([100]*12))
    assert result['series']['kdj_k'][0]['time']==1700000000+8*60
    assert result['latest']['kdj_k']==result['latest']['kdj_d']==result['latest']['kdj_j']==50
    values=[100]*9+[150,200,250,300,350,400]
    result=indicators(bars(values))
    assert any(x['value']>100 for x in result['series']['kdj_j'])
    by={key:{x['time']:x['value'] for x in result['series'][key]} for key in ('kdj_k','kdj_d','kdj_j')}
    for t,j in by['kdj_j'].items():assert j==pytest.approx(3*by['kdj_k'][t]-2*by['kdj_d'][t])

def test_four_buckets_conserve_flow_and_keep_unknown():
    trades=[dict(time=i+1,price=100,size=size) for i,size in enumerate([1,100,2000,2001,9999,10000])]
    quotes=[dict(time=i+1,bid=98,ask=100) for i in range(6)]
    rows=classify_trades(trades,quotes);rows[0]['direction']=0
    result=aggregate_flow(rows)
    assert result['distribution']['small']['unknown']==100
    assert result['distribution']['medium']['buy']==210000
    assert result['distribution']['large']['buy']==1200000
    assert result['distribution']['extra_large']['buy']==1000000
    assert sum(d['buy']-d['sell'] for d in result['distribution'].values())==result['net']
    assert sum(result['curve'][-1][k] for k in result['distribution'])==result['net']
    # Keep the pre-existing three-bucket contract for existing callers.
    assert result['buckets']['large']['buy']==2200000

def test_period_flow_missing_session_is_not_zero_or_bridged():
    d=aggregate_flow([dict(time=1,price=100,size=100,notional=10000,direction=1,bucket='medium')])
    d.update(day='2026-10-01',complete_session=True)
    out=period_flow([{'data':d}],{},['2026-10-01','2026-10-02'])
    assert out['net'] is None and out['distribution']=={} and out['curve']==[]
    assert out['missing_dates']==['2026-10-02']
    current={**d,'day':'2026-10-02','complete_session':False}
    out=period_flow([{'data':d}],current,['2026-10-01','2026-10-02'])
    assert out['net']==20000 and not out['complete_session']
    assert out['curve'][-1]['medium']==20000

@pytest.mark.asyncio
async def test_flow_service_serializable_and_saves_complete_day(tmp_path):
    import json
    from marketpilot.service import Service
    from marketpilot.storage import Store
    from marketpilot.models import envelope
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import exchange_calendars as xcals
    service=Service(Store(tmp_path))
    day=str(xcals.get_calendar('XNYS').date_to_session(datetime.now(ZoneInfo('America/New_York')).date().isoformat(),direction='previous').date())
    data=aggregate_flow([dict(time=1,notional=10000,direction=1,bucket='medium')]);data.update(day=day,complete_session=True)
    async def sample(_):return envelope(data,'fixture','synthetic')
    service.activity.money_flow=sample
    try:
        result=await service.flow('NVDA')
        assert result['data']['views']['day']['net']==10000
        assert result['data']['views']['week']['required_sessions']>0
        json.dumps(result,allow_nan=False)
        assert len(service.store.history('flow_day','NVDA'))==1
        json.dumps(await service.flow('NVDA'),allow_nan=False)
    finally:await service.close()
