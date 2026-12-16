// Execute the actual recovery button with no events, budget or model access.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const state=[],calls=[],refreshes=[];let slot=0,resolve;
const hooks={useState(value){const i=slot++;if(!(i in state))state[i]=value;return[state[i],v=>state[i]=typeof v==='function'?v(state[i]):v]},useRef(value){const i=slot++;return state[i]||(state[i]={current:value})},useEffect(){}};
const quick={id:'local-result',status:'completed',persistence_status:'pending',persistence_note:'结果尚未完成存储，已保留恢复副本。',result:{summary:'fixture',facts:[],scenarios:[],limitations:[]}};
const data={events:[],sources:[],quick_reports:[quick],deep_reports:[],limitations:[]};
const api={useApi:key=>({data:key==='/intelligence/TSLA'?data:null,error:''}),dateTime:()=> 'fixture',refreshApiPrefix:key=>refreshes.push(key),api:(...args)=>{calls.push(args);return new Promise(done=>resolve=done)}};
const exportsObject={};
const evidencePreviewExports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:evidencePreviewExports,require:name=>name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
const readiness={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/lib/llmReadiness.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{exports:readiness});
vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:exportsObject,require:name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/llmReadiness'?readiness:name==='./EvidencePreview'?evidencePreviewExports:name==='../lib/quickProgress'?{useQuickProgress:()=>({data:null,error:'',revision:'',done:false})}:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
const render=()=>{slot=0;return exportsObject.default({symbol:'TSLA',mode:'news',onMode(){},onBacktest(){}})};
function nodes(tree){return Array.isArray(tree)?tree.flatMap(nodes):tree&&typeof tree==='object'?[tree,...nodes(tree.props?.children)]:[]}
const button=tree=>nodes(tree).find(n=>n.type==='button'&&n.props.children==='重试保存结果');
(async()=>{
 let tree=render();assert.equal(button(tree).props.disabled,false,'storage retry needs no new events/model budget');
 const pending=button(tree).props.onClick();tree=render();assert.equal(button(tree).props.disabled,true);
 assert.equal(calls.length,1);assert.equal(calls[0][0],'/intelligence-job/local-result/save');
 resolve({id:'local-result',ticker:'TSLA',persistence_status:'saved'});await pending;
 assert.deepEqual(refreshes,['/intelligence/TSLA']);tree=render();
 assert.ok(nodes(tree).some(n=>n.props?.children==='结果已保存，未调用模型。'));
 assert.equal(calls.some(c=>c[0].endsWith('/quick')),false);
 console.log('PASS: real save button targets storage-only endpoint, stays available without news/model budget, blocks duplicate clicks and reports saved without inference');
})().catch(error=>{console.error(error);process.exitCode=1});
