"""Experimental stream reconstruction; synthetic SSE only, never a provider call."""
import asyncio
import copy
import importlib.util
import json
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from httpx_sse import EventSource


def load():
    path = Path(__file__).parents[1] / 'scripts/flash_stream_transport.py'
    spec = importlib.util.spec_from_file_location('flash_stream_transport', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


USAGE = {'prompt_tokens':12, 'completion_tokens':3, 'total_tokens':15,
         'prompt_cache_hit_tokens':8, 'prompt_cache_miss_tokens':4}


def chunk(content=None, finish=None, usage=None, **delta):
    if content is not None:
        delta['content'] = content
    return {'model':'deepseek-flash', 'choices':[{'index':0, 'delta':delta,
            'finish_reason':finish}], 'usage':usage}


def complete():
    return [chunk('{"摘要":"'), chunk('合成"}'), chunk(finish='stop', usage=USAGE), '[DONE]']


async def events(rows):
    for row in rows:
        yield SimpleNamespace(data=row if isinstance(row, str) else json.dumps(row, ensure_ascii=False))


@pytest.mark.asyncio
@pytest.mark.parametrize('usage_only', [False, True])
async def test_reconstructs_both_final_usage_shapes_without_mutation(usage_only):
    module = load()
    rows = complete()
    if usage_only:
        rows[-2]['usage'] = None
        rows.insert(-1, {'choices':[], 'usage':USAGE})
    before = copy.deepcopy(rows)
    body, metrics = await module.collect_chat_stream(events(rows), started_at=time.monotonic())
    assert body['choices'][0]['message']['content'] == '{"摘要":"合成"}'
    assert body['choices'][0]['finish_reason'] == 'stop' and body['usage'] == USAGE
    assert body['model'] == 'deepseek-flash'
    assert metrics['first_content_ms'] >= 0 and metrics['content_deltas'] == 2
    assert metrics['content_chars'] == len('{"摘要":"合成"}')
    assert rows == before


@pytest.mark.asyncio
async def test_role_empty_content_and_keepalive_do_not_become_first_content():
    module = load()
    async def delayed():
        yield SimpleNamespace(data=json.dumps(chunk(role='assistant')))
        yield SimpleNamespace(data=json.dumps(chunk('')))
        await asyncio.sleep(.015)
        async for event in events(complete()):
            yield event
    _, metrics = await module.collect_chat_stream(delayed(), started_at=time.monotonic())
    assert metrics['first_content_ms'] >= 10 and metrics['content_deltas'] == 2


BAD = [
    ('missing_done', complete()[:-1]),
    ('missing_finish', [chunk('{}'), '[DONE]']),
    ('length_finish', [chunk('{}', finish='length', usage=USAGE), '[DONE]']),
    ('invalid_json', ['raw-private-invalid-body', '[DONE]']),
    ('provider_error', [{'error':{'message':'raw-private-error'}}, '[DONE]']),
    ('multiple_choices', [{'choices':[{'index':0}, {'index':1}]}, '[DONE]']),
    ('wrong_index', [{'choices':[{'index':1, 'delta':{'content':'x'}}]}, '[DONE]']),
    ('boolean_index', [{'choices':[{'index':True, 'delta':{'content':'x'}}]}, '[DONE]']),
    ('wrong_content_type', [chunk(42), '[DONE]']),
    ('reasoning', [chunk(reasoning_content='raw-private-reasoning'), '[DONE]']),
    ('tool_calls', [chunk(tool_calls=[{'function':{'name':'private-tool'}}]), '[DONE]']),
    ('post_finish_content', [chunk('{}', finish='stop', usage=USAGE), chunk('x'), '[DONE]']),
    ('post_done_content', complete() + [chunk('x')]),
    ('empty_response', [chunk(finish='stop', usage=USAGE), '[DONE]']),
    ('non_object', ['[]', '[DONE]']),
    ('wrong_usage_type', [chunk('{}', finish='stop', usage='bad'), '[DONE]']),
]


@pytest.mark.asyncio
@pytest.mark.parametrize('name,rows', BAD)
async def test_malformed_streams_rejected_without_echo(name, rows):
    module = load()
    with pytest.raises(module.StreamContractError) as error:
        await module.collect_chat_stream(events(rows))
    assert 'raw-private' not in str(error.value) and 'private-tool' not in str(error.value)


@pytest.mark.asyncio
async def test_size_bound_rejects_without_returning_partial_content():
    module = load()
    with pytest.raises(module.StreamContractError):
        await module.collect_chat_stream(events(complete()), max_chars=3)


@pytest.mark.asyncio
async def test_usage_whitelist_and_known_integer_values_only():
    module = load()
    rows = complete()
    rows[-2]['usage'] = {**USAGE, 'secret':'must-not-keep', 'invalid':True}
    body, _ = await module.collect_chat_stream(events(rows))
    assert body['usage'] == USAGE


@pytest.mark.asyncio
async def test_consumer_cancellation_propagates():
    module = load()
    entered = asyncio.Event()
    async def blocked():
        yield SimpleNamespace(data=json.dumps(chunk('{')))
        entered.set()
        await asyncio.Event().wait()
    task = asyncio.create_task(module.collect_chat_stream(blocked()))
    await asyncio.wait_for(entered.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_real_httpx_sse_decoder_handles_split_utf8_comments_and_multiline_data():
    module = load()
    raw = b': keepalive\r\n\r\n' + ''.join('data: '+json.dumps(row, ensure_ascii=False)+'\r\n\r\n' if isinstance(row, dict) else 'data: '+row+'\r\n\r\n' for row in complete()).encode()
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            for i in range(0, len(raw), 7):
                yield raw[i:i+7]
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request:httpx.Response(200, headers={'content-type':'text/event-stream'}, stream=Body())), trust_env=False) as client:
        async with client.stream('POST', 'https://fixture.invalid/stream') as response:
            body, _ = await module.collect_chat_stream(EventSource(response).aiter_sse())
    assert json.loads(body['choices'][0]['message']['content']) == {'摘要':'合成'}
