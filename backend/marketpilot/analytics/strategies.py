"""Signals are candidates until a matching, audited Vibe run exists."""
import math,hashlib,json
from datetime import datetime,timezone,timedelta
import numpy as np
import pandas as pd
from ..models import Signal

PARAMETERS={'trend':{'fast':20,'slow':50,'target':.95},'mean_reversion':{'rsi':14,'enter':30,'exit':55},'momentum':{'lookback':20,'threshold':.05},'event':{'form4_days':5,'minimum_notional':100000},'options_flow':{'volume_oi':3,'minimum_premium':100000,'bias_ratio':2},'ml_factor':{'target_days':5,'trees':60,'leaves':7,'seed':42}}
def strategy_fingerprint(name):return hashlib.sha256(json.dumps({'name':name,'parameters':PARAMETERS[name],'implementation_version':2},sort_keys=True).encode()).hexdigest()

NAMES={'trend':'趋势跟踪','mean_reversion':'均值回归','momentum':'动量因子','event':'事件驱动','options_flow':'期权流跟随','ml_factor':'ML 因子'}
def ml_probability(bars):
    if len(bars)<200: return None
    from lightgbm import LGBMClassifier
    f=pd.DataFrame(bars); c=f.close; v=f.volume
    x=pd.DataFrame({'ret1':c.pct_change(),'ret5':c.pct_change(5),'ret20':c.pct_change(20),'vol20':c.pct_change().rolling(20).std(),'volume_ratio':v/v.rolling(20).mean(),'ma_gap':c/c.rolling(20).mean()-1}).replace([np.inf,-np.inf],np.nan)
    # Latest five rows have no observed future labels. Purge them from fitting.
    future=c.shift(-5)/c-1; valid=x.notna().all(axis=1)&future.notna()
    train_x=x[valid]; train_y=(future[valid]>0).astype(int)
    if len(train_x)<120 or train_y.nunique()<2 or x.iloc[-1].isna().any(): return None
    model=LGBMClassifier(n_estimators=60,num_leaves=7,max_depth=3,min_child_samples=25,verbosity=-1,n_jobs=1,random_state=42)
    model.fit(train_x,train_y)
    return float(model.predict_proba(x.iloc[[-1]])[0,1])

def compute_signals(symbol,bars,ind,news=None,options=None,filings=None):
    latest=ind.get('latest',{}); price=bars[-1]['close'] if bars else None
    base={'source':'Yahoo Finance','timestamp':bars[-1]['time'] if bars else None,'interval':'1d'}
    signals=[]
    def add(name,action,confidence,why,evidence=None):
        signals.append(Signal(strategy=name,action=action,confidence=confidence,rationale=why,evidence=evidence or [base]))
    ma20=latest.get('ma20'); ma50=latest.get('ma50'); rsi=latest.get('rsi14')
    add('trend','BUY' if ma20 and ma50 and ma20>ma50 else 'SELL' if ma20 and ma50 else 'HOLD',.65 if ma20 and ma50 else 0,'SMA20 > SMA50 时持有；未匹配回测前只展示候选')
    add('mean_reversion','BUY' if rsi is not None and rsi<30 else 'SELL' if rsi is not None and rsi>55 else 'HOLD',.55 if rsi is not None else 0,f'RSI14={rsi}; <30 入场，>55 退出（非做空）')
    momentum=price/bars[-21]['close']-1 if len(bars)>20 else None
    add('momentum','BUY' if momentum is not None and momentum>.05 else 'SELL' if momentum is not None else 'HOLD',.6 if momentum is not None else 0,f'20 日收益={momentum}; 阈值 5%')
    cutoff=(datetime.now(timezone.utc)-timedelta(days=5)).date().isoformat()
    transactions=[x for x in (filings or {}).get('transactions',[]) if x.get('filed_at','')>=cutoff and x.get('side') in ('purchase','sale')]
    net=sum(x['notional']*(1 if x['side']=='purchase' else -1) for x in transactions)
    add('event','BUY' if net>100000 else 'SELL' if net< -100000 else 'HOLD',.35 if transactions else 0,f'近 5 日披露 Form 4 非衍生品 P/S 净金额 {net if transactions else None}；披露滞后，不代表即时成交；不把 8-K 标题当业绩超预期',transactions)
    unusual=[x for x in (options or {}).get('contracts',[]) if x.get('unusual')]
    calls=sum(x['premium'] for x in unusual if x['type']=='call');puts=sum(x['premium'] for x in unusual if x['type']=='put')
    bias=(calls-puts)/(calls+puts) if calls+puts else 0
    add('options_flow','BUY' if bias>1/3 else 'SELL' if bias< -1/3 else 'HOLD',.25 if unusual else 0,f'异常合约 call/put 成交名义金额偏向 {bias:.2f}；仅低置信活动代理，不能确认买方或开平仓',unusual[:10])
    try: probability=ml_probability(bars)
    except Exception: probability=None
    add('ml_factor','BUY' if probability is not None and probability>.6 else 'SELL' if probability is not None and probability<.4 else 'HOLD',abs(probability-.5)*2 if probability is not None else 0,f'LightGBM 未来 5 日上涨概率={probability}；尚需 Vibe walk-forward 验证')
    return signals

def aggregate(signals,price,atr,evidence_runs,risk_budget=.005,max_position=.1):
    """Only validated matching runs with finite metrics can influence a recommendation."""
    eligible=[]
    for signal in signals:
        run=evidence_runs.get(signal.strategy)
        if not run or not run.get('validated') or not run.get('run_id'): continue
        metrics=run.get('metrics',{}); sharpe=metrics.get('sharpe'); dd=metrics.get('max_drawdown')
        if sharpe is None or dd is None or not math.isfinite(sharpe) or not math.isfinite(dd): continue
        weight=max(0.,min(1.,sharpe))/(1+abs(dd)*10)
        wf=run.get('walk_forward',{}); weight*=max(0,min(1,wf.get('consistency_rate',1)))
        signal.validation='validated'; signal.backtest_run=run['run_id']; signal.evidence.append({'source':'Vibe','run_id':run['run_id'],'metrics':metrics})
        eligible.append((signal,weight))
    total=sum(w for _,w in eligible)
    score=sum((1 if s.action=='BUY' else -1 if s.action=='SELL' else 0)*w*s.confidence for s,w in eligible)/max(1.,total) if total else 0
    action='BUY' if score>.25 else 'SELL' if score<-.25 else 'HOLD'
    stop_distance=2*atr if atr and atr>0 and price else None
    drawdown=max((abs(evidence_runs[s.strategy]['metrics']['max_drawdown']) for s,_ in eligible),default=1.)
    size=min(max_position,risk_budget/(stop_distance/price),.03/max(drawdown,.01))*100 if stop_distance and action=='BUY' else 0
    return {'action':action,'confidence':abs(score),'entry_low':round(price-.25*atr,2) if action=='BUY' and atr else None,'entry_high':round(price+.25*atr,2) if action=='BUY' and atr else None,'stop_loss':round(max(0,price-stop_distance),2) if action=='BUY' and stop_distance else None,'take_profit':round(price+2*stop_distance,2) if action=='BUY' and stop_distance else None,'size_pct':round(size,2),'horizon':'5–20 trading days','risk_budget':risk_budget,'drawdown_budget':.03,'status':'validated' if total else 'insufficient_backtest_evidence','reason':'Vibe performance weighted candidates' if total else '没有与当前策略、标的、参数匹配且完成审核的 Vibe 回测；不输出可执行价位或仓位','strategies':[s.model_dump() for s in signals]}

class Strategy:
    """Uniform pluggable strategy interface over a shared evidence bundle."""
    def __init__(self,name):
        if name not in NAMES:raise ValueError('Unknown strategy')
        self.name=name
    def compute_signal(self,ticker,data):
        return next(s for s in compute_signals(ticker,data['bars'],data['indicators'],data.get('news'),data.get('options'),data.get('filings')) if s.strategy==self.name)
