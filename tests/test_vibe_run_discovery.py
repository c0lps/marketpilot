"""Read-only Vibe run discovery: mock HTTP plus a local artifact fixture.

No real Vibe REST call, no CLI subprocess and no backtest is started here.
"""
import json
import pathlib

import pytest

from marketpilot.adapters import vibe


class _Response:
    def __init__(self, payload, error=None):
        self._payload = payload
        self._error = error

    def raise_for_status(self):
        if self._error is not None:
            raise self._error

    def json(self):
        return self._payload


class _Client:
    """Stub of httpx.AsyncClient; class attributes are set per test."""
    payload = []
    error = None

    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url):
        return _Response(_Client.payload, _Client.error)


def _roots(tmp_path, monkeypatch, count=9):
    root = tmp_path / 'vibe' / 'runs'
    for index in range(count):
        run = root / f'run{index:02d}'
        (run / 'artifacts').mkdir(parents=True)
        (run / 'code').mkdir()
        (run / 'artifacts/metrics.csv').write_text('annual_return,sharpe\n0.1,1.2\n')
        (run / 'artifacts/validation.json').write_text(json.dumps({'walk_forward': {'folds': 3}}))
        (run / 'config.json').write_text(json.dumps({'codes': ['AAPL'], 'start_date': '2024-01-01', 'end_date': '2025-01-01'}))
        (run / 'code/signal_engine.py').write_text('# fixture\n')
    monkeypatch.setattr(vibe, 'DATA', tmp_path)
    monkeypatch.setattr(vibe, 'VIBE_DIR', tmp_path / 'missing-vibe')

    class _Path(type(pathlib.Path())):
        @classmethod
        def home(cls):
            return tmp_path / 'nohome'

    monkeypatch.setattr(vibe, 'Path', _Path)
    monkeypatch.setattr(vibe.httpx, 'AsyncClient', _Client)
    _Client.payload = []
    _Client.error = None
    return root


@pytest.mark.asyncio
async def test_rest_empty_keeps_all_local_runs(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    result = await vibe.VibeAdapter(None).runs()
    runs = result['data']
    assert len(runs) == 9
    assert result['status'] == 'ok'
    assert 'existing artifacts' in result['source'] and 'empty' in result['source']
    assert all(row['discovery_sources'] == ['existing artifacts'] for row in runs)
    assert all(row['code_sha256'] and row['metrics'] for row in runs)


@pytest.mark.asyncio
async def test_rest_one_plus_local_nine_merges(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    _Client.payload = {'runs': [{'run_id': 'rest-01', 'status': 'completed', 'metrics': {'sharpe': 0.5},
                                 'start_date': '2025-01-01', 'end_date': '2025-06-01', 'timestamp': '2026-10-09T00:00:00Z'}]}
    result = await vibe.VibeAdapter(None).runs()
    runs = result['data']
    assert len(runs) == 10
    assert result['source'] == 'Vibe REST + existing artifacts (read-only)'
    rest = next(row for row in runs if row['run_id'] == 'rest-01')
    assert rest['discovery_sources'] == ['Vibe REST'] and rest['metrics'] == {'sharpe': 0.5}
    assert sum(row['run_id'].startswith('run') for row in runs) == 9


@pytest.mark.asyncio
async def test_duplicate_id_keeps_local_metrics_and_hash(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    local = (await vibe.VibeAdapter(None).runs())['data'][0]
    _Client.payload = [{'run_id': local['run_id'], 'metrics': {'sharpe': 99.0}, 'timestamp': '2099-01-01T00:00:00Z'}]
    runs = (await vibe.VibeAdapter(None).runs())['data']
    duplicate = next(row for row in runs if row['run_id'] == local['run_id'])
    assert len(runs) == 9
    assert duplicate['discovery_sources'] == ['Vibe REST', 'existing artifacts']
    assert duplicate['metrics'] == local['metrics'] and duplicate['code_sha256'] == local['code_sha256']


@pytest.mark.asyncio
async def test_rest_failure_still_returns_local(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    _Client.error = RuntimeError('ConnectError fixture')
    result = await vibe.VibeAdapter(None).runs()
    assert result['status'] == 'ok' and len(result['data']) == 9


@pytest.mark.asyncio
async def test_malformed_entries_are_not_counted_as_runs(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch, count=0)
    _Client.payload = {'runs': [None, 'fixture', {'no_id': 1}, {'run_id': 'bad id!'}, {'id': 'ok-01'}]}
    result = await vibe.VibeAdapter(None).runs()
    assert [row['run_id'] for row in result['data']] == ['ok-01']
    _Client.payload = {'unknown_shape': [{'run_id': 'ok-02'}]}
    assert (await vibe.VibeAdapter(None).runs())['data'] == []


def test_run_rows_accepts_bare_and_wrapped_lists():
    assert [row['run_id'] for row in vibe.run_rows([{'run_id': 'a'}])] == ['a']
    assert [row['run_id'] for row in vibe.run_rows({'items': [{'id': 'b'}]})] == ['b']
    assert vibe.run_rows({'result': 'nope'}) == [] and vibe.run_rows(None) == []


def test_merge_prefers_complete_local_record():
    local = [{'run_id': 'x', 'metrics': {'sharpe': 1.0}, 'code_sha256': 'abc', 'artifact': '/tmp/m.csv'}]
    rest = [{'run_id': 'x', 'metrics': {'sharpe': 2.0}, 'artifact': '/other'}]
    merged = vibe.merge_run_rows(local, rest)
    assert len(merged) == 1 and merged[0]['artifact'] == '/tmp/m.csv' and merged[0]['metrics'] == {'sharpe': 1.0}


def test_catalog_metrics_are_finite_and_json_serializable():
    result = vibe.run_rows([{'run_id': 'finite', 'metrics': {
        'sharpe': '1.25', 'zero': 0, 'bad': 'broken', 'nan': 'NaN',
        'inf': float('inf'), 'empty': '', 'bool': True, 'none': None}}])
    assert result[0]['metrics'] == {'sharpe': 1.25, 'zero': 0.0, 'bad': None,
                                   'nan': None, 'inf': None, 'empty': None, 'bool': None, 'none': None}
    json.dumps(result, allow_nan=False)


def test_catalog_preserves_public_comparison_metadata_only():
    row = vibe.run_rows([{'run_id': 'config', 'config': {'codes': ['AAPL.US'],
        'interval': '1D', 'commission': 0, 'source': 'yfinance', 'engine': 'daily',
        'api_key': 'fixture-secret'}, 'code_sha256': 'a' * 64,
        'walk_forward': {'windows': [{'return': 0.1}]}}])[0]
    assert row['codes'] == ['AAPL.US'] and row['config']['commission'] == 0
    assert row['code_sha256'] == 'a' * 64 and row['walk_forward']['windows']
    assert 'api_key' not in row['params'] and 'api_key' not in row['config']


def test_duplicate_local_run_from_multiple_roots_is_one_experiment():
    first = {'run_id': 'same', 'metrics': {'sharpe': 1}, 'artifact': '/first'}
    second = {'run_id': 'same', 'metrics': {'sharpe': 99}, 'artifact': '/second'}
    merged = vibe.merge_run_rows([first, second], [])
    assert len(merged) == 1 and merged[0]['artifact'] == '/first'
    assert first == {'run_id': 'same', 'metrics': {'sharpe': 1}, 'artifact': '/first'}


@pytest.mark.asyncio
async def test_invalid_local_metric_does_not_hide_whole_run(tmp_path, monkeypatch):
    root = _roots(tmp_path, monkeypatch, count=1)
    (root / 'run00/artifacts/metrics.csv').write_text('annual_return,sharpe,max_drawdown\n0.1,NaN,broken\n')
    result = await vibe.VibeAdapter(None).runs()
    assert result['data'][0]['metrics'] == {'annual_return': 0.1, 'sharpe': None, 'max_drawdown': None}
    json.dumps(result, allow_nan=False)
