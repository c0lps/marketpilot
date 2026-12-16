"""Bounded, read-only local storage inventory. Never opens DuckDB or archive content."""
import copy
import os
import re
import shutil
import sqlite3
import stat
import threading
import time
from contextlib import closing
from pathlib import Path

from .models import now

MAX_ARCHIVE_ENTRIES=10000
SCAN_SECONDS=.25
CACHE_SECONDS=30
OBSERVATION=re.compile(r'(?:sentiment|options_tv_events|alert)-[\w-]+\.jsonl\.gz$')
NEWS=re.compile(r'news-revisions-[\w-]+\.jsonl\.gz$')
FILES={'sqlite':'cache.sqlite3','sqlite_wal':'cache.sqlite3-wal','sqlite_shm':'cache.sqlite3-shm',
       'duckdb':'history.duckdb','duckdb_wal':'history.duckdb.wal','parquet':'observations.parquet'}


def file_info(path):
    try:
        info=path.lstat()
        if stat.S_ISLNK(info.st_mode):return {'status':'skipped_symlink','bytes':None}
        if not stat.S_ISREG(info.st_mode):return {'status':'not_regular','bytes':None}
        return {'status':'ok','bytes':info.st_size}
    except FileNotFoundError:return {'status':'missing','bytes':0}
    except OSError:return {'status':'unavailable','bytes':None}


def pending_timestamp(value):
    # Legacy rows may store created_at as BLOB or non-ISO text. Unknown time must
    # not erase an otherwise valid pending count.
    if isinstance(value,bytes):
        try:value=value.decode('utf-8')
        except UnicodeDecodeError:return None
    if not isinstance(value,str):return None
    try:
        from datetime import datetime,timezone
        stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:return None
    return stamp.astimezone(timezone.utc).isoformat() if stamp.tzinfo else None


# NULL or any non-'completed' state is unreconciled. A plain state!='completed'
# drops NULL rows because SQL three-valued logic makes the predicate unknown.
PENDING_OPERATIONS="state IS NULL OR state!='completed'"
UNKNOWN_OPERATIONS="state IS NULL OR state NOT IN ('pending','completed')"


def database_info(directory):
    result={'status':'unavailable','tracking_available':None,'pending_operations':None,
            'unknown_state_operations':None,'oldest_pending_at':None,'pending_timestamp_unknown':False,
            'page_size':None,'page_count':None,'free_pages':None}
    path=directory/'cache.sqlite3';entry=file_info(path)
    if entry['status']!='ok':return {**result,'status':entry['status']}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.05)) as db:
            deadline=time.monotonic()+SCAN_SECONDS
            db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
            db.execute('PRAGMA query_only=ON')
            for key in ('page_size','page_count'):
                result[key]=db.execute('PRAGMA '+key).fetchone()[0]
            result['free_pages']=db.execute('PRAGMA freelist_count').fetchone()[0]
            found=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archive_operations'").fetchone()
            result['tracking_available']=bool(found)
            if found:
                count,oldest,unknown=db.execute(
                    f"SELECT count(*),min(created_at),coalesce(sum(CASE WHEN {UNKNOWN_OPERATIONS} THEN 1 ELSE 0 END),0)"
                    f" FROM archive_operations WHERE {PENDING_OPERATIONS}").fetchone()
                # Do not expose stored arbitrary text as a timestamp or path.
                oldest=pending_timestamp(oldest)
                result.update(pending_operations=int(count),unknown_state_operations=int(unknown),
                              oldest_pending_at=oldest,
                              pending_timestamp_unknown=bool(count and oldest is None))
            result['status']='ok' if found else 'partial'
    except (OSError,sqlite3.Error,ValueError,TypeError):
        # Missing/locked/corrupt/incomplete schemas must not imply pending=0.
        result.update(status='unavailable',pending_operations=None,unknown_state_operations=None,
                      oldest_pending_at=None,pending_timestamp_unknown=False)
    return result


def archive_info(directory):
    result={'status':'ok','complete':True,'entries_scanned':0,'skipped_entries':0,'content_verified':False,
            'groups':{key:{'count':0,'bytes':0} for key in ('observations','news_revisions','manifests','other')},
            'observations_without_manifest':None,'orphan_manifests':None}
    root=directory/'archives';warnings=[];batches=set();manifests=set()
    try:
        info=root.lstat()
        if stat.S_ISLNK(info.st_mode):return {**result,'status':'skipped_symlink','complete':False},['archive_directory_unavailable']
        if not stat.S_ISDIR(info.st_mode):return {**result,'status':'unavailable','complete':False},['archive_directory_unavailable']
        deadline=time.monotonic()+SCAN_SECONDS
        with os.scandir(root) as entries:
            for entry in entries:
                if result['entries_scanned']>=MAX_ARCHIVE_ENTRIES or time.monotonic()>deadline:
                    result['complete']=False;warnings.append('archive_scan_limit');break
                result['entries_scanned']+=1
                try:
                    meta=entry.stat(follow_symlinks=False)
                    if not stat.S_ISREG(meta.st_mode):
                        result['skipped_entries']+=1;continue
                    name=entry.name
                    if OBSERVATION.fullmatch(name):group='observations';batches.add(name)
                    elif NEWS.fullmatch(name):group='news_revisions'
                    elif name.endswith('.manifest.json') and OBSERVATION.fullmatch(name[:-14]):
                        group='manifests';manifests.add(name[:-14])
                    else:group='other'
                    result['groups'][group]['count']+=1;result['groups'][group]['bytes']+=meta.st_size
                except OSError:result['skipped_entries']+=1
    except FileNotFoundError:
        # A missing archive directory is an empty inventory, not a database claim.
        result['status']='missing'
    except OSError:
        result.update(status='unavailable',complete=False);warnings.append('archive_directory_unavailable')
    if result['skipped_entries']:
        result['complete']=False;warnings.append('archive_entries_skipped')
    if result['complete']:
        result['observations_without_manifest']=len(batches-manifests)
        result['orphan_manifests']=len(manifests-batches)
        if result['orphan_manifests']:warnings.append('orphan_manifests')
    elif result['status']=='ok':result['status']='partial'
    return result,warnings


class StorageMonitor:
    def __init__(self,directory):
        self.directory=Path(directory);self._lock=threading.Lock();self._expires=0.;self._cached=None

    def snapshot(self):
        # Coalesce concurrent requests, including ones from separate worker threads.
        # Return isolated copies so request consumers cannot modify shared state.
        with self._lock:
            if self._cached is None or time.monotonic()>=self._expires:
                self._cached=self._collect();self._expires=time.monotonic()+CACHE_SECONDS
            result=copy.deepcopy(self._cached)
            result['cache_age_seconds']=round(max(0.,CACHE_SECONDS-(self._expires-time.monotonic())),3)
            return result

    def _collect(self):
        result={'status':'ok','observed_at':now(),'source':'local file metadata and read-only SQLite',
                'cache_seconds':CACHE_SECONDS,'warnings':[],
                'scope':'Fixed database/export files and direct archive files only; excludes caches, runtime environments and nested directories. Logical bytes, not allocated disk space.',
                'limits':{'archive_entries':MAX_ARCHIVE_ENTRIES,'scan_seconds':SCAN_SECONDS,'low_free_bytes':1024**3,'low_free_ratio':.05},
                'volume':{'total_bytes':None,'used_bytes':None,'free_bytes':None,'free_ratio':None},
                'files':{},'database':{'status':'unavailable','pending_operations':None,'tracking_available':None,'oldest_pending_at':None},
                'archives':None}
        try:
            root=self.directory.lstat()
            if not stat.S_ISDIR(root.st_mode):raise OSError()
        except OSError:
            result.update(status='unavailable',warnings=['data_directory_unavailable']);return result
        warnings=result['warnings']
        try:
            usage=shutil.disk_usage(self.directory)
            if usage.total<=0:raise OSError()
            ratio=usage.free/usage.total
            result['volume']={'total_bytes':usage.total,'used_bytes':usage.used,'free_bytes':usage.free,'free_ratio':ratio}
            if usage.free<1024**3 or ratio<.05:warnings.append('disk_low')
        except OSError:warnings.append('volume_unavailable')
        result['files']={key:file_info(self.directory/name) for key,name in FILES.items()}
        if any(row['status'] not in ('ok','missing') for row in result['files'].values()):warnings.append('files_unavailable')
        result['database']=database_info(self.directory)
        database=result['database']
        if database['status'] not in ('ok','partial'):warnings.append('database_unavailable')
        elif not database['tracking_available']:warnings.append('archive_tracking_unavailable')
        elif database['pending_operations']:
            warnings.append('archive_pending')
            if database['unknown_state_operations']:warnings.append('archive_operations_unknown_state')
            if database['pending_timestamp_unknown']:warnings.append('archive_pending_timestamp_unknown')
        result['archives'],archive_warnings=archive_info(self.directory);warnings.extend(archive_warnings)
        partial={'volume_unavailable','files_unavailable','database_unavailable','archive_tracking_unavailable',
                 'archive_directory_unavailable','archive_entries_skipped','archive_scan_limit'}
        result['status']='partial' if partial.intersection(warnings) else 'warning' if warnings else 'ok'
        return result
