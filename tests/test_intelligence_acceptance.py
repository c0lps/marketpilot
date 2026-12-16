"""Independent acceptance: temporary databases and mock HTTP only."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from types import SimpleNamespace

import pytest

from marketpilot.llm_budget import LLMBudget, LLMBudgetError

MODEL = 'deepseek-v4-pro'
BASE = 'https://api.deepseek.com/v1'
PAYLOAD = {'model': MODEL, 'messages': [{'role': 'user', 'content': 'fixture'}], 'max_tokens': 100}
USAGE = {'prompt_tokens': 100, 'completion_tokens': 20, 'total_tokens': 120,
         'prompt_cache_hit_tokens': 40, 'prompt_cache_miss_tokens': 60}

def reserve(b, payload=PAYLOAD):
    return b.reserve(MODEL, 'acceptance', payload, base=BASE)

def test_unset_and_paused(tmp_path):
    b = LLMBudget(tmp_path)
    with pytest.raises(LLMBudgetError): reserve(b)
    b.set_daily_limit(0)
    with pytest.raises(LLMBudgetError): reserve(b)
    assert not b.status()['recent']

@pytest.mark.parametrize('value', [True, False, None, -1, float('nan'), float('inf'), 1001])
def test_invalid_amount(tmp_path, value):
    with pytest.raises(ValueError): LLMBudget(tmp_path).set_daily_limit(value)

@pytest.mark.parametrize('base', ['http://api.deepseek.com', 'https://api.deepseek.com.evil/v1',
    'https://user:pass@api.deepseek.com/v1', 'https://api.deepseek.com/v1?x=1', 'https://api.deepseek.com/other'])
def test_unapproved_endpoint(tmp_path, base):
    b = LLMBudget(tmp_path); b.set_daily_limit(1)
    with pytest.raises(LLMBudgetError): b.reserve(MODEL, 'acceptance', PAYLOAD, base=base)

@pytest.mark.parametrize('value', [True, 0, -1, 8193, '100'])
def test_output_limit(tmp_path, value):
    b = LLMBudget(tmp_path); b.set_daily_limit(1)
    with pytest.raises(LLMBudgetError): reserve(b, {**PAYLOAD, 'max_tokens': value})

def test_only_one_thread_can_take_last_allowance(tmp_path):
    b = LLMBudget(tmp_path); amount = b.estimate(MODEL, PAYLOAD, base=BASE)
    b.set_daily_limit(amount)
    def call(_):
        try: return reserve(LLMBudget(tmp_path))
        except LLMBudgetError: return None
    with ThreadPoolExecutor(max_workers=8) as pool: ids = list(pool.map(call, range(8)))
    assert sum(x is not None for x in ids) == 1
    assert Decimal(b.status()['remaining']) == 0

def test_restart_and_next_day_keep_open_reservation(tmp_path, monkeypatch):
    from marketpilot import llm_budget as m
    monkeypatch.setattr(m, 'today_key', lambda: '2026-10-09')
    b = LLMBudget(tmp_path); amount = b.estimate(MODEL, PAYLOAD, base=BASE)
    b.set_daily_limit(amount); reserve(b)
    monkeypatch.setattr(m, 'today_key', lambda: '2026-10-10')
    again = LLMBudget(tmp_path)
    with pytest.raises(LLMBudgetError): reserve(again)
    assert Decimal(again.status()['reserved_open']) == amount

def test_valid_cache_split_price(tmp_path):
    b = LLMBudget(tmp_path); b.set_daily_limit(1)
    b.settle(reserve(b), USAGE)
    expected = (Decimal(40)*Decimal('.30') + Decimal(60)*9 + Decimal(20)*27)/1000000
    assert Decimal(b.status()['charged_today']) == expected

@pytest.mark.parametrize('usage', [None, {}, {'prompt_tokens': 100},
    {**USAGE, 'completion_tokens': None}, {**USAGE, 'total_tokens': 1},
    {**USAGE, 'prompt_cache_miss_tokens': None}, {**USAGE, 'completion_tokens': True}])
def test_missing_or_inconsistent_usage_stays_conservative(tmp_path, usage):
    b = LLMBudget(tmp_path); b.set_daily_limit(1); rid = reserve(b)
    b.settle(rid, usage)
    first = b.status()
    assert first['needs_review'] and first['recent'][0]['status'] == 'uncertain'
    assert Decimal(first['charged_today']) > 0
    b.settle(rid, {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0,
        'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 0})
    assert b.status()['charged_today'] == first['charged_today']

@pytest.mark.parametrize('value,expected', [('2026-10-09 00:55:44.592','2026-10-09T04:55:44.592000+00:00'),
    ('2026-01-15 10:00:00.123456','2026-01-15T15:00:00.123456+00:00')])
def test_fractional_source_time(value, expected):
    from datetime import timezone
    from marketpilot.adapters.futu_snapshot import parse_update_time
    assert parse_update_time(value).astimezone(timezone.utc).isoformat() == expected

@pytest.mark.asyncio
async def test_unset_budget_never_opens_llm_http(tmp_path, monkeypatch):
    from marketpilot.adapters import llm as m
    from marketpilot.storage import Store
    monkeypatch.setattr(m, 'llm_config', lambda: {'key':'test-fixture', 'model':MODEL, 'base':BASE})
    def forbidden(*a, **k): raise AssertionError('provider HTTP was opened')
    monkeypatch.setattr(m, 'external_client', forbidden)
    with pytest.raises(LLMBudgetError):
        await m.LLM(Store(tmp_path), budget=LLMBudget(tmp_path)).complete(PAYLOAD['messages'])

@pytest.mark.asyncio
@pytest.mark.parametrize('stream,with_usage', [(False, True), (True, True), (True, False)])
async def test_bridge_output_usage_and_missing_stream(tmp_path, monkeypatch, stream, with_usage):
    from marketpilot.adapters import vibe_llm_bridge as m
    from marketpilot.storage import Store
    calls = []
    class Response:
        status_code = 200
        def json(self): return {'choices': [], 'usage': USAGE}
        async def aiter_lines(self):
            yield 'data: '+json.dumps({'choices':[{'index':0,'delta':{'content':'fixture'}}]})
            if with_usage: yield 'data: '+json.dumps({'choices': [], 'usage':USAGE})
            yield 'data: [DONE]'
        async def aclose(self): pass
    class Client:
        async def post(self, url, **kwargs): calls.append(kwargs['json']); return Response()
        def build_request(self, method, url, **kwargs): calls.append(kwargs['json']); return object()
        async def send(self, *a, **k): return Response()
        async def aclose(self): pass
    monkeypatch.setattr(m, 'external_client', lambda **k: Client())
    monkeypatch.setattr(m, 'llm_config', lambda: {'key':'test-fixture', 'model':MODEL, 'base':BASE})
    store = Store(tmp_path); b = LLMBudget(tmp_path); b.set_daily_limit(1)
    bridge = m.VibeLLMBridge(budget=b, store=store); token = bridge.acquire()
    response = await bridge.completions('Bearer '+token, {'model':MODEL, 'messages':PAYLOAD['messages'], 'stream':stream})
    if stream:
        async for _ in response.body_iterator: pass
    assert calls[0]['max_tokens'] == 8192
    assert b.status()['recent'][0]['status'] == ('settled' if with_usage else 'uncertain')
    assert store.llm_usage()[0]['purpose'] == 'vibe_bridge'
    await bridge.close()

@pytest.mark.asyncio
async def test_get_sentiment_reuses_events_without_paid_summary(tmp_path):
    from marketpilot.service import Service
    from marketpilot.storage import Store
    from marketpilot.models import now
    async def events(symbol):
        return [{'event_id':'fixture-id','id':'fixture-id','title':'Apple fixture announcement',
            'url':'https://example.com/fixture','source':'fixture','published_at':now(),
            'matched_scope':'company','source_status':'ok'}]
    async def forbidden(*a, **k): raise AssertionError('duplicate fetch or paid GET summary')
    async def score(items): return {'score':None,'items':items,'status':'unavailable'}
    async def cached(items): return {'status':'pending_explicit_analysis'}
    s = object.__new__(Service); s.store = Store(tmp_path)
    s.news_intelligence = SimpleNamespace(events=events)
    s.news = SimpleNamespace(fetch=forbidden); s.llm = SimpleNamespace(summarize=forbidden,cached_summary=cached)
    s.finbert = SimpleNamespace(score=score)
    result = await s._news_full('AAPL')
    assert result['data']['items'][0]['event_id'] == 'fixture-id'

@pytest.mark.asyncio
async def test_empty_news_stays_pending_without_paid_fetch(tmp_path):
    from marketpilot.service import Service
    from marketpilot.storage import Store
    async def events(symbol): return []
    async def score(items): return {'score':None,'items':items,'status':'unavailable'}
    async def cached(items): return {'status':'pending_explicit_analysis'}
    s=object.__new__(Service);s.store=Store(tmp_path)
    s.news_intelligence=SimpleNamespace(events=events);s.finbert=SimpleNamespace(score=score)
    s.llm=SimpleNamespace(cached_summary=cached)
    result=await s._news_full('AAPL')
    assert result['data']['items']==[] and result['status']!='ok'

@pytest.mark.asyncio
async def test_denied_source_backs_off_and_preserves_success(tmp_path):
    import time
    from marketpilot.news_intelligence import NewsIntelligence
    from marketpilot.storage import Store
    from marketpilot.adapters.http import SourceError
    store=Store(tmp_path);ni=NewsIntelligence(SimpleNamespace(store=store));ni.config['auto_quick']=False
    old='2026-10-08T00:00:00+00:00'
    store.put('news-source-health:fixture',{'last_success':old},time.time())
    async def denied(): raise SourceError('access_denied')
    await ni.collect_one({'id':'fixture','name':'fixture','scope':'macro'},denied)
    h=ni.health['fixture']
    assert h['error']=='access_denied' and h['last_success']==old
    assert ni.due['fixture']-time.monotonic()>890

@pytest.mark.asyncio
async def test_managed_dexter_never_runs_unmetered_native_with_financial_key(tmp_path, monkeypatch):
    from marketpilot import workspace as m
    from marketpilot.storage import Store
    from marketpilot.models import envelope
    async def quote(symbol): return envelope({'ticker':symbol},'fixture')
    async def history(symbol): return envelope({'bars':[]},'fixture')
    async def evidence(*a): return {'events':[],'missing':['fixture gap']}
    async def deep(*a): return envelope({'answer':'fixture'},'fixture')
    async def forbidden(*a): raise AssertionError('unmetered native Dexter executed')
    b = LLMBudget(tmp_path); b.set_daily_limit(1)
    service = SimpleNamespace(budget=b,store=Store(tmp_path),quote=quote,history=history,
        llm=SimpleNamespace(),news_intelligence=SimpleNamespace(research_evidence=evidence,evidence_deep=deep))
    w = m.Workspace(service)
    monkeypatch.setattr(w,'integrations',lambda:{'dexter':{'available':True}})
    monkeypatch.setattr(m,'setting',lambda key,default='':'fixture' if key=='FINANCIAL_DATASETS_API_KEY' else default)
    monkeypatch.setattr(m,'dexter_research',forbidden)
    job=await w.start('dexter','AAPL','fixture research')
    await w.workers[job['id']]
    saved=await w.get(job['id'])
    assert saved['status']=='completed' and saved['actual_engine']=='MarketPilot evidence reasoning'
    assert saved['fallback'] is True
    await w.close()

@pytest.mark.asyncio
async def test_cancelled_bridge_keeps_cost_and_records_usage(tmp_path, monkeypatch):
    from marketpilot.adapters import vibe_llm_bridge as m
    from marketpilot.storage import Store
    entered=asyncio.Event()
    class Client:
        async def post(self,*a,**k): entered.set(); await asyncio.Event().wait()
        async def aclose(self): pass
    monkeypatch.setattr(m,'external_client',lambda **k:Client())
    monkeypatch.setattr(m,'llm_config',lambda:{'key':'test-fixture','model':MODEL,'base':BASE})
    store=Store(tmp_path); b=LLMBudget(tmp_path); b.set_daily_limit(1)
    bridge=m.VibeLLMBridge(budget=b,store=store); token=bridge.acquire()
    task=asyncio.create_task(bridge.completions('Bearer '+token,PAYLOAD))
    await asyncio.wait_for(entered.wait(),2); task.cancel()
    with pytest.raises(asyncio.CancelledError): await task
    assert b.status()['recent'][0]['status']=='uncertain'
    assert Decimal(b.status()['charged_today'])>0 and b.status()['needs_review']
    assert store.llm_usage()[0]['purpose']=='vibe_bridge'
    await bridge.close()
