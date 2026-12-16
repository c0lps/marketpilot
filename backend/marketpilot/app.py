import asyncio,time,contextlib,logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI,WebSocket,WebSocketDisconnect,HTTPException,Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from .static_assets import RetainedStaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from websockets.exceptions import ConnectionClosed
from pydantic import BaseModel,Field
from .config import ROOT,setting
from .models import ticker,now
from .instruments import profile, validate_question
from .service import Service
from .alerts import Alerts,KINDS
from .workspace import Workspace, TaskBusy, vibe_status
from .llm_budget import LLMBudgetError
from .page_outlook import OutlookRequest, page_outlook
from typing import Literal
from fastapi import Query
from .analytics.data_views import heatmap_view,options_view
from .quick_updates import project_job
from .news_poll import REVISION_HEADER,poll_response
from .request_lifetime import serve_until_disconnect
from .financial_research import financial_research_context

from .workstation import router as workstation_router
from .market_completion import router as completion_router
from .capabilities import router as capabilities_router
from .research_preflight import router as research_preflight_router
from .research_aids import router as research_aids_router

service=None; alerts=None; sockets={}; latest={}; workspace=None
async def broadcast_loop():
    while True:
        symbols=set(s for values in sockets.values() for s in values)
        for symbol in set(latest)-symbols:latest.pop(symbol,None)
        async def update(symbol):
            quote=await service.quote(symbol); latest[symbol]=quote
            # Publish immediately after source receipt; no waiting for other symbols.
            for ws,subs in list(sockets.items()):
                if symbol in subs:
                    try: await asyncio.wait_for(ws.send_json({'type':'quote','quote':quote,'sent_at':now()}),1)
                    except Exception: sockets.pop(ws,None)
        await asyncio.gather(*(update(s) for s in symbols),return_exceptions=True)
        await asyncio.sleep(max(2,float(setting('QUOTE_POLL_SECONDS','15'))))
async def alert_loop():
    while True:
        try: await alerts.check()
        except Exception as exc:logging.getLogger(__name__).warning('Alert monitor failed: %s',type(exc).__name__)
        await asyncio.sleep(30)
@asynccontextmanager
async def lifespan(app):
    global service,alerts,workspace
    service=Service(); alerts=Alerts(service)
    workspace=Workspace(service)
    await workspace.restore()
    tasks=[asyncio.create_task(broadcast_loop()),asyncio.create_task(alert_loop()),asyncio.create_task(service.news_intelligence.run())]
    yield
    for t in tasks: t.cancel()
    await workspace.close()
    await asyncio.gather(*tasks,return_exceptions=True)
    await service.close()

app=FastAPI(title='MarketPilot',version='0.1.0',lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])
app.add_middleware(CORSMiddleware,allow_origins=['http://127.0.0.1:5173','http://localhost:5173','http://127.0.0.1:8787'],allow_methods=['GET','POST','DELETE'],allow_headers=['Content-Type',REVISION_HEADER])
@app.middleware('http')
async def local_origin(request:Request,call_next):
    # Browser cross-origin writes cannot spend LLM credits or start backtests.
    origin=request.headers.get('origin')
    if request.method not in ('GET','HEAD','OPTIONS') and origin and origin not in ('http://127.0.0.1:8787','http://localhost:8787','http://127.0.0.1:5173','http://localhost:5173'):
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':'Untrusted origin'},status_code=403)
    return await call_next(request)
app.include_router(workstation_router)
app.include_router(completion_router)
app.include_router(capabilities_router)
app.include_router(research_preflight_router)
app.include_router(research_aids_router)
@app.exception_handler(ValueError)
async def value_error(request,exc):
    from fastapi.responses import JSONResponse
    return JSONResponse({'detail':str(exc)},status_code=422)
@app.exception_handler(LLMBudgetError)
async def budget_error(request,exc):
    from fastapi.responses import JSONResponse
    return JSONResponse({'detail':str(exc),'code':exc.code,'note':'本机保守预留控制，非平台账户硬上限'},status_code=402)
@app.get('/api/health')
async def health():
    # Legacy `vibe.status` stays the REST probe; CLI readiness is reported
    # separately so a REST outage never disables a ready local CLI.
    probe=await service.vibe.health()
    integration=(workspace.integrations().get('vibe') or {}) if workspace else {}
    return {'status':'ok','timestamp':now(),'vibe':vibe_status(probe,integration),'paper_orders_enabled':False}
@app.get('/api/quote/{symbol}')
async def quote(symbol:str): return await service.quote(symbol)
@app.get('/api/storage-status')
async def storage_status():
    return await asyncio.to_thread(service.storage_monitor.snapshot)
@app.get('/api/history/{symbol}')
async def history(request:Request,symbol:str,interval:str='1d',provider:Literal['yahoo','tradingview']='yahoo'):
    if provider=='tradingview':
        # Opt-in only: read the isolated anonymous reference source; never the
        # default Yahoo history, its snapshot or its cache entry. A closed tab
        # must not hold this worker to its timeout, so the reference read is
        # bound to this request's own disconnect event.
        return await serve_until_disconnect(request,lambda:service.reference_history(symbol,interval))
    return await service.history(symbol,interval)
@app.get('/api/fundamentals/{symbol}')
async def fundamentals(request:Request,symbol:str):
    # Explicit read source; a GET never starts a charged task. The read is bound
    # to this request's own disconnect so a closed tab does not hold the worker.
    return await serve_until_disconnect(request,lambda:service.financials(symbol))
@app.get('/api/research-financial-context/{symbol}')
async def research_financial_context(request:Request,symbol:str):
    # Bounded, read-only financial reference evidence. It never starts a
    # workspace task, constructs a model request or writes storage; the read is
    # tied to this request's own disconnect and the service cache may update.
    return await serve_until_disconnect(request,lambda:financial_research_context(service,symbol))
@app.get('/api/official/treasury-curve')
async def official_treasury_curve(request:Request):
    # 官方日度平价收益率曲线：无参数、不能由用户构造来源 URL。通常当年，必要时最多两个官方
    # 年度 feed，绑定本请求的断连；关闭标签页会取消这次读取，不产生后台任务。
    return await serve_until_disconnect(request,lambda:service.treasury_curve())
class NewsWatchRequest(BaseModel):
    client_id:str|None=Field(default=None,max_length=64,pattern=r'^[a-zA-Z0-9-]+$')
    revision:int=Field(default=0,ge=0)
    symbols:list[str]=Field(min_length=1,max_length=21)
    focus:str|None=None
class NewsSettingsRequest(BaseModel):
    terms:list[str]=Field(default_factory=list,max_length=30)
    excluded:list[str]=Field(default_factory=list,max_length=30)
    company_interval:int=Field(default=180,ge=60,le=3600)
    auto_quick:bool=False
    sources:list[dict]=Field(min_length=1,max_length=10)
class NewsAnalysisRequest(BaseModel):
    event_ids:list[str]=Field(default_factory=list,max_length=8)
    question:str=Field(default='',max_length=1200)

class NewsMaterialRequest(BaseModel):
    title:str=Field(min_length=5,max_length=300)
    url:str=Field(max_length=2000)
    text:str=Field(min_length=20,max_length=60000)
@app.post('/api/intelligence/{symbol}/material')
async def intelligence_material(symbol:str,body:NewsMaterialRequest):return await service.news_intelligence.add_material(symbol,**body.model_dump())

@app.post('/api/intelligence/watch')
async def intelligence_watch(body:NewsWatchRequest):return await service.news_intelligence.watch(body.symbols,body.focus,body.client_id,body.revision)
@app.get('/api/intelligence/{symbol}')
async def intelligence_view(request:Request,symbol:str,view:Literal['full','summary','poll']='full'):
    result=await service.news_intelligence.view(symbol,summary=view=='summary')
    if view=='summary':
        from datetime import datetime,timezone,timedelta
        cutoff=(datetime.now(timezone.utc)-timedelta(days=7)).isoformat()
        events=[e for e in result['events'] if (e.get('published_at') or e['first_seen_at'])>=cutoff]
        return {'ticker':result['ticker'],'instrument':result['instrument'],'collection':result['collection'],'event_count':len(events),'lead':{k:events[0].get(k) for k in ('event_id','title','published_at','first_seen_at')} if events else None,'deep':workspace.news_summary(symbol.upper()),'served_at':result['served_at']}
    result['deep_reports']=[j for j in workspace.list() if j['ticker']==symbol.upper() and j.get('news_request')]
    if view=='poll':
        # 只有显式 poll 走新传输；编码放到线程里，避免 120 条事件投影阻塞事件循环。
        return await asyncio.to_thread(poll_response,result,request.headers.get(REVISION_HEADER))
    return result
@app.post('/api/intelligence/{symbol}/settings')
async def intelligence_settings(symbol:str,body:NewsSettingsRequest):return await service.news_intelligence.configure(symbol,**body.model_dump())
@app.post('/api/intelligence/{symbol}/refresh',status_code=202)
async def intelligence_refresh(symbol:str):
    symbol=ticker(symbol)
    if symbol not in service.news_intelligence.config['watchlist']:raise HTTPException(422,'股票未加入采集范围')
    # Only schedule; never block the UI on providers or paid analysis.
    for key in list(service.news_intelligence.due):
        if key.endswith(':'+symbol) or key in {s['id'] for s in service.news_intelligence.config['sources']}:service.news_intelligence.due[key]=0
    service.news_intelligence.wake.set()
    return {'status':'queued','ticker':symbol}
@app.post('/api/intelligence/{symbol}/quick',status_code=202)
async def intelligence_quick(symbol:str,body:NewsAnalysisRequest):
    try:
        if getattr(service,'budget',None) is None:
            found=await service.news_intelligence.lookup_quick(symbol,body.event_ids)
            if found['report']:return found['report']
            raise ValueError('本机费用台账未初始化，未启动新的模型任务；已有报告仍可读取')
        return await service.news_intelligence.quick(symbol,body.event_ids)
    except ValueError as exc:raise HTTPException(409,str(exc)) from None

@app.get('/api/intelligence/{symbol}/quick-cache')
async def intelligence_quick_cache(symbol:str,event_id:list[str]=Query(default=[],max_length=6)):
    try:return await service.news_intelligence.lookup_quick(symbol,event_id)
    except ValueError as exc:raise HTTPException(409,str(exc)) from None
@app.get('/api/intelligence/{symbol}/evidence-preview')
async def intelligence_evidence_preview(request:Request,symbol:str,event_id:list[str]=Query(default=[],max_length=6)):
    # Free read-only material check: no model, no task, no budget reservation.
    # Only this read is bound to the request; a closed tab cancels nothing else.
    return await serve_until_disconnect(request,lambda:service.news_intelligence.evidence_preview(symbol,event_id))
@app.get('/api/intelligence/{symbol}/pdf-preview')
async def intelligence_pdf_preview(request:Request,symbol:str,url:str=Query(min_length=1,max_length=2000),title:str=Query(default='公开PDF材料',min_length=1,max_length=1000)):
    # Free explicit public-PDF text read: no model, no task, no storage write.
    try:return await serve_until_disconnect(request,lambda:service.news_intelligence.preview_public_pdf(symbol,url,title))
    except ValueError as exc:raise HTTPException(422,str(exc)) from None
@app.get('/api/intelligence/{symbol}/docx-preview')
async def intelligence_docx_preview(request:Request,symbol:str,url:str=Query(min_length=1,max_length=2000),title:str=Query(default='公开DOCX材料',min_length=1,max_length=1000),focus:Literal['financial','start']=Query(default='financial')):
    try:return await serve_until_disconnect(request,lambda:service.news_intelligence.preview_public_docx(symbol,url,title,focus))
    except ValueError as exc:raise HTTPException(422,str(exc)) from None
@app.post('/api/intelligence/{symbol}/deep',status_code=202)
async def intelligence_deep(symbol:str,body:NewsAnalysisRequest):
    validate_question(symbol,body.question or '')
    try:
        if getattr(service,'budget',None) is None:raise ValueError('本机费用台账未初始化，未启动新的模型任务')
        await service.news_intelligence.check_paid_budget()
    except ValueError as exc:raise HTTPException(409,str(exc)) from None
    question='综合最近公司消息、官方经济发布、财报与指引，分析当日/一周/一月方向条件和跳空、趋势、震荡、波动扩大或收敛的候选路径。先对照发布前预期、前值修订与原始材料；共识缺失明确说明。区分事实、推断、条件场景，引用事件ID与URL；不得虚构财务数字、共识、精确涨跌概率。列下一次确认条件与反向证据。'
    question='研究对象口径：'+profile(symbol)['note']+' '+question
    if body.question:question+=' 用户研究重点：'+body.question
    if not await service.news_intelligence.events(ticker(symbol)):raise HTTPException(422,'尚无可用新闻证据，请先采集')
    try:return await workspace.start('dexter',symbol,question,news_request={'event_ids':body.event_ids,'purpose':'news_deep'})
    except TaskBusy as exc:raise HTTPException(409,str(exc)) from None
@app.post('/api/intelligence-job/{id}/cancel')
async def intelligence_cancel(id:str):
    result=await service.news_intelligence.cancel(id)
    if not result:raise HTTPException(404,'Unknown news job')
    return result

@app.get('/api/intelligence-job/{id}')
async def intelligence_job_status(id:str):
    intelligence=getattr(service,'news_intelligence',None)
    job=await intelligence.quick_job(id) if intelligence is not None else await asyncio.to_thread(service.store.snapshot,id)
    # Active polling reads a tiny state payload, not every event/document/report.
    projection=project_job(job,id)
    if projection is None:raise HTTPException(404,'Unknown news job')
    return projection

@app.get('/api/intelligence-job/{id}/updates')
async def intelligence_job_updates(request:Request,id:str,after:str|None=Query(default=None,max_length=64,pattern='^[0-9a-f]{64}$'),wait:int=Query(default=10,ge=0,le=10)):
    # Read-only long poll. It never starts, cancels or resumes a model task.
    intelligence=getattr(service,'news_intelligence',None)
    updates=getattr(intelligence,'quick_updates',None)
    if updates is None:raise HTTPException(503,'Quick status updates unavailable')
    async def wait_for_update():
        # One fresh coroutine per request: a disconnect cancels only this
        # waiter, never the shared model task or other waiters.
        result=await updates.wait(intelligence.quick_job,id,after,wait)
        if result is None:raise HTTPException(404,'Unknown news job')
        return result
    return await serve_until_disconnect(request,wait_for_update)

@app.post('/api/intelligence-job/{id}/save')
async def intelligence_job_save(id:str):
    result=await service.news_intelligence.retry_quick_save(id)
    if not result:raise HTTPException(404,'Unknown news job')
    return result

@app.get('/api/news/{symbol}')
async def news(symbol:str): return await service.sentiment(symbol)
@app.get('/api/llm-usage')
async def llm_usage():
    record_errors=getattr(service.llm,'usage_record_errors',0)+getattr(getattr(service,'vibe_bridge',None),'usage_record_errors',0)
    return {'items':await asyncio.to_thread(service.store.llm_usage),
            'scope':'本机 LLM.complete 与 Vibe 桥（vibe_bridge）请求记录；不含原生 Dexter 与其他外部工具，历史记录无法补录，不能当作平台账户账单。',
            'concurrency_limit':2,'record_errors':record_errors,
            'currency_cost':None,'budget_limit':None,
            'budget':await asyncio.to_thread(_budget_status)}

def _budget_status():
    # A fixture or a host without the ledger keeps a stable read-only shape
    # instead of raising AttributeError.
    budget=getattr(service,'budget',None)
    if budget is None:
        return {'configured':False,'available':False,'currency':'CNY','paused':False,'needs_review':False,
                'note':'本机台账未初始化；此为状态展示，未做任何扣费。'}
    return budget.status()

class LLMBudgetRequest(BaseModel):
    daily_limit_cny:object=None
@app.get('/api/llm-budget')
async def llm_budget_get():
    # Read-only snapshot; SQLite must never run on the event loop thread.
    return await asyncio.to_thread(_budget_status)
@app.post('/api/llm-budget')
async def llm_budget_set(body:LLMBudgetRequest):
    # Only an explicit user save changes the amount; no auto-configuration and no
    # balance lookup. Validation (bool/NaN/negative/>1000) lives in the ledger.
    return await asyncio.to_thread(service.budget.set_daily_limit,body.daily_limit_cny)
@app.get('/api/flow/{symbol}')
async def flow(symbol:str): return await service.flow(symbol)
@app.get('/api/options/{symbol}')
async def options(symbol:str,refresh:bool=False,view:Literal['full','chain','analysis']='full',expiration:str|None=None,strike:float|None=Query(default=None,gt=0,allow_inf_nan=False)):
    result=await service.options(symbol,refresh)
    quote=await service.quote(symbol) if view=='analysis' else None
    spot=(quote or {}).get('data',{}).get('regular',{}).get('price')
    return options_view(result,view,expiration,strike,spot)
@app.get('/api/options-events/{symbol}')
async def options_events(symbol:str): return await service.options_events(symbol)
@app.get('/api/filings/{symbol}')
async def filings(symbol:str): return await service.filings(symbol)
@app.get('/api/market-dashboard')
async def market_dashboard(min_cap:float=1e9): return await service.market_dashboard(min_cap)

@app.get('/api/global-markets')
async def global_markets(): return await service.global_market_overview()

@app.get('/api/global-markets/history')
async def global_market_history(request:Request,symbol:str,interval:str='1d'):
    # A switched chart must release its own source/queue work after fetch abort.
    return await serve_until_disconnect(request,lambda:service.global_market_history(symbol,interval))

@app.get('/api/futures-indicators')
async def futures_indicators(): return await service.market_indicator_row('futures')

@app.get('/api/us-monetary-indicators')
async def us_monetary_indicators(): return await service.market_indicator_row('monetary')

@app.get('/api/market-sentiment')
async def market_sentiment(): return await service.sentiment_indicators()

@app.get('/api/industry-heatmap')
async def industry_heatmap(view:Literal['full','industry','sector','stock']='full',sector:str='all',industry:str='all',query:str=Query(default='',max_length=100),minimum:float=Query(default=0,ge=0,allow_inf_nan=False),sort:Literal['cap','up','down']='cap',page:int=Query(default=0,ge=0),universe:Literal['all','watchlist','sp500','nasdaq100']='all',period:Literal['1d','1wk','1mo','ytd']='1d',symbols:str=Query(default='',max_length=220)):
    result=await service.industry_heatmap_snapshot()
    if universe!='all' or period!='1d':
        from .heatmap_extensions import prepare
        requested=list(dict.fromkeys(ticker(s) for s in symbols.split(',') if s))
        if len(requested)>20:raise ValueError('自选历史最多20只')
        result=await prepare(service,result,universe,period,requested)
    return result if view=='full' else heatmap_view(result,view,sector,industry,query,minimum,sort,page)

@app.get('/api/sector-heatmap')
async def sector_heatmap(): return await service.sector_heatmap()

@app.get('/api/signals/{symbol}')
async def signals(symbol:str): return await service.signals(symbol)
@app.get('/api/overview')
async def overview(): return await service.overview()
@app.get('/api/runs')
async def runs(): return await service.vibe.runs()
@app.get('/api/runs/{id}')
async def run_detail(id:str):
    result=await service.vibe.detail(id)
    if result['status']=='unavailable': raise HTTPException(404,'Run not found or upstream unavailable')
    return result
@app.get('/api/replay/{id}')
async def replay(id:str):
    result=await asyncio.to_thread(service.store.snapshot,id)
    if result is None: raise HTTPException(404,'Unknown replay')
    return result
class BacktestRequest(BaseModel):
    ticker:str
    strategy:str='trend'
@app.post('/api/backtest')
async def backtest(body:BacktestRequest):
    try:
        job=await workspace.start('backtest',body.ticker,strategy=body.strategy)
    except TaskBusy as exc: raise HTTPException(409,str(exc)) from None
    return {'job_id':job['id'],'status':'running'}
@app.get('/api/backtest/{id}')
async def backtest_status(id:str):
    job=await workspace.get(id)
    if job:
        return {'status':'running' if job['status'] in ('queued','preparing','running','stopping') else job['status'], 'result':job.get('result')}
    old=await asyncio.to_thread(service.store.snapshot,id)
    if old: return {'status':'completed','result':old}
    raise HTTPException(404,'Unknown job')

class WorkspaceTaskRequest(BaseModel):
    kind:Literal['vibe','dexter','backtest']
    ticker:str='NVDA'
    question:str=Field(default='',max_length=2000)
    strategy:str='trend'
    research_profile:Literal['general','event','financial','trend','options','risk']='general'
    event_ids:list[str]=Field(default=[],max_length=6)
    calendar_id:str|None=Field(default=None,max_length=80)
    calendar_query_date:str|None=Field(default=None,max_length=10)
    option_snapshot:bool=False

@app.get('/api/workspace/status')
async def workspace_status():
    integrations=workspace.integrations()
    # Merge the async REST probe here so the synchronous workspace method
    # never performs network I/O; `available` still means local CLI readiness.
    integrations['vibe']={**integrations.get('vibe',{}),**vibe_status(await service.vibe.health(),integrations.get('vibe'))}
    return {'timestamp':now(),'integrations':{**integrations,**(await service.local_apps.status())},
            'active_tasks':sum(j['status'] in ('queued','preparing','running','stopping') for j in workspace.jobs.values())}

@app.get('/api/tasks')
async def task_list(): return {'items':workspace.list(),'timestamp':now()}

@app.get('/api/instruments/{symbol}')
async def instrument_identity(symbol:str):return profile(symbol)

@app.post('/api/tasks',status_code=202)
async def create_task(body:WorkspaceTaskRequest):
    try:
        return await workspace.start(body.kind,body.ticker,body.question,body.strategy,news_request={'event_ids':body.event_ids,'purpose':'selected_event'} if body.event_ids else None,research_profile=body.research_profile,context_request={'calendar_id':body.calendar_id,'calendar_query_date':body.calendar_query_date,'option_snapshot':body.option_snapshot} if body.calendar_id or body.option_snapshot else None)
    except TaskBusy as exc: raise HTTPException(409,str(exc)) from None

@app.get('/api/tasks/{id}')
async def task_detail(id:str):
    result=await workspace.get(id)
    if result is None: raise HTTPException(404,'Unknown task')
    data=(result.get('result') or {}).get('data',{})
    if result.get('news_request') and data.get('structured'):
        import copy
        from .analytics.news_risk import numeric_conditions
        result=copy.deepcopy(result)
        result['result']['data']['validation_issues']=numeric_conditions(data['structured'],result.get('evidence',[]))
    return result

@app.post('/api/tasks/{id}/cancel')
async def cancel_task(id:str):
    result=await workspace.cancel(id)
    if result is None: raise HTTPException(404,'Unknown task')
    return result

@app.get('/api/vibe-llm/v1/models',include_in_schema=False)
async def internal_vibe_models(request:Request):
    return await service.vibe_bridge.models(request.headers.get('authorization'))

@app.post('/api/vibe-llm/v1/chat/completions',include_in_schema=False)
async def internal_vibe_completions(request:Request):
    service.vibe_bridge.check(request.headers.get('authorization'))
    try:payload=await request.json()
    except ValueError:raise HTTPException(400,'请求不是有效JSON')
    return await service.vibe_bridge.completions(request.headers.get('authorization'),payload)

@app.post('/api/local-apps/start',status_code=202)
async def local_apps_start():return await service.local_apps.start_services()

@app.get('/api/mirofish/projects')
async def mirofish_projects():return await service.local_apps.projects()

@app.get('/api/jev/overview')
async def jev_overview():return await service.local_apps.overview()

@app.get('/api/jev/runs')
async def jev_runs():return {'items':await service.local_apps.runs()}

@app.get('/api/jev/runs/{id}')
async def jev_detail(id:str):return await service.local_apps.detail(id)

class JevJobRequest(BaseModel):
    name:str=Field(default='资料分类',max_length=120)
    mode:Literal['demo']='demo'
    rows:list=Field(min_length=1,max_length=5000)
    questions:dict
    threshold:float=Field(default=.75,ge=0,le=1)
    model:str='jev-1.13.0'
    retain:bool=False
    cache:bool=True

@app.post('/api/jev/jobs',status_code=202)
async def jev_create(body:JevJobRequest):return await service.local_apps.create(body.model_dump())

@app.post('/api/jev/runs/{id}/{action}')
async def jev_control(id:str,action:str):return await service.local_apps.control(id,action)

@app.get('/api/jev/runs/{id}/export')
async def jev_export(id:str,format:str='json'):return await service.local_apps.export(id,format)

@app.get('/api/workflows')
async def unified_workflows():
    from datetime import datetime,timezone
    items=[{**row,'origin':'workspace','source_id':row['id'],
            'title':row['ticker']+' · '+('MarketPilot 证据深研' if row.get('fallback') else 'Dexter 深研' if row['kind']=='dexter' else 'Vibe 回测' if row['kind']=='backtest' else 'Vibe 研究')}
           for row in workspace.list()]
    warnings=[]
    jev,miro=await asyncio.gather(service.local_apps.runs(),service.local_apps.projects(),return_exceptions=True)
    if isinstance(jev,Exception):warnings.append({'engine':'jev','reason':'Jev 历史暂不可用'})
    else:
        for row in jev:
            items.append({'id':'jev:'+row['id'],'source_id':row['id'],'origin':'jev','engine':'jev','kind':'jev',
                          'title':row.get('name',row['id']),'question':str(row.get('done',0))+'/'+str(row.get('total',0))+' 行 · '+row.get('mode','unknown'),
                          'status':row.get('status','unknown'),'created_at':datetime.fromtimestamp(row.get('created',0),timezone.utc).isoformat(),
                          'mode':row.get('mode')})
    if isinstance(miro,Exception):warnings.append({'engine':'mirofish','reason':'MiroFish 项目记录暂不可用'})
    else:
        for row in miro.get('items',[]):
            stamp=row.get('created_at')
            if isinstance(stamp,(float,int)):stamp=datetime.fromtimestamp(stamp,timezone.utc).isoformat()
            items.append({'id':'mirofish:'+row['project_id'],'source_id':row['project_id'],'origin':'mirofish','engine':'mirofish','kind':'mirofish',
                          'title':row.get('name') or row['project_id'],'question':'MiroFish 项目 / 原生推演流程','status':row.get('status','unknown'),
                          'created_at':stamp or '1970-01-01T00:00:00+00:00'})
    items.sort(key=lambda r:r.get('created_at',''),reverse=True)
    return {'items':items[:150],'warnings':warnings,'timestamp':now()}
# Same disconnect lifecycle as QA, but a single call and no tool execution.
outlook_lock = asyncio.Lock()

@app.post('/api/page-outlook')
async def create_page_outlook(body: OutlookRequest, request: Request):
    async def run():
        if outlook_lock.locked():
            raise HTTPException(429, '已有页面研判正在运行，请等待完成')
        async with outlook_lock:
            try:
                return await asyncio.wait_for(page_outlook(body, service), timeout=85)
            except asyncio.TimeoutError:
                raise HTTPException(504, '研判超时，请先核对费用记录，不会自动重试') from None
    return await serve_until_disconnect(request, run, body_consumed=True)

class Question(BaseModel):
    question:str=Field(min_length=1,max_length=2000)
    ticker:str='NVDA'
qa_lock=asyncio.Lock()
@app.post('/api/ask')
async def ask(body:Question,request:Request):
    async def run():
        if qa_lock.locked(): raise HTTPException(429,'One research question at a time')
        async with qa_lock:
            try:return await asyncio.wait_for(service.qa(body.question,body.ticker),180)
            except asyncio.TimeoutError:raise HTTPException(504,'研究问答超时，请缩小问题范围后重试')
    return await serve_until_disconnect(request,run,body_consumed=True)
class AlertRule(BaseModel):
    ticker:str
    kind:str
    threshold:float=Field(allow_inf_nan=False)
    metric_id:Literal['vix','term','credit']|None=None
@app.get('/api/alerts')
async def get_alerts(): return {'rules':await asyncio.to_thread(alerts.rules),'events':alerts.events}
@app.post('/api/alerts')
async def add_alert(body:AlertRule):
    if body.kind not in KINDS: raise HTTPException(422,'Invalid alert kind')
    if body.kind in ('metric_above','metric_below') and not body.metric_id:raise ValueError('需要明确市场指标')
    row=body.model_dump();row['ticker']=ticker(row['ticker']);return await asyncio.to_thread(alerts.add,row)
@app.delete('/api/alerts/{id}')
async def remove_alert(id:str): await asyncio.to_thread(alerts.remove,id);return {'status':'deleted'}
@app.websocket('/ws')
async def websocket(ws:WebSocket):
    origin=ws.headers.get('origin')
    if origin and origin not in ('http://127.0.0.1:8787','http://localhost:8787','http://127.0.0.1:5173','http://localhost:5173'):
        await ws.close(code=1008);return
    await ws.accept();sockets[ws]=[]
    try:
        while True:
            try: msg=await asyncio.wait_for(ws.receive_json(),35)
            except asyncio.TimeoutError: await ws.close(code=1001);break
            if msg.get('type')=='subscribe':
                sockets[ws]=[ticker(x) for x in msg.get('symbols',[])[:21]]
                async def initial(symbol):
                    quote=await service.quote(symbol);latest[symbol]=quote
                    try:
                        await asyncio.wait_for(ws.send_json({'type':'quote','quote':quote,'sent_at':now()}),1)
                    except (WebSocketDisconnect,ConnectionClosed,OSError,RuntimeError,asyncio.TimeoutError):
                        sockets.pop(ws,None)
                await asyncio.gather(*(initial(symbol) for symbol in sockets[ws]))
                if ws not in sockets:break
            await ws.send_json({'type':'pong','timestamp':now()})
    except (WebSocketDisconnect,ConnectionClosed,OSError,ValueError): pass
    finally: sockets.pop(ws,None)

@app.get('/api/news-heat')
async def news_heat(): return await service.news_heat()

@app.post('/api/research',status_code=202)
async def research(body:Question):
    try:return await workspace.start('dexter',ticker(body.ticker),body.question)
    except TaskBusy as exc:raise HTTPException(409,str(exc))

@app.get('/favicon.ico',include_in_schema=False)
async def favicon():
    from starlette.responses import RedirectResponse
    return RedirectResponse('/favicon.svg',status_code=307)

build=ROOT/'frontend/dist'
if build.exists(): app.mount('/',GZipMiddleware(RetainedStaticFiles(directory=build,retained=ROOT/'frontend/.retained-assets',html=True),minimum_size=1024,compresslevel=6),name='frontend')
