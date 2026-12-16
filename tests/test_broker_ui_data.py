from datetime import datetime,timezone
import pytest
from marketpilot.adapters.market import stock_quote_data
from marketpilot.analytics.market_sessions import us_market_clock
from marketpilot.analytics.market_dashboard import build_market_snapshot

def test_regular_and_extended_returns_have_distinct_references():
 meta={'previousClose':230,'regularMarketPrice':233.95,'regularMarketTime':1790971200,'currentTradingPeriod':{'post':{'start':1790971200,'end':1790985600}}}
 q=stock_quote_data('NVDA',{'time':1790982000,'close':234.22},meta)
 assert q['regular']['change_pct']==pytest.approx((233.95/230-1)*100)
 assert q['extended']['change_pct']==pytest.approx((234.22/233.95-1)*100)
 assert q['change_pct']==pytest.approx((234.22/230-1)*100)
 assert q['extended']['timestamp']!=q['regular']['timestamp']
 meta['regularMarketPrice']=None
 q=stock_quote_data('NVDA',{'time':1790982000,'close':234.22},meta)
 assert q['regular'] is None and q['extended'] is None

def test_weekend_regular_and_extended_clock():
 assert us_market_clock(datetime(2026,10,3,16,tzinfo=timezone.utc))['session']=='closed'
 assert us_market_clock(datetime(2026,10,2,15,tzinfo=timezone.utc))['session']=='regular'
 assert us_market_clock(datetime(2026,10,2,12,tzinfo=timezone.utc))['session']=='pre'
 assert us_market_clock(datetime(2026,10,2,22,tzinfo=timezone.utc))['session']=='post'
 assert us_market_clock(datetime(2026,12,25,15,tzinfo=timezone.utc))['session']=='closed'

def test_scoped_market_breadth_and_estimated_turnover():
 def row(s,cap,change,p=10,v=100):return {'symbol':s,'sector_name':'科技','market_cap':cap,'change_pct':change,'price':p,'volume':v}
 data=build_market_snapshot({'rows':[row('A',2e9,2),row('B',3e9,-2),row('C',2e9,None,v=None),row('D',1e6,100)]})
 assert data['count']==3 and data['up']==1 and data['down']==1 and data['missing']==1
 assert data['gainers'][0]['symbol']=='A' and data['losers'][0]['symbol']=='B'
 assert len(data['active'])==2 and data['active'][0]['estimated_turnover']==1000
