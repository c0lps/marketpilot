"""宏观 Regime：有输入出标签；缺输入 unknown/unavailable。"""
from __future__ import annotations

from marketpilot.analytics import macro_regime


def test_macro_regime_risk_off_from_vix_and_curve():
    sentiment = {
        'data': {'items': [
            {'id': 'vix', 'value': 28.0, 'status': 'ok', 'label': 'VIX'},
            {'id': 'term', 'value': 1.05, 'status': 'ok', 'label': 'VIX/VIX3M'},
        ]}
    }
    curve = {'data': {'points': [{'maturity_years': 2, 'rate': 4.5}, {'maturity_years': 10, 'rate': 4.0}]}}
    out = macro_regime.classify(sentiment, curve)
    assert out['regime'] == 'risk_off'
    assert out['advisory'] is True


def test_macro_regime_unknown_when_inputs_missing():
    empty = macro_regime.classify({}, None)
    assert empty['regime'] == 'unknown'
    assert empty['status'] == 'unavailable'
