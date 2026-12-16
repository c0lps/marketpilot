"""Latest quoted risk proxies, futures and US dollar/rate indicators. No weekly/monthly series."""
import asyncio,copy,math
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote
from ..models import envelope
from .market_catalog import GLOBAL_SYMBOLS,GLOBAL_MARKETS
from .source_health import failure
from .http import SourceError
from .yahoo_quote_batch import YahooQuoteBatch

PRIMARY_BUDGET = 1.5  # 主源总预算：含合并/排队/流式/解析与同源 chart 回退

FUTURES=[('ES=F','标普500期货','点'),('NQ=F','纳指100期货','点'),('YM=F','道指期货','点'),('RTY=F','罗素2000期货','点'),('CL=F','WTI 原油','$ / 桶'),('GC=F','黄金期货','$ / 盎司'),('ZN=F','10年美债期货','点')]
MONETARY=[('DX-Y.NYB','美元指数 DXY','点'),('EURUSD=X','欧元 / 美元','USD/EUR'),('GBPUSD=X','英镑 / 美元','USD/GBP'),('JPY=X','美元 / 日元','JPY/USD'),('^TNX','美债10年收益率','%'),('^IRX','13周国库券贴现率','%'),('CHF=X','美元 / 瑞郎','CHF/USD')]
ALLOWED=GLOBAL_SYMBOLS|{s for s,_,_ in FUTURES+MONETARY}|{'^VIX','^VIX3M','HYG','RSP','SPY'}
RATE_SYMBOLS=frozenset(row['symbol'] for row in GLOBAL_MARKETS if row['group']=='bonds' and row['unit']=='%')

def _supports_batch(http):
    # 共享 Http 才启用批量；测试/轻量替身若只暴露 .get，或按实例覆盖了 .get，
    # 说明调用方显式替换了单请求语义，保留原有 chart 路径。
    return (all(hasattr(http,name) for name in ('client','semaphore','cooldowns'))
            and callable(getattr(http.client,'stream',None))
            and 'get' not in getattr(http,'__dict__',{}))

def _finite_number(value):
    if not isinstance(value,(int,float)) or isinstance(value,bool):return False
    try:return math.isfinite(value)
    except OverflowError:return False

def normalize_quote_details(result):
    """Copy/validate Yahoo supplemental fields, including legacy cache replies.

    A day range must contain its regular quote. Do not derive a replacement
    from minute bars (their session may differ), or rewrite source/cache time.
    """
    if not isinstance(result,dict) or result.get('source')!='Yahoo Finance':return result
    original=result.get('data')
    fields=('day_high','day_low','open','volume')
    if not isinstance(original,dict) or not any(key in original for key in fields):return result
    data=dict(original)
    notes=list(data.get('detail_diagnostics',[])) if isinstance(data.get('detail_diagnostics',[]),list) else []
    invalid=[]
    for key in fields:
        value=data.get(key)
        if value is not None and (not _finite_number(value) or (key=='volume' and value<0)):
            data[key]=None;invalid.append(key)
    if invalid:
        note={'fields':invalid,'code':'invalid_numeric'}
        if note not in notes:notes.append(note)
    high,low,value=data.get('day_high'),data.get('day_low'),data.get('value')
    if high is not None and low is not None and (high<low or (_finite_number(value) and not low<=value<=high)):
        data['day_high']=data['day_low']=None
        note={'fields':['day_high','day_low'],'code':'inconsistent_day_range'}
        if note not in notes:notes.append(note)
    if notes:data['detail_diagnostics']=notes
    return dict(result,data=data)

def parse_quote(payload,symbol):
    chart=payload['chart']
    if chart.get('error'):
        raise SourceError('symbol_missing' if chart['error'].get('code')=='Not Found' else 'invalid_data')
    meta=chart['result'][0]['meta']
    value=meta.get('regularMarketPrice');ts=meta.get('regularMarketTime');prev=meta.get('previousClose')
    is_rate=symbol in RATE_SYMBOLS
    if not _finite_number(value) or (not is_rate and value<=0) or not _finite_number(ts) or ts<=0:raise ValueError('latest_quote_missing')
    if prev is not None and (not _finite_number(prev) or (not is_rate and prev<=0)):prev=None
    change=value-prev if prev is not None else None
    change_pct=(value/prev-1)*100 if prev is not None and prev>0 else None
    if not _finite_number(change):change=None
    if not _finite_number(change_pct):change_pct=None
    try:stamp=datetime.fromtimestamp(ts,timezone.utc)
    except (ValueError,OverflowError,OSError):raise ValueError('latest_quote_missing') from None
    timestamp=stamp.isoformat()
    return normalize_quote_details(envelope({'symbol':symbol,'value':value,'previous_close':prev,'change':change,
                     'change_pct':change_pct,'contract':meta.get('shortName'),
                     'as_of':stamp.astimezone(ZoneInfo('America/New_York')).date().isoformat(),
                     'source_url':'https://finance.yahoo.com/quote/'+quote(symbol,safe='')+'/',
                     'reference':'provider previousClose; not range-start chartPreviousClose',
                     'day_high':meta.get('regularMarketDayHigh'),'day_low':meta.get('regularMarketDayLow'),
                     'open':meta.get('regularMarketOpen'),'volume':meta.get('regularMarketVolume'),
                     'exchange_timezone':meta.get('exchangeTimezoneName'),'sparkline':quote_sparkline(payload)},
                    'Yahoo Finance','provider delay unverified',timestamp=timestamp))

def quote_sparkline(payload):
    # Spark 的 close 样本可能缺失或整段不是数组；只跳过无法使用的样本，
    # 不让可选 sparkline 影响有效的主报价元数据。
    try:
        result=payload['chart']['result'][0]
        quote=result.get('indicators',{}).get('quote',[{}])[0]
        close=quote.get('close',[]) if isinstance(quote,dict) else []
        stamps=result.get('timestamp',[])
        if not isinstance(stamps,list) or not isinstance(close,list):return []
        points=[{'time':t,'value':v} for t,v in zip(stamps,close) if _finite_number(v)]
    except (KeyError,IndexError,TypeError,AttributeError):return []
    if len(points)>80:
        step=(len(points)-1)/79;points=[points[round(i*step)] for i in range(80)]
    return points

class MarketSentimentAdapter:
    def __init__(self,http,fallback=None):
        self.http=http;self.fallback=fallback
        # 只有完整的共享 Http 才启用 Spark 批量；仅暴露 .get 的轻量测试替身
        # 保留原有 chart 路径（兼容旧契约）。
        self.batch=None
        if _supports_batch(http):
            try:self.batch=YahooQuoteBatch(http,parse_quote)
            except Exception:self.batch=None
    async def close(self):
        if self.batch is not None:await self.batch.close()
        self.batch=None
    async def _chart(self,symbol,timeout):
        r=await asyncio.wait_for(self.http.get('https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol,safe=''),
                            params={'range':'1d','interval':'1m','includePrePost':'true'}),timeout)
        return parse_quote(r.json(),symbol)
    async def _alternate(self,symbol,diagnostics):
        if self.fallback:
            try:
                alternate=await asyncio.wait_for(self.fallback(symbol),2.0)
                if alternate and alternate.get('status') in ('ok','partial','stale') and alternate.get('data',{}).get('value') is not None:
                    alternate=copy.deepcopy(alternate)
                    alternate['fallback']={'from':'Yahoo Finance','reason':diagnostics[0]['code']}
                    alternate['diagnostics']=diagnostics
                    return alternate
                if alternate:diagnostics.extend(alternate.get('diagnostics',[]))
            except Exception as exc:diagnostics.append(failure('备用来源',exc))
        result=envelope({'symbol':symbol,'value':None,'reason':diagnostics[0]['message']},'Yahoo Finance','unknown','unavailable')
        result.update(timestamp=None,diagnostics=diagnostics)
        return result
    async def latest(self,symbol):
        if symbol not in ALLOWED:raise ValueError('unsupported_dashboard_symbol')
        diagnostics=[]
        loop=asyncio.get_running_loop();started=loop.time()
        if self.batch is not None and _supports_batch(self.http):
            try:
                return await asyncio.wait_for(self.batch.quote(symbol),PRIMARY_BUDGET)
            except asyncio.CancelledError:raise
            except SourceError as exc:
                diagnostics.append(failure('Yahoo Finance',exc))
                if exc.code in ('rate_limited','source_backoff'):
                    # 同一 Yahoo 主机已在共享退避中，chart 请求只会放大限流。
                    return await self._alternate(symbol,diagnostics)
            except Exception as exc:diagnostics.append(failure('Yahoo Finance',exc))
            remaining=PRIMARY_BUDGET-(loop.time()-started)
            if remaining>0.001:
                try:
                    result=await self._chart(symbol,remaining)
                    data=dict(result.get('data') or {})
                    data['quote_transport']='yahoo_chart'
                    result=dict(result,data=data)
                    result['interface_fallback']={'from':'yahoo_spark','to':'yahoo_chart','same_provider':True}
                    if diagnostics:result['diagnostics']=diagnostics
                    return result
                except asyncio.CancelledError:raise
                except Exception as exc:diagnostics.append(failure('Yahoo Finance',exc))
        else:
            try:return await self._chart(symbol,PRIMARY_BUDGET)
            except asyncio.CancelledError:raise
            except Exception as exc:diagnostics.append(failure('Yahoo Finance',exc))
        return await self._alternate(symbol,diagnostics)

def item(key,label,source,unit,note='',**extra):
    data=source.get('data',{})
    return dict(id=key,label=label,value=data.get('value'),change=data.get('change'),change_pct=data.get('change_pct'),unit=unit,
                timestamp=source.get('timestamp'),as_of=data.get('as_of'),source=source.get('source'),
                source_url=data.get('source_url'),status=source.get('status','unavailable'),delay=source.get('delay'),
                contract=data.get('contract'),note=note,diagnostics=source.get('diagnostics',[]),
                fallback=source.get('fallback'),observation_basis=data.get('observation_basis'),retrieved_at=source.get('retrieved_at'),**extra)

def aligned_pair(a,b,kind):
    da,db=a.get('data',{}),b.get('data',{})
    if not da.get('as_of') or da.get('as_of')!=db.get('as_of'):raise ValueError('quote_session_mismatch')
    if a.get('status') not in ('ok','partial','stale') or b.get('status') not in ('ok','partial','stale'):raise ValueError('missing_quote')
    if da.get('observation_basis')!=db.get('observation_basis'):raise ValueError('quote_basis_mismatch')
    if kind=='term':
        if not da.get('value') or not db.get('value'):raise ValueError('missing_volatility')
        value=da['value']/db['value']
        change=da['previous_close']/db['previous_close'] if da.get('previous_close') and db.get('previous_close') else None
        change=value-change if change is not None else None
        if da.get('observation_basis')=='daily_close' and da.get('previous_as_of')!=db.get('previous_as_of'):change=None
    else:
        if da.get('change_pct') is None or db.get('change_pct') is None:raise ValueError('missing_comparison_close')
        value=da['change_pct']-db['change_pct'];change=None
    sources=list(dict.fromkeys([a['source'],b['source']]))
    timestamps=[a.get('timestamp'),b.get('timestamp')]
    result=envelope({'value':value,'change':change,'as_of':da['as_of'],'source_url':da.get('source_url'),
                     'observation_basis':da.get('observation_basis'),
                     'inputs':[{'symbol':d.get('symbol'),'timestamp':s.get('timestamp'),'value':d.get('value'),'as_of':d.get('as_of'),'source':s.get('source'),'source_url':d.get('source_url')} for d,s in [(da,a),(db,b)]]},
                    ' + '.join(sources)+' · '+('VIX/VIX3M' if kind=='term' else 'RSP/SPY'),
                    'historical daily close; not intraday' if da.get('observation_basis')=='daily_close' else 'per input quote; provider delay unverified',
                    status='stale' if 'stale' in (a['status'],b['status']) else 'ok')
    result['timestamp']=min(timestamps) if all(timestamps) else None
    result['diagnostics']=[d for q in (a,b) for d in q.get('diagnostics',[])]
    if a.get('fallback') or b.get('fallback'):
        result['fallback']={'from':' + '.join(dict.fromkeys(q['fallback']['from'] for q in (a,b) if q.get('fallback'))),'reason':'aligned_fallback_inputs'}
    return result
