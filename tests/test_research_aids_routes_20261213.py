"""研究辅助路由冒烟：直接调用 handler，避开完整 lifespan / 真实上游。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from marketpilot import research_aids
from marketpilot.models import envelope


class _FakeService:
    def __init__(self):
        self.news_intelligence = SimpleNamespace(
            config={'watchlist': ['AAPL', 'MSFT'], 'focus': 'AAPL'},
            health={'rss': {'status': 'ok'}},
        )

    async def quote_rows(self, symbols):
        return [envelope({'ticker': s, 'price': 100.0, 'change_pct': 1.0}, 'fixture', 'n/a')
                for s in symbols]

    async def sentiment(self, symbol):
        return envelope({'items': [], 'sentiment': 0.0}, 'fixture', 'n/a')

    async def market_dashboard(self, min_cap=1e9):
        return envelope({
            'count': 10, 'up': 6, 'down': 3, 'flat': 1, 'missing': 0, 'min_cap': min_cap,
            'sectors': [{'name': 'Tech', 'change_pct': 1.0, 'market_cap': 1e12, 'count': 5}],
            'scope': 'source-covered US-listed security sample; not all-market breadth',
        }, 'fixture', 'n/a')

    async def sentiment_indicators(self):
        return envelope({'items': [
            {'id': 'vix', 'value': 14.0, 'status': 'ok', 'label': 'VIX'},
            {'id': 'term', 'value': 0.85, 'status': 'ok', 'label': 'term'},
        ]}, 'fixture', 'n/a')

    async def treasury_curve(self):
        return envelope({'points': [
            {'maturity_years': 2, 'rate': 4.0},
            {'maturity_years': 10, 'rate': 4.2},
        ]}, 'fixture', 'n/a')

    async def signals(self, symbol):
        return envelope({
            'ticker': symbol, 'action': 'HOLD', 'status': 'insufficient_backtest_evidence',
            'evidence_gaps': [], 'strategies': [], 'validated_backtests': {},
            'reason': 'fixture hold',
        }, 'fixture', 'n/a')

    async def history(self, symbol):
        bars = [{'close': 100 + i * 0.2} for i in range(40)]
        return envelope({'bars': bars, 'indicators': {'latest': {'atr14': 1.5}}}, 'fixture', 'n/a')

    @property
    def vibe(self):
        class V:
            async def runs(self_inner):
                return {'data': []}
        return V()


@pytest.fixture()
def request_obj(monkeypatch):
    fake = _FakeService()
    monkeypatch.setattr('marketpilot.app.service', fake)
    app = SimpleNamespace(state=SimpleNamespace(service=None))
    return SimpleNamespace(app=app)


def test_handlers_return_envelopes(request_obj):
    async def run():
        results = [
            await research_aids.watchlist_pulse(request_obj, symbols='AAPL,MSFT', include_news=False),
            await research_aids.research_quality(request_obj, symbol='AAPL'),
            await research_aids.risk_circuit(request_obj, symbol='AAPL'),
            await research_aids.market_breadth(request_obj, min_cap=1e9),
            await research_aids.macro_regime(request_obj),
            await research_aids.signal_postmortem(request_obj, symbol='AAPL'),
            await research_aids.vol_target(request_obj, symbol='AAPL'),
            await research_aids.source_health(request_obj),
        ]
        return results

    payloads = asyncio.run(run())
    assert len(payloads) == 8
    for body in payloads:
        assert 'data' in body and 'status' in body and 'source' in body


def test_watchlist_pulse_no_llm(request_obj):
    body = asyncio.run(research_aids.watchlist_pulse(request_obj, symbols='AAPL', include_news=False))
    assert body['data']['llm_calls'] is False
    assert body['data']['advisory'] is True


def test_risk_and_breadth_contracts(request_obj):
    async def run():
        risk = await research_aids.risk_circuit(request_obj, symbol='AAPL')
        breadth = await research_aids.market_breadth(request_obj, min_cap=1e9)
        return risk, breadth

    risk, breadth = asyncio.run(run())
    assert risk['data']['enforces_orders'] is False
    assert 'not all-market' in breadth['data']['scope']


def test_routes_registered_on_app():
    from marketpilot.app import app
    found = set()
    for route in app.router.routes:
        if type(route).__name__ != '_IncludedRouter':
            continue
        for item in route.original_router.routes:
            path = getattr(item, 'path', None)
            if path:
                found.add(path)
    for path in (
        '/api/watchlist-pulse',
        '/api/research-quality',
        '/api/risk-circuit',
        '/api/market-breadth',
        '/api/macro-regime',
        '/api/signals/{symbol}/postmortem',
        '/api/vol-target/{symbol}',
        '/api/source-health',
    ):
        assert path in found, path
