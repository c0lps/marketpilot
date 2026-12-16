"""自选股每日结构化简报（无 LLM）。

聚合已有报价 / 新闻情绪摘要为只读 pulse。缺值保持缺失，不补 0，不调用模型。
参考星标 SilentFleetKK/ai-market-pulse 的「观察列表→日简报」形态，但只用本机已有数据。
"""
from __future__ import annotations

import math
from typing import Any


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _quote_row(symbol: str, quote: dict | None) -> dict:
    data = (quote or {}).get('data') if isinstance(quote, dict) else None
    data = data if isinstance(data, dict) else {}
    price = data.get('price')
    change = data.get('change_pct')
    status = (quote or {}).get('status') if isinstance(quote, dict) else 'unavailable'
    return {
        'ticker': symbol,
        'price': price if _finite(price) else None,
        'change_pct': change if _finite(change) else None,
        'status': status or 'unavailable',
        'source': (quote or {}).get('source') if isinstance(quote, dict) else None,
        'timestamp': (quote or {}).get('timestamp') if isinstance(quote, dict) else None,
        'delay': (quote or {}).get('delay') if isinstance(quote, dict) else None,
    }


def _news_row(symbol: str, news: dict | None) -> dict:
    payload = (news or {}).get('data') if isinstance(news, dict) else None
    payload = payload if isinstance(payload, dict) else {}
    items = payload.get('items') or payload.get('articles') or []
    if not isinstance(items, list):
        items = []
    titles = []
    for row in items[:3]:
        if isinstance(row, dict) and row.get('title'):
            titles.append({
                'title': str(row['title'])[:200],
                'published_at': row.get('published_at') or row.get('time'),
                'url': row.get('url'),
            })
    score = payload.get('sentiment') or payload.get('score')
    if isinstance(score, dict):
        score = score.get('finbert') or score.get('value')
    return {
        'ticker': symbol,
        'headline_count': len(items) if isinstance(items, list) else 0,
        'headlines': titles,
        'sentiment': score if _finite(score) else None,
        'status': (news or {}).get('status') if isinstance(news, dict) else 'unavailable',
    }


def build_pulse(watchlist: list[str], quotes: dict[str, Any], news: dict[str, Any],
                *, as_of: str, focus: str | None = None) -> dict:
    """构建无 LLM 的自选日简报。

    ``quotes`` / ``news`` 为 ticker → envelope 映射；缺失键记为 unavailable。
    """
    symbols = [s for s in dict.fromkeys(watchlist) if isinstance(s, str) and s]
    rows = []
    up = down = flat = missing = 0
    for symbol in symbols:
        q = _quote_row(symbol, quotes.get(symbol))
        n = _news_row(symbol, news.get(symbol))
        change = q['change_pct']
        if change is None:
            missing += 1
            tone = 'unknown'
        elif change > 0:
            up += 1
            tone = 'up'
        elif change < 0:
            down += 1
            tone = 'down'
        else:
            flat += 1
            tone = 'flat'
        rows.append({**q, 'news': n, 'tone': tone})
    movers = [r for r in rows if r['change_pct'] is not None]
    gainers = sorted(movers, key=lambda r: r['change_pct'], reverse=True)[:5]
    losers = sorted(movers, key=lambda r: r['change_pct'])[:5]
    focus_row = next((r for r in rows if r['ticker'] == focus), rows[0] if rows else None)
    status = 'ok' if symbols and missing < len(symbols) else 'unavailable' if not symbols else 'partial'
    return {
        'as_of': as_of,
        'watchlist': symbols,
        'focus': focus_row['ticker'] if focus_row else None,
        'summary': {
            'count': len(symbols),
            'up': up,
            'down': down,
            'flat': flat,
            'missing_quotes': missing,
            'note': '仅覆盖当前自选；涨跌家数来自已取到的报价，不代表全市场。无 LLM、无自动下单。',
        },
        'focus_row': focus_row,
        'gainers': gainers,
        'losers': losers,
        'rows': rows,
        'llm_calls': False,
        'advisory': True,
        'status_hint': status,
    }
