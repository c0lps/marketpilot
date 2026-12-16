from datetime import datetime, timezone
import asyncio
from ..config import setting
from ..models import envelope
from ..analytics.flow import classify_trades,aggregate_flow
from ..analytics.filings import parse_form4

class ActivityAdapter:
    def __init__(self,http): self.http=http
    async def money_flow(self,symbol):
        if setting('MONEY_FLOW_PROVIDER','auto') in ('auto','futu'):
            from .futu_flow import FutuFlowAdapter
            native=await FutuFlowAdapter().money_flow(symbol)
            if native['status']!='unavailable' or setting('MONEY_FLOW_PROVIDER','auto')=='futu' or not setting('POLYGON_API_KEY'):
                return native
        key=setting('POLYGON_API_KEY')
        if not key:
            return envelope({'ticker':symbol,'trades':[],'curve':[],'buckets':{},'net':None,'history_5d':None,'history_20d':None,'reason':'POLYGON_API_KEY required for trades and quotes. Yahoo OHLCV cannot substitute for individual trades.'},'Polygon optional','unknown','unavailable')
        from .flow_history import fetch_day,NY
        import exchange_calendars as xcals
        day=str(xcals.get_calendar('XNYS').date_to_session(datetime.now(NY).date().isoformat(),direction='previous').date())
        return await fetch_day(self.http,symbol,day)
    async def options(self,symbol):
        token=setting('TRADIER_SANDBOX_TOKEN')
        if not token: return envelope({'ticker':symbol,'contracts':[],'reason':'TRADIER_SANDBOX_TOKEN missing'},'Tradier Sandbox','15 minutes','unavailable')
        headers={'Authorization':f'Bearer {token}','Accept':'application/json'}; base='https://sandbox.tradier.com/v1/markets/options'
        expirations=(await self.http.get(base+'/expirations',params={'symbol':symbol},headers=headers)).json().get('expirations',{}).get('date',[])
        if isinstance(expirations,str): expirations=[expirations]
        rows=[]
        for exp in expirations[:4]:
            data=(await self.http.get(base+'/chains',params={'symbol':symbol,'expiration':exp,'greeks':'true'},headers=headers)).json()
            contracts=(data.get('options') or {}).get('option',[])
            if isinstance(contracts,dict): contracts=[contracts]
            for c in contracts:
                volume=c.get('volume') or 0; oi=c.get('open_interest') or 0; last=c.get('last')
                premium=volume*last*100 if last is not None else None
                rows.append(dict(symbol=c['symbol'],type=c['option_type'],expiration=exp,strike=c['strike'],volume=volume,oi=oi,ratio=volume/oi if oi else None,premium=premium,premium_method='volume × last × 100; turnover estimate, not observed block premium',iv=(c.get('greeks') or {}).get('mid_iv'),dte=(datetime.fromisoformat(exp).date()-datetime.now(timezone.utc).date()).days,unusual=bool(oi>0 and volume/oi>3 and premium and premium>100000)))
        pains={}
        for exp in expirations[:4]:
            subset=[r for r in rows if r['expiration']==exp]; strikes=sorted({r['strike'] for r in subset})
            if strikes: pains[exp]=min(strikes,key=lambda s:sum(max(0,s-r['strike']) * r['oi']*100 if r['type']=='call' else max(0,r['strike']-s)*r['oi']*100 for r in subset))
        calls=sum(r['volume'] for r in rows if r['type']=='call'); puts=sum(r['volume'] for r in rows if r['type']=='put')
        return envelope({'ticker':symbol,'contracts':rows,'max_pain':pains,'put_call_volume':puts/calls if calls else None,'dte_distribution':{str(d):sum(r['volume'] for r in rows if r['dte']==d) for d in sorted({r['dte'] for r in rows})},'iv_deviation':None,'iv_note':'Historical IV baseline not accumulated','coverage':'first four expirations; no aggressor-side inference'},'Tradier Sandbox','15 minutes')
    async def filings(self,symbol):
        ua=setting('SEC_USER_AGENT')
        if not ua: return envelope({'ticker':symbol,'filings':[],'reason':'Set SEC_USER_AGENT to a real contact identity'},'SEC EDGAR','Form 4 typically 2 business days; 13F up to 45 days','unavailable')
        headers={'User-Agent':ua,'Accept-Encoding':'gzip, deflate'}
        mapping=(await self.http.get('https://www.sec.gov/files/company_tickers.json',headers=headers)).json()
        row=next((r for r in mapping.values() if r['ticker']==symbol),None)
        if not row: return envelope({'ticker':symbol,'filings':[]},'SEC EDGAR','filing lag','unavailable')
        cik=int(row['cik_str']); data=(await self.http.get(f'https://data.sec.gov/submissions/CIK{cik:010}.json',headers=headers)).json()
        recent=data['filings']['recent']; filings=[]
        for i,form in enumerate(recent['form']):
            if form not in ('4','4/A','8-K','13F-HR','13F-HR/A'): continue
            accession=recent['accessionNumber'][i]; doc=recent['primaryDocument'][i]
            filings.append({'form':form,'filed_at':recent['filingDate'][i],'accession':accession,'url':f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-","")}/{doc}'})
        transactions=[]
        for filing in [f for f in filings if f['form'] in ('4','4/A')][:5]:
            try:
                url=filing['url']
                # SEC primaryDocument may include a rendering XSL path; raw XML lives at accession root.
                parts=url.split('/'); url='/'.join(parts[:8]+[parts[-1]]) if '/xsl' in url else url
                xml=(await self.http.get(url,headers=headers)).content
                transactions.extend(parse_form4(xml,filing['url'],filing['filed_at']))
            except Exception: continue
        return envelope({'ticker':symbol,'transactions':transactions,'filings':filings[:40],'scope':'issuer submissions; 13F is filer-level, not a complete list of this issuer’s institutional holders; up to five recent Form 4 documents parsed; unparsed filings remain links'},'SEC EDGAR','Form 4 typically 2 business days; 13F up to 45 days')
