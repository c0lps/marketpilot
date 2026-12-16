"""Real localhost HTTP/1.1 evidence for the direct LLM client's idle keepalive.

Only local sockets and a synthetic key are used: no provider traffic, no paid
model, no production store. The 60s value is a client-side idle cap only; an
upstream peer may still close early (covered by the explicit close case).
"""
import asyncio,json
from types import SimpleNamespace
import httpx
import pytest
from marketpilot import network
from marketpilot.adapters import llm as module

KEY='fixture-local-key'
RESPONSE={'usage':{'prompt_tokens':2,'completion_tokens':1,'total_tokens':3},'choices':[{'message':{'content':'{}'}}]}


@pytest.mark.asyncio
async def test_client_stays_lazy_reuses_one_pool_and_extends_only_idle_expiry(monkeypatch):
    created=[];clients=[]
    class Client:
        closed=False
        async def post(self,*a,**k):
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:RESPONSE)
        async def aclose(self):self.closed=True
    def factory(**kwargs):
        created.append(kwargs);clients.append(Client());return clients[-1]
    monkeypatch.setattr(module,'external_client',factory)
    monkeypatch.setattr(module,'llm_config',lambda:{'key':KEY,'model':'deepseek-v4-pro','base':'https://api.deepseek.com/v1'})
    llm=module.LLM()
    assert created==[] and clients==[]
    await llm.complete([],purpose='news_impact')
    await llm.complete([],purpose='news_deep')
    assert len(created)==1 and len(clients)==1
    limits=created[0]['limits']
    assert (limits.max_connections,limits.max_keepalive_connections)==(100,20)
    assert limits.keepalive_expiry==module.MODEL_KEEPALIVE_SECONDS==60.0
    # The stock HTTPX default stays untouched; only this pool's idle window moved.
    assert httpx.Limits().keepalive_expiry<module.MODEL_KEEPALIVE_SECONDS
    await llm.close();assert clients[0].closed


async def local_server(force_close):
    """A minimal real HTTP/1.1 server that records every TCP connection."""
    connections=[];requests=[]
    async def handle(reader,writer):
        connections.append(writer)
        try:
            while True:
                head=(await reader.readuntil(b'\r\n\r\n')).decode('latin-1')
                lines=head.split('\r\n')
                method,path,_version=lines[0].split(' ',2)
                headers={}
                for line in lines[1:]:
                    if ':' in line:
                        name,value=line.split(':',1);headers[name.strip().lower()]=value.strip()
                body=b''
                if int(headers.get('content-length') or 0):body=await reader.readexactly(int(headers['content-length']))
                requests.append({'method':method,'path':path,'headers':headers,'body':body})
                payload=json.dumps(RESPONSE).encode()
                connection=b'close' if force_close else b'keep-alive'
                writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: '
                             +str(len(payload)).encode()+b'\r\nConnection: '+connection+b'\r\n\r\n'+payload)
                await writer.drain()
                if force_close:break
        except (asyncio.IncompleteReadError,asyncio.LimitOverrunError,ConnectionResetError):pass
        finally:
            try:writer.close();await writer.wait_closed()
            except Exception:pass
    server=await asyncio.start_server(handle,'127.0.0.1',0)
    return server,server.sockets[0].getsockname()[1],connections,requests


async def driven_run(monkeypatch,force_close,gap):
    server,port,connections,requests=await local_server(force_close)
    monkeypatch.setattr(module,'llm_config',lambda:{'key':KEY,'model':'deepseek-flash','base':f'http://127.0.0.1:{port}'})
    # The factory wraps the real routing helper, so the real HTTPX pool decides.
    def factory(**kwargs):return network.external_client(trust_env=False,**kwargs)
    monkeypatch.setattr(module,'external_client',factory)
    llm=module.LLM()
    replies=[]
    try:
        replies.append(await llm.complete([{'role':'user','content':'first'}],purpose='news_impact',timeout=5))
        await asyncio.sleep(gap)
        replies.append(await llm.complete([{'role':'user','content':'second'}],purpose='news_impact',timeout=5))
    finally:
        await llm.close();server.close();await server.wait_closed()
    return connections,requests,replies


@pytest.mark.asyncio
async def test_two_requests_6_2s_apart_use_one_real_tcp_connection(monkeypatch):
    connections,requests,replies=await driven_run(monkeypatch,False,6.2)
    assert len(connections)==1 and len(requests)==2
    assert [r['method'] for r in requests]==['POST','POST']
    assert [r['path'] for r in requests]==['/chat/completions','/chat/completions']
    assert [r['headers'].get('authorization') for r in requests]==['Bearer '+KEY]*2
    bodies=[json.loads(r['body']) for r in requests]
    assert [b['model'] for b in bodies]==['deepseek-flash','deepseek-flash']
    assert [b['messages'][0]['content'] for b in bodies]==['first','second']
    assert all(b['max_tokens']>=256 for b in bodies)
    assert [r['content'] for r in replies]==['{}','{}']


@pytest.mark.asyncio
async def test_server_connection_close_opens_a_second_connection_without_retry(monkeypatch):
    connections,requests,replies=await driven_run(monkeypatch,True,0.1)
    # An upstream close is respected: a fresh connection, still exactly one
    # HTTP request per complete() call and no hidden automatic retry.
    assert len(connections)==2 and len(requests)==2
    assert [r['headers'].get('authorization') for r in requests]==['Bearer '+KEY]*2
    assert [r['content'] for r in replies]==['{}','{}']
