import math
from collections import defaultdict
from ..adapters.industry_heatmap import aggregate

def build_market_snapshot(snapshot,min_cap=1e9):
    rows=[dict(r) for r in snapshot.get('rows',[]) if r['market_cap']>=min_cap]
    for r in rows:
        price=r.get('price');volume=r.get('volume')
        r['estimated_turnover']=price*volume if isinstance(price,(int,float)) and isinstance(volume,(int,float)) and price>0 and volume>0 else None
    quoted=[r for r in rows if isinstance(r.get('change_pct'),(int,float)) and math.isfinite(r['change_pct'])]
    groups=defaultdict(list)
    for r in rows:groups[r['sector_name']].append(r)
    sectors=[dict(name=name,**aggregate(values)) for name,values in groups.items()]
    return {'count':len(rows),'up':sum(r['change_pct']>0 for r in quoted),'down':sum(r['change_pct']<0 for r in quoted),
            'flat':sum(r['change_pct']==0 for r in quoted),'missing':len(rows)-len(quoted),'min_cap':min_cap,
            'gainers':sorted(quoted,key=lambda r:r['change_pct'],reverse=True)[:30],
            'losers':sorted(quoted,key=lambda r:r['change_pct'])[:30],
            'active':sorted([r for r in rows if r['estimated_turnover'] is not None],key=lambda r:r['estimated_turnover'],reverse=True)[:30],
            'sectors':sorted(sectors,key=lambda r:r['market_cap'],reverse=True),
            'source_url':snapshot.get('source_url'),'retrieved_at':snapshot.get('retrieved_at'),'source_as_of':snapshot.get('source_as_of'),
            'source_time_note':snapshot.get('source_time_note'),'scope':'source-covered US-listed security sample; not all-market breadth',
            'turnover_basis':'last quoted price × share volume, an estimate, not official traded value'}
