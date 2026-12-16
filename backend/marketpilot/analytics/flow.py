"""Lee–Ready quote rule + tick test. Unknown directions remain unknown.
Quotes must precede trade time minus lag; crossed/stale quotes are ignored.
Dollar flow is an inference, not institutional ownership or official money flow.
"""
from bisect import bisect_right
from collections import defaultdict

def classify_trades(trades,quotes,lag_seconds=0,max_quote_age=10):
    quotes=sorted(quotes,key=lambda q:q['time']); qt=[q['time'] for q in quotes]
    output=[]; previous=None; last_tick=0
    for trade in sorted(trades,key=lambda t:t['time']):
        p=float(trade['price']); size=float(trade['size']); stamp=float(trade['time'])
        if p<=0 or size<=0: continue
        tick=(1 if p>previous else -1 if p<previous else last_tick) if previous is not None else 0
        index=bisect_right(qt,stamp-lag_seconds)-1; direction=0; method='unknown'
        if index>=0:
            q=quotes[index]
            if stamp-q['time']<=max_quote_age and 0<q['bid']<=q['ask']:
                midpoint=(q['bid']+q['ask'])/2
                direction=1 if p>midpoint else -1 if p<midpoint else 0
                method='quote' if direction else 'tick'
        if not direction: direction=tick; method='tick' if tick else 'unknown'
        value=p*size
        output.append(dict(trade,notional=value,direction=direction,method=method,bucket='small' if value<10000 else 'medium' if value<=200000 else 'large'))
        if tick: last_tick=tick
        previous=p
    return output

def aggregate_flow(rows):
    buckets={k:{'buy':0.,'sell':0.,'unknown':0.} for k in ('small','medium','large')}; net=0.; curve=[]
    distribution={k:{'buy':0.,'sell':0.,'unknown':0.} for k in ('small','medium','large','extra_large')}
    bucket_net={k:0. for k in distribution}
    for r in rows:
        side='buy' if r['direction']>0 else 'sell' if r['direction']<0 else 'unknown'
        buckets[r['bucket']][side]+=r['notional']; net+=r['direction']*r['notional']
        display_bucket='extra_large' if r['notional']>=1000000 else r['bucket']
        distribution[display_bucket][side]+=r['notional'];bucket_net[display_bucket]+=r['direction']*r['notional']
        curve.append({'time':r['time'],'net':net,**bucket_net})
    return {'trades':rows,'buckets':buckets,'distribution':distribution,'curve':curve,'net':net,'count':len(rows),'unit':'USD','bucket_thresholds':{'small':'< $10,000','medium':'$10,000–$200,000','large':'> $200,000 and < $1,000,000','extra_large':'>= $1,000,000'},'method':'Lee–Ready quote rule / tick test; inferred aggressor, not institutional flow'}
