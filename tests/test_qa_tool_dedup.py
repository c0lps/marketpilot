"""QA tool batches retain protocol replies without repeating identical reads.

Every adapter and model is a local fake; no store, keys or network is created.
"""
import asyncio
import copy
import json
from collections import Counter

import pytest

from marketpilot.service import Service


NAMES = ('get_quote', 'get_price_history', 'get_news_sentiment', 'get_money_flow',
         'get_unusual_activity', 'get_insider_trades', 'run_strategy_signals')
ATTRS = ('quote', 'history', 'sentiment', 'flow', 'options', 'filings', 'signals')
ANSWER = {'answer': 'Synthetic answer', 'facts': [], 'inferences': [], 'limitations': []}


def call(identifier, name='get_price_history', symbol='AAPL'):
    args = {} if symbol is None else {'ticker': symbol}
    return {'id': identifier, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}


class FakeLLM:
    def __init__(self, rounds):
        self.rounds = list(rounds)
        self.inputs = []

    async def complete(self, messages, tools=None):
        self.inputs.append(copy.deepcopy(messages))
        if tools is None:
            return {'role': 'assistant', 'content': json.dumps(ANSWER)}
        calls = self.rounds.pop(0) if self.rounds else []
        return {'role': 'assistant', 'content': None, 'tool_calls': calls}


def harness(rounds):
    service = Service.__new__(Service)
    service.llm = FakeLLM(rounds)
    reads = []
    originals = []
    for name, attr in zip(NAMES, ATTRS):
        async def read(symbol, name=name):
            reads.append((name, symbol))
            result = {'status': 'stale', 'source': 'synthetic ' + name,
                      'timestamp': '2026-10-20T20:00:00Z', 'delay': 'historical fixture',
                      'data': {'ticker': symbol, 'sequence': len(reads)}}
            if name == 'get_price_history':
                result['data'].update(bars=list(range(45)),
                                      indicators={'latest': {'rsi': 41}, 'full': [1, 2]})
            originals.append(result)
            return result
        setattr(service, attr, read)
    return service, reads, originals


def replies(service):
    return [m for m in service.llm.inputs[-1] if m['role'] == 'tool']


@pytest.mark.asyncio
async def test_same_batch_normalized_duplicates_read_once_reply_to_every_id():
    service, reads, originals = harness([[call('a', symbol=' aapl '), call('b'), call('c', symbol=None)]])
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok'
    assert reads == [('get_quote', 'AAPL'), ('get_price_history', 'AAPL')]
    assert len(result['data']['evidence']) == 2
    messages = replies(service)
    assert [m['tool_call_id'] for m in messages] == ['a', 'b', 'c']
    assert len({m['content'] for m in messages}) == 1
    compact = json.loads(messages[0]['content'])
    assert compact['data']['bars'] == list(range(15, 45))
    assert compact['data']['indicators'] == {'rsi': 41}
    assert compact['timestamp'] == originals[1]['timestamp']
    assert compact['status'] == 'stale'
    assert len(originals[1]['data']['bars']) == 45
    assert originals[1]['data']['indicators']['full'] == [1, 2]


@pytest.mark.asyncio
async def test_different_targets_and_tools_are_independent():
    service, reads, _ = harness([[call('a'), call('b', symbol='MSFT'), call('c', 'get_news_sentiment')]])
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok'
    assert reads == [('get_quote', 'AAPL'), ('get_price_history', 'AAPL'),
                     ('get_price_history', 'MSFT'), ('get_news_sentiment', 'AAPL')]
    assert len(result['data']['evidence']) == 4


@pytest.mark.asyncio
async def test_later_model_rounds_refresh_and_initial_quote_is_not_a_batch_cache():
    service, reads, _ = harness([[call('a', 'get_quote'), call('b', 'get_quote')],
                                 [call('c', 'get_quote')]])
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok'
    assert reads == [('get_quote', 'AAPL')] * 3
    data = [json.loads(m['content'])['data']['sequence'] for m in replies(service)]
    assert data == [2, 2, 3]
    assert len(result['data']['evidence']) == 3


@pytest.mark.asyncio
async def test_duplicates_do_not_starve_following_distinct_evidence():
    calls = [call(str(i)) for i in range(12)] + [call('news', 'get_news_sentiment')]
    service, reads, _ = harness([calls])
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok'
    assert reads == [('get_quote', 'AAPL'), ('get_price_history', 'AAPL'), ('get_news_sentiment', 'AAPL')]
    assert len(result['data']['evidence']) == 3
    assert json.loads(replies(service)[-1]['content'])['source'] == 'synthetic get_news_sentiment'


@pytest.mark.asyncio
async def test_cache_hit_at_cap_replies_with_original_but_new_read_is_denied():
    calls = [call(str(i), symbol='T' + str(i)) for i in range(11)]
    calls += [call('again', symbol='T0'), call('over', 'get_news_sentiment')]
    service, reads, _ = harness([calls])
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok'
    assert len(reads) == 12
    messages = replies(service)
    assert messages[0]['content'] == messages[-2]['content']
    assert json.loads(messages[-1]['content']) == {'status': 'forbidden_or_budget_exhausted'}


@pytest.mark.asyncio
async def test_unavailable_result_reused_only_in_same_batch():
    service, reads, _ = harness([[call('a'), call('b')], [call('c')]])
    attempts = []
    async def unavailable(symbol):
        attempts.append(symbol)
        return {'status': 'unavailable', 'source': 'synthetic', 'data': {'reason': 'offline'}}
    service.history = unavailable
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok' and attempts == ['AAPL', 'AAPL']
    assert len(result['data']['evidence']) == 3
    assert all(json.loads(m['content'])['status'] == 'unavailable' for m in replies(service))


@pytest.mark.asyncio
async def test_separate_questions_do_not_share_cached_reads():
    service, reads, _ = harness([[call('a'), call('b')]])
    await service.qa('First synthetic', 'AAPL')
    service.llm = FakeLLM([[call('c'), call('d')]])
    await service.qa('Second synthetic', 'AAPL')
    assert Counter(reads) == {('get_quote', 'AAPL'): 2, ('get_price_history', 'AAPL'): 2}


@pytest.mark.asyncio
async def test_large_results_keep_existing_truncation_and_all_protocol_replies():
    service, _, _ = harness([[call('a', 'get_news_sentiment'), call('b', 'get_news_sentiment')]])
    original = {'status': 'stale', 'source': 'synthetic', 'data': {'text': 'x' * 25000}}
    async def large(symbol):
        return original
    service.sentiment = large
    result = await service.qa('Synthetic', 'AAPL')
    messages = replies(service)
    assert result['status'] == 'ok' and len(result['data']['evidence']) == 2
    assert messages[0]['content'] == messages[1]['content']
    assert json.loads(messages[0]['content']) == {
        'status': 'truncated', 'source': 'synthetic', 'data': str(original['data'])[:18000]}
    assert len(original['data']['text']) == 25000


@pytest.mark.asyncio
async def test_unknown_tools_stay_denied_and_tool_exceptions_keep_unavailable_envelope():
    service, reads, _ = harness([[call('a', 'forbidden'), call('b', 'forbidden')]])
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'ok' and reads == [('get_quote', 'AAPL')]
    assert [json.loads(m['content']) for m in replies(service)] == [
        {'status': 'forbidden_or_budget_exhausted'}] * 2
    service.llm = FakeLLM([[call('broken'), call('later', 'get_news_sentiment')]])
    async def broken(symbol):
        raise RuntimeError('local fake')
    service.history = broken
    result = await service.qa('Synthetic', 'AAPL')
    assert result['status'] == 'unavailable' and result['data']['reason'] == 'RuntimeError'
    assert len(service.llm.inputs) == 1
    # Independent reads may start together before a sibling's failure is seen.
    # The failed batch must not proceed to another model round.
    assert reads.count(('get_quote', 'AAPL')) == 2
    assert reads.count(('get_news_sentiment', 'AAPL')) <= 1


@pytest.mark.asyncio
async def test_cancellation_during_read_propagates_without_later_model_calls():
    service, _, _ = harness([[call('a'), call('b')]])
    entered = asyncio.Event()
    closed = asyncio.Event()
    async def blocked(symbol):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()
    service.history = blocked
    task = asyncio.create_task(service.qa('Synthetic', 'AAPL'))
    await asyncio.wait_for(entered.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set() and len(service.llm.inputs) == 1
