"""Offline security directory: schema/hash/count validation, lazy single load,
name search semantics and the read-only HTTP route.

Every fixture is synthetic and local; the only real file read is the pinned
export under ``backend/marketpilot/reference``. No network, no Service, no store,
no model, no task is touched.
"""
import hashlib
import inspect
import json
import socket
import threading

import httpx
import pytest

from marketpilot import security_directory as sd
from marketpilot.instruments import profile

COMMIT = '7a441e3faa4df27a8e67c212c9db95e9e828a1b8'


def sha(records):
    raw = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def record(symbol, name, asset_type='equity', exchange='NMS', mic='XNAS', currency='USD'):
    return {'symbol': symbol, 'name': name, 'directory_asset_type': asset_type,
            'directory_exchange': exchange, 'mic': mic, 'currency': currency}


def metadata_for(records, **overrides):
    per_symbol = {}
    for row in records:
        per_symbol[row['symbol']] = per_symbol.get(row['symbol'], 0) + 1
    meta = {
        'schema_version': sd.SCHEMA_VERSION,
        'commit': COMMIT,
        'repository': 'https://example.invalid/FinanceDatabase',
        'repository_commit_at': '2026-10-18T12:09:58Z',
        'source': 'Fixture directory reference',
        'source_retrieved_at': '2026-10-20T04:45:34+00:00',
        'source_as_of': None,
        'built_at': '2026-10-20T04:47:34+00:00',
        'license': 'MIT',
        'grain': 'symbol + directory_asset_type + directory_exchange',
        'counts': {
            'exported_rows': len(records),
            'source_rows': len(records),
            'excluded_delisted': 0,
            'excluded_unsupported_symbol': 0,
            'ambiguous_symbols': sum(1 for count in per_symbol.values() if count > 1),
        },
        'records_sha256': sha(records),
        'limitations': ['fixture only; directory reference is not a security master', '交易状态未核验'],
    }
    meta.update(overrides)
    return meta


def write_directory(path, records, **meta_overrides):
    payload = {'metadata': metadata_for(records, **meta_overrides), 'records': records}
    path.write_bytes(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    return path


def base_records():
    return [
        record('AAPL', 'Apple Inc.'),
        record('VTI', 'Vanguard Total Stock Market Index Fund ETF Shares', 'etf', 'PCX', 'ARCX'),
        record('NVDA', 'NVIDIA Corporation'),
    ]


def assert_unavailable(result, reason):
    assert result['status'] == 'unavailable'
    assert result['reason'] == reason
    assert result['items'] == [] and result['source_count'] == 0
    assert result['metadata'] == {}
    encoded = json.dumps(result, ensure_ascii=False)
    assert 'Traceback' not in encoded and 'Error' not in encoded


def test_valid_fixture_search_metadata_and_copies(tmp_path, monkeypatch):
    path = write_directory(tmp_path / 'directory.json', base_records())
    reads = []
    real_read = sd._read_bytes

    def counting(p):
        reads.append(p)
        return real_read(p)

    monkeypatch.setattr(sd, '_read_bytes', counting)
    directory = sd.SecurityDirectory(path=path)
    assert reads == [], '构造不得读取文件'
    result = directory.search('aapl')
    assert reads == [path], '首次搜索只读取一次'
    assert result['status'] == 'ok' and result['source_count'] == 3
    assert result['data_basis'] == 'directory_reference'
    assert result['metadata']['source_commit'] == COMMIT
    assert result['metadata']['source_as_of'] is None, '缺失的来源时点不得被推断'
    assert result['metadata']['repository_commit_at'] == '2026-10-18T12:09:58Z'
    assert result['metadata']['limitations']
    assert result['ambiguous_symbols'] == []
    item = result['items'][0]
    for field in ('symbol', 'name', 'directory_asset_type', 'directory_exchange',
                  'currency', 'mic', 'candidate_id', 'selectable'):
        assert field in item, field
    assert item['symbol'] == 'AAPL' and item['candidate_id'] == 'AAPL:equity:NMS'
    assert item['selectable'] is True and item['listing_verified'] is False
    assert item['directory_reference_status'] == 'reference_only'
    encoded = json.dumps(result, ensure_ascii=False)
    assert str(path) not in encoded, '响应不得暴露本机路径'
    assert 'records' not in result and 'https://example.invalid' not in encoded
    # Mutating a response copy must not corrupt the internal index/cache.
    item['name'] = 'MUTATED'
    result['metadata']['limitations'].append('MUTATED')
    result['metadata']['source_commit'] = '0' * 40
    again = directory.search('AAPL')
    assert again['items'][0]['name'] == 'Apple Inc.'
    assert again['metadata']['limitations'] == metadata_for(base_records())['limitations']
    assert again['metadata']['source_commit'] == COMMIT
    assert len(reads) == 1, '缓存命中后不得重复读取'


def test_search_ordering_alias_whitespace_and_limit(tmp_path):
    records = [
        record('AAPL', 'Apple Inc.'),
        record('AAPX', 'Apple Extras Corp'),
        record('ZZAP', 'Example Apple Subsidiary'),
        record('BETA', 'Beta Holdings'),
    ]
    for index in range(15):
        records.append(record('AL%02d' % index, 'Alpha Omega %02d' % index))
    path = write_directory(tmp_path / 'directory.json', records)
    directory = sd.SecurityDirectory(path=path)
    exact = directory.search('  aApL  ')
    assert exact['items'][0]['symbol'] == 'AAPL', '代码完全一致优先'
    ordered = directory.search('apple')
    symbols = [item['symbol'] for item in ordered['items']]
    assert symbols.index('AAPX') < symbols.index('ZZAP'), '名称前缀排在名称子串之前'
    assert symbols[0] == 'AAPL'
    assert len(directory.search('alpha omega')['items']) == 12, '最多12条'
    assert directory.search('不存在的名字')['items'] == []
    alias = directory.search('苹果公司', {'AAPL': ['苹果公司']})
    assert [item['symbol'] for item in alias['items']] == ['AAPL']
    # Alias only matches symbols that exist in the directory.
    assert directory.search('特斯拉', {'TSLA': ['特斯拉']})['items'] == []
    exact_name = directory.search('beta holdings')
    assert exact_name['items'][0]['symbol'] == 'BETA'


def test_ambiguous_candidates_are_not_selectable(tmp_path):
    records = [record('AAPL', 'Apple Inc.'), record('AAPL', 'Apple ETF Trust', 'etf', 'PCX', 'ARCX')]
    path = write_directory(tmp_path / 'directory.json', records)
    result = sd.SecurityDirectory(path=path).search('AAPL')
    assert result['status'] == 'ok' and len(result['items']) == 2
    assert result['ambiguous_symbols'] == ['AAPL']
    assert {item['candidate_id'] for item in result['items']} == {'AAPL:equity:NMS', 'AAPL:etf:PCX'}
    for item in result['items']:
        assert item['selectable'] is False
        assert item['ambiguity']['candidate_count'] == 2
        assert '不能直接加入' in item['ambiguity']['note']
    with pytest.raises(sd.DirectoryUnavailable):
        sd._validate_records(records * 2)


@pytest.mark.parametrize('case', [
    'missing', 'invalid_json', 'schema', 'commit', 'counts', 'hash', 'root', 'record_exchange',
    'record_name', 'record_symbol', 'record_mic', 'record_currency', 'record_fields',
    'duplicate_key', 'as_of_invalid',
])
def test_invalid_files_yield_stable_unavailable(tmp_path, case):
    path = tmp_path / 'directory.json'
    if case == 'missing':
        pass
    elif case == 'invalid_json':
        path.write_bytes(b'{not json')
    elif case == 'schema':
        write_directory(path, base_records(), schema_version='security-directory-v0')
    elif case == 'commit':
        write_directory(path, base_records(), commit='abc')
    elif case == 'counts':
        write_directory(path, base_records(), counts={'exported_rows': 99, 'ambiguous_symbols': 0})
    elif case == 'hash':
        write_directory(path, base_records())
        payload = json.loads(path.read_text('utf-8'))
        payload['records'][0]['name'] = 'Apple Inc. Tampered'
        path.write_text(json.dumps(payload, ensure_ascii=False), 'utf-8')
    elif case == 'root':
        path.write_text(json.dumps({'metadata': metadata_for(base_records()), 'records': base_records(), 'extra': 1}), 'utf-8')
    elif case == 'record_exchange':
        write_directory(path, [record('AAPL', 'Apple Inc.', exchange='ZZZ')])
    elif case == 'record_name':
        write_directory(path, [record('AAPL', '   ')])
    elif case == 'record_symbol':
        write_directory(path, [record('aapl', 'Apple Inc.')])
    elif case == 'record_mic':
        write_directory(path, [record('AAPL', 'Apple Inc.', mic='x')])
    elif case == 'record_currency':
        write_directory(path, [record('AAPL', 'Apple Inc.', currency='usd')])
    elif case == 'record_fields':
        bad = record('AAPL', 'Apple Inc.')
        bad['market_cap'] = 1
        write_directory(path, [bad])
    elif case == 'duplicate_key':
        write_directory(path, [record('AAPL', 'Apple Inc.'), record('AAPL', 'Apple Inc.')])
    elif case == 'as_of_invalid':
        write_directory(path, base_records(), source_as_of=123)
    directory = sd.SecurityDirectory(path=path)
    result = directory.search('AAPL')
    assert result['status'] == 'unavailable'
    assert result['reason'].startswith('directory_')
    assert result['items'] == [] and result['metadata'] == {}
    encoded = json.dumps(result, ensure_ascii=False)
    assert str(path) not in encoded and 'Traceback' not in encoded
    assert directory.search('AAPL') == result, '失败结果保持稳定'


def test_size_and_record_limits(tmp_path, monkeypatch):
    path = write_directory(tmp_path / 'directory.json', base_records())
    too_large = sd.SecurityDirectory(path=path, max_bytes=10)
    assert too_large.search('AAPL')['reason'] == 'directory_too_large'
    too_many = sd.SecurityDirectory(path=path, max_records=2)
    assert too_many.search('AAPL')['reason'] == 'directory_too_many_records'
    monkeypatch.setattr(sd, '_read_bytes', lambda p: (_ for _ in ()).throw(OSError('boom /secret/path')))
    unreadable = sd.SecurityDirectory(path=path)
    result = unreadable.search('AAPL')
    assert result['reason'] == 'directory_unreadable'
    assert '/secret/path' not in json.dumps(result)


def test_lazy_single_read_under_concurrency(tmp_path, monkeypatch):
    path = write_directory(tmp_path / 'directory.json', base_records())
    calls = []
    real_read = sd._read_bytes
    guard = threading.Lock()

    def counting(p):
        with guard:
            calls.append(p)
        return real_read(p)

    monkeypatch.setattr(sd, '_read_bytes', counting)
    directory = sd.SecurityDirectory(path=path)
    results = []

    def worker():
        results.append(directory.search('AAPL'))
        results.append(directory.snapshot())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1, '并发首载只能读取一次'
    assert all(row['status'] == 'ok' for row in results)
    assert all(row['source_count'] == 3 for row in results)


def test_real_pinned_directory_is_usable(tmp_path):
    assert sd.DEFAULT_PATH.exists()
    assert sd.DEFAULT_PATH.stat().st_size <= sd.MAX_BYTES
    directory = sd.SecurityDirectory()
    expected = {
        'AAPL': ('equity', 'NMS'), 'BABA': ('equity', 'NYQ'),
        'VTI': ('etf', 'PCX'), 'SPY': ('etf', 'PCX'), 'TSLL': ('etf', 'NGM'),
    }
    for symbol, (asset_type, exchange) in expected.items():
        result = directory.search(symbol)
        assert result['status'] == 'ok'
        assert result['source_count'] == 12195
        assert result['metadata']['source_commit'] == COMMIT
        assert result['metadata']['source_as_of'] is None
        item = result['items'][0]
        assert item['symbol'] == symbol
        assert item['currency'] == 'USD'
        assert item['directory_asset_type'] == asset_type
        assert item['directory_exchange'] == exchange
    chinese = directory.search('英伟达', {'NVDA': ['英伟达']})
    assert chinese['items'][0]['symbol'] == 'NVDA'
    # Local identity is untouched by the directory reference.
    assert profile('VTI')['asset_type'] == 'unknown'
    assert profile('VTI')['identity_state'] == 'unconfirmed'
    assert profile('AAPL')['asset_type'] == 'company'
    assert 'from .service' not in inspect.getsource(sd)
    source = inspect.getsource(sd)
    for forbidden in ('import socket', 'import httpx', 'import requests', 'import urllib', 'import llm', 'LLM(', 'from .service'):
        assert forbidden not in source, forbidden


async def test_http_route_is_offline_and_keeps_local_identity(monkeypatch):
    from marketpilot import market_completion as mc

    def blocked(*args, **kwargs):
        raise AssertionError('符号搜索不得联网')

    def forbidden(*args, **kwargs):
        raise AssertionError('符号搜索不得构造/调用 Service')

    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)
    monkeypatch.setattr(mc, 'service', forbidden)
    import marketpilot.app as app_module

    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url='http://testserver') as client:
        response = await client.get('/api/symbol-search', params={'q': 'AAPL'})
        assert response.status_code == 200
        body = response.json()
        assert {'items', 'source', 'status', 'source_count'} <= set(body)
        assert body['status'] == 'ok' and body['source_count'] == 12195
        item = body['items'][0]
        assert item['symbol'] == 'AAPL'
        assert item['asset_type'] == 'company' and item['identity_state'] == 'confirmed'
        assert item['directory_asset_type'] == 'equity'
        etf = (await client.get('/api/symbol-search', params={'q': 'VTI'})).json()['items'][0]
        assert etf['asset_type'] == 'unknown' and etf['identity_state'] == 'unconfirmed'
        assert etf['directory_asset_type'] == 'etf', '目录分类与本地身份分别展示'
        assert (await client.get('/api/symbol-search', params={'q': '英伟达'})).json()['items'][0]['symbol'] == 'NVDA'
        assert (await client.get('/api/symbol-search', params={'q': 'A'})).status_code == 422
        assert (await client.get('/api/symbol-search', params={'q': 'x' * 101})).status_code == 422
        assert (await client.get('/api/symbol-search', params={'q': 'AA'})).status_code == 200
        # A broken directory returns a stable unavailable result; never the heatmap.
        monkeypatch.setattr(sd, '_default_directory', sd.SecurityDirectory(path='/nonexistent/directory.json'))
        broken = (await client.get('/api/symbol-search', params={'q': 'AAPL'})).json()
        assert broken['status'] == 'unavailable' and broken['items'] == []
        assert broken['reason'] == 'directory_missing'
        assert '/nonexistent' not in json.dumps(broken)
    monkeypatch.setattr(sd, '_default_directory', None)
    assert mc.service is forbidden, '路由不得替换全局 Service'


def test_independent_read_is_bounded_before_json_decode(tmp_path):
    path = tmp_path / 'large.json'
    with path.open('wb') as stream:
        stream.seek(sd.MAX_BYTES + 4096)
        stream.write(b'\n')
    assert len(sd._read_bytes(path)) <= sd.MAX_BYTES + 1


def test_independent_snapshot_cannot_mutate_shared_limitations(tmp_path):
    path = write_directory(tmp_path / 'directory.json', base_records())
    directory = sd.SecurityDirectory(path)
    expected = list(directory.search('AAPL')['metadata']['limitations'])
    directory.snapshot()['metadata']['limitations'].clear()
    assert directory.search('AAPL')['metadata']['limitations'] == expected


@pytest.mark.parametrize('kind', ['long_symbol', 'invented_as_of', 'bool_count'])
def test_independent_export_contract_rejects_invalid_metadata(tmp_path, kind):
    rows = [record('ABCDEFGHIJK' if kind == 'long_symbol' else 'AA', 'Example')]
    overrides = {'source_as_of': '2026-10-20'} if kind == 'invented_as_of' else {}
    if kind == 'bool_count':
        overrides['counts'] = {'exported_rows': True, 'ambiguous_symbols': 0}
    path = write_directory(tmp_path / 'directory.json', rows, **overrides)
    assert sd.SecurityDirectory(path).search('AA')['status'] == 'unavailable'


def test_offline_directory_capability_is_partial_and_local(monkeypatch):
    from marketpilot import capabilities
    monkeypatch.setattr(capabilities, 'configured', lambda key: False)
    row = capabilities.capability_records(dataset='security_directory')['records'][0]
    assert row['evidence_state'] == 'partial'
    assert row['permission']['required_config'] == []
    assert row['permission']['public_endpoints'] is False
    assert row['read_write_boundary']['external_requests'] is False
    assert 'source_as_of=null' in row['time_semantics']['as_of']
    capabilities._assert_exportable({'records': [row]})
