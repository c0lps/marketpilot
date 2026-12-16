"""研究数据质量 advisory：stale/量纲/时点错位与干净载荷。"""
from __future__ import annotations

from marketpilot.analytics import data_quality


def test_data_quality_flags_stale_actionable_and_mixed_scale():
    payload = {
        'status': 'stale',
        'timestamp': '2026-12-12T18:00:00+00:00',
        'retrieved_at': '2026-12-12T17:00:00+00:00',
        'data': {'action': 'BUY', 'size_pct': 5, 'note': 'Compare SPY with ES=F carefully'},
    }
    report = data_quality.check_payload(payload)
    codes = {f['code'] for f in report['findings']}
    assert 'stale_actionable_fields' in codes
    assert 'retrieved_before_source' in codes
    assert 'mixed_price_scale' in codes
    assert report['advisory'] is True


def test_data_quality_clean_payload():
    report = data_quality.check_payload({
        'status': 'ok',
        'timestamp': '2026-12-12T18:00:00+00:00',
        'retrieved_at': '2026-12-12T18:01:00+00:00',
        'data': {'action': 'HOLD', 'size_pct': 0, 'text': 'VIX closed at 15'},
    })
    assert report['finding_count'] == 0
    assert report['ok'] is True


def test_data_quality_invalid_payload():
    report = data_quality.check_payload('not-an-object')  # type: ignore[arg-type]
    assert report['ok'] is False
    assert report['findings'][0]['code'] == 'invalid_payload'
