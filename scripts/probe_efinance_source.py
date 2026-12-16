"""Bounded read-only probes of efinance's public Eastmoney upstream; no SDK installation."""
import asyncio,json,time,sys,httpx
from datetime import datetime,timezone
from pathlib import Path
from marketpilot.network import external_client

OUTPUT=Path(sys.argv[1]) if len(sys.argv)>1 else Path('/tmp/efinance-probe.json')
async def main():
    results=[];slots=asyncio.Semaphore(2)
    async with external_client(timeout=10) as client:
        async def get(name,url,params):
            async with slots:
                start=time.monotonic();record={'name':name,'url':url,'parameters':params,'retrieved_at':datetime.now(timezone.utc).isoformat()}
                try:
                    response=await client.get(url,params=params,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
                    record['http_status']=response.status_code
                    if response.is_redirect:
                        target=response.url.join(response.headers.get('location',''))
                        record['redirect_destination']=str(target.copy_with(query=None))
                        # Requests used by upstream follows redirects by default; replicate only the observed public data host.
                        if target.host=='push2delay.eastmoney.com' and target.scheme=='https':
                            if not target.query:target=target.copy_with(query=response.url.query)
                            response=await client.get(target,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
                            record['http_status']=response.status_code
                    response.raise_for_status();data=response.json()
                    record['response']=data
                    record['result']='json'
                except Exception as error:record.update(result='failed',error=type(error).__name__)
                record['duration_seconds']=round(time.monotonic()-start,3);results.append(record)
                return record.get('response') or {}
        url='https://search-codetable.eastmoney.com/codetable/search/web'
        pairs=[] if len(sys.argv)>2 and sys.argv[2]=='--verified-ids' else await asyncio.gather(*(get('search-'+symbol,url,{'client':'web','clientType':'webSuggest','clientVersion':'lastest','keyword':symbol,'pageIndex':1,'pageSize':5}) for symbol in ('NVDA','AAPL')))
        ids={}
        for symbol,data in zip(('NVDA','AAPL'),pairs):
            for row in data.get('result') or []:
                if row.get('code')==symbol and str(row.get('market')) in ('105','106','107'):
                    ids[symbol]=str(row['market'])+'.'+row['code'];break
        if len(sys.argv)>2 and sys.argv[2]=='--verified-ids':
            # IDs independently confirmed on official Eastmoney quote pages.
            ids={'NVDA':'105.NVDA','AAPL':'105.AAPL'}
        tasks=[]
        if ids:
            tasks.append(get('quotes','https://push2.eastmoney.com/api/qt/ulist.np/get',{'secids':','.join(ids.values()),'fields':'f12,f14,f2,f3,f5,f6,f13,f124,f297,f18,f15,f16,f17,f20','fltt':2,'plat':'Iphone','product':'EFund','version':'6.3.8'}))
        if 'NVDA' in ids:
            tasks.append(get('history-NVDA','https://push2his.eastmoney.com/api/qt/stock/kline/get',{'secid':ids['NVDA'],'fields1':'f1,f2,f3,f4,f5,f6','fields2':'f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61','beg':'20260928','end':'20261005','klt':101,'fqt':0}))
            for symbol,secid in ids.items():
                tasks.append(get('funds-'+symbol+'-https','https://push2.eastmoney.com/api/qt/stock/fflow/kline/get',{'secid':secid,'lmt':0,'klt':1,'fields1':'f1,f2,f3,f7','fields2':'f51,f52,f53,f54,f55,f56'}))
        # Mainland control distinguishes US coverage gaps from generic connectivity failure.
        tasks.append(get('funds-CN-control','https://push2.eastmoney.com/api/qt/stock/fflow/kline/get',{'secid':'1.600519','lmt':0,'klt':1,'fields1':'f1,f2,f3,f7','fields2':'f51,f52,f53,f54,f55,f56'}))
        await asyncio.gather(*tasks)
    OUTPUT.parent.mkdir(parents=True,exist_ok=True);OUTPUT.write_text(json.dumps({'resolved_ids':ids,'probes':results},ensure_ascii=False,indent=2))
    for record in results:
        data=record.get('response',{}).get('data')
        print(json.dumps({k:record.get(k) for k in ('name','http_status','result','error','duration_seconds')}|{'data_present':bool(data),'response_keys':list(record.get('response',{}))[:6],'rows':len(data.get('diff') or data.get('klines') or []) if isinstance(data,dict) else None},ensure_ascii=False))
    print('resolved_ids',ids)
asyncio.run(main())
