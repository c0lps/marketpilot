"""研究用回撤 / 风险熔断建议（advisory）。

参考 SilentFleetKK/riskguard 与 tradermonty drawdown-circuit-breaker：
基于已审核回测指标给出 TRADING_ALLOWED / COOLDOWN / HALTED 建议。
不下单、不拦截 Workspace 任务，缺数时 fail-closed 为 PARTIAL。
"""
from __future__ import annotations

import math
from typing import Any


DEFAULTS = {
    'max_strategy_drawdown': 0.25,   # 单策略 |max_drawdown| 上限
    'max_avg_drawdown': 0.15,        # 已审核策略平均回撤
    'min_sharpe': 0.0,               # 全部策略 Sharpe 均 <= 此值 → COOLDOWN
}


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _metric_drawdown(metrics: dict) -> float | None:
    dd = metrics.get('max_drawdown')
    if not _finite(dd):
        return None
    # 兼容 -0.2 与 20(%) 两种常见口径；绝对值 >1 时按百分比处理。
    value = abs(float(dd))
    if value > 1.0:
        value = value / 100.0
    return value


def evaluate(validated_runs: dict[str, Any] | list | None, *,
             thresholds: dict | None = None,
             as_of: str | None = None) -> dict:
    """评估研究风险门禁。

    ``validated_runs`` 可为 strategy→run 映射，或含 metrics 的列表。
    """
    rules = {**DEFAULTS, **(thresholds or {})}
    rows: list[dict] = []
    if isinstance(validated_runs, dict):
        items = validated_runs.items()
    elif isinstance(validated_runs, list):
        items = ((row.get('strategy') or row.get('run_id') or f'run-{i}', row)
                 for i, row in enumerate(validated_runs))
    else:
        items = []

    incomplete = False
    for name, run in items:
        if not isinstance(run, dict):
            incomplete = True
            continue
        metrics = run.get('metrics') if isinstance(run.get('metrics'), dict) else run
        if not isinstance(metrics, dict):
            incomplete = True
            continue
        dd = _metric_drawdown(metrics)
        sharpe = metrics.get('sharpe')
        if dd is None or not _finite(sharpe):
            incomplete = True
            rows.append({'strategy': name, 'max_drawdown': dd, 'sharpe': sharpe if _finite(sharpe) else None,
                         'validated': bool(run.get('validated', True)), 'usable': False})
            continue
        rows.append({
            'strategy': name,
            'max_drawdown': dd,
            'sharpe': float(sharpe),
            'run_id': run.get('run_id'),
            'validated': bool(run.get('validated', True)),
            'usable': bool(run.get('validated', True)),
        })

    usable = [r for r in rows if r.get('usable')]
    triggered: list[dict] = []
    recommendation = 'TRADING_ALLOWED'
    data_quality = 'EMPTY_STATE' if not rows else ('PARTIAL' if incomplete or not usable else 'OK')

    if not usable:
        if rows:
            recommendation = 'HALTED'
            triggered.append({
                'rule': 'incomplete_or_unvalidated_metrics',
                'detail': '有回测记录但缺少可用的有限 max_drawdown/sharpe，或未通过审核',
            })
        else:
            recommendation = 'TRADING_ALLOWED'
            triggered.append({
                'rule': 'empty_state',
                'detail': '无已审核回测；允许继续研究，但不输出可执行仓位建议',
            })
    else:
        worst = max(r['max_drawdown'] for r in usable)
        avg = sum(r['max_drawdown'] for r in usable) / len(usable)
        if worst > rules['max_strategy_drawdown']:
            recommendation = 'HALTED'
            triggered.append({
                'rule': 'max_strategy_drawdown',
                'threshold': rules['max_strategy_drawdown'],
                'observed': worst,
                'detail': f'单策略回撤 {worst:.2%} 超过上限',
            })
        elif avg > rules['max_avg_drawdown']:
            recommendation = 'HALTED'
            triggered.append({
                'rule': 'max_avg_drawdown',
                'threshold': rules['max_avg_drawdown'],
                'observed': avg,
                'detail': f'已审核策略平均回撤 {avg:.2%} 超过上限',
            })
        elif all(r['sharpe'] <= rules['min_sharpe'] for r in usable):
            recommendation = 'COOLDOWN'
            triggered.append({
                'rule': 'min_sharpe',
                'threshold': rules['min_sharpe'],
                'detail': '全部可用策略 Sharpe 未高于门槛，建议冷却后再扩仓研究',
            })

    return {
        'as_of': as_of,
        'recommendation': recommendation,
        'data_quality': data_quality,
        'rules_triggered': triggered,
        'thresholds': rules,
        'metrics': {
            'strategies_scanned': len(rows),
            'strategies_usable': len(usable),
            'worst_drawdown': max((r['max_drawdown'] for r in usable), default=None),
            'avg_drawdown': (sum(r['max_drawdown'] for r in usable) / len(usable)) if usable else None,
        },
        'strategies': rows,
        'advisory': True,
        'enforces_orders': False,
        'note': '仅研究建议：不拦截任务、不下单、不替代人工判断。',
    }
