from types import SimpleNamespace

import pytest

from marketpilot.macro_relevance import macro_channel
from marketpilot.news_intelligence import NewsIntelligence
from marketpilot.storage import Store

NEGATIVE = [
    'Pakistan arrests man hunted by US over $126m postage fraud case',
    'BBC inside Australian court as man charged with attacking MP stays silent in first hearing',
    'Shoe shop explosion injures three',
    'Local bank employee charged with fraud',
    'Heart attack survivors celebrate recovery',
    'Culture war erupts over TV show',
    'Fed approves acquisition of small community bank',
    'Community employment fair opens on Saturday',
    'Attack on MP raises local security concerns',
    'Rare award for payroll software designer',
    # Same shape, no macro transmission channel.
    'Fed approves small bank acquisition',
    'Sanctions at local sports club',
    'Chip shop prices rise in seaside town',
    'Payroll software award goes to local designer',
]

POSITIVE = [
    'Federal Reserve interest rate statement',
    'Fed cuts interest rates by 25 basis points',
    'US inflation rises as CPI report beats forecasts',
    'US nonfarm payrolls rise 150000; unemployment rate falls',
    'GDP growth slows in third quarter',
    'US imposes tariffs on semiconductor imports',
    'US restricts advanced chip exports to China',
    'Oil prices jump as Iran closes Strait of Hormuz',
    'Red Sea shipping disrupted after attacks on cargo ships',
    'Earthquake shuts Taiwan semiconductor factories',
    'Bank runs trigger systemic banking crisis',
    'US Treasury yields rise after inflation report',
    'Russia invades Ukraine',
    'Israel launches missile strikes on Iran',
    '美联储降息25个基点',
    '美国非农就业数据公布，失业率上升',
    '红海航运中断推升原油运输成本',
]

IDENTITY_SUBSTRINGS = ['award', 'leadership', 'chip-shop', 'sanctionsatlocalsportsclub']


@pytest.fixture
def intelligence(tmp_path):
    return NewsIntelligence(SimpleNamespace(store=Store(tmp_path)))


def row(ni, title, *, scope='macro', url='https://feeds.bbci.co.uk/news/world/story', primary=False, **extra):
    return ni.normalize({'title': title, 'url': url, **extra},
                        {'id': 'bbc-world' if scope == 'macro' else scope, 'scope': scope,
                         'name': 'BBC 全球事件' if scope == 'macro' else scope, 'primary': primary}, False)


@pytest.mark.parametrize('title', NEGATIVE)
def test_local_and_identity_headlines_have_no_macro_channel(title):
    assert macro_channel(title) is None


@pytest.mark.parametrize('title', POSITIVE)
def test_explicit_transmission_channel_is_a_candidate(title):
    channel = macro_channel(title)
    assert isinstance(channel, str) and channel.strip()


@pytest.mark.parametrize('title', IDENTITY_SUBSTRINGS)
def test_identity_substrings_do_not_leak_a_channel(title):
    assert macro_channel(title) is None


def test_invalid_input_returns_none():
    for value in (None, 7, [], {}, '', '   '):
        assert macro_channel(value) is None


def test_matches_uses_channel_not_kind_or_officialness(intelligence):
    ni = intelligence
    official = row(ni, 'Fed approves acquisition of small community bank', primary=True)
    # Source is official and `classify` labels it policy, yet there is no
    # macro transmission channel, so official provenance must not be enough.
    assert official['source_primary'] is True and official['kind'] == 'policy'
    assert ni.matches(official, 'AAPL') is None
    assert ni.matches(row(ni, 'Federal Reserve interest rate statement'), 'AAPL') == 'macro'
    # A company-scoped row never falls through to the macro branch.
    assert ni.matches(row(ni, 'Federal Reserve interest rate statement', scope='AAPL'), 'AAPL') is None


@pytest.mark.asyncio
async def test_local_fraud_removed_while_company_fraud_and_genuine_macro_kept(intelligence):
    ni = intelligence
    local = row(ni, 'Pakistan arrests man hunted by US over $126m postage fraud case')
    fed = row(ni, 'Federal Reserve interest rate statement', url='https://feeds.bbci.co.uk/news/world/rates')
    company = row(ni, 'Apple faces fraud lawsuit', scope='AAPL', url='https://example.com/apple-fraud')
    ni.store.ingest_news([local, fed, company])
    events = await ni.events('AAPL')
    titles = [e['title'] for e in events]
    assert local['title'] not in titles
    assert fed['title'] in titles and company['title'] in titles
    macro_event = next(e for e in events if e['event_id'] == fed['event_id'])
    assert macro_event['matched_scope'] == 'macro'
    assert macro_event['macro_channel'] == '货币政策'
    assert macro_event['association_note'] == '宏观关联（货币政策，规则候选），尚未确认公司直接暴露'
    company_event = next(e for e in events if e['event_id'] == company['event_id'])
    assert company_event['matched_scope'] == 'company'
    assert 'macro_channel' not in company_event


@pytest.mark.asyncio
async def test_theme_opt_in_and_excluded_priority_stay_unchanged(intelligence):
    ni = intelligence
    ni.config['terms']['AAPL'] = ['quantum']
    ni.config['excluded']['AAPL'] = ['tariff']
    theme = row(ni, 'Quantum computing breakthrough announced')
    excluded = row(ni, 'US imposes tariffs on semiconductor imports', url='https://feeds.bbci.co.uk/news/world/tariff')
    ni.store.ingest_news([theme, excluded])
    events = await ni.events('AAPL')
    assert [e['matched_scope'] for e in events] == ['theme']
    assert '主题关键词关联' in events[0]['association_note']


@pytest.mark.asyncio
async def test_social_excerpt_cannot_leak_into_macro(intelligence):
    ni = intelligence
    social = row(ni, 'Fed cuts interest rates by 25 basis points', scope='TSLA',
                 url='https://x.com/example/status/1', primary=False,
                 evidence_kind='social_post_excerpt', source_platform='x', post_id='1')
    ni.store.ingest_news([social])
    assert ni.matches(social, 'AAPL') is None
    assert await ni.events('AAPL') == []


@pytest.mark.asyncio
async def test_preserved_macro_data_and_war_plus_sorting_and_dedupe(intelligence):
    ni = intelligence
    old = row(ni, 'US nonfarm payrolls rise 150000; unemployment rate falls',
              url='https://feeds.bbci.co.uk/news/world/jobs', published_at='2026-10-21T05:00:00+00:00')
    new = row(ni, 'Russia invades Ukraine',
              url='https://feeds.bbci.co.uk/news/world/war', published_at='2026-10-21T06:00:00+00:00')
    duplicate = row(ni, 'Russia invades Ukraine',
                    url='https://feeds.bbci.co.uk/news/world/war-2', published_at='2026-10-21T06:00:00+00:00')
    ni.store.ingest_news([old, new, duplicate])
    events = await ni.events('AAPL')
    assert [e['title'] for e in events] == ['Russia invades Ukraine', 'US nonfarm payrolls rise 150000; unemployment rate falls']
    assert events[0]['matched_scope'] == events[1]['matched_scope'] == 'macro'
    assert events[0]['macro_channel'] == '地缘冲突'
    assert events[1]['macro_channel'] == '就业数据'
    assert len(events[0]['sources']) == 2
