import json,math
from pathlib import Path
import pytest
from marketpilot.analytics.flow import classify_trades,aggregate_flow
from marketpilot.analytics.indicators import indicators
from marketpilot.analytics.strategies import aggregate
from marketpilot.models import Signal,ticker,envelope
from marketpilot.service import Service
from marketpilot.storage import Store
from marketpilot.alerts import evaluate

FIX=Path(__file__).parent/'fixtures'
def test_lee_ready_fixture():
    f=json.loads((FIX/'trades.json').read_text());rows=classify_trades(f['trades'],f['quotes'])
    assert [r['direction'] for r in rows]==f['expected_directions']
    assert [r['bucket'] for r in rows]==['small','medium','large','small','small']
    assert aggregate_flow(rows)['net']==pytest.approx(-301120)
def test_quote_no_lookahead():
    rows=classify_trades([{'time':1,'price':100,'size':1}],[{'time':2,'bid':90,'ask':91}])
    assert rows[0]['direction']==0

def test_indicators_flat_and_rising():
    bars=[{'time':1700000000+i*86400,'open':100,'high':101,'low':99,'close':100,'volume':10} for i in range(80)]
    latest=indicators(bars)['latest']
    assert latest['rsi14']==50
    assert latest['ma20']==100
    assert latest['macd']==0
    assert latest['atr14']==2
    assert latest['vwap']==100
    for i,b in enumerate(bars): b.update(open=100+i,close=100+i,high=101+i,low=99+i)
    assert indicators(bars)['latest']['rsi14']==100

def test_aggregation_requires_run_and_handles_risk():
    signal=Signal(strategy='trend',action='BUY',confidence=.8,rationale='test')
    assert aggregate([signal],100,2,{})['size_pct']==0
    runs={'trend':{'validated':True,'run_id':'fixture-run','metrics':{'sharpe':1.,'max_drawdown':-.1}}}
    result=aggregate([signal],100,2,runs)
    assert result['action']=='BUY'
    assert result['stop_loss']==96
    assert result['take_profit']==108
    assert result['size_pct']==10
    assert result['strategies'][0]['backtest_run']=='fixture-run'
    runs['trend']['metrics']['sharpe']=float('nan')
    assert aggregate([signal],100,2,runs)['action']=='HOLD'

@pytest.mark.asyncio
async def test_cache_stale_preserves_source_time(tmp_path):
    service=Service(Store(tmp_path))
    original=envelope({'price':100},'fixture','15 minutes',timestamp='2020-01-01T00:00:00+00:00')
    async def good(): return original
    async def bad(): raise RuntimeError('provider failed')
    await service.cached('test',0,good,'fixture')
    stale=await service.cached('test',0,bad,'fixture')
    assert stale['status']=='stale'
    assert stale['timestamp']==original['timestamp']
    assert stale['delay']=='15 minutes'
    assert stale['age_seconds']>1000
    await service.close()

def test_alert_edges_and_ticker():
    assert evaluate({'kind':'price_above','threshold':100},{'price_above':101})
    assert not evaluate({'kind':'price_above','threshold':100},{'price_above':None})
    assert ticker('nvda')=='NVDA'
    with pytest.raises(ValueError): ticker('../config')

def test_weak_backtest_does_not_become_full_confidence():
    signal=Signal(strategy='trend',action='BUY',confidence=.65,rationale='fixture')
    runs={'trend':{'validated':True,'run_id':'weak','metrics':{'sharpe':.41,'max_drawdown':-.2},'walk_forward':{'consistency_rate':.4}}}
    r=aggregate([signal],100,2,runs)
    assert r['confidence']<.1 and r['action']=='HOLD' and r['size_pct']==0

def test_midpoint_tick_carry_and_stale_quote():
    trades=[{'time':1,'price':100,'size':1},{'time':2,'price':101,'size':1},{'time':3,'price':101,'size':1},{'time':30,'price':100,'size':1}]
    quotes=[{'time':1,'bid':100,'ask':102}]
    r=classify_trades(trades,quotes)
    assert [x['direction'] for x in r]==[-1,1,1,-1]
    assert r[-1]['method']=='tick'

def test_flow_incomplete_history_is_not_zero():
    from marketpilot.adapters.flow_history import cumulative
    days=[f'2026-09-{x:02}' for x in range(1,21)]
    history=[{'data':{'day':d,'complete_session':True,'net':2}} for d in days]
    assert cumulative(history,days)['history_20d']['net']==40
    assert cumulative(history[:-1],days)['history_5d']['net'] is None

def test_sec_form4_fixture():
    from marketpilot.analytics.filings import parse_form4
    xml=(FIX/'form4.xml').read_bytes()
    rows=parse_form4(xml,'https://www.sec.gov/example','2026-09-25')
    assert rows[0]['notional']==250000
    assert rows[0]['side']=='purchase'
    assert rows[0]['transaction_date']=='2026-09-24'

def test_event_strategy_requires_actual_transaction():
    from marketpilot.analytics.strategies import compute_signals
    from datetime import datetime,timezone
    f={'transactions':[{'filed_at':datetime.now(timezone.utc).date().isoformat(),'side':'purchase','notional':250000,'source':'synthetic fixture'}]}
    r=compute_signals('NVDA',[],{},filings=f)
    assert next(s for s in r if s.strategy=='event').action=='BUY'
    assert next(s for s in compute_signals('NVDA',[],{}) if s.strategy=='event').confidence==0

@pytest.mark.asyncio
async def test_quote_uses_previous_session_close():
    from marketpilot.adapters.market import MarketAdapter
    m=MarketAdapter(None)
    async def history(symbol,interval,range_override=None,allow_yfinance_fallback=True):return {'data':{'bars':[{'time':1700000000,'close':110}],'meta':{'chartPreviousClose':50,'previousClose':100}}}
    m.history=history
    q=await m.quote('NVDA')
    assert q['data']['change_pct']==pytest.approx(10)
    assert q['delay_level']=='unknown'

def test_manifest_tamper_rejected(tmp_path):
    import hashlib,csv
    from marketpilot.analytics.registry import load_evidence
    from marketpilot.analytics.strategies import strategy_fingerprint
    run=tmp_path/'fixture_run';(run/'code').mkdir(parents=True);(run/'artifacts').mkdir()
    (run/'config.json').write_text(json.dumps({'codes':['NVDA.US'],'interval':'1D'}));(run/'code/signal_engine.py').write_text('# synthetic fixture')
    (run/'artifacts/metrics.csv').write_text('annual_return,sharpe,sortino,max_drawdown,win_rate,profit_loss_ratio,avg_turnover\n0.1,1,1,-0.1,0.5,1,0.1\n')
    (run/'artifacts/validation.json').write_text(json.dumps({'walk_forward':{'windows':[{'return':.1}]}}))
    entry={'reviewed':True,'run_id':'fixture_run','strategy_fingerprint':strategy_fingerprint('trend')}
    for file,key in [('config.json','config_sha256'),('code/signal_engine.py','code_sha256'),('artifacts/metrics.csv','metrics_sha256'),('artifacts/validation.json','validation_sha256')]:entry[key]=hashlib.sha256((run/file).read_bytes()).hexdigest()
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps({'NVDA':{'trend':entry}}))
    accepted,rejected=load_evidence('NVDA',manifest,[tmp_path]);assert 'trend' in accepted and not rejected
    (run/'code/signal_engine.py').write_text('# changed')
    accepted,rejected=load_evidence('NVDA',manifest,[tmp_path]);assert not accepted and rejected[0]['reason']=='artifact_changed'

def test_news_relevance_and_cross_publisher_dedup():
    from marketpilot.adapters.news import relevant,deduplicate
    assert relevant('Nvidia reports results','NVDA')
    assert not relevant('Netflix reports results','NVDA')
    items=[{'id':'1','title':'Nvidia reports results!','url':'https://one.example/a'}, {'id':'2','title':'Nvidia reports results','url':'https://two.example/a'}]
    result=deduplicate(items)
    assert len(result)==1 and result[0]['alternate_urls']==['https://two.example/a']
