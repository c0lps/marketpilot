import asyncio
import json
from types import SimpleNamespace

import pytest
from marketpilot.models import envelope
from marketpilot.storage import Store
from marketpilot.workspace import Workspace, TaskBusy
from marketpilot.adapters.vibe import VibeAdapter


def workspace(tmp_path, monkeypatch):
    gate = asyncio.Event()
    async def quote(symbol): return envelope({'ticker': symbol, 'price': 100}, 'synthetic fixture', 'historical')
    async def history(symbol): return envelope({'bars': [], 'indicators': {'latest': {}}}, 'synthetic fixture', 'historical')
    async def research(symbol, question, context):
        await gate.wait()
        return envelope({'answer': 'Synthetic result, not market research'}, 'test fixture', 'historical')
    service = SimpleNamespace(store=Store(tmp_path), quote=quote, history=history,
                              vibe=SimpleNamespace(research=research, run=lambda *a: research(a[0], '', '')))
    w = Workspace(service)
    monkeypatch.setattr(w, 'integrations', lambda: {'vibe': {'available': True}, 'dexter': {'available': True}})
    return w, gate


@pytest.mark.asyncio
async def test_cancel_releases_engine_and_persists_result(tmp_path, monkeypatch):
    w, gate = workspace(tmp_path, monkeypatch)
    first = await w.start('vibe', 'NVDA', 'test')
    with pytest.raises(TaskBusy): await w.start('backtest', 'MSFT')
    stopped = await w.cancel(first['id'])
    assert stopped['status'] == 'cancelled'
    assert (await w.get(first['id']))['finished_at']
    gate.set()
    second = await w.start('vibe', 'MSFT', 'test')
    await w.workers[second['id']]
    result = await w.get(second['id'])
    assert result['status'] == 'completed' and result['ticker'] == 'MSFT'
    assert 'result' not in w.list()[0]
    restored = Workspace(w.service)
    await restored.restore()
    assert (await restored.get(second['id']))['result']['source'] == 'test fixture'
    await w.close()


@pytest.mark.asyncio
async def test_restart_marks_running_task_interrupted(tmp_path, monkeypatch):
    w, _ = workspace(tmp_path, monkeypatch)
    job = {'id': 'interrupted-fixture', 'kind': 'vibe', 'engine': 'vibe', 'ticker': 'NVDA',
           'status': 'running', 'created_at': '2026-01-01T00:00:00+00:00', 'question': 'fixture'}
    w.service.store.save(job['id'], 'workspace_task', 'NVDA', job)
    await w.restore()
    assert (await w.get(job['id']))['status'] == 'interrupted'
    assert not w.workers


@pytest.mark.asyncio
async def test_stop_before_worker_runs_cannot_leave_engine_busy(tmp_path, monkeypatch):
    w, _ = workspace(tmp_path, monkeypatch)
    called = []
    async def never_start(job):
        called.append(True)
        await asyncio.Event().wait()
    monkeypatch.setattr(w, 'execute', never_start)
    created = await w.start('vibe', 'NVDA', 'test')
    await w.cancel(created['id'])
    assert (await w.get(created['id']))['status'] == 'cancelled'
    await w.close()


def test_run_report_never_exposes_reasoning_or_tool_arguments(tmp_path, monkeypatch):
    root = tmp_path/'runs'; run = root/'fixture_run'; (run/'artifacts').mkdir(parents=True)
    (run/'req.json').write_text(json.dumps({'prompt': 'fixture'}))
    (run/'config.json').write_text(json.dumps({'codes': ['NVDA.US'], 'api_key': 'do-not-expose'}))
    (run/'artifacts/metrics.csv').write_text('sharpe,annual_return\n1.0,0.1\n')
    trace = tmp_path/'sessions/run-fixture_run'; trace.mkdir(parents=True)
    (trace/'trace.jsonl').write_text('\n'.join(json.dumps(e) for e in [
        {'type': 'start', 'prompt': 'fixture'},
        {'type': 'thinking', 'content': 'private reasoning must not be exposed'},
        {'type': 'tool_result', 'tool': 'fixture_tool', 'status': 'ok', 'args': {'secret': 'do-not-expose'}},
        {'type': 'answer', 'content': 'Final fixture answer'},
    ]))
    adapter = VibeAdapter(None); monkeypatch.setattr(adapter, 'run_roots', lambda: [root])
    result = adapter.local_detail('fixture_run')
    assert result['answer'] == 'Final fixture answer'
    assert result['metrics']['sharpe'] == 1.0
    assert 'do-not-expose' not in json.dumps(result)
    assert 'private reasoning' not in json.dumps(result)
    assert adapter.local_detail('../fixture_run') is None

@pytest.mark.asyncio
async def test_finbert_worker_failure_preserves_news_and_credentials_boundary(monkeypatch):
    from marketpilot.analytics.sentiment import FinBert
    from marketpilot.analytics import sentiment
    class Writer:
        def write(self, raw): pass
        async def drain(self): pass
    class Reader:
        async def readline(self): return b''
    class Worker:
        returncode=None
        stdin=Writer()
        stdout=Reader()
        def terminate(self):self.returncode=-11
        async def wait(self):return self.returncode
    calls=[]
    async def spawn(*args,**kwargs):calls.append(kwargs);return Worker()
    monkeypatch.setattr(sentiment.asyncio,'create_subprocess_exec',spawn)
    monkeypatch.setattr(sentiment,'setting',lambda name,default='':default)
    scorer=FinBert();items=[{'id':'fixture','title':'Synthetic headline','url':'https://example.org'}]
    result=await scorer.score(items)
    assert result['status']=='unavailable' and result['items']==items and result['score'] is None
    assert scorer.worker is None
    assert 'DEEPSEEK_API_KEY' not in calls[0]['env']
    assert 'ALPACA_API_KEY' not in calls[0]['env']

@pytest.mark.asyncio
async def test_bridge_preserves_reasoning_and_keeps_sessions_isolated():
    from marketpilot.adapters.vibe_llm_bridge import VibeLLMBridge
    from fastapi import HTTPException
    bridge=VibeLLMBridge();one=bridge.acquire();two=bridge.acquire()
    message={'role':'assistant','content':None,'tool_calls':[{'id':'fixture_call','function':{'name':'fixture_tool','arguments':'{}'}}]}
    bridge.remember(one,{**message,'reasoning_content':'Synthetic reasoning fixture'})
    payload={'model':'deepseek-v4-pro','thinking':{'type':'enabled'},'messages':[message]}
    repaired=bridge.repair(one,payload)
    assert repaired['messages'][0]['reasoning_content']=='Synthetic reasoning fixture'
    assert 'reasoning_content' not in payload['messages'][0]
    assert repaired['thinking']==payload['thinking'] and repaired['model']==payload['model']
    assert 'reasoning_content' not in bridge.repair(two,payload)['messages'][0]
    bridge.release(one)
    with pytest.raises(HTTPException):bridge.check('Bearer '+one)
    await bridge.close()

@pytest.mark.asyncio
async def test_stream_bridge_replays_split_reasoning_for_tool_round(monkeypatch):
    import httpx
    from marketpilot.adapters import vibe_llm_bridge as module
    monkeypatch.setattr(module,'llm_config',lambda:{'key':'fixture-provider-key','base':'https://example.test/v1','model':'deepseek-v4-pro'})
    bridge=module.VibeLLMBridge();await bridge.client.aclose()
    chunks=[{'choices':[{'index':0,'delta':{'reasoning_content':'Synthetic '}}]},
            {'choices':[{'index':0,'delta':{'reasoning_content':'reasoning','tool_calls':[{'index':0,'id':'fixture_call','function':{'name':'fixture_tool','arguments':'{}'}}]}}]},
            {'choices':[{'index':0,'delta':{},'finish_reason':'tool_calls'}]}]
    stream=''.join('data: '+json.dumps(c)+'\n\n' for c in chunks)+'data: [DONE]\n\n'
    bridge.client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=stream,headers={'Content-Type':'text/event-stream'})))
    token=bridge.acquire();response=await bridge.completions('Bearer '+token,{'model':'deepseek-v4-pro','stream':True,'messages':[]})
    body=b''.join([part async for part in response.body_iterator])
    assert b'[DONE]' in body
    payload=bridge.repair(token,{'messages':[{'role':'assistant','content':'','tool_calls':[{'id':'fixture_call'}]}]})
    assert payload['messages'][0]['reasoning_content']=='Synthetic reasoning'
    assert bridge.stats(token)['repaired_messages']==1
    await bridge.close()

@pytest.mark.asyncio
async def test_jev_adapter_uses_only_mcp_role_and_keeps_demo(tmp_path,monkeypatch):
    import httpx
    from fastapi import HTTPException
    from marketpilot.adapters import local_apps as module
    (tmp_path/'jev/data').mkdir(parents=True)
    (tmp_path/'jev/data/tokens.json').write_text(json.dumps({'admin':'fixture-admin-secret','mcp':'fixture-mcp-role'}))
    monkeypatch.setattr(module,'TOOLS',tmp_path)
    app=module.LocalApps();await app.client.aclose();calls=[]
    def respond(request):
        calls.append(request)
        assert request.headers['authorization']=='Bearer fixture-mcp-role'
        return httpx.Response(200,json={'id':'fixture'})
    app.client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
    result=await app.create({'mode':'demo','name':'fixture','rows':['one'],'questions':{}})
    assert result['id']=='fixture' and json.loads(calls[0].content)['mode']=='demo'
    with pytest.raises(HTTPException):await app.create({'mode':'live'})
    assert len(calls)==1
    with pytest.raises(HTTPException):app.id('../provider.key')
    await app.close()

@pytest.mark.asyncio
async def test_jev_real_mode_run_cannot_be_resumed_by_unified_demo_ui(tmp_path,monkeypatch):
    import httpx
    from fastapi import HTTPException
    from marketpilot.adapters import local_apps as module
    (tmp_path/'jev/data').mkdir(parents=True)
    (tmp_path/'jev/data/tokens.json').write_text(json.dumps({'mcp':'fixture-mcp-role'}));monkeypatch.setattr(module,'TOOLS',tmp_path)
    app=module.LocalApps();await app.client.aclose();calls=[]
    def respond(request):calls.append(request);return httpx.Response(200,json={'mode':'live'})
    app.client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
    with pytest.raises(HTTPException):await app.control('fixture','resume')
    assert len(calls)==1 and calls[0].method=='GET'
    await app.close()
