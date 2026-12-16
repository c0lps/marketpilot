// Real ResearchDesk + ReportCatalog + shared API, controlled clocks/fetch only.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compile=p=>ts.transpileModule(fs.readFileSync(p,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const apiCode=compile('frontend/src/lib/api.ts'),deskCode=compile('frontend/src/components/ResearchDesk.tsx'),catalogCode=compile('frontend/src/components/ReportCatalog.tsx');
async function tick(){for(let i=0;i<15;i++)await Promise.resolve()}
function environment(){
 let active=null,serial=0;const timers=new Map(),fetches=[],listeners=new Map(),storage=new Map();
 const document={hidden:false,addEventListener:(name,fn)=>listeners.set(name,fn)};
 const hooks={
  memo:x=>x,
  useState(initial){const h=active,i=h.cursor++;if(!(i in h.slots))h.slots[i]=typeof initial==='function'?initial():initial;return[h.slots[i],value=>{if(h.dead)h.lateUpdates++;const next=typeof value==='function'?value(h.slots[i]):value;if(!Object.is(next,h.slots[i])){h.slots[i]=next;h.dirty=true}}]},
  useRef(initial){const h=active,i=h.cursor++;if(!(i in h.slots))h.slots[i]={current:initial};return h.slots[i]},
  useEffect(fn,deps){const h=active,i=h.cursor++,old=h.effects[i];if(!old||!deps||deps.some((v,k)=>v!==old.deps[k]))h.scheduled.push({i,fn,deps})},
  useMemo(fn,deps){const h=active,i=h.cursor++,old=h.slots[i];if(!old||deps.some((v,k)=>v!==old.deps[k]))h.slots[i]={deps,value:fn()};return h.slots[i].value},
 };hooks.useCallback=(fn,deps)=>hooks.useMemo(()=>fn,deps);
 const context={document,AbortController,DOMException,queueMicrotask,Date,Intl,Map,Set,Math,Number,Promise,JSON,console,
  setTimeout(fn,ms){const id=++serial;timers.set(id,{fn,ms,interval:false});return id},clearTimeout:id=>timers.delete(id),
  setInterval(fn,ms){const id=++serial;timers.set(id,{fn,ms,interval:true});return id},clearInterval:id=>timers.delete(id),
  fetch(url,options){return new Promise((resolve,reject)=>{const row={path:url.slice(4),options,settled:false,ignoreAbort:false,resolve(value){if(row.settled)return;row.settled=true;resolve({ok:true,json:async()=>value})},reject(error){if(row.settled)return;row.settled=true;reject(error)}};fetches.push(row);options.signal.addEventListener('abort',()=>{if(!row.ignoreAbort&&!row.settled){row.settled=true;reject(new DOMException('aborted','AbortError'))}},{once:true})})},
  localStorage:{getItem:key=>storage.get(key)||'',setItem:(key,value)=>storage.set(key,String(value))},sessionStorage:{getItem:()=>'',removeItem(){}},
 };
 function load(code,imports){const out={};vm.runInNewContext(code,{...context,exports:out,require:name=>name in imports?imports[name]:{default:()=>null}});return out}
 const api=load(apiCode,{react:hooks});
 const imports={'react':hooks,'react/jsx-runtime':ui('react/jsx-runtime'),'../lib/api':api,'./../lib/FormFields':{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'},'./TaskTrust':{default:()=>null,taskEngine:t=>t.actual_engine||t.engine}};
 const Desk=load(deskCode,imports).default,Catalog=load(catalogCode,imports).default;
 function mount(Component,props){
  const h={slots:[],effects:[],scheduled:[],cursor:0,dirty:false,dead:false,lateUpdates:0,props,taskChanges:0,
   render(){let tree,round=0;do{h.dirty=false;h.cursor=0;h.scheduled=[];active=h;tree=Component(h.props);active=null;for(const e of h.scheduled){h.effects[e.i]?.cleanup?.();h.effects[e.i]={deps:e.deps,cleanup:e.fn()}}assert.ok(++round<12,'render settled')}while(h.dirty);return tree},
   unmount(){if(h.dead)return;h.dead=true;for(const e of h.effects)e?.cleanup?.()},
  };return h;
 }
 function desk(initialTaskId){const h=mount(Desk,{symbol:'AAPL',mode:'dexter',initialTaskId,onTaskChange:()=>h.taskChanges++,onOpenModule(){}});h.render();return h}
 function catalog(){const h=mount(Catalog,{symbol:'AAPL',onSelect(){}});h.render();return h}
 const count=path=>fetches.filter(r=>r.path===path).length;
 const pending=path=>fetches.filter(r=>r.path===path&&!r.settled);
 function resolve(path,value){for(const r of pending(path))r.resolve(value)}
 function fire(ms){for(const [id,t] of [...timers])if(t.ms===ms){if(!t.interval)timers.delete(id);t.fn()}}
 function visibility(hidden){document.hidden=hidden;listeners.get('visibilitychange')()}
 async function cleanup(...components){components.forEach(h=>h?.unmount());await tick();for(const row of fetches)if(!row.settled)row.resolve({});await tick();assert.ok(components.every(h=>!h||h.lateUpdates===0),'no updates after unmount')}
 return{desk,catalog,count,pending,resolve,fire,visibility,cleanup,fetches,timers,storage};
}
const TASK={id:'active-aapl',ticker:'AAPL',kind:'dexter',engine:'dexter',status:'running',stage:'fixture',created_at:'2026-10-20T00:00:00Z',elapsed_seconds:1,evidence:[]};
const cases=[
 ['parent and actual ReportCatalog share one task-list GET',async()=>{const e=environment(),d=e.desk(),c=e.catalog();try{assert.equal(e.count('/tasks'),1)}finally{await e.cleanup(d,c)}}],
 ['slow bootstrap cannot accumulate another read batch',async()=>{const e=environment(),d=e.desk(),c=e.catalog();try{const before=e.fetches.length;e.fire(10000);e.fire(10000);await tick();assert.equal(e.fetches.length,before)}finally{await e.cleanup(d,c)}}],
 ['hidden tab pauses reads and visible resume does not overlap',async()=>{const e=environment(),d=e.desk(),c=e.catalog();try{e.visibility(true);await tick();const before=e.fetches.length;e.fire(10000);await tick();assert.equal(e.fetches.length,before);e.visibility(false);await tick();assert.equal(e.pending('/tasks').length,1)}finally{await e.cleanup(d,c)}}],
 ['unmount cancels only the last subscriber reads',async()=>{const e=environment(),d=e.desk(),c=e.catalog();try{d.unmount();await tick();assert.ok(e.fetches.find(r=>r.path==='/workspace/status').options.signal.aborted);assert.ok(e.fetches.find(r=>r.path==='/runs').options.signal.aborted);assert.equal(e.pending('/tasks').length,1);c.unmount();await tick();assert.equal(e.pending('/tasks').length,0)}finally{await e.cleanup(d,c)}}],
 ['active task has one pending poll and one completion callback',async()=>{const e=environment(),d=e.desk(TASK.id),c=e.catalog();try{
  e.resolve('/instruments/AAPL',{asset_type:'company'});e.resolve('/workspace/status',{});e.resolve('/tasks',{items:[TASK]});e.resolve('/runs',{data:[]});e.resolve('/tasks/'+TASK.id,TASK);await tick();d.render();c.render();
  e.fire(2000);e.fire(2000);await tick();assert.equal(e.pending('/tasks/'+TASK.id).length,1);
  e.resolve('/tasks/'+TASK.id,{...TASK,status:'completed'});await tick();d.render();await tick();d.render();
  assert.equal(d.taskChanges,1);const before=e.count('/tasks/'+TASK.id);e.fire(2000);await tick();assert.equal(e.count('/tasks/'+TASK.id),before);
  assert.ok(!e.fetches.some(r=>r.options.method==='POST'),'polling/terminal handling does not create or cancel backend jobs');
 }finally{await e.cleanup(d,c)}}],
];
(async()=>{let failed=0;for(const [name,run] of cases){try{await run();console.log('PASS: '+name)}catch(error){failed++;console.error('FAIL: '+name+'\n'+error.stack)}}if(failed)process.exitCode=1})().catch(error=>{console.error(error);process.exitCode=1});
