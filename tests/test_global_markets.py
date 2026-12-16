import pytest
from marketpilot.adapters.global_markets import parse_history,GlobalMarketHistory
from marketpilot.adapters.market_catalog import GLOBAL_MARKETS,GLOBAL_SYMBOLS
from marketpilot.adapters.market_sentiment import quote_sparkline

def test_global_symbols_unique_and_catalog_complete():
 assert len(GLOBAL_SYMBOLS)==len(GLOBAL_MARKETS)
 assert {r['group'] for r in GLOBAL_MARKETS}=={'indices','index_futures','commodities','fx','bonds','crypto'}
 assert all(r['coordinates'] for r in GLOBAL_MARKETS if r['group']=='indices')

def test_missing_bars_and_volume_not_invented():
 payload={'chart':{'result':[{'timestamp':[1,2,3,3],'indicators':{'quote':[{'open':[10,None,12,12],'high':[11,None,13,13],'low':[9,None,11,11],'close':[10.5,None,12.5,12.5],'volume':[None,0,9,9]}]},'meta':{}}]}}
 r=parse_history(payload,'^DJI','1d')
 assert len(r['data']['bars'])==2 and r['data']['bars'][0]['volume'] is None
 assert quote_sparkline(payload)==[{'time':1,'value':10.5},{'time':3,'value':12.5},{'time':3,'value':12.5}]

@pytest.mark.asyncio
async def test_global_history_rejects_unlisted_symbols_and_intervals():
 class Http:
  async def get(self,*a,**k):raise AssertionError('must validate before network')
 adapter=GlobalMarketHistory(Http())
 with pytest.raises(ValueError):await adapter.history('https://bad','1d')
 with pytest.raises(ValueError):await adapter.history('^DJI','bogus')
