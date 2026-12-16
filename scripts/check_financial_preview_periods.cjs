// Reuse the actual preview/validator harness; no provider, model or storage I/O.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const prefix=fs.readFileSync('scripts/check_financial_research_preview.cjs','utf8').split('async function main(){')[0];
const h=vm.runInNewContext(prefix+'({validate,lib,harness,calls,fixture,clone,etf,text,html,button,flush,nodes})',{require,console,process,AbortController,DOMException,setTimeout,clearTimeout,setImmediate});
const warnings=()=>({scope:'full_source_snapshot',issues:[{period:'FY',code:'period_label_repeated',message:'FY 来源全快照的历史标签重复，可能是修订或过渡期间，原值保留，归属需核对。'}]});
const fixture=()=>{const r=h.clone(h.fixture);r.status='partial';r.data.source_period_issues=warnings();return r};
const cases=[],results=[];const test=(name,fn)=>cases.push({name,fn});
test('valid full-source warning survives normalization unchanged',()=>{const raw=fixture(),out=h.validate(raw,'AAPL');assert.equal(out.ok,true);assert.equal(JSON.stringify(out.receipt.data.source_period_issues),JSON.stringify(raw.data.source_period_issues));assert.equal(JSON.stringify(out.receipt.data.quality),JSON.stringify(raw.data.quality))});
test('normalized warnings do not alias input objects',()=>{const raw=fixture(),before=JSON.stringify(raw),out=h.validate(raw,'AAPL');assert.ok(out.receipt.data.source_period_issues);assert.equal(JSON.stringify(raw),before);raw.data.source_period_issues.issues[0].message='changed';assert.ok(out.receipt.data.source_period_issues.issues[0].message!=='changed')});
test('legacy clean receipt remains byte-equivalent after validation',()=>{const raw=h.clone(h.fixture),out=h.validate(raw,'AAPL');assert.equal(out.ok,true);assert.ok(!Object.hasOwn(out.receipt.data,'source_period_issues'))});
test('stale warnings preserve the original source time and eligibility',()=>{const raw=fixture();raw.status='stale';const out=h.validate(raw,'AAPL');assert.equal(out.ok,true);assert.ok(out.receipt.data.source_period_issues);assert.equal(out.receipt.status,'stale');assert.equal(out.receipt.retrieved_at,raw.retrieved_at);assert.equal(JSON.stringify(out.receipt.data.eligibility),JSON.stringify(raw.data.eligibility))});
const malformed=[
 ['wrong scope',r=>r.data.source_period_issues.scope='selected_rows_only'],
 ['empty warnings',r=>r.data.source_period_issues.issues=[]],
 ['too many warnings',r=>r.data.source_period_issues.issues=Array.from({length:5},()=>warnings().issues[0])],
 ['unknown period',r=>r.data.source_period_issues.issues[0].period='TTM'],
 ['unknown code',r=>r.data.source_period_issues.issues[0].code='BUY_SIGNAL'],
 ['prototype code',r=>r.data.source_period_issues.issues[0].code='constructor'],
 ['empty message',r=>r.data.source_period_issues.issues[0].message='  '],
 ['long message',r=>r.data.source_period_issues.issues[0].message='x'.repeat(1025)],
 ['nontext message',r=>r.data.source_period_issues.issues[0].message=42],
 ['control characters',r=>r.data.source_period_issues.issues[0].message='FY\u0000 bad'],
 ['duplicate period-code',r=>r.data.source_period_issues.issues.push({...r.data.source_period_issues.issues[0]})],
 ['ok contradicts ambiguity',r=>r.status='ok'],
 ['null block',r=>r.data.source_period_issues=null],
];
for(const [name,mutate] of malformed)test('invalid '+name+' is rejected without raw echo',()=>{const raw=fixture();mutate(raw);const out=h.validate(raw,'AAPL');assert.equal(out.ok,false);assert.ok(!out.message.includes('BUY_SIGNAL')&&!out.message.includes('FY\u0000 bad'))});
test('ETF receipt cannot inherit a company-period warning',()=>{const raw=h.etf();raw.data.source_period_issues=warnings();assert.equal(h.validate(raw,'TSLL').ok,false)});
test('four distinct FY/FQ warnings remain separate',()=>{const raw=fixture();raw.data.source_period_issues.issues=['FY','FQ'].flatMap(period=>['period_label_order','period_label_repeated'].map(code=>({period,code,message:period+' 来源期间归属需核对'})));const out=h.validate(raw,'AAPL');assert.equal(out.ok,true);assert.equal(out.receipt.data.source_period_issues.issues.length,4)});
test('preview shows full-source warning separately from selected cell quality',async()=>{const ui=h.harness(),raw=fixture();const pending=h.button(ui.render(),'核对财务参考（不调用模型）').props.onClick();h.calls.at(-1).resolve(raw);await pending;await h.flush();const tree=ui.render(),text=h.text(tree);assert.ok(text.includes(raw.data.source_period_issues.issues[0].message));assert.ok(text.includes('来源全快照'));assert.ok(text.includes('本次选段质量'));assert.equal(h.calls.at(-1).method,'GET');assert.equal(h.calls.at(-1).body,undefined);ui.unmount()});
test('warning markup is rendered as text',async()=>{const ui=h.harness(),raw=fixture();raw.data.source_period_issues.issues[0].message='FY <img src=x onerror=alert(1)> 归属需核对';const pending=h.button(ui.render(),'核对财务参考（不调用模型）').props.onClick();h.calls.at(-1).resolve(raw);await pending;await h.flush();const markup=h.html(ui.render());assert.ok(markup.includes('&lt;img'));assert.ok(!markup.includes('<img src=x'));ui.unmount()});
test('real backend contract warning survives the client boundary',()=>{if(!process.env.FINANCIAL_PERIOD_BACKEND_FIXTURE)throw Error('Missing backend fixture');const raw=JSON.parse(fs.readFileSync(process.env.FINANCIAL_PERIOD_BACKEND_FIXTURE,'utf8')),out=h.validate(raw,raw.ticker);assert.equal(out.ok,true);assert.equal(JSON.stringify(out.receipt.data.source_period_issues),JSON.stringify(raw.data.source_period_issues));assert.equal(JSON.stringify(out.receipt.data.periods),JSON.stringify(raw.data.periods))});
(async()=>{for(const c of cases){let timer;try{await Promise.race([Promise.resolve().then(c.fn),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('scenario did not settle')),1000)})]);results.push({name:c.name,pass:true});console.log('PASS '+c.name)}catch(e){results.push({name:c.name,pass:false,error:e.message});console.error('FAIL '+c.name+': '+e.message)}finally{clearTimeout(timer)}}if(process.env.FINANCIAL_PERIOD_PREVIEW_REPORT)fs.writeFileSync(process.env.FINANCIAL_PERIOD_PREVIEW_REPORT,JSON.stringify(results,null,2));console.log(JSON.stringify({executed:results.length,passed:results.filter(x=>x.pass).length,failed:results.filter(x=>!x.pass).length}));if(results.length!==cases.length||results.some(x=>!x.pass))process.exitCode=1})().catch(e=>{console.error(e);process.exitCode=1});
