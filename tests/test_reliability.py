import asyncio,os
from datetime import datetime,timezone
import httpx,pytest
from marketpilot.analytics.indicators import indicators
from marketpilot.analytics.data_views import heatmap_view,options_view
from marketpilot.keyed_locks import KeyedLocks
from marketpilot.network import external_client
from marketpilot.storage import Store
from marketpilot.alerts import Alerts
from marketpilot.models import envelope

def test_missing_volume_invalidates_vwap_until_new_day():
    rows=[dict(time=1790950000+i*60,open=p,high=p,low=p,close=p,volume=v) for i,(p,v) in enumerate([(10,100),(100,None),(30,100)])]
    d=indicators(rows)
    assert d['latest']['vwap'] is None and len(d['series']['vwap'])==1
    assert d['latest']['volume_ratio'] is None and d['latest']['price_volume_divergence'] is None

def test_heatmap_thin_filters_keep_aggregate_integrity():
    rows=[dict(symbol=s,name=s,sector='Technology',sector_name='科技',industry='Software',industry_name='软件',market_cap=cap,change_pct=change) for s,cap,change in [('A',100,1),('B',300,-1)]]
    result=envelope({'rows':rows,'industries':[{'sector':'Technology','industry':'Software','name':'软件'}],'sectors':[{'id':'Technology','name':'科技'}]},'fixture')
    thin=heatmap_view(result)
    assert 'rows' not in thin['data'] and thin['data']['totals']['value']==400
    assert thin['data']['chart_data'][0]['change_pct']==-.5
    filtered=heatmap_view(result,view='stock',query='B')
    assert len(filtered['data']['list'])==1 and filtered['data']['totals']['count']==1
    assert result['data']['rows']==rows

def test_options_selected_expiry_does_not_mutate_source():
    contracts=[{'symbol':str(i),'expiration':day,'strike':strike} for i,(day,strike) in enumerate([('2026-10-09',230),('2026-10-09',235),('2026-10-16',235),('2026-10-16',500)])]
    full=envelope({'contracts':contracts,'expirations':['2026-10-09','2026-10-16'],'coverage':{'complete':True}},'fixture')
    view=options_view(full,'analysis','2026-10-09',235,234)
    assert len(view['data']['contracts'])==2 and len(full['data']['contracts'])==4
    assert view['data']['coverage']['complete']

@pytest.mark.asyncio
async def test_proxy_normalization_restores_environment(monkeypatch):
    monkeypatch.setenv('NO_PROXY','127.0.0.1,[::1]')
    c=external_client();await c.aclose()
    assert os.environ['NO_PROXY']=='127.0.0.1,[::1]'

@pytest.mark.asyncio
async def test_keyed_lock_does_not_release_waiter_early():
    locks=KeyedLocks();entered=asyncio.Event();release=asyncio.Event();values=[]
    async def first():
        async with locks.hold('shared'):entered.set();await release.wait();values.append(1)
    async def second():
        await entered.wait()
        async with locks.hold('shared'):values.append(2)
    a=asyncio.create_task(first());b=asyncio.create_task(second());await entered.wait();await asyncio.sleep(0)
    assert len(locks)==1;release.set();await asyncio.gather(a,b)
    assert values==[1,2] and len(locks)==0

@pytest.mark.asyncio
async def test_unknown_trade_age_never_triggers_price_alert(tmp_path):
    class Service:
        store=Store(tmp_path)
        async def quote(self,_):return envelope({'price':200},'fixture',age_seconds=None)
    service=Service();alerts=Alerts(service);alerts.add({'ticker':'NVDA','kind':'price_above','threshold':100})
    await alerts.check();await alerts.check()
    assert not alerts.events and '源成交时间' in alerts.rules()[0]['data_status']

def test_retention_archives_recoverable_public_data_only(tmp_path):
    store=Store(tmp_path)
    for i in range(3):store.save(str(i),'sentiment','NVDA',{'value':i})
    store.save('task','workspace_task','NVDA',{'result':'keep'})
    assert store.archive_excess('sentiment','NVDA',keep=1)==2
    assert len(store.history('sentiment','NVDA'))==1
    path=next((tmp_path/'archives').glob('*.gz'));assert store.restore_archive(path)==2
    assert len(store.history('sentiment','NVDA'))==3
    assert store.snapshot('task')=={'result':'keep'}

@pytest.mark.asyncio
async def test_http_500_retry_and_429_cooldown():
    from marketpilot.adapters.http import Http,SourceError
    source=Http();await source.client.aclose();calls=[]
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(500 if len(calls)==1 else 200,json={'ok':True})
    source.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False)
    assert (await source.get('https://fixture.example/retry')).status_code==200 and len(calls)==2
    await source.client.aclose()
    source.client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(429)),trust_env=False)
    with pytest.raises(SourceError):await source.get('https://fixture.example/rate')
    with pytest.raises(SourceError,match='source_backoff'):await source.get('https://fixture.example/rate')
    await source.close()

@pytest.mark.asyncio
async def test_legacy_research_uses_task_manager_and_busy_response(monkeypatch):
    from marketpilot import app as module
    from marketpilot.workspace import TaskBusy
    class Workspace:
        count=0
        async def start(self,kind,symbol,question):
            assert kind=='dexter' and symbol=='NVDA';self.count+=1
            if self.count>1:raise TaskBusy('busy')
            return {'id':'fixture','status':'queued'}
    monkeypatch.setattr(module,'workspace',Workspace())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver',trust_env=False) as client:
        response=await client.post('/api/research',json={'ticker':'NVDA','question':'fixture only'})
        assert response.status_code==202 and response.json()['id']=='fixture'
        assert (await client.post('/api/research',json={'ticker':'NVDA','question':'fixture only'})).status_code==409

@pytest.mark.asyncio
async def test_yahoo_quote_downloads_one_day_not_history_window():
    from marketpilot.adapters.market import MarketAdapter
    seen=[]
    class Http:
        async def get(self,url,**kwargs):
            seen.append(kwargs['params'])
            return httpx.Response(200,json={'chart':{'result':[{'timestamp':[1790971200],'indicators':{'quote':[{'open':[10],'high':[12],'low':[9],'close':[11],'volume':[100]}]},'meta':{'previousClose':10}}]}})
    quote=await MarketAdapter(Http()).quote('NVDA')
    assert seen[0]['range']=='1d' and quote['data']['price']==11

@pytest.mark.asyncio
async def test_invalid_bridge_json_is_400_not_500(monkeypatch):
    from marketpilot import app as module
    class Bridge:
        def check(self,_):pass
    class Service:vibe_bridge=Bridge()
    monkeypatch.setattr(module,'service',Service())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver',trust_env=False) as c:
        r=await c.post('/api/vibe-llm/v1/chat/completions',content='{bad-json')
        assert r.status_code==400

@pytest.mark.asyncio
async def test_legacy_favicon_path_redirects_to_svg():
    from marketpilot import app as module
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app),base_url='http://testserver',trust_env=False,follow_redirects=False) as c:
        r=await c.get('/favicon.ico')
        assert r.status_code==307 and r.headers['location']=='/favicon.svg'
