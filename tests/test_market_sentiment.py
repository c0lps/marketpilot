import pytest
from marketpilot.adapters.market_sentiment import parse_quote,aligned_pair

def fixture(symbol,value,prev,ts=1790967600):
 return parse_quote({'chart':{'result':[{'meta':{'regularMarketPrice':value,'regularMarketTime':ts,'previousClose':prev,'chartPreviousClose':1,'shortName':'Fixture contract'}}]}},symbol)

def test_latest_quote_uses_source_time_and_prior_close():
 q=fixture('ES=F',110,100)
 assert q['data']['change_pct']==pytest.approx(10)
 assert q['data']['previous_close']==100
 assert q['data']['as_of']=='2026-10-02'
 assert q['timestamp'].startswith('2026-10-02')
 with pytest.raises(ValueError):fixture('ES=F',None,100)

def test_aligned_term_ratio_and_missing_prev():
 r=aligned_pair(fixture('^VIX',20,18),fixture('^VIX3M',22,20),'term')
 assert r['data']['value']==pytest.approx(20/22)
 assert r['data']['change']==pytest.approx(20/22-18/20)
 r=aligned_pair(fixture('^VIX',20,None),fixture('^VIX3M',22,20),'term')
 assert r['data']['change'] is None

def test_session_alignment_and_breadth():
 r=aligned_pair(fixture('RSP',102,100),fixture('SPY',104,100),'breadth')
 assert r['data']['value']==pytest.approx(-2)
 with pytest.raises(ValueError):aligned_pair(fixture('RSP',102,100),fixture('SPY',104,100,1790881200),'breadth')
 with pytest.raises(ValueError):aligned_pair(fixture('RSP',102,None),fixture('SPY',104,100),'breadth')
