"""2026-12-13 十大研究辅助优化：纯函数与声明式契约专项测试。

不联网、不调用 LLM、不下单。覆盖正常与缺数/stale 路径。
"""
from __future__ import annotations

import inspect

import pytest

from marketpilot.analytics import (
    data_quality,
    macro_regime,
    market_breadth,
    risk_circuit,
    signal_postmortem,
    vol_target_size,
    watchlist_pulse,
)
from marketpilot import research_preflight, source_health_api, mcp_server


def test_watchlist_pulse_aggregates_without_llm():
    quotes = {
        'AAPL': {'status': 'ok', 'source': 'tv', 'timestamp': '2026-12-12T20:00:00+00:00',
                 'data': {'ticker': 'AAPL', 'price': 200.0, 'change_pct': 1.5}},
        'MSFT': {'status': 'stale', 'source': 'yahoo', 'timestamp': '2026-12-12T19:00:00+00:00',
                 'data': {'ticker': 'MSFT', 'price': 400.0, 'change_pct': -0.5}},
    }
    news = {
        'AAPL': {'status': 'ok', 'data': {'items': [{'title': 'AAPL ships', 'published_at': '2026-12-12'}],
                                         'sentiment': 0.2}},
    }
    pulse = watchlist_pulse.build_pulse(['AAPL', 'MSFT', 'NVDA'], quotes, news,
                                        as_of='2026-12-13T00:00:00+00:00', focus='AAPL')
    assert pulse['llm_calls'] is False
    assert pulse['summary']['up'] == 1
    assert pulse['summary']['down'] == 1
    assert pulse['summary']['missing_quotes'] == 1
    assert pulse['focus'] == 'AAPL'
    assert pulse['rows'][2]['ticker'] == 'NVDA'
    assert pulse['rows'][2]['price'] is None


def test_watchlist_pulse_empty_is_unavailable_hint():
    pulse = watchlist_pulse.build_pulse([], {}, {}, as_of='2026-12-13T00:00:00+00:00')
    assert pulse['status_hint'] == 'unavailable'
    assert pulse['summary']['count'] == 0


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


def test_risk_circuit_empty_allows_research():
    decision = risk_circuit.evaluate({}, as_of='2026-12-13')
    assert decision['recommendation'] == 'TRADING_ALLOWED'
    assert decision['data_quality'] == 'EMPTY_STATE'
    assert decision['enforces_orders'] is False


def test_risk_circuit_halts_on_deep_drawdown():
    runs = {
        'trend': {'validated': True, 'run_id': 'r1', 'metrics': {'sharpe': 1.2, 'max_drawdown': -0.4}},
        'momentum': {'validated': True, 'run_id': 'r2', 'metrics': {'sharpe': 0.8, 'max_drawdown': -0.1}},
    }
    decision = risk_circuit.evaluate(runs)
    assert decision['recommendation'] == 'HALTED'
    assert decision['metrics']['worst_drawdown'] == pytest.approx(0.4)
    assert any(r['rule'] == 'max_strategy_drawdown' for r in decision['rules_triggered'])


def test_risk_circuit_partial_incomplete_metrics():
    decision = risk_circuit.evaluate({
        'trend': {'validated': True, 'metrics': {'sharpe': None, 'max_drawdown': None}},
    })
    assert decision['recommendation'] == 'HALTED'
    assert decision['data_quality'] == 'PARTIAL'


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


def test_macro_regime_risk_off_and_unknown():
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

    empty = macro_regime.classify({}, None)
    assert empty['regime'] == 'unknown'
    assert empty['status'] == 'unavailable'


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


def test_vol_target_from_closes_and_missing():
    closes = [100 + i * 0.1 for i in range(40)]
    ok = vol_target_size.compute(price=closes[-1], closes=closes, target_vol=0.15, max_position=1.0)
    assert ok['status'] == 'ok'
    assert ok['size_pct'] > 0
    assert ok['enforces_orders'] is False
    assert ok['vol_source'] == 'realized_log_return'

    missing = vol_target_size.compute(price=None, closes=[1, 2], atr=None)
    assert missing['status'] == 'unavailable'


def test_vol_target_atr_proxy():
    out = vol_target_size.compute(price=100.0, closes=[], atr=2.0, target_vol=0.2)
    assert out['status'] == 'ok'
    assert out['vol_source'] == 'atr_price_proxy'


def test_source_health_never_returns_secrets():
    health = {
        'rss': {
            'status': 'unavailable',
            'error': 'rate_limited',
            'backoff_seconds': 60,
            'last_attempt': '2026-12-13T00:00:00+00:00',
            'secret': 'sk-should-not-leak',
            'url': 'https://example.com/secret',
        }
    }
    out = source_health_api.aggregate(
        news_health=health,
        configured_keys={'FINNHUB_API_KEY': True, 'POLYGON_API_KEY': False},
        at=1_765_584_030.0,  # fixed epoch near last_attempt
    )
    blob = str(out)
    assert 'sk-should-not-leak' not in blob
    assert 'https://example.com' not in blob
    assert out['configured']['FINNHUB_API_KEY'] is True
    assert out['sources'][0]['error'] == 'rate_limited'
    assert out['read_only'] is True


def test_preflight_quality_summary_machine_readable():
    payload = research_preflight.preflight('XLK', 'financial')
    summary = payload['quality_summary']
    assert summary['readiness'] in ('ready', 'partial_coverage', 'blocked_pending_evidence', 'needs_identity')
    assert 'evidence_counts' in summary
    assert summary['evidence_counts']['gap'] == len(payload['gaps'])
    assert '报文量纲' in summary['note'] or 'research-quality' in summary['note']


def test_preflight_unknown_needs_identity():
    payload = research_preflight.preflight('ZZZZ', 'general')
    assert payload['quality_summary']['readiness'] == 'needs_identity'


def test_mcp_exposes_new_research_tools():
    source = inspect.getsource(mcp_server)
    for name in (
        'get_data_capabilities',
        'get_research_preflight',
        'get_watchlist_pulse',
        'get_market_breadth',
        'get_macro_regime',
        'get_risk_circuit',
        'get_signal_postmortem',
        'get_vol_target_size',
        'get_source_health',
    ):
        assert name in source
