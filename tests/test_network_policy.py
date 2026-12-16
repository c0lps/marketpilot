"""Transport policy parity and environment isolation; no public upstream calls."""
import asyncio,os,ssl,threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.request import getproxies_environment
import httpx
import pytest
from marketpilot import network

PROXY_KEYS=('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY','http_proxy','https_proxy','all_proxy','no_proxy','REQUEST_METHOD')

@pytest.fixture(autouse=True)
def isolated_proxy_environment(monkeypatch):
    for key in PROXY_KEYS:monkeypatch.delenv(key,raising=False)
    monkeypatch.setattr(network,'getproxies',getproxies_environment,raising=False)


@pytest.mark.parametrize('kwargs',[{}, {'trust_env':False}])
def test_client_constructor_never_observes_temporarily_modified_environment(monkeypatch,kwargs):
    value='127.0.0.1,[::1]';monkeypatch.setenv('NO_PROXY',value);observed=[]
    def factory(**kwargs):observed.append(os.environ.get('NO_PROXY'));return SimpleNamespace()
    monkeypatch.setattr(network.httpx,'AsyncClient',factory)
    network.external_client(**kwargs)
    assert observed==[value] and os.environ['NO_PROXY']==value


@pytest.mark.parametrize('kwargs',[{}, {'trust_env':False}])
def test_concurrent_constructors_cannot_restore_another_threads_transient_value(monkeypatch,kwargs):
    value='127.0.0.1,[::1]';monkeypatch.setenv('NO_PROXY',value)
    entered=[threading.Event(),threading.Event()];release=[threading.Event(),threading.Event()];lock=threading.Lock();calls=[]
    def factory(**kwargs):
        with lock:index=len(calls);calls.append(os.environ['NO_PROXY'])
        entered[index].set();assert release[index].wait(3);return SimpleNamespace()
    monkeypatch.setattr(network.httpx,'AsyncClient',factory)
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first=pool.submit(network.external_client,**kwargs);assert entered[0].wait(2)
            second=pool.submit(network.external_client,**kwargs);assert entered[1].wait(2)
            release[0].set();first.result(2);release[1].set();second.result(2)
        finally:
            for event in release:event.set()
    assert os.environ['NO_PROXY']==value and calls==[value,value]


def test_external_change_during_construction_is_not_overwritten(monkeypatch):
    monkeypatch.setenv('NO_PROXY','[::1]')
    def factory(**kwargs):os.environ['NO_PROXY']='new-policy.example';return SimpleNamespace()
    monkeypatch.setattr(network.httpx,'AsyncClient',factory)
    network.external_client(trust_env=False)
    assert os.environ['NO_PROXY']=='new-policy.example'

@pytest.mark.asyncio
@pytest.mark.parametrize('no_proxy,url,direct',[
    ('[::1]','http://[::1]:8080/',True),('::1','https://[::1]/',True),
    ('[2001:db8::1]','https://[2001:db8::1]/',True),('127.0.0.1','http://127.0.0.1:8000/',True),
    ('localhost','https://localhost:8000/',True),('example.test','https://example.test/',True),
    ('example.test','https://sub.example.test/',True),('example.test','https://evilexample.test/',False),
    ('.example.test','https://sub.example.test/',True),('.example.test','https://example.test/',False),
    ('example.test:8443','https://example.test:8443/',True),('example.test:8443','https://example.test/',False),
    ('https://exact.test','https://exact.test/',True),('https://exact.test','http://exact.test/',False),
    ('anything,*','https://outside.test/',True),('','https://outside.test/',False),
])
async def test_default_proxy_and_no_proxy_routes(no_proxy,url,direct,monkeypatch):
    monkeypatch.setenv('HTTP_PROXY','http://http-proxy.test:3128');monkeypatch.setenv('HTTPS_PROXY','http://https-proxy.test:3129')
    monkeypatch.setenv('NO_PROXY',no_proxy)
    before={k:os.environ.get(k) for k in PROXY_KEYS}
    async with network.external_client() as client:
        chosen=client._transport_for_url(httpx.URL(url))
        assert (chosen is client._transport)==direct
        if not direct:assert chosen._pool._proxy_url.host==(b'https-proxy.test' if url.startswith('https:') else b'http-proxy.test')
    assert {k:os.environ.get(k) for k in PROXY_KEYS}==before

@pytest.mark.asyncio
async def test_lowercase_precedence_and_system_resolver_fallback(monkeypatch):
    monkeypatch.setenv('HTTPS_PROXY','http://upper.test:1');monkeypatch.setenv('https_proxy','http://lower.test:2')
    monkeypatch.setenv('NO_PROXY','upper.test');monkeypatch.setenv('no_proxy','lower.test')
    async with network.external_client() as client:
        assert client._transport_for_url(httpx.URL('https://lower.test')) is client._transport
        assert client._transport_for_url(httpx.URL('https://upper.test')) is not client._transport
        assert client._transport_for_url(httpx.URL('https://outside.test'))._pool._proxy_url.host==b'lower.test'
    # Platform proxy lookup must remain available, not replaced with an env-only implementation.
    monkeypatch.setattr(network,'getproxies',lambda:{'https':'platform-proxy.test:8080','no':'platform-direct.test'})
    async with network.external_client() as client:
        assert client._transport_for_url(httpx.URL('https://platform-direct.test')) is client._transport
        assert client._transport_for_url(httpx.URL('https://outside.test')) is not client._transport

@pytest.mark.asyncio
async def test_explicit_controls_keep_native_precedence(monkeypatch):
    monkeypatch.setenv('HTTPS_PROXY','http://env-proxy.test:3128');monkeypatch.setenv('NO_PROXY','*')
    transport=httpx.MockTransport(lambda r:httpx.Response(200))
    async with network.external_client(transport=transport) as client:
        assert client._transport_for_url(httpx.URL('https://outside.test')) is transport
    async with network.external_client(proxy='http://explicit.test:3128') as client:
        assert client._transport_for_url(httpx.URL('https://outside.test')) is not client._transport
    async with network.external_client(trust_env=False) as client:
        assert client._transport_for_url(httpx.URL('https://outside.test')) is client._transport

@pytest.mark.asyncio
async def test_caller_mounts_and_tls_context_are_preserved(monkeypatch):
    monkeypatch.setenv('HTTPS_PROXY','http://proxy.test:3128');monkeypatch.setenv('NO_PROXY','example.test')
    custom=httpx.MockTransport(lambda r:httpx.Response(200));mounts={'all://*example.test':custom};context=ssl.create_default_context()
    async with network.external_client(mounts=mounts,verify=context,timeout=2,follow_redirects=True,limits=httpx.Limits(max_connections=3)) as client:
        assert client._transport_for_url(httpx.URL('https://example.test')) is custom
        assert client._transport._pool._ssl_context is context
        proxy=client._transport_for_url(httpx.URL('https://outside.test'))
        assert proxy._pool._ssl_context is context
        assert client.timeout.read==2 and client.follow_redirects
    assert mounts=={'all://*example.test':custom}

@pytest.mark.asyncio
async def test_environment_ca_is_not_silently_disabled(tmp_path,monkeypatch):
    monkeypatch.setenv('SSL_CERT_FILE',str(tmp_path/'nonexistent.pem'))
    with pytest.raises(FileNotFoundError):network.external_client()
    async with network.external_client(trust_env=False):pass


@pytest.mark.asyncio
async def test_all_proxy_fallback_and_cgi_uppercase_policy(monkeypatch):
    monkeypatch.setenv('ALL_PROXY','http://fallback.test:8000')
    async with network.external_client() as client:
        assert client._transport_for_url(httpx.URL('https://outside.test'))._pool._proxy_url.host==b'fallback.test'
    monkeypatch.delenv('ALL_PROXY');monkeypatch.setenv('HTTP_PROXY','http://untrusted-upper.test:8000');monkeypatch.setenv('REQUEST_METHOD','GET')
    async with network.external_client() as client:
        assert client._transport_for_url(httpx.URL('http://outside.test')) is client._transport
    monkeypatch.setenv('http_proxy','http://explicit-lower.test:8000')
    async with network.external_client() as client:
        assert client._transport_for_url(httpx.URL('http://outside.test'))._pool._proxy_url.host==b'explicit-lower.test'

@pytest.mark.asyncio
async def test_real_loopback_proxy_routing_redirect_and_auth_boundary(monkeypatch):
    received=[];target={}
    async def origin(reader,writer):
        raw=await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'),2)
        received.append(('origin',b'proxy-authorization:' in raw.lower()))
        if b'/redirect ' in raw:
            writer.write(('HTTP/1.1 302 Found\r\nLocation: '+target['url']+'\r\nContent-Length: 0\r\nConnection: close\r\n\r\n').encode())
        else:
            body=b'{"route":"origin"}'
            writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: '+str(len(body)).encode()+b'\r\nConnection: close\r\n\r\n'+body)
        await writer.drain();writer.close();await writer.wait_closed()
    async def proxy(reader,writer):
        raw=await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'),2)
        received.append(('proxy',b'proxy-authorization:' in raw.lower()))
        assert raw.startswith(b'GET http://127.0.0.2:')
        body=b'{"route":"proxy"}'
        writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: '+str(len(body)).encode()+b'\r\nConnection: close\r\n\r\n'+body)
        await writer.drain();writer.close();await writer.wait_closed()
    origin_server=await asyncio.start_server(origin,'127.0.0.1',0)
    proxy_server=await asyncio.start_server(proxy,'127.0.0.1',0)
    origin_port=origin_server.sockets[0].getsockname()[1];proxy_port=proxy_server.sockets[0].getsockname()[1]
    target['url']=f'http://127.0.0.2:{origin_port}/proxied'
    monkeypatch.setenv('HTTP_PROXY',f'http://fixture-user:fixture-secret@127.0.0.1:{proxy_port}')
    monkeypatch.setenv('NO_PROXY','127.0.0.1,[::1]')
    before={k:os.environ.get(k) for k in PROXY_KEYS}
    try:
        async with network.external_client(follow_redirects=True,timeout=2) as client:
            assert (await client.get(f'http://127.0.0.1:{origin_port}/direct')).json()['route']=='origin'
            assert (await client.get(target['url'])).json()['route']=='proxy'
            assert (await client.get(f'http://127.0.0.1:{origin_port}/redirect')).json()['route']=='proxy'
        assert received==[('origin',False),('proxy',True),('origin',False),('proxy',True)]
        assert {k:os.environ.get(k) for k in PROXY_KEYS}==before
    finally:
        origin_server.close();proxy_server.close();await origin_server.wait_closed();await proxy_server.wait_closed()
