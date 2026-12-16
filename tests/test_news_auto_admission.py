import asyncio
import time
from types import SimpleNamespace

import pytest

from marketpilot.models import now
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store


@pytest.fixture
def intelligence(tmp_path):
    budget=SimpleNamespace(daily_limit=lambda:1,review_required=lambda:False)
    budget.remaining='1'
    budget.status=lambda:{'configured':budget.daily_limit() is not None,'paused':budget.daily_limit()==0,'needs_review':budget.review_required(),'daily_limit':budget.daily_limit(),'remaining':budget.remaining}
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),budget=budget))
    ni.config.update(auto_quick=True,watchlist=['TSLA'],focus='TSLA')
    return ni


def source(ni,index=0):
    result={'id':'fixture-'+str(index),'name':'Fixture','scope':'TSLA','primary':True}
    ni.store.put('news-source-health:'+result['id'],{'id':result['id'],'status':'ok','last_success':now()},time.time())
    return result


def material(index=0):
    return {'title':'Tesla recall announcement '+str(index),'url':'https://ir.tesla.com/press-release/'+str(index),'published_at':now()}


async def collect(ni,index=0):
    feed=source(ni,index)
    async def fetch():return [material(index)]
    await ni.collect_one(feed,fetch)
    return feed


@pytest.mark.asyncio
async def test_auto_failure_does_not_poison_successful_source_health(intelligence):
    ni=intelligence
    async def broken(*args):raise RuntimeError('model failure must not be a feed failure')
    ni.quick=broken;feed=await collect(ni)
    assert ni.health[feed['id']]['status']=='ok' and ni.health[feed['id']]['received']==1
    assert len(ni.store.news_intelligence_rows())==1
    view=await ni.view('TSLA')
    assert view['automation']['status']=='unavailable'
    assert any('自动快析' in note for note in view['limitations'])


@pytest.mark.asyncio
async def test_model_rate_limit_does_not_backoff_the_news_source(intelligence):
    ni=intelligence
    class Limited(RuntimeError):
        code='rate_limited'
        retry_after_seconds=600
    async def quick(*args):raise Limited('sensitive provider response must not escape')
    ni.quick=quick;feed=await collect(ni)
    assert ni.health[feed['id']]['status']=='ok' and feed['id'] not in ni.due
    view=await ni.view('TSLA')
    assert view['automation']['reason_code']=='rate_limited'
    assert 'sensitive provider' not in str(view)


@pytest.mark.asyncio
async def test_hourly_reservation_is_durable_before_quick_is_admitted(intelligence):
    ni=intelligence;seen=[]
    async def quick(*args):
        saved=ni.store.get('news-auto-calls')
        assert saved and len(saved[0])==1
        seen.append(1);return {'id':'new-job','status':'queued'}
    ni.quick=quick;feed=await collect(ni)
    assert seen==[1] and ni.health[feed['id']]['status']=='ok' and len(ni.auto_calls)==1


@pytest.mark.asyncio
async def test_hourly_counter_failure_prevents_model_admission_but_not_collection(intelligence,monkeypatch):
    ni=intelligence;calls=[];original=ni.store.put
    def put(key,*args):
        if key=='news-auto-calls':raise OSError('counter store unavailable')
        return original(key,*args)
    async def quick(*args):calls.append(1);return {'id':'unsafe-job'}
    monkeypatch.setattr(ni.store,'put',put);ni.quick=quick;feed=await collect(ni)
    assert calls==[] and ni.health[feed['id']]['status']=='ok'
    assert len(ni.store.news_intelligence_rows())==1


@pytest.mark.asyncio
@pytest.mark.parametrize('flag',['cache_hit','coalesced'])
async def test_no_new_task_does_not_consume_automatic_hourly_slot(intelligence,flag):
    ni=intelligence
    async def quick(*args):return {'id':'existing-job',flag:True,'status':'completed'}
    ni.quick=quick;await collect(ni)
    assert ni.auto_calls==[] and ni.store.get('news-auto-calls')[0]==[]


@pytest.mark.asyncio
async def test_concurrent_sources_cannot_overrun_last_hourly_slot(intelligence):
    ni=intelligence;ni.auto_calls=[time.time(),time.time()];ni.store.put('news-auto-calls',ni.auto_calls,time.time())
    entered=asyncio.Event();release=asyncio.Event();calls=[]
    async def quick(*args):calls.append(1);entered.set();await release.wait();return {'id':'new-job','status':'queued'}
    ni.quick=quick
    first=asyncio.create_task(collect(ni,0))
    try:
        await asyncio.wait_for(entered.wait(),1)
        others=[asyncio.create_task(collect(ni,i)) for i in range(1,5)]
        release.set();await asyncio.gather(first,*others)
        assert calls==[1] and len(ni.auto_calls)==3
        assert all(ni.health['fixture-'+str(i)]['status']=='ok' for i in range(5))
        assert len(ni.store.get('news-auto-calls')[0])==3
    finally:release.set();await asyncio.gather(first,return_exceptions=True)


@pytest.mark.asyncio
async def test_restart_cannot_forget_full_hourly_reservations(intelligence):
    ni=intelligence;ni.auto_calls=[time.time()]*3
    ni.store.put('news-auto-calls',ni.auto_calls,time.time());ni.store.put('news-intelligence-config',ni.config,time.time())
    restored=NewsIntelligence(ni.service);calls=[]
    async def quick(*args):calls.append(1);return {'id':'unsafe-job'}
    restored.quick=quick;feed=await collect(restored)
    assert calls==[] and restored.health[feed['id']]['status']=='ok'
    assert (await restored.view('TSLA'))['automation']['status']=='hourly_limit'


@pytest.mark.asyncio
@pytest.mark.parametrize('condition',['missing','unconfigured','review'])
async def test_absent_or_unready_budget_never_auto_starts_inference(intelligence,condition):
    ni=intelligence;calls=[]
    if condition=='missing':del ni.service.budget
    elif condition=='unconfigured':ni.service.budget.daily_limit=lambda:None
    else:ni.service.budget.review_required=lambda:True
    async def quick(*args):calls.append(1);return {'id':'unsafe-job'}
    ni.quick=quick;feed=await collect(ni)
    assert calls==[] and ni.health[feed['id']]['status']=='ok' and ni.auto_calls==[]


@pytest.mark.asyncio
async def test_explicit_disable_stays_disabled_without_quota_writes(intelligence):
    ni=intelligence;ni.config['auto_quick']=False
    async def forbidden(*args):raise AssertionError('disabled automatic analysis')
    ni.quick=forbidden;await collect(ni)
    assert ni.store.get('news-auto-calls') is None
    assert (await ni.view('TSLA'))['automation']['status']=='disabled'


@pytest.mark.asyncio
async def test_invalid_quota_records_block_auto_without_breaking_feed(intelligence):
    ni=intelligence;ni.auto_calls=['invalid timestamp'];calls=[]
    async def quick(*args):calls.append(1);return {'id':'unsafe-job'}
    ni.quick=quick;feed=await collect(ni)
    assert calls==[] and ni.health[feed['id']]['status']=='ok'
    automation=(await ni.view('TSLA'))['automation']
    assert automation['admitted_attempts'] is None and automation['status']=='counter_unavailable'


@pytest.mark.asyncio
async def test_clock_rollback_does_not_erase_existing_reservations(intelligence):
    ni=intelligence;ni.auto_calls=[time.time()+3600]*3;calls=[]
    async def quick(*args):calls.append(1);return {'id':'unsafe-job'}
    ni.quick=quick;await collect(ni)
    assert calls==[] and (await ni.view('TSLA'))['automation']['admitted_attempts']==3


@pytest.mark.asyncio
async def test_expired_reservations_allow_only_new_admissions(intelligence):
    ni=intelligence;ni.auto_calls=[time.time()-3601]*3
    async def quick(*args):return {'id':'new-job','status':'queued'}
    ni.quick=quick;await collect(ni)
    assert len(ni.auto_calls)==1 and len(ni.store.get('news-auto-calls')[0])==1


@pytest.mark.asyncio
async def test_view_shows_budget_pause_without_waiting_for_new_material(intelligence):
    ni=intelligence;ni.service.budget.daily_limit=lambda:None
    view=await ni.view('TSLA')
    assert view['automation']['enabled'] and view['automation']['status']=='budget_paused'
    assert view['automation']['last_attempt'] is None and view['quick_reports']==[]
    assert any('额度未配置' in note for note in view['limitations'])
    ni.service.budget.daily_limit=lambda:1
    assert (await ni.view('TSLA'))['automation']['status']=='idle'


@pytest.mark.asyncio
async def test_unreadable_budget_status_does_not_break_news_view(intelligence):
    ni=intelligence
    def broken():raise OSError('sensitive budget metadata')
    ni.service.budget.daily_limit=broken
    view=await ni.view('TSLA')
    assert view['automation']['status']=='budget_paused' and view['automation']['reason_code']=='OSError'
    assert 'sensitive budget' not in str(view)


@pytest.mark.asyncio
@pytest.mark.parametrize('remaining',['0',None])
async def test_exhausted_or_unknown_remaining_does_not_consume_auto_admission(intelligence,remaining):
    ni=intelligence;ni.service.budget.remaining=remaining;calls=[]
    async def quick(*args):calls.append(1);return {'id':'unsafe-job'}
    ni.quick=quick;feed=await collect(ni)
    assert calls==[] and ni.auto_calls==[] and ni.health[feed['id']]['status']=='ok'
    assert (await ni.view('TSLA'))['automation']['status']=='budget_paused'
