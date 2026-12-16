"""策略信号结构化复盘（postmortem）。

把 signals 聚合结果整理为 HOLD/BUY/SELL 原因、证据缺口与审核状态，
便于人工复核。参考 tradermonty signal-postmortem。
"""
from __future__ import annotations

from typing import Any


def from_signals(payload: dict[str, Any] | None) -> dict:
    if not isinstance(payload, dict):
        return {
            'status': 'unavailable',
            'reason': '缺少信号载荷',
            'advisory': True,
            'action': 'HOLD',
            'hold_reasons': ['无信号数据'],
            'evidence_gaps': [],
            'strategies': [],
        }
    data = payload.get('data') if isinstance(payload.get('data'), dict) else payload
    if not isinstance(data, dict):
        return {
            'status': 'unavailable',
            'reason': '信号 data 非对象',
            'advisory': True,
            'action': 'HOLD',
            'hold_reasons': ['信号结构异常'],
            'evidence_gaps': [],
            'strategies': [],
        }

    action = data.get('action') or 'HOLD'
    status = data.get('status') or payload.get('status') or 'unknown'
    gaps = list(data.get('evidence_gaps') or [])
    strategies = data.get('strategies') if isinstance(data.get('strategies'), list) else []
    hold_reasons: list[str] = []
    buy_support: list[str] = []
    sell_support: list[str] = []

    if status in ('stale_price_evidence',) or payload.get('status') == 'stale':
        hold_reasons.append('价格证据过期（stale），强制不输出可执行仓位')
    if status == 'insufficient_backtest_evidence':
        hold_reasons.append(data.get('reason') or '缺少与当前策略/标的/参数匹配且已审核的回测')
    if gaps:
        hold_reasons.append('证据缺口：' + '、'.join(str(g) for g in gaps))

    strategy_rows = []
    for row in strategies:
        if not isinstance(row, dict):
            continue
        name = row.get('strategy') or row.get('name') or 'unknown'
        s_action = row.get('action') or 'HOLD'
        validation = row.get('validation') or 'unvalidated'
        rationale = row.get('rationale') or ''
        strategy_rows.append({
            'strategy': name,
            'action': s_action,
            'confidence': row.get('confidence'),
            'validation': validation,
            'backtest_run': row.get('backtest_run'),
            'rationale': rationale,
        })
        if validation != 'validated':
            hold_reasons.append(f'{name} 尚未绑定已审核回测')
        if s_action == 'BUY':
            buy_support.append(f'{name}: {rationale}' if rationale else name)
        elif s_action == 'SELL':
            sell_support.append(f'{name}: {rationale}' if rationale else name)

    if action == 'HOLD' and not hold_reasons:
        hold_reasons.append(data.get('reason') or '综合得分未越过买卖阈值')

    # 去重并保序
    seen = set()
    unique_holds = []
    for item in hold_reasons:
        if item not in seen:
            seen.add(item)
            unique_holds.append(item)

    return {
        'ticker': data.get('ticker'),
        'action': action,
        'status': status,
        'confidence': data.get('confidence'),
        'size_pct': data.get('size_pct'),
        'price': data.get('price'),
        'price_timestamp': data.get('price_timestamp') or payload.get('timestamp'),
        'replay_id': data.get('replay_id'),
        'hold_reasons': unique_holds,
        'buy_support': buy_support,
        'sell_support': sell_support,
        'evidence_gaps': gaps,
        'validated_backtests': list((data.get('validated_backtests') or {}).keys())
        if isinstance(data.get('validated_backtests'), dict) else [],
        'rejected_backtests': data.get('rejected_backtests') or [],
        'strategies': strategy_rows,
        'envelope_status': payload.get('status'),
        'advisory': True,
        'note': '结构化复盘仅整理既有信号与缺口，不新增买卖判断。',
    }
