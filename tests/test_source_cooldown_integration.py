"""Real collector/API with temporary stores; no provider or model traffic."""
import copy,time
from collections import Counter
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace

import httpx
import pytest

from marketpilot.adapters.http import SourceError
from marketpilot.models import now
from marketpilot.news_intelligence import NewsIntelligence,PRESETS
from marketpilot.storage import Store


def collector(tmp_path,code='access_denied',retry=None,calls=None):
    seen=calls if calls is not None else Counter()
    async def yahoo(symbol):
        seen['yahoo']+=1
        raise SourceError(code,retry)
    async def rss(symbol,google=False):
        seen['google' if google else 'rss']+=1
        return [{'title':'Tesla quarterly deliveries report','url':'https://example.com/'+str(google),'published_at':now()}]
    service=SimpleNamespace(store=Store(tmp_path),news=SimpleNamespace(yahoo=yahoo,rss=rss))
    ni=NewsIntelligence(service);service.news_intelligence=ni
    ni.config.update(watchlist=['TSLA'],sources=[],auto_quick=False)
    return ni,seen


@pytest.mark.asyncio
@pytest.mark.parametrize('code,retry',[('access_denied',None),('rate_limited',120),('source_backoff',180)])
async def test_forced_collect_cannot_bypass_failed_source_cooldown(tmp_path,code,retry):
    ni,seen=collector(tmp_path,code,retry)
    await ni.collect_due()
    original=copy.deepcopy(ni.health['yahoo-search:TSLA'])
    for _ in range(3):
        await ni.collect_due(force_symbol='TSLA')
    assert seen['yahoo']==1
    assert seen['rss']==seen['google']==4,'unrelated healthy feeds remain force-refreshable'
    assert ni.health['yahoo-search:TSLA']==original,'skipping is not a new failure or attempt'


@pytest.mark.asyncio
async def test_actual_refresh_route_reset_still_obeys_cooldown(tmp_path,monkeypatch):
    from marketpilot import app as module
    ni,seen=collector(tmp_path);await ni.collect_due()
    monkeypatch.setattr(module,'service',ni.service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver') as client:
        for _ in range(2):
            response=await client.post('/api/intelligence/TSLA/refresh',json={})
            assert response.status_code==202
            await ni.collect_due()
    assert seen['yahoo']==1
    assert seen['rss']==seen['google']==3


@pytest.mark.asyncio
async def test_configuration_reset_preserves_source_cooldown(tmp_path):
    ni,seen=collector(tmp_path);await ni.collect_due()
    await ni.configure('TSLA',terms=[],excluded=[],company_interval=60,auto_quick=False,
        sources=[{**s,'enabled':False} for s in PRESETS])
    await ni.collect_due()
    assert seen['yahoo']==1
    assert seen['rss']==seen['google']==2


@pytest.mark.asyncio
async def test_restart_restores_persisted_failure_before_fetch(tmp_path):
    ni,seen=collector(tmp_path);await ni.collect_due()
    saved=ni.store.get('news-source-health:yahoo-search:TSLA')[0]
    restarted,_=collector(tmp_path,calls=seen)
    batch=[];mget=restarted.store.mget
    def tracked(keys):
        keys=list(keys);batch.append(keys);return mget(keys)
    restarted.store.mget=tracked
    await restarted.collect_due(force_symbol='TSLA')
    assert seen['yahoo']==1 and seen['rss']==seen['google']==2
    assert restarted.store.get('news-source-health:yahoo-search:TSLA')[0]==saved
    source_reads=[keys for keys in batch if any(k.startswith('news-source-health:') for k in keys)]
    assert len(source_reads)==1,'restore uses one batch, not one SQLite read per source'


@pytest.mark.asyncio
async def test_cooldown_expiry_allows_forced_retry(tmp_path):
    ni,seen=collector(tmp_path);await ni.collect_due()
    ni.health['yahoo-search:TSLA']['last_attempt']=(datetime.now(timezone.utc)-timedelta(seconds=1000)).isoformat()
    await ni.collect_due(force_symbol='TSLA')
    assert seen['yahoo']==2


def test_view_countdown_uses_elapsed_time_without_rewriting_health(tmp_path):
    ni,_=collector(tmp_path)
    h={'id':'yahoo-search:TSLA','status':'unavailable','error':'rate_limited','last_success':'2025-01-01T00:00:00Z',
       'last_attempt':(datetime.now(timezone.utc)-timedelta(seconds=60)).isoformat(),'retry_after_seconds':120,'backoff_seconds':120}
    original=copy.deepcopy(h);state=ni.source_state(h,h['id'])
    assert 55<=state['retry_after_seconds']<=60
    assert h==original and state['last_success']==h['last_success']
