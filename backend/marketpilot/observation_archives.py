"""Verified local observation batches, with bounded-memory validation/staging."""
import gzip,hashlib,json,os,re,sqlite3,tempfile,uuid
from contextlib import contextmanager,closing
from datetime import datetime,timezone
from pathlib import Path
from .models import now

KINDS=('sentiment','options_tv_events','alert')
FIELDS=('id','kind','ticker','timestamp','payload')
FORMAT='marketpilot-observations-v1'
MAX_LINE=64*1024*1024


def _strict_json(text):
    def invalid(_):raise ValueError('Non-finite archive JSON')
    return json.loads(text,parse_constant=invalid)


def values(row):
    if not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not row[k] for k in FIELDS):
        raise ValueError('Invalid observation record')
    if row['kind'] not in KINDS:raise ValueError('Unsupported observation archive kind')
    stamp=datetime.fromisoformat(row['timestamp'].replace('Z','+00:00'))
    if stamp.tzinfo is None:raise ValueError('Observation time must include timezone')
    _strict_json(row['payload'])
    return tuple(row[k] for k in FIELDS)


def managed_path(directory,path):
    raw=Path(path)
    if raw.is_symlink():raise ValueError('Archive symlinks are not accepted')
    path=raw.resolve();root=(Path(directory)/'archives').resolve()
    if path.parent!=root or not re.fullmatch(r'(?:sentiment|options_tv_events|alert)-[\w-]+\.jsonl\.gz',path.name):
        raise ValueError('Only managed local observation archives are accepted')
    return path


def manifest_path(path):return path.with_name(path.name+'.manifest.json')


def _file_hash(source):
    digest=hashlib.sha256()
    while block:=source.read(65536):digest.update(block)
    return digest.hexdigest()


def _atomic_json(path,value):
    fd,temp=tempfile.mkstemp(prefix='.manifest-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as output:
            output.write(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode());output.flush();os.fsync(output.fileno())
        os.replace(temp,path)
    finally:Path(temp).unlink(missing_ok=True)


@contextmanager
def staged_archive(directory,path):
    path=managed_path(directory,path);sidecar=manifest_path(path);manifest=None;manifest_hash='legacy'
    if sidecar.is_symlink():raise ValueError('Manifest symlinks are not accepted')
    if sidecar.exists():
        with sidecar.open('rb') as source:raw=source.read(65537)
        if len(raw)>65536:raise ValueError('Archive manifest is too large')
        manifest=_strict_json(raw);manifest_hash=hashlib.sha256(raw).hexdigest()
        if not isinstance(manifest,dict) or manifest.get('format')!=FORMAT or manifest.get('archive')!=path.name:
            raise ValueError('Invalid observation manifest')
        if any(type(manifest.get(k)) is not int or manifest[k]<=0 for k in ('records','compressed_bytes','content_bytes')):
            raise ValueError('Invalid observation manifest counts')
    with tempfile.TemporaryDirectory(prefix='marketpilot-archive-') as temp,closing(sqlite3.connect(Path(temp)/'stage.sqlite3')) as stage:
        stage.execute('CREATE TABLE records (id TEXT PRIMARY KEY,kind TEXT,ticker TEXT,timestamp TEXT,payload TEXT)')
        count=0;length=0;content=hashlib.sha256();kind=None;symbol=None;times=[]
        with path.open('rb') as source:
            compressed=_file_hash(source);compressed_size=source.tell();source.seek(0)
            with gzip.GzipFile(fileobj=source,mode='rb') as decoded:
                while line:=decoded.readline(MAX_LINE+1):
                    if len(line)>MAX_LINE:raise ValueError('Archive record exceeds size limit')
                    row=values(_strict_json(line));row_time=datetime.fromisoformat(row[3].replace('Z','+00:00')).astimezone(timezone.utc)
                    if kind is None:kind,symbol=row[1:3];times=[row_time,row_time]
                    if (row[1],row[2])!=(kind,symbol):raise ValueError('Mixed observation archive scope')
                    if not path.name.startswith(kind+'-'):raise ValueError('Archive filename scope mismatch')
                    try:stage.execute('INSERT INTO records VALUES (?,?,?,?,?)',row)
                    except sqlite3.IntegrityError:raise ValueError('Duplicate observation ID') from None
                    count+=1;length+=len(line);content.update(line);times=[min(times[0],row_time),max(times[1],row_time)]
        if not count:raise ValueError('Empty observation archive')
        info={'archive':path.name,'records':count,'kind':kind,'ticker':symbol,'compressed_sha256':compressed,
              'content_sha256':content.hexdigest(),'compressed_bytes':compressed_size,'content_bytes':length,
              'time_min':times[0].isoformat(),'time_max':times[1].isoformat()}
        if manifest is not None:
            if any(manifest.get(k)!=v for k,v in info.items()):raise ValueError('Archive manifest fingerprint mismatch')
            info['integrity']='verified'
        else:info['integrity']='legacy_crc_only'
        info['fingerprint']=hashlib.sha256((compressed+'|'+manifest_hash).encode()).hexdigest()
        stage.commit();yield info,stage


def inspect_archive(directory,path):
    with staged_archive(directory,path) as (info,_):return info


def write_archive(directory,kind,symbol,rows):
    root=Path(directory)/'archives';root.mkdir(mode=0o700,exist_ok=True)
    path=root/(kind+'-'+str(uuid.uuid4())+'.jsonl.gz');fd,temp=tempfile.mkstemp(prefix='.observation-',dir=root)
    count=0;length=0;content=hashlib.sha256();times=[]
    try:
        with os.fdopen(fd,'wb') as output:
            with gzip.GzipFile(fileobj=output,mode='wb',mtime=0,compresslevel=6) as compressed:
                for row in rows:
                    row=values(dict(zip(FIELDS,row)))
                    if row[1:3]!=(kind,symbol):raise ValueError('Archive scope changed')
                    encoded=(json.dumps(dict(zip(FIELDS,row)),ensure_ascii=False,separators=(',',':'))+'\n').encode()
                    if len(encoded)>MAX_LINE:raise ValueError('Archive record exceeds size limit')
                    compressed.write(encoded);content.update(encoded);length+=len(encoded);count+=1
                    stamp=datetime.fromisoformat(row[3].replace('Z','+00:00')).astimezone(timezone.utc)
                    times=[min(times[0],stamp),max(times[1],stamp)] if times else [stamp,stamp]
            output.flush();os.fsync(output.fileno())
        if not count:raise ValueError('Empty observation archive')
        with open(temp,'rb') as source:compressed_hash=_file_hash(source)
        manifest={'format':FORMAT,'archive':path.name,'records':count,'kind':kind,'ticker':symbol,
                  'compressed_sha256':compressed_hash,'content_sha256':content.hexdigest(),
                  'compressed_bytes':Path(temp).stat().st_size,'content_bytes':length,
                  'time_min':times[0].isoformat(),'time_max':times[1].isoformat(),'created_at':now()}
        os.replace(temp,path);_atomic_json(manifest_path(path),manifest)
        info=inspect_archive(directory,path)
        return path,info
    finally:Path(temp).unlink(missing_ok=True)


def read_operations(directory,operation_id=None,limit=100):
    """CLI metadata lookup without initializing Store or opening DuckDB."""
    path=Path(directory)/'cache.sqlite3'
    if not path.exists():return {'tracking_available':False,'pending_count':0,'operations':[]}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archive_operations'").fetchone():
            return {'tracking_available':False,'pending_count':0,'operations':[]}
        pending=db.execute("SELECT count(*) FROM archive_operations WHERE state IS NULL OR state!='completed'").fetchone()[0]
        if operation_id is None:
            rows=db.execute("SELECT * FROM archive_operations WHERE state IS NULL OR state!='completed' ORDER BY created_at,id LIMIT ?",(min(1000,max(1,limit)),)).fetchall()
        else:rows=db.execute('SELECT * FROM archive_operations WHERE id=?',(operation_id,)).fetchall()
        return {'tracking_available':True,'pending_count':pending,'operations':[dict(row) for row in rows]}
