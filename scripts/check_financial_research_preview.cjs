// Actual TSX and pure validators, controlled hooks/API; no network or models.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const React=ui('react'),jsx=ui('react/jsx-runtime'),{renderToStaticMarkup}=ui('react-dom/server');
const fixture=JSON.parse(fs.readFileSync('scripts/fixtures/financial-research-preview.json','utf8'));
const clone=x=>JSON.parse(JSON.stringify(x));
function load(file,imports={}){
 const exports={};const code=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 vm.runInNewContext(code,{exports,require:name=>{if(name in imports)return imports[name];if(name.endsWith('.css'))return {};throw Error('Unexpected import '+name)},console,AbortController,DOMException,Date,Number,JSON,Math,setTimeout,clearTimeout});return exports;
}
let active=null;
const hooks={
 useState(initial){const h=active,i=h.cursor++;if(!(i in h.slots))h.slots[i]=typeof initial==='function'?initial():initial;return [h.slots[i],next=>{if(h.unmounted)h.postUnmountUpdates++;h.slots[i]=typeof next==='function'?next(h.slots[i]):next}]},
 useRef(initial){const h=active,i=h.cursor++;if(!(i in h.slots))h.slots[i]={current:initial};return h.slots[i]},
 useEffect(fn,deps){const h=active,i=h.cursor++,old=h.effects[i];if(!old||!deps||deps.some((x,k)=>x!==old.deps[k]))h.scheduled.push({i,fn,deps});},
};hooks.useLayoutEffect=hooks.useEffect;
hooks.useMemo=(fn,deps)=>{const h=active,i=h.cursor++,old=h.slots[i];if(!old||deps.some((x,k)=>x!==old.deps[k]))h.slots[i]={deps,value:fn()};return h.slots[i].value};hooks.useCallback=(fn,deps)=>hooks.useMemo(()=>fn,deps);
const calls=[];
function api(p,body,method,options){return new Promise((resolve,reject)=>calls.push({path:p,body,method,options,resolve,reject}))}
const lib=load('frontend/src/lib/financialResearchPreview.ts');
const Preview=load('frontend/src/components/FinancialResearchPreview.tsx',{'react':hooks,'react/jsx-runtime':jsx,'../lib/api':{api,dateTime:v=>v||'—'},'../lib/financialResearchPreview':lib}).default;
function harness(symbol='AAPL'){
 const h={unmounted:false,postUnmountUpdates:0,slots:[],effects:[],scheduled:[],cursor:0,props:{symbol},render(effects=true){h.cursor=0;h.scheduled=[];active=h;const tree=Preview(h.props);active=null;if(effects){for(const e of h.scheduled){h.effects[e.i]?.cleanup?.();h.effects[e.i]={deps:e.deps,cleanup:e.fn()}}}return tree},unmount(){h.unmounted=true;for(const e of h.effects)e?.cleanup?.()}};return h;
}
function nodes(tree,predicate,out=[]){if(Array.isArray(tree)){tree.forEach(t=>nodes(t,predicate,out));return out}if(!tree||typeof tree!=='object')return out;if(predicate(tree))out.push(tree);if(typeof tree.type==='function'&&tree.type!==Preview)nodes(tree.type(tree.props),predicate,out);else nodes(tree.props?.children,predicate,out);return out}
function text(tree){if(tree===null||tree===undefined||typeof tree==='boolean')return '';if(typeof tree==='string'||typeof tree==='number')return String(tree);if(Array.isArray(tree))return tree.map(text).join('');if(typeof tree.type==='function'&&tree.type!==Preview)return text(tree.type(tree.props));return text(tree.props?.children)}
function button(tree,label){const n=nodes(tree,n=>n.type==='button'&&text(n)===label)[0];assert.ok(n,'Button missing: '+label);return n}
function html(tree){return renderToStaticMarkup(tree)}
const validate=lib.validateFinancialResearchReceipt;
function etf(){const r=clone(fixture);r.ticker=r.data.ticker='TSLL';r.status='not_applicable';r.retrieved_at=null;r.source_dataset_hash=null;r.data.company_symbol=null;r.data.instrument_type='etf';r.data.applicability='not_applicable';r.data.amount_currency=r.data.quote_currency=null;r.data.source_url=null;r.data.underlying_company='TSLA';r.data.underlying_lookup='not_performed';delete r.data.quality;for(const k of ['FY','FQ']){r.data.periods[k].rows=[];r.data.periods[k].available=false;r.selection[k].source_row_count=r.selection[k].selected_row_count=0}return r}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
async function main(){
 assert.equal(validate(fixture,'AAPL').ok,true,'Canonical fixture must validate');
 assert.equal(validate(etf(),'TSLL').ok,true,'ETF empty scope must validate');
 assert.equal(lib.financialResearchMessage('constructor'),lib.financialResearchMessage('unavailable'),'Unknown codes must not use Object prototype members');
 const badDate=clone(fixture);badDate.prepared_at='2026-02-30T02:00:00Z';assert.equal(validate(badDate,'AAPL').ok,false,'Invalid calendar day must not roll forward');
 assert.equal(lib.formatFinancialResearchAmount(null),'—');assert.equal(lib.formatFinancialResearchAmount(0),'0');assert.equal(lib.formatFinancialResearchAmount(-1000),'-1,000');
 assert.equal(lib.formatFinancialResearchAmount(1e-25),'1e-25');assert.equal(lib.formatFinancialResearchAmount(-1e-25),'-1e-25');
 for(const value of [1.234567e-19,-1.234567e-19,5e-324,0.30000000000000004,123456789.12345679])assert.equal(Number(lib.formatFinancialResearchAmount(value).replaceAll(',','')),value);
 for(const value of [undefined,NaN,Infinity,true,'100'])assert.equal(lib.formatFinancialResearchAmount(value),'—');
 const mutations=[r=>r.ticker='MSFT',r=>r.read_only=false,r=>r.llm_calls=true,r=>r.task_started=true,r=>r.cache_may_update=false,r=>r.data.company_symbol='NASDAQ:MSFT',r=>r.data.source_url='https://example.com/',r=>r.data.periods.FY.rows[0].values.net_income=true,r=>r.data.periods.FY.rows[0].values.net_income=Infinity,r=>r.data.amount_currency=null,r=>r.data.eligibility.valuation=true,r=>r.data.quality.available_cells=54,r=>r.selection.FY.selected_row_count=1,r=>r.data.periods.FY.rows.reverse(),r=>r.data.periods.FY.rows[0].source_period_anchor='2024-02-30',r=>r.source_dataset_hash='short',r=>r.selection_hash=null,r=>r.prepared_at='2026-10-23T02:00:00',r=>r.data.metrics[0].label='<script>bad</script>'];
 for(const mutate of mutations){const r=clone(fixture);mutate(r);assert.equal(validate(r,'AAPL').ok,false,'Malformed receipt must be rejected: '+mutate)}
 let h=harness(),tree=h.render();assert.equal(calls.length,0,'Mount must not read financial provider');
 const read=button(tree,'核对财务参考（不调用模型）').props.onClick;const pending=read(),duplicate=read();assert.equal(calls.length,1,'Busy ref admits exactly one GET');
 tree=h.render();assert.equal(calls[0].path,'/research-financial-context/AAPL');assert.equal(calls[0].body,undefined);assert.equal(calls[0].method,'GET');assert.ok(calls[0].options.signal);assert.equal(button(tree,'正在核对财务参考…').props.disabled,true);
 calls[0].resolve(clone(fixture));await Promise.all([pending,duplicate]);await flush();tree=h.render();let markup=html(tree);assert.ok(markup.includes('USD')&&markup.includes('EUR')&&markup.includes('FY'));assert.ok(markup.includes('-1,000')&&markup.includes('—')&&markup.includes('>0<'));assert.ok(!markup.includes(' 万')&&!markup.includes(' 亿'));
 const before=calls.length;const fq=nodes(tree,n=>n.type==='button'&&text(n).includes('FQ'))[0];assert.ok(fq);fq.props.onClick();tree=h.render();assert.equal(calls.length,before,'Local period switch must not fetch');assert.ok(html(tree).includes('2025-Q4'));assert.ok(nodes(tree,n=>n.type==='th'&&n.props.scope==='row').every(n=>n.props.style?.position==='sticky'&&n.props.style?.left===0));h.unmount();
 // A late response must never populate another stock, including its first render.
 h=harness();tree=h.render();const old=button(tree,'核对财务参考（不调用模型）').props.onClick();const late=calls.at(-1);h.props={symbol:'MSFT'};tree=h.render(false);assert.ok(!text(tree).includes('NASDAQ:AAPL'));h.render();assert.equal(late.options.signal.aborted,true);late.resolve(clone(fixture));await old;await flush();assert.ok(!html(h.render()).includes('NASDAQ:AAPL'));h.unmount();
 h=harness();tree=h.render();const dying=button(tree,'核对财务参考（不调用模型）').props.onClick();const dead=calls.at(-1);h.unmount();assert.equal(dead.options.signal.aborted,true);dead.resolve(clone(fixture));await dying;await flush();assert.equal(h.postUnmountUpdates,0,'No state updates after unmount');
 h=harness('TSLL');tree=h.render();const p=button(tree,'核对财务参考（不调用模型）').props.onClick();calls.at(-1).resolve(etf());await p;await flush();tree=h.render();assert.ok(text(tree).includes('未代查')||text(tree).includes('未自动'));assert.equal(nodes(tree,n=>n.type==='table').length,0);h.unmount();
 // Profile loss must immediately hide a receipt, abort ownership, and allow a later explicit retry.
 h=harness();tree=h.render();button(tree,'核对财务参考（不调用模型）').props.onClick();const profileCall=calls.at(-1);h.props={symbol:'AAPL',researchProfile:'general'};assert.equal(h.render(false),null);h.render();assert.equal(profileCall.options.signal.aborted,true);profileCall.resolve(clone(fixture));await flush();assert.equal(h.render(),null);h.props={symbol:'AAPL',researchProfile:'financial'};tree=h.render();assert.equal(button(tree,'核对财务参考（不调用模型）').props.disabled,false);h.unmount();
 // Unavailable/read failure remain fee-free and retryable; stale retains the original time.
 h=harness();tree=h.render();button(tree,'核对财务参考（不调用模型）').props.onClick();calls.at(-1).reject(Error('must-not-echo-secret'));await flush();tree=h.render();assert.ok(!html(tree).includes('must-not-echo-secret'));assert.equal(button(tree,'核对财务参考（不调用模型）').props.disabled,false);
 button(tree,'核对财务参考（不调用模型）').props.onClick();const failed={ticker:'AAPL',read_only:true,llm_calls:false,task_started:false,cache_may_update:true,status:'unavailable',source:fixture.source,retrieved_at:null,prepared_at:fixture.prepared_at,timestamp:null,source_dataset_hash:null,code:'timeout'};calls.at(-1).resolve(failed);await flush();tree=h.render();assert.ok(text(tree).includes('超时'));assert.equal(nodes(tree,n=>n.type==='table').length,0);
 button(tree,'核对财务参考（不调用模型）').props.onClick();const stale=clone(fixture);stale.status='stale';calls.at(-1).resolve(stale);await flush();tree=h.render();assert.ok(text(tree).includes('过期缓存'));const dates=nodes(tree,n=>n.type==='time').map(n=>n.props.dateTime);assert.ok(dates.includes(fixture.retrieved_at)&&dates.includes(fixture.prepared_at));h.unmount();
 // Parent integration is independent of local preflight readiness and keyed to symbol.
 let preflight={data:null,error:''};const Parent=load('frontend/src/components/ResearchPreflight.tsx',{'react/jsx-runtime':jsx,'../lib/api':{useApi:()=>preflight},'./FinancialResearchPreview':{default:Preview}}).default;
 for(const state of [{data:null,error:''},{data:null,error:'synthetic local metadata failure'},{data:{identity:{asset_type:'company'},plan:[],evidence_required:[],cost:{status:'unknown'}},error:''}]){preflight=state;const child=nodes(Parent({symbol:'AAPL',researchProfile:'financial'}),n=>n.type===Preview);assert.equal(child.length,1);assert.equal(child[0].key,'AAPL');assert.equal(nodes(Parent({symbol:'AAPL',researchProfile:'general'}),n=>n.type===Preview).length,0)}
 assert.ok(calls.every(c=>c.body===undefined&&c.method==='GET'),'No mutations or model calls');
 const manifest=JSON.parse(fs.readFileSync('workers/tradingview-history/financial_fields.json','utf8')).metrics;assert.deepEqual(JSON.parse(JSON.stringify(lib.FINANCIAL_RESEARCH_METRICS)),manifest.map(({id,label,statement,kind})=>({id,label,statement,kind})));
 console.log('PASS actual TSX: explicit free GET, validator identity/units/counts, zero/null/raw amounts, local tabs, duplicate/stale/unmount/ETF guards.');
}
main().catch(e=>{console.error(e);process.exitCode=1});
