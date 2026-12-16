"""Period ambiguity must reach fresh, cached and research contracts intact."""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from marketpilot.adapters.financial_reference import FinancialReferenceAdapter
from marketpilot import financial_research
from marketpilot.service import Service
from marketpilot.financial_period_quality import annotate_period_quality

ROOT = Path(__file__).resolve().parents[1]
METRICS = json.loads((ROOT / 'workers/tradingview-history/financial_fields.json').read_text())['metrics']


def adapter():
    return FinancialReferenceAdapter(environment_factory=lambda: {}, root=ROOT)


def source(labels=('2024', '2023', '2022')):
    def epoch(year):
        return int(datetime(year, 9, 30, tzinfo=timezone.utc).timestamp())
    quote = {'pro_name': 'NASDAQ:AAPL', 'listed_exchange': 'NASDAQ', 'type': 'stock',
             'typespecs': ['common'], 'fundamental_currency_code': 'USD', 'currency_code': 'EUR',
             'fiscal_period_fy_h': list(labels),
             'fiscal_period_end_fy_h': [epoch(y) for y in range(2024, 2024-len(labels), -1)],
             'fiscal_period_fq_h': ['2024-Q2', '2024-Q1'],
             'fiscal_period_end_fq_h': [epoch(2024)-86400, epoch(2024)-180*86400]}
    for metric in METRICS:
        quote[metric['stem']+'_fy_h'] = [0, -2, 3, 4][:len(labels)]
        quote[metric['stem']+'_fq_h'] = [2, 0]
    return adapter()._build('NASDAQ:AAPL', quote)


def codes(result):
    return {(i.get('period'), i.get('code')) for i in result['data']['quality']['issues']}


@pytest.mark.parametrize('labels,code', [
    (('2024', '2023', '2023'), 'period_label_repeated'),
    (('2024', '2022', '2023'), 'period_label_order'),
])
def test_fresh_adapter_marks_ambiguity_without_repairing_amounts(labels, code):
    result = source(labels)
    assert result['status'] == 'partial'
    assert ('FY', code) in codes(result)
    rows = result['data']['periods']['FY']['rows']
    assert [row['provider_period_label'] for row in rows] == list(reversed(labels))
    assert [row['values']['total_revenue'] for row in rows] == [3, -2, 0]
    assert result['timestamp'] is None
    assert result['data']['issuer_reporting_currency'] is None
    assert result['data']['eligibility'] == {'point_in_time': False, 'valuation': False}


@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['ok', 'stale'])
async def test_cached_old_envelope_is_checked_without_fetch_or_mutation(status):
    raw = source()
    raw['data']['periods']['FY']['rows'][1]['provider_period_label'] = '2022'
    raw['status'] = status
    before = copy.deepcopy(raw)
    calls = []
    svc = object.__new__(Service)
    async def cached_result(*args):
        calls.append(True)
        return raw
    svc.bounded = cached_result
    result = await svc.financials('AAPL')
    assert result['status'] == ('stale' if status == 'stale' else 'partial')
    assert ('FY', 'period_label_repeated') in codes(result)
    assert result['data']['periods']['FY']['rows'] == before['data']['periods']['FY']['rows']
    assert result['retrieved_at'] == before['retrieved_at']
    assert result['dataset_hash'] == before['dataset_hash']
    assert raw == before and calls == [True]


def test_research_carries_full_source_warning_even_when_outside_selected_rows():
    normal = source(('2024', '2023', '2022', '2021'))
    ambiguous = copy.deepcopy(normal)
    ambiguous['data']['periods']['FY']['rows'][1]['provider_period_label'] = '2021'
    ambiguous['dataset_hash'] = adapter()._dataset_hash(ambiguous['data'])
    original = copy.deepcopy(ambiguous)
    good = financial_research._build('AAPL', normal)
    bad = financial_research._build('AAPL', ambiguous)
    assert bad['status'] == 'partial'
    assert bad['data']['periods'] == good['data']['periods']
    assert bad['data']['source_period_issues']['scope'] == 'full_source_snapshot'
    assert any(i['period'] == 'FY' and i['code'] == 'period_label_repeated'
               for i in bad['data']['source_period_issues']['issues'])
    assert bad['selection_hash'] != good['selection_hash']
    assert bad['data']['eligibility'] == good['data']['eligibility']
    assert ambiguous == original


def test_consistent_reference_keeps_existing_quality_and_selection_contract():
    raw = source()
    assert raw['status'] == 'ok' and raw['data']['quality']['issues'] == []
    context = financial_research._build('AAPL', raw)
    assert 'source_period_issues' not in context['data']
    assert context['status'] == 'ok'


def test_existing_annotations_cannot_leave_an_ambiguous_snapshot_ok():
    raw = source(('2024', '2023', '2023'))
    raw['status'] = 'ok'
    prior_count = raw['data']['quality']['issue_count']
    result = annotate_period_quality(raw)
    assert result['status'] == 'partial'
    assert result['data']['quality']['issue_count'] == prior_count
    assert raw['status'] == 'ok'
