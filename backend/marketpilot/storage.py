"""Small local store. All blocking I/O is dispatched by callers off the event loop."""
import json, sqlite3, threading, gzip, uuid, time, os, tempfile, logging, hashlib
from datetime import datetime,timezone,timedelta
from pathlib import Path
import duckdb
from itertools import chain
from urllib.parse import urlparse,urlunparse,parse_qsl,urlencode
from .config import DATA
from .models import now
from .pdf_documents import valid_pdf_document
from .news_candidates import read_news_candidates
from .news_view_cache import init_news_generation,read_news_generation

# CASE keeps legacy invalid JSON out of both index construction and lookup.
NEWS_SIGNATURE_SQL="json_extract(CASE WHEN json_valid(payload) THEN payload ELSE '{}' END, '$.signature')"

# A material version is defined by these fields only: refreshed retrieval time,
# last_seen, alias host/path and source health never create a new revision.
MATERIAL_VERSION_FIELDS=('content_hash','event_id','title','url','scope','source_id','source_primary','user_material')


def _material_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _material_title(value):
    return ' '.join(value.split())[:1000] if isinstance(value,str) else None


def _material_url(value):
    # Match legacy excerpt fingerprint equivalence, not fetch permissions.
    if not isinstance(value,str):return None
    try:
        parsed=urlparse(value)
        if (parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username
                or parsed.password or parsed.hostname in ('localhost','127.0.0.1','::1')):return None
        return urlunparse(parsed._replace(fragment='',query=urlencode([
            (key,val) for key,val in parse_qsl(parsed.query)
            if not key.startswith('utm_') and key not in ('gclid','fbclid')])))
    except ValueError:return None


def validate_material_save(item,document):
    """Reject a malformed material pair before any transaction is opened.

    Messages are constant: neither the supplied text nor the URL is echoed.
    Both dictionaries are only read, never mutated.
    """
    if not isinstance(item,dict) or not isinstance(document,dict):raise ValueError('材料保存参数无效')
    for key in ('id','event_id','url','title','retrieved_at'):
        if not isinstance(item.get(key),str) or not item[key]:raise ValueError('材料事件字段无效')
    text=document.get('text')
    if not isinstance(text,str) or not text.strip() or len(text)>60000:raise ValueError('材料正文为空或超长')
    content_hash=item.get('content_hash')
    if not isinstance(content_hash,str) or len(content_hash)!=64:raise ValueError('材料指纹无效')
    if _material_hash(text)!=content_hash:raise ValueError('材料正文与指纹不一致')
    if (document.get('event_id')!=item['event_id'] or document.get('url')!=item['url']
            or document.get('title')!=item['title']):raise ValueError('材料文档与事件不一致')
    if document.get('origin')!='user_excerpt':raise ValueError('材料文档来源无效')
    if (document.get('input_content_hash')!=content_hash
            or document.get('text_sha256')!=content_hash):raise ValueError('材料文档指纹不一致')
    try:
        json.dumps(item,ensure_ascii=False,allow_nan=False)
        json.dumps(document,ensure_ascii=False,allow_nan=False)
    except (TypeError,ValueError):raise ValueError('材料包含不可序列化字段')


def material_document_from_cache(raw,old_event):
    """Return the previously stored full document only if it still binds the
    old event's fingerprint. Undocumented legacy excerpts stay unavailable."""
    if not isinstance(raw,str):return None
    try:document=json.loads(raw)
    except ValueError:return None
    if not isinstance(document,dict):return None
    text=document.get('text')
    content_hash=old_event.get('content_hash')
    if not isinstance(text,str) or not text.strip():return None
    if not isinstance(content_hash,str) or not content_hash:return None
    if _material_hash(text)!=content_hash:return None
    if document.get('event_id')!=old_event.get('event_id'):return None
    old_url=old_event.get('url')
    if not isinstance(old_url,str) or not old_url or _material_url(document.get('url'))!=old_url:return None
    if _material_title(document.get('title'))!=old_event.get('title'):return None
    if document.get('origin') not in (None,'user_excerpt'):return None
    if document.get('input_content_hash',content_hash)!=content_hash:return None
    if document.get('text_sha256',content_hash)!=content_hash:return None
    return document

def validate_fetched_document(event,document):
    """Reject a malformed fetched HTML/PDF publication before any transaction opens.

    Both origins share the same event identity, input fingerprint and text-hash
    checks; only a cached PDF additionally has to satisfy the bounded text-layer
    contract (page counters, ordered physical markers, truncation coherence).
    """
    if not isinstance(event,dict) or not isinstance(document,dict):raise ValueError('正文发布参数无效')
    for key in ('id','event_id','url','title'):
        if not isinstance(event.get(key),str) or not event[key]:raise ValueError('正文发布事件字段无效')
    content_hash=event.get('content_hash')
    if not isinstance(content_hash,str) or not content_hash:raise ValueError('正文发布缺少输入指纹')
    origin=document.get('origin')
    if origin not in ('fetched_html','fetched_pdf'):raise ValueError('正文发布来源无效')
    if origin=='fetched_pdf' and not valid_pdf_document(document):raise ValueError('PDF正文元数据无效')
    for key in ('event_id','url','title'):
        if document.get(key)!=event[key]:raise ValueError('正文发布事件不一致')
    text=document.get('text')
    if not isinstance(text,str) or not text.strip() or len(text)>16000:raise ValueError('正文发布内容无效')
    if document.get('text_sha256')!=_material_hash(text):raise ValueError('正文发布指纹不一致')
    if document.get('input_content_hash')!=content_hash:raise ValueError('正文发布输入指纹不一致')
    try:json.dumps(document,ensure_ascii=False,allow_nan=False)
    except (TypeError,ValueError):raise ValueError('正文包含不可序列化字段')


def _document_snapshot_equal(current,expected):
    """Exact snapshot comparison, including absence, for the CAS guard."""
    if expected is None:return current is None
    if not isinstance(expected,(tuple,list)) or len(expected)!=2:return False
    if current is None:return False
    return current[0]==expected[0] and current[1]==expected[1]


def _document_cache_conflict(current):
    """A pinned excerpt or undocumented legacy body is never replaced by HTML."""
    if current is None or not isinstance(current[0],dict):return False
    value=current[0]
    if value.get('origin')=='user_excerpt':return True
    text=value.get('text')
    return value.get('origin') is None and isinstance(text,str) and bool(text.strip())


class Store:
    def __init__(self, directory=DATA):
        self.directory=directory; directory.mkdir(parents=True, exist_ok=True)
        self.lock=threading.RLock();self.last_cache_trim=0.;self.last_revision_trim=0.
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT, updated REAL)')
            db.execute('CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY, kind TEXT, ticker TEXT, timestamp TEXT, payload TEXT)')
            db.execute(f"CREATE INDEX IF NOT EXISTS snapshots_news_signature ON snapshots(ticker,{NEWS_SIGNATURE_SQL},timestamp DESC,id DESC) WHERE kind='news_impact'")
            db.execute('CREATE TABLE IF NOT EXISTS alerts (id TEXT PRIMARY KEY, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS llm_usage (id TEXT PRIMARY KEY, timestamp TEXT, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS archive_operations (id TEXT PRIMARY KEY, operation TEXT, filename TEXT, fingerprint TEXT, state TEXT, records INTEGER, created_at TEXT, finished_at TEXT, error TEXT, skipped INTEGER DEFAULT 0)')
        with self.lock, duckdb.connect(str(directory/'history.duckdb')) as db:
            db.execute('CREATE TABLE IF NOT EXISTS observations (id VARCHAR PRIMARY KEY, kind VARCHAR, ticker VARCHAR, timestamp VARCHAR, payload VARCHAR)')
    def connect(self): return sqlite3.connect(self.directory/'cache.sqlite3', timeout=10)
    def get(self,key):
        with self.connect() as db:
            row=db.execute('SELECT value,updated FROM cache WHERE key=?',(key,)).fetchone()
            return (json.loads(row[0]),row[1]) if row else None
    def mget(self,keys):
        """Batch read many cache keys in one connection (avoids per-row SQLite opens)."""
        keys=[k for k in dict.fromkeys(keys) if k]
        if not keys:return {}
        out={}
        with self.connect() as db:
            for chunk in (keys[i:i+500] for i in range(0,len(keys),500)):
                q=','.join('?'*len(chunk))
                for key,value,updated in db.execute(f'SELECT key,value,updated FROM cache WHERE key IN ({q})',chunk):
                    try:out[key]=(json.loads(value),updated)
                    except ValueError:continue
        return out
    def put(self,key,value,updated):
        with self.connect() as db: db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(key,json.dumps(value),updated))
        if time.monotonic()-self.last_cache_trim>3600:
            self.last_cache_trim=time.monotonic()
            with self.connect() as db:db.execute("DELETE FROM cache WHERE updated<? AND (key LIKE 'quote-%' OR key LIKE 'history-%' OR key LIKE 'options-%' OR key LIKE 'dashboard-%' OR key LIKE 'global-history:%' OR key LIKE 'flow-%')",(time.time()-30*86400,))
    def save(self,id,kind,ticker,payload):
        stamp=now();raw=json.dumps(payload,allow_nan=False)
        # Archive/restore and normal saves share one ordering within this Store.
        with self.lock:
            with self.connect() as db:db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?)',(id,kind,ticker,stamp,raw))
            with duckdb.connect(str(self.directory/'history.duckdb')) as db:
                db.execute('INSERT OR REPLACE INTO observations VALUES (?,?,?,?,?)',[id,kind,ticker,stamp,raw])
            if kind in ('sentiment','options_tv_events','alert'):
                try:self.archive_excess(kind,ticker)
                except Exception as exc:logging.getLogger(__name__).warning('Observation retention pending: %s; new observation preserved',type(exc).__name__)
    def history(self,kind,ticker,limit=100):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM snapshots WHERE kind=? AND ticker=? ORDER BY timestamp DESC LIMIT ?',(kind,ticker,limit)).fetchall()
            return [json.loads(r[0]) for r in rows]
    def snapshot(self,id):
        with self.connect() as db:
            row=db.execute('SELECT payload FROM snapshots WHERE id=?',(id,)).fetchone()
            return json.loads(row[0]) if row else None
    def news_impact_candidates(self,ticker,signature):
        # Match the exact request across all saved history. The UI's recent-12
        # window must never decide whether identical analysis is billed again.
        with self.connect() as db:
            rows=db.execute(f"SELECT payload FROM snapshots WHERE kind='news_impact' AND ticker=? AND {NEWS_SIGNATURE_SQL}=? ORDER BY timestamp DESC,id DESC",
                            (ticker,signature)).fetchall()
        return [json.loads(row[0]) for row in rows]
    def export(self):
        with self.lock:
            with self.connect() as state:
                if state.execute("SELECT 1 FROM archive_operations WHERE state IS NULL OR state!='completed' LIMIT 1").fetchone():
                    raise ValueError('Observation archive reconciliation pending; mirror export paused')
            with duckdb.connect(str(self.directory/'history.duckdb')) as db:
                # Path constructed locally, never from network input.
                path=str(self.directory/'observations.parquet').replace("'","''")
                db.execute(f"COPY observations TO '{path}' (FORMAT PARQUET)")
    def latest_by_ticker(self,kind):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM (SELECT payload, ROW_NUMBER() OVER(PARTITION BY ticker ORDER BY timestamp DESC) n FROM snapshots WHERE kind=?) WHERE n=1',(kind,)).fetchall()
            return [json.loads(r[0]) for r in rows]
    def recent(self, kind, limit=50):
        with self.connect() as db:
            rows = db.execute(
                'SELECT payload FROM snapshots WHERE kind=? ORDER BY timestamp DESC LIMIT ?',
                (kind, min(200, max(1, limit))),
            ).fetchall()
            return [json.loads(row[0]) for row in rows]

    def archive_excess(self,kind,ticker,keep=1000,days=90):
        from .observation_archives import KINDS,write_archive
        if kind not in KINDS:return 0
        if type(keep) is not int or keep<0 or type(days) is not int or days<0:raise ValueError('Invalid observation retention')
        cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
        candidates='SELECT id,kind,ticker,timestamp,payload FROM (SELECT *, ROW_NUMBER() OVER(ORDER BY timestamp DESC,id DESC) n FROM snapshots WHERE kind=? AND ticker=?) WHERE n>? OR timestamp<?'
        params=(kind,ticker,keep,cutoff)
        with self.lock:
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE');cursor=db.execute(candidates,params);first=next(cursor,None)
                if first is None:return 0
                path,info=write_archive(self.directory,kind,ticker,chain([first],cursor))
                op=str(uuid.uuid4())
                db.execute('INSERT INTO archive_operations VALUES (?,?,?,?,?,?,?,?,?,?)',(op,'compact',path.name,info['fingerprint'],'pending',info['records'],now(),None,None,0))
                db.execute('DELETE FROM snapshots WHERE id IN (SELECT id FROM ('+candidates+'))',params)
                if db.execute('SELECT changes()').fetchone()[0]!=info['records']:raise RuntimeError('Observation selection changed')
            self._sync_archive_operation(op)
            return info['records']

    def inspect_archive(self,path):
        from .observation_archives import inspect_archive
        return inspect_archive(self.directory,path)

    def archive_operations(self,pending_only=False):
        with self.connect() as db:
            db.row_factory=sqlite3.Row
            return [dict(row) for row in db.execute('SELECT * FROM archive_operations'+(" WHERE state IS NULL OR state!='completed'" if pending_only else '')+' ORDER BY created_at,id')]

    def _sync_archive_operation(self,op):
        from .observation_archives import staged_archive
        with self.lock:
            with self.connect() as db:
                db.row_factory=sqlite3.Row;record=db.execute('SELECT * FROM archive_operations WHERE id=?',(op,)).fetchone()
                if record is None:raise ValueError('Unknown archive operation')
                record=dict(record)
                if record['state']=='completed':return record
            try:
                with staged_archive(self.directory,self.directory/'archives'/record['filename']) as (info,stage):
                    if info['fingerprint']!=record['fingerprint']:raise ValueError('Archive changed after operation was accepted')
                    skipped=0
                    with self.connect() as db,duckdb.connect(str(self.directory/'history.duckdb')) as history:
                        history.execute('BEGIN TRANSACTION')
                        try:
                            for archived in stage.execute('SELECT * FROM records ORDER BY id'):
                                current=db.execute('SELECT id,kind,ticker,timestamp,payload FROM snapshots WHERE id=?',(archived[0],)).fetchone()
                                saved=history.execute('SELECT id,kind,ticker,timestamp,payload FROM observations WHERE id=?',[archived[0]]).fetchone()
                                if record['operation']=='compact':
                                    if current is not None:skipped+=1;continue
                                    if saved is not None and tuple(saved)!=tuple(archived):raise ValueError('Mirror differs from compacted observation')
                                    history.execute('DELETE FROM observations WHERE id=?',[archived[0]])
                                elif record['operation']=='restore':
                                    if current is None or tuple(current)!=tuple(archived):skipped+=1;continue
                                    if saved is not None and tuple(saved)!=tuple(archived):raise ValueError('Mirror differs from restored observation')
                                    if saved is None:history.execute('INSERT INTO observations VALUES (?,?,?,?,?)',list(archived))
                                else:raise ValueError('Invalid archive operation')
                            history.execute('COMMIT')
                        except BaseException:
                            try:history.execute('ROLLBACK')
                            except Exception:pass
                            raise
                    with self.connect() as db:db.execute("UPDATE archive_operations SET state='completed',finished_at=?,error=NULL,skipped=? WHERE id=?",(now(),skipped,op))
            except Exception as exc:
                try:
                    with self.connect() as db:db.execute('UPDATE archive_operations SET error=? WHERE id=?',(type(exc).__name__,op))
                except Exception:logging.getLogger(__name__).warning('Archive operation error could not be recorded')
                raise
            with self.connect() as db:
                db.row_factory=sqlite3.Row
                return dict(db.execute('SELECT * FROM archive_operations WHERE id=?',(op,)).fetchone())

    def reconcile_archive_operation(self,op):
        return self._sync_archive_operation(op)

    def restore_archive(self,path):
        from .observation_archives import staged_archive
        with staged_archive(self.directory,path) as (info,stage),self.lock:
            # Validate every row and conflict before inserting into either store.
            with self.connect() as db,duckdb.connect(str(self.directory/'history.duckdb')) as history:
                db.execute('BEGIN IMMEDIATE');count=0
                for row in stage.execute('SELECT * FROM records ORDER BY id'):
                    current=db.execute('SELECT id,kind,ticker,timestamp,payload FROM snapshots WHERE id=?',(row[0],)).fetchone()
                    saved=history.execute('SELECT id,kind,ticker,timestamp,payload FROM observations WHERE id=?',[row[0]]).fetchone()
                    if (current is not None and tuple(current)!=tuple(row)) or (saved is not None and tuple(saved)!=tuple(row)):
                        raise ValueError('Existing observation differs; restore cannot overwrite it')
                    if current is None or saved is None:count+=1
                pending=db.execute("SELECT id FROM archive_operations WHERE operation='restore' AND filename=? AND fingerprint=? AND state='pending' LIMIT 1",(info['archive'],info['fingerprint'])).fetchone()
                if not count and not pending:return 0
                for row in stage.execute('SELECT * FROM records ORDER BY id'):
                    db.execute('INSERT OR IGNORE INTO snapshots VALUES (?,?,?,?,?)',row)
                op=pending[0] if pending else str(uuid.uuid4())
                if not pending:db.execute('INSERT INTO archive_operations VALUES (?,?,?,?,?,?,?,?,?,?)',(op,'restore',info['archive'],info['fingerprint'],'pending',info['records'],now(),None,None,0))
            self._sync_archive_operation(op)
            return count

    def record_llm_usage(self,record):
        # Metadata only: no prompts, response content, URLs, credentials or dollar estimates.
        with self.connect() as db:
            db.execute('INSERT INTO llm_usage VALUES (?,?,?)',(record['id'],record['timestamp'],json.dumps(record,allow_nan=False)))

    def llm_usage(self,limit=100):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM llm_usage ORDER BY timestamp DESC LIMIT ?',(min(1000,max(1,limit)),)).fetchall()
            return [json.loads(row[0]) for row in rows]

    def init_news_intelligence(self):
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS news_intelligence_items (id TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT, published TEXT, payload TEXT)')
            db.execute('CREATE INDEX IF NOT EXISTS news_intelligence_published ON news_intelligence_items(published)')
            # Match the actual recent-evidence read, including undated rows. A
            # published-only index cannot serve this COALESCE ordering.
            db.execute('CREATE INDEX IF NOT EXISTS news_intelligence_event_time ON news_intelligence_items(COALESCE(published,first_seen) DESC)')
            db.execute('CREATE TABLE IF NOT EXISTS news_revisions (item_id TEXT, recorded_at TEXT, payload TEXT)')
            db.execute('CREATE INDEX IF NOT EXISTS news_revisions_item_time ON news_revisions(item_id, recorded_at)')
            init_news_generation(db)

    def ingest_news(self,rows):
        inserted=[]
        with self.connect() as db:
            for item in rows:
                previous=db.execute('SELECT first_seen,payload FROM news_intelligence_items WHERE id=?',(item['id'],)).fetchone()
                if previous and json.loads(previous[1]).get('content_hash')!=item.get('content_hash'):
                    db.execute('INSERT INTO news_revisions VALUES (?,?,?)',(item['id'],item['retrieved_at'],previous[1]))
                item=dict(item,first_seen_at=previous[0] if previous else item['retrieved_at'],last_seen_at=item['retrieved_at'])
                if previous:
                    old=json.loads(previous[1]);item['backfill']=old.get('backfill',False)
                    item['changed_at']=item['retrieved_at'] if old.get('content_hash')!=item.get('content_hash') else old.get('changed_at')
                else:inserted.append(item)
                db.execute('INSERT OR REPLACE INTO news_intelligence_items VALUES (?,?,?,?,?)',(item['id'],item['first_seen_at'],item['last_seen_at'],item.get('published_at'),json.dumps(item,ensure_ascii=False,allow_nan=False)))
        if time.monotonic()-self.last_revision_trim>3600:
            try:self.archive_news_revisions()
            except Exception as exc:logging.getLogger(__name__).warning('News revision archive failed: %s; source rows preserved',type(exc).__name__)
            self.last_revision_trim=time.monotonic()
        return inserted

    def save_news_material(self,item,document,updated):
        """Atomically write one manual material: pinned full body + event + version.

        BEGIN IMMEDIATE runs before any read, so two independent Store instances
        serialize on the database write lock rather than an in-process lock.
        The previous full document is embedded in the old event's revision, and
        every failure rolls the whole group back, including SQL trigger errors.
        """
        validate_material_save(item,document)
        key='news-document:'+item['id']
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT first_seen,payload FROM news_intelligence_items WHERE id=?',(item['id'],)).fetchone()
            old_event=None
            changed=False
            if previous:
                old_event=json.loads(previous[1])
                if not isinstance(old_event,dict):raise ValueError('已存材料事件格式无效')
                changed=any(old_event.get(name)!=item.get(name) for name in MATERIAL_VERSION_FIELDS)
            if changed:
                revision=dict(old_event)
                if old_event.get('user_material'):
                    cached=db.execute('SELECT value FROM cache WHERE key=?',(key,)).fetchone()
                    pinned=material_document_from_cache(cached[0] if cached else None,old_event)
                    # Never fabricate a lost body; the marker keeps the gap explicit.
                    if pinned is None:revision['material_document_missing']=True
                    else:revision['material_document']=pinned
                db.execute('INSERT INTO news_revisions VALUES (?,?,?)',
                           (item['id'],item['retrieved_at'],json.dumps(revision,ensure_ascii=False,allow_nan=False)))
            record=dict(item)
            record['first_seen_at']=previous[0] if previous else item['retrieved_at']
            record['last_seen_at']=item['retrieved_at']
            if previous:
                record['backfill']=old_event.get('backfill',False)
                record['changed_at']=item['retrieved_at'] if changed else old_event.get('changed_at')
            db.execute('INSERT OR REPLACE INTO news_intelligence_items VALUES (?,?,?,?,?)',
                       (record['id'],record['first_seen_at'],record['last_seen_at'],record.get('published_at'),
                        json.dumps(record,ensure_ascii=False,allow_nan=False)))
            db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',
                       (key,json.dumps(document,ensure_ascii=False,allow_nan=False),updated))
            db.execute('COMMIT')
        # Archive maintenance is bounded and post-commit: a committed pair is
        # never reported as failed because file work did not finish.
        if time.monotonic()-self.last_revision_trim>3600:
            try:self.archive_news_revisions()
            except Exception as exc:logging.getLogger(__name__).warning('News revision archive failed: %s; source rows preserved',type(exc).__name__)
            self.last_revision_trim=time.monotonic()
        return True

    def publish_news_document(self,event,document,expected_cache,updated):
        """CAS publish of one fetched public HTML body.

        The caller passes the cache snapshot it read before fetching. Inside
        BEGIN IMMEDIATE that snapshot must still be current, the event row must
        still bind the same context, and the cache must not be a pinned excerpt
        or an undocumented legacy body. Any mismatch returns False without a
        write; no revision, observation, archive or cost side effect is added.
        """
        validate_fetched_document(event,document)
        key='news-document:'+event['id']
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                row=db.execute('SELECT value,updated FROM cache WHERE key=?',(key,)).fetchone()
                current=(json.loads(row[0]),row[1]) if row else None
                if not _document_snapshot_equal(current,expected_cache):
                    db.execute('ROLLBACK');return False
                if _document_cache_conflict(current):
                    db.execute('ROLLBACK');return False
                stored=db.execute('SELECT payload FROM news_intelligence_items WHERE id=?',(event['id'],)).fetchone()
                if stored is not None:
                    news=json.loads(stored[0])
                    if not isinstance(news,dict):raise ValueError('已存新闻事件格式无效')
                    if news.get('user_material'):
                        db.execute('ROLLBACK');return False
                    for name in ('event_id','url','title','content_hash','source_id','source_primary','scope'):
                        if news.get(name)!=event.get(name):
                            db.execute('ROLLBACK');return False
                db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',
                           (key,json.dumps(document,ensure_ascii=False,allow_nan=False),updated))
            except Exception:
                db.execute('ROLLBACK');raise
            db.execute('COMMIT')
        return True

    def news_intelligence_rows(self,limit=2000):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM news_intelligence_items ORDER BY COALESCE(published,first_seen) DESC LIMIT ?',(min(5000,max(1,limit)),)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def news_generation(self):
        return read_news_generation(self.connect)

    def news_intelligence_matching_rows(self, matcher):
        """Match the complete stored corpus before loading candidate bodies."""
        return read_news_candidates(self.connect, matcher)

    def news_revisions(self,id):
        with self.connect() as db:
            rows=db.execute("SELECT recorded_at,payload FROM news_revisions WHERE item_id=? ORDER BY recorded_at DESC LIMIT 20",(id,)).fetchall()
        return [{"recorded_at":r[0],"evidence":json.loads(r[1])} for r in rows]

    def revision_archive_candidates(self,keep=20,days=90,limit=5000):
        cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
        with self.connect() as db:
            return db.execute("SELECT rowid,item_id,recorded_at,payload FROM (SELECT rowid,item_id,recorded_at,payload, ROW_NUMBER() OVER(PARTITION BY item_id ORDER BY recorded_at DESC,rowid DESC) n FROM news_revisions) WHERE n>? OR recorded_at<? ORDER BY recorded_at LIMIT ?",(keep,cutoff,limit)).fetchall()

    def archive_news_revisions(self,keep=20,days=90,limit=5000):
        # The SQLite transaction locks writers until a verified recoverable file exists.
        cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
        with self.lock,self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("SELECT rowid,item_id,recorded_at,payload FROM (SELECT rowid,item_id,recorded_at,payload, ROW_NUMBER() OVER(PARTITION BY item_id ORDER BY recorded_at DESC,rowid DESC) n FROM news_revisions) WHERE n>? OR recorded_at<? ORDER BY recorded_at LIMIT ?",(keep,cutoff,limit)).fetchall()
            if not rows:return 0
            archive=self.directory/'archives';archive.mkdir(exist_ok=True)
            path=archive/('news-revisions-'+str(uuid.uuid4())+'.jsonl.gz')
            raw=''.join(json.dumps({'kind':'news_revision','item_id':r[1],'recorded_at':r[2],'payload':r[3]},ensure_ascii=False)+'\n' for r in rows).encode()
            compressed=gzip.compress(raw,compresslevel=6,mtime=0)
            fd,temp=tempfile.mkstemp(prefix='.revision-',dir=archive)
            try:
                with os.fdopen(fd,'wb') as output:output.write(compressed);output.flush();os.fsync(output.fileno())
                if gzip.decompress(Path(temp).read_bytes())!=raw:raise OSError('Revision archive verification failed')
                os.replace(temp,path)
                db.executemany('DELETE FROM news_revisions WHERE rowid=?',[(r[0],) for r in rows])
            finally:Path(temp).unlink(missing_ok=True)
            return len(rows)

    def restore_news_revisions(self,path):
        path=Path(path).resolve()
        if path.parent!=(self.directory/'archives').resolve() or not path.name.startswith('news-revisions-') or not path.name.endswith('.jsonl.gz'):
            raise ValueError('Only local revision archives may be restored')
        count=0
        with self.lock,self.connect() as db,gzip.open(path,'rt',encoding='utf-8') as source:
            for line in source:
                row=json.loads(line)
                if row.get('kind')!='news_revision' or not isinstance(row.get('payload'),str):raise ValueError('Invalid revision archive')
                json.loads(row['payload'])
                existing=db.execute('SELECT 1 FROM news_revisions WHERE item_id=? AND recorded_at=? AND payload=? LIMIT 1',(row['item_id'],row['recorded_at'],row['payload'])).fetchone()
                if not existing:db.execute('INSERT INTO news_revisions VALUES (?,?,?)',(row['item_id'],row['recorded_at'],row['payload']));count+=1
        return count
