"""信号 Postmortem：stale/证据缺口强制整理为 HOLD 原因。"""
from __future__ import annotations

from marketpilot.analytics import signal_postmortem


def test_signal_postmortem_holds_on_stale_and_gaps():
    payload = {
        'status': 'stale',
        'data': {
            'ticker': 'AAPL',
            'action': 'HOLD',
            'status': 'stale_price_evidence',
            'evidence_gaps': ['options'],
            'strategies': [
                {'strategy': 'trend', 'action': 'BUY', 'validation': 'unvalidated', 'rationale': 'MA cross'},
            ],
            'reason': 'stale',
        },
    }
    out = signal_postmortem.from_signals(payload)
    assert out['action'] == 'HOLD'
    assert any('过期' in r for r in out['hold_reasons'])
    assert 'options' in out['evidence_gaps']
    assert out['strategies'][0]['strategy'] == 'trend'
    assert out['advisory'] is True


def test_signal_postmortem_missing_payload():
    out = signal_postmortem.from_signals(None)
    assert out['status'] == 'unavailable'
    assert out['action'] == 'HOLD'
    assert out['evidence_gaps'] == []
