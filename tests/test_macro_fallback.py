import asyncio,copy,time
from types import SimpleNamespace
import httpx
import pytest
from marketpilot.adapters.cboe_daily import parse_daily,aligned_closes,CboeDailyAdapter
from marketpilot.adapters.http import SourceError,Http
from marketpilot.adapters.market_sentiment import MarketSentimentAdapter,aligned_pair,item
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

VIX='DATE,OPEN,HIGH,LOW,CLOSE\n10/01/2026,1,1,1,16.39\n10/02/2026,1,1,1,15.31\n'
VIX3M='DATE,OPEN,HIGH,LOW,CLOSE\n10/01/2026,1,1,1,18.58\n10/02/2026,1,1,1,18.01\n'
def bundle():return envelope({'series':{'^VIX':parse_daily(VIX,'^VIX'),'^VIX3M':parse_daily(VIX3M,'^VIX3M')}},'Cboe')

def test_daily_quotes_are_date_only_and_ratio_has_actual_source():
    a,b=aligned_closes(bundle());r=aligned_pair(a,b,'term')
    assert a['timestamp'] is None and r['timestamp'] is None
    assert a['data']['as_of']=='2026-10-02' and r['data']['observation_basis']=='daily_close'
    assert r['data']['value']==pytest.approx(15.31/18.01)
    assert r['data']['change']==pytest.approx(15.31/18.01-16.39/18.58)
    assert 'Cboe' in r['source'] and 'historical' in r['delay']
    assert all('Cboe' in q['source'] for q in r['data']['inputs'])

@pytest.mark.parametrize('text',['DATE,CLOSE\n10/02/2026,0\n','DATE,CLOSE\n10/02/2026,nan\n','DATE,CLOSE\n10/02/2099,20\n','DATE,PRICE\n10/02/2026,20\n','DATE,CLOSE\n10/02/2026,20\n10/02/2026,21\n'])
def test_invalid_daily_data_is_not_invented(text):
    with pytest.raises(ValueError):parse_daily(text,'^VIX')

def test_common_dates_and_previous_ratio_use_common_observations():
    data=bundle();data['data']['series']['^VIX3M'].pop('2026-10-02')
    a,b=aligned_closes(data)
    assert a['data']['as_of']==b['data']['as_of']=='2026-10-01'
    assert a['data']['previous_close'] is None
    assert aligned_pair(a,b,'term')['data']['change'] is None
    intraday=copy.deepcopy(a);intraday['data'].pop('observation_basis')
    with pytest.raises(ValueError):aligned_pair(intraday,b,'term')

@pytest.mark.parametrize('code',['rate_limited','source_backoff','symbol_missing'])
@pytest.mark.parametrize('as_of,expected_status',[('2026-10-03','ok'),('2026-10-15','stale')])
async def test_yahoo_failure_uses_alternate_and_preserves_diagnostics(code,as_of,expected_status,monkeypatch):
    from datetime import datetime,timezone
    from marketpilot.adapters import cboe_daily
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):
            instant=datetime.fromisoformat(as_of+'T12:00:00+00:00')
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)
    monkeypatch.setattr(cboe_daily,'datetime',Clock)
    class Source:
        async def get(self,*args,**kwargs):raise SourceError(code,60)
    async def alternate(symbol):return parse_daily(VIX,symbol)['2026-10-02']
    result=await MarketSentimentAdapter(Source(),alternate).latest('^VIX')
    assert result['status']==expected_status and result['timestamp'] is None and 'Cboe' in result['source']
    assert result['fallback']['reason']==code and result['diagnostics'][0]['code']==code
    view=item('vix','VIX',result,'点')
    assert view['observation_basis']=='daily_close' and view['as_of']=='2026-10-02' and view['diagnostics']

async def test_unsupported_backup_is_explicit_and_no_sensitive_error_strings():
    class Source:
        async def get(self,*args,**kwargs):raise httpx.ConnectError('private-token-in-url')
    result=await MarketSentimentAdapter(Source()).latest('ES=F')
    assert result['status']=='unavailable' and result['data']['value'] is None and result['timestamp'] is None
    assert result['diagnostics'][0]['code']=='connection_failed' and 'private-token' not in str(result)

async def test_macro_primary_success_does_not_contact_backup():
    class Source:
        async def get(self,*args,**kwargs):return httpx.Response(200,json={'chart':{'result':[{'meta':{'regularMarketPrice':20,'regularMarketTime':1790967600}}]}})
    async def forbidden(_):pytest.fail('unused backup')
    assert (await MarketSentimentAdapter(Source(),forbidden).latest('^VIX'))['source']=='Yahoo Finance'

async def test_cboe_fetch_is_shared_and_term_recovers_when_intraday_dates_mismatch(tmp_path):
    service=Service(Store(tmp_path));seen=[]
    async def get(url,**kwargs):
        seen.append(url);await asyncio.sleep(.01)
        return httpx.Response(200,text=VIX3M if 'VIX3M' in url else VIX)
    service.http.get=get
    async def latest(symbol):
        if symbol=='HYG':return envelope({'symbol':symbol,'value':80},'fixture')
        if symbol=='^VIX':return envelope({'symbol':symbol,'value':20,'as_of':'2026-10-05'},'Yahoo')
        return envelope({'symbol':symbol,'value':None},'Yahoo','unknown','unavailable',diagnostics=[{'provider':'Yahoo','code':'rate_limited','message':'来源限流'}])
    service.market_sentiment.latest=latest
    try:
        await asyncio.gather(service.macro_fallback('^VIX'),service.macro_fallback('^VIX3M'))
        result=await service.sentiment_indicators();term=next(i for i in result['data']['items'] if i['id']=='term')
        assert len(seen)==2 and term['value']==pytest.approx(15.31/18.01)
        assert term['as_of']=='2026-10-02' and term['timestamp'] is None and 'Cboe' in term['source']
        assert term['fallback'] and term['diagnostics'][0]['code']=='rate_limited'
        assert not len(service.locks)
    finally:await service.close()

async def test_stale_cache_keeps_times_and_new_failure_reason(tmp_path):
    service=Service(Store(tmp_path));old=envelope({'symbol':'ES=F','value':100},'Yahoo',timestamp='2026-10-02T00:00:00+00:00')
    key='dashboard-latest-v2:ES=F';service.store.put(key,old,time.time()-100)
    async def failed(_):return envelope({'value':None},'Yahoo','unknown','unavailable',diagnostics=[{'provider':'Yahoo','code':'source_backoff','message':'来源限流退避中'}])
    service.market_sentiment.latest=failed
    try:
        q=await service.dashboard_quote('ES=F')
        assert q['status']=='stale' and q['timestamp']==old['timestamp'] and q['retrieved_at']==old['retrieved_at']
        assert q['diagnostics'][0]['code']=='source_backoff'
    finally:await service.close()

@pytest.mark.parametrize('status,code',[(429,'rate_limited'),(404,'symbol_missing'),(403,'access_denied')])
async def test_http_diagnostics_do_not_retry_missing_symbols_or_lose_backoff(status,code):
    source=Http();calls=[]
    async def handler(request):calls.append(1);return httpx.Response(status,headers={'Retry-After':'90'})
    await source.client.aclose();source.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False)
    try:
        with pytest.raises(SourceError) as error:await source.get('https://fixture.example/q')
        assert error.value.code==code and len(calls)==1
        if status==429:
            assert error.value.retry_after_seconds==90
            with pytest.raises(SourceError) as error:await source.get('https://fixture.example/q')
            assert error.value.code=='source_backoff' and 0<error.value.retry_after_seconds<=90 and len(calls)==1
    finally:await source.close()

def test_daily_ratio_change_requires_common_previous_date():
    a,b=aligned_closes(bundle());b['data']['previous_as_of']='2026-09-30'
    result=aligned_pair(a,b,'term')
    assert result['data']['value']==pytest.approx(15.31/18.01) and result['data']['change'] is None

async def test_yahoo_json_not_found_is_distinct_from_limits():
    class Source:
        async def get(self,*args,**kwargs):return httpx.Response(200,json={'chart':{'result':None,'error':{'code':'Not Found','description':'private error text'}}})
    result=await MarketSentimentAdapter(Source()).latest('ES=F')
    assert result['diagnostics'][0]['code']=='symbol_missing' and 'private error' not in str(result)

async def test_backup_timeout_and_cancellation_release_cached_lock(tmp_path):
    service=Service(Store(tmp_path));entered=asyncio.Event()
    async def slow():entered.set();await asyncio.Future()
    service.cboe_daily.fetch=slow
    task=asyncio.create_task(service.cboe_snapshot());await entered.wait();task.cancel()
    try:
        with pytest.raises(asyncio.CancelledError):await task
        assert not len(service.locks)
    finally:await service.close()

async def test_hyg_backup_uses_regular_scanner_quote_without_inventing_time(tmp_path):
    service=Service(Store(tmp_path))
    async def primary(*args,**kwargs):raise SourceError('source_backoff',60)
    async def tv(symbol):
        q=envelope({'regular':{'price':80,'change':1,'change_pct':100/79},'price':81,'extended':{'price':81},'previous_close':79,'name':'HYG','source_url':'https://fixture.example/HYG'},'TradingView scanner','15 minutes')
        q['timestamp']=None;return q
    service.http.get=primary;service.tradingview.quote=tv
    try:
        q=await service.dashboard_quote('HYG')
        assert q['data']['value']==80 and q['timestamp'] is None and q['data']['as_of'] is None
        assert q['source']=='TradingView scanner' and q['delay']=='15 minutes' and q['fallback']['reason']=='source_backoff'
    finally:await service.close()

async def test_double_macro_failure_is_unavailable_with_safe_both_diagnostics():
    class Source:
        async def get(self,*args,**kwargs):raise SourceError('rate_limited',60)
    async def alternate(_):raise httpx.ConnectError('private proxy address')
    q=await MarketSentimentAdapter(Source(),alternate).latest('^VIX')
    assert q['status']=='unavailable' and q['timestamp'] is None and q['data']['value'] is None
    assert [d['code'] for d in q['diagnostics']]==['rate_limited','connection_failed'] and 'private proxy' not in str(q)

def test_term_keeps_fallback_provenance():
    a,b=aligned_closes(bundle())
    for q in (a,b):q['fallback']={'from':'Yahoo Finance','reason':'rate_limited'}
    assert aligned_pair(a,b,'term')['fallback']['from']=='Yahoo Finance'
