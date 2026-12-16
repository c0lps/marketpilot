"""Daily close risk estimates; no forward volatility or causal attribution."""
import math,statistics

def historical_risk(bars):
    result={'rv20_annualized_pct':None,'previous_rv20_annualized_pct':None,'window':20,'annualization':252,'method':'sample standard deviation of daily log returns × sqrt(252); historical estimate'}
    if len(bars)<41:return result
    closes=[b.get('close') for b in bars[-41:]]
    if any(not isinstance(c,(int,float)) or isinstance(c,bool) or not math.isfinite(c) or c<=0 for c in closes):return result
    returns=[math.log(b/a) for a,b in zip(closes,closes[1:])]
    result.update(rv20_annualized_pct=round(statistics.stdev(returns[-20:])*math.sqrt(252)*100,3),previous_rv20_annualized_pct=round(statistics.stdev(returns[:20])*math.sqrt(252)*100,3),as_of_bar_time=bars[-1]['time'])
    return result

def numeric_conditions(structured,evidence):
    """Flag scenario thresholds not found in numeric market inputs; not a truth certificate."""
    import re
    known=set()
    def visit(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key not in ('time','timestamp','retrieved_at'):visit(item)
        elif isinstance(value,list):
            for item in value:visit(item)
        elif isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value):
            known.update((round(value,2),round(value,1),round(value),math.floor(value),math.ceil(value)))
    for row in evidence:
        if row.get('tool') in ('get_quote','get_price_history'):visit(row.get('result',{}).get('data',{}))
    unknown=set()
    for horizon in structured.get('horizons',[]):
        text=horizon.get('direction','')+' '+horizon.get('confirmation','')
        for raw in re.findall(r'(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9日周月年季])',text):
            value=float(raw)
            if value not in known:unknown.add(raw)
    return ['模型条件中的数值未在行情输入定位：'+', '.join(sorted(unknown))+'。这些水平是未验证情景假设，不能当作已确认支撑、阻力或目标价。'] if unknown else []
