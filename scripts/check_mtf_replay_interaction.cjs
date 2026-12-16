// Run actual TSX handlers with controlled timers and delayed API packets.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
function harness(){
 const state=[],deps=[],cleanups=[],timers=new Map(),listeners=new Map();let slot=0,next=0,effects=[],dirty=false;
 const document={hidden:false,querySelector:()=>null,addEventListener:(name,fn)=>listeners.set(name,fn),removeEventListener:name=>listeners.delete(name)};
 const hooks={useState(initial){const i=slot++;if(!(i in state))state[i]=typeof initial==='function'?initial():initial;return[state[i],v=>{const n=typeof v==='function'?v(state[i]):v;if(!Object.is(n,state[i])){state[i]=n;dirty=true}}]},useRef(initial){const i=slot++;return state[i]||(state[i]={current:initial})},useEffect(fn,values){const i=slot++;if(!deps[i]||values.some((v,j)=>v!==deps[i][j])){deps[i]=values;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn()})}}};
 function load(file,modules){const output={};vm.runInNewContext(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:output,require:n=>n==='react'?hooks:modules[n]||ui(n),document,console,Date,JSON,Math,Number,setTimeout(fn,ms){const id=++next;timers.set(id,{fn,ms});return id},clearTimeout:id=>timers.delete(id)});return output}
 function render(Component,props){let tree,turns=0;do{dirty=false;slot=0;tree=Component(props);const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<10,'render loop')}while(dirty);return tree}
 return {load,render,timers,hide(){document.hidden=true;listeners.get('visibilitychange')?.()},unmount(){cleanups.forEach(fn=>fn?.())},flush(){const jobs=[...timers.values()];timers.clear();jobs.forEach(t=>t.fn())}};
}
function nodes(tree){return Array.isArray(tree)?tree.flatMap(nodes):tree&&typeof tree==='object'?[tree,...nodes(tree.props?.children)]:[]}
function text(tree){return Array.isArray(tree)?tree.map(text).join(''):tree&&typeof tree==='object'?text(tree.props?.children):tree==null?'':String(tree)}
const h=harness(),commits=[],api={dateTime:v=>'T'+v};
const Slider=h.load('frontend/src/components/MTFReplaySlider.tsx',{'../lib/FormFields':{FormInput:'input'},'../lib/api':api}).default;
let props={timeline:Array.from({length:40},(_,i)=>i*300),index:0,onCommit:v=>commits.push(v),onScrub(){}};
const renderSlider=()=>h.render(Slider,props),input=()=>nodes(renderSlider()).find(n=>n.type==='input');
for(let i=1;i<=20;i++)input().props.onChange({target:{value:String(i)}});
assert.equal(commits.length,0);assert.equal(h.timers.size,1);assert.equal(input().props.value,20);
input().props.onPointerUp();assert.deepEqual(commits,[6000]);assert.equal(h.timers.size,0);
input().props.onBlur();assert.equal(commits.length,1,'release+blur must not duplicate requests');
props={...props,index:20};renderSlider();input().props.onChange({target:{value:'21'}});h.flush();assert.deepEqual(commits,[6000,6300]);
props={...props,index:21};renderSlider();input().props.onChange({target:{value:'22'}});input().props.onKeyUp();assert.equal(commits.at(-1),6600);
input().props.onChange({target:{value:'23'}});props={...props,index:10};renderSlider();h.flush();assert.equal(commits.length,3,'external navigation cancels an old draft');
input().props.onChange({target:{value:'24'}});h.hide();h.flush();assert.equal(commits.length,3,'hidden tabs must not commit a draft');
input().props.onChange({target:{value:'25'}});h.unmount();h.flush();assert.equal(commits.length,3,'context switch/unmount cancels timer');

const p=harness(),SliderTag=()=>null,BacktestTag=()=>null;let response,requested=[];
const helpers=p.load('frontend/src/lib/mtfContext.ts',{});
const Parent=p.load('frontend/src/components/MultiTimeframeStudy.tsx',{'lightweight-charts':{},'../lib/api':{...api,money:v=>v,useApi:key=>{requested.push(key);return response}},'../lib/FormFields':{FormSelect:'select'},'./MTFReplaySlider':{default:SliderTag},'./MTFBacktest':{default:BacktestTag},'../lib/mtfContext':helpers,'../lib/mtfSync':{}}).default;
const packet={ticker:'TSLA',requested_as_of:null,as_of:1200,status:'ok',timeline:[300,600,900,1200],frames:[{interval:'5m'},{interval:'15m'}],signals:[],signals_count:0,conditions:{},limitations:[]};
response={data:packet,error:''};let tree=p.render(Parent,{symbol:'TSLA'});
nodes(tree).find(n=>n.type===SliderTag).props.onCommit(600);
response={data:null,error:''};tree=p.render(Parent,{symbol:'TSLA'});
assert.ok(nodes(tree).some(n=>n.type===SliderTag),'slider stays mounted during a delayed request');
assert.ok(nodes(tree).some(n=>n.type?.name==='StudyCharts'&&n.props.frames===packet.frames),'keep the exact previous chart objects');
assert.match(text(tree),/图表与条件仍显示 T1200000/);
assert.equal(tree.props['aria-busy'],true);assert.match(requested.at(-1),/as_of=600$/);
response={data:{...packet,requested_as_of:900,as_of:900},error:''};tree=p.render(Parent,{symbol:'TSLA'});
assert.equal(nodes(tree).some(n=>n.type?.name==='StudyCharts'),false,'wrong cutoff cannot enter the current chart');
response={data:null,error:'fixture rejection'};tree=p.render(Parent,{symbol:'TSLA'});
assert.equal(nodes(tree).some(n=>n.type?.name==='StudyCharts'),false,'errors stop the chart instead of silently keeping stale data');
response={data:null,error:''};tree=p.render(Parent,{symbol:'AAPL'});
assert.equal(nodes(tree).some(n=>n.type?.name==='StudyCharts'),false,'no cross-stock carryover');
response={data:{...packet,requested_as_of:600,as_of:600},error:''};tree=p.render(Parent,{symbol:'TSLA'});
nodes(tree).find(n=>n.type===BacktestTag).props.onLocate('saved-id',600);
response={data:null,error:''};tree=p.render(Parent,{symbol:'TSLA'});
assert.equal(nodes(tree).some(n=>n.type?.name==='StudyCharts'),false,'no live chart carryover into a saved report');
assert.match(requested.at(-1),/multi-timeframe-backtest\/saved-id\/study\?as_of=600$/);
p.unmount();
console.log('PASS: 20 slider inputs -> 1 final commit; settle/release/keyboard, hidden/unmount/external-navigation cancellation; pending chart retention with honest time, cutoff/error/stock/snapshot isolation');
