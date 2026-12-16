"""十大研究辅助优化的只读路由集合。

全部 GET：可聚合本机已有服务数据，但新逻辑本身不调用 LLM、不下单。
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query, Request

from .analytics.data_quality import check_payload
from .analytics.macro_regime import classify as classify_regime
from .analytics.market_breadth import from_dashboard
from .analytics.risk_circuit import evaluate as evaluate_risk
from .analytics.signal_postmortem import from_signals
from .analytics.vol_target_size import compute as compute_vol_target
from .analytics.watchlist_pulse import build_pulse
from .models import envelope, now, ticker
from .source_health_api import aggregate as aggregate_health, SAFE_CONFIG_KEYS
from .capabilities import configured

router = APIRouter(prefix='/api')


def _service(request: Request):
    service = getattr(request.app.state, 'service', None)
    if service is not None:
        return service
    # app.py 使用模块级 service；测试与 lifespan 下兼容两种挂载方式
    from . import app as app_module
    return app_module.service


@router.get('/watchlist-pulse')
async def watchlist_pulse(request: Request,
                          symbols: str = Query(default='', max_length=220),
                          include_news: bool = Query(default=True)):
    service = _service(request)
    ni = getattr(service, 'news_intelligence', None)
    config = getattr(ni, 'config', {}) if ni else {}
    watch = list(config.get('watchlist') or [])
    requested = [ticker(s) for s in symbols.split(',') if s.strip()]
    if requested:
        watch = requested
    watch = list(dict.fromkeys(watch))[:20]
    focus = config.get('focus')
    if focus:
        try:
            focus = ticker(focus)
        except ValueError:
            focus = None
    quotes = {}
    if watch:
        rows = await service.quote_rows(watch)
        for row in rows:
            sym = (row.get('data') or {}).get('ticker') if isinstance(row, dict) else None
            if sym:
                quotes[sym] = row
    news = {}
    if include_news and watch:
        async def one(symbol):
            try:
                return symbol, await asyncio.wait_for(service.sentiment(symbol), 4)
            except Exception:
                return symbol, envelope({}, 'news', 'unknown', 'unavailable')
        pairs = await asyncio.gather(*(one(s) for s in watch))
        news = dict(pairs)
    data = build_pulse(watch, quotes, news, as_of=now(), focus=focus)
    status = data.pop('status_hint', 'ok')
    return envelope(data, 'MarketPilot watchlist pulse (no LLM)', 'per item', status=status)


@router.get('/research-quality')
async def research_quality(request: Request, symbol: str | None = Query(default=None, max_length=12)):
    """对近期信号或给定标的信号载荷做 advisory 质量检查。"""
    service = _service(request)
    payload = None
    if symbol:
        payload = await service.signals(ticker(symbol))
    else:
        payload = {'status': 'ok', 'timestamp': now(), 'retrieved_at': now(),
                   'data': {'note': '未指定 symbol；仅校验空壳字段'}, 'text': ''}
    report = check_payload(payload if isinstance(payload, dict) else {}, as_of=now())
    return envelope({'symbol': ticker(symbol) if symbol else None, 'report': report,
                     'subject_status': payload.get('status') if isinstance(payload, dict) else None},
                    'MarketPilot research quality', 'n/a', status='ok')


@router.get('/risk-circuit')
async def risk_circuit(request: Request, symbol: str | None = Query(default=None, max_length=12)):
    service = _service(request)
    runs = {}
    if symbol:
        signals = await service.signals(ticker(symbol))
        data = signals.get('data') if isinstance(signals, dict) else None
        if isinstance(data, dict) and isinstance(data.get('validated_backtests'), dict):
            runs = data['validated_backtests']
    else:
        # 无 symbol：扫描本地 vibe runs 指标（只读列表，失败则空）
        try:
            listed = await service.vibe.runs()
            items = listed.get('data') if isinstance(listed, dict) else listed
            if isinstance(items, list):
                for row in items[:30]:
                    if isinstance(row, dict) and row.get('run_id'):
                        runs[row['run_id']] = row
        except Exception:
            runs = {}
    decision = evaluate_risk(runs, as_of=now())
    status = 'ok' if decision['data_quality'] in ('OK', 'EMPTY_STATE') else 'partial'
    return envelope(decision, 'MarketPilot risk circuit (advisory)', 'n/a', status=status)


@router.get('/market-breadth')
async def market_breadth(request: Request, min_cap: float = Query(default=1e9, ge=0)):
    service = _service(request)
    snapshot = await service.market_dashboard(min_cap)
    data = from_dashboard(snapshot)
    status = data.get('status') or 'unavailable'
    return envelope(data, snapshot.get('source', 'MarketPilot market breadth') if isinstance(snapshot, dict) else 'MarketPilot market breadth',
                    snapshot.get('delay', 'unknown') if isinstance(snapshot, dict) else 'unknown',
                    status=status,
                    timestamp=snapshot.get('timestamp') if isinstance(snapshot, dict) else None)


@router.get('/macro-regime')
async def macro_regime(request: Request):
    service = _service(request)
    sentiment = await service.sentiment_indicators()
    curve = None
    try:
        curve = await asyncio.wait_for(service.treasury_curve(), 4)
    except Exception:
        curve = None
    data = classify_regime(sentiment, curve)
    return envelope(data, 'MarketPilot macro regime (advisory)', 'per indicator',
                    status=data.get('status') or 'unavailable')


@router.get('/signals/{symbol}/postmortem')
async def signal_postmortem(request: Request, symbol: str):
    service = _service(request)
    payload = await service.signals(ticker(symbol))
    data = from_signals(payload)
    return envelope(data, 'MarketPilot signal postmortem',
                    payload.get('delay', 'unknown') if isinstance(payload, dict) else 'unknown',
                    status='ok' if data.get('action') else 'unavailable',
                    timestamp=payload.get('timestamp') if isinstance(payload, dict) else None)


@router.get('/vol-target/{symbol}')
async def vol_target(request: Request, symbol: str,
                     target_vol: float = Query(default=0.15, gt=0, le=2, allow_inf_nan=False),
                     max_position: float = Query(default=1.0, gt=0, le=2, allow_inf_nan=False)):
    service = _service(request)
    history = await service.history(ticker(symbol))
    bars = ((history or {}).get('data') or {}).get('bars') or []
    closes = [b['close'] for b in bars if isinstance(b, dict) and isinstance(b.get('close'), (int, float))]
    ind = ((history or {}).get('data') or {}).get('indicators') or {}
    latest = ind.get('latest') if isinstance(ind, dict) else {}
    atr = latest.get('atr14') if isinstance(latest, dict) else None
    price = closes[-1] if closes else None
    data = compute_vol_target(price=price, closes=closes, atr=atr,
                              target_vol=target_vol, max_position=max_position)
    data['ticker'] = ticker(symbol)
    data['price_timestamp'] = (history or {}).get('timestamp')
    return envelope(data, 'MarketPilot vol-target sizing (advisory)',
                    (history or {}).get('delay', 'unknown'),
                    status=data.get('status') or 'unavailable',
                    timestamp=(history or {}).get('timestamp'))


@router.get('/source-health')
async def source_health(request: Request):
    service = _service(request)
    ni = getattr(service, 'news_intelligence', None)
    news_health = getattr(ni, 'health', {}) if ni else {}
    quote_failures = getattr(service, 'provider_health', None) or getattr(service, 'failure_health', None) or {}
    if not isinstance(quote_failures, dict):
        quote_failures = {}
    config = {key: configured(key) for key in SAFE_CONFIG_KEYS}
    data = aggregate_health(news_health=news_health, quote_failures=quote_failures, configured_keys=config)
    return envelope(data, 'MarketPilot source health', 'n/a', status='ok')
