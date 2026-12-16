"""样本市场宽度：必须标注 source-covered sample，不是全市场。"""
from __future__ import annotations

import pytest

from marketpilot.analytics import market_breadth


def test_market_breadth_sample_scope():
    snap = {
        'timestamp': '2026-12-12T20:00:00+00:00',
        'data': {
            'count': 100, 'up': 60, 'down': 30, 'flat': 5, 'missing': 5, 'min_cap': 1e9,
            'scope': 'source-covered US-listed security sample; not all-market breadth',
            'sectors': [
                {'name': 'Tech', 'change_pct': 1.2, 'market_cap': 1e12, 'count': 20},
                {'name': 'Energy', 'change_pct': -0.8, 'market_cap': 2e11, 'count': 10},
            ],
        },
    }
    out = market_breadth.from_dashboard(snap)
    assert out['status'] == 'partial'
    assert 'not all-market' in out['scope']
    assert out['tone'] == 'risk_on_sample'
    assert out['breadth_ratio'] == pytest.approx(60 / 95, rel=1e-3)
    assert out['sector_leaders'][0]['name'] == 'Tech'


def test_market_breadth_missing_snapshot():
    out = market_breadth.from_dashboard(None)
    assert out['status'] == 'unavailable'
    assert 'not all-market' in out['scope']
