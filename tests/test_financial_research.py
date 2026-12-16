"""Financial context integration. Synthetic source amounts; no providers/models."""
import asyncio,copy,json
from pathlib import Path
from types import SimpleNamespace
import httpx,pytest
from marketpilot import app as app_module
from marketpilot import financial_research as fr
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store

METRICS=json.loads((Path(__file__).resolve().parents[1]/'workers/tradingview-history/financial_fields.json').read_text())['metrics']
IDS=[x['id'] for x in METRICS]


def source():
    def row(label,anchor,n):
        values={key:n*10+i for i,key in enumerate(IDS)}
        values.update(total_revenue=0,net_income=None,capital_expenditures=-20)
        return {'provider_period_label':label,'source_period_anchor':anchor,'values':values,'reported_period_end':None,'published_at':None,'filed_at':None}
    return {'source':fr.FINANCIAL_SOURCE,'status':'ok','timestamp':None,'retrieved_at':'2026-10-20T01:00:00+00:00','dataset_hash':'a'*64,
        'data':{'ticker':'AAPL','company_symbol':'NASDAQ:AAPL','instrument_type':'stock','applicability':'financial_reference',
        'amount_currency':'USD','quote_currency':'EUR','issuer_reporting_currency':None,'fx_rate':None,'fx_conversion_verified':False,
        'source_url':'https://www.tradingview.com/symbols/NASDAQ-AAPL/financials-overview/','metrics':copy.deepcopy(METRICS),
        'periods':{'FY':{'period_kind':'FY','rows':[row(str(y),f'{y}-09-30',y) for y in range(2022,2026)]},
        'FQ':{'period_kind':'FQ','rows':[row(f'{y}-Q{q}',f'{y}-{q*3:02d}-'+('31' if q in (1,4) else '30'),y+q) for y in (2024,2025) for q in range(1,5)]}},
        'limitations':list(fr.FINANCIAL_LIMITATIONS),'eligibility':{'point_in_time':False,'valuation':False}}}


def service(payload=None):
    calls=[]
    async def financials(symbol):calls.append(symbol);return copy.deepcopy(payload if payload is not None else source())
    return SimpleNamespace(financials=financials),calls


@pytest.mark.asyncio
async def test_fixed_selection_keeps_values_dates_units_and_separate_hashes():
    raw=source();s,calls=service(raw);r=await fr.financial_research_context(s,'aapl');assert r['status']=='ok' and calls==['AAPL']
    d=r['data'];assert d['periods']['FY']['rows']==raw['data']['periods']['FY']['rows'][-2:]
    assert d['periods']['FQ']['rows']==raw['data']['periods']['FQ']['rows'][-4:]
    assert len(d['metrics'])==9 and d['amount_currency']=='USD' and d['quote_currency']=='EUR'
    assert d['eligibility']=={'point_in_time':False,'valuation':False} and not d['fx_conversion_verified']
    assert r['source_dataset_hash']=='a'*64 and len(r['selection_hash'])==64 and r['selection_hash']!=r['source_dataset_hash']
    assert r['retrieved_at']==raw['retrieved_at'] and r['timestamp'] is None and r['prepared_at']!=r['retrieved_at']
    assert r['read_only'] and not r['llm_calls'] and not r['task_started'] and r['cache_may_update']
    assert r['selection']['FY']['source_row_count']==4 and r['selection']['FQ']['selected_row_count']==4
    assert d['quality']=={'scope':'selected_rows_only','available_cells':48,'total_cells':54,'missing_cells':6}
    raw['data']['amount_currency']='EUR';other,_=service(raw)
    assert (await fr.financial_research_context(other,'AAPL'))['selection_hash']!=r['selection_hash']


@pytest.mark.asyncio
@pytest.mark.parametrize('damage', ['ticker','company','url','nan','bool','missing_currency','fx','label','order','kind','hash','time','oversize'])
async def test_bad_source_contract_cannot_become_model_evidence(damage):
    raw=source();d=raw['data'];row=d['periods']['FY']['rows'][-1]
    if damage=='ticker':d['ticker']='TSLA'
    elif damage=='company':d['company_symbol']='NASDAQ:TSLA'
    elif damage=='url':d['source_url']='https://www.tradingview.com/symbols/NASDAQ-TSLA/financials-overview/'
    elif damage=='nan':row['values']['net_income']=float('nan')
    elif damage=='bool':row['values']['net_income']=True
    elif damage=='missing_currency':d['amount_currency']=None
    elif damage=='fx':d['fx_conversion_verified']=True
    elif damage=='label':row['provider_period_label']='2025-Q1'
    elif damage=='order':d['periods']['FY']['rows'].reverse()
    elif damage=='kind':d['periods']['FY']['period_kind']='FQ'
    elif damage=='hash':raw['dataset_hash']={'debug':'never-forward'}
    elif damage=='time':raw['retrieved_at']={'debug':'never-forward'}
    elif damage=='oversize':d['periods']['FY']['rows']*=100
    s,_=service(raw);r=await fr.financial_research_context(s,'AAPL')
    assert r['status']=='unavailable' and r['code']=='invalid_contract' and 'data' not in r and 'never-forward' not in json.dumps(r)


@pytest.mark.asyncio
async def test_stale_retains_original_source_time_and_missing_values():
    raw=source();raw['status']='stale';s,_=service(raw);r=await fr.financial_research_context(s,'AAPL')
    assert r['status']=='stale' and r['retrieved_at']==raw['retrieved_at'] and r['data']['periods']['FY']['rows'][-1]['values']['net_income'] is None
    raw['status']='unavailable';s,_=service(raw);r=await fr.financial_research_context(s,'AAPL')
    assert r['code']=='unavailable' and r['retrieved_at']==raw['retrieved_at']


@pytest.mark.asyncio
@pytest.mark.parametrize('symbol',['XLK','TSLL'])
async def test_etf_does_not_read_provider_or_underlying(symbol):
    s,calls=service();r=await fr.financial_research_context(s,symbol)
    assert r['status']=='not_applicable' and not calls and r['data']['underlying_lookup']=='not_performed'
    assert r['retrieved_at'] is None and not r['data']['periods']['FY']['rows']


@pytest.mark.asyncio
async def test_timeout_and_exception_are_safe_and_reader_is_drained(monkeypatch):
    closed=asyncio.Event()
    async def slow(symbol):
        try:await asyncio.sleep(5)
        finally:closed.set()
    monkeypatch.setattr(fr,'FINANCIAL_RESEARCH_BUDGET',.02)
    r=await fr.financial_research_context(SimpleNamespace(financials=slow),'AAPL');assert r['code']=='timeout' and closed.is_set()
    def broken(symbol):raise RuntimeError('secret-error-text')
    r=await fr.financial_research_context(SimpleNamespace(financials=broken),'AAPL');assert r['code']=='unavailable' and 'secret' not in json.dumps(r)


@pytest.mark.asyncio
async def test_parallel_preparation_and_failure_own_all_task_handles():
    started=[asyncio.Event() for _ in range(3)];release=asyncio.Event();closed=[]
    async def run(i,result):
        started[i].set()
        try:await release.wait();return result
        finally:closed.append(i)
    s=SimpleNamespace(quote=lambda symbol:run(0,{'quote':1}),history=lambda symbol:run(1,{'history':2}),financials=lambda symbol:run(2,source()))
    task=asyncio.create_task(fr.prepare_market_research(s,'AAPL',True))
    await asyncio.wait_for(asyncio.gather(*(x.wait() for x in started)),1);release.set();q,h,f=await task
    assert q=={'quote':1} and h=={'history':2} and f['status']=='ok' and sorted(closed)==[0,1,2]
    started=[asyncio.Event() for _ in range(3)];release.clear();closed.clear()
    task=asyncio.create_task(fr.prepare_market_research(s,'AAPL',True));await asyncio.wait_for(asyncio.gather(*(x.wait() for x in started)),1);task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert sorted(closed)==[0,1,2]
    async def fail(symbol):raise ValueError('quote failure')
    s.quote=fail
    with pytest.raises(ValueError):await fr.prepare_market_research(s,'AAPL',True)


@pytest.mark.asyncio
async def test_general_preparation_does_not_read_financials():
    s,calls=service()
    async def q(symbol):return {'x':symbol}
    s.quote=s.history=q
    assert (await fr.prepare_market_research(s,'AAPL',False))[2] is None and calls==[]


@pytest.mark.asyncio
async def test_free_http_route_and_input_validation(monkeypatch):
    s,calls=service()
    class Forbidden:
        def __getattr__(self,name):raise AssertionError('No stores, models or budgets')
    s.llm=s.store=s.budget=Forbidden();monkeypatch.setattr(app_module,'service',s)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),base_url='http://127.0.0.1') as c:
        r=await c.get('/api/research-financial-context/AAPL');assert r.status_code==200 and r.json()['read_only'] and len(calls)==1
        assert (await c.get('/api/research-financial-context/1BAD')).status_code==422 and len(calls)==1
        r=await c.get('/api/research-financial-context/TSLL');assert r.json()['status']=='not_applicable' and len(calls)==1


@pytest.mark.asyncio
async def test_route_disconnect_cancels_financial_reader(monkeypatch):
    started=asyncio.Event();closed=asyncio.Event()
    async def slow(symbol):
        started.set()
        try:await asyncio.sleep(5)
        finally:closed.set()
    monkeypatch.setattr(app_module,'service',SimpleNamespace(financials=slow))
    class Request:
        def __init__(self):self.queue=asyncio.Queue()
        async def receive(self):return await self.queue.get()
    request=Request();await request.queue.put({'type':'http.request'})
    task=asyncio.create_task(app_module.research_financial_context(request,'AAPL'))
    await asyncio.wait_for(started.wait(),1);await request.queue.put({'type':'http.disconnect'})
    response=await asyncio.wait_for(task,1);assert response.status_code==499 and closed.is_set()


@pytest.mark.asyncio
async def test_financial_citation_label_and_model_parameters_are_explicit(tmp_path,monkeypatch):
    from marketpilot import news_intelligence as ni_module
    captures=[]
    payload={'summary':'Synthetic conditional reference',
      'horizons':[{'horizon':h,'direction':'conditional','volatility':'unknown','drivers':['source only'],'confirmation':'原始申报核对','evidence_ids':['financial_reference']} for h in ('当日','一周','一月')],
      'financial_channels':[],'limitations':['供应商参考，非完整申报']}
    async def complete(messages,**kwargs):captures.append((messages,kwargs));return {'content':json.dumps(payload)}
    monkeypatch.setattr(ni_module,'llm_config',lambda:{'model':'fixture-model'})
    ni=NewsIntelligence(SimpleNamespace(store=Store(tmp_path),llm=SimpleNamespace(complete=complete)))
    s,_=service();ctx=await fr.financial_research_context(s,'AAPL');evidence=[{'tool':'financial_reference','result':ctx}]
    out=await ni.evidence_deep('AAPL','仅解释已提供数据',evidence)
    assert '标准化财务参考证据' in out['data']['answer'] and '历史K线证据' not in out['data']['answer']
    assert captures[0][1]=={'purpose':'news_deep','timeout':80,'max_tokens':3600}
    assert 'Point-in-Time' in captures[0][0][0]['content'] and '金额币种' in captures[0][0][0]['content']
    with pytest.raises(ValueError,match='Unsupported research citation'):await ni.evidence_deep('AAPL','no tool',[])
    count=len(captures)
    with pytest.raises(ValueError,match='归属'):await ni.evidence_deep('AAPL','wrong stock',[{'tool':'financial_reference','result':{'ticker':'TSLA'}}])
    assert len(captures)==count


@pytest.mark.asyncio
@pytest.mark.parametrize('financial',[False,True])
async def test_workspace_preparation_adds_financial_evidence_only_when_selected(tmp_path,financial):
    from marketpilot.workspace import Workspace
    from marketpilot.models import envelope,now
    from marketpilot.instruments import profile
    s,calls=service()
    async def quote(symbol):return envelope({'price':100},'local fixture','unknown')
    async def history(symbol):return envelope({'bars':[],'indicators':{'latest':{}}},'local fixture','unknown')
    observed=[]
    class NI:
        async def research_evidence(self,*args):return {'events':[],'documents':[],'missing':[]}
        async def evidence_deep(self,symbol,question,evidence):
            observed.extend(evidence)
            return envelope({'answer':'Deterministic local fake; no model request'},'local fake','unknown')
    s.store=Store(tmp_path);s.quote=quote;s.history=history;s.news_intelligence=NI();s.budget=s.llm=object()
    ws=Workspace(s);job={'id':'local-workspace-fixture','kind':'dexter','engine':'dexter','ticker':'AAPL','instrument':profile('AAPL'),
        'research_profile':'financial' if financial else 'general','question':'核对AAPL财务材料','context_request':None,'status':'queued','created_at':now(),'evidence':[]}
    await ws.execute(job);assert job['status']=='completed'
    assert bool([e for e in observed if e['tool']=='financial_reference']) is financial
    assert len(calls)==int(financial)
    if financial:assert any('不能用于DCF' in item for item in ws.view(job)['evidence_limitations'])


@pytest.mark.asyncio
async def test_business_budget_admission_stays_before_new_provider_read(tmp_path):
    from marketpilot.workspace import Workspace
    s,calls=service();s.store=Store(tmp_path);s.budget=SimpleNamespace(daily_limit=lambda:None)
    ws=Workspace(s)
    with pytest.raises(ValueError,match='日金额未设置'):
        await ws.start('dexter','AAPL','核对AAPL财务参考',research_profile='financial')
    assert calls==[] and ws.jobs=={}
