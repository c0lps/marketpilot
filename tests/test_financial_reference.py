"""Standardized financial reference: contract, one-shot worker protocol, service.

Hermetic: the Node worker is replaced by a temporary Python script started as a
real child process through the injected ``command`` (test-only) hook, so spawn,
EOF, exit, timeout, cancel and reaping are exercised without any provider
request, cookie, credential or npm install. The service/API tests use the real
envelope/cache plumbing with a fake scanner and adapter.
"""
import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import marketpilot.adapters.financial_reference as fr_module
from marketpilot import app as app_module
from marketpilot import service as service_module
from marketpilot.adapters.financial_reference import FinancialReferenceAdapter
from marketpilot.instruments import ETF_SYMBOLS, ETF_UNDERLYINGS
from marketpilot.models import envelope
from marketpilot.service import Service
from marketpilot.storage import Store

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / 'workers/tradingview-history/financial_fields.json'
WORKER_PATH = ROOT / 'workers/tradingview-history/financials_worker.mjs'
CONTRACT = json.loads(CONTRACT_PATH.read_text(encoding='utf-8'))
METRIC_IDS = [metric['id'] for metric in CONTRACT['metrics']]
STEMS = [metric['stem'] for metric in CONTRACT['metrics']]

FAKE_TEMPLATE = '''import json, os, sys, time
MODE = __MODE__
QUOTE = json.loads(__QUOTE__)
DIR = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(DIR, "env.json"), "w", encoding="utf-8") as handle:
    json.dump(dict(os.environ), handle)
with open(os.path.join(DIR, "pids.log"), "a", encoding="utf-8") as handle:
    handle.write(str(os.getpid()) + "\\n")
raw = sys.stdin.read()
try:
    request = json.loads(raw)
except ValueError:
    request = None
with open(os.path.join(DIR, "request.log"), "a", encoding="utf-8") as handle:
    handle.write(raw.replace("\\n", " ") + "\\n")
rid = request.get("id") if isinstance(request, dict) else None
symbol = request.get("symbol") if isinstance(request, dict) else None
if MODE == "eof":
    sys.exit(0)
if MODE == "badjson":
    sys.stdout.write("not-json\\n")
    sys.exit(0)
if MODE == "oversize":
    sys.stdout.write("x" * (2 * 1024 * 1024 + 16) + "\\n")
    sys.exit(0)
if MODE == "invalid_utf8":
    sys.stdout.buffer.write(b'{"id":"\\xff"}\\n')
    sys.exit(0)
if MODE == "error_code":
    sys.stdout.write(json.dumps({"id": rid, "symbol": symbol, "status": "error", "code": "TIMEOUT"}) + "\\n")
    sys.exit(0)
if MODE == "delay":
    time.sleep(5.0)
payload = {"id": rid, "symbol": symbol, "status": "ok", "quote": QUOTE}
if MODE == "exit":
    sys.stdout.write(json.dumps(payload) + "\\n")
    sys.exit(3)
if MODE == "bad_id":
    payload["id"] = 42
if MODE == "bad_symbol":
    payload["symbol"] = "NYSE:AAPL"
sys.stdout.write(json.dumps(payload) + "\\n")
if MODE == "extra_frame":
    sys.stdout.write(json.dumps({"id": "extra"}) + "\\n")
sys.stdout.flush()
'''


def epoch(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


FY_LABELS = ['2023', '2022', '2021']
FY_ANCHORS = ['2023-09-30', '2022-09-30', '2021-09-30']
FQ_LABELS = ['2024-Q1', '2023-Q4']
FQ_ANCHORS = ['2023-12-30', '2023-09-30']


def quote(**overrides):
    payload = {
        'pro_name': 'NASDAQ:AAPL',
        'listed_exchange': 'NASDAQ',
        'type': 'stock',
        'typespecs': ['common'],
        'description': 'Apple Inc',
        'fundamental_currency_code': 'USD',
        'currency_code': 'USD',
        'fiscal_period_fy_h': list(FY_LABELS),
        'fiscal_period_end_fy_h': [epoch(day) for day in FY_ANCHORS],
        'fiscal_period_fq_h': list(FQ_LABELS),
        'fiscal_period_end_fq_h': [epoch(day) for day in FQ_ANCHORS],
    }
    for stem in STEMS:
        payload[f'{stem}_fy_h'] = [100.0, -50.0, 0.0]
        payload[f'{stem}_fq_h'] = [2e9, 1e9]
    payload.update(overrides)
    return payload


def with_fy(payload, labels, anchors):
    payload = dict(payload, fiscal_period_fy_h=list(labels),
                   fiscal_period_end_fy_h=[epoch(day) for day in anchors])
    for stem in STEMS:
        payload[f'{stem}_fy_h'] = [float(index + 1) for index in range(len(anchors))]
    return payload


def make_worker(tmp_path, mode='ok', payload=None, name=None):
    directory = tmp_path / (name or mode)
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / 'worker.py'
    script.write_text(
        FAKE_TEMPLATE.replace('__MODE__', repr(mode)).replace(
            '__QUOTE__', repr(json.dumps(payload if payload is not None else quote()))),
        encoding='utf-8')
    return script, directory


def make_adapter(tmp_path, mode='ok', payload=None, timeout=5.0, env=None, name=None):
    script, directory = make_worker(tmp_path, mode, payload, name)
    seen = []

    def environment_factory():
        seen.append(True)
        return {'PATH': os.environ.get('PATH', '')} if env is None else dict(env)

    adapter = FinancialReferenceAdapter(
        environment_factory=environment_factory,
        command=[sys.executable, str(script)],
        timeout=timeout)
    return adapter, directory, seen


def seen_env(directory):
    return json.loads((directory / 'env.json').read_text(encoding='utf-8'))


def seen_pids(directory):
    path = directory / 'pids.log'
    if not path.exists():
        return []
    return [int(line) for line in path.read_text(encoding='utf-8').split() if line.strip()]


def requests_sent(directory):
    path = directory / 'request.log'
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError('condition was not reached in time')


# ------------------------------------------------------------------- contract
def test_single_fixed_contract_is_shared_with_the_node_worker():
    assert CONTRACT['schema_version'] == 'financial-reference-v1'
    assert CONTRACT['periods'] == ['fy', 'fq']
    assert len(CONTRACT['metrics']) == 9
    assert [metric['id'] for metric in CONTRACT['metrics']] == [
        'total_revenue', 'net_income', 'cash_f_operating_activities', 'capital_expenditures',
        'free_cash_flow', 'total_assets', 'total_liabilities', 'total_debt',
        'cash_n_short_term_invest']
    for metric in CONTRACT['metrics']:
        assert metric['id'] == metric['stem']
        assert metric['kind'] in ('instant', 'duration')
        assert metric['statement'] in ('income', 'cash_flow', 'balance')
        assert metric['label']
    assert WORKER_PATH.is_file()
    worker_source = WORKER_PATH.read_text(encoding='utf-8')
    assert 'financial_fields.json' in worker_source
    assert 'readFileSync(0' in worker_source
    assert 'createProxy' in worker_source


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_worker_javascript_is_syntactically_valid_without_network():
    result = subprocess.run([shutil.which('node'), '--check', str(WORKER_PATH)],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr[-400:]


# --------------------------------------------------------------------- worker
async def test_fy_and_fq_are_read_in_one_request_and_rows_bind_to_anchors(tmp_path):
    adapter, directory, seen = make_adapter(tmp_path)
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert seen == [True]
    assert result['status'] == 'ok'
    assert result['source'] == 'TradingView standardized financial reference (anonymous)'
    assert result['timestamp'] is None and result['delay_level'] == 'unknown'
    assert result['retrieved_at']
    assert result['data']['ticker'] == 'AAPL'
    assert result['data']['company_symbol'] == 'NASDAQ:AAPL'
    assert result['data']['applicability'] == 'financial_reference'
    assert result['data']['amount_currency'] == 'USD'
    assert result['data']['quote_currency'] == 'USD'
    assert result['data']['issuer_reporting_currency'] is None
    assert result['data']['fx_rate'] is None
    assert result['data']['fx_conversion_verified'] is False
    assert result['data']['eligibility'] == {'point_in_time': False, 'valuation': False}
    assert result['data']['source_url'] == 'https://www.tradingview.com/symbols/NASDAQ-AAPL/financials-overview/'
    assert [metric['id'] for metric in result['data']['metrics']] == METRIC_IDS
    periods = result['data']['periods']
    assert periods['FY']['period_kind'] == 'FY'
    assert periods['FY']['period_label_field'] == 'fiscal_period_fy_h'
    assert periods['FY']['period_anchor_field'] == 'fiscal_period_end_fy_h'
    assert [row['source_period_anchor'] for row in periods['FY']['rows']] == list(reversed(FY_ANCHORS))
    assert [row['provider_period_label'] for row in periods['FY']['rows']] == list(reversed(FY_LABELS))
    assert [row['source_period_anchor'] for row in periods['FQ']['rows']] == list(reversed(FQ_ANCHORS))
    values = [row['values']['total_revenue'] for row in periods['FY']['rows']]
    assert values == [0.0, -50.0, 100.0]
    for row in periods['FY']['rows'] + periods['FQ']['rows']:
        assert set(row['values']) == set(METRIC_IDS)
        assert row['reported_period_end'] is None
        assert row['published_at'] is None
        assert row['filed_at'] is None
    quality = result['data']['quality']
    assert quality['total_cells'] == 45 and quality['available_cells'] == 45
    assert quality['missing_cells'] == 0 and quality['issue_count'] == 0
    assert len(result['dataset_hash']) == 64
    sent = requests_sent(directory)
    assert len(sent) == 1 and set(sent[0]) == {'id', 'symbol'}
    assert sent[0]['symbol'] == 'NASDAQ:AAPL'
    pids = seen_pids(directory)
    assert len(pids) == 1 and not alive(pids[0])
    assert adapter._tasks == set()


async def test_dataset_hash_is_stable_across_retrievals(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path)
    try:
        first = await adapter.financials('NASDAQ:AAPL')
        second = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert first['dataset_hash'] == second['dataset_hash']
    assert len(seen_pids(directory)) == 2


async def test_source_label_year_may_differ_from_anchor_year(tmp_path):
    # NVDA counterexample: supplier label 2025 with anchor 2026-01-31 is the
    # supplier's own fiscal label, not an issuer period end and not a conflict.
    payload = with_fy(quote(pro_name='NASDAQ:NVDA'), ['2025', '2024'], ['2026-01-31', '2025-01-26'])
    adapter, _, _ = make_adapter(tmp_path, payload=payload)
    try:
        result = await adapter.financials('NASDAQ:NVDA')
    finally:
        await adapter.close()
    assert result['status'] == 'ok'
    rows = result['data']['periods']['FY']['rows']
    assert [row['provider_period_label'] for row in rows] == ['2024', '2025']
    assert [row['source_period_anchor'] for row in rows] == ['2025-01-26', '2026-01-31']
    assert result['data']['quality']['issue_count'] == 0


async def test_metadata_error_disables_only_that_period(tmp_path):
    payload = quote(fiscal_period_fy_h=['2023', '2022', '2021'],
                    fiscal_period_end_fy_h=[epoch('2023-09-30'), epoch('2022-09-30')])
    adapter, _, _ = make_adapter(tmp_path, payload=payload)
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    periods = result['data']['periods']
    assert result['status'] == 'partial'
    assert periods['FY']['rows'] == []
    assert periods['FY']['issues'][0]['code'] == 'metadata_length'
    assert len(periods['FQ']['rows']) == 2
    assert periods['FQ']['issues'] == []


@pytest.mark.parametrize('overrides,code', [
    ({'fiscal_period_fy_h': ['2023', '23', '2022']}, 'label_invalid'),
    ({'fiscal_period_fy_h': ['2023', '2022', '2021', '2020']}, 'metadata_length'),
    ({'fiscal_period_end_fy_h': [epoch('2023-09-30'), epoch('2023-09-30'), epoch('2021-09-30')]}, 'anchor_duplicate'),
    ({'fiscal_period_end_fy_h': [epoch('2021-09-30'), epoch('2022-09-30'), epoch('2023-09-30')]}, 'anchor_order'),
    ({'fiscal_period_end_fy_h': [int(time.time()) + 864000, epoch('2022-09-30'), epoch('2021-09-30')]}, 'anchor_invalid'),
    ({'fiscal_period_end_fy_h': [1700000000.5, epoch('2022-09-30'), epoch('2021-09-30')]}, 'anchor_invalid'),
    ({'fiscal_period_fy_h': None}, 'metadata_missing'),
])
async def test_bad_period_metadata_is_rejected_not_repaired(tmp_path, overrides, code):
    adapter, _, _ = make_adapter(tmp_path, payload=quote(**overrides))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    periods = result['data']['periods']
    assert periods['FY']['rows'] == []
    assert periods['FY']['issues'][0]['code'] == code
    assert len(periods['FQ']['rows']) == 2
    assert result['status'] == 'partial'


async def test_dr_amount_currency_is_not_claimed_as_issuer_currency(tmp_path):
    payload = quote(pro_name='NYSE:BABA', listed_exchange='NYSE', type='dr',
                    typespecs=[], description='Alibaba Group Holding DR',
                    fundamental_currency_code='USD', currency_code='USD')
    adapter, _, _ = make_adapter(tmp_path, payload=payload)
    try:
        result = await adapter.financials('NYSE:BABA')
    finally:
        await adapter.close()
    assert result['status'] == 'ok'
    data = result['data']
    assert data['instrument_type'] == 'dr'
    assert data['amount_currency'] == 'USD'
    assert data['issuer_reporting_currency'] is None
    assert data['fx_rate'] is None and data['fx_conversion_verified'] is False
    assert data['field_sources']['amount_currency'] == 'fundamental_currency_code'
    assert data['field_sources']['quote_currency'] == 'currency_code'
    assert data['quality']['issue_count'] == 0


async def test_missing_amount_currency_nulls_amounts_without_defaulting_to_usd(tmp_path):
    adapter, _, _ = make_adapter(tmp_path, payload=quote(fundamental_currency_code=None))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['data']['amount_currency'] is None
    assert result['status'] == 'unavailable'
    reasons = [issue['code'] for issue in result['data']['quality']['issues']]
    assert 'amount_currency_missing' in reasons
    for period in result['data']['periods'].values():
        for row in period['rows']:
            assert set(row['values'].values()) == {None}


async def test_malformed_amount_currency_nulls_amounts_and_flags_it(tmp_path):
    adapter, _, _ = make_adapter(tmp_path, payload=quote(fundamental_currency_code='US'))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['data']['amount_currency'] is None
    assert result['status'] == 'unavailable'
    assert any(issue['code'] == 'amount_currency_missing'
               for issue in result['data']['quality']['issues'])


async def test_wrong_length_metric_array_nulls_only_that_column(tmp_path):
    adapter, _, _ = make_adapter(tmp_path, payload=quote(net_income_fy_h=[1.0, 2.0]))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    periods = result['data']['periods']
    assert result['status'] == 'partial'
    assert all(row['values']['net_income'] is None for row in periods['FY']['rows'])
    assert [row['values']['total_revenue'] for row in periods['FY']['rows']] == [0.0, -50.0, 100.0]
    assert any(issue['code'] == 'column_length' and issue['metric'] == 'net_income'
               for issue in periods['FY']['issues'])
    assert result['data']['quality']['missing_cells'] == 3


async def test_non_finite_and_bool_values_become_null_but_zero_and_negative_are_kept(tmp_path):
    adapter, _, _ = make_adapter(
        tmp_path, payload=quote(total_assets_fy_h=[True, float('nan'), float('inf')]))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['status'] == 'partial'
    rows = result['data']['periods']['FY']['rows']
    assert all(row['values']['total_assets'] is None for row in rows)
    assert all(row['values']['total_revenue'] == value for row, value in zip(rows, [0.0, -50.0, 100.0]))
    assert any(issue['code'] == 'invalid_value' and issue['metric'] == 'total_assets'
               for issue in result['data']['periods']['FY']['issues'])


async def test_fund_identity_is_not_applicable_without_fabricated_zero(tmp_path):
    payload = quote(pro_name='AMEX:SPY', listed_exchange='AMEX', type='fund',
                    typespecs=['etf'], description='SPDR S&P 500 ETF')
    adapter, _, _ = make_adapter(tmp_path, payload=payload)
    try:
        result = await adapter.financials('AMEX:SPY')
    finally:
        await adapter.close()
    assert result['status'] == 'not_applicable'
    data = result['data']
    assert data['applicability'] == 'not_applicable'
    assert data['periods']['FY']['rows'] == [] and data['periods']['FQ']['rows'] == []
    assert data['quality']['total_cells'] == 0
    assert 'ETF' in data['reason']
    assert len(result['dataset_hash']) == 64


async def test_unknown_identity_is_unavailable(tmp_path):
    adapter, _, _ = make_adapter(tmp_path, payload=quote(type='crypto', typespecs=[]))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'instrument_unverified'


async def test_identity_mismatch_never_returns_another_listing(tmp_path):
    adapter, _, _ = make_adapter(tmp_path, payload=quote(pro_name='NASDAQ:MSFT'))
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'symbol_mismatch'
    adapter, _, _ = make_adapter(tmp_path, payload=quote(listed_exchange='NYSE'), name='listed')
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'symbol_mismatch'


# ------------------------------------------------------------------- protocol
@pytest.mark.parametrize('mode,code', [
    ('bad_id', 'protocol_mismatch'),
    ('bad_symbol', 'protocol_mismatch'),
    ('badjson', 'protocol_invalid'),
    ('invalid_utf8', 'protocol_invalid'),
    ('oversize', 'protocol_oversize'),
    ('extra_frame', 'protocol_extra_frame'),
    ('eof', 'worker_eof'),
    ('exit', 'worker_exit'),
    ('error_code', 'provider_error'),
])
async def test_bad_worker_protocol_is_rejected_and_reaped(tmp_path, mode, code):
    adapter, directory, _ = make_adapter(tmp_path, mode=mode)
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['timestamp'] is None
    assert result['diagnostics'][0]['code'] == code
    pids = seen_pids(directory)
    assert len(pids) == 1 and not alive(pids[0])
    assert adapter._tasks == set()


async def test_child_environment_is_reconstrained_to_the_allowlist(tmp_path):
    env = {'PATH': os.environ.get('PATH', ''), 'HOME': str(tmp_path / 'home'),
           'DEEPSEEK_API_KEY': 'do-not-forward', 'NODE_OPTIONS': '--inspect',
           'MARKETPILOT_TV_PROXY': 'http://127.0.0.1:17890'}
    adapter, directory, seen = make_adapter(tmp_path, env=env)
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert seen == [True]
    environ = seen_env(directory)
    allowed = set(fr_module.ENV_ALLOWLIST) | {'MARKETPILOT_TV_PROXY'}
    assert set(environ) - {'__CF_USER_TEXT_ENCODING', 'LC_CTYPE'} <= allowed
    assert 'DEEPSEEK_API_KEY' not in environ and 'HOME' not in environ and 'NODE_OPTIONS' not in environ
    assert environ['MARKETPILOT_TV_PROXY'] == 'http://127.0.0.1:17890'
    assert '17890' not in json.dumps(result, ensure_ascii=False)


async def test_missing_runtime_is_explicit_and_installs_nothing(tmp_path):
    adapter = FinancialReferenceAdapter(environment_factory=lambda: {}, root=tmp_path)
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'runtime_missing'
    assert not (tmp_path / 'workers').exists()


async def test_timeout_is_bounded_and_reaps(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path, mode='delay', timeout=0.4)
    try:
        started = time.monotonic()
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
    assert time.monotonic() - started < 3.0
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'worker_timeout'
    pids = seen_pids(directory)
    assert pids and not alive(pids[0])


async def test_queued_cancel_does_not_kill_the_active_request(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path, mode='delay', timeout=5.0)
    try:
        active = asyncio.create_task(adapter.financials('NASDAQ:AAPL'))
        await wait_until(lambda: len(seen_pids(directory)) == 1)
        queued = asyncio.create_task(adapter.financials('NASDAQ:AAPL'))
        await asyncio.sleep(0.05)
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await queued
    finally:
        await adapter.close()
    assert active.done()
    pids = seen_pids(directory)
    assert len(pids) == 1 and not alive(pids[0])


async def test_cancel_while_reading_reaps_worker_and_repeated_cancel_still_reaps(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path, mode='delay', timeout=5.0)
    try:
        request = asyncio.create_task(adapter.financials('NASDAQ:AAPL'))
        await wait_until(lambda: len(seen_pids(directory)) == 1)
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request
    finally:
        await adapter.close()
    pid = seen_pids(directory)[0]
    assert not alive(pid)
    assert adapter._tasks == set()


async def test_close_during_spawn_waits_for_the_handle_and_reaps(tmp_path, monkeypatch):
    adapter, _, _ = make_adapter(tmp_path, mode='delay')
    original = asyncio.create_subprocess_exec
    started = asyncio.Event()
    release = asyncio.Event()
    created = []

    async def gated(*args, **kwargs):
        started.set()
        await release.wait()
        proc = await original(*args, **kwargs)
        created.append(proc)
        return proc

    monkeypatch.setattr(asyncio, 'create_subprocess_exec', gated)
    try:
        request = asyncio.create_task(adapter.financials('NASDAQ:AAPL'))
        await started.wait()
        closing = asyncio.create_task(adapter.close())
        await wait_until(lambda: adapter.closed)
        release.set()
        await closing
        with pytest.raises(asyncio.CancelledError):
            await request
    finally:
        await adapter.close()
    assert len(created) == 1 and created[0].returncode is not None


async def test_pending_cap_rejects_without_spawning(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path)
    adapter._pending = fr_module.MAX_PENDING
    try:
        result = await adapter.financials('NASDAQ:AAPL')
    finally:
        await adapter.close()
        adapter._pending = 0
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'too_many_pending'
    assert seen_pids(directory) == []


async def test_close_rejects_new_requests_and_is_idempotent(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path)
    await adapter.close()
    await adapter.close()
    result = await adapter.financials('NASDAQ:AAPL')
    assert result['status'] == 'unavailable'
    assert result['diagnostics'][0]['code'] == 'closed'
    assert seen_pids(directory) == []


async def test_invalid_symbol_is_rejected_without_spawning(tmp_path):
    adapter, directory, _ = make_adapter(tmp_path)
    try:
        for symbol in ('AAPL', 'OTC:AAPL', 'NASDAQ:TOOLONGTICKER', 'NASDAQ:A B', 42, None):
            result = await adapter.financials(symbol)
            assert result['status'] == 'unavailable'
            assert result['diagnostics'][0]['code'] == 'invalid_symbol'
    finally:
        await adapter.close()
    assert seen_pids(directory) == []


# -------------------------------------------------------------------- service
@pytest.fixture
async def service(tmp_path):
    instance = Service(Store(tmp_path))
    yield instance
    await instance.close()


def scanner(symbol):
    return envelope({'tradingview_symbol': 'NASDAQ:' + symbol, 'listing_exchange': 'NASDAQ'},
                    'TradingView scanner', 'unknown')


async def test_known_etf_answers_without_any_io(service):
    async def forbidden(*args, **kwargs):
        raise AssertionError('known ETF must not touch a provider or the worker')

    service.tradingview.quote = forbidden
    service.financial_reference.financials = forbidden
    result = await service.financials('SPY')
    assert result['status'] == 'not_applicable'
    assert result['timestamp'] is None
    assert result['data']['applicability'] == 'not_applicable'
    assert result['data']['periods']['FY']['rows'] == []
    assert result['data']['underlying_lookup'] == 'not_performed'
    assert service.store.get('financial-reference-v1:SPY') is None
    assert service.financial_reference._tasks == set()


async def test_leveraged_etf_names_its_underlying_but_does_not_look_it_up(service):
    async def forbidden(*args, **kwargs):
        raise AssertionError('underlying company must not be auto-fetched')

    service.tradingview.quote = forbidden
    service.financial_reference.financials = forbidden
    symbol = sorted(ETF_UNDERLYINGS)[0]
    result = await service.financials(symbol)
    assert result['status'] == 'not_applicable'
    assert result['data']['underlying_company'] == ETF_UNDERLYINGS[symbol]
    assert result['data']['underlying_lookup'] == 'not_performed'


async def test_provider_confirmed_fund_is_not_applicable_without_local_registry(service):
    assert 'VTI' not in ETF_SYMBOLS
    calls = []

    async def fake_quote(symbol):
        return envelope({'tradingview_symbol': 'AMEX:VTI'}, 'TradingView scanner', 'unknown')

    async def fake_financials(qualified):
        calls.append(qualified)
        result = envelope({'ticker': 'VTI', 'applicability': 'not_applicable',
                           'periods': {'FY': {'rows': [], 'issues': []},
                                       'FQ': {'rows': [], 'issues': []}}},
                          'TradingView standardized financial reference (anonymous)', 'unknown',
                          'not_applicable')
        result['timestamp'] = None
        return result

    service.tradingview.quote = fake_quote
    service.financial_reference.financials = fake_financials
    result = await service.financials('VTI')
    assert calls == ['AMEX:VTI']
    assert result['status'] == 'not_applicable'


async def test_reference_is_cached_separately_and_saves_no_snapshot(service):
    calls = []

    async def fake_quote(symbol):
        return scanner(symbol)

    async def fake_financials(qualified):
        calls.append(qualified)
        result = envelope({'ticker': 'AAPL', 'applicability': 'financial_reference',
                           'periods': {'FY': {'rows': [], 'issues': []},
                                       'FQ': {'rows': [], 'issues': []}}},
                          'TradingView standardized financial reference (anonymous)', 'unknown')
        result['timestamp'] = None
        return result

    def forbidden_save(*args, **kwargs):
        raise AssertionError('financial reference must not persist a snapshot or report')

    service.tradingview.quote = fake_quote
    service.financial_reference.financials = fake_financials
    service.store.save = forbidden_save
    first = await service.financials('AAPL')
    second = await service.financials('AAPL')
    assert first['status'] == 'ok' and second['status'] == 'ok'
    assert calls == ['NASDAQ:AAPL']
    key = 'financial-reference-v1:AAPL'
    assert service.store.get(key) is not None
    assert service.store.get('quote-v4:yahoo:AAPL') is None
    assert service.store.get('history-v3:AAPL:1d') is None
    assert service.store.history('price_history', 'AAPL') == []


async def test_unconfirmed_listing_never_starts_the_worker(service):
    async def fake_quote(symbol):
        return envelope({'tradingview_symbol': 'OTC:AAPL'}, 'TradingView scanner', 'unknown')

    async def forbidden(*args, **kwargs):
        raise AssertionError('unconfirmed listing must not request financials')

    service.tradingview.quote = fake_quote
    service.financial_reference.financials = forbidden
    result = await service.financials('AAPL')
    assert result['status'] == 'unavailable'
    assert result['timestamp'] is None
    assert '交易所' in result['data']['reason']


async def test_whole_financial_chain_is_bounded(service, monkeypatch):
    monkeypatch.setattr(service_module, 'FINANCIAL_REFERENCE_TIMEOUT', 0.05)

    async def fake_quote(symbol):
        return scanner(symbol)

    async def slow(*args, **kwargs):
        await asyncio.Future()

    service.tradingview.quote = fake_quote
    service.financial_reference.financials = slow
    result = await asyncio.wait_for(service.financials('AAPL'), 1.0)
    assert result['status'] == 'unavailable'


async def test_scanner_failure_is_an_explicit_unavailable(service):
    async def broken(symbol):
        raise RuntimeError('fixture')

    async def forbidden(*args, **kwargs):
        raise AssertionError('no worker after scanner failure')

    service.tradingview.quote = broken
    service.financial_reference.financials = forbidden
    result = await service.financials('AAPL')
    assert result['status'] == 'unavailable'
    assert result['data']['periods'] == {}


async def test_service_close_collects_the_financial_adapter(service):
    calls = []

    async def close():
        calls.append('closed')

    service.financial_reference.close = close
    await service.close()
    assert calls == ['closed']


# ------------------------------------------------------------------------ api
def test_fundamentals_api_reads_through_the_disconnect_bound_service(tmp_path, monkeypatch):
    calls = []

    class TestService(Service):
        def __init__(self):
            super().__init__(Store(tmp_path))

        async def financials(self, symbol):
            calls.append(symbol)
            result = envelope({'ticker': symbol, 'applicability': 'financial_reference',
                               'periods': {}}, 'TradingView standardized financial reference (anonymous)',
                              'unknown')
            result['timestamp'] = None
            return result

    monkeypatch.setattr(app_module, 'Service', TestService)
    with TestClient(app_module.app) as client:
        response = client.get('/api/fundamentals/AAPL')
        assert response.status_code == 200
        payload = response.json()
        assert payload['data']['ticker'] == 'AAPL'
        assert payload['status'] == 'ok'
        assert calls == ['AAPL']
        assert client.get('/api/fundamentals/AAPL').status_code == 200
        assert calls == ['AAPL', 'AAPL']


async def test_trailing_content_is_rejected_without_waiting_for_eof(tmp_path):
    adapter, directory, seen = make_adapter(tmp_path)
    script = directory / 'worker.py'
    script.write_text(script.read_text() + "\nsys.stdout.write('x')\nsys.stdout.flush()\ntime.sleep(1.5)\n")
    try:
        started = time.monotonic()
        result = await adapter.financials('NASDAQ:AAPL')
        elapsed = time.monotonic() - started
        assert result['diagnostics'][0]['code'] == 'protocol_extra_frame'
        assert elapsed < 1, 'extra output must be rejected at its first byte, not after EOF'
    finally:
        await adapter.close()


async def test_real_node_oneshot_flushes_a_valid_large_frame(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is unavailable')
    directory = tmp_path / 'node-worker'
    package = directory / 'node_modules/@mathieuc/tradingview'
    package.mkdir(parents=True)
    shutil.copy2(WORKER_PATH, directory / 'financials_worker.mjs')
    shutil.copy2(CONTRACT_PATH, directory / 'financial_fields.json')
    (package / 'package.json').write_text(json.dumps({'name':'@mathieuc/tradingview','type':'module','exports':'./index.mjs'}))
    payload = quote(description='x' * 400_000)
    (package / 'quote.json').write_text(json.dumps(payload))
    (package / 'index.mjs').write_text("""import {readFileSync} from 'node:fs';
export class TradingViewClient {async close(){}}
export function createProxy(){return {}}
export async function getQuotes(query){return {[query.symbols[0]]:JSON.parse(readFileSync(new URL('./quote.json',import.meta.url),'utf8'))}}
""")
    adapter = FinancialReferenceAdapter(environment_factory=lambda:{}, command=[node,str(directory/'financials_worker.mjs')])
    original = adapter._read_line
    async def slow_consumer(proc):
        await asyncio.sleep(.05)
        return await original(proc)
    adapter._read_line = slow_consumer
    try:
        result = await adapter.financials('NASDAQ:AAPL')
        assert result['status'] == 'ok', 'a valid frame below the limit must not be truncated at process exit'
        assert len(result['data']['periods']['FY']['rows']) == len(FY_LABELS)
    finally:
        await adapter.close()


def test_metric_contract_duplicate_keys_are_rejected(tmp_path):
    duplicate = json.loads(json.dumps(CONTRACT))
    duplicate['metrics'][1]['id'] = duplicate['metrics'][0]['id']
    path = tmp_path / 'contract.json';path.write_text(json.dumps(duplicate))
    adapter = FinancialReferenceAdapter(environment_factory=lambda:{})
    adapter.contract_path = path
    with pytest.raises(fr_module._Failure):
        adapter._contract()


def test_dataset_hash_binds_the_metric_source_definition():
    adapter = FinancialReferenceAdapter(environment_factory=lambda:{})
    payload = quote()
    first = adapter._build('NASDAQ:AAPL', payload)
    revised = json.loads(json.dumps(CONTRACT))
    metric = revised['metrics'][0];old_stem=metric['stem'];metric['stem']='different_source_metric'
    for kind in ('fy','fq'):
        payload[f"{metric['stem']}_{kind}_h"] = list(payload[f'{old_stem}_{kind}_h'])
    adapter._contract_cache = revised
    second = adapter._build('NASDAQ:AAPL', payload)
    assert first['data']['periods']['FY']['rows'] == second['data']['periods']['FY']['rows']
    assert first['dataset_hash'] != second['dataset_hash'], 'same numbers from different metric definitions need distinct provenance'
