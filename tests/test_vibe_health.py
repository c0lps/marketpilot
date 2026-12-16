"""Bounded, coalesced Vibe REST health probe (mock transport only, no network)."""
import asyncio
import json

import httpx
import pytest

from marketpilot.adapters import vibe

DOCUMENT = {'openapi': '3.1.0', 'info': {'version': '0.9.1'}, 'paths': {'/health': {}, '/runs': {}}}
BODY = json.dumps(DOCUMENT).encode()


class FakeResponse:
    def __init__(self, status_code=200, headers=None, body=BODY, chunk_size=None,
                 delay=0.0, error=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.closed = False
        self.iterated = False
        self._body = body
        self._chunk_size = chunk_size
        self._delay = delay
        self._error = error

    async def aiter_bytes(self):
        self.iterated = True
        if self._delay: await asyncio.sleep(self._delay)
        if self._error is not None: raise self._error
        step = self._chunk_size or max(len(self._body), 1)
        for index in range(0, len(self._body), step):
            await asyncio.sleep(0)
            yield self._body[index:index + step]


class FakeStream:
    def __init__(self, response): self.response = response
    async def __aenter__(self): return self.response
    async def __aexit__(self, *args): self.response.closed = True; return False


class FakeClient:
    responses = []
    calls = []
    instances = []
    fallback = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.closed = False
        FakeClient.instances.append(self)

    async def __aenter__(self): return self

    async def __aexit__(self, *args):
        self.closed = True
        return False

    def stream(self, method, url):
        FakeClient.calls.append((method, url, self.kwargs))
        if FakeClient.responses: item = FakeClient.responses.pop(0)
        elif FakeClient.fallback is not None: item = FakeClient.fallback()
        else: item = FakeResponse()
        return FakeStream(item)


@pytest.fixture(autouse=True)
def fake_vibe(monkeypatch):
    """Fresh fake transport, fixed URL and a controllable clock per test."""
    fake = {'t': 1000.0}
    monkeypatch.setattr(vibe.httpx, 'AsyncClient', FakeClient)
    monkeypatch.setattr(vibe, 'VIBE_URL', 'http://127.0.0.1:8899')
    monkeypatch.setattr(vibe, '_health_now', lambda: fake['t'])
    FakeClient.responses = []
    FakeClient.calls = []
    FakeClient.instances = []
    FakeClient.fallback = lambda: FakeResponse(error=httpx.ConnectError('fixture'))
    yield fake
    FakeClient.responses = []
    FakeClient.fallback = lambda: FakeResponse(error=httpx.ConnectError('fixture'))


def adapter():
    return vibe.VibeAdapter(None)


async def test_six_concurrent_waiters_share_one_download_and_one_document():
    FakeClient.responses = [FakeResponse(delay=0.1)]
    subject = adapter()
    results = await asyncio.gather(*(subject.health() for _ in range(6)))
    assert len(FakeClient.calls) == 1
    assert FakeClient.calls[0][0] == 'GET'
    assert FakeClient.calls[0][1] == 'http://127.0.0.1:8899/openapi.json'
    assert FakeClient.calls[0][2]['trust_env'] is False
    assert FakeClient.calls[0][2]['follow_redirects'] is False
    probes = [row for row in results if not row['cache_hit']]
    assert len(probes) == 1 and all(row['status'] == 'ok' for row in results)
    assert all(row['version'] == '0.9.1' for row in results)
    assert all(row['paths'] == ['/health', '/runs'] for row in results)
    assert all(row['checked_at'] == results[0]['checked_at'] for row in results)
    # Distinct objects: one caller's mutation must not reach the others or the cache.
    assert len({id(row) for row in results}) == 6
    results[0]['paths'].append('/injected')
    assert results[1]['paths'] == ['/health', '/runs']
    warm = await subject.health()
    assert warm['cache_hit'] is True and warm['paths'] == ['/health', '/runs']


async def test_warm_cache_hit_does_not_touch_the_network():
    FakeClient.responses = [FakeResponse()]
    subject = adapter()
    first = await subject.health()
    assert first['cache_hit'] is False and len(FakeClient.calls) == 1
    second = await subject.health()
    assert second['cache_hit'] is True and len(FakeClient.calls) == 1
    assert second['cache_ttl_ms'] == 5000 and second['cache_age_ms'] >= 0
    assert second['checked_at'] == first['checked_at']


async def test_success_and_failure_ttl_expire_and_failure_never_keeps_old_ok(fake_vibe):
    fake = fake_vibe
    FakeClient.responses = [FakeResponse(), FakeResponse()]
    subject = adapter()
    assert (await subject.health())['status'] == 'ok'
    fake['t'] += 4.9
    assert (await subject.health())['cache_hit'] is True and len(FakeClient.calls) == 1
    fake['t'] += 0.2          # past the 5s success TTL
    assert (await subject.health())['status'] == 'ok' and len(FakeClient.calls) == 2
    fake['t'] += 5.1
    failed = await subject.health()
    assert failed['status'] == 'unavailable' and failed['reason'] == 'unreachable'
    assert len(FakeClient.calls) == 3 and failed['cache_ttl_ms'] == 1000
    # A failure inside its 1s TTL answers from cache; the old success is gone.
    fake['t'] += 0.5
    cached_failure = await subject.health()
    assert cached_failure['cache_hit'] is True and cached_failure['status'] == 'unavailable'
    assert len(FakeClient.calls) == 3
    fake['t'] += 0.6
    assert (await subject.health())['status'] == 'unavailable' and len(FakeClient.calls) == 4


async def test_cache_is_scoped_to_the_target_url(monkeypatch):
    FakeClient.responses = [FakeResponse(), FakeResponse(), FakeResponse()]
    subject = adapter()
    assert (await subject.health())['status'] == 'ok'
    monkeypatch.setattr(vibe, 'VIBE_URL', 'http://127.0.0.1:9999')
    moved = await subject.health()
    assert moved['url'] == 'http://127.0.0.1:9999' and moved['cache_hit'] is False
    assert FakeClient.calls[-1][1] == 'http://127.0.0.1:9999/openapi.json'
    monkeypatch.setattr(vibe, 'VIBE_URL', 'http://127.0.0.1:8899')
    back = await subject.health()
    assert back['cache_hit'] is False and len(FakeClient.calls) == 3


@pytest.mark.parametrize('payload', [
    ['/health'],
    {'info': [], 'paths': {}},
    {'info': {}, 'paths': []},
    {'info': {}, 'paths': {'health': {}}},
    {'info': {}, 'paths': {1: {}}},
    {'info': {'version': 5}, 'paths': {}},
])
async def test_document_contract_is_rejected_wholesale(payload):
    FakeClient.responses = [FakeResponse(body=json.dumps(payload).encode())]
    result = await adapter().health()
    assert result['status'] == 'unavailable' and result['reason'] == 'invalid_document'
    assert 'version' not in result and 'paths' not in result


async def test_declared_content_length_over_the_ceiling_is_rejected_before_reading():
    oversized = str(vibe.VIBE_HEALTH_MAX_BYTES + 1)
    response = FakeResponse(headers={'content-length': oversized})
    FakeClient.responses = [response]
    result = await adapter().health()
    assert result['reason'] == 'response_too_large'
    assert response.iterated is False and response.closed is True


async def test_streamed_body_over_the_ceiling_is_rejected_while_reading():
    FakeClient.responses = [FakeResponse(body=b'x' * (vibe.VIBE_HEALTH_MAX_BYTES + 4096), chunk_size=8192)]
    result = await adapter().health()
    assert result['status'] == 'unavailable' and result['reason'] == 'response_too_large'


async def test_broken_json_and_non_success_status_are_safe_reasons():
    FakeClient.responses = [FakeResponse(body=b'{not json')]
    broken = await adapter().health()
    assert broken == {'status': 'unavailable', 'url': 'http://127.0.0.1:8899',
                      'reason': 'invalid_document', 'checked_at': broken['checked_at'],
                      'cache_hit': False, 'cache_age_ms': broken['cache_age_ms'],
                      'cache_ttl_ms': 1000}
    assert isinstance(broken['checked_at'], str) and broken['checked_at'].endswith('+00:00')
    for status in (500, 302):
        FakeClient.responses = [FakeResponse(status_code=status, body=b'secret body must not leak')]
        result = await adapter().health()
        assert result['status'] == 'unavailable' and result['reason'] == 'upstream_status'
        assert 'secret' not in json.dumps(result)


async def test_queue_plus_network_budget_returns_timeout_not_stale_success(fake_vibe, monkeypatch):
    fake = fake_vibe
    FakeClient.responses = [FakeResponse()]
    subject = adapter()
    assert (await subject.health())['status'] == 'ok'
    fake['t'] += 6.0                      # success entry expired
    monkeypatch.setattr(vibe, 'VIBE_HEALTH_BUDGET', 0.05)
    FakeClient.responses = [FakeResponse(delay=0.4)]
    result = await subject.health()
    assert result['status'] == 'unavailable' and result['reason'] == 'timeout'
    assert result['cache_ttl_ms'] == 1000
    # The timed-out caller published a short-lived failure, not the stale success.
    assert subject._health_cache['status'] == 'unavailable'
    assert subject._health_lock.locked() is False


async def test_cancelled_first_caller_releases_lock_and_connection_then_recovers():
    FakeClient.responses = [FakeResponse(delay=0.4)]
    subject = adapter()
    task = asyncio.create_task(subject.health())
    await asyncio.sleep(0.05)
    assert subject._health_lock.locked() is True
    first_client = FakeClient.instances[-1]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert subject._health_lock.locked() is False
    assert subject._health_cache is None       # nothing half-published
    assert first_client.closed is True and first_client.kwargs['trust_env'] is False
    FakeClient.responses = [FakeResponse()]
    recovered = await subject.health()
    assert recovered['status'] == 'ok' and recovered['cache_hit'] is False
    assert len(FakeClient.calls) == 2


async def test_cached_checked_at_is_preserved_while_age_grows(fake_vibe):
    fake = fake_vibe
    FakeClient.responses = [FakeResponse()]
    subject = adapter()
    first = await subject.health()
    fake['t'] += 2.5
    later = await subject.health()
    assert later['checked_at'] == first['checked_at']
    assert later['cache_hit'] is True and later['cache_age_ms'] == 2500
    assert first['cache_age_ms'] == 0


async def test_only_rest_health_is_cached_not_cli_readiness():
    subject = adapter()
    result = await subject.health()
    assert 'cli_ready' not in result and 'execution_verified' not in result
    assert set(subject._health_cache) == {'url', 'status', 'version', 'paths', 'reason',
                                         'checked_at', 'monotonic', 'ttl'}
