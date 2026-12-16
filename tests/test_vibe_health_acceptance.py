"""Independent queue/probe ownership and malformed-contract acceptance."""
import asyncio,time
import httpx
import pytest
from marketpilot.adapters import vibe

REAL_CLIENT=httpx.AsyncClient


def source(monkeypatch,raw):
    calls=[]
    async def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200,content=raw)
    def factory(*args,**kwargs):return REAL_CLIENT(*args,transport=httpx.MockTransport(handler),**kwargs)
    monkeypatch.setattr(vibe.httpx,'AsyncClient',factory)
    return calls


@pytest.mark.asyncio
async def test_waiter_timeout_is_not_a_source_probe_or_shared_failure(monkeypatch):
    calls=source(monkeypatch,b'{"info":{},"paths":{}}')
    monkeypatch.setattr(vibe,'VIBE_HEALTH_BUDGET',.02)
    subject=vibe.VibeAdapter(None)
    previous={'url':vibe.VIBE_URL,'status':'ok','monotonic':-100,'ttl':0}
    subject._health_cache=previous
    await subject._health_lock.acquire()
    try:
        result=await subject.health()
        assert result['reason']=='queue_timeout' and result['checked_at'] is None
        assert subject._health_cache is previous and not calls
    finally:subject._health_lock.release()
    recovered=await subject.health()
    assert recovered['status']=='ok' and len(calls)==1


@pytest.mark.asyncio
@pytest.mark.parametrize('decoder_failure',[False,True])
async def test_deeply_nested_json_is_safe_unavailable_not_api_failure(monkeypatch,decoder_failure):
    source(monkeypatch,b'['*2000+b'0'+b']'*2000)
    if decoder_failure:
        def recursive_decode(value):raise RecursionError('synthetic nested JSON')
        monkeypatch.setattr(vibe.json,'loads',recursive_decode)
    result=await vibe.VibeAdapter(None).health()
    assert result['status']=='unavailable' and result['reason']=='invalid_document'


@pytest.mark.asyncio
async def test_sync_decode_finishing_after_deadline_cannot_publish_ok(monkeypatch):
    source(monkeypatch,b'{"info":{},"paths":{}}')
    monkeypatch.setattr(vibe,'VIBE_HEALTH_BUDGET',.01)
    original=vibe.json.loads
    def slow_decode(value):
        time.sleep(.04)
        return original(value)
    monkeypatch.setattr(vibe.json,'loads',slow_decode)
    subject=vibe.VibeAdapter(None);result=await subject.health()
    assert result['status']=='unavailable' and result['reason']=='timeout'
    assert subject._health_cache['status']=='unavailable'
