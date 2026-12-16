"""Batching, cancellation and shutdown behavior of the TradingView quote adapter.

All requests use httpx.MockTransport and a monkeypatched ``session_cookies``;
no local cookie store is read and no real provider is called.
"""
import asyncio,json
import httpx,pytest
import marketpilot.adapters.tradingview_quote as module
from marketpilot.adapters.tradingview_quote import COLUMNS,TradingViewQuoteAdapter

def row(symbol='NASDAQ:NVDA',close=233.95,mode='streaming'):
    name=symbol.split(':')[-1]
    values={'name':name,'description':name+' listed company','close':close,'change':1.33847,'change_abs':3.09,'open':236,'high':237,'low':233,'volume':1000,'exchange':symbol.split(':')[0],'currency':'USD','update_mode':mode,'premarket_close':236.04,'premarket_time':1790928000,'postmarket_close':234.22,'postmarket_change':.1154,'postmarket_change_abs':.27,'postmarket_time':1790971200}
    return {'s':symbol,'d':[values.get(column) for column in COLUMNS]}

def requested(body):
    if 'filter2' in body:return [operand['expression']['right'] for operand in body['filter2']['operands']]
    return [clause['right'] for clause in body['filter']]

def batch_response(body,rows=None):
    symbols=requested(body)
    rows=rows if rows is not None else [row('NASDAQ:'+symbol) for symbol in symbols]
    return httpx.Response(200,json={'totalCount':len(rows),'data':rows})

async def make_adapter(handler,monkeypatch,cookie_reads=None,window=.02,semaphore=3):
    def cookies():
        if cookie_reads is not None:cookie_reads.append(1)
        return {'sessionid':'test-only-cookie'}
    monkeypatch.setattr(module,'session_cookies',cookies)
    adapter=TradingViewQuoteAdapter()
    await adapter.client.aclose()
    adapter.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),follow_redirects=False)
    adapter.merge_window=window
    adapter.semaphore=asyncio.Semaphore(semaphore)
    return adapter

async def test_ten_unique_symbols_share_one_http_and_one_cookie_read(monkeypatch):
    symbols=['AAPL','NVDA','SPY','MSFT','AMZN','GOOGL','META','TSLA','QQQ','IWM']
    calls=[];reads=[]
    async def handler(request):
        body=json.loads(request.content)
        calls.append(body)
        assert request.url.host=='scanner.tradingview.com'
        assert request.headers.get('cookie')=='sessionid=test-only-cookie'
        assert requested(body)==symbols
        assert body['range']==[0,200]
        return batch_response(body)
    adapter=await make_adapter(handler,monkeypatch,reads)
    try:
        quotes=await asyncio.gather(*(adapter.quote(symbol) for symbol in symbols))
    finally:await adapter.close()
    assert len(calls)==1 and len(reads)==1
    assert all(quote['status']=='ok' for quote in quotes)
    assert [quote['data']['ticker'] for quote in quotes]==symbols

async def test_duplicate_and_late_same_symbol_reuse_inflight_entry_and_results_are_isolated(monkeypatch):
    calls=[];entered=asyncio.Event();release=asyncio.Event()
    async def handler(request):
        calls.append(json.loads(request.content));entered.set()
        await release.wait()
        return batch_response(calls[-1])
    adapter=await make_adapter(handler,monkeypatch,window=.03)
    try:
        first=asyncio.create_task(adapter.quote('NVDA'))
        second=asyncio.create_task(adapter.quote('NVDA'))
        await entered.wait()
        late=asyncio.create_task(adapter.quote('NVDA'))
        await asyncio.sleep(.01)
        assert len(calls)==1
        release.set()
        quotes=await asyncio.gather(first,second,late)
        assert len(calls)==1 and all(quote['status']=='ok' for quote in quotes)
        original=quotes[1]['data']['price']
        quotes[0]['data']['price']=1
        assert quotes[1]['data']['price']==quotes[2]['data']['price']==original
        assert quotes[0] is not quotes[1] and quotes[1] is not quotes[2]
    finally:await adapter.close()

async def test_listing_priority_dotted_ticker_and_otc_rejection(monkeypatch):
    async def handler(request):
        body=json.loads(request.content)
        return httpx.Response(200,json={'totalCount':6,'data':[
            row('OTC:BRK.B',close=1),
            row('AMEX:SPY',close=600),
            row('NYSE:SPY',close=601),
            row('NYSE:BRK.B',close=400),
            row('NASDAQ:NVDA',close=233.95),
            row('AMEX:IWM',close=200)],
        })
    adapter=await make_adapter(handler,monkeypatch)
    try:
        brk,spy,nvda,iwm=await asyncio.gather(*(adapter.quote(symbol) for symbol in ['BRK.B','SPY','NVDA','IWM']))
    finally:await adapter.close()
    assert brk['data']['tradingview_symbol']=='NYSE:BRK.B'
    assert brk['data']['regular']['price']==400 and brk['data']['listing_exchange']=='NYSE'
    assert spy['data']['tradingview_symbol']=='NYSE:SPY'
    assert nvda['data']['tradingview_symbol']=='NASDAQ:NVDA'
    assert iwm['data']['tradingview_symbol']=='AMEX:IWM'

async def test_twenty_one_symbols_are_split_in_twenty_and_range_follows_batch_size(monkeypatch):
    symbols=['A'+str(index) for index in range(21)]
    calls=[]
    async def handler(request):
        body=json.loads(request.content);calls.append(body)
        return batch_response(body)
    adapter=await make_adapter(handler,monkeypatch,window=.01)
    try:
        quotes=await asyncio.gather(*(adapter.quote(symbol) for symbol in symbols))
    finally:await adapter.close()
    assert [len(requested(body)) for body in calls]==[20,1]
    assert [body['range'] for body in calls]==[[0,400],[0,20]]
    assert calls[0]['filter2']['operator']=='or' and 'filter' in calls[1]
    assert all(quote['status']=='ok' for quote in quotes)
    assert [quote['data']['ticker'] for quote in quotes]==symbols

async def test_missing_and_bad_rows_do_not_contaminate_valid_symbols(monkeypatch):
    async def handler(request):
        body=json.loads(request.content)
        return httpx.Response(200,json={'totalCount':4,'data':[
            row('NASDAQ:AAPL'),
            row('NASDAQ:NVDA',close=None),
            row('OTC:TSLA'),
            {'s':None,'d':[]},
        ]})
    adapter=await make_adapter(handler,monkeypatch)
    try:
        aapl,nvda,ibm=await asyncio.gather(*(adapter.quote(symbol) for symbol in ['AAPL','NVDA','IBM']))
    finally:await adapter.close()
    assert aapl['status']=='ok' and aapl['data']['ticker']=='AAPL'
    assert nvda['status']=='unavailable' and nvda['data']['reason']==module.BAD_ROW_REASON
    assert ibm['status']=='unavailable' and ibm['data']['reason']==module.MISSING_REASON

async def test_bad_json_structure_and_non_200_are_unavailable(monkeypatch):
    async def bad_json(request):return httpx.Response(200,content=b'not-json')
    adapter=await make_adapter(bad_json,monkeypatch)
    try:
        quotes=await asyncio.gather(adapter.quote('AAPL'),adapter.quote('NVDA'))
        assert all(quote['status']=='unavailable' for quote in quotes)
    finally:await adapter.close()
    async def bad_shape(request):return httpx.Response(200,json={'data':'not-a-list'})
    adapter=await make_adapter(bad_shape,monkeypatch)
    try:
        assert (await adapter.quote('SPY'))['status']=='unavailable'
    finally:await adapter.close()
    seen=[]
    async def redirect(request):
        seen.append(request.url.host)
        return httpx.Response(302,headers={'Location':'https://other.example/'})
    adapter=await make_adapter(redirect,monkeypatch)
    try:
        quote=await adapter.quote('SPY')
        assert quote['status']=='unavailable' and seen==['scanner.tradingview.com']
        assert 'test-only-cookie' not in str(quote)
        assert 'cookie' not in {name.lower() for name in adapter.client.headers}
    finally:await adapter.close()

async def test_truncated_total_count_is_conservatively_unavailable(monkeypatch):
    async def handler(request):
        body=json.loads(request.content)
        return httpx.Response(200,json={'totalCount':7,'data':[row('NASDAQ:AAPL'),row('NASDAQ:NVDA')]})
    adapter=await make_adapter(handler,monkeypatch)
    try:
        quotes=await asyncio.gather(adapter.quote('AAPL'),adapter.quote('NVDA'))
    finally:await adapter.close()
    assert all(quote['status']=='unavailable' for quote in quotes)
    assert all(quote['data']['reason']==module.TRUNCATED_REASON for quote in quotes)

async def test_429_sets_cooldown_before_release_and_late_calls_skip_http(monkeypatch):
    calls=[]
    async def handler(request):
        calls.append(1);return httpx.Response(429)
    adapter=await make_adapter(handler,monkeypatch,window=.01)
    try:
        quotes=await asyncio.gather(*(adapter.quote(symbol) for symbol in ['SPY','QQQ','IWM']))
        assert len(calls)==1 and all(quote['status']=='unavailable' for quote in quotes)
        assert all(quote['data']['reason']==module.RATE_LIMIT_REASON for quote in quotes)
        late=await adapter.quote('DIA')
        assert late['status']=='unavailable' and len(calls)==1
    finally:await adapter.close()

async def test_queued_batch_rechecks_cooldown_and_sends_no_second_http(monkeypatch):
    symbols=['B'+str(index) for index in range(25)]
    calls=[]
    async def handler(request):
        calls.append(1);return httpx.Response(429)
    adapter=await make_adapter(handler,monkeypatch,window=.01,semaphore=1)
    try:
        quotes=await asyncio.gather(*(adapter.quote(symbol) for symbol in symbols))
    finally:await adapter.close()
    assert len(calls)==1
    assert all(quote['status']=='unavailable' for quote in quotes)

async def test_single_caller_cancel_keeps_same_and_other_symbols_alive(monkeypatch):
    entered=asyncio.Event();release=asyncio.Event();transport_cancelled=[]
    async def handler(request):
        entered.set()
        try:await release.wait()
        except asyncio.CancelledError:
            transport_cancelled.append(1);raise
        return batch_response(json.loads(request.content))
    adapter=await make_adapter(handler,monkeypatch,window=.02)
    try:
        first=asyncio.create_task(adapter.quote('AAPL'))
        second=asyncio.create_task(adapter.quote('AAPL'))
        other=asyncio.create_task(adapter.quote('NVDA'))
        await asyncio.wait_for(entered.wait(),1)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):await first
        assert not transport_cancelled
        release.set()
        kept,other_quote=await asyncio.gather(second,other)
        assert kept['status']=='ok' and other_quote['status']=='ok'
        assert not transport_cancelled
    finally:await adapter.close()

async def test_all_references_gone_cancels_http_and_symbol_can_requeue(monkeypatch):
    entered=asyncio.Event();transport_cancelled=asyncio.Event();calls=[]
    async def handler(request):
        calls.append(1)
        if len(calls)==1:
            entered.set()
            try:await asyncio.sleep(60)
            except asyncio.CancelledError:
                transport_cancelled.set();raise
        return batch_response(json.loads(request.content))
    adapter=await make_adapter(handler,monkeypatch,window=.01)
    try:
        task=asyncio.create_task(adapter.quote('NVDA'))
        await asyncio.wait_for(entered.wait(),1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
        await asyncio.wait_for(transport_cancelled.wait(),1)
        await asyncio.sleep(0);await asyncio.sleep(0)
        assert not adapter._batch_tasks
        quote=await adapter.quote('NVDA')
        assert quote['status']=='ok' and len(calls)==2
    finally:await adapter.close()

async def test_pending_capacity_is_bounded(monkeypatch):
    calls=[]
    async def handler(request):
        calls.append(1);return batch_response(json.loads(request.content))
    adapter=await make_adapter(handler,monkeypatch,window=5)
    tasks=[asyncio.create_task(adapter.quote('C'+str(index))) for index in range(256)]
    try:
        await asyncio.sleep(0);await asyncio.sleep(0)
        assert len(adapter._entries)==256
        overflow=await adapter.quote('OVER')
        assert overflow['status']=='unavailable' and overflow['data']['reason']==module.CAPACITY_REASON
        assert len(adapter._entries)==256
    finally:
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await adapter.close()
    assert not calls and not adapter._entries

async def test_close_during_merge_window_settles_pending_and_blocks_io(monkeypatch):
    calls=[]
    async def handler(request):
        calls.append(1);return batch_response(json.loads(request.content))
    adapter=await make_adapter(handler,monkeypatch,window=5)
    task=asyncio.create_task(adapter.quote('SPY'))
    try:
        await asyncio.sleep(0)
        await adapter.close()
        quote=await task
        assert quote['status']=='unavailable' and quote['data']['reason']==module.CLOSED_REASON
        after=await adapter.quote('SPY')
        assert after['status']=='unavailable' and after['data']['reason']==module.CLOSED_REASON
        assert not calls and not adapter._entries and not adapter._batch_tasks
    finally:await adapter.close()

async def test_close_inflight_settles_waiters_cancels_http_and_is_idempotent(monkeypatch):
    entered=asyncio.Event();transport_cancelled=asyncio.Event();calls=[]
    async def handler(request):
        calls.append(1);entered.set()
        try:await asyncio.sleep(60)
        except asyncio.CancelledError:
            transport_cancelled.set();raise
    adapter=await make_adapter(handler,monkeypatch,window=.01)
    tasks=[asyncio.create_task(adapter.quote(symbol)) for symbol in ['AAPL','NVDA']]
    try:
        await asyncio.wait_for(entered.wait(),1)
        await adapter.close()
        quotes=await asyncio.gather(*tasks)
        assert all(quote['status']=='unavailable' for quote in quotes)
        assert all(quote['data']['reason']==module.CLOSED_REASON for quote in quotes)
        await asyncio.wait_for(transport_cancelled.wait(),1)
        assert len(calls)==1
        await adapter.close()
        assert (await adapter.quote('AAPL'))['status']=='unavailable' and len(calls)==1
        assert not adapter._entries and not adapter._batch_tasks
    finally:await adapter.close()

async def test_close_while_second_batch_waits_for_semaphore(monkeypatch):
    entered=asyncio.Event();transport_cancelled=asyncio.Event();calls=[]
    async def handler(request):
        calls.append(1)
        if len(calls)==1:
            entered.set()
            try:await asyncio.sleep(60)
            except asyncio.CancelledError:
                transport_cancelled.set();raise
        return batch_response(json.loads(request.content))
    adapter=await make_adapter(handler,monkeypatch,window=.01,semaphore=1)
    first=[asyncio.create_task(adapter.quote(symbol)) for symbol in ['AAPL','NVDA']]
    try:
        await asyncio.wait_for(entered.wait(),1)
        second=[asyncio.create_task(adapter.quote(symbol)) for symbol in ['SPY','QQQ']]
        await asyncio.sleep(.04)
        assert len(adapter._batch_tasks)==2
        await adapter.close()
        quotes=await asyncio.gather(*(first+second))
        assert all(quote['status']=='unavailable' for quote in quotes)
        await asyncio.wait_for(transport_cancelled.wait(),1)
        assert len(calls)==1 and not adapter._batch_tasks
    finally:await adapter.close()

async def test_authentication_flag_follows_cookie_presence_without_leaking(monkeypatch):
    async def handler(request):return batch_response(json.loads(request.content))
    adapter=await make_adapter(handler,monkeypatch)
    try:
        quote=await adapter.quote('NVDA')
        assert quote['data']['authenticated_session'] is True
        assert 'test-only-cookie' not in json.dumps(quote)
        assert 'cookie' not in {name.lower() for name in adapter.client.headers}
    finally:await adapter.close()
    monkeypatch.setattr(module,'session_cookies',lambda:{})
    adapter=TradingViewQuoteAdapter()
    await adapter.client.aclose()
    adapter.client=httpx.AsyncClient(transport=httpx.MockTransport(handler),follow_redirects=False)
    try:
        quote=await adapter.quote('NVDA')
        assert quote['data']['authenticated_session'] is False
    finally:await adapter.close()

@pytest.mark.parametrize('failure',['cookie_oserror','transport_runtime_error'])
async def test_unexpected_worker_failure_settles_immediately_and_adapter_recovers(failure,monkeypatch):
    """Regression for unsettled-counterexample.json: an OSError from the cookie
    reader inside to_thread used to end _run_batch without settling the quote
    futures, so callers only got a result at the outer Service timeout. Any
    unhandled worker exception must settle the batch now, safely, and leave the
    adapter reusable for the same symbol."""
    secret='SYNTHETIC-PROVIDER-SECRET-7113'
    live={'failing':True};calls=[]
    def cookies():
        if failure=='cookie_oserror' and live['failing']:raise OSError('synthetic cookie store failure '+secret)
        return {'sessionid':'test-only-cookie'}
    async def handler(request):
        if failure=='transport_runtime_error' and live['failing']:raise RuntimeError('synthetic transport failure '+secret)
        body=json.loads(request.content);calls.append(body)
        return batch_response(body)
    adapter=await make_adapter(handler,monkeypatch,window=.01)
    # Patch after make_adapter: it installs its own fake cookie reader.
    monkeypatch.setattr(module,'session_cookies',cookies)
    try:
        started=asyncio.get_running_loop().time()
        quotes=await asyncio.wait_for(asyncio.gather(*(adapter.quote(symbol) for symbol in ['AAPL','NVDA'])),1)
        assert asyncio.get_running_loop().time()-started<1
        assert [quote['status'] for quote in quotes]==['unavailable','unavailable']
        assert all(quote['data']['reason']==module.CONNECTION_REASON for quote in quotes)
        assert all(quote['timestamp'] is None for quote in quotes)
        assert secret not in json.dumps(quotes)
        assert all('synthetic' not in str(quote['data']['reason']) for quote in quotes)
        await asyncio.sleep(0);await asyncio.sleep(0)
        assert not adapter._entries and not adapter._batch_tasks
        live['failing']=False
        recovered=await asyncio.wait_for(adapter.quote('AAPL'),1)
        assert recovered['status']=='ok' and recovered['data']['ticker']=='AAPL'
        assert len(calls)==1
    finally:await adapter.close()
