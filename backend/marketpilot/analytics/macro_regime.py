"""宏观 Regime 标签（advisory）。

由 VIX / VIX3M 期限结构与收益率曲线斜率合成标签。缺任一关键输入则
regime=unknown，不猜测。参考 tradermonty macro-regime-detector。
"""
from __future__ import annotations

import math
from typing import Any


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _item_value(items: list, item_id: str):
    for row in items:
        if isinstance(row, dict) and row.get('id') == item_id:
            value = row.get('value')
            status = row.get('status') or ('ok' if _finite(value) else 'unavailable')
            return value if _finite(value) and status in ('ok', 'stale', 'partial') else None, status, row
    return None, 'unavailable', None


def _curve_slope(points: list) -> float | None:
    """用 2Y 与 10Y（或最短与最长可用期限）近似斜率，单位为百分点。"""
    usable = []
    for row in points or []:
        if not isinstance(row, dict):
            continue
        maturity = row.get('maturity_years') or row.get('years') or row.get('tenor_years')
        rate = row.get('rate') or row.get('yield') or row.get('value')
        if _finite(maturity) and _finite(rate):
            usable.append((float(maturity), float(rate)))
    if len(usable) < 2:
        return None
    usable.sort(key=lambda x: x[0])
    short = next((r for m, r in usable if abs(m - 2) < 0.6), usable[0][1])
    long = next((r for m, r in usable if abs(m - 10) < 0.6), usable[-1][1])
    return long - short


def classify(sentiment_payload: dict | None, curve_payload: dict | None = None) -> dict:
    items = []
    if isinstance(sentiment_payload, dict):
        data = sentiment_payload.get('data') if isinstance(sentiment_payload.get('data'), dict) else sentiment_payload
        raw = data.get('items') if isinstance(data, dict) else None
        if isinstance(raw, list):
            items = raw
    vix, vix_status, vix_row = _item_value(items, 'vix')
    term, term_status, term_row = _item_value(items, 'term')
    # 兼容直接给 VIX3M 比值或绝对水平
    if term is None:
        vix3m, _, _ = _item_value(items, 'vix3m')
        if _finite(vix) and _finite(vix3m) and vix3m != 0:
            term = vix / vix3m
            term_status = 'ok'

    curve_points = []
    if isinstance(curve_payload, dict):
        cdata = curve_payload.get('data') if isinstance(curve_payload.get('data'), dict) else curve_payload
        pts = cdata.get('points') or cdata.get('tenors') or cdata.get('curve') if isinstance(cdata, dict) else None
        if isinstance(pts, list):
            curve_points = pts
    slope = _curve_slope(curve_points)

    inputs = {
        'vix': vix,
        'vix_status': vix_status,
        'term_structure': term,
        'term_status': term_status,
        'curve_slope_pp': slope,
        'curve_points_used': len(curve_points),
    }
    reasons: list[str] = []
    regime = 'unknown'
    confidence = 0.0

    if vix is None and term is None and slope is None:
        return {
            'regime': 'unknown',
            'confidence': 0.0,
            'inputs': inputs,
            'reasons': ['缺少 VIX、期限结构与收益率曲线输入'],
            'advisory': True,
            'status': 'unavailable',
            'note': '宏观 regime 仅为研究标签，不构成仓位或交易指令。',
        }

    # 波动：VIX 高 / 期限 backwardation
    vol_stress = (_finite(vix) and vix >= 25) or (_finite(term) and term >= 1.0)
    vol_calm = (_finite(vix) and vix < 16) and (_finite(term) and term < 0.9)
    curve_inverted = _finite(slope) and slope < -0.05
    curve_steep = _finite(slope) and slope > 0.5

    if vol_stress and curve_inverted:
        regime, confidence = 'risk_off', 0.7
        reasons.append('VIX 偏高或期限 backwardation，且收益率曲线接近/已经倒挂')
    elif vol_stress:
        regime, confidence = 'volatility_stress', 0.6
        reasons.append('波动指标显示压力（高 VIX 或期限结构紧张）')
    elif vol_calm and curve_steep:
        regime, confidence = 'risk_on', 0.55
        reasons.append('波动偏低且曲线陡峭，偏风险偏好样本环境')
    elif vol_calm:
        regime, confidence = 'calm', 0.5
        reasons.append('波动偏低；曲线信息不足或不陡峭')
    elif curve_inverted:
        regime, confidence = 'late_cycle_caution', 0.45
        reasons.append('曲线倒挂但波动未同步告警')
    else:
        regime, confidence = 'mixed', 0.35
        reasons.append('指标未形成一致方向，保持混合')

    if vix is None or term is None:
        confidence = min(confidence, 0.35)
        reasons.append('关键波动输入不完整，置信度下调')
        status = 'partial'
    else:
        status = 'ok'

    return {
        'regime': regime,
        'confidence': confidence,
        'inputs': inputs,
        'reasons': reasons,
        'vix_detail': {'value': vix, 'status': vix_status, 'label': (vix_row or {}).get('label')},
        'term_detail': {'value': term, 'status': term_status, 'label': (term_row or {}).get('label')},
        'advisory': True,
        'status': status,
        'note': '宏观 regime 仅为研究标签，不构成仓位或交易指令。',
    }
