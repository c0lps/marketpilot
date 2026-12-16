"""Cache only exact title scores; current evidence and failures stay current."""
import asyncio, copy, json
from types import SimpleNamespace
import pytest
from marketpilot.analytics import sentiment as module


def article(title='Company reports earnings', **fields):
    return {'id':'event','title':title,'url':'https://example.com/current','source_status':'ok',**fields}

@pytest.fixture
def worker(monkeypatch):
    calls=[];spawned=[];state={'bad':None};written=asyncio.Event()
    class Writer:
        def write(self,raw):calls.append(json.loads(raw));written.set()
        async def drain(self):await asyncio.sleep(0)
    class Reader:
        async def readline(self):
            if state.get('block'):await state['block'].wait()
            rows=[{**r,'sentiment':.5,'probabilities':{'positive':.6,'negative':.1,'neutral':.3}} for r in calls[-1]]
            if state['bad']=='mismatch':rows[0]['title']='wrong title'
            if state['bad']=='truncated':rows=rows[:-1]
            if state['bad']=='nan':rows[0]['sentiment']=float('nan')
            if state['bad']=='probability':rows[0]['probabilities']['neutral']=.9
            if state['bad']=='boolean':rows[0]['sentiment']=True
            return (json.dumps({'status':'ok','model':'ProsusAI/finbert','items':rows,'score':.5})+'\n').encode()
    class Worker:
        returncode=None
        def __init__(self):self.stdin=Writer();self.stdout=Reader()
        def terminate(self):self.returncode=-15
        async def wait(self):return self.returncode
    async def spawn(*a,**k):spawned.append(k);return Worker()
    monkeypatch.setattr(module.asyncio,'create_subprocess_exec',spawn)
    monkeypatch.setattr(module,'setting',lambda _,default='':default)
    return SimpleNamespace(calls=calls,spawned=spawned,state=state,written=written)

@pytest.mark.asyncio
async def test_repeated_title_skips_worker_but_refreshes_all_evidence(worker):
    scorer=module.FinBert();first=article();original=copy.deepcopy(first)
    one=await scorer.score([first])
    changed=article(id='another',url='https://example.com/new',source_status='unavailable',published_at=None)
    two=await scorer.score([changed])
    assert len(worker.calls)==1
    assert worker.calls[0]==[{'title':first['title']}]
    assert two['items'][0]=={**changed,'sentiment':.5,'probabilities':{'positive':.6,'negative':.1,'neutral':.3}}
    assert two['scoring_cache']['hits']==1 and two['scoring_cache']['inferred']==0
    assert first==original
    # Mutating a caller's probabilities must not contaminate the cache.
    one['items'][0]['probabilities']['positive']=0
    assert (await scorer.score([first]))['items'][0]['probabilities']['positive']==.6
    await scorer.close()

@pytest.mark.asyncio
async def test_only_unique_changed_titles_are_inferred_and_order_is_kept(worker):
    scorer=module.FinBert();a=article('A earnings');b=article('B earnings')
    await scorer.score([a,a,b])
    assert len(worker.calls[0])==2
    new=article('A earnings revised',id='a-new')
    result=await scorer.score([b,new,a,new])
    assert worker.calls[-1]==[{'title':new['title']}]
    assert [r['id'] for r in result['items']]==[b['id'],new['id'],a['id'],new['id']]
    assert result['score']==.5 and result['scoring_cache']['inferred']==1
    await scorer.close()

@pytest.mark.asyncio
async def test_concurrent_requests_share_one_inference(worker):
    scorer=module.FinBert()
    a,b=await asyncio.gather(scorer.score([article()]),scorer.score([article(id='second')]))
    assert len(worker.calls)==1 and b['items'][0]['id']=='second'
    await scorer.close()

@pytest.mark.asyncio
@pytest.mark.parametrize('bad',['mismatch','truncated','nan','probability','boolean'])
async def test_corrupt_worker_result_is_never_cached(worker,bad):
    scorer=module.FinBert();worker.state['bad']=bad
    original=[article()];result=await scorer.score(original)
    assert result['status']=='unavailable' and result['score'] is None and result['items']==original
    worker.state['bad']=None
    assert (await scorer.score(original))['status']=='ok'
    assert len(worker.calls)==2
    await scorer.close()

@pytest.mark.asyncio
async def test_bounded_cache_handles_batch_larger_than_capacity(worker,monkeypatch):
    monkeypatch.setattr(module,'SCORE_CACHE_CAPACITY',2)
    scorer=module.FinBert();items=[article(str(i)) for i in range(3)]
    result=await scorer.score(items)
    assert len(result['items'])==3 and result['scoring_cache']['entries']==2
    await scorer.score([items[0]])
    assert len(worker.calls)==2
    await scorer.close()

@pytest.mark.asyncio
async def test_disabled_does_not_reuse_previously_scored_value(worker,monkeypatch):
    scorer=module.FinBert();await scorer.score([article()])
    monkeypatch.setattr(module,'setting',lambda _,default='':'false')
    result=await scorer.score([article()])
    assert result['status']=='disabled' and result['score'] is None and 'sentiment' not in result['items'][0]
    assert len(worker.calls)==1
    await scorer.close()

@pytest.mark.asyncio
async def test_worker_restart_cannot_mix_score_cache_with_new_model_instance(worker):
    scorer=module.FinBert();await scorer.score([article()])
    scorer.worker.returncode=-1
    result=await scorer.score([article()])
    assert len(worker.calls)==2 and result['scoring_cache']['hits']==0
    await scorer.close()

@pytest.mark.asyncio
async def test_malformed_miss_cannot_admit_half_batch_or_relabel_cached_evidence(worker):
    scorer=module.FinBert();await scorer.score([article('A')])
    worker.state['bad']='truncated'
    items=[article('A',source_status='unavailable'),article('B'),article('C')]
    result=await scorer.score(items)
    assert result['status']=='unavailable' and result['items']==items and all('sentiment' not in r for r in items)
    worker.state['bad']=None
    result=await scorer.score([article('B')])
    assert result['scoring_cache']['inferred']==1
    await scorer.close()

@pytest.mark.asyncio
async def test_invalid_title_is_rejected_without_starting_worker(worker):
    scorer=module.FinBert()
    result=await scorer.score([article(title=7)])
    assert result['status']=='unavailable' and not worker.calls and not worker.spawned


@pytest.mark.asyncio
async def test_cancelled_miss_clears_worker_cache_and_releases_next_request(worker):
    scorer=module.FinBert();await scorer.score([article('cached')])
    worker.state['block']=asyncio.Event();worker.written.clear()
    pending=asyncio.create_task(scorer.score([article('new')]))
    await asyncio.wait_for(worker.written.wait(),1)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):await pending
    assert scorer.worker is None and not scorer.score_cache
    worker.state['block']=None
    result=await asyncio.wait_for(scorer.score([article('cached')]),1)
    assert result['status']=='ok' and result['scoring_cache']['inferred']==1
    await scorer.close()
