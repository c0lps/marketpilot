"""样本市场宽度摘要。

基于 market_dashboard 快照的涨跌家数与板块强弱，明确 scope=样本非全市场。
参考 tradermonty market-breadth-analyzer 的摘要形态。
"""
from __future__ import annotations

import math
from typing import Any


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def from_dashboard(snapshot: dict[str, Any] | None) -> dict:
    data = snapshot.get('data') if isinstance(snapshot, dict) and isinstance(snapshot.get('data'), dict) else snapshot
    if not isinstance(data, dict):
        return {
            'status': 'unavailable',
            'scope': 'source-covered US-listed security sample; not all-market breadth',
            'reason': '缺少市场快照',
            'advisory': True,
        }
    count = data.get('count') or 0
    up = data.get('up') or 0
    down = data.get('down') or 0
    flat = data.get('flat') or 0
    missing = data.get('missing') or 0
    quoted = up + down + flat
    advance_decline = (up - down) if quoted else None
    breadth_ratio = (up / quoted) if quoted else None
    sectors = data.get('sectors') if isinstance(data.get('sectors'), list) else []
    sector_rows = []
    for row in sectors:
        if not isinstance(row, dict):
            continue
        change = row.get('change_pct') or row.get('avg_change_pct')
        sector_rows.append({
            'name': row.get('name') or row.get('sector_name'),
            'market_cap': row.get('market_cap') if _finite(row.get('market_cap')) else None,
            'change_pct': change if _finite(change) else None,
            'count': row.get('count'),
        })
    leaders = sorted([s for s in sector_rows if s['change_pct'] is not None],
                     key=lambda s: s['change_pct'], reverse=True)[:5]
    laggards = sorted([s for s in sector_rows if s['change_pct'] is not None],
                      key=lambda s: s['change_pct'])[:5]
    tone = 'mixed'
    if breadth_ratio is not None:
        if breadth_ratio >= 0.6:
            tone = 'risk_on_sample'
        elif breadth_ratio <= 0.4:
            tone = 'risk_off_sample'
    status = 'ok' if quoted else 'unavailable'
    if missing and quoted:
        status = 'partial'
    return {
        'status': status,
        'scope': data.get('scope') or 'source-covered US-listed security sample; not all-market breadth',
        'min_cap': data.get('min_cap'),
        'counts': {'total': count, 'up': up, 'down': down, 'flat': flat, 'missing': missing, 'quoted': quoted},
        'advance_decline': advance_decline,
        'breadth_ratio': round(breadth_ratio, 4) if breadth_ratio is not None else None,
        'tone': tone,
        'sector_leaders': leaders,
        'sector_laggards': laggards,
        'source_as_of': data.get('source_as_of') or (snapshot or {}).get('timestamp') if isinstance(snapshot, dict) else None,
        'retrieved_at': data.get('retrieved_at') or (snapshot or {}).get('retrieved_at') if isinstance(snapshot, dict) else None,
        'advisory': True,
        'note': '宽度仅覆盖来源样本且受 min_cap 过滤；不是全市场涨跌家数，也不是交易信号。',
    }
