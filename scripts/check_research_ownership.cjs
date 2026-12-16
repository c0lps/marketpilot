// Actual ResearchDesk callbacks, real api.ts, delayed mock HTTP only.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('scripts/check_research_polling.cjs','utf8');
let harnessSource=source.slice(0,source.indexOf('const cases=['));
if(process.argv[2])harnessSource=harnessSource.replace("compile('frontend/src/components/ResearchDesk.tsx')",`compile(${JSON.stringify(process.argv[2])})`);
const {environment,tick}=vm.runInNewContext(harnessSource+'({environment,tick})',{require,console,process,AbortController,DOMException,queueMicrotask});
function nodes(t){return Array.isArray(t)?t.flatMap(nodes):t&&typeof t==='object'?[t,...nodes(t.props?.children)]:[]}
function text(t){if(t==null||typeof t==='boolean')return '';if(typeof t==='string'||typeof t==='number')return String(t);return Array.isArray(t)?t.map(text).join(''):text(t.props?.children)}
function start(h){const b=nodes(h.render()).find(n=>n.type==='button'&&typeof n.props.onClick==='function'&&text(n).startsWith('启动'));assert.ok(b);return b}
function catalog(h){const n=nodes(h.render()).find(n=>typeof n.props?.onSelect==='function'&&Object.hasOwn(n.props,'current'));assert.ok(n);return n.props}
const current=h=>catalog(h).current;
function stop(h){const b=nodes(h.render()).find(n=>n.type==='button'&&n.props.className==='stop-research');assert.ok(b);return b}
function runButton(h,id){const b=nodes(h.render()).find(n=>n.type==='button'&&n.props.className==='run-library-row'&&text(n).includes(id));assert.ok(b);return b}
const task=(id='created',ticker='AAPL',status='completed',extra={})=>({id,ticker,kind:'dexter',engine:'dexter',status,stage:'fixture',created_at:'2026-10-20T00:00:00Z',elapsed_seconds:1,evidence:[],...extra});
const posts=(e,path='/tasks')=>e.fetches.filter(r=>r.path===path&&r.options.method==='POST');
const get=(e,path)=>e.pending(path).filter(r=>r.options.method!=='POST').at(-1);
async function ready(options={}){
 const e=environment(),h=e.desk(options.initialTaskId);
 e.resolve('/instruments/AAPL',{asset_type:'company'});e.resolve('/workspace/status',{integrations:{dexter:{available:true},vibe:{available:true}}});
 e.resolve('/tasks',{items:options.tasks||[]});e.resolve('/runs',{data:options.runs||[]});
 if(options.restore)e.resolve('/tasks/'+options.initialTaskId,options.restore);
 await tick();h.render();return{e,h};
}
const cases=[];const test=(name,run)=>cases.push([name,run]);
test('two clicks before paint admit only one create POST',async()=>{
 const {e,h}=await ready();try{const click=start(h).props.onClick,a=click(),b=click(),count=posts(e).length;
  posts(e).forEach((r,i)=>r.resolve(task('created-'+i)));await Promise.all([a,b]);h.render();assert.equal(count,1);assert.equal(h.taskChanges,1);
 }finally{await e.cleanup(h)}
});
test('old stock receipt cannot overwrite new stock or unlock its pending action',async()=>{
 const {e,h}=await ready();try{const a=start(h).props.onClick(),old=posts(e)[0];h.props={...h.props,symbol:'MSFT'};h.render();
  const b=start(h).props.onClick(),fresh=posts(e).at(-1);assert.notEqual(fresh,old);old.resolve(task('old-aapl'));await a;h.render();
  const protectedState={busy:start(h).props.disabled,current:current(h),pointer:e.storage.get('marketpilot-active-research')};
  fresh.resolve(task('new-msft','MSFT'));await b;h.render();assert.equal(protectedState.busy,true);assert.equal(protectedState.current,null);assert.equal(protectedState.pointer,undefined);
  assert.equal(current(h).id,'new-msft');assert.equal(e.storage.get('marketpilot-active-research'),'new-msft');assert.equal(h.taskChanges,1);
 }finally{await e.cleanup(h)}
});
test('old mode create receipt has no state or pointer side effects',async()=>{
 const {e,h}=await ready();try{const p=start(h).props.onClick(),r=posts(e)[0];h.props={...h.props,mode:'vibe'};h.render();r.resolve(task('old-mode'));await p;h.render();
  assert.equal(current(h),null);assert.equal(e.storage.get('marketpilot-active-research'),undefined);assert.equal(h.taskChanges,0);
 }finally{await e.cleanup(h)}
});
test('unmount ignores create receipt without aborting accepted work',async()=>{
 const {e,h}=await ready();try{const p=start(h).props.onClick(),r=posts(e)[0];h.unmount();await tick();assert.equal(r.options.signal.aborted,false);
  r.resolve(task('late-created'));await p;assert.equal(h.lateUpdates,0);assert.equal(h.taskChanges,0);assert.equal(e.storage.get('marketpilot-active-research'),undefined);
  assert.equal(e.fetches.filter(r=>r.path.endsWith('/cancel')).length,0);
 }finally{await e.cleanup(h)}
});
test('history selection wins over a pending create receipt and action eventually unlocks',async()=>{
 const {e,h}=await ready();try{const p=start(h).props.onClick(),r=posts(e)[0],read=catalog(h).onSelect('chosen-history');get(e,'/tasks/chosen-history').resolve(task('chosen-history'));await read;h.render();
  r.resolve(task('created-later'));await p;h.render();assert.equal(current(h).id,'chosen-history');assert.equal(e.storage.get('marketpilot-active-research'),'chosen-history');assert.equal(h.taskChanges,0);assert.equal(start(h).props.disabled,false);
 }finally{await e.cleanup(h)}
});
test('A-B-A task reads reject the obsolete A even if transport ignores abort',async()=>{
 const {e,h}=await ready();try{const a=catalog(h).onSelect('archive-a'),ra=get(e,'/tasks/archive-a');ra.ignoreAbort=true;
  const b=catalog(h).onSelect('archive-b'),rb=get(e,'/tasks/archive-b');rb.ignoreAbort=true;
  const c=catalog(h).onSelect('archive-a'),rc=get(e,'/tasks/archive-a');rc.resolve(task('archive-a','AAPL','completed',{stage:'latest'}));await c;h.render();
  ra.resolve(task('archive-a','AAPL','completed',{stage:'obsolete'}));rb.resolve(task('archive-b'));await Promise.all([a,b]);h.render();
  assert.equal(ra.options.signal.aborted,true);assert.equal(current(h).stage,'latest');
 }finally{await e.cleanup(h)}
});
test('superseded task errors cannot pollute the selected report',async()=>{
 const {e,h}=await ready();try{const a=catalog(h).onSelect('old'),ra=get(e,'/tasks/old');ra.ignoreAbort=true;
  const b=catalog(h).onSelect('new');get(e,'/tasks/new').resolve(task('new'));await b;h.render();ra.reject(new Error('obsolete-read-failure'));await a;h.render();
  assert.equal(current(h).id,'new');assert.ok(!text(h.render()).includes('obsolete-read-failure'));
 }finally{await e.cleanup(h)}
});
test('obsolete same-ID finally cannot hide a newer loading state',async()=>{
 const {e,h}=await ready();try{const a=catalog(h).onSelect('archive-a'),ra=get(e,'/tasks/archive-a');ra.ignoreAbort=true;
  const b=catalog(h).onSelect('archive-b'),rb=get(e,'/tasks/archive-b');rb.ignoreAbort=true;
  const c=catalog(h).onSelect('archive-a'),rc=get(e,'/tasks/archive-a');ra.resolve(task('archive-a'));await a;h.render();const stayedLoading=text(h.render()).includes('读取结果…');
  rb.resolve(task('archive-b'));rc.resolve(task('archive-a'));await Promise.all([b,c]);h.render();assert.equal(stayedLoading,true);
 }finally{await e.cleanup(h)}
});
test('superseded run errors cannot pollute the selected run',async()=>{
 const {e,h}=await ready({runs:[{run_id:'run-one'},{run_id:'run-two'}]});try{const a=runButton(h,'run-one').props.onClick(),ra=get(e,'/runs/run-one');ra.ignoreAbort=true;
  const b=runButton(h,'run-two').props.onClick();get(e,'/runs/run-two').resolve({data:{run_id:'run-two'}});await b;h.render();ra.reject(new Error('obsolete-run-failure'));await a;h.render();
  assert.equal(ra.options.signal.aborted,true);assert.ok(!text(h.render()).includes('obsolete-run-failure'));
 }finally{await e.cleanup(h)}
});
test('late cancellation receipt preserves a newer selection without cancelling its read',async()=>{
 const running=task('active-original','AAPL','running'),{e,h}=await ready({initialTaskId:running.id,restore:running,tasks:[running]});try{
  const p=stop(h).props.onClick(),r=posts(e,'/tasks/'+running.id+'/cancel')[0],read=catalog(h).onSelect('after-cancel');get(e,'/tasks/after-cancel').resolve(task('after-cancel'));await read;h.render();
  r.resolve({...running,status:'cancelled'});await tick();e.resolve('/tasks',{items:[{...running,status:'cancelled'}]});await p;h.render();
  assert.equal(r.options.signal.aborted,false);assert.equal(current(h).id,'after-cancel');assert.equal(e.storage.get('marketpilot-active-research'),'after-cancel');assert.equal(h.taskChanges,0);
 }finally{await e.cleanup(h)}
});
test('two stop clicks before paint submit one cancel POST',async()=>{
 const running=task('active-original','AAPL','running'),{e,h}=await ready({initialTaskId:running.id,restore:running,tasks:[running]});try{
  const click=stop(h).props.onClick,a=click(),b=click(),rs=posts(e,'/tasks/'+running.id+'/cancel');rs.forEach(r=>r.resolve({...running,status:'cancelled'}));await tick();e.resolve('/tasks',{items:[{...running,status:'cancelled'}]});await Promise.all([a,b]);h.render();
  assert.equal(rs.length,1);assert.equal(h.taskChanges,1);assert.equal(current(h).status,'cancelled');assert.equal(start(h).props.disabled,false);
 }finally{await e.cleanup(h)}
});
test('manual selection supersedes even same-ID initial restoration',async()=>{
 const {e,h}=await ready({initialTaskId:'restore-same'});try{const old=get(e,'/tasks/restore-same');old.ignoreAbort=true;
  const p=catalog(h).onSelect('restore-same'),fresh=get(e,'/tasks/restore-same');fresh.resolve(task('restore-same','AAPL','completed',{stage:'latest'}));await p;h.render();
  old.resolve(task('restore-same','AAPL','completed',{stage:'obsolete'}));await tick();h.render();assert.equal(old.options.signal.aborted,true);assert.equal(current(h).stage,'latest');
 }finally{await e.cleanup(h)}
});
for(const [label,receipt] of [['wrong stock',task('bad','MSFT')],['wrong engine',task('bad','AAPL','completed',{engine:'vibe'})],['empty ID',task('')]])test('unmatched create receipt rejected: '+label,async()=>{
 const {e,h}=await ready();try{const p=start(h).props.onClick();posts(e)[0].resolve(receipt);await p;h.render();
  assert.equal(current(h),null);assert.equal(e.storage.get('marketpilot-active-research'),undefined);assert.equal(h.taskChanges,0);assert.ok(text(h.render()).includes('不匹配'));
 }finally{await e.cleanup(h)}
});
test('explicit cross-stock history read remains allowed by requested ID',async()=>{
 const {e,h}=await ready();try{const p=catalog(h).onSelect('msft-history');get(e,'/tasks/msft-history').resolve(task('msft-history','MSFT'));await p;h.render();assert.equal(current(h).ticker,'MSFT');assert.equal(e.storage.get('marketpilot-active-research'),'msft-history')}
 finally{await e.cleanup(h)}
});
test('task GET with mismatched ID does not display or persist the wrong report',async()=>{
 const {e,h}=await ready();try{const p=catalog(h).onSelect('requested-a');get(e,'/tasks/requested-a').resolve(task('different-b'));await p;h.render();
  assert.equal(current(h),null);assert.equal(e.storage.get('marketpilot-active-research'),undefined);assert.ok(text(h.render()).includes('不匹配'));
 }finally{await e.cleanup(h)}
});
test('initial restoration rejects mismatched ID without changing selection',async()=>{
 const {e,h}=await ready({initialTaskId:'requested-a',restore:task('different-b')});try{assert.equal(current(h),null);assert.ok(text(h.render()).includes('未能恢复'))}
 finally{await e.cleanup(h)}
});
test('tasks mode can restore a different-stock different-engine historical task',async()=>{
 const {e,h}=await ready({initialTaskId:'global-history'});try{h.props={...h.props,mode:'tasks'};h.render();
  get(e,'/tasks/global-history').resolve(task('global-history','MSFT','completed',{engine:'vibe'}));await tick();h.render();assert.equal(current(h)?.ticker,'MSFT');assert.equal(current(h)?.engine,'vibe');
 }finally{await e.cleanup(h)}
});
test('queued cached poll completion cannot restore an old task in a new stock context',async()=>{
 const running=task('old-active','AAPL','running'),{e,h}=await ready({initialTaskId:running.id,restore:running,tasks:[running]});try{
  get(e,'/tasks/'+running.id).resolve({...running,status:'completed'});await tick();
  h.props={...h.props,symbol:'MSFT'};h.render();assert.equal(current(h),null);assert.equal(h.taskChanges,0);
 }finally{await e.cleanup(h)}
});
test('manual same-ID read pauses cached poll completion until the chosen read finishes',async()=>{
 const running=task('same-active','AAPL','running'),{e,h}=await ready({initialTaskId:running.id,restore:running,tasks:[running]});try{
  const choose=catalog(h).onSelect;get(e,'/tasks/'+running.id).resolve({...running,status:'completed'});await tick();
  const p=choose(running.id),read=get(e,'/tasks/'+running.id);h.render();const callbacksWhileLoading=h.taskChanges;
  read.resolve({...running,status:'completed',stage:'selected-result'});await p;h.render();assert.equal(callbacksWhileLoading,0);assert.equal(current(h).stage,'selected-result');
 }finally{await e.cleanup(h)}
});
(async()=>{let failed=0;for(const [name,run] of cases){try{await run();console.log('PASS: '+name)}catch(error){failed++;console.error('FAIL: '+name+'\n'+error.stack)}}if(failed)process.exitCode=1})().catch(error=>{console.error(error);process.exitCode=1});
