"""Read-only TradingView option-chain scanner. No trade feed is implied."""
import asyncio,math,time
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
import httpx
from .tradingview_quote import session_cookies
from ..models import envelope,ticker
FIELDS=['ask','bid','currency','delta','expiration','gamma','iv','option-type','rho','root','strike','theoPrice','theta','vega','bid_iv','ask_iv','volume','open_interest','close','change','update_mode','contract_multiplier']

def numeric(value):return float(value) if isinstance(value,(int,float)) and math.isfinite(value) else None

def parse_contract(row,fields):
    d=dict(zip(fields,row.get('f',[])));kind=d.get('option-type');strike=numeric(d.get('strike'))
    try:
        raw=str(d.get('expiration'));expiry=date(int(raw[:4]),int(raw[4:6]),int(raw[6:8])).isoformat()
    except (ValueError,TypeError):return None
    if kind not in ('call','put') or strike is None:return None
    bid=numeric(d.get('bid'));ask=numeric(d.get('ask'));valid=bid is not None and ask is not None and 0<=bid<=ask
    mid=(bid+ask)/2 if valid else None;volume=numeric(d.get('volume'));oi=numeric(d.get('open_interest'))
    return {'symbol':row['s'],'root':d.get('root'),'type':kind,'expiration':expiry,'strike':strike,'currency':d.get('currency'),'bid':bid,'ask':ask,'mid':mid,'spread':ask-bid if valid else None,'spread_pct':(ask-bid)/mid*100 if valid and mid>0 else None,'quote_valid':valid,'last':numeric(d.get('close')),'change_pct':numeric(d.get('change')),'volume':volume if volume is not None and volume>=0 else None,'oi':oi if oi is not None and oi>=0 else None,'iv':numeric(d.get('iv')),'bid_iv':numeric(d.get('bid_iv')),'ask_iv':numeric(d.get('ask_iv')),'delta':numeric(d.get('delta')),'gamma':numeric(d.get('gamma')),'theta':numeric(d.get('theta')),'vega':numeric(d.get('vega')),'rho':numeric(d.get('rho')),'theoretical':numeric(d.get('theoPrice')),'multiplier':numeric(d.get('contract_multiplier')),'update_mode':d.get('update_mode') or 'unknown','timestamp':None,'premium':None,'unusual':False}

def pack(symbol,underlying,contracts,total,received):
    modes=sorted({c['update_mode'] for c in contracts});complete=received==total and len(contracts)==total
    expirations=sorted({c['expiration'] for c in contracts})
    count={k:sum(c[k] is not None for c in contracts) for k in ('volume','oi','last','iv','delta','gamma')}
    delay='15 minutes' if modes and all(m=='delayed_streaming_900' for m in modes) else 'mixed/unknown per-contract update mode' if len(modes)!=1 or modes==['unknown'] else 'streaming mode; latency unmeasured'
    result=envelope({'ticker':symbol,'underlying_symbol':underlying,'contracts':contracts,'expirations':expirations,'coverage':{'fetched_contracts':len(contracts),'reported_contracts':total,'complete':complete,'received_rows':received,'max_pages':6},'field_coverage':count,'missing_fields':[k for k,v in count.items() if v==0],'update_modes':modes,'trades':[],'trade_feed_available':False,'source_time_available':False,'capabilities':{'chain':bool(contracts),'greeks':count['delta']>0,'iv':count['iv']>0,'volume':count['volume']>0,'open_interest':count['oi']>0,'trade_tape':False},'scope':'TradingView options scanner snapshots; no observed trade side, size, or trade timestamp'},'TradingView options scanner',delay,'ok' if complete and contracts else 'partial' if contracts else 'unavailable')
    result['timestamp']=None
    return result

class TradingViewOptionsAdapter:
    def __init__(self,quotes):self.quotes=quotes;self.lock=asyncio.Lock();self.cooldown=0.
    async def fetch(self,symbol):
        symbol=ticker(symbol)
        q=await self.quotes.quote(symbol);underlying=q.get('data',{}).get('tradingview_symbol')
        if not underlying:return self.unavailable(symbol,'TradingView 未解析到该标的，请核对股票代码与登录状态。')
        if time.monotonic()<self.cooldown:return self.unavailable(symbol,'TradingView期权接口限流，请稍后刷新。')
        cookies=await asyncio.to_thread(session_cookies);headers={'Cookie':'; '.join(k+'='+v for k,v in cookies.items())};rows=[];total=0;contracts={}
        try:
            async with self.lock:
                for _ in range(6):
                    local=datetime.now(ZoneInfo('America/New_York'));first_day=local.date()+timedelta(days=1 if local.hour>=17 else 0)
                    body={'columns':FIELDS,'filter2':{'operator':'and','operands':[{'expression':{'left':'type','operation':'equal','right':'option'}},{'expression':{'left':'expiration','operation':'egreater','right':int(first_day.strftime('%Y%m%d'))}}]},'ignore_unknown_fields':True,'index_filters':[{'name':'underlying_symbol','values':[underlying]}],'options':{'lang':'en'},'range':[len(rows),len(rows)+1000],'sort':{'sortBy':'name','sortOrder':'asc'}}
                    r=await self.quotes.client.post('https://scanner.tradingview.com/options/scan2?label-product=options-builder',json=body,headers=headers)
                    if r.status_code==429:self.cooldown=time.monotonic()+60;break
                    if r.status_code!=200:break
                    payload=r.json();batch=payload.get('symbols',[]);total=int(payload.get('totalCount',0));fields=payload.get('fields',FIELDS)
                    if not batch:break
                    rows.extend(batch)
                    for row in batch:
                        c=parse_contract(row,fields)
                        if c:contracts[c['symbol']]=c
                    if len(rows)>=total:break
            if not contracts:return self.unavailable(symbol,'TradingView暂未提供该标的期权链。')
            return pack(symbol,underlying,sorted(contracts.values(),key=lambda c:(c['expiration'],c['strike'],c['type'])),total,len(rows))
        except (httpx.HTTPError,ValueError,KeyError,TypeError):
            if contracts:return pack(symbol,underlying,sorted(contracts.values(),key=lambda c:(c['expiration'],c['strike'],c['type'])),total,len(rows))
            return self.unavailable(symbol,'TradingView期权接口连接失败，请稍后刷新。')
        finally:cookies.clear();headers.clear()
    def unavailable(self,symbol,reason):
        r=pack(symbol,None,[],0,0);r['data']['reason']=reason;return r
