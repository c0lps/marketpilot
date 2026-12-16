import math
from urllib.parse import quote
from datetime import datetime,timezone
from .market_catalog import GLOBAL_SYMBOLS
from ..models import envelope

PERIODS={'1m':('1m','1d'),'1d':('1d','6mo'),'1wk':('1wk','2y')}
_OHLC=('open','high','low','close')
_BAR_KEYS=_OHLC+('volume',)

def _is_number(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return False
    try:return math.isfinite(value)
    except (OverflowError,TypeError,ValueError):return False

def _is_timestamp(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return False
    try:
        if not math.isfinite(value) or value<=0:return False
        datetime.fromtimestamp(value,timezone.utc)
    except (OverflowError,OSError,ValueError,TypeError):return False
    return True

def _column(values,key):
    column=values.get(key)
    return column if isinstance(column,(list,tuple)) else None

def _volume(value):
    'Return (value,is_invalid); missing None is unavailable, not invalid.'
    if value is None:return None,False
    if not _is_number(value) or value<0:return None,True
    return value,False

def _invalid():
    raise ValueError('invalid_market_history')

def parse_history(payload,symbol,interval):
    if not isinstance(payload,dict):_invalid()
    chart=payload.get('chart')
    if not isinstance(chart,dict) or chart.get('error'):_invalid()
    result=chart.get('result')
    if not isinstance(result,list) or not result or not isinstance(result[0],dict):_invalid()
    data=result[0]
    meta=data.get('meta',{})
    if not isinstance(meta,dict):_invalid()
    if 'symbol' in meta and meta['symbol']!=symbol:_invalid()
    indicators=data.get('indicators')
    if not isinstance(indicators,dict):_invalid()
    quotes=indicators.get('quote')
    if not isinstance(quotes,list) or not quotes or not isinstance(quotes[0],dict):_invalid()
    values=quotes[0]
    timestamps=data.get('timestamp')
    if not isinstance(timestamps,list):_invalid()

    invalid_bar_rows=invalid_volume_rows=0
    groups={}
    volume_column=_column(values,'volume')
    malformed_volume_column=values.get('volume') is not None and volume_column is None
    for i,ts in enumerate(timestamps):
        if not _is_timestamp(ts):
            invalid_bar_rows+=1;continue
        bar={}
        for key in _OHLC:
            column=_column(values,key)
            if column is None or i>=len(column) or not _is_number(column[i]):
                bar=None;break
            bar[key]=column[i]
        if bar is None:
            invalid_bar_rows+=1;continue
        if bar['high']<max(bar['open'],bar['close'],bar['low']) or bar['low']>min(bar['open'],bar['close']):  # keep provider range consistency
            invalid_bar_rows+=1;continue
        raw_volume=volume_column[i] if volume_column is not None and i<len(volume_column) else None
        volume,volume_invalid=_volume(raw_volume)
        if volume_invalid or malformed_volume_column:invalid_volume_rows+=1
        groups.setdefault(ts,[]).append(tuple(bar[k] for k in _OHLC)+(volume,))

    bars=[];conflicting_timestamps=duplicate_rows=0
    for ts in sorted(groups):
        rows=groups[ts]
        distinct=set(rows)
        if len(distinct)!=1:
            conflicting_timestamps+=1;continue
        duplicate_rows+=len(rows)-1
        bars.append(dict(time=ts,**dict(zip(_BAR_KEYS,next(iter(distinct))))))
    if not bars:raise ValueError('no_valid_market_bars')

    validation=dict(invalid_bar_rows=invalid_bar_rows,invalid_volume_rows=invalid_volume_rows,
                    conflicting_timestamps=conflicting_timestamps,duplicate_rows=duplicate_rows)
    dropped=invalid_bar_rows or invalid_volume_rows or conflicting_timestamps
    return envelope({'symbol':symbol,'interval':interval,'bars':bars,
                     'exchange_timezone':meta.get('exchangeTimezoneName'),
                     'adjustment':'provider raw OHLC; not total returns',
                     'volume_note':'provider volume; missing remains unavailable',
                     'history_validation':validation},
                    'Yahoo Finance','provider delay unverified',status='partial' if dropped else 'ok',
                    timestamp=datetime.fromtimestamp(bars[-1]['time'],timezone.utc).isoformat())

class GlobalMarketHistory:
    def __init__(self,http):self.http=http
    async def history(self,symbol,interval):
        if symbol not in GLOBAL_SYMBOLS:raise ValueError('unsupported_global_market')
        if interval not in PERIODS:raise ValueError('unsupported_market_interval')
        provider_interval,period=PERIODS[interval]
        r=await self.http.get('https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol,safe=''),params={'interval':provider_interval,'range':period,'includePrePost':'true'})
        return parse_history(r.json(),symbol,interval)
