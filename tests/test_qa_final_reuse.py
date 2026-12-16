"""Reuse a finished structured QA answer; local models/HTTP only."""
import copy
import json

import httpx
import pytest

from marketpilot.adapters import llm as llm_module
from marketpilot.models import ResearchAnswer
from marketpilot.storage import Store
from test_llm_http_timing import Budget
from test_qa_tool_dedup import ANSWER, call, harness


def assistant(content=None, calls=None):
    return {'role': 'assistant', 'content': content,
            **({'tool_calls': calls} if calls is not None else {})}


class Model:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def complete(self, messages, tools=None):
        self.calls.append({'messages': copy.deepcopy(messages), 'tools': tools})
        return copy.deepcopy(self.responses.pop(0)) if self.responses else assistant(json.dumps(ANSWER))


class SingleReservationBudget(Budget):
    def reserve(self, *args):
        if self.reserves: raise ValueError('Synthetic budget would reject a redundant second call')
        return super().reserve(*args)


def qa(responses):
    service, reads, _ = harness([])
    service.llm = Model(responses)
    return service, reads


@pytest.mark.asyncio
async def test_valid_answer_from_first_round_needs_only_one_model_call():
    service, reads = qa([assistant(json.dumps(ANSWER))])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'ok' and len(service.llm.calls) == 1
    assert reads == [('get_quote', 'AAPL')]
    assert result['data']['answer']['facts'] == ANSWER['facts']
    assert result['data']['answer']['answer'].endswith(ANSWER['answer'])
    first = service.llm.calls[0]['messages']
    assert any(m['role'] == 'user' and '2026-10-20T20:00:00Z' in m['content'] for m in first)
    system = next(m['content'] for m in first if m['role'] == 'system')
    assert '不要 Markdown 代码块' in system and '必须明确源数据日期与当前日期' in system
    assert '延迟未验证不能称实时' in system
    assert '仍需证据时应继续按需调用工具' in system and '没有待执行工具时' in system
    assert json.dumps(ResearchAnswer.model_json_schema()) in system


@pytest.mark.asyncio
async def test_valid_answer_after_tools_keeps_all_evidence_without_a_rewrite_call():
    service, reads = qa([assistant(calls=[call('history')]), assistant(json.dumps(ANSWER))])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'ok' and len(service.llm.calls) == 2
    assert reads == [('get_quote', 'AAPL'), ('get_price_history', 'AAPL')]
    assert [e['tool'] for e in result['data']['evidence']] == ['get_quote', 'get_price_history']
    tool_messages = [m for m in service.llm.calls[-1]['messages'] if m['role'] == 'tool']
    assert [m['tool_call_id'] for m in tool_messages] == ['history']
    assert json.loads(tool_messages[0]['content'])['status'] == 'stale'


@pytest.mark.asyncio
async def test_content_is_not_final_while_tool_calls_still_need_execution():
    service, reads = qa([assistant(json.dumps(ANSWER), [call('history')]), assistant(json.dumps(ANSWER))])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'ok' and len(service.llm.calls) == 2
    assert ('get_price_history', 'AAPL') in reads


@pytest.mark.asyncio
async def test_legacy_function_request_is_not_mistaken_for_a_finished_answer():
    message = assistant(json.dumps(ANSWER))
    message['function_call'] = {'name': 'legacy_unsupported', 'arguments': '{}'}
    service, reads = qa([message, assistant(json.dumps(ANSWER))])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'ok' and len(service.llm.calls) == 2
    assert reads == [('get_quote', 'AAPL')]


@pytest.mark.asyncio
@pytest.mark.parametrize('content', [None, '', 'plain text', '{}', '[]', '{bad json',
                                   '```json\n' + json.dumps(ANSWER) + '\n```',
                                   json.dumps({**ANSWER, 'facts': 'not an array'})])
async def test_unfinished_or_invalid_output_keeps_single_original_finalization(content):
    service, _ = qa([assistant(content), assistant(json.dumps(ANSWER))])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'ok' and len(service.llm.calls) == 2
    assert service.llm.calls[-1]['tools'] is None
    final_instruction = service.llm.calls[-1]['messages'][-1]['content']
    first_system = service.llm.calls[0]['messages'][0]['content']
    assert final_instruction in first_system


@pytest.mark.asyncio
async def test_exhausted_tool_rounds_still_require_final_structured_answer():
    service, reads = qa([assistant(calls=[call(str(i))]) for i in range(3)] + [assistant(json.dumps(ANSWER))])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'ok' and len(service.llm.calls) == 4
    assert sum(name == 'get_price_history' for name, _ in reads) == 3
    assert service.llm.calls[-1]['tools'] is None


@pytest.mark.asyncio
async def test_invalid_final_answer_is_not_retried_again():
    service, _ = qa([assistant('plain text'), assistant('{}')])
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'unavailable' and result['data']['reason'] == 'ValidationError'
    assert len(service.llm.calls) == 2


@pytest.mark.asyncio
async def test_failed_initial_quote_does_not_start_a_model_call():
    service, _ = qa([assistant(json.dumps(ANSWER))])
    async def fail(symbol): raise LookupError('synthetic source failure')
    service.quote = fail
    result = await service.qa('Synthetic question', 'AAPL')
    assert result['status'] == 'unavailable' and result['data']['reason'] == 'LookupError'
    assert service.llm.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('model', ['deepseek-flash', 'deepseek-v4-pro'])
@pytest.mark.parametrize('single_reservation', [False, True])
async def test_real_httpx_adapter_reserves_settles_and_records_once_for_valid_final(tmp_path, monkeypatch, model, single_reservation):
    monkeypatch.setattr(llm_module, 'llm_config', lambda: {
        'key': 'synthetic-key-never-log', 'model': model, 'base': 'https://fixture.invalid/v1'})
    requests = []
    async def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        return httpx.Response(200, json={'usage': {'prompt_tokens': 10, 'completion_tokens': 5,
            'total_tokens': 15}, 'choices': [{'message': assistant(json.dumps(ANSWER)), 'finish_reason': 'stop'}]})
    monkeypatch.setattr(llm_module, 'external_client', lambda **kwargs: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), trust_env=False, **kwargs))
    service, _, _ = harness([])
    store = Store(tmp_path); budget = SingleReservationBudget() if single_reservation else Budget()
    service.llm = llm_module.LLM(store, budget)
    try:
        result = await service.qa('Synthetic question', 'AAPL')
        assert result['status'] == 'ok'
        assert len(requests) == len(budget.reserves) == len(budget.settles) == 1
        records = store.llm_usage()
        assert len(records) == 1 and records[0]['status'] == 'ok'
        assert records[0]['model'] == requests[0]['model'] == model
        assert records[0]['purpose'] == 'research' and requests[0]['max_tokens'] == 1800
        assert 'tools' in requests[0] and requests[0]['thinking'] == {'type': 'disabled'}
    finally: await service.llm.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', [429, 503, 'read'])
async def test_provider_failure_stops_without_finalization_or_retry(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(llm_module, 'llm_config', lambda: {
        'key': 'synthetic-key-never-log', 'model': 'deepseek-flash', 'base': 'https://fixture.invalid/v1'})
    attempts = []
    async def handler(request):
        attempts.append(1)
        if failure == 'read': raise httpx.ReadError('synthetic failure')
        return httpx.Response(failure, json={'error': {'message': 'synthetic failure'}})
    monkeypatch.setattr(llm_module, 'external_client', lambda **kwargs: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), trust_env=False, **kwargs))
    service, _, _ = harness([])
    store = Store(tmp_path); budget = Budget(); service.llm = llm_module.LLM(store, budget)
    try:
        result = await service.qa('Synthetic question', 'AAPL')
        assert result['status'] == 'unavailable'
        assert result['data']['reason'] == ('ReadError' if failure == 'read' else 'HTTPStatusError')
        assert len(attempts) == len(budget.reserves) == len(budget.settles) == 1
        records = store.llm_usage()
        assert len(records) == 1 and records[0]['status'] == 'failed' and records[0]['usage'] is None
    finally: await service.llm.close()
