// Execute the real TSX handlers with deferred network responses; no network/model.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const state=[],effectDeps=[],cleanups=[];let cursor=0,pending=[];
const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=typeof initial==='function'?initial():initial;return[state[i],v=>state[i]=typeof v==='function'?v(state[i]):v]},useRef(initial){const i=cursor++;return state[i]||(state[i]={current:initial})},useEffect(fn,deps){const i=cursor++;if(!effectDeps[i]||deps.some((x,j)=>x!==effectDeps[i][j])){cleanups[i]?.();effectDeps[i]=deps;cleanups[i]=fn()}}};
const api={useApi:()=>({data:{items:[]},error:''}),api:(...args)=>new Promise(resolve=>pending.push({resolve,args})),refreshApiPrefix:()=>{},dateTime:()=> 'fixture',money:n=>n==null?'—':String(n)};
const exportsObject={};
vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:exportsObject,require:name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/FormFields'?{FormInput:'input',FormSelect:'select'}:ui(name),AbortController,console,Number,Math,Object,JSON});
let props={symbol:'TSLA',base:'5m',confirm:'15m',asOf:null,snapshotId:null,onLocate(){},onReportLoaded(){}};
const render=()=>{cursor=0;return exportsObject.default(props)};
function nodes(node){if(Array.isArray(node))return node.flatMap(nodes);if(!node||typeof node!=='object')return[];return[node,...nodes(node.props?.children)]}
const metric={closed_trades:0,ending_equity:100000,total_pnl:0,return_pct:0,win_rate_pct:null,profit_factor:null,average_r:null,max_drawdown_pct:0,commission_cost:0,slippage_cost:0,borrow_cost:0};
const segment={start:0,end:300,metrics:metric};
const late={id:'late-live-report',status:'completed',ticker:'TSLA',base:'5m',confirm:'15m',currency:'USD',parameters:{initial_cash:100000,commission_bps:5,slippage_bps:1,stop_atr:2,target_r:2,max_hold_bars:20,allow_short:false},result:{metrics:metric,trades:[],skipped:[],equity_curve:[]},validation:{train:segment,holdout:segment},zero_cost_comparison:{metrics:metric,note:'fixture'},limitations:[],source_evidence:[]};
(async()=>{
 let tree=render();nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});
 assert.equal(pending.length,1);
 props={...props,snapshotId:'frozen-report'};render();
 pending[0].resolve(late);await new Promise(resolve=>setImmediate(resolve));
 tree=render();
 assert.equal(nodes(tree).some(n=>n.props?.className==='mtf-backtest-result'),false,'late live result must not enter frozen context');
 const submit=nodes(tree).find(n=>n.type==='button'&&n.props.type==='submit');assert.equal(submit.props.disabled,true);
 nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});await new Promise(resolve=>setImmediate(resolve));
 assert.equal(pending.length,1,'keyboard/programmatic submit must also be gated while frozen');
 props={...props,snapshotId:null};render();tree=render();
 assert.equal(nodes(tree).find(n=>n.type==='button'&&n.props.type==='submit').props.disabled,false);
 console.log('PASS: deferred live responses rejected after freezing, frozen submit blocked, explicit exit restores execution');
})().catch(error=>{console.error(error);process.exitCode=1});
