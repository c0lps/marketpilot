"""Archive correctness with temporary stores; never trims production evidence."""
import gzip,json
from pathlib import Path
from types import SimpleNamespace
import duckdb
import pytest
from marketpilot.storage import Store

@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)

def seed(store):
    for i in range(3):store.save('row-'+str(i),'sentiment','NVDA',{'value':i})

def archive(store):
    seed(store);assert store.archive_excess('sentiment','NVDA',keep=1)==2
    return next((store.directory/'archives').glob('sentiment-*.jsonl.gz'))

def mirror(store):
    with duckdb.connect(str(store.directory/'history.duckdb')) as db:
        return db.execute('SELECT id,kind,ticker,timestamp,payload FROM observations ORDER BY id').fetchall()


def test_archive_has_verified_manifest_and_preserves_exact_content(store):
    seed(store);before=mirror(store)
    assert store.archive_excess('sentiment','NVDA',keep=1)==2
    path=next((store.directory/'archives').glob('sentiment-*.jsonl.gz'))
    assert path.with_name(path.name+'.manifest.json').exists()
    info=store.inspect_archive(path)
    assert info['integrity']=='verified' and info['records']==2 and info['kind']=='sentiment'
    assert store.restore_archive(path)==2
    assert mirror(store)==before
    assert store.restore_archive(path)==0


def test_restore_never_overwrites_a_newer_or_different_record(store):
    path=archive(store)
    store.save('row-0','workspace_task','NVDA',{'result':'must remain'})
    before=mirror(store)
    with pytest.raises(ValueError):store.restore_archive(path)
    assert mirror(store)==before and store.snapshot('row-0')=={'result':'must remain'}


def test_malformed_late_record_is_rejected_before_either_database_changes(store):
    path=archive(store);before=mirror(store)
    legacy=store.directory/'archives'/'sentiment-legacy.jsonl.gz'
    with gzip.open(path,'rt') as source:lines=source.readlines()
    with gzip.open(legacy,'wt') as output:output.write(lines[0]);output.write('{broken json}\n')
    with pytest.raises(ValueError):store.restore_archive(legacy)
    assert mirror(store)==before and len(store.history('sentiment','NVDA'))==1


def test_legacy_archive_is_validated_and_restorable_without_claiming_hash_provenance(store):
    path=archive(store);legacy=store.directory/'archives'/'sentiment-legacy.jsonl.gz';legacy.write_bytes(path.read_bytes())
    assert store.inspect_archive(legacy)['integrity']=='legacy_crc_only'
    assert store.restore_archive(legacy)==2 and store.restore_archive(legacy)==0


def test_manifest_tampering_is_not_silently_treated_as_legacy(store):
    path=archive(store);manifest=path.with_name(path.name+'.manifest.json')
    info=json.loads(manifest.read_text());info['records']+=1;manifest.write_text(json.dumps(info))
    before=mirror(store)
    with pytest.raises(ValueError):store.restore_archive(path)
    assert mirror(store)==before


def test_archive_write_failure_keeps_both_hot_stores(store,monkeypatch):
    import marketpilot.observation_archives as module
    seed(store);before=mirror(store)
    def failed(*a,**k):raise OSError('synthetic durable write error')
    monkeypatch.setattr(module,'write_archive',failed)
    with pytest.raises(OSError):store.archive_excess('sentiment','NVDA',keep=1)
    assert mirror(store)==before and len(store.history('sentiment','NVDA'))==3


def test_compaction_mirror_failure_is_recorded_and_replayable(store,monkeypatch):
    seed(store);before=mirror(store);original=store._sync_archive_operation
    def failed(*a):raise OSError('synthetic mirror failure')
    monkeypatch.setattr(store,'_sync_archive_operation',failed)
    with pytest.raises(OSError):store.archive_excess('sentiment','NVDA',keep=1)
    assert len(store.history('sentiment','NVDA'))==1 and mirror(store)==before
    pending=store.archive_operations(pending_only=True)
    assert len(pending)==1 and pending[0]['operation']=='compact'
    monkeypatch.setattr(store,'_sync_archive_operation',original)
    assert store.reconcile_archive_operation(pending[0]['id'])['state']=='completed'
    assert len(mirror(store))==1


def test_restore_mirror_failure_is_recorded_and_replayable(store,monkeypatch):
    path=archive(store);original=store._sync_archive_operation
    def failed(*a):raise OSError('synthetic mirror failure')
    monkeypatch.setattr(store,'_sync_archive_operation',failed)
    with pytest.raises(OSError):store.restore_archive(path)
    assert len(store.history('sentiment','NVDA'))==3 and len(mirror(store))==1
    pending=store.archive_operations(pending_only=True)
    assert len(pending)==1 and pending[0]['operation']=='restore'
    monkeypatch.setattr(store,'_sync_archive_operation',original)
    assert store.reconcile_archive_operation(pending[0]['id'])['state']=='completed' and len(mirror(store))==3


def test_replay_does_not_delete_an_explicitly_restored_current_row(store,monkeypatch):
    seed(store);original=store._sync_archive_operation
    monkeypatch.setattr(store,'_sync_archive_operation',lambda *a:(_ for _ in ()).throw(OSError('fixture')))
    with pytest.raises(OSError):store.archive_excess('sentiment','NVDA',keep=1)
    pending=store.archive_operations(pending_only=True)[0];path=store.directory/'archives'/pending['filename']
    monkeypatch.setattr(store,'_sync_archive_operation',original)
    store.restore_archive(path)
    assert store.reconcile_archive_operation(pending['id'])['state']=='completed'
    assert len(store.history('sentiment','NVDA'))==3 and len(mirror(store))==3


def test_late_wrong_kind_record_cannot_partially_modify_duckdb(store):
    path=archive(store);before=mirror(store);legacy=store.directory/'archives'/'sentiment-invalid.jsonl.gz'
    with gzip.open(path,'rt') as source:rows=[json.loads(line) for line in source]
    rows[1]['kind']='workspace_task'
    with gzip.open(legacy,'wt') as output:
        for row in rows:output.write(json.dumps(row)+'\n')
    with pytest.raises(ValueError):store.restore_archive(legacy)
    assert mirror(store)==before and len(store.history('sentiment','NVDA'))==1


@pytest.mark.parametrize('damage',['duplicate','nonfinite','truncated'])
def test_invalid_legacy_batch_is_rejected_before_data_writes(store,damage):
    path=archive(store);before=mirror(store);legacy=store.directory/'archives'/'sentiment-invalid.jsonl.gz'
    with gzip.open(path,'rt') as source:rows=[json.loads(line) for line in source]
    if damage=='duplicate':rows[1]=rows[0]
    elif damage=='nonfinite':rows[1]['payload']='{"value":NaN}'
    with gzip.open(legacy,'wt') as output:
        for row in rows:output.write(json.dumps(row)+'\n')
    if damage=='truncated':legacy.write_bytes(legacy.read_bytes()[:-6])
    with pytest.raises((ValueError,OSError,EOFError)):store.restore_archive(legacy)
    assert mirror(store)==before and len(store.history('sentiment','NVDA'))==1


def test_mirror_only_conflict_is_rejected_before_any_canonical_insert(store):
    path=archive(store)
    with duckdb.connect(str(store.directory/'history.duckdb')) as db:
        db.execute("INSERT INTO observations VALUES ('row-1','workspace_task','NVDA','2026-01-01T00:00:00+00:00','{}')")
    before=mirror(store)
    with pytest.raises(ValueError):store.restore_archive(path)
    assert mirror(store)==before and store.snapshot('row-0') is None


@pytest.mark.parametrize('operation',['compact','restore'])
def test_real_mid_transaction_mirror_failure_rolls_back_and_reconciles(store,monkeypatch,operation):
    import marketpilot.storage as module
    seed(store)
    if operation=='restore':store.archive_excess('sentiment','NVDA',keep=1)
    before=mirror(store);connect=module.duckdb.connect;failed=False
    class BrokenMirror:
        def __init__(self,*a,**k):self.db=connect(*a,**k)
        def __enter__(self):return self
        def __exit__(self,*a):self.db.close()
        def execute(self,sql,*args):
            nonlocal failed
            result=self.db.execute(sql,*args)
            if not failed and sql.startswith('DELETE FROM observations' if operation=='compact' else 'INSERT INTO observations'):
                failed=True;raise OSError('synthetic failure after first mirror mutation')
            return result
    monkeypatch.setattr(module.duckdb,'connect',BrokenMirror)
    with pytest.raises(OSError):
        if operation=='compact':store.archive_excess('sentiment','NVDA',keep=1)
        else:store.restore_archive(next((store.directory/'archives').glob('*.jsonl.gz')))
    monkeypatch.setattr(module.duckdb,'connect',connect)
    assert mirror(store)==before
    pending=store.archive_operations(pending_only=True)
    assert len(pending)==1 and pending[0]['error']=='OSError'
    assert store.reconcile_archive_operation(pending[0]['id'])['state']=='completed'
    assert len(mirror(store))==(1 if operation=='compact' else 3)


def test_failed_canonical_commit_keeps_hot_data_and_never_starts_mirror_delete(store,monkeypatch):
    import sqlite3
    seed(store);before=mirror(store);connect=store.connect
    class FailingCommit:
        def __init__(self):self.db=connect()
        def __enter__(self):return self
        def __exit__(self,*a):
            self.db.rollback();self.db.close();raise sqlite3.OperationalError('synthetic canonical commit failure')
        def execute(self,*a):return self.db.execute(*a)
    monkeypatch.setattr(store,'connect',FailingCommit)
    with pytest.raises(sqlite3.OperationalError):store.archive_excess('sentiment','NVDA',keep=1)
    monkeypatch.setattr(store,'connect',connect)
    assert mirror(store)==before and len(store.history('sentiment','NVDA'))==3 and store.archive_operations()==[]
    path=next((store.directory/'archives').glob('*.jsonl.gz'))
    assert store.inspect_archive(path)['integrity']=='verified'


def test_pending_replay_refuses_an_archive_changed_after_acceptance(store,monkeypatch):
    seed(store);original=store._sync_archive_operation
    monkeypatch.setattr(store,'_sync_archive_operation',lambda *a:(_ for _ in ()).throw(OSError('fixture')))
    with pytest.raises(OSError):store.archive_excess('sentiment','NVDA',keep=1)
    record=store.archive_operations(pending_only=True)[0];path=store.directory/'archives'/record['filename']
    before=mirror(store);path.write_bytes(path.read_bytes()+b'corrupt')
    monkeypatch.setattr(store,'_sync_archive_operation',original)
    with pytest.raises((ValueError,OSError,EOFError)):store.reconcile_archive_operation(record['id'])
    assert mirror(store)==before and store.archive_operations(pending_only=True)


def test_normal_save_survives_retention_failure(store,monkeypatch):
    def failed(*a):raise OSError('synthetic retention error')
    monkeypatch.setattr(store,'archive_excess',failed)
    store.save('fresh','sentiment','NVDA',{'value':'new observation'})
    assert store.snapshot('fresh')=={'value':'new observation'} and len(mirror(store))==1


def test_cli_preview_is_read_only_even_when_duckdb_is_open(store):
    import subprocess,sys
    path=archive(store);before=mirror(store)
    with duckdb.connect(str(store.directory/'history.duckdb')):
        result=subprocess.run([sys.executable,'scripts/restore_observation_archive.py',str(path),'--data-dir',str(store.directory)],capture_output=True,text=True)
    assert result.returncode==0
    data=json.loads(result.stdout);assert data['mode']=='preview' and data['archive']['records']==2
    assert mirror(store)==before and len(store.history('sentiment','NVDA'))==1
    result=subprocess.run([sys.executable,'scripts/restore_observation_archive.py',str(path),'--data-dir',str(store.directory),'--apply'],capture_output=True,text=True)
    assert result.returncode==0 and json.loads(result.stdout)['restored']==2
    result=subprocess.run([sys.executable,'scripts/restore_observation_archive.py',str(path),'--data-dir',str(store.directory),'--apply'],capture_output=True,text=True)
    assert result.returncode==0 and json.loads(result.stdout)['restored']==0


def test_retry_finishes_pending_marker_when_both_stores_already_have_rows(store):
    path=archive(store);assert store.restore_archive(path)==2
    record=next(row for row in store.archive_operations() if row['operation']=='restore')
    with store.connect() as db:db.execute("UPDATE archive_operations SET state='pending',finished_at=NULL WHERE id=?",(record['id'],))
    assert store.restore_archive(path)==0 and store.archive_operations(pending_only=True)==[]


def test_restore_refuses_external_paths_and_symlink_files(store,tmp_path):
    path=archive(store);before=mirror(store)
    alias=store.directory/'archives'/'sentiment-alias.jsonl.gz';alias.symlink_to(path)
    outside=tmp_path/'sentiment-outside.jsonl.gz';outside.write_bytes(path.read_bytes())
    for candidate in (alias,outside):
        with pytest.raises(ValueError):store.restore_archive(candidate)
    assert mirror(store)==before


def test_reconciliation_cli_previews_then_replays_exact_pending_operation(store,monkeypatch):
    import subprocess,sys
    seed(store);original=store._sync_archive_operation
    monkeypatch.setattr(store,'_sync_archive_operation',lambda *a:(_ for _ in ()).throw(OSError('fixture')))
    with pytest.raises(OSError):store.archive_excess('sentiment','NVDA',keep=1)
    monkeypatch.setattr(store,'_sync_archive_operation',original)
    record=store.archive_operations(pending_only=True)[0]
    args=[sys.executable,'scripts/restore_observation_archive.py','--data-dir',str(store.directory),'--reconcile',record['id']]
    before=mirror(store);preview=subprocess.run(args,capture_output=True,text=True)
    assert preview.returncode==0 and json.loads(preview.stdout)['mode']=='reconcile_preview' and mirror(store)==before
    applied=subprocess.run([*args,'--apply'],capture_output=True,text=True)
    assert applied.returncode==0 and json.loads(applied.stdout)['state']=='completed' and len(mirror(store))==1


def test_null_state_operation_is_pending_and_blocks_export(store):
    seed(store)
    with store.connect() as db:
        db.execute("INSERT INTO archive_operations VALUES ('legacy-op','compact','legacy-op.jsonl.gz','fp',NULL,0,'2026-10-01T00:00:00+00:00',NULL,NULL,0)")
    pending=store.archive_operations(pending_only=True)
    assert [row['id'] for row in pending]==['legacy-op']
    with pytest.raises(ValueError,match='reconciliation pending'):store.export()
    from marketpilot.observation_archives import read_operations
    preview=read_operations(store.directory)
    assert preview['pending_count']==1 and preview['operations'][0]['id']=='legacy-op'
    with store.connect() as db:db.execute("UPDATE archive_operations SET state='completed' WHERE id='legacy-op'")
    assert store.archive_operations(pending_only=True)==[]
    store.export();assert (store.directory/'observations.parquet').exists()


def test_pending_archive_prevents_exporting_an_unreconciled_mirror(store,monkeypatch):
    seed(store);original=store._sync_archive_operation
    monkeypatch.setattr(store,'_sync_archive_operation',lambda *a:(_ for _ in ()).throw(OSError('fixture')))
    with pytest.raises(OSError):store.archive_excess('sentiment','NVDA',keep=1)
    with pytest.raises(ValueError,match='reconciliation pending'):store.export()
    assert not (store.directory/'observations.parquet').exists()
    monkeypatch.setattr(store,'_sync_archive_operation',original)
    store.reconcile_archive_operation(store.archive_operations(pending_only=True)[0]['id'])
    store.export();assert (store.directory/'observations.parquet').exists()
