import concurrent.futures
import asyncio
import json
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from marketpilot import app as app_module
from marketpilot import storage_status as module


def database(root, pending=0):
    with sqlite3.connect(root/'cache.sqlite3') as db:
        db.execute('CREATE TABLE archive_operations (id TEXT, state TEXT, created_at TEXT)')
        for i in range(pending):
            db.execute('INSERT INTO archive_operations VALUES (?, ?, ?)',(str(i),'pending','2026-10-01T00:00:00+00:00'))
        db.execute("INSERT INTO archive_operations VALUES ('done','completed','2026-09-01T00:00:00+00:00')")
    return root/'cache.sqlite3'


def test_missing_directory_does_not_initialize_databases(tmp_path):
    root=tmp_path/'missing'
    result=module.StorageMonitor(root).snapshot()
    assert result['status']=='unavailable'
    assert result['database']['pending_operations'] is None
    assert not root.exists()
    assert str(root) not in json.dumps(result)


def test_file_sizes_sqlite_pages_and_pending_are_real_read_only_metadata(tmp_path):
    db=database(tmp_path,2)
    (tmp_path/'history.duckdb').write_bytes(b'not a DuckDB; never opened')
    (tmp_path/'observations.parquet').write_bytes(b'export')
    archives=tmp_path/'archives';archives.mkdir()
    (archives/'sentiment-test.jsonl.gz').write_bytes(b'not gzip; metadata only')
    (archives/'news-revisions-test.jsonl.gz').write_bytes(b'news')
    before={p:p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['status']=='warning'
    assert result['database']['pending_operations']==2
    assert result['database']['oldest_pending_at']=='2026-10-01T00:00:00+00:00'
    assert result['database']['page_size']>0
    assert result['database']['page_count']*result['database']['page_size']==db.stat().st_size
    assert result['archives']['groups']['observations']['count']==1
    assert result['archives']['groups']['news_revisions']['bytes']==4
    assert result['archives']['observations_without_manifest']==1
    assert result['archives']['content_verified'] is False
    assert result['files']['duckdb']['bytes']==len(b'not a DuckDB; never opened')
    assert result['files']['parquet']['bytes']==6
    assert 'archive_pending' in result['warnings']
    assert {p:p.read_bytes() for p in before}==before
    assert not any(p.name.endswith(('-wal','-shm')) for p in tmp_path.iterdir())


def test_manifest_counts_are_inventory_not_integrity_claims(tmp_path):
    database(tmp_path)
    archive=tmp_path/'archives';archive.mkdir()
    (archive/'alert-one.jsonl.gz').write_text('archive')
    (archive/'alert-one.jsonl.gz.manifest.json').write_text('invalid metadata content')
    (archive/'alert-orphan.jsonl.gz.manifest.json').write_text('{}')
    result=module.StorageMonitor(tmp_path).snapshot()['archives']
    assert result['observations_without_manifest']==0
    assert result['orphan_manifests']==1
    assert result['content_verified'] is False


def test_symlinks_are_excluded_and_reported_without_target_leak(tmp_path):
    database(tmp_path)
    archive=tmp_path/'archives';archive.mkdir()
    target=tmp_path/'private-secret';target.write_text('secret')
    (archive/'sentiment-link.jsonl.gz').symlink_to(target)
    (tmp_path/'history.duckdb').symlink_to(target)
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['files']['duckdb']['status']=='skipped_symlink'
    assert result['archives']['skipped_entries']==1
    assert result['archives']['groups']['observations']['count']==0
    assert result['status']=='partial'
    assert 'private-secret' not in json.dumps(result)


def test_archive_directory_symlink_is_not_walked(tmp_path):
    database(tmp_path)
    target=tmp_path/'outside';target.mkdir();(target/'alert-x.jsonl.gz').write_text('private')
    (tmp_path/'archives').symlink_to(target,target_is_directory=True)
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['archives']['complete'] is False
    assert result['archives']['status']=='skipped_symlink'


def test_scan_limit_is_an_explicit_lower_bound(tmp_path,monkeypatch):
    database(tmp_path)
    archive=tmp_path/'archives';archive.mkdir()
    for i in range(6):(archive/f'alert-{i}.jsonl.gz').write_bytes(b'x')
    monkeypatch.setattr(module,'MAX_ARCHIVE_ENTRIES',3)
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['status']=='partial'
    assert result['archives']['complete'] is False
    assert result['archives']['entries_scanned']==3
    assert result['archives']['groups']['observations']['count']==3
    assert result['archives']['observations_without_manifest'] is None
    assert 'archive_scan_limit' in result['warnings']


def test_null_or_unknown_operation_state_is_pending_not_completed(tmp_path):
    with sqlite3.connect(tmp_path/'cache.sqlite3') as db:
        db.execute('CREATE TABLE archive_operations (id TEXT, state TEXT, created_at TEXT)')
        db.executemany('INSERT INTO archive_operations VALUES (?,?,?)',[
            ('null-state',None,'2026-09-02T00:00:00+00:00'),
            ('odd-state','reconciling','2026-09-03T00:00:00+00:00'),
            ('done','completed','2026-09-01T00:00:00+00:00')])
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['database']['pending_operations']==2
    assert result['database']['unknown_state_operations']==2
    assert result['database']['oldest_pending_at']=='2026-09-02T00:00:00+00:00'
    assert result['status']=='warning'
    assert 'archive_pending' in result['warnings']
    assert 'archive_operations_unknown_state' in result['warnings']


def test_unparseable_pending_timestamp_keeps_count_and_degrades_time_only(tmp_path):
    with sqlite3.connect(tmp_path/'cache.sqlite3') as db:
        db.execute('CREATE TABLE archive_operations (id TEXT, state TEXT, created_at BLOB)')
        db.execute('INSERT INTO archive_operations VALUES (?,?,?)',('blob-op','pending',sqlite3.Binary(b'\x00\xffnot-a-time')))
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['database']['pending_operations']==1
    assert result['database']['oldest_pending_at'] is None
    assert result['database']['pending_timestamp_unknown'] is True
    assert 'archive_pending_timestamp_unknown' in result['warnings']
    assert result['database']['status']=='ok'


def test_corrupt_or_locked_sqlite_never_looks_like_zero_pending(tmp_path):
    db=database(tmp_path)
    with sqlite3.connect(db) as writer:
        writer.execute('BEGIN EXCLUSIVE')
        result=module.StorageMonitor(tmp_path).snapshot()
        assert result['database']['pending_operations'] is None
        assert result['database']['status']=='unavailable'
        assert result['status']=='partial'
    db.write_bytes(b'broken SQLite')
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['database']['pending_operations'] is None
    assert 'database_unavailable' in result['warnings']


def test_legacy_database_missing_tracking_not_false_zero(tmp_path):
    with sqlite3.connect(tmp_path/'cache.sqlite3') as db:db.execute('CREATE TABLE legacy (id TEXT)')
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['database']['pending_operations'] is None
    assert result['database']['tracking_available'] is False
    assert 'archive_tracking_unavailable' in result['warnings']


def test_sqlite_symlink_never_opened(tmp_path,monkeypatch):
    target=tmp_path/'secret.sqlite3';target.write_bytes(b'secret')
    (tmp_path/'cache.sqlite3').symlink_to(target)
    def forbidden(*args,**kwargs):raise AssertionError('must not open symlink')
    monkeypatch.setattr(module.sqlite3,'connect',forbidden)
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['database']['status']=='skipped_symlink'
    assert result['database']['pending_operations'] is None


def test_low_volume_threshold_and_unknown_volume(tmp_path,monkeypatch):
    database(tmp_path)
    monkeypatch.setattr(module.shutil,'disk_usage',lambda p:SimpleNamespace(total=100*1024**3,free=2*1024**3,used=98*1024**3))
    result=module.StorageMonitor(tmp_path).snapshot()
    assert 'disk_low' in result['warnings']
    assert result['volume']['free_ratio']==.02
    def unavailable(p):raise OSError('private filesystem path')
    monkeypatch.setattr(module.shutil,'disk_usage',unavailable)
    result=module.StorageMonitor(tmp_path).snapshot()
    assert result['volume']['free_bytes'] is None
    assert 'volume_unavailable' in result['warnings']
    assert 'private filesystem' not in json.dumps(result)


def test_cache_singleflight_and_callers_cannot_mutate_shared_result(tmp_path,monkeypatch):
    monitor=module.StorageMonitor(tmp_path);original=monitor._collect
    entered=threading.Event();release=threading.Event();calls=[]
    def collect():
        calls.append(1);entered.set();assert release.wait(2)
        return original()
    monkeypatch.setattr(monitor,'_collect',collect)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures=[pool.submit(monitor.snapshot) for _ in range(6)]
        assert entered.wait(2);release.set()
        results=[f.result() for f in futures]
    assert len(calls)==1
    results[0]['warnings'].append('caller-mutation')
    assert 'caller-mutation' not in monitor.snapshot()['warnings']
    monitor._expires=0;monitor.snapshot();assert len(calls)==2


def test_endpoint_offloads_io_and_does_not_start_tasks(tmp_path,monkeypatch):
    calls=[];owner=threading.get_ident()
    class Monitor:
        def snapshot(self):
            try:asyncio.get_running_loop()
            except RuntimeError:pass
            else:raise AssertionError('storage I/O must run off the event loop')
            calls.append(threading.get_ident())
            return {'status':'ok','source':'local file metadata'}
    monkeypatch.setattr(app_module,'service',SimpleNamespace(storage_monitor=Monitor()))
    # Do not enter the lifespan: it would replace service with a real Service and
    # start production collection tasks. A plain TestClient serves requests only.
    client=TestClient(app_module.app)
    try:
        response=client.get('/api/storage-status')
        assert response.status_code==200
        assert response.json()['status']=='ok'
    finally:client.close()
    assert calls and all(t!=owner for t in calls)
