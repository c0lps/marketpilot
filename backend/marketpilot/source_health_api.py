"""统一源健康只读出口。

聚合情报源 health、配置存在性与已知失败消息目录。不回传密钥、URL 或账号。
"""
from __future__ import annotations

from typing import Any

from .adapters.source_health import MESSAGES
from .capabilities import configured
from .source_cooldown import source_retry_remaining


SAFE_CONFIG_KEYS = (
    'QUOTE_PROVIDER',
    'FINNHUB_API_KEY',
    'POLYGON_API_KEY',
    'TRADIER_TOKEN',
    'SEC_USER_AGENT',
)


def _safe_health_row(name: str, health: dict | None, *, at=None) -> dict:
    row = health if isinstance(health, dict) else {}
    status = row.get('status') or 'unknown'
    error = row.get('error')
    remaining = source_retry_remaining(row, at=at) if status == 'unavailable' else 0.0
    return {
        'id': name,
        'status': status,
        'error': error if error in MESSAGES else (error if isinstance(error, str) else None),
        'message': MESSAGES.get(error) if error in MESSAGES else row.get('message'),
        'backoff_seconds': row.get('backoff_seconds') if isinstance(row.get('backoff_seconds'), (int, float)) else None,
        'retry_remaining_seconds': remaining,
        'last_attempt': row.get('last_attempt') if isinstance(row.get('last_attempt'), str) else None,
        'last_success': row.get('last_success') if isinstance(row.get('last_success'), str) else None,
    }


def aggregate(*, news_health: dict[str, Any] | None = None,
              quote_failures: dict[str, Any] | None = None,
              configured_keys: dict[str, bool] | None = None,
              at=None) -> dict:
    sources = []
    if isinstance(news_health, dict):
        for name, health in news_health.items():
            if not isinstance(name, str):
                continue
            sources.append(_safe_health_row(name, health if isinstance(health, dict) else None, at=at))
    if isinstance(quote_failures, dict):
        for name, health in quote_failures.items():
            sources.append(_safe_health_row(f'quote:{name}', health if isinstance(health, dict) else None, at=at))

    config = configured_keys if isinstance(configured_keys, dict) else {
        key: configured(key) for key in SAFE_CONFIG_KEYS
    }
    # 只保留布尔存在性
    config = {k: bool(v) for k, v in config.items()}

    cooling = [s for s in sources if (s.get('retry_remaining_seconds') or 0) > 0]
    unavailable = [s for s in sources if s.get('status') == 'unavailable']
    return {
        'sources': sources,
        'cooling_count': len(cooling),
        'unavailable_count': len(unavailable),
        'configured': config,
        'message_catalog': dict(MESSAGES),
        'read_only': True,
        'external_requests': False,
        'note': '只读聚合：展示来源状态与配置键是否存在；不返回配置值、密钥或请求 URL。配置存在 ≠ 供应商授权 ≠ 交易所实时。',
    }
