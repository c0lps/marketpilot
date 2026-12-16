"""TradingView scanner snapshots using a local same-origin desktop session.
Only sessionid/sessionid_sign are read in memory; never log/store their values.
Scanner timestamps are not verified trade timestamps and remain null.

Requests for concurrent symbols are merged inside a short window: each unique
ticker gets one shared pending/inflight entry, one batch performs a single
scanner HTTP request, and every caller receives its own deep-copied envelope.
"""
import asyncio,copy,math,sqlite3,time
from dataclasses import dataclass,field
from pathlib import Path
import httpx
from ..network import external_client
from ..models import envelope,ticker
COLUMNS=['name','description','close','change','change_abs','open','high','low','volume','exchange','currency','update_mode','premarket_close','premarket_change','premarket_change_abs','premarket_time','postmarket_close','postmarket_change','postmarket_change_abs','postmarket_time']

SCANNER_URL='https://scanner.tradingview.com/america/scan'
ACCEPTED_EXCHANGES=('NASDAQ','NYSE','AMEX','CBOE')
MAX_BATCH_SIZE=20
MAX_TRACKED_SYMBOLS=256
MERGE_WINDOW=0.01
COOLDOWN_SECONDS=60
RATE_LIMIT_REASON='TradingView 正在限流，稍后重试。'
UNAVAILABLE_REASON='TradingView 报价暂不可用，请核对登录状态。'
MISSING_REASON='TradingView 未返回该美股或ETF代码的报价。'
CONNECTION_REASON='TradingView 报价连接失败，请稍后重试。'
CLOSED_REASON='TradingView 报价服务已关闭。'
CAPACITY_REASON='TradingView 报价请求过多，请稍后重试。'
TRUNCATED_REASON='TradingView 返回结果被截断，报价暂不可用。'
BAD_ROW_REASON='TradingView 返回的报价数据无效，请稍后重试。'
STRUCTURE_REASON='TradingView 报价数据格式异常，请稍后重试。'

def session_cookies():
    path=Path.home()/'Library/Application Support/TradingView/Cookies'
    if not path.exists():return {}
    try:
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1) as db:
            return {name:value for name,value in db.execute("SELECT name,value FROM cookies WHERE host_key IN ('.tradingview.com','tradingview.com') AND name IN ('sessionid','sessionid_sign')") if value}
    except sqlite3.Error:return {}

def finite(value):return isinstance(value,(int,float)) and math.isfinite(value)

def parse_quote(symbol,row,authenticated):
    d=dict(zip(COLUMNS,row['d']));price=d.get('close')
    if not finite(price) or price<=0:raise ValueError('quote_price_missing')
    change=d.get('change_abs');prev=price-change if finite(change) and price-change>0 else None
    regular={'price':price,'change':change if finite(change) else None,'change_pct':d.get('change'),'timestamp':None,'reference':'TradingView previous regular-session close'}
    extended=[]
    for prefix,name in [('premarket','pre'),('postmarket','post')]:
        ep=d.get(prefix+'_close');start=d.get(prefix+'_time')
        if finite(ep) and ep>0 and finite(start):extended.append({'price':ep,'change':d.get(prefix+'_change_abs'),'change_pct':d.get(prefix+'_change'),'timestamp':None,'session':name,'session_start_epoch':start,'reference':'previous regular-session close' if name=='pre' else 'last regular-session price'})
    ext=max(extended,key=lambda x:x['session_start_epoch']) if extended else None
    mode=d.get('update_mode') or 'unknown';delay='15 minutes' if mode=='delayed_streaming_900' else 'streaming mode; latency unmeasured' if mode=='streaming' else 'provider delay unverified'
    data={'ticker':symbol,'name':d.get('description'),'currency':d.get('currency'),'price':ext['price'] if ext else price,'change_pct':((ext['price']/prev-1)*100 if prev else None) if ext else d.get('change'),'previous_close':prev,'regular':regular,'extended':ext,'day_open':d.get('open'),'day_high':d.get('high'),'day_low':d.get('low'),'regular_volume':d.get('volume'),'update_mode':mode,'authenticated_session':authenticated,'tradingview_symbol':row['s'],'listing_exchange':d.get('exchange'),'session':'provider regular-session snapshot','source_time_available':False,'source_time_note':'Scanner exposes snapshot values, not a verified last-trade timestamp. Extended time fields are session anchors, not quote timestamps.','source_url':'https://www.tradingview.com/symbols/'+row['s'].replace(':','-')+'/'}
    result=envelope(data,'TradingView authenticated scanner' if authenticated else 'TradingView scanner (anonymous)',delay)
    result['timestamp']=None;result['delay_level']='delayed' if mode=='delayed_streaming_900' else 'unknown'
    return result

def request_body(symbols):
    """One original-style filter body for a lone symbol, OR filter2 otherwise."""
    query={'query':{'types':[]}}
    if len(symbols)==1:
        return {'filter':[{'left':'name','operation':'equal','right':symbols[0]}],'symbols':query,'columns':COLUMNS,'range':[0,20]}
    operands=[{'expression':{'left':'name','operation':'equal','right':symbol}} for symbol in symbols]
    return {'filter2':{'operator':'or','operands':operands},'symbols':query,'columns':COLUMNS,'range':[0,20*len(symbols)]}

def select_rows(rows,symbols):
    """Pick the highest-priority accepted US listing per requested ticker.
    Malformed rows are skipped locally so one bad row cannot hurt other symbols.
    """
    grouped={}
    for row in rows:
        if not isinstance(row,dict):continue
        full=row.get('s')
        if not isinstance(full,str) or ':' not in full:continue
        exchange,name=full.split(':',1)
        if exchange not in ACCEPTED_EXCHANGES or name not in symbols:continue
        grouped.setdefault(name,[]).append(row)
    return {name:sorted(rows,key=lambda r:ACCEPTED_EXCHANGES.index(r['s'].split(':')[0]))[0] for name,rows in grouped.items()}

@dataclass
class _Entry:
    symbol:str
    future:asyncio.Future
    refs:int=1
    batch:'_Batch|None'=None
    submitted:bool=False

@dataclass
class _Batch:
    entries:list=field(default_factory=list)
    task:'asyncio.Task|None'=None

class TradingViewQuoteAdapter:
    def __init__(self):
        self.client=external_client(timeout=8,follow_redirects=False,headers={'User-Agent':'Mozilla/5.0','Origin':'https://www.tradingview.com','Referer':'https://www.tradingview.com/'})
        self.semaphore=asyncio.Semaphore(3);self.cooldown=0.
        self.merge_window=MERGE_WINDOW
        self.closed=False
        self._entries={}
        self._flush_task=None
        self._batch_tasks=set()
    async def quote(self,symbol):
        symbol=ticker(symbol)
        if self.closed:return self.unavailable(symbol,CLOSED_REASON)
        if time.monotonic()<self.cooldown:return self.unavailable(symbol,RATE_LIMIT_REASON)
        entry=self._entries.get(symbol)
        if entry is None:
            if len(self._entries)>=MAX_TRACKED_SYMBOLS:return self.unavailable(symbol,CAPACITY_REASON)
            entry=_Entry(symbol,asyncio.get_running_loop().create_future())
            self._entries[symbol]=entry
            self._ensure_flush()
        else:
            entry.refs+=1
        try:
            # shield: one caller's cancellation must never cancel the shared work.
            return copy.deepcopy(await asyncio.shield(entry.future))
        finally:
            self._release(entry)
    def _ensure_flush(self):
        if self.closed:return
        if self._flush_task is not None and not self._flush_task.done():return
        self._flush_task=asyncio.create_task(self._flush())
    async def _flush(self):
        me=asyncio.current_task()
        try:
            while True:
                if not any(not entry.submitted for entry in self._entries.values()):return
                await asyncio.sleep(self.merge_window)
                if self.closed:return
                pending=[entry for entry in self._entries.values() if not entry.submitted]
                if not pending:return
                self._dispatch(pending[:MAX_BATCH_SIZE])
        finally:
            if self._flush_task is me:self._flush_task=None
    def _dispatch(self,entries):
        batch=_Batch(list(entries))
        for entry in batch.entries:
            entry.submitted=True;entry.batch=batch
        task=asyncio.create_task(self._run_batch(batch))
        batch.task=task
        self._batch_tasks.add(task)
        task.add_done_callback(self._batch_finished)
    def _batch_finished(self,task):
        self._batch_tasks.discard(task)
        if not task.cancelled():task.exception()
    def _release(self,entry):
        entry.refs-=1
        if entry.refs>0:return
        if self._entries.get(entry.symbol) is not entry:return
        # Identity-checked cleanup: a fresh entry for the same symbol must survive.
        del self._entries[entry.symbol]
        batch=entry.batch
        if not entry.future.done():entry.future.cancel()
        if batch is None:return
        if all(other.refs<=0 for other in batch.entries):
            task=batch.task
            if task is not None and not task.done():task.cancel()
    def _settle(self,entry,result):
        if not entry.future.done():entry.future.set_result(result)
        if self._entries.get(entry.symbol) is entry:del self._entries[entry.symbol]
    def _settle_all(self,batch,reason):
        for entry in batch.entries:self._settle(entry,self.unavailable(entry.symbol,reason))
    async def _run_batch(self,batch):
        cookies={};headers={}
        try:
            async with self.semaphore:
                if self.closed:
                    self._settle_all(batch,CLOSED_REASON);return
                if time.monotonic()<self.cooldown:
                    self._settle_all(batch,RATE_LIMIT_REASON);return
                if all(entry.refs<=0 for entry in batch.entries):return
                cookies.update(await asyncio.to_thread(session_cookies))
                if self.closed:
                    self._settle_all(batch,CLOSED_REASON);return
                headers['Cookie']='; '.join(name+'='+value for name,value in cookies.items())
                body=request_body([entry.symbol for entry in batch.entries])
                try:
                    response=await self.client.post(SCANNER_URL,json=body,headers=headers)
                except (httpx.HTTPError,ValueError):
                    self._settle_all(batch,CONNECTION_REASON);return
                if response.status_code==429:
                    # Set the cooldown before the semaphore is released so queued
                    # batches stop instead of firing more requests.
                    self.cooldown=time.monotonic()+COOLDOWN_SECONDS
                    self._settle_all(batch,RATE_LIMIT_REASON);return
                if response.status_code!=200:
                    self._settle_all(batch,UNAVAILABLE_REASON);return
                try:
                    payload=response.json()
                    if not isinstance(payload,dict):raise TypeError('payload')
                    rows=payload.get('data');total=payload.get('totalCount')
                    if not isinstance(rows,list):raise TypeError('rows')
                except (ValueError,TypeError):
                    self._settle_all(batch,STRUCTURE_REASON);return
                self._settle_rows(batch,rows,total,'sessionid' in cookies)
        except asyncio.CancelledError:
            # Cancellation keeps its meaning: nobody is left to settle here.
            raise
        except Exception:
            # Unexpected worker failure (e.g. cookie reader OSError or a
            # transport error outside the handled classes). Never let waiters
            # hang until the outer Service timeout; settle the whole batch
            # with a generic connection reason and keep the exception text
            # out of every result.
            self._settle_all(batch,CONNECTION_REASON)
        finally:
            cookies.clear();headers.clear()
    def _settle_rows(self,batch,rows,total,authenticated):
        if isinstance(total,(int,float)) and total>len(rows):
            # Pagination truncation: never present a partial result as complete.
            self._settle_all(batch,TRUNCATED_REASON);return
        symbols=[entry.symbol for entry in batch.entries]
        selected=select_rows(rows,symbols)
        for entry in batch.entries:
            row=selected.get(entry.symbol)
            if row is None:
                self._settle(entry,self.unavailable(entry.symbol,MISSING_REASON));continue
            try:
                result=parse_quote(entry.symbol,row,authenticated)
            except (ValueError,KeyError,TypeError,IndexError):
                result=self.unavailable(entry.symbol,BAD_ROW_REASON)
            self._settle(entry,result)
    def unavailable(self,symbol,reason):
        result=envelope({'ticker':symbol,'price':None,'reason':reason},'TradingView scanner','unknown','unavailable');result['timestamp']=None;return result
    async def close(self):
        if self.closed:return
        self.closed=True
        for entry in list(self._entries.values()):
            self._settle(entry,self.unavailable(entry.symbol,CLOSED_REASON))
        self._entries.clear()
        tasks=[task for task in [self._flush_task,*self._batch_tasks] if task is not None]
        for task in tasks:
            if not task.done():task.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)
        self._flush_task=None;self._batch_tasks.clear()
        await self.client.aclose()
