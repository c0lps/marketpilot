"""Thin browser views over full server-side data; no new upstream requests."""
import copy,math

def stats(rows):
    total=sum(r['market_cap'] for r in rows);quoted=[r for r in rows if isinstance(r.get('change_pct'),(int,float))];covered=sum(r['market_cap'] for r in quoted)
    return {'value':total,'count':len(rows),'change_pct':sum(r['market_cap']*r['change_pct'] for r in quoted)/covered if covered else None,'coverage_pct':covered/total*100 if total else 0,'up':sum(r.get('change_pct',0)>0 for r in quoted),'down':sum(r.get('change_pct',0)<0 for r in quoted)}

def heatmap_view(result,view='industry',sector='all',industry='all',query='',minimum=0,sort='cap',page=0):
    from ..adapters.industry_heatmap import INDUSTRY_NAMES
    data=copy.deepcopy(result['data'])
    for row in data.get('rows',[]):row['industry_name']=INDUSTRY_NAMES.get(row['industry'],row['industry'] if row.get('industry_name')=='未映射细分行业' else row.get('industry_name',row['industry']))
    for group in data.get('industries',[]):group['name']=INDUSTRY_NAMES.get(group['industry'],group['industry'])
    rows=[r for r in data.get('rows',[]) if (sector=='all' or r['sector']==sector) and (industry=='all' or r['industry']==industry) and r['market_cap']>=minimum and (not query or query.lower() in ' '.join(str(r.get(k,'')) for k in ('symbol','name','industry','industry_name')).lower())]
    groups={}
    for r in rows:groups.setdefault((r['sector'],r['industry']),[]).append(r)
    industries=[{**stats(items),'kind':'industry','sector':key[0],'industry':key[1],'name':items[0]['industry_name'],'sector_name':items[0]['sector_name']} for key,items in groups.items()]
    sectors={}
    for r in rows:sectors.setdefault(r['sector'],[]).append(r)
    tree=[]
    for key,items in sectors.items():
        children=[]
        for group in [g for g in industries if g['sector']==key]:
            child=dict(group)
            if view=='stock':
                stocks=sorted(groups[(key,group['industry'])],key=lambda r:r['market_cap'],reverse=True)
                child['children']=[{**r,'name':r['symbol'],'value':r['market_cap'],'kind':'stock','count':1,'coverage_pct':0 if r['change_pct'] is None else 100} for r in stocks[:12]]
                if len(stocks)>12:child['children'].append({**stats(stocks[12:]),'kind':'others','name':f'其他 {len(stocks)-12} 只','industry':group['industry'],'sector':key})
            children.append(child)
        tree.append({**stats(items),'kind':'sector','sector':key,'name':items[0]['sector_name'],**({'children':children} if view!='sector' else {})})
    listed=rows if view=='stock' else tree if view=='sector' else industries
    listed=sorted(listed,key=lambda r:-(r.get('market_cap',r.get('value',0))) if sort=='cap' else -(r['change_pct'] if r['change_pct'] is not None else -math.inf) if sort=='up' else r['change_pct'] if r['change_pct'] is not None else math.inf)
    options=[g for g in data.get('industries',[]) if sector=='all' or g.get('sector')==sector]
    thin={k:v for k,v in data.items() if k not in ('rows','industries')}
    thin.update(chart_data=tree,list=listed[page*30:(page+1)*30],total_items=len(listed),industries=options,totals={**stats(rows),'sectors':len(sectors),'industries':len(groups)},view=view,page=page)
    return {**result,'data':thin}

def options_view(result,view='chain',expiration=None,strike=None,spot=None):
    if view=='full':return result
    data=result['data'];contracts=data.get('contracts',[]);expirations=data.get('expirations',[]);expiration=expiration or (expirations[0] if expirations else None)
    selected=[c for c in contracts if c['expiration']==expiration];term=[]
    if view=='analysis':
        values=sorted({c['strike'] for c in contracts});target=strike if strike is not None else spot
        if target is not None:
            near=sorted(values,key=lambda k:abs(k-target))[:3];term=[c for c in contracts if c['strike'] in near]
    thin={**data,'contracts':selected,'term_contracts':term,'selected_expiration':expiration,'delivered_contracts':len(selected),'view':view}
    return {**result,'data':thin}
