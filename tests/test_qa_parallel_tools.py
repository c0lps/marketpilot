"""Real QA orchestration with gated fakes: no network, model, store or keys."""
import asyncio
import gc
import json

import pytest

from test_qa_tool_dedup import call, harness, replies


def result(symbol, value):
    return {'status': 'stale', 'source': 'synthetic', 'timestamp': '2026-10-20T20:00:00Z',
            'data': {'ticker': symbol, 'value': value}}


@pytest.mark.asyncio
async def test_independent_reads_overlap_but_evidence_and_call_ids_keep_order():
    service, _, _ = harness([[call('h'), call('n', 'get_news_sentiment'),
                              call('f', 'get_money_flow'), call('h-copy')]])
    entered = [asyncio.Event() for _ in range(3)]
    release = [asyncio.Event() for _ in range(3)]
    finished = [asyncio.Event() for _ in range(3)]
    reads = []
    async def read(symbol, index):
        reads.append(index); entered[index].set()
        await release[index].wait(); finished[index].set()
        return result(symbol, index)
    service.history = lambda s: read(s, 0)
    service.sentiment = lambda s: read(s, 1)
    service.flow = lambda s: read(s, 2)
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    overlap = False
    try:
        try:
            await asyncio.wait_for(asyncio.gather(*(e.wait() for e in entered)), .3)
            overlap = True
        except asyncio.TimeoutError:
            pass
        if overlap:
            for i in (2, 1):
                release[i].set(); await asyncio.wait_for(finished[i].wait(), .3)
            assert not task.done()
    finally:
        for event in release: event.set()
        answer = await asyncio.wait_for(task, 1)
    assert overlap, 'Independent tool reads stayed serial'
    assert reads == [0, 1, 2] and answer['status'] == 'ok'
    evidence = answer['data']['evidence']
    assert [e['tool'] for e in evidence] == ['get_quote', 'get_price_history', 'get_news_sentiment', 'get_money_flow']
    messages = replies(service)
    assert [m['tool_call_id'] for m in messages] == ['h', 'n', 'f', 'h-copy']
    assert messages[0]['content'] == messages[-1]['content']
    assert [json.loads(m['content'])['data']['value'] for m in messages] == [0, 1, 2, 0]
    assert all(json.loads(m['content'])['timestamp'] == '2026-10-20T20:00:00Z' for m in messages)


@pytest.mark.asyncio
async def test_maximum_three_adapter_reads_active_per_batch():
    service, _, _ = harness([[call(str(i), symbol='T' + str(i)) for i in range(7)]])
    release = asyncio.Event(); three = asyncio.Event(); started = []; active = 0; peak = 0
    async def read(symbol):
        nonlocal active, peak
        active += 1; peak = max(peak, active); started.append(symbol)
        if active == 3: three.set()
        try:
            await release.wait()
            return result(symbol, symbol)
        finally: active -= 1
    service.history = read
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    saturated = False
    try:
        try:
            await asyncio.wait_for(three.wait(), .3); saturated = True
        except asyncio.TimeoutError:
            pass
        first_wave = len(started)
    finally:
        release.set(); answer = await asyncio.wait_for(task, 1)
    assert saturated and first_wave == 3 and peak == 3
    assert active == 0 and len(started) == 7 and answer['status'] == 'ok'


@pytest.mark.asyncio
async def test_repeated_cancel_reaps_active_and_queued_batch_tasks():
    service, _, _ = harness([[call(str(i), symbol='T' + str(i)) for i in range(6)]])
    three = asyncio.Event(); cleanup = asyncio.Event(); started = []; closed = []; errors = []
    loop = asyncio.get_running_loop(); previous = loop.get_exception_handler()
    loop.set_exception_handler(lambda loop, context: errors.append(context))
    async def read(symbol):
        started.append(symbol)
        if len(started) == 3: three.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleanup.set(); await asyncio.sleep(.02); closed.append(symbol)
    service.history = read
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    overlapped = False
    try:
        try:
            await asyncio.wait_for(three.wait(), .3); overlapped = True
        except asyncio.TimeoutError:
            pass
        task.cancel(); await asyncio.wait_for(cleanup.wait(), 1); task.cancel()
        with pytest.raises(asyncio.CancelledError): await asyncio.wait_for(task, 1)
        assert overlapped and len(started) == 3 and sorted(closed) == sorted(started)
        assert len(service.llm.inputs) == 1
        del task; gc.collect(); await asyncio.sleep(0)
        assert errors == []
    finally:
        if 'task' in locals() and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        loop.set_exception_handler(previous)


@pytest.mark.asyncio
async def test_later_failure_stops_earlier_pending_read_without_waiting_for_it():
    service, _, _ = harness([[call('wait'), call('broken', 'get_money_flow')]])
    entered = asyncio.Event(); closed = asyncio.Event(); errors = []
    async def waiting(symbol):
        entered.set()
        try: await asyncio.Event().wait()
        finally: await asyncio.sleep(.01); closed.set()
    async def broken(symbol):
        await entered.wait(); raise LookupError('synthetic source failure')
    service.history = waiting; service.flow = broken
    loop = asyncio.get_running_loop(); previous = loop.get_exception_handler()
    loop.set_exception_handler(lambda loop, context: errors.append(context))
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    try:
        answer = await asyncio.wait_for(asyncio.shield(task), .5)
        assert answer['status'] == 'unavailable' and answer['data']['reason'] == 'LookupError'
        assert closed.is_set() and len(service.llm.inputs) == 1
        del task; gc.collect(); await asyncio.sleep(0); assert errors == []
    finally:
        if 'task' in locals() and not task.done():
            task.cancel(); await asyncio.gather(task, return_exceptions=True)
        loop.set_exception_handler(previous)


@pytest.mark.asyncio
async def test_admission_cap_dedup_and_denied_calls_do_not_start_extra_reads():
    calls = [call(str(i), symbol='T' + str(i)) for i in range(11)]
    calls += [call('duplicate', symbol='T0'), call('denied', 'get_money_flow')]
    service, reads, _ = harness([calls])
    answer = await service.qa('Synthetic', 'AAPL')
    assert answer['status'] == 'ok' and len(reads) == 12
    messages = replies(service)
    assert messages[0]['content'] == messages[-2]['content']
    assert json.loads(messages[-1]['content']) == {'status': 'forbidden_or_budget_exhausted'}
    assert not any(name == 'get_money_flow' for name, _ in reads)


@pytest.mark.asyncio
async def test_malformed_batch_is_rejected_before_launching_adapter_reads():
    malformed = call('bad', 'get_money_flow')
    malformed['function']['arguments'] = '{bad json'
    service, reads, _ = harness([[call('would-read'), malformed]])
    answer = await service.qa('Synthetic', 'AAPL')
    assert answer['status'] == 'unavailable' and answer['data']['reason'] == 'JSONDecodeError'
    assert reads == [('get_quote', 'AAPL')] and len(service.llm.inputs) == 1


@pytest.mark.asyncio
async def test_synchronous_adapter_factory_error_does_not_leave_a_running_read():
    service, _, _ = harness([[call('wait'), call('broken', 'get_money_flow')]])
    closed = asyncio.Event()
    async def waiting(symbol):
        try: await asyncio.Event().wait()
        finally: closed.set()
    def broken(symbol): raise ValueError('synthetic factory')
    service.history = waiting; service.flow = broken
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    try:
        answer = await asyncio.wait_for(asyncio.shield(task), .5)
        assert answer['status'] == 'unavailable' and answer['data']['reason'] == 'ValueError'
        assert closed.is_set() and len(service.llm.inputs) == 1
    finally:
        if not task.done(): task.cancel(); await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_failed_batch_retains_completed_evidence_with_original_source_time():
    service, _, _ = harness([[call('done'), call('fail', 'get_money_flow'),
                              call('pending', 'get_news_sentiment')]])
    arrived = [asyncio.Event() for _ in range(3)]
    success = asyncio.Event(); closed = asyncio.Event()
    async def done(symbol):
        arrived[0].set(); await asyncio.gather(*(e.wait() for e in arrived))
        success.set(); return result(symbol, 'finished')
    async def fail(symbol):
        arrived[1].set(); await success.wait(); raise ArithmeticError('synthetic')
    async def pending(symbol):
        arrived[2].set()
        try: await asyncio.Event().wait()
        finally: await asyncio.sleep(.01); closed.set()
    service.history = done; service.flow = fail; service.sentiment = pending
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    try:
        answer = await asyncio.wait_for(asyncio.shield(task), .6)
        assert answer['status'] == 'unavailable' and answer['data']['reason'] == 'ArithmeticError'
        assert closed.is_set() and len(service.llm.inputs) == 1
        evidence = answer['data']['evidence']
        assert [e['tool'] for e in evidence] == ['get_quote', 'get_price_history']
        assert evidence[1]['result'] == result('AAPL', 'finished')
    finally:
        if not task.done(): task.cancel(); await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_shared_adapter_refresh_is_not_cancelled_by_batch_owner():
    service, _, _ = harness([[call('wait'), call('shared', 'get_news_sentiment')]])
    entered = asyncio.Event(); wrapper = asyncio.Event(); release = asyncio.Event(); closed = []
    async def background():
        try: await release.wait(); return result('AAPL', 'shared')
        finally: closed.append('shared')
    shared = asyncio.create_task(background())
    async def history(symbol):
        entered.set()
        try: await asyncio.Event().wait()
        finally: closed.append('owned')
    async def sentiment(symbol):
        wrapper.set(); return await asyncio.shield(shared)
    service.history = history; service.sentiment = sentiment
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    try:
        await asyncio.wait_for(asyncio.gather(entered.wait(), wrapper.wait()), .6)
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await asyncio.wait_for(task, 1)
        assert closed == ['owned'] and not shared.done()
    finally:
        if not task.done(): task.cancel(); await asyncio.gather(task, return_exceptions=True)
        release.set(); await shared
    assert closed == ['owned', 'shared']


@pytest.mark.asyncio
async def test_asgi_disconnect_drains_real_qa_batch_before_unlock(monkeypatch):
    from marketpilot import app as module
    from test_qa_disconnect import asgi_call
    service, _, _ = harness([[call('h'), call('n', 'get_news_sentiment'), call('f', 'get_money_flow')]])
    started = [asyncio.Event() for _ in range(3)]; closed = []
    async def read(symbol, index):
        started[index].set()
        try: await asyncio.Event().wait()
        finally: await asyncio.sleep(.01); closed.append(index)
    service.history = lambda s: read(s, 0)
    service.sentiment = lambda s: read(s, 1)
    service.flow = lambda s: read(s, 2)
    monkeypatch.setattr(module, 'service', service)
    monkeypatch.setattr(module, 'qa_lock', asyncio.Lock())
    task, queue, sent = asgi_call({'question': 'Synthetic', 'ticker': 'AAPL'})
    try:
        await asyncio.wait_for(asyncio.gather(*(e.wait() for e in started)), .6)
        assert module.qa_lock.locked()
        await queue.put({'type': 'http.disconnect'})
        await asyncio.wait_for(task, 1)
        assert sorted(closed) == [0, 1, 2] and not module.qa_lock.locked()
        assert len(service.llm.inputs) == 1
    finally:
        if not task.done(): task.cancel(); await asyncio.gather(task, return_exceptions=True)
