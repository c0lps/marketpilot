import pytest
from marketpilot.adapters.industry_heatmap import parse_screener,aggregate

def row(symbol,cap,change,sector='Technology',industry='Semiconductors'):
 return dict(symbol=symbol,marketCap=cap,pctchange=change,sector=sector,industry=industry,lastsale='$10.00')

def test_all_industries_and_unknowns_preserved():
 d=parse_screener({'data':{'asOf':None,'rows':[row('A','100','2%'),row('B','300','-2%'),row('C','200',None,'',''),row('BAD','0','3%'),row('A','100','2%')]}})
 assert len(d['rows'])==3 and len(d['industries'])==2
 assert d['excluded_count']==2 and d['source_as_of'] is None
 assert d['stats']['market_cap']==600
 assert d['stats']['change_pct']==pytest.approx(-1)
 assert d['stats']['coverage_pct']==pytest.approx(400/600*100)
 assert any(x['id']=='Unclassified' for x in d['sectors'])

def test_missing_change_not_zero_and_missing_area_not_faked():
 d=parse_screener({'data':{'rows':[row('A','100',None),row('B','NaN','2%')]}})
 assert d['stats']['change_pct'] is None and d['stats']['coverage_pct']==0
 with pytest.raises(ValueError):parse_screener({'data':{'rows':[row('A',0,'2%')]}})


def test_preferred_duplicate_company_cap_excluded():
 preferred=row('PREF','100','2%');preferred['name']='Depositary Shares of Preferred Stock'
 normal=row('COMMON','100','2%');normal['name']='Common Stock'
 d=parse_screener({'data':{'rows':[preferred,normal]}})
 assert len(d['rows'])==1 and d['rows'][0]['symbol']=='COMMON' and d['excluded_count']==1
