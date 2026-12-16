// Render actual TSX with isolated source states; no server writes or model calls.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compile=file=>ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const readiness={};vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts'),{exports:readiness});

const evidencePreviewExports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:evidencePreviewExports,require:name=>name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
const event={event_id:'fixture',title:'Tesla source evidence',source_status:'partial',sources:[],first_seen_at:new Date().toISOString(),published_at:null,backfill:true};
let source={id:'fixture',name:'Fixture',status:'partial',last_success:new Date().toISOString(),invalid_entries:2};
const data={ticker:'TSLA',events:[event],sources:[source],collection:{status:'partial',enabled_sources:1},limitations:[],quick_reports:[],deep_reports:[]};
const hooks={useState:v=>[v,()=>{}],useRef:v=>({current:v}),useEffect:()=>{}};
const api={dateTime:()=> 'fixture date',useApi:key=>({data:key==='/llm-budget'?{configured:false}:key?.startsWith('/intelligence/')?data:null}),api:()=>{throw Error('render must not mutate')},refreshApiPrefix:()=>{}};
const output={};vm.runInNewContext(compile('frontend/src/components/NewsIntelligence.tsx'),{exports:output,require:name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/llmReadiness'?readiness:name==='./EvidencePreview'?evidencePreviewExports:name==='../lib/quickProgress'?{useQuickProgress:()=>({data:null,error:'',revision:'',done:false})}:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
const text=node=>Array.isArray(node)?node.map(text).join(''):node&&typeof node==='object'?text(node.props?.children):typeof node==='string'||typeof node==='number'?String(node):'';
const render=()=>text(output.default({symbol:'TSLA',mode:'news',onMode(){},onBacktest(){}}));
let result=render();assert.match(result,/1 \/ 1 个源可用/);assert.match(result,/部分条目可用/);assert.match(result,/2 条格式异常已跳过/);assert.match(result,/来源部分可用/);assert.match(result,/发布 未提供/);assert.doesNotMatch(result,/来源待恢复/);
source.status='unavailable';event.source_status='unavailable';result=render();assert.match(result,/0 \/ 1 个源可用/);assert.match(result,/暂不可用/);assert.match(result,/来源待恢复/);
source.status='stale';source.error='collection_queue_timeout';event.source_status='stale';result=render();
assert.match(result,/状态已过期/);assert.match(result,/采集排队超时，尚未请求来源，等待下一轮采集/);assert.doesNotMatch(result,/collection_queue_timeout/);
console.log('actual TSX: partial counts, invalid rows, missing publication, unavailable and deferred-source message passed');
