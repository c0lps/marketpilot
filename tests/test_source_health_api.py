"""统一源健康：聚合 cooldown/health，不回传密钥或 URL。"""
from __future__ import annotations

from marketpilot import source_health_api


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
        at=1_765_584_030.0,
    )
    blob = str(out)
    assert 'sk-should-not-leak' not in blob
    assert 'https://example.com' not in blob
    assert out['configured']['FINNHUB_API_KEY'] is True
    assert out['sources'][0]['error'] == 'rate_limited'
    assert out['read_only'] is True


def test_source_health_empty_is_safe():
    out = source_health_api.aggregate(news_health=None, quote_failures=None, configured_keys={})
    assert out['sources'] == []
    assert out['unavailable_count'] == 0
    assert out['external_requests'] is False
