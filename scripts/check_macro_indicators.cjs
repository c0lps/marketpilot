// Render the real TSX component: source notices must survive successful/stale fallbacks.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module');
const requireUI=createRequire(path.resolve('frontend/package.json'));
const ts=requireUI('typescript'),React=requireUI('react'),{renderToStaticMarkup}=requireUI('react-dom/server');
const code=ts.transpileModule(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const context={exports:{},require:requireUI,Number};vm.runInNewContext(code,context);
const diagnostic={provider:'Yahoo Finance',code:'rate_limited',message:'来源限流，正在退避',retry_after_seconds:60};
const daily={id:'term',label:'VIX / VIX3M',unit:'倍',value:.85,change:-.03,status:'ok',source:'Cboe official daily closes',timestamp:null,as_of:'2026-10-02',observation_basis:'daily_close',fallback:{from:'Yahoo Finance',reason:'rate_limited'},diagnostics:[diagnostic]};
function render(items){return renderToStaticMarkup(React.createElement(context.exports.SentimentCards,{value:{data:{items}},error:''}))}
let html=render([daily]);assert.match(html,/0\.850/);assert.match(html,/2026-10-02 日收盘/);assert.match(html,/Cboe official daily closes/);assert.match(html,/精确成交时点未提供/);assert.match(html,/退避 60 秒/);
html=render([{...daily,status:'stale'}]);assert.match(html,/过期缓存/);assert.match(html,/来源限流退避/);
html=render([{id:'vix',label:'VIX',unit:'点',value:null,status:'unavailable',diagnostics:[diagnostic]}]);assert.match(html,/来源限流退避/);assert.match(html,/—/);assert.doesNotMatch(html,/>0\.00/);
html=render([{id:'vix',label:'VIX',unit:'点',value:null,status:'unavailable',diagnostics:[{provider:'Yahoo',code:'symbol_missing',message:'来源未提供该代码'}]}]);assert.match(html,/来源未提供该代码/);
html=render([{...daily,value:Infinity,change:NaN}]);assert.doesNotMatch(html,/Infinity|NaN/);
console.log('PASS: real indicator render, date-only source, fallback/backoff notice, stale provenance, missing symbols, non-finite values');
