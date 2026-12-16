from fastapi.testclient import TestClient
from marketpilot import app as module
from marketpilot.service import Service
from marketpilot.storage import Store
from marketpilot.models import envelope

def test_api_websocket_and_origin_controls(tmp_path,monkeypatch):
    class TestService(Service):
        def __init__(self):super().__init__(Store(tmp_path))
        async def quote(self,symbol):return envelope({'ticker':symbol,'price':100},'synthetic fixture','historical')
    monkeypatch.setattr(module,'Service',TestService)
    with TestClient(module.app) as c:
        q=c.get('/api/quote/NVDA');assert q.status_code==200 and q.json()['source']=='synthetic fixture'
        with c.websocket_connect('/ws') as ws:
            ws.send_json({'type':'ping'});assert ws.receive_json()['type']=='pong'
        assert c.post('/api/ask',headers={'Origin':'https://untrusted.example'},json={'question':'x'}).status_code==403
        assert c.get('/api/health',headers={'Host':'untrusted.example'}).status_code==400
        result=c.post('/api/alerts',json={'ticker':'NVDA','kind':'price_above','threshold':110});assert result.status_code==200
        id=result.json()['id'];assert c.delete('/api/alerts/'+id).status_code==200
