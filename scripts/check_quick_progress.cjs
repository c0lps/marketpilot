// Offline state-machine check for the real useQuickProgress hook.
// It drives the hook's own path/cursor/validation logic with a fake useApi.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compiled=ts.transpileModule(fs.readFileSync('frontend/src/lib/quickProgress.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const REV_A='a'.repeat(64),REV_B='b'.repeat(64),REV_C='c'.repeat(64);
function harness(){
 const state=[],deps=[],cleanups=[];let slot=0,effects=[],dirty=false;
 const hooks={
  useState(value){const i=slot++;if(!(i in state))state[i]=value;return[state[i],v=>{const next=typeof v==='function'?v(state[i]):v;if(!Object.is(next,state[i])){state[i]=next;dirty=true}}]},
  useEffect(fn,values){const i=slot++;if(!deps[i]||values.some((v,j)=>v!==deps[i][j])){deps[i]=values;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn()})}}
 };
 // `requests` counts real subscriptions only; useApi(null) is bookkeeping, so a
 // terminal render must not look like one extra network request.
 const responses=new Map(),requests=[],calls=[];
 const api={useApi(key){calls.push(key);if(key)requests.push(key);return key?responses.get(key)||{data:null,error:''}:{data:null,error:''}}};
 const output={};vm.runInNewContext(compiled,{exports:output,require:name=>name==='react'?hooks:name==='./api'?api:assert.fail('unexpected import '+name),Object,Map,Date});
 let id=null,symbol='TSLA',result=null;
 function render(){let turns=0;do{dirty=false;slot=0;result=output.useQuickProgress(id,symbol);const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<20,'render loop did not settle')}while(dirty);return result}
 return{
  render,result:()=>result,requests,
  target(){return id},
  job(value,stock){id=value;symbol=stock},
  respond(key,data,err=''){responses.set(key,{data,error:err});return render()},
  last(){return calls.at(-1)}
 };
}
const receipt=(id,ticker,status,revision,changed,extra={})=>({id,ticker,status,revision,changed,...extra});
const firstPath=id=>`/intelligence-job/${id}/updates?wait=0`;
const cursorPath=(id,revision)=>`/intelligence-job/${id}/updates?after=${revision}&wait=10`;

// 1. First read is wait=0, then cursor long-poll; a changed revision swaps path.
let h=harness();h.job('job-1','TSLA');let view=h.render();
assert.equal(h.last(),firstPath('job-1'),'first read must snapshot with wait=0');
assert.equal(view.data,null);assert.equal(view.error,'','an empty snapshot while loading is not a format error');
view=h.respond(firstPath('job-1'),receipt('job-1','TSLA','running',REV_A,false));
assert.equal(view.data.status,'running');assert.equal(view.revision,REV_A);
assert.equal(h.last(),cursorPath('job-1',REV_A),'validated revision must become the long-poll cursor');

// 2. No change returns changed=false and keeps the same cursor path.
view=h.respond(cursorPath('job-1',REV_A),receipt('job-1','TSLA','running',REV_A,false));
assert.equal(view.data.status,'running');assert.equal(h.last(),cursorPath('job-1',REV_A));
assert.equal(h.requests.filter(p=>p===cursorPath('job-1',REV_A)).length>=2,true);

// 3. A change moves to the new cursor immediately.
view=h.respond(cursorPath('job-1',REV_A),receipt('job-1','TSLA','completed',REV_B,true));
assert.equal(view.data.status,'completed');assert.equal(view.done,true);
assert.equal(h.last(),null,'terminal state must stop subscribing instead of sending one more GET');
assert.equal(h.requests.some(p=>p&&p.includes(REV_B)),false,'no extra GET after the terminal receipt');
const requestCount=h.requests.length;h.render();assert.equal(h.requests.length,requestCount,'terminal state stays unsubscribed');

// 4. Error keeps the last same-job projection but is surfaced as unhealthy.
h=harness();h.job('job-2','TSLA');h.render();
h.respond(firstPath('job-2'),receipt('job-2','TSLA','running',REV_A,false));
view=h.respond(cursorPath('job-2',REV_A),receipt('job-2','TSLA','running',REV_A,false),'请求超时，请稍后重试');
assert.equal(view.data.status,'running','a failed poll keeps the validated projection');
assert.match(view.error,/超时/);
assert.equal(h.last(),cursorPath('job-2',REV_A),'error retries the same cursor path, not a tight new loop');

// 5. Malformed / wrong-job / wrong-stock receipts never become current state.
h=harness();h.job('job-3','TSLA');h.render();
view=h.respond(firstPath('job-3'),receipt('job-1','TSLA','running',REV_A,false));
assert.equal(view.data,null,'wrong-job receipt ignored');
view=h.respond(firstPath('job-3'),receipt('job-3','AAPL','running',REV_A,false));
assert.equal(view.data,null,'wrong-stock receipt ignored');
view=h.respond(firstPath('job-3'),receipt('job-3','TSLA','running','deadbeef',false));
assert.equal(view.data,null,'non-64-hex revision ignored');
view=h.respond(firstPath('job-3'),receipt('job-3','TSLA','running',REV_A,'false'));
assert.equal(view.data,null,'non-boolean changed ignored');
view=h.respond(firstPath('job-3'),receipt('job-3','TSLA','running',REV_A,false));
assert.equal(view.data.status,'running');
assert.equal(view.error,'','a valid receipt clears the earlier validation error');
assert.equal(h.last(),cursorPath('job-3',REV_A),'recovery resumes the validated cursor');

// 6. Changing job or stock isolates the old projection and restarts at wait=0.
h.job('job-4','NVDA');view=h.render();
assert.equal(h.last(),firstPath('job-4'),'job/symbol change restarts with a snapshot, not the old cursor');
assert.equal(view.data,null,'old job status must not flash for the new target');
view=h.respond(firstPath('job-4'),receipt('job-3','NVDA','completed',REV_B,true));
assert.equal(view.data,null,'late old-job receipt is isolated');
view=h.respond(firstPath('job-4'),receipt('job-4','TSLA','completed',REV_B,true));
assert.equal(view.data,null,'late old-stock receipt is isolated');
view=h.respond(firstPath('job-4'),receipt('job-4','NVDA','running',REV_C,false));
assert.equal(view.data.status,'running');assert.equal(view.done,false);

// 7. Switching stock alone must reset the cursor even for the same job id.
const shared=harness();shared.job('job-5','TSLA');shared.render();
shared.respond(firstPath('job-5'),receipt('job-5','TSLA','running',REV_A,false));
assert.equal(shared.last(),cursorPath('job-5',REV_A));
shared.job('job-5','AAPL');view=shared.render();
assert.equal(shared.last(),firstPath('job-5'),'same id under another stock restarts from snapshot');
assert.equal(view.data,null,'previous stock status is not shown');

// 8. An unknown status must never be treated as terminal, and must surface an
// explicit retryable error without moving the cursor.
h=harness();h.job('job-6','TSLA');h.render();
view=h.respond(firstPath('job-6'),receipt('job-6','TSLA','invented-status',REV_A,true));
assert.equal(view.done,false,'unknown status must never read as done');
assert.equal(view.data,null,'unknown status must not become the current projection');
assert.match(view.error,/重试/,'unknown status must surface a retryable error');
assert.equal(h.last(),firstPath('job-6'),'a rejected first receipt must not create a cursor');

// 9. A malformed receipt after a valid state keeps that projection and cursor.
h=harness();h.job('job-7','TSLA');h.render();
view=h.respond(firstPath('job-7'),receipt('job-7','TSLA','running',REV_A,false));
assert.equal(view.data.status,'running');assert.equal(h.last(),cursorPath('job-7',REV_A));
view=h.respond(cursorPath('job-7',REV_A),receipt('job-7','TSLA','running','deadbeef',true));
assert.equal(view.data.status,'running','a bad revision keeps the last valid same-job projection');
assert.equal(view.revision,REV_A,'a bad revision must not move the cursor');
assert.match(view.error,/重试/,'a bad revision must surface a retryable error');
assert.equal(h.last(),cursorPath('job-7',REV_A),'the rejected read retries the same cursor, not a new job');
view=h.respond(cursorPath('job-7',REV_A),'not-a-receipt');
assert.equal(view.data.status,'running');assert.match(view.error,/重试/);
assert.equal(h.last(),cursorPath('job-7',REV_A));
view=h.respond(cursorPath('job-7',REV_A),receipt('job-7','TSLA','completed',REV_B,true));
assert.equal(view.error,'','the next valid receipt clears the validation error');
assert.equal(view.done,true);assert.equal(h.last(),null);

// 10. Switching job must not inherit the old validation error or projection.
h=harness();h.job('job-8','TSLA');h.render();
h.respond(firstPath('job-8'),receipt('job-8','TSLA','invented-status',REV_A,true));
assert.match(h.result().error,/重试/);
h.job('job-9','TSLA');view=h.render();
assert.equal(view.error,'','the old job validation error is not inherited');
assert.equal(view.data,null);assert.equal(view.done,false);
assert.equal(h.last(),firstPath('job-9'),'the new job restarts from a snapshot');
h.respond(firstPath('job-9'),receipt('job-8','TSLA','invented-status',REV_A,true));
assert.equal(view.error,'');assert.equal(h.result().error,'','a late old-job receipt cannot resurrect the old error');

console.log('PASS: wait=0 first read, cursor long-poll, no-change retry, terminal unsubscribe, error backoff with retained same-job state, job/stock/late-receipt isolation, unknown-status never done, malformed receipts surface a retryable error while keeping the cursor, and job switches clear stale validation errors');
