// Real TSX completion-to-report handoff. No backend, paid jobs or live data writes.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compile=file=>ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const readiness={};vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts'),{exports:readiness});
const evidencePreview={};vm.runInNewContext(compile('frontend/src/components/EvidencePreview.tsx'),{exports:evidencePreview,require:name=>name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
const compiled=compile(process.env.QUICK_HANDOFF_SOURCE||'frontend/src/components/NewsIntelligence.tsx');
const nodes=t=>Array.isArray(t)?t.flatMap(nodes):t&&typeof t==='object'?[t,...nodes(t.props?.children)]:[];
const text=t=>Array.isArray(t)?t.map(text).join(''):t&&typeof t==='object'?text(t.props?.children):typeof t==='string'||typeof t==='number'?String(t):'';
function harness(){
 const state=[],deps=[],cleanups=[],refreshes=[],tracked=[],requests=[];let slot=0,effects=[],dirty=false;
 const hooks={useState(v){const i=slot++;if(!(i in state))state[i]=v;return[state[i],next=>{next=typeof next==='function'?next(state[i]):next;if(!Object.is(next,state[i])){state[i]=next;dirty=true}}]},useRef(v){const i=slot++;return state[i]||(state[i]={current:v})},useEffect(fn,values){const i=slot++;if(!deps[i]||values.some((v,j)=>v!==deps[i][j])){deps[i]=values;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn()})}}};
 let payload={ticker:'TSLA',events:[],sources:[],limitations:[],quick_reports:[{id:'quick-one',ticker:'TSLA',event_ids:['e1'],status:'running'}],deep_reports:[]};
 let budget={configured:false};
 let error='',progress={data:null,error:'',done:false},props={symbol:'TSLA',mode:'news',onMode(){},onBacktest(){}};
 const api={dateTime:()=> 'fixture',useApi:key=>key==='/llm-budget'?{data:budget,error:''}:key==='/intelligence/'+props.symbol?{data:payload,error}:{data:null,error:''},refreshApiPrefix:key=>refreshes.push(key),api:(...args)=>{requests.push(args);throw Error('handoff must not POST or run model')}};
 const result={};vm.runInNewContext(compiled,{exports:result,require:name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/llmReadiness'?readiness:name==='./EvidencePreview'?evidencePreview:name==='../lib/quickProgress'?{useQuickProgress(id,symbol){tracked.push({id,symbol});return progress}}:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console,localStorage:{getItem:()=>''}});
 function render(){let tree,turns=0;do{dirty=false;slot=0;tree=result.default(props);const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<20,'handoff render loop')}while(dirty);return tree}
 return {render,refreshes,requests,tracked,
  terminal(status='completed',extra={}){progress={data:{id:'quick-one',ticker:'TSLA',status,...extra},done:true,error:''}},
  networkError(){error='读取失败'},
  funded(){budget={configured:true,paused:false,needs_review:false,daily_limit:'1',remaining:'1'}},
  unrelated(){payload={...payload,quick_reports:[{id:'other-report',ticker:'TSLA',status:'failed',result:null}]}},
  arrive(){payload={...payload,quick_reports:[{...payload.quick_reports[0],status:'completed',result:{summary:'Fresh completed result',facts:[],scenarios:[],limitations:[]}}]};error=''},
  unmount(){cleanups.forEach(fn=>fn?.())}
 };
}
let failed=0,passed=0;
function test(name,fn){try{fn();passed++;console.log('PASS '+name)}catch(e){failed++;console.error('FAIL '+name+': '+e.message)}}
test('completion is visible while full report is delayed',()=>{
 const h=harness();h.render();h.terminal();const tree=h.render();
 assert.match(text(tree),/快析已完成.*正在读取报告/);
 assert.equal(h.tracked.at(-1).id,'quick-one','keep terminal projection until matching report arrives');
 assert.deepEqual(h.refreshes,['/intelligence/TSLA']);assert.equal(h.requests.length,0);h.unmount();
});
test('re-render does not repeatedly refresh completed job',()=>{
 const h=harness();h.render();h.terminal();h.render();h.render();h.render();
 assert.equal(h.refreshes.length,1);assert.equal(h.requests.length,0);h.unmount();
});
test('full report failure preserves known completion and offers a read-only retry',()=>{
 const h=harness();h.render();h.terminal();h.render();h.networkError();const tree=h.render();
 assert.match(text(tree),/快析已完成.*正在读取报告/);
 const button=nodes(tree).find(n=>n.type==='button'&&text(n)==='重新读取报告');assert.ok(button,'free report retry must remain available without model budget');
 button.props.onClick();assert.deepEqual(h.refreshes,['/intelligence/TSLA','/intelligence/TSLA']);
 assert.equal(h.requests.length,0,'retry only refreshes GET subscription, no analysis/cancel POST');h.unmount();
});
test('matching full report ends handoff and renders result',()=>{
 const h=harness();h.render();h.terminal();h.render();h.arrive();const tree=h.render();
 assert.match(text(tree),/Fresh completed result/);assert.doesNotMatch(text(tree),/正在读取报告/);
 assert.equal(h.tracked.at(-1).id,'');assert.equal(h.refreshes.length,1);h.unmount();
});
test('foreign terminal job never stops or refreshes current tracker',()=>{
 const h=harness();h.render();h.terminal('completed',{id:'foreign'});const tree=h.render();
 assert.equal(h.refreshes.length,0);assert.equal(h.tracked.at(-1).id,'quick-one');assert.doesNotMatch(text(tree),/快析已完成/);h.unmount();
});
test('foreign ticker terminal never stops current tracker',()=>{
 const h=harness();h.render();h.terminal('completed',{ticker:'AAPL'});h.render();
 assert.equal(h.refreshes.length,0);assert.equal(h.tracked.at(-1).id,'quick-one');h.unmount();
});
test('unknown status is not a terminal handoff',()=>{
 const h=harness();h.render();h.terminal('unexpected');h.render();
 assert.equal(h.refreshes.length,0);assert.equal(h.tracked.at(-1).id,'quick-one');h.unmount();
});
for(const [status,label] of [['failed','失败'],['cancelled','已取消'],['interrupted','已中断']])test(status+' is shown truthfully while waiting for full receipt',()=>{
 const h=harness();h.render();h.terminal(status);const tree=h.render();
 assert.match(text(tree),new RegExp('快析'+label));assert.doesNotMatch(text(tree),/快析已完成/);
 assert.equal(h.tracked.at(-1).id,'quick-one');assert.equal(h.refreshes.length,1);assert.equal(h.requests.length,0);h.unmount();
});
test('known completion hides obsolete stop control and blocks new paid analysis',()=>{
 const h=harness();h.funded();h.render();h.terminal();const tree=h.render();
 assert.equal(nodes(tree).filter(n=>n.type==='button'&&text(n)==='停止快析').length,0);
 const button=nodes(tree).find(n=>n.type==='button'&&text(n)==='快析结果读取中…');assert.ok(button);assert.equal(button.props.disabled,true);assert.equal(h.requests.length,0);h.unmount();
});
test('another full report does not release pending report or inherit its status',()=>{
 const h=harness();h.render();h.terminal();h.render();h.unrelated();const tree=h.render();
 assert.match(text(tree),/快析已完成.*正在读取报告/);assert.equal(h.tracked.at(-1).id,'quick-one');
 const heading=nodes(tree).find(n=>n.type==='h3');assert.equal(text(heading),'最近快速解析 · 失败');assert.equal(h.refreshes.length,1);h.unmount();
});
console.log(JSON.stringify({passed,failed}));if(failed)process.exitCode=1;
