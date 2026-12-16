"""Official daily closes. The CSV has a date, never a verified trade timestamp."""
import asyncio,csv,io,math
from datetime import datetime
from zoneinfo import ZoneInfo
from ..models import envelope

URLS={s:f'https://cdn.cboe.com/api/global/us_indices/daily_prices/{name}_History.csv'
      for s,name in [('^VIX','VIX'),('^VIX3M','VIX3M')]}

def parse_daily(text,symbol):
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not {'DATE','CLOSE'}.issubset(reader.fieldnames or []):raise ValueError('daily_columns_missing')
    today=datetime.now(ZoneInfo('America/New_York')).date();rows={}
    for row in reader:
        day=datetime.strptime(row['DATE'],'%m/%d/%Y').date()
        value=float(row['CLOSE'])
        if day>today or not math.isfinite(value) or value<=0:raise ValueError('invalid_daily_quote')
        if day.isoformat() in rows and rows[day.isoformat()]!=value:raise ValueError('conflicting_daily_quote')
        rows[day.isoformat()]=value
    if not rows:raise ValueError('daily_quotes_missing')
    days=sorted(rows);quotes={}
    for i,day in enumerate(days[-12:],start=max(0,len(days)-12)):
        previous=rows[days[i-1]] if i else None
        data={'symbol':symbol,'value':rows[day],'previous_close':previous,
              'previous_as_of':days[i-1] if i else None,
              'change':rows[day]-previous if previous else None,
              'change_pct':(rows[day]/previous-1)*100 if previous else None,
              'as_of':day,'source_url':URLS[symbol],'contract':symbol.lstrip('^')+' official daily close',
              'observation_basis':'daily_close','source_time_available':False,
              'source_time_note':'官方文件只提供交易日期；未提供精确成交时点。',
              'reference':'previous published daily close','sparkline':[]}
        q=envelope(data,'Cboe official daily closes','historical daily close; not intraday',
                   status='stale' if (today-datetime.fromisoformat(day).date()).days>7 else 'ok')
        q['timestamp']=None
        quotes[day]=q
    return quotes

def aligned_closes(bundle):
    series=bundle['data']['series'];days=sorted(set(series['^VIX'])&set(series['^VIX3M']))
    if not days:raise ValueError('daily_session_mismatch')
    day=days[-1]
    a,b=series['^VIX'][day],series['^VIX3M'][day]
    # Common previous observation is mandatory for the ratio change.
    import copy
    a,b=copy.deepcopy(a),copy.deepcopy(b)
    previous=days[-2] if len(days)>1 else None
    for symbol,q in [('^VIX',a),('^VIX3M',b)]:
        q['data']['previous_close']=series[symbol][previous]['data']['value'] if previous else None
        q['data']['previous_as_of']=previous
        if bundle['status']=='stale':q.update(status='stale',delay_level='stale')
    return a,b

class CboeDailyAdapter:
    def __init__(self,http):self.http=http
    async def fetch(self):
        async def load(symbol,url):
            r=await self.http.get(url)
            return symbol,await asyncio.to_thread(parse_daily,r.text,symbol)
        results=await asyncio.gather(*(load(symbol,url) for symbol,url in URLS.items()),return_exceptions=True)
        for result in results:
            if isinstance(result,BaseException):raise result
        series=dict(results)
        if not set(series['^VIX'])&set(series['^VIX3M']):raise ValueError('daily_session_mismatch')
        result=envelope({'series':series},'Cboe official daily closes','historical daily close; not intraday')
        result['timestamp']=None
        return result
