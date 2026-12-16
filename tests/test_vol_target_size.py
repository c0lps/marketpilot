"""Vol-target 仓位建议：有序列可算；缺数 unavailable；不下单。"""
from __future__ import annotations

from marketpilot.analytics import vol_target_size


def test_vol_target_from_closes_and_missing():
    closes = [100 + i * 0.1 for i in range(40)]
    ok = vol_target_size.compute(price=closes[-1], closes=closes, target_vol=0.15, max_position=1.0)
    assert ok['status'] == 'ok'
    assert ok['size_pct'] > 0
    assert ok['enforces_orders'] is False
    assert ok['vol_source'] == 'realized_log_return'
    assert ok['recommendation'] in ('SIZE_OK', 'REDUCE')
    assert ok['data_quality'] == 'OK'
    assert isinstance(ok['rules_triggered'], list)

    missing = vol_target_size.compute(price=None, closes=[1, 2], atr=None)
    assert missing['status'] == 'unavailable'
    assert missing['recommendation'] == 'UNAVAILABLE'
    assert missing['data_quality'] == 'UNAVAILABLE'


def test_vol_target_atr_proxy():
    out = vol_target_size.compute(price=100.0, closes=[], atr=2.0, target_vol=0.2)
    assert out['status'] == 'ok'
    assert out['vol_source'] == 'atr_price_proxy'
    assert out['data_quality'] == 'PARTIAL'
    assert any(r['rule'] == 'atr_proxy_used' for r in out['rules_triggered'])
