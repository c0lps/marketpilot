"""Publish index last; keep 3 hot builds and gzip-cold assets for 72 hours.

Retained files live outside dist and are served only by the guarded static
fallback. Missing legacy manifests are reconstructed conservatively. Protected
versions are never silently discarded to satisfy the disk warning budget.
"""
from pathlib import Path
import gzip,hashlib,json,os,re,shutil,subprocess,tempfile,time
from contextlib import contextmanager
import fcntl
ROOT=Path(__file__).resolve().parents[1]
HOT_BUILDS=3
RETENTION_SECONDS=72*3600
WARNING_BYTES=64*1024*1024


def atomic_bytes(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.publish-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as output:output.write(data);output.flush();os.fsync(output.fileno())
        os.replace(temp,path)
    finally:Path(temp).unlink(missing_ok=True)


def asset_graph(target,entry):
    """Only local files, including recursive lazy imports and vite mapDeps."""
    seen=set();pending=[entry]
    while pending:
        name=pending.pop()
        if name in seen:continue
        file=target/name
        if not file.is_file():continue
        seen.add(name)
        if file.suffix not in ('.js','.css'):continue
        text=file.read_text(errors='replace')
        for match in re.findall(r'[\"\']([^\"\']+\.(?:js|css|woff2?|svg)(?:\?[^\"\']*)?)[\"\']',text):
            match=match.split('?')[0]
            if '://' in match or '..' in Path(match).parts:continue
            candidates=[match.lstrip('/'),str(Path(name).parent/match)]
            pending.extend(candidate for candidate in candidates if (target/candidate).is_file())
    return sorted(seen)


def retained_paths(target):
    directory=target.parent/'.retained-assets'
    return directory,directory/'builds.json'


def maintain(target,current_files,now=None):
    now=time.time() if now is None else now
    retained,manifest=retained_paths(target)
    try:builds=json.loads(manifest.read_text())['builds']
    except FileNotFoundError:
        # Old HTML was not retained, so preserve all legacy CSS alongside roots.
        css=[str(p.relative_to(target)) for p in (target/'assets').glob('*.css')]
        builds=[{'id':hashlib.sha256(p.read_bytes()).hexdigest()[:20],
                 'created_at':p.stat().st_mtime,'files':sorted(set(asset_graph(target,str(p.relative_to(target)))+css))}
                for p in (target/'assets').glob('index-*.js') if str(p.relative_to(target)) not in current_files]
    except (ValueError,KeyError,TypeError):
        raise ValueError('Retention manifest invalid; refusing unsafe cleanup') from None
    root=(target/'index.html').read_bytes();id=hashlib.sha256(root).hexdigest()[:20]
    current={'id':id,'created_at':now,'files':sorted(current_files)}
    builds=[b for b in builds if b['id']!=id]+[current]
    builds.sort(key=lambda b:b['created_at'],reverse=True)
    preserved=[b for i,b in enumerate(builds) if i<HOT_BUILDS or now-b['created_at']<=RETENTION_SECONDS]
    hot=set().union(*(set(b['files']) for b in preserved[:HOT_BUILDS]))|set(current_files)
    valid=set().union(*(set(b['files']) for b in preserved))|set(current_files)
    # Untracked orphan assets also honor their original compatibility window.
    for p in (target/'assets').glob('*'):
        if p.is_file() and now-p.stat().st_mtime<=RETENTION_SECONDS:valid.add(str(p.relative_to(target)))
    for name in valid:
        path=Path(name)
        if path.is_absolute() or '..' in path.parts or not name.startswith('assets/'):continue
        warm=target/path;cold=retained/(name+'.gz')
        if name in hot:
            if not warm.exists() and cold.exists():atomic_bytes(warm,gzip.decompress(cold.read_bytes()))
        elif warm.is_file():
            # Write and verify before compacting the served copy.
            raw=warm.read_bytes();compressed=gzip.compress(raw,compresslevel=6,mtime=0)
            atomic_bytes(cold,compressed)
            if gzip.decompress(cold.read_bytes())!=raw:raise OSError('Retained asset verification failed')
            os.utime(cold,(warm.stat().st_mtime,warm.stat().st_mtime));warm.unlink()
    for warm in (target/'assets').glob('*'):
        name=str(warm.relative_to(target))
        if warm.is_file() and name not in valid and now-warm.stat().st_mtime>RETENTION_SECONDS:warm.unlink()
    if retained.exists():
        for cold in (retained/'assets').rglob('*.gz'):
            name=str(cold.relative_to(retained))[:-3]
            if name not in valid:cold.unlink()
    total=sum(p.stat().st_size for root in (target,retained) for p in root.rglob('*') if p.is_file())
    state={'schema':1,'builds':preserved,'hot_builds':HOT_BUILDS,'compatibility_seconds':RETENTION_SECONDS,
           'total_bytes':total,'warning_bytes':WARNING_BYTES,'over_budget':total>WARNING_BYTES}
    atomic_bytes(manifest,json.dumps(state,indent=2).encode())
    if state['over_budget']:print('Asset retention exceeds 64 MiB; protected versions kept, inspect retention manifest.')
    return state


def publish(stage,target):
    if not (stage/'index.html').is_file():raise ValueError('Build has no index.html; existing UI preserved')
    target.mkdir(parents=True,exist_ok=True)
    current_files={str(p.relative_to(stage)) for p in stage.rglob('*') if p.is_file()}
    files=[p for p in stage.rglob('*') if p.is_file() and p.name!='index.html']+[stage/'index.html']
    for source in files:atomic_bytes(target/source.relative_to(stage),source.read_bytes())
    return maintain(target,current_files)


@contextmanager
def build_lock(frontend):
    # Serialize the whole build, not just the index switch.
    with (frontend/'.build.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:yield
        finally:fcntl.flock(lock,fcntl.LOCK_UN)


def main():
    frontend=ROOT/'frontend'
    with build_lock(frontend),tempfile.TemporaryDirectory(prefix='.staged-build-',dir=frontend) as directory:
        stage=Path(directory)
        subprocess.run(['npm','exec','--','vite','build','--outDir',str(stage)],cwd=frontend,check=True)
        result=publish(stage,frontend/'dist')
        print('Retained build groups:',len(result['builds']),'bytes:',result['total_bytes'])


if __name__=='__main__':main()
