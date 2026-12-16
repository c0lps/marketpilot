"""自选股每日 Pulse：无 LLM、缺报价保持缺失。"""
from __future__ import annotations

from marketpilot.analytics import watchlist_pulse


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
