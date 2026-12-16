"""Bounded, deterministic OHLCV execution study. Never places orders."""
import math
from datetime import datetime, timezone
from pydantic import BaseModel, Field, ConfigDict
from .multi_timeframe import study, digest, VERSION as SIGNAL_VERSION, PARAMETERS

VERSION = 'mtf-execution-v2'
READABLE_ENGINES = {'mtf-execution-v1', VERSION}
LEGACY_WARNING = ('此报告使用旧撮合规则，未包含跳空后的资金上限复核及单根成交量进出共享修正。'
                  '历史结果保留原样；重新运行将使用修正规则。')


class Settings(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, validate_default=True)
    initial_cash: float = Field(default=100000, ge=1000, le=10000000)
    commission_bps: float = Field(default=5, ge=0, le=100)
    slippage_bps: float = Field(default=1, ge=0, le=100)
    risk_pct: float = Field(default=1, ge=.1, le=5)
    allocation_pct: float = Field(default=100, ge=1, le=100)
    participation_pct: float = Field(default=1, ge=.01, le=10)
    stop_atr: float = Field(default=2, ge=.5, le=10)
    target_r: float = Field(default=2, ge=.5, le=10)
    max_hold_bars: int = Field(default=20, ge=1, le=200)
    allow_short: bool = False
    borrow_apr_pct: float = Field(default=3, ge=0, le=100)


def simulate(bars, signals, settings, start=None, end=None):
    """Strategy decisions see only a completed signal bar. The subsequent
    bar's OHLCV is used solely by the explicitly hypothetical fill model."""
    cfg = settings if isinstance(settings, Settings) else Settings(**settings)
    terminal = end is None
    start = bars[0]['time'] if start is None and bars else start
    end = bars[-1]['available_at'] if end is None and bars else end
    cash = cfg.initial_cash
    fee_rate, slip = cfg.commission_bps/10000, cfg.slippage_bps/10000
    position = pending = None
    trades, skipped = [], []
    curve = [{'time':start,'equity':cfg.initial_cash}] if bars else []
    intents = {s['formed_at']: s for s in signals if start <= s['confirmed_at'] and
               (s['confirmed_at'] <= end if terminal else s['confirmed_at'] < end)} if bars else {}

    def borrow(pos, stamp):
        return pos['notional'] * cfg.borrow_apr_pct/100 * max(0, stamp-pos['entry_time'])/(365*86400) if pos['side']==-1 else 0.

    def close(pos, raw_price, stamp, available, reason, bar_time, volume_limit, volume_used):
        nonlocal cash
        fill = raw_price*(1-pos['side']*slip)
        exit_fee = fill*pos['quantity']*fee_rate
        financing = borrow(pos, stamp)
        execution_pnl = pos['side']*(fill-pos['entry_price'])*pos['quantity']
        cash += pos['notional']+execution_pnl-exit_fee-financing
        gross = pos['side']*(raw_price-pos['entry_raw'])*pos['quantity']
        slippage_cost = (abs(fill-raw_price)+abs(pos['entry_price']-pos['entry_raw']))*pos['quantity']
        net = execution_pnl-pos['entry_commission']-exit_fee-financing
        trades.append({**pos, 'exit_time': stamp, 'exit_available_at': available,
                       'exit_raw': raw_price, 'exit_price': fill, 'exit_commission': exit_fee,
                       'exit_bar_time': bar_time, 'exit_volume_limit': volume_limit,
                       'exit_volume_used_before': volume_used,
                       'exit_reason': reason, 'gross_pnl': gross, 'slippage_cost': slippage_cost,
                       'commission_cost': pos['entry_commission']+exit_fee, 'borrow_cost': financing,
                       'net_pnl': net, 'r': net/(pos['risk_distance']*pos['quantity']),
                       'balance_after': cash})

    for bar in bars:
        if bar['available_at'] < start:
            continue
        if bar['time'] >= end:
            break
        active = bar['time'] >= start and bar['available_at'] <= end
        if active:
            volume_budget = math.floor(bar['volume']*cfg.participation_pct/100)
            volume_used = 0
            if pending and bar['time'] >= pending['signal']['confirmed_at']:
                order = pending; pending = None
                side, distance = order['side'], order['distance']
                fill = bar['open']*(1+side*slip)
                # Gap fills may shrink an existing intent, never enlarge it.
                # Recheck the configured allocation, not just total cash.
                allocation_budget = cash*cfg.allocation_pct/100
                cash_cap = max(0, math.floor(allocation_budget/(fill*(1+fee_rate))))
                qty = min(order['desired_quantity'], volume_budget-volume_used, cash_cap)
                stop, target = fill-side*distance, fill+side*distance*cfg.target_r
                if qty < 1 or min(stop, target) <= 0:
                    skipped.append({'signal_id': order['signal']['id'], 'reason': 'fill_constraints', 'time': bar['time']})
                else:
                    notional = qty*fill; entry_fee = notional*fee_rate
                    cash -= notional+entry_fee
                    volume_used += qty
                    position = {'signal_id': order['signal']['id'], 'signal_confirmed_at': order['signal']['confirmed_at'],
                                'signal_evidence_hash': order['signal'].get('evidence_hash'), 'side': side,
                                'entry_time': bar['time'], 'entry_available_at': bar['available_at'],
                                'entry_raw': bar['open'], 'entry_price': fill, 'quantity': qty,
                                'entry_bar_time': bar['time'], 'entry_volume_limit': volume_budget,
                                'entry_allocation_budget': allocation_budget,
                                'desired_quantity': order['desired_quantity'], 'notional': notional,
                                'entry_commission': entry_fee, 'risk_distance': distance,
                                'stop_price': stop, 'target_price': target, 'bars_held': 0}
            if position:
                pos = position; pos['bars_held'] += 1
                raw = stamp = reason = None
                if bar['volume'] > 0:
                    long = pos['side']==1
                    stop_open = bar['open']<=pos['stop_price'] if long else bar['open']>=pos['stop_price']
                    target_open = bar['open']>=pos['target_price'] if long else bar['open']<=pos['target_price']
                    stop_hit = bar['low']<=pos['stop_price'] if long else bar['high']>=pos['stop_price']
                    target_hit = bar['high']>=pos['target_price'] if long else bar['low']<=pos['target_price']
                    if pos.get('pending_exit'):
                        raw, stamp, reason = bar['open'], bar['time'], 'liquidity_deferred_'+pos['pending_exit']
                    elif stop_open:
                        raw, stamp, reason = bar['open'], bar['time'], 'stop_gap'
                    elif target_open:
                        # Do not assume favorable gap price improvement.
                        raw, stamp, reason = pos['target_price'], bar['time'], 'target_gap_capped'
                    elif stop_hit:
                        raw, stamp, reason = pos['stop_price'], bar['available_at'], 'stop_first_ambiguous' if target_hit else 'stop'
                    elif target_hit:
                        raw, stamp, reason = pos['target_price'], bar['available_at'], 'target'
                    elif pos['bars_held']>=cfg.max_hold_bars:
                        raw, stamp, reason = bar['close'], bar['available_at'], 'holding_limit'
                if raw is not None and volume_budget-volume_used<pos['quantity']:
                    pos.setdefault('pending_exit',reason)
                    pos.setdefault('exit_trigger_available_at',bar['available_at'])
                    pos.setdefault('exit_trigger_volume_limit',volume_budget)
                    pos.setdefault('exit_trigger_volume_used',volume_used)
                    raw = None
                if raw is not None:
                    close(pos, raw, stamp, bar['available_at'], reason, bar['time'],volume_budget,volume_used)
                    volume_used += pos['quantity']; position = None
            equity = cash
            if position:
                equity += position['notional']+position['side']*(bar['close']-position['entry_price'])*position['quantity']-borrow(position,bar['available_at'])
            curve.append({'time': bar['available_at'], 'equity': equity,
                          'volume_limit': volume_budget,'executed_shares':volume_used})

        signal = intents.get(bar['time'])
        if signal:
            reason = None
            side = 1 if signal['direction']=='up' else -1
            distance = signal.get('atr',0)*cfg.stop_atr
            if position: reason = 'position_open'
            elif pending: reason = 'order_pending'
            elif side==-1 and not cfg.allow_short: reason = 'short_disabled'
            elif cash<=0: reason = 'insufficient_capital'
            elif distance<=0 or bar.get('volume') is None: reason = 'sizing_data_missing'
            elif bar['volume']==0: reason = 'zero_signal_volume'
            if reason:
                skipped.append({'signal_id': signal['id'], 'reason': reason, 'time': signal['confirmed_at']})
            else:
                # All desired sizing inputs are known at the signal close.
                reference = bar['close']*(1+side*slip)
                desired = math.floor(min(cash*cfg.risk_pct/100/distance,
                                         cash*cfg.allocation_pct/100/(reference*(1+fee_rate)),
                                         bar['volume']*cfg.participation_pct/100))
                if desired<1:
                    skipped.append({'signal_id':signal['id'],'reason':'size_below_one_share','time':signal['confirmed_at']})
                else:
                    pending = {'signal': signal, 'side': side, 'distance': distance, 'desired_quantity': desired}
    if pending:
        skipped.append({'signal_id':pending['signal']['id'],'reason':'no_next_bar','time':pending['signal']['confirmed_at']})
    ending = curve[-1]['equity'] if curve else cfg.initial_cash
    peak, drawdown = cfg.initial_cash, 0.
    for point in curve:
        peak = max(peak,point['equity']); drawdown = max(drawdown,(peak-point['equity'])/peak)
    positive = sum(t['net_pnl'] for t in trades if t['net_pnl']>0)
    negative = -sum(t['net_pnl'] for t in trades if t['net_pnl']<0)
    open_mark = None
    if position and curve:
        last = next(b for b in reversed(bars) if b['available_at']==curve[-1]['time'])
        open_mark = {**position, 'mark_time': last['available_at'], 'mark_price': last['close'],
                     'accrued_borrow': borrow(position,last['available_at']),
                     'unrealized_net': position['side']*(last['close']-position['entry_price'])*position['quantity']-position['entry_commission']-borrow(position,last['available_at'])}
    return {'start':start,'end':end,'metrics':{
        'closed_trades':len(trades), 'long_trades':sum(t['side']==1 for t in trades),
        'short_trades':sum(t['side']==-1 for t in trades), 'ending_equity':ending,
        'total_pnl':ending-cfg.initial_cash, 'return_pct':(ending/cfg.initial_cash-1)*100,
        'realized_net_pnl':sum(t['net_pnl'] for t in trades),
        'win_rate_pct':100*sum(t['net_pnl']>0 for t in trades)/len(trades) if trades else None,
        'profit_factor':positive/negative if negative else None,
        'profit_factor_note':'无亏损成交，PF不定义' if trades and not negative else '无已平仓成交' if not trades else None,
        'average_r':sum(t['r'] for t in trades)/len(trades) if trades else None,
        'max_drawdown_pct':drawdown*100,
        'commission_cost':sum(t['commission_cost'] for t in trades)+(position['entry_commission'] if position else 0),
        'slippage_cost':sum(t['slippage_cost'] for t in trades)+(abs(position['entry_price']-position['entry_raw'])*position['quantity'] if position else 0),
        'borrow_cost':sum(t['borrow_cost'] for t in trades)+(open_mark['accrued_borrow'] if open_mark else 0),
        'insolvent':ending<=0}, 'trades':trades,'skipped':skipped,'equity_curve':curve,'open_position':open_mark}


def run(symbol, base, confirm, envelopes, settings, as_of=None, clock=None):
    cfg = settings if isinstance(settings,Settings) else Settings(**settings)
    analysis = study(symbol,base,confirm,envelopes,as_of,clock,internal=True)
    internal = analysis.pop('_calculation'); first,higher = internal['base'],internal['higher']
    reason = None
    if analysis['status']!='ok': reason='来源或数据质量未通过，不能把缺失/旧输入当成完整回测。'
    elif not first['bars'] or not higher['bars']: reason='没有足够已完成K线。'
    elif not first['currency'] or first['currency']!=higher['currency']: reason='价格币种缺失或两个周期币种不同，无法核验账户单位。'
    elif any(b['volume'] is None for b in first['bars']): reason='基础周期成交量存在缺失，无法实施成交量约束，不生成虚构成交。'
    elif len(first['bars'])<144 or len(higher['bars'])<144: reason='EMA144尚未预热，回测样本不足。'
    if reason:
        return {'status':'unavailable','reason':reason,'frames':analysis['frames'],'ticker':symbol,'engine':VERSION}
    snapshots = [{'interval':f['interval'],'source':f['source'],'currency':f['currency'],'status':f['status'],
                  'source_timestamp':f['source_timestamp'],'retrieved_at':f['retrieved_at'],'delay':f['delay'],
                  'as_of':f['as_of'],'bars':f['bars']} for f in (first,higher)]
    data_hash = digest([{k:v for k,v in s.items() if k not in ('retrieved_at','as_of','source_timestamp')} for s in snapshots])
    signature = digest([symbol,base,confirm,VERSION,SIGNAL_VERSION,PARAMETERS,cfg.model_dump(),data_hash])
    main = simulate(first['bars'],internal['signals'],cfg)
    split = first['bars'][int(len(first['bars'])*.7)]['time']
    train = simulate(first['bars'],internal['signals'],cfg,end=split)
    holdout = simulate(first['bars'],internal['signals'],cfg,start=split)
    zero = simulate(first['bars'],internal['signals'],cfg.model_copy(update={'commission_bps':0,'slippage_bps':0,'borrow_apr_pct':0}))
    return {'id':'mtf-bt-'+signature[:24],'signature':signature,'status':'completed','ticker':symbol,
            'engine':VERSION,'signal_version':SIGNAL_VERSION,'parameters':cfg.model_dump(),
            'execution_policy':{'entry_allocation':'Gap fills recheck allocation including entry commission; intent may only shrink.',
                                'bar_volume':'Entry and exit share one aggregate per-bar participation budget.'},
            'signal_parameters':PARAMETERS,'base':base,'confirm':confirm,'currency':first['currency'],
            'as_of':analysis['as_of'],'created_at':analysis['generated_at'],'dataset_hash':data_hash,
            'source_evidence':snapshots,'signals_count':len(internal['signals']),
            'result':main,'validation':{'split_at':split,'train':train,'holdout':holdout,
             'note':'按时间前70%/后30%分别独立起始账户；同一固定参数，无搜索调优。指标可用先前历史预热，不是独立盲测或策略审核通过。'},
            'zero_cost_comparison':{'metrics':zero['metrics'],'note':'零手续费/滑点/借券费的假设对照；资金与成交路径可能改变，差额不是纯费用归因。'},
            'limitations':['模拟成交，不连接券商，不代表真实可成交或未来收益。',
             '信号完成后下一根可得K线开盘模拟入场；意图只用已知收盘、ATR及成交量；开盘按原资金占比连同手续费复核，只缩量不加量。',
             '单根整根成交量仅用于假设成交约束，不能证明开盘流动性；进出共享同一参与率预算。出场全有全无，余量不足顺延到下一根可成交开盘，零成交量bar不成交。',
             '同bar双触按止损优先，跳空止损按开盘；止盈跳空不计有利价格改善。触发成交含不利滑点，可能落在bar高低范围外。',
             '一笔持仓，不加仓/反手；最大持有bar数到期按收盘模拟，末尾未平仓仅盯市，不纳入胜率/PF。',
             '最大回撤按逐bar收盘权益统计，不代表bar内最坏回撤；不计算年化收益或Sharpe。',
             '未建模订单簿、市场冲击、税费、分红/拆股现金流；理论做空计自设借券年费，未核验借券可得性及真实费用。',
             '当前下载的历史价格可被供应商修订，不是当时归档的逐笔或完整点时数据；参数与费用是研究假设。']}
