// Actual token/timing component, no provider traffic or production records.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript'),React=ui('react'),jsx=ui('react/jsx-runtime'),{renderToStaticMarkup}=ui('react-dom/server');
let open=false;const paths=[];let payload={items:[],record_errors:0};
const mod={};const code=ts.transpileModule(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
vm.runInNewContext(code,{exports:mod,require:name=>name==='react'?{useState:()=>[open,next=>open=next]}:name==='react/jsx-runtime'?jsx:name==='../lib/api'?{useApi:(p,period)=>{paths.push({p,period});return {data:p?payload:null,error:''}},dateTime:v=>v||'—'}:(()=>{throw Error('Unexpected import '+name)})(),Number,JSON,Date,Math,console});
const render=r=>renderToStaticMarkup(React.createElement(mod.ModelTimingDetails,{record:r}));
for(const value of [undefined,null,true,false,-1,NaN,Infinity,'10',{}])assert.equal(mod.formatModelTiming(value),'—');
assert.equal(mod.formatModelTiming(0),'0 ms');assert.ok(mod.formatModelTiming(12.125).includes('12.125'));
assert.equal(mod.formatTokenCount(0),'0');for(const n of [false,-1,.5,NaN,'12'])assert.equal(mod.formatTokenCount(n),'—');
for(const purpose of ['constructor','__proto__',{toString:null}])assert.equal(mod.modelPurposeLabel(purpose),'其他用途');
const legacy=render({status:'ok',usage:{prompt_cache_hit_tokens:0}});assert.ok(legacy.includes('未记录计时')&&legacy.includes('保持未知'));assert.ok(!legacy.includes('早于分段'));
const record={status:'ok',timing_scope:'queue_to_response_before_accounting',usage:{prompt_cache_hit_tokens:8,prompt_cache_miss_tokens:4},timings:{queue_ms:0,reservation_ms:2,client_ms:1,response_headers_ms:20,response_body_ms:60,model_http_ms:80,response_parse_ms:1,total_ms:84,secret:'DO-NOT-RENDER'}};
const current=render(record);assert.ok(current.includes('20 ms')&&current.includes('60 ms')&&current.includes('0 ms'));assert.ok(current.includes('不是首token')&&current.includes('不含本行持久化与结算'));assert.ok(!current.includes('DO-NOT-RENDER'));
const bad=render({...record,timing_scope:'UNKNOWN-SCOPE-DO-NOT-ECHO',status:'cancelled',timings:{queue_ms:-1,response_body_ms:false}});assert.ok(bad.includes('异常或中止')&&bad.includes('未知')||bad.includes('不推断'));assert.ok(!bad.includes('UNKNOWN-SCOPE-DO-NOT-ECHO')&&!bad.includes('-1 ms'));
let tree=mod.default();assert.equal(paths.at(-1).p,null);assert.equal(paths.at(-1).period,60000);tree.props.onToggle({currentTarget:{open:true}});payload={items:[{id:'fixture',timestamp:'2026-10-23T00:00:00Z',purpose:'news_impact',model:'fixture-model',usage:{prompt_tokens:12,completion_tokens:3,total_tokens:15},...record}],record_errors:1};tree=mod.default();assert.equal(paths.at(-1).p,'/llm-usage');const html=renderToStaticMarkup(tree);assert.ok(html.includes('事件快析')&&html.includes('fixture-model')&&html.includes('耗时'));assert.ok(html.includes('记录未能写入'));
tree.props.onToggle({currentTarget:{open:false}});mod.default();assert.equal(paths.at(-1).p,null,'Closed panel has no subscription');
console.log('PASS actual TSX: existing token table/manual polling, timing whitelist/scopes/unknown/zero, safe purpose and counters, no API mutations.');
