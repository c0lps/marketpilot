// Exercise finance semantics and render the real experiment components; no network or model calls.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createRequire}=require('node:module'),requireUI=createRequire(path.resolve('frontend/package.json'));
const ts=requireUI('typescript'),React=requireUI('react'),{renderToStaticMarkup}=requireUI('react-dom/server');
function load(file,resolve=requireUI){const exports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports,require:resolve,console,Number,Date,Set,Map,JSON});return exports}
const lib=load('frontend/src/lib/experiments.ts'),plain=x=>JSON.parse(JSON.stringify(x));
const base={codes:['NVDA.US'],start_date:'2024-01-01',end_date:'2025-01-01',interval:'1D',initial_cash:100000,currency:'USD',commission:0,slippage:0,source:'yfinance',adjustment:'adjusted',data_sha256:'data-v1',engine:'daily',position_adjustment:'hold'};
const raw={run_id:'run-a',config:base,metrics:{annual_return:.1,sharpe:0,max_drawdown:-.2,win_rate:null},code_sha256:'a'.repeat(64),walk_forward:{windows:[{},{}]},artifact:'/private/local/path',api_key:'fixture-secret'};
const rows=lib.normalizeExperiments({data:[null,{},raw,{...raw}, {...raw,run_id:'../bad'}, {...raw,run_id:'run-b',config:{...base,codes:['MSFT']},metrics:{sharpe:2}}]});
assert.equal(rows.length,2);assert.deepEqual(plain(rows[0].codes),['NVDA']);
for(const v of [null,undefined,true,[],{},'', ' ',NaN,Infinity,'NaN','0x10'])assert.equal(lib.finiteNumber(v),null);
assert.equal(lib.metricText('annual_return',null),'—');assert.equal(lib.metricText('sharpe',0),'0');assert.equal(lib.metricText('annual_return',-.1),'-10.00%');
assert.equal(lib.metricText('annual_return',1e308),'—');
assert.equal(lib.normalizeExperiments([{...raw,config:{...base,start_date:'2024-02-31'}}])[0].config.start_date,null);
const equal=lib.normalizeExperiments([raw,{...raw,run_id:'run-c',code_sha256:'b'.repeat(64)}]);
assert.equal(lib.comparisonBasis(equal).state,'aligned'); // differing strategy code is expected, never an input mismatch
const incomplete=lib.normalizeExperiments([raw,{...raw,run_id:'run-c',config:{...base,slippage:null}}]);
assert.equal(lib.comparisonBasis(incomplete).state,'incomplete');assert(lib.comparisonBasis(incomplete).missing.includes('滑点'));
assert(lib.comparisonBasis(rows).differences.includes('标的组合'));
const otherPeriod=lib.normalizeExperiments([raw,{...raw,run_id:'run-c',config:{...base,end_date:'2026-01-01'}}]);
assert(lib.comparisonBasis(otherPeriod).differences.includes('截止日期'));
assert.equal(lib.selectExperiments(rows,'','NVDA','all','source').length,1);
assert.equal(lib.selectExperiments(rows,'run-b','all','all','source')[0].id,'run-b');
assert.equal(lib.selectExperiments(rows,'','all','folds','source').length,2);
assert.equal(lib.selectExperiments(rows,'','all','all','sharpe')[0].id,'run-b');assert.equal(rows[0].id,'run-a');
const missing=lib.normalizeExperiments([{run_id:'no-metrics'},{run_id:'zero',metrics:{sharpe:0}}]);
assert.equal(lib.selectExperiments(missing,'','all','all','sharpe')[1].id,'no-metrics');
const curve=lib.normalizedEquity([{date:'2024-01-02',equity:'110'},{date:'2024-01-01',equity:'100'},{date:'2024-01-02',equity:'120'},{date:'bad',equity:50},{date:'2024-01-03',equity:null}]);
assert.deepEqual(plain(curve).map(x=>x.value),[100,120]);assert.equal(lib.normalizedEquity([{date:'2024-01-01',equity:0}]).length,0);
const exported=JSON.stringify(lib.comparisonExport(equal,lib.comparisonBasis(equal)));
assert(!exported.includes('/private')&&!exported.includes('fixture-secret'));assert(exported.includes('code_sha256'));
let payload={data:[raw],source:'fixture artifacts',retrieved_at:'2026-10-16T00:00:00Z'};
const resolve=name=>name.endsWith('.css')?{}:name==='../lib/experiments'?lib:name==='../lib/api'?{useApi:p=>({data:p==='/runs'?payload:null,error:''}),refreshApiPrefix:()=>{},dateTime:()=> '2026/10/16'}:name==='../lib/download'?{download:()=>{}}:name==='./ResearchPreflight'?{default:()=>null}:name==='../lib/FormFields'?{FormInput:p=>React.createElement('input',p),FormSelect:p=>React.createElement('select',p)}:requireUI(name);
const components=load('frontend/src/components/QuantResearchDesk.tsx',resolve);
let html=renderToStaticMarkup(React.createElement(components.ComparisonTable,{runs:missing}));assert(html.includes('—'));assert(!html.includes('NaN')&&!html.includes('Infinity'));
html=renderToStaticMarkup(React.createElement(components.default,{symbol:'NVDA',onConfigure:()=>{},onStock:()=>{}}));
assert(html.includes('run-a')&&html.includes('10.00%')&&html.includes('0.00%'));assert(html.includes('比较 run-a')); // zero commission preserved
payload={data:[],source:'unavailable'};html=renderToStaticMarkup(React.createElement(components.default,{symbol:'NVDA',onConfigure:()=>{},onStock:()=>{}}));
assert(html.includes('没有可读取的回测记录'));assert(!html.includes('run-a'));
console.log('PASS: experiment identities, missing/zero/finite values, input comparability, safe filtering/sorting, real equity normalization, export scope, and component rendering');
