"""Observed option snapshot changes; never classified as executed trades."""
import hashlib,json,math
from datetime import datetime,timezone

def fingerprint(contracts):
    return hashlib.sha256(json.dumps([{k:c.get(k) for k in ('symbol','bid','ask','iv','volume','oi')} for c in contracts],sort_keys=True,allow_nan=False).encode()).hexdigest()

def quote_events(previous,current):
    try:
        gap=(datetime.fromisoformat(current['observed_at'].replace('Z','+00:00'))-datetime.fromisoformat(previous['observed_at'].replace('Z','+00:00'))).total_seconds()
        if gap<=0 or gap>1800:return []
    except (KeyError,ValueError,TypeError):return []
    old={c['symbol']:c for c in previous.get('contracts',[])};events=[]
    for c in current.get('contracts',[]):
        p=old.get(c['symbol'])
        if not p:continue
        mid=c.get('mid');pmid=p.get('mid');iv=c.get('iv');piv=p.get('iv')
        price_change=(mid/pmid-1)*100 if isinstance(mid,(int,float)) and isinstance(pmid,(int,float)) and pmid>0 else None
        iv_change=(iv-piv)*100 if isinstance(iv,(int,float)) and isinstance(piv,(int,float)) else None
        if (price_change is not None and abs(price_change)>=1) or (iv_change is not None and abs(iv_change)>=1):
            events.append({'id':current['observed_at']+':'+c['symbol'],'observed_at':current['observed_at'],'previous_observed_at':previous['observed_at'],'symbol':c['symbol'],'type':c['type'],'expiration':c['expiration'],'strike':c['strike'],'mid':mid,'previous_mid':pmid,'price_change_pct':price_change,'iv':iv,'iv_change_pp':iv_change,'kind':'iv' if iv_change is not None and abs(iv_change)>=1 else 'price','trade_time':None,'trade_size':None,'trade_notional':None,'trade_side':None,'evidence':'two locally observed quote snapshots, not an executed trade'})
    return events
