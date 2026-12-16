"""Held-out deterministic headline checks; no production/model/network access."""
import pytest
from marketpilot.macro_relevance import macro_channel

@pytest.mark.parametrize('title',[
 'US Treasury sanctions drug trafficker',
 'US payroll software startup raises funds',
 'War memorial opens in Ukraine',
 'Iran man gets death sentence for fraud',
 'Taiwan police arrest man over fraud',
 'Fish and chip shop closes after power outage',
 'Local oil painter wins award',
 'Fed employee wins award for community service',
 'Man attacks local employment office',
])
def test_unrelated_or_ambiguous_headline_needs_economic_context(title):
 assert macro_channel(title) is None

@pytest.mark.parametrize('title',[
 'Bank of England keeps interest rates unchanged',
 'Dollar weakens after ECB rate cut',
 'OPEC agrees oil production cut',
 'US adds Chinese semiconductor firms to export blacklist',
 'China halts rare earth exports as trade tensions escalate',
 'Suez Canal blocked by grounded cargo ship',
])
def test_identifiable_transmission_channel_remains_a_candidate(title):
 assert macro_channel(title)

@pytest.mark.parametrize('title',[
 'Holiday cruise through the Red Sea',
 '美术展：红海风景画获奖',
 'Tennis star Svitolina says emotional toll of Ukraine war led to Monfils separation',
 'China strikes a deal with local arts festival',
 'Workers in Iran call for nationwide labour strikes',
])
def test_region_or_war_word_alone_does_not_prove_macro_channel(title):
 assert macro_channel(title) is None

@pytest.mark.parametrize('title',[
 'Ukraine war escalates as Russia launches missile attacks',
 'OPEC agrees oil production cut',
 'China halts rare earth exports as trade tensions escalate',
])
def test_conflict_and_material_supply_have_specific_channels(title):
 channel=macro_channel(title)
 assert channel
 if 'rare earth' in title:assert channel=='关键矿产供应'

@pytest.mark.parametrize('title',[
 'Federal Reserve issues FOMC statement',
 'Minutes of the Federal Open Market Committee',
])
def test_official_fomc_titles_need_no_invented_rate_words(title):
 assert macro_channel(title)=='货币政策'
