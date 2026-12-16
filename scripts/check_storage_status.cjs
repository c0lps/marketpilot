// Offline interaction check for the collapsed storage-status panel.
// It transpiles the real TSX with local TypeScript and stubs React/useApi:
// no backend, no network, no model, no production data.
const assert=require('node:assert/strict'),fs=require('node:fs'),ts=require('../frontend/node_modules/typescript');

let hooks=[],cursor=0,snapshot={data:null,error:''},calls=[];
function useState(initial){const index=cursor++;if(!(index in hooks))hooks[index]=initial;return [hooks[index],value=>{hooks[index]=typeof value==='function'?value(hooks[index]):value}]}
function useEffect(){cursor++}
const React={useState,useEffect};
const jsxRuntime={jsx:(type,props)=>({type,props}),jsxs:(type,props)=>({type,props}),Fragment:'Fragment'};
const api={useApi:(path,period)=>{calls.push([path,period]);return snapshot},dateTime:value=>value?`TIME(${value})`:'—'};
const icons=new Proxy({},{get:()=>function Icon(){return null}});
const css={};
const modules={'react':React,'react/jsx-runtime':jsxRuntime,'../lib/api':api,'lucide-react':icons,'./storageStatus.css':css};
const filename='frontend/src/components/StorageStatus.tsx';
const code=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const mod={exports:{}};
new Function('require','module','exports',code)(id=>{if(!(id in modules))throw new Error('unexpected import: '+id);return modules[id]},mod,mod.exports);
const exported=mod.exports,StorageStatus=exported.default;

function texts(node,out=[]){
 if(node===null||node===undefined||typeof node==='boolean')return out;
 if(typeof node==='string'||typeof node==='number'){out.push(String(node));return out}
 if(Array.isArray(node)){node.forEach(child=>texts(child,out));return out}
 if(node.props)texts(node.props.children,out);
 return out;
}
function find(node,predicate,out=[]){
 if(!node||typeof node!=='object')return out;
 if(Array.isArray(node)){node.forEach(child=>find(child,predicate,out));return out}
 if(node.props&&predicate(node))out.push(node);
 if(node.props)find(node.props.children,predicate,out);
 return out;
}
function render(){cursor=0;calls=[];return StorageStatus()}
function text(tree){return texts(tree).join('|')}

const base={status:'ok',observed_at:'2026-10-19T06:00:00+00:00',cache_age_seconds:12,warnings:[],scope:'fixed files only',
 limits:{archive_entries:10000,scan_seconds:.25},
 volume:{total_bytes:1000,used_bytes:500,free_bytes:512*1024**3,free_ratio:.5},
 files:{sqlite:{status:'ok',bytes:4096},sqlite_wal:{status:'missing',bytes:0},duckdb:{status:'missing',bytes:0}},
 database:{status:'ok',tracking_available:true,pending_operations:0,unknown_state_operations:0,oldest_pending_at:null},
 archives:{status:'ok',complete:true,content_verified:false,groups:{observations:{count:2,bytes:2048},news_revisions:{count:0,bytes:0},manifests:{count:2,bytes:200},other:{count:0,bytes:0}},observations_without_manifest:0,orphan_manifests:0}};
const clone=value=>JSON.parse(JSON.stringify(value));

// 1. Collapsed by default: no request path, so no subscription/polling.
let tree=render();
assert.deepEqual(calls,[[null,60000]],'folded panel must not subscribe');
assert.ok(find(tree,node=>typeof node.props?.onToggle==='function').length===1,'one details toggle');
assert.ok(text(tree).includes('展开后才请求'),'folded copy explains on-demand read');

// 2. Expanding subscribes with the documented 60s period.
snapshot={data:base,error:''};
find(tree,node=>typeof node.props?.onToggle==='function')[0].props.onToggle({currentTarget:{open:true}});
tree=render();
assert.deepEqual(calls,[['/storage-status',60000]],'expanded panel subscribes once');
const okText=text(tree);
for(const expected of ['磁盘可用','固定 DB / 导出逻辑大小','归档文件数','待同步归档操作','其中状态未知','最早待同步','不代表损坏','不会自动清理'])assert.ok(okText.includes(expected),'missing '+expected);
assert.ok(!okText.includes('已统计下限'),'complete scan must not claim a lower bound');
assert.ok(!okText.includes('内容校验已完成'),'must never claim content verification');

// 3. Unknown stays unknown, real zero stays zero.
const unknown=exported.storageMetrics({volume:{free_bytes:null},files:{},database:{pending_operations:null,unknown_state_operations:null},archives:null});
assert.deepEqual(unknown.map(metric=>metric.value),Array(6).fill('—'),'unknown values render —');
const zero=exported.storageMetrics({volume:{free_bytes:0,free_ratio:0},files:Object.fromEntries(['sqlite','sqlite_wal','sqlite_shm','duckdb','duckdb_wal','parquet'].map(key=>[key,{status:'missing',bytes:0}])),database:{pending_operations:0,unknown_state_operations:0},archives:{groups:{observations:{count:0,bytes:0}}}});
assert.equal(zero.find(m=>m.label==='待同步归档操作').value,'0','pending 0 is a real zero');
assert.equal(zero.find(m=>m.label==='其中状态未知').value,'0','unknown-state 0 is a real zero');
assert.equal(zero.find(m=>m.label==='归档文件数').value,'0','archive count 0 is a real zero');
assert.equal(zero.find(m=>m.label==='固定 DB / 导出逻辑大小').value,'0 B','missing fixed files are zero bytes');
assert.equal(exported.formatBytes(0),'0 B');
assert.equal(exported.formatBytes(null),'—');

// 4. Partial scan, pending and unknown states.
const partial=clone(base);partial.status='partial';partial.archives.complete=false;partial.warnings=['archive_scan_limit','archive_pending','archive_operations_unknown_state'];
partial.database.pending_operations=3;partial.database.unknown_state_operations=1;partial.database.oldest_pending_at='2026-10-01T00:00:00+00:00';
snapshot={data:partial,error:''};tree=render();const partialText=text(tree);
for(const expected of ['已统计下限','未完成','待同步','NULL/未知','TIME(2026-10-01T00:00:00+00:00)','3','1'])assert.ok(partialText.includes(expected),'partial missing '+expected);
assert.ok(exported.storageWarningText(['disk_low'])[0].includes('磁盘可用空间低于'),'low disk warning copy');
assert.ok(exported.storageWarningText(['archive_operations_unknown_state'])[0].includes('不能视为已完成'),'unknown-state warning copy');

// 5. Low capacity is a diagnostic hint, not an automatic action.
const low=clone(base);low.warnings=['disk_low'];low.volume={total_bytes:100,used_bytes:98,free_bytes:2,free_ratio:.02};
snapshot={data:low,error:''};tree=render();
assert.ok(text(tree).includes('磁盘可用空间低于'),'low-capacity notice shown');

// 6. Failure keeps the last result but labels it as stale, never current health.
snapshot={data:base,error:'network unavailable'};tree=render();const errorText=text(tree);
assert.ok(errorText.includes('读取失败')&&errorText.includes('上次结果'),'failure labels stale data');
assert.ok(errorText.includes('network unavailable'));

// 7. Collapsing again removes the subscription path.
find(tree,node=>typeof node.props?.onToggle==='function')[0].props.onToggle({currentTarget:{open:false}});
tree=render();
assert.deepEqual(calls,[[null,60000]],'collapsed panel must not keep a subscription');
console.log('PASS: folded=no request, expand subscribes /storage-status 60s, collapse unsubscribes, unknown — vs zero 0, partial lower bound, pending/unknown-state and low-disk copy, failure keeps stale result');
