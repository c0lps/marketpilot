import gzip,importlib.util,json,time
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime,timezone,timedelta
import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.middleware.gzip import GZipMiddleware
from marketpilot.storage import Store
from marketpilot.static_assets import RetainedStaticFiles
from marketpilot.news_intelligence import NewsIntelligence


def builder():
 spec=importlib.util.spec_from_file_location('build_frontend',Path(__file__).parents[1]/'scripts/build_frontend.py')
 value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


def stage(directory,index):
 root=directory/f'stage-{index}';(root/'assets').mkdir(parents=True)
 (root/'index.html').write_text(f'<script src="/assets/index-{index}.js"></script>')
 (root/f'assets/index-{index}.js').write_text(f'import("./lazy-{index}.js");const marker="{index}";')
 (root/f'assets/lazy-{index}.js').write_text('export const value='+str(index)+';')
 (root/'assets/shared.js').write_text('shared'*1000)
 return root


def test_fourth_build_goes_cold_with_dependencies_and_old_client_still_loads(tmp_path):
 module=builder();dist=tmp_path/'dist'
 for i in range(4):module.publish(stage(tmp_path,i),dist)
 assert not (dist/'assets/index-0.js').exists()
 retained=tmp_path/'.retained-assets'
 assert gzip.decompress((retained/'assets/index-0.js.gz').read_bytes()).startswith(b'import')
 assert (retained/'assets/lazy-0.js.gz').exists()
 assert all((dist/f'assets/index-{i}.js').exists() for i in [1,2,3])
 server=Starlette(routes=[Mount('/',app=GZipMiddleware(RetainedStaticFiles(dist,retained,html=True),minimum_size=1024))])
 with TestClient(server) as client:
  warm=client.get('/assets/shared.js',headers={'Accept-Encoding':'gzip'})
  assert warm.headers['Content-Encoding']=='gzip' and warm.text=='shared'*1000
  old=client.get('/assets/index-0.js',headers={'Accept-Encoding':'gzip'})
  assert old.status_code==200 and old.headers['Content-Encoding']=='gzip' and 'lazy-0.js' in old.text
  lazy=client.get('/assets/lazy-0.js',headers={'Accept-Encoding':'identity'})
  assert lazy.status_code==200 and lazy.text=='export const value=0;'
  assert client.get('/.retained-assets/builds.json').status_code==404
  assert client.get('/assets/missing.js').status_code==404


def test_graph_includes_lazy_css_shared_references_and_rejects_remote(tmp_path):
 (tmp_path/'assets').mkdir();(tmp_path/'assets/root.js').write_text('import("./lazy.js"); const deps=["assets/chart.css","https://example.org/x.js"];')
 (tmp_path/'assets/lazy.js').write_text('import("./shared.js")');(tmp_path/'assets/shared.js').write_text('ok');(tmp_path/'assets/chart.css').write_text('ok')
 assert set(builder().asset_graph(tmp_path,'assets/root.js'))=={'assets/root.js','assets/lazy.js','assets/shared.js','assets/chart.css'}


def test_compatibility_window_expires_only_outside_hot_builds(tmp_path):
 module=builder();dist=tmp_path/'dist'
 for i in range(4):module.publish(stage(tmp_path,i),dist)
 manifest=tmp_path/'.retained-assets/builds.json';state=json.loads(manifest.read_text())
 state['builds'][-1]['created_at']=time.time()-4*86400;manifest.write_text(json.dumps(state))
 current={'index.html','assets/index-3.js','assets/lazy-3.js','assets/shared.js'}
 module.maintain(dist,current)
 assert not (tmp_path/'.retained-assets/assets/index-0.js.gz').exists()
 assert (dist/'assets/index-3.js').exists()


def test_archive_versions_are_recoverable_idempotent_and_indexed(tmp_path):
 store=Store(tmp_path);store.init_news_intelligence()
 with store.connect() as db:
  for i in range(25):db.execute('INSERT INTO news_revisions VALUES (?,?,?)',('item',f'2026-10-06T12:00:{i:02d}+00:00',json.dumps({'title':str(i)})))
 assert len(store.revision_archive_candidates(keep=20,days=9999))==5
 assert store.archive_news_revisions(keep=20,days=9999)==5
 files=list((tmp_path/'archives').glob('news-revisions-*.jsonl.gz'));assert len(files)==1
 assert len(store.news_revisions('item'))==20
 assert store.restore_news_revisions(files[0])==5
 assert store.restore_news_revisions(files[0])==0
 with store.connect() as db:
  assert db.execute('SELECT COUNT(*) FROM news_revisions').fetchone()[0]==25
  assert 'news_revisions_item_time' in [r[1] for r in db.execute("PRAGMA index_list('news_revisions')")]


def test_archive_write_failure_does_not_delete_versions(tmp_path,monkeypatch):
 import marketpilot.storage as module
 store=Store(tmp_path);store.init_news_intelligence()
 with store.connect() as db:db.execute('INSERT INTO news_revisions VALUES (?,?,?)',('item','2020-01-01T00:00:00+00:00','{}'))
 def fail(*args,**kwargs):raise OSError('fixture disk failure')
 monkeypatch.setattr(module.os,'replace',fail)
 with pytest.raises(OSError):store.archive_news_revisions()
 with store.connect() as db:assert db.execute('SELECT COUNT(*) FROM news_revisions').fetchone()[0]==1


@pytest.mark.asyncio
async def test_older_watch_revision_cannot_replace_newer_scope(tmp_path):
 service=SimpleNamespace(store=Store(tmp_path));ni=NewsIntelligence(service)
 await ni.watch(['NVDA'],'NVDA','client',2)
 old=await ni.watch(['AAPL'],'AAPL','client',1)
 assert old['superseded'] and ni.config['watchlist']==['NVDA'] and ni.config['focus']=='NVDA'
 assert service.store.get('news-intelligence-config')[0]['watchlist']==['NVDA']
