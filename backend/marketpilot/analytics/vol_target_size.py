"""波动率目标仓位建议（advisory）。

按目标年化波动与已实现波动（或 ATR/价格）换算名义仓位比例。
参考 tradermonty volatility-target-sizer。不下单；缺数返回 unavailable。
"""
from __future__ import annotations

import math
from typing import Any

TRADING_DAYS = 252


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def realized_vol_from_closes(closes: list[float], window: int = 20) -> float | None:
    if not isinstance(closes, list) or len(closes) < window + 1:
        return None
    rets = []
    for i in range(-window, 0):
        prev, cur = closes[i - 1], closes[i]
        if not (_finite(prev) and _finite(cur)) or prev <= 0:
            return None
        rets.append(math.log(cur / prev))
    if len(rets) < 2:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var * TRADING_DAYS)


def atr_vol_proxy(price: float, atr: float) -> float | None:
    """用 ATR/价格 * sqrt(252) 作为粗波动代理，仅在无收益序列时使用。"""
    if not (_finite(price) and _finite(atr)) or price <= 0 or atr <= 0:
        return None
    return (atr / price) * math.sqrt(TRADING_DAYS)


def compute(*, price: float | None, closes: list[float] | None = None,
            atr: float | None = None, target_vol: float = 0.15,
            max_position: float = 1.0, window: int = 20) -> dict[str, Any]:
    if not _finite(target_vol) or target_vol <= 0:
        return {
            'status': 'unavailable',
            'recommendation': 'UNAVAILABLE',
            'data_quality': 'UNAVAILABLE',
            'rules_triggered': [{'rule': 'invalid_target_vol', 'detail': 'target_vol 必须为正有限数'}],
            'reason': 'target_vol 必须为正有限数',
            'advisory': True,
            'enforces_orders': False,
        }
    if not _finite(max_position) or max_position <= 0:
        return {
            'status': 'unavailable',
            'recommendation': 'UNAVAILABLE',
            'data_quality': 'UNAVAILABLE',
            'rules_triggered': [{'rule': 'invalid_max_position', 'detail': 'max_position 必须为正有限数'}],
            'reason': 'max_position 必须为正有限数',
            'advisory': True,
            'enforces_orders': False,
        }

    rv = realized_vol_from_closes(closes or [], window)
    source = 'realized_log_return'
    if rv is None:
        rv = atr_vol_proxy(price if _finite(price) else 0, atr if _finite(atr) else 0)
        source = 'atr_price_proxy'
    if rv is None or rv <= 0:
        return {
            'status': 'unavailable',
            'recommendation': 'UNAVAILABLE',
            'data_quality': 'UNAVAILABLE',
            'rules_triggered': [{'rule': 'missing_vol_inputs',
                                 'detail': '缺少足够的收盘价序列或有效 ATR/价格'}],
            'reason': '缺少足够的收盘价序列或有效 ATR/价格，无法估计波动',
            'advisory': True,
            'enforces_orders': False,
            'target_vol': target_vol,
        }

    raw = target_vol / rv
    size = min(max_position, raw)
    rules: list[dict] = []
    if raw > max_position:
        rules.append({
            'rule': 'capped_by_max_position',
            'threshold': max_position,
            'observed': round(raw, 6),
            'detail': '原始权重超过 max_position，已按上限截断',
        })
    if source == 'atr_price_proxy':
        rules.append({
            'rule': 'atr_proxy_used',
            'detail': '无足够收益序列，改用 ATR/价格波动代理；精度低于已实现波动',
        })
        data_quality = 'PARTIAL'
    else:
        data_quality = 'OK'
    if size < 1.0 and raw < 1.0:
        recommendation = 'REDUCE'
        rules.append({
            'rule': 'vol_above_target',
            'detail': f'已实现/代理波动 {rv:.4f} 高于目标 {target_vol:.4f}，建议降低名义仓位',
        })
    else:
        recommendation = 'SIZE_OK'
    return {
        'status': 'ok',
        'recommendation': recommendation,
        'data_quality': data_quality,
        'rules_triggered': rules,
        'advisory': True,
        'enforces_orders': False,
        'target_vol': target_vol,
        'realized_vol': round(rv, 6),
        'vol_source': source,
        'window': window if source == 'realized_log_return' else None,
        'raw_weight': round(raw, 6),
        'size_fraction': round(size, 6),
        'size_pct': round(size * 100, 4),
        'max_position': max_position,
        'price': price if _finite(price) else None,
        'atr': atr if _finite(atr) else None,
        'note': '波动目标仓位仅为研究建议，不构成下单指令；高波动时权重下降。',
    }
