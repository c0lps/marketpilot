// Real EventReader TSX + real quickProgress hook; synthetic useApi/HTTP only.
// No service, no model, no network. Records useApi paths/periods separately from
// actual api() calls so a render is never mistaken for an HTTP request.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compile=file=>ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const readerSource=compile(process.env.EVENT_READER_SOURCE||'frontend/src/components/EventReader.tsx');
const progressSource=compile('frontend/src/lib/quickProgress.ts');
const readiness={};vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts'),{exports:readiness});
const nodes=t=>Array.isArray(t)?t.flatMap(nodes):t&&typeof t==='object'?[t,...nodes(t.props?.children)]:[];
const text=t=>Array.isArray(t)?t.map(text).join(''):t&&typeof t==='object'?text(t.props?.children):typeof t==='string'||typeof t==='number'?String(t):'';
const find=(t,type,label)=>nodes(t).find(n=>n.type===type&&(label===undefined||text(n)===label));
const button=(t,label)=>find(t,'button',label);
const paid=t=>nodes(t).find(n=>n.type==='button'&&/^(更新影响评估|影响评估)/.test(text(n)));
const reread=t=>button(t,'重新读取标记');
const rev=n=>n.toString(16).padStart(64,'0');
const fixture=(id='one')=>({id:'physical-'+id,event_id:id,title:'Fixture '+id,sources:[],tracking:{},first_seen_at:'2026-10-24T00:00:00Z'});
const ready={configured:true,paused:false,needs_review:false,daily_limit:'1',remaining:'1'};
const job=(extra={})=>({id:'job-one',ticker:'TSLA',event_ids:['one'],status:'queued',...extra});
const projection=(status,revision,ticker='TSLA',extra={})=>({id:'job-one',ticker,status,revision:rev(revision),changed:true,...extra});

function harness(){
 let props={symbol:'TSLA',event:fixture(),onClose(){}},funding=ready,fundingError='',news={ticker:'TSLA',events:[],quick_reports:[]},newsError='';
 let current,dirty=false,effects=[],seen,lastBadge=null;
 const instances=new Map(),calls=[],refreshes=[],hookCalls=[],progressStore={};
 const hooks={
  useState(value){const instance=current,i=instance.slot++;if(!(i in instance.state))instance.state[i]=typeof value==='function'?value():value;return[instance.state[i],next=>{next=typeof next==='function'?next(instance.state[i]):next;if(!Object.is(next,instance.state[i])){instance.state[i]=next;dirty=true}}]},
  useRef(value){const instance=current,i=instance.slot++;return instance.state[i]||(instance.state[i]={current:value})},
  useEffect(fn,values){const instance=current,i=instance.slot++;if(!instance.deps[i]||values.some((v,j)=>v!==instance.deps[i][j])){instance.deps[i]=values;effects.push(()=>{instance.cleanups[i]?.();instance.cleanups[i]=fn()})}}
 };
 const useApi=(key,period)=>{
  hookCalls.push({path:key,period});
  if(key===null)return{data:null,error:''};
  if(key==='/llm-budget')return{data:funding,error:fundingError};
  if(key==='/intelligence/'+props.symbol)return{data:news,error:newsError};
  if(key.startsWith('/event-history/'))return{data:{versions:[]},error:''};
  const matched=/^\/intelligence-job\/([^/]+)\/updates\?/.exec(key);
  if(matched){const stored=progressStore[decodeURIComponent(matched[1])];return stored?{data:stored.data,error:stored.error||''}:{data:null,error:''}}
  return{data:null,error:''};
 };
 const apiModule={dateTime:v=>String(v||'—'),useApi,refreshApiPrefix:p=>refreshes.push(p),api:(...args)=>new Promise((resolve,reject)=>calls.push({args,resolve,reject}))};
 const quickProgress={};
 vm.runInNewContext(progressSource,{exports:quickProgress,require:name=>name==='react'?hooks:name==='./api'?apiModule:{},Date,Number,JSON,Math,console});
 const badge=p=>{lastBadge=p;return null};
 const reader={};
 vm.runInNewContext(readerSource,{exports:reader,require:name=>{
  if(name==='react')return hooks;
  if(name==='../lib/api')return apiModule;
  if(name==='../lib/quickProgress')return quickProgress;
  if(name==='../lib/llmReadiness')return readiness;
  if(name==='../lib/download')return{download(){},eventResearch(){},chartEvent(){}};
  if(name.endsWith('/FormFields'))return{FormSelect:'select',FormTextarea:'textarea',FormInput:'input'};
  if(name==='./NewsImpactBadges')return{default:badge};
  if(name==='react/jsx-runtime')return ui(name);
  return{default:()=>null};
 },Date,Number,JSON,Math,console});
 function run(Component,p,id){seen.add(id);let instance=instances.get(id);if(!instance){instance={state:[],deps:[],cleanups:[],slot:0};instances.set(id,instance)}current=instance;instance.slot=0;const tree=Component(p);return typeof tree?.type==='function'?run(tree.type,tree.props,id+'/'+String(tree.key)):tree}
 function render(){let tree,turns=0;do{dirty=false;seen=new Set();tree=run(reader.default,props,'root');for(const [id,instance] of instances)if(!seen.has(id)){instance.cleanups.forEach(fn=>fn?.());instances.delete(id)}const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<20,'render did not settle')}while(dirty);lastBadge=nodes(tree).find(n=>n.type===badge)?.props||null;return tree}
 return{
  render,calls,refreshes,hookCalls,progressStore,
  badge:()=>lastBadge,
  updates:()=>hookCalls.filter(c=>c.path===null||(typeof c.path==='string'&&c.path.startsWith('/intelligence-job/'))),
  news(value,error=''){news=value;newsError=error},
  budget(value,error=''){funding=value;fundingError=error},
  reports(reports,ticker='TSLA'){news={ticker,events:news.events,quick_reports:reports}},
  events(events,ticker='TSLA'){news={ticker,events,quick_reports:news.quick_reports}},
  progress(id,data,error=''){progressStore[id]={data,error}},
  event(id,symbol='TSLA'){props={...props,event:fixture(id),symbol}},
  resolve(index,value){calls[index].resolve(value)},
  close(){for(const instance of instances.values())instance.cleanups.forEach(fn=>fn?.());instances.clear()}
 };
}
const results=[];
async function test(name,fn){try{await fn();results.push({name,pass:true});console.log('PASS '+name)}catch(e){results.push({name,pass:false,error:e.message});console.error('FAIL '+name+': '+e.message)}}
const refreshCount=h=>h.refreshes.length;
(async()=>{
await test('active job polls wait=0 then after cursor wait=10; full news stays 30000ms',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 h.render();
 assert.ok(h.hookCalls.some(c=>typeof c.path==='string'&&/\/updates\?wait=0$/.test(c.path)),'first poll must be wait=0');
 h.progress('job-one',projection('queued',1));h.render();
 assert.ok(h.hookCalls.some(c=>typeof c.path==='string'&&c.path.includes('after='+rev(1)+'&wait=10')),'changed revision must long-poll wait=10');
 const news=h.hookCalls.filter(c=>c.path==='/intelligence/TSLA');
 assert.ok(news.length>0&&news.every(c=>c.period===30000),'full news useApi stays 30000ms');
 assert.equal(paid(h.render()).props.disabled,true);
 assert.equal(h.calls.length,1);h.close();
});
await test('completed projection ends handoff, unsubscribes and reports accurate state',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 h.progress('job-one',projection('completed',2));
 let t=h.render();
 assert.equal(paid(t).props.disabled,true);
 assert.ok(text(t).includes('影响评估已完成，正在读取标记'));
 assert.ok(reread(t),'read-only refresh must stay available');
 t=h.render();
 assert.equal(h.updates().filter(c=>c.path===null).length>0,true,'terminal must unsubscribe (null path)');
 assert.ok(!h.updates().some(c=>typeof c.path==='string'&&c.path.includes('after='+rev(2))),'terminal must not wait on a new cursor');
 h.close();
});
for(const status of ['failed','cancelled','interrupted'])await test('terminal '+status+' keeps accurate state, blocks paid and allows read-only reread',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 const before=refreshCount(h);
 h.progress('job-one',projection(status,3,'TSLA',{error:'fixture failure'}));
 const t=h.render();
 assert.equal(paid(t).props.disabled,true);
 assert.ok(text(t).includes('影响评估未完成'));
 assert.ok(text(t).includes(status==='failed'?'fixture failure':status==='cancelled'?'已取消':'已中断'));
 assert.equal(refreshCount(h)-before,2,'one terminal notification refreshes both prefixes once');
 const refresh=reread(t);assert.ok(refresh);
 refresh.props.onClick();
 assert.deepEqual(h.refreshes.slice(-2),['/intelligence/TSLA','/news-inbox']);
 h.close();
});
await test('direct completed receipt blocks retained handler; only matching full report ends handoff',async()=>{
 const h=harness();
 let t=h.render();const fn=paid(t).props.onClick;const p=fn();h.resolve(0,job({status:'completed',result:{stock_impacts:[]}}));await p;
 assert.equal(h.calls.length,1);
 await fn();assert.equal(h.calls.length,1,'old handler must not POST again');
 h.budget({configured:false});h.news({ticker:'TSLA',events:[],quick_reports:[]},'fixture GET failure');
 t=h.render();
 assert.ok(text(t).includes('影响评估已完成'));
 const refresh=reread(t);assert.ok(refresh,'read-only refresh works with budget unset and failed GET');
 refresh.props.onClick();assert.deepEqual(h.refreshes.slice(-2),['/intelligence/TSLA','/news-inbox']);
 h.budget(ready);t=h.render();
 assert.equal(paid(t).props.disabled,true,'terminal handoff blocks new paid analysis');
 const before=refreshCount(h);
 h.reports([job({status:'completed',result:{stock_impacts:[{event_id:'one',ticker:'TSLA',direction:'positive'}]}})]);
 t=h.render();
 assert.equal(paid(t).props.disabled,false);
 assert.ok(text(t).includes('当前事件标记已更新'));
 assert.equal(reread(t),undefined);
 assert.equal(refreshCount(h),before,'full report after terminal notification refreshes nothing');
 h.progress('job-one',projection('completed',9));h.render();
 assert.ok(text(h.render()).includes('当前事件标记已更新'),'late projection must not overwrite settled notice');
 assert.equal(refreshCount(h),before,'late projection must not refresh twice');
 h.close();
});
await test('full report first: no late projection refresh or notice reset, no extra updates GET',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 h.reports([job({status:'completed',result:{stock_impacts:[{event_id:'one',ticker:'TSLA',direction:'mixed'}]}})]);
 let t=h.render();
 assert.ok(text(t).includes('当前事件标记已更新'));
 const before=refreshCount(h);
 assert.equal(h.updates().filter(c=>c.path===null).length>0,true);
 h.progress('job-one',projection('completed',7));h.render();h.render();
 assert.ok(text(h.render()).includes('当前事件标记已更新'));
 assert.equal(refreshCount(h),before);
 assert.ok(!h.updates().some(c=>typeof c.path==='string'&&c.path.includes('after='+rev(7))));
 h.close();
});
await test('foreign ids, other tickers, active or malformed reports never release handoff',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 const before=refreshCount(h);
 h.reports([job({id:'job-other',status:'completed'})]);
 assert.equal(paid(h.render()).props.disabled,true);
 h.reports([job({ticker:'AAPL',status:'completed'})]);
 assert.equal(paid(h.render()).props.disabled,true);
 h.reports([null,undefined,job({status:'preparing'}),job({id:'job-one',ticker:'TSLA',status:'mystery'})]);
 assert.equal(paid(h.render()).props.disabled,true);
 assert.equal(refreshCount(h),before,'unrelated reports must not trigger refreshes');
 h.reports([job({status:'completed',result:{stock_impacts:[{event_id:'one'}]}})]);
 assert.equal(paid(h.render()).props.disabled,false);
 h.close();
});
await test('report impacts for another event keep the preliminary tag and are not rewritten',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();
 const report=job({status:'completed',result:{summary:'kept',stock_impacts:[{event_id:'other',ticker:'TSLA',direction:'positive'}]}});
 const snapshot=JSON.stringify(report);
 h.resolve(0,report);await p;
 let t=h.render();
 assert.equal(paid(t).props.disabled,true,'POST terminal alone must wait for the matching full GET');
 h.reports([report]);t=h.render();
 assert.ok(text(t).includes('仍保留初筛'));
 assert.ok(!text(t).includes('当前事件标记已更新'));
 assert.equal(JSON.stringify(report),snapshot,'model report must not be silently rewritten');
 assert.equal(paid(t).props.disabled,false);
 h.close();
});
await test('progress errors are not terminal and keep the last valid same-job state',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 h.progress('job-one',projection('queued',1));h.render();
 h.progress('job-one',{...projection('completed',2),status:'mystery'});h.render();
 assert.ok(text(h.render()).includes('未知任务状态'));
 assert.ok(text(h.render()).includes('已提交影响评估'));
 assert.equal(paid(h.render()).props.disabled,true);
 h.progress('job-one',{...projection('completed',3),revision:'not-a-revision'});h.render();
 assert.ok(text(h.render()).includes('进度回执格式异常'));
 h.progress('job-one',projection('completed',4));const t=h.render();
 assert.ok(text(t).includes('影响评估已完成，正在读取标记'));
 assert.equal(paid(t).props.disabled,true);
 h.close();
});
await test('foreign job id or ticker receipts are ignored without error or state loss',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job());await p;
 h.progress('job-one',projection('queued',1));h.render();
 h.progress('job-two',projection('completed',2));h.render();
 assert.ok(!text(h.render()).includes('已完成'));
 assert.ok(text(h.render()).includes('已提交影响评估'));
 h.progress('job-one',projection('completed',3,'AAPL'));h.render();
 assert.equal(text(h.render()).includes('影响评估进度读取暂时失败'),false);
 assert.ok(text(h.render()).includes('已提交影响评估'));
 h.progress('job-one',projection('running',4));const t=h.render();
 assert.equal(paid(t).props.disabled,true);
 assert.ok(text(t).includes('已提交影响评估'));
 h.close();
});
await test('current-event badges only read same-ticker array events; malformed payloads fall back',async()=>{
 const h=harness();h.render();
 const original=h.badge().event;
 assert.equal(original.event_id,'one');
 h.events([{event_id:'one',stock_impacts:[{ticker:'TSLA',direction:'positive'}]}],'AAPL');
 h.render();
 assert.equal(h.badge().event,original,'foreign ticker must not supply badges or replace the event');
 assert.equal(h.badge().event.stock_impacts,undefined);
 h.events({not:'an array'},'TSLA');h.render();
 assert.equal(h.badge().event,original,'bad events container falls back safely');
 h.events([null,{event_id:'other',stock_impacts:[{ticker:'TSLA'}]}],'TSLA');h.render();
 assert.equal(h.badge().event,original,'other events cannot replace the current one');
 h.events([{event_id:'one',stock_impacts:[{ticker:'TSLA',direction:'positive'}]}],'TSLA');h.render();
 assert.deepEqual(h.badge().event.stock_impacts,[{ticker:'TSLA',direction:'positive'}]);
 h.close();
});
await test('switching article or closing drops late async refresh and notice',async()=>{
 const h=harness();const p=paid(h.render()).props.onClick();
 h.event('two');h.render();h.resolve(0,job({status:'completed'}));await p;
 let t=h.render();
 assert.ok(!text(t).includes('已提交影响评估'));
 assert.ok(!text(t).includes('影响评估已完成'));
 assert.equal(h.refreshes.length,0);
 h.close();
 const closed=harness();const late=paid(closed.render()).props.onClick();closed.close();
 closed.resolve(0,job({status:'completed'}));await late;
 assert.equal(closed.refreshes.length,0);
});
await test('draft note/status survive analysis and are submitted unchanged',async()=>{
 const h=harness();let t=h.render();
 find(t,'textarea').props.onChange({target:{value:'草稿备注'}});
 find(t,'select').props.onChange({target:{value:'reviewed'}});
 t=h.render();
 const p=paid(t).props.onClick();h.resolve(0,job());await p;
 h.progress('job-one',projection('completed',1));t=h.render();
 assert.equal(find(t,'textarea').props.value,'草稿备注');
 assert.equal(find(t,'select').props.value,'reviewed');
 const save=button(t,'保存追踪');assert.ok(save);const saved=save.props.onClick();h.resolve(h.calls.length-1,{saved:true});await saved;
 const args=h.calls[h.calls.length-1].args;
 assert.deepEqual(JSON.parse(JSON.stringify(args[1])),{saved:false,note:'草稿备注',status:'reviewed'});
 h.close();
});
await test('known terminal submission cannot be described as running after a progress read failure',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.resolve(0,job({status:'completed'}));await p;
 h.progress('job-one',null,'synthetic progress failure');const t=h.render();
 assert.ok(text(t).includes('影响评估已完成'));
 assert.ok(!text(t).includes('任务仍可能在后台运行'));assert.ok(reread(t));h.close();
});
await test('switching stock isolates a late same-article submission and projection',async()=>{
 const h=harness(),p=paid(h.render()).props.onClick();h.event('one','AAPL');h.render();
 h.resolve(0,job({status:'completed'}));await p;h.progress('job-one',projection('completed',1));
 const t=h.render();assert.equal(h.refreshes.length,0);assert.ok(!text(t).includes('影响评估已完成'));
 assert.ok(!h.hookCalls.some(c=>typeof c.path==='string'&&c.path.includes('/intelligence-job/job-one/')));h.close();
});
await test('repeated terminal renders refresh once and block a retained paid handler',async()=>{
 const h=harness(),fn=paid(h.render()).props.onClick,p=fn();h.resolve(0,job());await p;
 h.render();const before=h.refreshes.length;h.progress('job-one',projection('completed',1));
 for(let i=0;i<5;i++)h.render();assert.equal(h.refreshes.length-before,2);
 await fn();assert.equal(h.calls.length,1);h.close();
});
if(process.env.EVENT_READER_PROGRESS_REPORT)fs.writeFileSync(process.env.EVENT_READER_PROGRESS_REPORT,JSON.stringify(results,null,2));
if(results.some(r=>!r.pass))process.exitCode=1;
console.log(JSON.stringify({executed:results.length,passed:results.filter(r=>r.pass).length,failed:results.filter(r=>!r.pass).length}));
})();
