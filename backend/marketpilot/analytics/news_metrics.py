"""Read-only sector counts from sampled, persisted headline observations."""
import math
import re
from datetime import datetime,timezone,timedelta


def aware_time(value):
    if not isinstance(value,str):return None
    try:
        stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo is not None else None
    except (ValueError,TypeError,OverflowError):return None


def sector_news_heat(snapshots,mapping,as_of=None):
    end=as_of or datetime.now(timezone.utc);start=end-timedelta(hours=24)
    coverage={key:0 for key in ('supported_snapshots','unsupported_snapshots','invalid_entries',
              'unknown_publication','outside_window','excluded_scope','duplicate_entries',
              'conflicting_scores','invalid_scores','stale_snapshots','unknown_snapshot_time')}
    coverage['pipeline_versions']={};groups={};observations=[]
    for snapshot in snapshots:
        data=snapshot.get('data') if isinstance(snapshot,dict) else None
        version=data.get('pipeline_version') if isinstance(data,dict) else None
        if type(version) is not int or version not in (2,3):coverage['unsupported_snapshots']+=1;continue
        coverage['supported_snapshots']+=1
        coverage['pipeline_versions'][str(version)]=coverage['pipeline_versions'].get(str(version),0)+1
        observed=aware_time(snapshot.get('timestamp'))
        if observed is None or observed>end:coverage['unknown_snapshot_time']+=1
        else:
            observations.append(observed)
            if observed<start:coverage['stale_snapshots']+=1
        symbol=data.get('ticker');sector=mapping.get(symbol,'Unclassified sampled tickers') if isinstance(symbol,str) else 'Unclassified sampled tickers'
        items=data.get('items')
        if not isinstance(items,list):coverage['invalid_entries']+=1;continue
        for item in items:
            if not isinstance(item,dict):coverage['invalid_entries']+=1;continue
            if item.get('matched_scope') not in (None,'','company','underlying'):
                coverage['excluded_scope']+=1;continue
            published=aware_time(item.get('published_at'))
            if published is None:coverage['unknown_publication']+=1;continue
            if not start<=published<=end:coverage['outside_window']+=1;continue
            # v2 and v3 saved IDs have different lengths. Prefer their shared
            # normalized headline; legacy rows without one use the saved ID.
            title=item.get('title');identity=re.sub(r'\W+',' ',title).strip().lower() if isinstance(title,str) else ''
            if not identity:identity=item.get('event_id') or item.get('id')
            if not isinstance(identity,str) or not identity.strip():coverage['invalid_entries']+=1;continue
            group=groups.setdefault(sector,{})
            if identity in group:coverage['duplicate_entries']+=1
            scores=group.setdefault(identity,[])
            score=item.get('sentiment')
            if type(score) in (int,float) and -1<=score<=1 and math.isfinite(score):scores.append(float(score))
            elif score is not None:coverage['invalid_scores']+=1
    sectors=[]
    for sector,events in groups.items():
        scores=[]
        for values in events.values():
            if values and max(values)-min(values)>.000001:coverage['conflicting_scores']+=1
            elif values:scores.append(sum(values)/len(values))
        sectors.append({'sector':sector,'news_count_24h':len(events),'scored_count':len(scores),
                        'score':sum(scores)/len(scores) if scores else None})
    supported=coverage['supported_snapshots']
    status='pending' if not supported else 'stale' if coverage['stale_snapshots']==supported else 'partial' if any(
        coverage[k] for k in ('unsupported_snapshots','invalid_entries','unknown_publication','conflicting_scores',
                             'invalid_scores','stale_snapshots','unknown_snapshot_time')) else 'ok'
    return status,{'sectors':sorted(sectors,key=lambda row:(-row['news_count_24h'],row['sector'])),
        'coverage':coverage,'window_start':start.isoformat(),'window_end':end.isoformat(),
        'latest_snapshot_at':max(observations).isoformat() if observations else None,
        'oldest_snapshot_at':min(observations).isoformat() if observations else None,
        'scope':'Only sampled tickers with saved v2/v3 sentiment snapshots; not whole-market sector coverage. Explicit macro/theme rows excluded.',
        'basis':'Publication time defines the 24h window; saved observation times are separate. Normalized headlines deduplicated within each sector; saved ID fallback for legacy rows without titles. Conflicting scores remain unknown. Headline sentiment is not a stock direction or return forecast.'}


def sentiment_series(histories,current,as_of=None):
    """Compare v3 scope only, on actual aware observation times, not publications."""
    end=as_of or datetime.now(timezone.utc);start=end-timedelta(days=7)
    coverage={'pipeline_version':3,'excluded_points':0,'incompatible_points':0,'conflicting_times':0}
    grouped={}
    for snapshot in [*histories,current]:
        data=snapshot.get('data') if isinstance(snapshot,dict) else None
        if not isinstance(data,dict):coverage['excluded_points']+=1;continue
        version=data.get('pipeline_version')
        if type(version) is not int or version!=3:coverage['incompatible_points']+=1;continue
        values=data.get('sentiment');score=values.get('score') if isinstance(values,dict) else None
        observed=aware_time(snapshot.get('timestamp'))
        if (not observed or not start<=observed<=end or not isinstance(values,dict) or values.get('status')!='ok'
            or type(score) not in (float,int) or not -1<=score<=1 or not math.isfinite(score)):
            coverage['excluded_points']+=1;continue
        grouped.setdefault(observed,[]).append(float(score))
    points=[]
    for observed,values in sorted(grouped.items()):
        if max(values)-min(values)>.000001:coverage['conflicting_times']+=1;continue
        points.append({'time':observed.isoformat(),'score':sum(values)/len(values)})
    return {'trend_7d':points,'trend_24h':[p for p in points if datetime.fromisoformat(p['time'])>=end-timedelta(hours=24)],
            'trend_coverage':coverage,
            'trend_note':'Observed v3 company/underlying/unlabeled headline sentiment snapshots only; legacy v2 scope excluded. Observation time is not news publication time. Headline population can change between samples; not price causality or forecast return.'}
