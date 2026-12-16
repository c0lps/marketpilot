// Real-TSX checks for the free evidence-preview panel and its root wiring.
// Compiles the actual components with the local TypeScript/React install; mocks
// only the API module, so no server, model or network is touched.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compile=(file,jsx=true)=>ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:jsx?ts.JsxEmit.ReactJSX:undefined}}).outputText;
const previewSource=compile('frontend/src/components/EvidencePreview.tsx'),rootSource=compile('frontend/src/components/NewsIntelligence.tsx');
const readiness={};vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts',false),{exports:readiness});
const previewExports={};
vm.runInNewContext(previewSource,{exports:previewExports,require:name=>name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
const preview=previewExports.default,{previewContextRows,previewContextKey,previewEffectiveIds,previewCounts,previewTime,validatePreviewReceipt,pdfMetadataValid,validatePdfImportReceipt,pdfReadMessage,docxMetadataValid,validateDocxImportReceipt,docxReadMessage,docxCoverageText,passageSelectionValid,passageCoverageText,passageChars,PASSAGE_LIMIT_CHARS}=previewExports;
const React=ui('react'),{renderToStaticMarkup}=ui('react-dom/server');
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/evidence-preview.json'),'utf8'));

const iso=ms=>new Date(Date.now()+ms).toISOString();
function eventRows(n=8){return Array.from({length:n},(_,i)=>({event_id:'event-'+i,title:'Tesla event '+i,url:'https://example.com/'+i,source:'Synthetic source',source_id:'src-'+i,source_primary:i%2===0,user_material:i===0,content_hash:'hash-'+i,published_at:iso(-i*3600000),time_precision:'timestamp',first_seen_at:iso(-i*3600000+1000),verification:'媒体线索 · 待核实',matched_scope:'company',excerpt:'Summary '+i,sources:[],tracking:{}}))}
let events=eventRows();
const eventById=id=>events.find(e=>e.event_id===id);
function receiptFor(symbol,ids,overrides={}){
 const checks=ids.map(id=>{const e=eventById(id)||{event_id:id};const status=id.endsWith('0')?'available':id.endsWith('1')?'unavailable':id.endsWith('2')?'headline_only':'not_checked_limit';
  return {event_id:id,title:e.title,url:e.url,source:e.source,source_id:e.source_id,source_primary:!!e.source_primary,user_material:!!e.user_material,content_hash:e.content_hash,published_at:e.published_at,time_precision:e.time_precision,first_seen_at:e.first_seen_at,verification:e.verification,matched_scope:e.matched_scope,excerpt:e.excerpt,status,document:status==='available'?{event_id:id,url:e.url,title:e.title,retrieved_at:iso(-1000),origin:id.endsWith('0')?'user_excerpt':'fetched',input_content_hash:e.content_hash,passages:'Readable synthetic passage '+id,status:'available'}:status==='unavailable'?{event_id:id,url:e.url,status:'unavailable',code:'unsupported_pdf',document_code:'unsupported_pdf',passages:''}:null}});
 return {ticker:symbol,read_only:true,llm_calls:false,task_started:false,requested_event_ids:[...ids],selected_event_ids:[...ids],previewed_at:new Date().toISOString(),selection_mode:'explicit',limits:{max_events:6,max_documents:2,cache_may_update:true},checks,coverage:{events:ids.length},limitations:['fixture'],...overrides};
}
function harness(options={}){
 const state=[],deps=[],cleanups=[],calls=[],refreshes=[],modes=[],paths=[];let slot=0,effects=[],dirty=false;
 events=options.events||eventRows();
 const hooks={useState(value){const i=slot++;if(!(i in state))state[i]=value;return[state[i],v=>{const next=typeof v==='function'?v(state[i]):v;if(!Object.is(next,state[i])){state[i]=next;dirty=true}}]},useRef(value){const i=slot++;return state[i]||(state[i]={current:value})},useEffect(fn,values){const i=slot++;if(!deps[i]||values.some((v,j)=>v!==deps[i][j])){deps[i]=values;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn()})}}};
 const data={ticker:'TSLA',events,sources:[],limitations:[],quick_reports:[],deep_reports:[]};
 let props={symbol:'TSLA',mode:options.mode||'news',onMode:value=>modes.push(value),onBacktest(){}};
 let budget=options.budget===undefined?{configured:true,paused:false,needs_review:false,daily_limit:'1',remaining:'1'}:options.budget;
 const apiMock={dateTime:()=>'fixture',useApi:key=>{paths.push(key);return key==='/llm-budget'?{data:budget,error:''}:{error:'',data:key?.startsWith('/intelligence/')?{...data,ticker:props.symbol}:key?.startsWith('/tasks/')?{id:key.slice(7),ticker:props.symbol,status:'completed',evidence:[]}:null}},refreshApiPrefix:key=>refreshes.push(key),api:(pathname,body,method,options)=>new Promise((resolve,reject)=>calls.push({path:pathname,body,method,options,resolve,reject}))};
 const output={};
 vm.runInNewContext(rootSource,{exports:output,require:name=>name==='react'?hooks:name==='../lib/api'?apiMock:name==='../lib/llmReadiness'?readiness:name==='../lib/quickProgress'?{useQuickProgress:()=>({data:null,error:'',revision:'',done:false})}:name==='./EvidencePreview'?previewExports:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console,AbortController,localStorage:{getItem:()=>''}});
 function render(flushEffects=true){let tree,turns=0;do{dirty=false;slot=0;tree=output.default(props);if(!flushEffects)return tree;const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<10)}while(dirty);return tree}
 return{render,calls,refreshes,modes,paths,unmount(){cleanups.forEach(fn=>fn?.())},mode(value){props={...props,mode:value}},symbol(value){props={...props,symbol:value}},quickReports(value){data.quick_reports=value},setEvents(value){events=value;data.events=value},budget(value){budget=value}};
}
function all(node){if(Array.isArray(node))return node.flatMap(all);return node&&typeof node==='object'?[node,...all(node.props?.children)]:[]}
const button=(tree,label)=>all(tree).find(n=>n.type==='button'&&n.props.children===label);
const status=(tree,text)=>all(tree).find(n=>n.props?.role==='status'&&String(n.props.children).includes(text));
const panel=(tree)=>all(tree).find(n=>n.type&&typeof n.type==='function'&&n.props?.data&&n.props.data.read_only===true);
const tick=async()=>{for(let i=0;i<6;i++)await Promise.resolve()};
async function run(){let tree,h,pending,btn;
// 1. Render is inert; a missing business budget never blocks this free GET.
 h=harness({budget:{configured:false}});tree=h.render();
 assert.equal(h.calls.length,0,'render must not read evidence');
 btn=button(tree,'核对材料（不调用模型）');assert.ok(btn,'button must exist without funding');assert.equal(btn.props.disabled,false);
 assert.equal(h.paths.filter(p=>String(p).includes('evidence-preview')).length,0,'no preview poll');
 pending=btn.props.onClick();assert.equal(h.calls.length,1,'one GET on click');
 const call=h.calls[0],defaultIds=[...Array(6)].map((_,i)=>'event-'+i);
 assert.equal(call.path,'/intelligence/TSLA/evidence-preview?'+defaultIds.map(id=>'event_id='+id).join('&'),'current filtered six IDs');
 assert.equal(call.body,undefined);assert.equal(call.method,'GET');assert.equal(call.options.timeout,10000);assert.ok(call.options.signal,'abort signal passed');
 tree=h.render();assert.ok(status(tree,'当前筛选最近 6 条事件'),'default note shows filtered count');
 call.resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();
  assert.ok(panel(tree),'valid receipt renders panel');assert.equal(h.refreshes.length,0,'preview never refreshes cached APIs');
 assert.equal(h.calls.length,1,'preview never chains jobs/tasks');h.unmount();
// 2. Explicit selection wins over the filtered list.
 h=harness();tree=h.render();
 for(const id of ['event-7']){const box=all(tree).find(n=>n.props?.['aria-label']==='选择事件 '+(eventById(id)?.title));box.props.onChange({target:{}})}
 tree=h.render();assert.ok(button(tree,'核对材料（不调用模型）'));
 pending=button(tree,'核对材料（不调用模型）').props.onClick();
 assert.equal(h.calls[0].path,'/intelligence/TSLA/evidence-preview?event_id=event-7','explicit IDs only');
 assert.ok(status(tree,'已选 1 条事件'),'selection note');
 h.calls[0].resolve(receiptFor('TSLA',['event-7']));await pending;tree=h.render();assert.ok(panel(tree));h.unmount();
// 3. Duplicate clicks admit a single read.
 h=harness();tree=h.render();const start=button(tree,'核对材料（不调用模型）').props.onClick;
 pending=start();const duplicate=start();assert.equal(h.calls.length,1,'duplicate handlers must admit one GET');
 assert.equal(button(h.render(),'正在核对材料…').props.disabled,true,'busy label disables repeat');
 h.calls[0].resolve(receiptFor('TSLA',defaultIds));await Promise.all([pending,duplicate]);h.render();h.unmount();
// 4. Wrong stock, flags, IDs and changed bodies never render.
 const corruptions=[
  ['wrong stock',r=>({...r,ticker:'AAPL'}),'标的'],
  ['wrong flags',r=>({...r,task_started:true}),'只读'],
  ['missing ID',r=>({...r,checks:r.checks.slice(0,5),selected_event_ids:r.selected_event_ids.slice(0,5)}),'范围'],
  ['extra ID',r=>({...r,requested_event_ids:[...r.requested_event_ids,'event-9']}),'范围'],
  ['changed hash',r=>({...r,checks:r.checks.map((c,i)=>i?c:{...c,content_hash:'tampered'})}),'变化']
 ];
 for(const [label,corrupt,text] of corruptions){
  h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
  h.calls[0].resolve(corrupt(receiptFor('TSLA',defaultIds)));await pending;tree=h.render();
  assert.equal(panel(tree),undefined,label+' must not render');assert.ok(status(tree,text),label+' must explain the refusal');
  assert.equal(button(tree,'核对材料（不调用模型）').props.disabled,false,label+' must not leave busy');h.unmount();
 }
// 5. Selection change aborts and drops the older receipt.
 h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 const old=h.calls[0];all(tree).find(n=>n.props?.['aria-label']==='选择事件 Tesla event 1').props.onChange({target:{}});
 tree=h.render();assert.equal(old.options.signal.aborted,true,'selection change aborts the read');
 old.resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();
 assert.equal(panel(tree),undefined,'aborted receipt must not render');assert.ok(button(tree,'核对材料（不调用模型）'),'busy cleared for a new read');h.unmount();
// 6. Stock change aborts; the new stock stays usable and no refresh leaks.
 h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 const stockCall=h.calls[0];h.symbol('AAPL');tree=h.render();assert.equal(stockCall.options.signal.aborted,true,'stock change aborts');
 stockCall.resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();assert.equal(panel(tree),undefined);assert.equal(h.refreshes.length,0);
 const aapl=['event-0','event-1'].map(id=>({...eventById(id),title:'AAPL event '+id}));
 h.setEvents(aapl);tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 assert.ok(h.calls[1].path.startsWith('/intelligence/AAPL/evidence-preview?'),'new stock reads its own path');
 h.calls[1].resolve(receiptFor('AAPL',['event-0','event-1']));await pending;h.unmount();
// 7. Unmount aborts and stale errors cannot refresh another screen.
 h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 const dead=h.calls[0];h.unmount();assert.equal(dead.options.signal.aborted,true,'unmount aborts');
 dead.reject(new Error('late failure'));await pending;assert.equal(h.refreshes.length,0);assert.equal(h.calls.length,1);
// 8. A changed event body invalidates the displayed snapshot.
 h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 const bodyCall=h.calls[0],mutated=eventRows().map((e,i)=>i?e:{...e,content_hash:'changed-body'});
 h.setEvents(mutated);tree=h.render();assert.equal(bodyCall.options.signal.aborted,true,'body change aborts');
 bodyCall.resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();assert.equal(panel(tree),undefined,'stale body receipt dropped');h.unmount();
// First paint must hide stale snapshots before effects are flushed.
 for(const change of ['stock','selection','body']){
  h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
  h.calls[0].resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();assert.ok(panel(tree));
  if(change==='stock')h.symbol('AAPL');
  if(change==='selection')all(tree).find(n=>n.props?.['aria-label']==='选择事件 Tesla event 1').props.onChange({target:{}});
  if(change==='body')h.setEvents(events.map((e,i)=>i?e:{...e,content_hash:'new-version'}));
  assert.equal(panel(h.render(false)),undefined,change+' must hide old snapshot on first paint');h.render();h.unmount();
 }
// 9. A failure never keeps the previous success.
 h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 h.calls[0].resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();assert.ok(panel(tree));
 pending=button(tree,'核对材料（不调用模型）').props.onClick();tree=h.render();
 assert.equal(panel(tree),undefined,'new read clears the old snapshot immediately');
 h.calls[1].reject(new Error('network down'));await pending;tree=h.render();
 assert.equal(panel(tree),undefined,'failed read must not restore the old success');assert.ok(status(tree,'材料核对失败'),'fixed failure message');
 assert.ok(!status(tree,'network down'),'raw failure text never shown');h.unmount();
// 10. Preview does not disturb the accepted paid quick/deep actions.
 h=harness();tree=h.render();pending=button(tree,'核对材料（不调用模型）').props.onClick();
 h.calls[0].resolve(receiptFor('TSLA',defaultIds));await pending;h.mode('deep');tree=h.render();assert.ok(panel(tree),'deep mode keeps the preview panel');
 const deep=button(tree,'生成深度解析');assert.ok(deep,'paid action still available');const deepPending=deep.props.onClick();
 assert.equal(h.calls[1].path,'/intelligence/TSLA/deep','paid action still posts to its own endpoint');
 h.calls[1].resolve({id:'deep-1',ticker:'TSLA',status:'queued'});await deepPending;h.unmount();
// 11. A priority cancellation replaces the owner and aborts the preview.
 h=harness();tree=h.render();h.quickReports([{id:'quick-running',ticker:'TSLA',status:'running'}]);tree=h.render();
 pending=button(tree,'核对材料（不调用模型）').props.onClick();
 const replaced=h.calls[0];const stop=button(tree,'停止快析');assert.ok(stop);const stopping=stop.props.onClick();
 assert.equal(h.calls.length,2);tree=h.render();assert.equal(replaced.options.signal.aborted,true,'owner replacement aborts preview');
 replaced.resolve(receiptFor('TSLA',defaultIds));await pending;tree=h.render();assert.equal(panel(tree),undefined);
 h.calls[1].resolve({id:'quick-running',ticker:'TSLA',status:'cancelled'});await stopping;h.unmount();
console.log('PASS: root preview wiring (free GET, filtered/selected IDs, single call, abort/stale isolation, paid actions intact).');await panelChecks();await pdfChecks();await docxChecks();await passageChecks();}
async function panelChecks(){
 const html=renderToStaticMarkup(React.createElement(preview,{data:fixture}));
 for(const label of ['正文片段可读','正文未取得','仅标题或摘要','本次未核对（正文数量上限）','材料核对快照（不调用模型）','只确认片段是否可读','最多6条事件、2份正文片段'])assert.ok(html.includes(label),'missing panel text: '+label);
 assert.ok(html.includes('共 4 条：正文片段可读 1 · 正文未取得 1 · 仅标题或摘要 1 · 本次未核对 1'),'counts derive from checks');
 assert.ok(!/已分析|已证实|独立证实|全部就绪|ready/.test(html),'panel must not claim readiness or verification');
 assert.ok(!html.includes('暂不支持 PDF 正文自动提取'),'legacy failure must not deny current PDF support');
 assert.ok(html.includes('发布 —'),'unknown publish time must stay a dash');
 const doc=fixture.checks[0].document;assert.ok(doc.passages.length<1200,'fixture passage stays bounded');
 // Preserve the original retrieval time and mark a history version explicitly.
 const oldRetrieval='2026-10-21T07:04:14.743279+00:00',modified=JSON.parse(JSON.stringify(fixture));
 modified.previewed_at='2026-10-21T07:00:00Z';modified.checks[0].document.retrieved_at=oldRetrieval;modified.checks[0].document.version_source='news_revision';
 const oldHtml=renderToStaticMarkup(React.createElement(preview,{data:modified}));
 assert.ok(oldHtml.includes('核对时间：2026-10-21 15:00（北京）'),'Beijing clock for aware ISO');
 assert.ok(oldHtml.includes('摘录保存：2026-10-21 15:04（北京）'),'original retrieval time retained');
 assert.ok(oldHtml.includes('历史版本'),'history version marked');
  const firstSeen=fixture.checks[0].first_seen_at;assert.ok(firstSeen&&!oldHtml.includes('首次发现'),'no first_seen fallback for publish time');
 // Missing dates never invent a current timestamp.
 const missing=JSON.parse(JSON.stringify(fixture));missing.previewed_at=null;missing.checks.forEach(c=>{c.published_at=null;c.time_precision='unknown'});
 const missingHtml=renderToStaticMarkup(React.createElement(preview,{data:missing}));
 assert.ok(missingHtml.includes('核对时间：—'),'missing receipt time shows a dash');
 assert.ok(!/发布 20\d\d/.test(missingHtml),'missing publish time shows a dash');
 // Real React escaping for markup-shaped evidence.
 const hostile=JSON.parse(JSON.stringify(fixture));
 hostile.checks[0].title='<img src=x onerror="alert(1)">';hostile.checks[0].excerpt='<script>alert(2)</script>';
 hostile.checks[0].document.passages='line <b>bold</b> & <script>alert(3)</script>';
 const hostileHtml=renderToStaticMarkup(React.createElement(preview,{data:hostile}));
 assert.ok(!hostileHtml.includes('<img')&&!hostileHtml.includes('<script')&&!hostileHtml.includes('<b>'),'evidence markup must be escaped');
 assert.ok(hostileHtml.includes('&lt;img')||hostileHtml.includes('&lt;script'),'escaped evidence remains visible as text');
 // Helpers: canonical IDs, aware-only clock, derived counts.
 assert.equal(previewEffectiveIds([],eventRows()).length,6);
 assert.equal(JSON.stringify(previewEffectiveIds(['b','a'],eventRows())),JSON.stringify(['b','a']));
 assert.equal(previewTime('2026-10-21'),'—','bare date must not be converted');
 assert.equal(previewTime('not-a-date'),'—');
 assert.equal(previewTime(null),'—');
 assert.equal(JSON.stringify(previewCounts([{status:'available'},{status:'headline_only'},{status:'bogus'}])),JSON.stringify({available:1,unavailable:0,headline_only:1,not_checked_limit:0,unknown:1}));
 const ids=fixture.selected_event_ids,rows=previewContextRows(ids,fixture.checks),keyA=previewContextKey('TSLA',ids,rows);
 assert.equal(keyA,previewContextKey('TSLA',[...ids].reverse(),rows),'context key ignores response ordering');
 assert.notEqual(keyA,previewContextKey('TSLA',ids.slice(0,3),rows),'context key binds the ID set');
 const base={...fixture,requested_event_ids:[...ids],selection_mode:'explicit'};
 const fixtureVerdict=validatePreviewReceipt(base,{symbol:'TSLA',ids,rows});assert.equal(fixtureVerdict.ok,true,'fixture receipt validates: '+fixtureVerdict.message);
 const tamper=[
  [{...base,requested_event_ids:[...ids,42]},'malformed requested ID'],
  [{...base,selected_event_ids:[...ids,null]},'malformed selected ID'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,document:{...c.document,input_content_hash:'other-version'}})},'wrong document version'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,document:{...c.document,rawtext:'unbounded'}})},'raw document field'],

  [{...base,ticker:'AAPL'},'wrong ticker'],
  [{...base,llm_calls:true},'wrong flag'],
  [{...base,selection_mode:'latest_6'},'implicit selection'],
  [{...base,requested_event_ids:[...ids,'extra']},'extra requested ID'],
  [{...base,selected_event_ids:ids.slice(1)},'missing selected ID'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,content_hash:'x'})},'changed content hash'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,event_id:'dupe'})},'duplicate event'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,status:'available',document:null})},'available without passages'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,document:c.document&&{...c.document,event_id:'other'}})},'document owner mismatch'],
  [{...base,checks:base.checks.map((c,i)=>i?c:{...c,document:c.document&&{...c.document,passages:'x'.repeat(1201)}})},'oversized passage'],
  [{...base,limits:{max_events:5,max_documents:2}}, 'wrong limit']
 ];
 for(const [receipt,label] of tamper)assert.equal(validatePreviewReceipt(receipt,{symbol:'TSLA',ids,rows}).ok,false,label+' must be rejected');
 const reordered={...base,checks:[...base.checks].reverse()};assert.equal(validatePreviewReceipt(reordered,{symbol:'TSLA',ids,rows}).ok,true,'canonical sets ignore order');
 console.log('PASS: pure panel (four read states, honest times, history mark, bounded escaped evidence) and receipt validation.');
}
run().catch(error=>{console.error(error);process.exitCode=1});

// Public-PDF text-layer helpers, panel note and the root import action. All
// fixtures are synthetic; no server, network, model or file outside this repo.
const PDF_URL='https://ir.tesla.com/press/q3-update.pdf',PDF_TITLE='Q3 2025 update';
const PDF_TEXT='[PDF p.1]\nRevenue 10.0 billion for the quarter, up 12 percent year over year on higher deliveries.\n[PDF p.2]\nGuidance unchanged for the year; margins and units remain unverified against the original page.\n';
function pdfDocument(overrides={}){
 return {event_id:'pdf-preview:abc',url:PDF_URL,title:PDF_TITLE,origin:'fetched_pdf',
  retrieved_at:'2026-10-21T07:04:14.743279+00:00',text:PDF_TEXT,text_sha256:'a'.repeat(64),
  input_content_hash:'b'.repeat(64),pdf_page_count:2,pdf_pages_examined:2,pdf_text_pages:[1,2],
  pdf_truncated:false,scope:'公开PDF文本层预览；未保存为材料，内容仍待核实',...overrides};
}
function pdfReceipt(overrides={}){
 return {ticker:'TSLA',url:PDF_URL,title:PDF_TITLE,read_only:true,llm_calls:false,task_started:false,
  storage_written:false,previewed_at:iso(-1000),status:'available',document:pdfDocument({title:overrides.title||PDF_TITLE,url:overrides.url||PDF_URL}),...overrides};
}
async function pdfChecks(){
 const expected={symbol:'TSLA',url:PDF_URL,title:PDF_TITLE};
 // 1. A complete synthetic receipt validates; the metadata helper is strict.
 assert.equal(validatePdfImportReceipt(pdfReceipt(),expected).ok,true,'valid PDF receipt: '+validatePdfImportReceipt(pdfReceipt(),expected).message);
 assert.equal(pdfMetadataValid(pdfDocument(),PDF_TEXT,true),true,'full text covers every declared page');
 assert.equal(pdfMetadataValid(pdfDocument({pdf_truncated:true}),PDF_TEXT,true),true,'text truncation is valid even after every physical page was examined');
 assert.equal(validatePdfImportReceipt(pdfReceipt({document:pdfDocument({url:'https://ir.tesla.com/other.pdf'})}),expected).ok,false,'document URL must match the receipt URL');
 const subset='[PDF p.1]\nRevenue 10.0 billion for the quarter, up 12 percent year over year on higher deliveries.\n';
 assert.equal(pdfMetadataValid(pdfDocument(),subset,false),true,'bounded excerpt may show a subset');
 assert.equal(pdfMetadataValid(pdfDocument(),subset,true),false,'full import must show every declared page');
 const truncated=pdfDocument({pdf_page_count:3,pdf_pages_examined:2,pdf_truncated:true});
 assert.equal(pdfMetadataValid(truncated,PDF_TEXT,true),true,'truncated read marks examined<total');
 // 2. Every malformed receipt is refused with a fixed Chinese message.
 const tamper=[
  ['wrong ticker',{...pdfReceipt(),ticker:'AAPL'}],
  ['wrong url',{...pdfReceipt(),url:'https://ir.tesla.com/press/other.pdf'}],
  ['wrong title',{...pdfReceipt(),title:'Other material'}],
  ['missing storage flag',(()=>{const r=pdfReceipt();delete r.storage_written;return r})()],
  ['unavailable status',{...pdfReceipt(),status:'unavailable'}],
  ['unknown status',{...pdfReceipt(),status:'cached'}],
  ['html origin',pdfReceipt({document:pdfDocument({origin:'fetched_html'})})],
  ['short text',pdfReceipt({document:pdfDocument({text:'too short'})})],
  ['oversized text',pdfReceipt({document:pdfDocument({text:PDF_TEXT+'x'.repeat(16001)})})],
  ['bad fingerprint',pdfReceipt({document:pdfDocument({text_sha256:'not-a-hash'})})],
  ['raw pdf bytes',pdfReceipt({document:pdfDocument({pdf_bytes:'JVBERi0='})})],
  ['examined over total',pdfReceipt({document:pdfDocument({pdf_pages_examined:3,pdf_truncated:true})})],
  ['examined over limit',pdfReceipt({document:pdfDocument({pdf_page_count:40,pdf_pages_examined:31,pdf_truncated:true})})],
  ['unsorted pages',pdfReceipt({document:pdfDocument({pdf_text_pages:[2,1]})})],
  ['missing marker',pdfReceipt({document:pdfDocument({text:'[PDF p.1]\nRevenue 10.0 billion for the quarter, up 12 percent year over year on higher deliveries.\n'})})],
  ['undeclared marker',pdfReceipt({document:pdfDocument({text:PDF_TEXT+'[PDF p.3]\nExtra\n'})})],
  ['truncation mismatch',pdfReceipt({document:pdfDocument({pdf_page_count:3,pdf_pages_examined:2,pdf_truncated:false})})],
  ['no physical marker',pdfReceipt({document:pdfDocument({text:'Revenue 10.0 billion for the quarter. '.repeat(8)})})]
 ];
 for(const [label,receipt] of tamper){
  const verdict=validatePdfImportReceipt(receipt,expected);
  assert.equal(verdict.ok,false,label+' must be rejected');
  assert.ok(typeof verdict.message==='string'&&verdict.message.length>0&&!verdict.message.includes('undefined'),label+' must explain in fixed Chinese');
 }
 // 3. Fixed safe read messages never echo the server body.
 assert.ok(pdfReadMessage('unsupported_pdf').includes('PDF'));
 assert.ok(!/暂不支持|功能不可用/.test(pdfReadMessage('unsupported_pdf')),'PDF support must not be denied');
 assert.equal(pdfReadMessage('timeout'),'读取超时，未填入任何内容；可稍后重试或粘贴公开摘录。');
 assert.equal(pdfReadMessage('bogus_code'),'未取得可读PDF文本，可打开原文或粘贴摘录');
 assert.equal(pdfReadMessage(undefined),'未取得可读PDF文本，可打开原文或粘贴摘录');
 // 4. Panel note: page coverage plus the fixed PDF limits, kept beside the receipt.
 const pdfPanel=JSON.parse(JSON.stringify(fixture));
 pdfPanel.checks[0].document={event_id:fixture.checks[0].event_id,url:PDF_URL,title:PDF_TITLE,origin:'fetched_pdf',
  retrieved_at:'2026-10-21T07:04:14.743279+00:00',input_content_hash:fixture.checks[0].content_hash,
  text_sha256:'c'.repeat(64),pdf_page_count:3,pdf_pages_examined:2,pdf_text_pages:[1,2],pdf_truncated:true,
  scope:'pdf',passages:PDF_TEXT};
 const pdfHtml=renderToStaticMarkup(React.createElement(preview,{data:pdfPanel}));
 assert.ok(pdfHtml.includes('PDF文本层 · 已检查 2/3 个物理页'),'panel states checked physical pages');
 assert.ok(pdfHtml.includes('存在截断/部分页未覆盖'),'panel flags truncation');
 assert.ok(pdfHtml.includes('非OCR；表格行列与单位未核验；不等于完整财报覆盖'),'panel keeps the fixed PDF limits');
 assert.ok(pdfHtml.includes('原始读取时间')===false,'never invents a read label');
 const pdfIds=pdfPanel.selected_event_ids,pdfRows=previewContextRows(pdfIds,pdfPanel.checks);
 const pdfBase={...pdfPanel,requested_event_ids:[...pdfIds],selection_mode:'explicit'};
 assert.equal(validatePreviewReceipt(pdfBase,{symbol:'TSLA',ids:pdfIds,rows:pdfRows}).ok,true,'fetched_pdf receipt passes preview validation');
 const brokenPdf=JSON.parse(JSON.stringify(pdfBase));
 brokenPdf.checks[0].document.passages=PDF_TEXT+'[PDF p.3]\nUndeclared\n';
 assert.equal(validatePreviewReceipt(brokenPdf,{symbol:'TSLA',ids:pdfIds,rows:pdfRows}).ok,false,'marker metadata mismatch is refused');
 // 5. Root form: one explicit GET, the draft is preserved, nothing is saved.
 h=harness();tree=h.render();
 const pdfButton=label=>all(tree).find(n=>n.type==='button'&&n.props.children===label);
 const field=aria=>all(tree).find(n=>n.props?.['aria-label']===aria);
 assert.ok(pdfButton('从公开PDF提取摘录（不调用模型）'),'PDF import button rendered in the material form');
 assert.equal(pdfButton('从公开PDF提取摘录（不调用模型）').props.disabled,true,'no URL means no import');
 field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});tree=h.render();
 assert.equal(pdfButton('从公开PDF提取摘录（不调用模型）').props.disabled,false,'URL enables the free import');
 field('公开材料标题').props.onChange({target:{value:PDF_TITLE}});
 field('公开材料摘录').props.onChange({target:{value:'用户已有摘录：收入增长待核实。'}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 assert.equal(h.calls.length,1,'one explicit click starts one GET');
 const pdfCall=h.calls[0];
 assert.equal(pdfCall.path,'/intelligence/TSLA/pdf-preview?url='+encodeURIComponent(PDF_URL)+'&title='+encodeURIComponent(PDF_TITLE),'exact URL/title query');
 assert.equal(pdfCall.body,undefined);assert.equal(pdfCall.method,'GET');assert.equal(pdfCall.options.timeout,10000);assert.ok(pdfCall.options.signal,'abort signal passed');
 tree=h.render();assert.equal(pdfButton('正在提取PDF文本…').props.disabled,true,'busy label blocks a second import');
 pdfCall.resolve(pdfReceipt());await pending;tree=h.render();
 const draft=field('公开材料摘录').props.value;
 assert.ok(draft.startsWith('用户已有摘录：收入增长待核实。'),'existing user draft preserved');
 assert.ok(draft.includes('--- PDF文本层摘录 ---')&&draft.includes('Revenue 10.0 billion'),'PDF text appended after the draft');
 assert.ok(status(tree,'已填入/追加到摘录框'),'note states the draft was filled');
 assert.ok(status(tree,'尚未保存')&&status(tree,'非OCR'),'note states unsaved and non-OCR limits');
 assert.equal(h.calls.length,1,'import never saves by itself');
 assert.equal(h.paths.filter(p=>String(p).includes('pdf-preview')).length,0,'no automatic re-read');
 h.unmount();
 // 6. Oversize combination keeps the draft untouched instead of truncating.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});tree=h.render();
 const longDraft='x'.repeat(59990);field('公开材料摘录').props.onChange({target:{value:longDraft}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 h.calls[0].resolve(pdfReceipt({title:'公开PDF材料'}));await pending;tree=h.render();
 assert.equal(field('公开材料摘录').props.value,longDraft,'oversize import never rewrites the draft');
 assert.ok(status(tree,'超过 60000 字')||status(tree,'保留原草稿'),'oversize import explains the refusal');
 h.unmount();
 // 7. Failures and stale results never touch the draft.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});
 field('公开材料摘录').props.onChange({target:{value:'手工摘录保持不动'}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 h.calls[0].resolve(pdfReceipt({ticker:'AAPL'}));await pending;tree=h.render();
 assert.equal(field('公开材料摘录').props.value,'手工摘录保持不动','wrong ticker receipt never fills');
 assert.ok(status(tree,'标的'),'wrong ticker is explained');
 assert.equal(pdfButton('从公开PDF提取摘录（不调用模型）').props.disabled,false,'no stuck busy after refusal');
 h.unmount();
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 const staleCall=h.calls[0];h.symbol('AAPL');tree=h.render();
 assert.equal(staleCall.options.signal.aborted,true,'stock change aborts the PDF read');
 staleCall.resolve(pdfReceipt());await pending;tree=h.render();
 assert.equal(h.calls.length,1,'old stock receipt cannot trigger another read');
 h.setEvents(eventRows().map(e=>({...e,title:'AAPL '+e.event_id})));tree=h.render();
 assert.equal(pdfButton('从公开PDF提取摘录（不调用模型）').props.disabled,true,'new stock has no URL yet');
 h.unmount();
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 h.calls[0].reject(new Error('network down'));await pending;tree=h.render();
 assert.ok(status(tree,'PDF提取失败'),'fixed failure message');
 assert.ok(!status(tree,'network down'),'raw failure text never shown');
 assert.equal(field('公开材料摘录').props.value,'','failure leaves the draft empty');
 h.unmount();
 // 8. Unavailable responses use the fixed safe message, not the server body.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 h.calls[0].resolve({ticker:'TSLA',url:PDF_URL,title:'公开PDF材料',read_only:true,llm_calls:false,task_started:false,storage_written:false,status:'unavailable',code:'pdf_encrypted',message:'raw upstream detail'});await pending;tree=h.render();
 assert.ok(status(tree,'PDF 已加密'),'known code maps to a fixed message');
 assert.ok(!status(tree,'raw upstream detail'),'server message never rendered');
 assert.equal(field('公开材料摘录').props.value,'','unavailable never fills the draft');
 h.unmount();
 // 9. The existing save button still posts only when the user clicks it.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});
 field('公开材料标题').props.onChange({target:{value:PDF_TITLE}});field('公开材料摘录').props.onChange({target:{value:'用户已有摘录：收入增长待核实。'}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 h.calls[0].resolve(pdfReceipt());await pending;tree=h.render();
 assert.equal(h.calls.length,1,'import never writes a material');
 const save=pdfButton('保存摘录（不调用模型）');assert.ok(save&&save.props.disabled===false,'save stays an explicit separate step');
 const saving=save.props.onClick();
 assert.equal(h.calls[1].path,'/intelligence/TSLA/material','save posts to the existing material endpoint');
 assert.equal(h.calls[1].method,undefined,'existing POST form unchanged');
 h.calls[1].resolve({status:'saved',event_id:'event-1'});await saving;h.unmount();
 // Independent first-paint/draft ownership checks.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();h.calls[0].resolve(pdfReceipt({title:'公开PDF材料',document:pdfDocument({title:'公开PDF材料'})}));await pending;tree=h.render();
 assert.ok(status(tree,'本次PDF文本层'));
 field('公开材料原始链接').props.onChange({target:{value:'https://ir.tesla.com/changed.pdf'}});
 assert.equal(status(h.render(false),'本次PDF文本层'),undefined,'old coverage note must disappear on first paint');h.render();h.unmount();
 h=harness();tree=h.render();const rawTitle='  Q3   2025\t update  ';
 field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});field('公开材料标题').props.onChange({target:{value:rawTitle}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();
 assert.ok(h.calls[0].path.endsWith('title='+encodeURIComponent(PDF_TITLE)),'wire title follows server whitespace normalization');
 h.calls[0].resolve(pdfReceipt());await pending;tree=h.render();
 assert.equal(field('公开材料标题').props.value,rawTitle,'provided title must be preserved');assert.equal(field('公开材料摘录').props.value,PDF_TEXT);h.unmount();
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:PDF_URL}});field('公开材料摘录').props.onChange({target:{value:'已有公开材料内容'}});tree=h.render();
 pending=pdfButton('从公开PDF提取摘录（不调用模型）').props.onClick();h.calls[0].resolve(pdfReceipt({title:'公开PDF材料',document:pdfDocument({title:'公开PDF材料'})}));await pending;tree=h.render();
 assert.equal(field('公开材料标题').props.value,'公开PDF材料','empty title filled even when a prior text draft exists');h.unmount();
 console.log('PASS: PDF text-layer helpers, panel coverage note and root import (one explicit GET, draft preserved, oversize/failure/stale isolated, no auto-save).');
}

// Public-DOCX financial-section helpers and the root import action. Fixtures are
// synthetic; one explicit GET, no model, no save, no automatic re-read.
const DOCX_URL='https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/2025_AnnualReport.docx',DOCX_TITLE='Microsoft 2025 annual report';
const DOCX_TEXT='[DOCX b4] Microsoft Corporation annual report, fiscal year 2025, revenue and operating income.\n[DOCX b5 r1] Revenue 281,724 million for fiscal year 2025, up 15 percent year over year.\n[DOCX b5 r2] Diluted earnings per share 13.64 with 7,433 million shares, in millions.\n';
function docxDocument(overrides={}){
 return {origin:'fetched_docx',url:DOCX_URL,title:DOCX_TITLE,event_id:'docx-preview:abc',input_content_hash:'b'.repeat(64),
  retrieved_at:'2026-10-23T17:00:00Z',text:DOCX_TEXT,text_sha256:'d'.repeat(64),docx_block_count:1016,
  docx_blocks_examined:6,docx_text_blocks:[4,5],docx_selection_mode:'financial_sections',docx_truncated:true,...overrides};
}
function docxReceipt(overrides={}){
 return {ticker:'TSLA',url:DOCX_URL,title:DOCX_TITLE,read_only:true,llm_calls:false,task_started:false,storage_written:false,
  previewed_at:iso(-1000),status:'available',document:docxDocument({title:overrides.title||DOCX_TITLE,url:overrides.url||DOCX_URL}),...overrides};
}
async function docxChecks(){
 const expected={symbol:'TSLA',url:DOCX_URL,title:DOCX_TITLE};
 // 1. A complete synthetic receipt validates; block metadata is strict.
 assert.equal(validateDocxImportReceipt(docxReceipt(),expected).ok,true,'valid DOCX receipt: '+validateDocxImportReceipt(docxReceipt(),expected).message);
 assert.ok(docxReadMessage('docx_unsupported').includes('不是可直接读取'),'backend unsupported code is mapped explicitly');
 assert.equal(docxMetadataValid(docxDocument(),DOCX_TEXT),true,'block counters and anchors agree');
 assert.equal(docxMetadataValid(docxDocument({docx_selection_mode:'document_start'}),DOCX_TEXT),true,'document-start fallback is a known mode');
 // 2. Every malformed receipt is refused with a fixed Chinese message.
 const tamper=[
  ['wrong ticker',{...docxReceipt(),ticker:'AAPL'}],
  ['wrong url',{...docxReceipt(),url:DOCX_URL.replace('.docx','-other.docx')}],
  ['wrong title',{...docxReceipt(),title:'Other material'}],
  ['missing storage flag',(()=>{const r=docxReceipt();delete r.storage_written;return r})()],
  ['unknown status',{...docxReceipt(),status:'cached'}],
  ['html origin',docxReceipt({document:docxDocument({origin:'fetched_html'})})],
  ['short text',docxReceipt({document:docxDocument({text:'too short'})})],
  ['oversized text',docxReceipt({document:docxDocument({text:DOCX_TEXT+'x'.repeat(16001)})})],
  ['bad fingerprint',docxReceipt({document:docxDocument({text_sha256:'not-a-hash'})})],
  ['raw zip',docxReceipt({document:docxDocument({docx_zip:'UEsDBBQ='})})],
  ['raw xml',docxReceipt({document:docxDocument({xml:'<w:document/>'})})],
  ['raw html',docxReceipt({document:docxDocument({html:'<html><body>x</body></html>'})})],
  ['examined over total',docxReceipt({document:docxDocument({docx_blocks_examined:2000})})],
  ['examined over limit',docxReceipt({document:docxDocument({docx_block_count:3000,docx_blocks_examined:2001})})],
  ['unsorted blocks',docxReceipt({document:docxDocument({docx_text_blocks:[5,4]})})],
  ['block above examined',docxReceipt({document:docxDocument({docx_text_blocks:[4,7]})})],
  ['empty blocks',docxReceipt({document:docxDocument({docx_text_blocks:[]})})],
  ['missing marker',docxReceipt({document:docxDocument({text:DOCX_TEXT.replace('[DOCX b5 r1]','Revenue').replace('[DOCX b5 r2]','Shares')})})],
  ['undeclared marker',docxReceipt({document:docxDocument({text:DOCX_TEXT+'[DOCX b9] Extra block\n'})})],
  ['truncation mismatch',docxReceipt({document:docxDocument({docx_truncated:false})})],
  ['unknown selection mode',docxReceipt({document:docxDocument({docx_selection_mode:'pdf_pages'})})],
  ['no block marker',docxReceipt({document:docxDocument({text:'Revenue 281,724 million for fiscal year 2025, up 15 percent year over year, synthetic. '.repeat(2)})})]
 ];
 for(const [label,receipt] of tamper){
  const verdict=validateDocxImportReceipt(receipt,expected);
  assert.equal(verdict.ok,false,label+' must be rejected');
  assert.ok(typeof verdict.message==='string'&&verdict.message.length>0&&!verdict.message.includes('undefined'),label+' must explain in fixed Chinese');
 }
 // 3. Fixed safe read messages never echo the server body or deny DOCX support.
 assert.ok(docxReadMessage('docx_no_text').includes('DOCX'));
 assert.ok(!/暂不支持|功能不可用/.test(docxReadMessage('docx_no_text')),'DOCX support must not be denied');
 assert.equal(docxReadMessage('docx_timeout'),'DOCX 读取超时，未填入任何内容；可稍后重试或粘贴公开摘录。');
 assert.equal(docxReadMessage('oversize'),'文件超过体积上限，未填入任何内容；可打开原文核对。');
 assert.equal(docxReadMessage('access_denied'),'来源拒绝访问，未填入任何内容；可打开原文或粘贴公开摘录。');
 assert.equal(docxReadMessage('bogus_code'),'未取得可读DOCX正文，可打开原文或粘贴摘录');
 assert.equal(docxReadMessage(undefined),'未取得可读DOCX正文，可打开原文或粘贴摘录');
 // 4. Coverage text: block counts only, no page numbers and no complete-report claim.
 const coverage=docxCoverageText(docxDocument());
 assert.ok(coverage.includes('DOCX主文档财报章节片段'),'coverage names the selected sections');
 assert.ok(coverage.includes('已检查 6/1016 个正文块')&&coverage.includes('选取 2 个块'),'coverage states examined/selected blocks');
 assert.ok(coverage.includes('尚未保存')&&coverage.includes('待核实'),'coverage keeps the unverified state');
 assert.ok(coverage.includes('无固定页码')&&coverage.includes('表格行列、单位与附注未核验'),'coverage keeps the fixed DOCX limits');
 assert.ok(!/完整年报|已证实|已验证|页码 \d/.test(coverage),'coverage must not claim pages or a complete annual report');
 assert.ok(docxCoverageText(docxDocument({docx_selection_mode:'document_start'})).includes('DOCX主文档开头片段'),'document-start fallback is labelled as such');
 assert.ok(docxCoverageText({...docxDocument(),text:'short'}).includes('未能确认DOCX正文覆盖范围'),'invalid metadata cannot claim coverage');
 // 5. Root form: one explicit GET, existing PDF action and draft preserved.
 let h,tree,pending;
 h=harness();tree=h.render();
 const docxButton=label=>all(tree).find(n=>n.type==='button'&&n.props.children===label);
 const field=aria=>all(tree).find(n=>n.props?.['aria-label']===aria);
 assert.ok(docxButton('从公开DOCX提取财报片段（不调用模型）'),'DOCX import button rendered beside the PDF one');
 assert.ok(docxButton('从公开PDF提取摘录（不调用模型）'),'existing PDF button label unchanged');
 assert.equal(docxButton('从公开DOCX提取财报片段（不调用模型）').props.disabled,true,'no URL means no DOCX import');
 const rawTitle='  Microsoft   2025\tannual report  ';
 field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});
 field('公开材料标题').props.onChange({target:{value:rawTitle}});
 field('公开材料摘录').props.onChange({target:{value:'用户已有摘录：微软财报待核实。'}});
 tree=h.render();
 assert.equal(docxButton('从公开DOCX提取财报片段（不调用模型）').props.disabled,false,'URL enables the free DOCX import');
 const start=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick;
 pending=start();const duplicate=start();
 assert.equal(h.calls.length,1,'duplicate handlers must admit one GET');
 const docxCall=h.calls[0];
 assert.equal(docxCall.path,'/intelligence/TSLA/docx-preview?url='+encodeURIComponent(DOCX_URL)+'&title='+encodeURIComponent(DOCX_TITLE)+'&focus=financial','exact DOCX URL/title/focus query');
 assert.equal(docxCall.body,undefined);assert.equal(docxCall.method,'GET');assert.equal(docxCall.options.timeout,10000);assert.ok(docxCall.options.signal,'abort signal passed');
 // ROOT CASE: a busy re-render while the mock is still pending must keep the read.
 tree=h.render();
 assert.equal(docxCall.options.signal.aborted,false,'busy re-render must not abort the DOCX read');
 assert.ok(docxButton('正在提取DOCX片段…'),'busy label shown');
 assert.equal(docxButton('正在提取DOCX片段…').props.disabled,true,'busy label blocks a second import');
 assert.equal(docxButton('从公开PDF提取摘录（不调用模型）').props.disabled,true,'PDF action disabled while DOCX is busy');
 docxCall.resolve(docxReceipt());await Promise.all([pending,duplicate]);tree=h.render();
 const draft=field('公开材料摘录').props.value;
 assert.ok(draft.startsWith('用户已有摘录：微软财报待核实。'),'existing user draft preserved');
 assert.ok(draft.includes('--- DOCX主文档财报片段 ---')&&draft.includes('Revenue 281,724'),'DOCX text appended after the draft');
 assert.ok(status(tree,'DOCX主文档财报章节片段'),'note states the selected DOCX sections');
 assert.ok(status(tree,'已检查 6/1016 个正文块'),'note states examined blocks, never pages');
 assert.ok(status(tree,'尚未保存')&&status(tree,'无固定页码'),'note states unsaved and no page numbers');
 assert.equal(field('公开材料标题').props.value,rawTitle,'provided title must be preserved');
 assert.equal(h.calls.length,1,'import never saves by itself');
 assert.equal(h.paths.filter(p=>String(p).includes('docx-preview')).length,0,'no automatic re-read');
 assert.equal(h.refreshes.length,0,'DOCX import never refreshes cached APIs');
 assert.equal(docxButton('从公开DOCX提取财报片段（不调用模型）').props.disabled,false,'no stuck busy after success');
 h.unmount();
 // 6. Oversize combination keeps the draft untouched instead of truncating.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});tree=h.render();
 const longDraft='x'.repeat(59990);field('公开材料摘录').props.onChange({target:{value:longDraft}});tree=h.render();
 pending=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick();
 h.calls[0].resolve(docxReceipt({title:'公开DOCX材料'}));await pending;tree=h.render();
 assert.equal(field('公开材料摘录').props.value,longDraft,'oversize import never rewrites the draft');
 assert.ok(status(tree,'超过 60000 字')||status(tree,'保留原草稿'),'oversize import explains the refusal');
 h.unmount();
 // 7. Failures, unavailable codes and wrong-stock receipts never touch the draft.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});tree=h.render();
 pending=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick();
 h.calls[0].reject(new Error('network down'));await pending;tree=h.render();
 assert.ok(status(tree,'DOCX提取失败'),'fixed failure message');
 assert.ok(!status(tree,'network down'),'raw failure text never shown');
 assert.equal(field('公开材料摘录').props.value,'','failure leaves the draft empty');
 assert.equal(docxButton('从公开DOCX提取财报片段（不调用模型）').props.disabled,false,'no stuck busy after failure');
 h.unmount();
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});tree=h.render();
 pending=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick();
 h.calls[0].resolve({ticker:'TSLA',url:DOCX_URL,title:'公开DOCX材料',read_only:true,llm_calls:false,task_started:false,storage_written:false,status:'unavailable',code:'docx_no_text',message:'raw upstream detail'});await pending;tree=h.render();
 assert.ok(status(tree,'DOCX 未取得足够正文文本'),'known DOCX code maps to a fixed message');
 assert.ok(!status(tree,'raw upstream detail'),'server message never rendered');
 assert.equal(field('公开材料摘录').props.value,'','unavailable never fills the draft');
 h.unmount();
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});field('公开材料标题').props.onChange({target:{value:DOCX_TITLE}});tree=h.render();
 pending=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick();
 h.calls[0].resolve(docxReceipt({ticker:'AAPL'}));await pending;tree=h.render();
 assert.equal(field('公开材料摘录').props.value,'','wrong-stock receipt never fills');
 assert.ok(status(tree,'标的'),'wrong stock is explained');
 h.unmount();
 // 8. Stock change aborts the DOCX read and the new stock starts empty.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});tree=h.render();
 pending=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick();
 const staleCall=h.calls[0];h.symbol('AAPL');tree=h.render();
 assert.equal(staleCall.options.signal.aborted,true,'stock change aborts the DOCX read');
 staleCall.resolve(docxReceipt());await pending;tree=h.render();
 assert.equal(field('公开材料摘录').props.value,'','old-stock receipt cannot fill the new draft');
 assert.equal(h.calls.length,1,'old stock receipt cannot trigger another read');
 assert.equal(docxButton('从公开DOCX提取财报片段（不调用模型）').props.disabled,true,'new stock has no URL yet');
 h.unmount();
 // 9. The existing save button stays a separate explicit step.
 h=harness();tree=h.render();field('公开材料原始链接').props.onChange({target:{value:DOCX_URL}});
 field('公开材料标题').props.onChange({target:{value:DOCX_TITLE}});field('公开材料摘录').props.onChange({target:{value:'用户已有摘录：微软财报待核实。'}});tree=h.render();
 pending=docxButton('从公开DOCX提取财报片段（不调用模型）').props.onClick();
 h.calls[0].resolve(docxReceipt());await pending;tree=h.render();
 assert.equal(h.calls.length,1,'import never writes a material');
 const save=docxButton('保存摘录（不调用模型）');assert.ok(save&&save.props.disabled===false,'save stays an explicit separate step');
 const saving=save.props.onClick();
 assert.equal(h.calls[1].path,'/intelligence/TSLA/material','save posts to the existing material endpoint');
 h.calls[1].resolve({status:'saved',event_id:'event-1'});await saving;tree=h.render();h.unmount();
 console.log('PASS: DOCX receipt helpers (block anchors, safe codes, no pages), form button, one explicit GET, busy-effect keeps DOCX, draft/oversize/stale isolated, no auto-save.');
}

// Optional passage-range metadata: exactly six bounded fields, codepoint counts
// that match the returned passage, legacy receipts without it, and a fixed note.
const PASSAGE_KEYS=['source_text_chars','returned_chars','limit_chars','full_text_returned','complete_lines','source_scope'];
const TEXT_1200='x'.repeat(1200),EMOJI='\u{1F9EA}',EMOJI_1200=EMOJI.repeat(1200),EMOJI_1201=EMOJI.repeat(1201);
function passage(overrides={}){return {source_text_chars:5000,returned_chars:1200,limit_chars:1200,full_text_returned:false,complete_lines:true,source_scope:'saved_excerpt',...overrides}}
function passageReceipt(passages,selection,docOverrides={}){
 const receipt=receiptFor('TSLA',['event-0']),document=receipt.checks[0].document;
 Object.assign(document,{origin:'user_excerpt',passages,...docOverrides});
 if(selection!==undefined)document.passage_selection=selection;
 return receipt;
}
function checkReceipt(receipt){
 const ids=['event-0'],rows=previewContextRows(ids,receipt.checks);
 return validatePreviewReceipt(receipt,{symbol:'TSLA',ids,rows});
}
const passageHtml=receipt=>renderToStaticMarkup(React.createElement(preview,{data:receipt}));
async function passageChecks(){
 for(const invalid of [null,undefined,[],17]){
  assert.equal(previewExports.passageSelectionValid(invalid),false);
  assert.ok(previewExports.passageCoverageText(invalid).includes('未能核验'));
 }
 // 1. Codepoints, not UTF-16 units: a 1200-emoji social excerpt is legal.
 assert.equal(PASSAGE_LIMIT_CHARS,1200);
 assert.equal(EMOJI_1200.length,2400,'fixture proves UTF-16 length differs from codepoints');
 assert.equal(passageChars(EMOJI_1200),1200,'Array.from counts codepoints like Python len');
 assert.equal(passageChars('ab'),2);assert.equal(passageChars(undefined),0);
 assert.equal(passageSelectionValid({origin:'user_excerpt',passages:EMOJI_1200,passage_selection:passage({source_text_chars:1200,full_text_returned:true})}),true,'1200 emoji codepoints are valid');
 assert.equal(passageSelectionValid({origin:'user_excerpt',passages:TEXT_1200,passage_selection:passage()}),true,'partial saved excerpt is valid');
 assert.equal(passageSelectionValid({passages:TEXT_1200}),true,'missing metadata stays legacy-compatible');
 assert.equal(passageSelectionValid({origin:'user_excerpt',passages:EMOJI_1201,passage_selection:passage({returned_chars:1200})}),false,'1201 codepoints never match 1200');
 const emojiReceipt=passageReceipt(EMOJI_1200,passage({source_text_chars:1200,full_text_returned:true}));
 assert.equal(emojiReceipt.checks[0].document.passages.length>1200,true,'legal receipt is over 1200 UTF-16 units');
 assert.equal(checkReceipt(emojiReceipt).ok,true,'a 1200-codepoint emoji excerpt must not be refused as oversized');
 const emojiOver=passageReceipt(EMOJI_1201,passage({returned_chars:1200}));
 const emojiOverVerdict=checkReceipt(emojiOver);
 assert.equal(emojiOverVerdict.ok,false,'1201 codepoints must be refused');
 assert.ok(/上限|片段/.test(emojiOverVerdict.message),'oversize refusal stays a fixed Chinese message');
 // 2. Both scopes, partial and full text, truncation and legacy notes.
 const savedPartial=passageReceipt(TEXT_1200,passage());
 const savedHtml=passageHtml(savedPartial);
 assert.ok(savedHtml.includes('本次片段 1200 / 已保存摘录 5000 字符（上限 1200）'),'saved-excerpt range note shows both counts');
 assert.ok(savedHtml.includes('有选段/省略，不代表完整原文件'),'partial passage never claims the whole file');
 assert.ok(savedHtml.includes('仍待核实'),'range note keeps the unverified state');
 assert.ok(savedHtml.indexOf('source-note evidence-preview-range')<savedHtml.indexOf('正文片段（摘录保存）'),'range note precedes the passage details');
 const extracted=passageReceipt(TEXT_1200,passage({source_scope:'extracted_text'}),{origin:'fetched'});
 assert.equal(checkReceipt(extracted).ok,true,'extracted_text scope matches a fetched document');
 assert.ok(passageHtml(extracted).includes('本次片段 1200 / 已提取文本 5000 字符（上限 1200）'),'extracted text is labelled as such');
 const fullText=passageReceipt('y'.repeat(1000),passage({source_text_chars:1000,returned_chars:1000,full_text_returned:true}));
 assert.equal(checkReceipt(fullText).ok,true,'full-text metadata is valid when both counts agree');
 const fullHtml=passageHtml(fullText);
 assert.ok(fullHtml.includes('本次已返回全部保存/提取的文字，不表示完整原文件'),'full return stays a bounded claim');
 assert.ok(!fullHtml.includes('全文')&&!fullHtml.includes('完整年报'),'full return never claims the complete original');
 const truncated=passageReceipt(TEXT_1200,passage({complete_lines:false}));
 assert.ok(passageHtml(truncated).includes('存在截断行，数值需回看原文'),'cut lines are flagged');
 const legacy=passageReceipt(TEXT_1200,undefined);
 assert.equal(checkReceipt(legacy).ok,true,'legacy receipt without metadata is still accepted');
 assert.ok(passageHtml(legacy).includes('片段范围记录缺失；本次仅展示有界片段，不代表完整材料'),'legacy note is fixed and honest');
 // 3. Every malformed shape is refused and can never render its payload.
 const hostile='raw-secret-payload';
 const malformed=[
  ['raw text field',{...passage(),rawtext:hostile}],
  ['unknown extra key',{...passage(),note:hostile}],
  ['string value',hostile],
  ['null value',null],
  ['array value',[passage()]],
  ['missing field',(()=>{const s=passage();delete s.complete_lines;return s})()],
  ['non-integer source',passage({source_text_chars:1200.5})],
  ['string count',passage({returned_chars:'1200'})],
  ['negative count',passage({source_text_chars:-1})],
  ['source above limit',passage({source_text_chars:60001})],
  ['string boolean',passage({full_text_returned:'true'})],
  ['numeric boolean',passage({complete_lines:1})],
  ['unknown scope',passage({source_scope:'full_text'})],
  ['source below returned',passage({source_text_chars:1199})],
  ['returned mismatch',passage({returned_chars:1199})],
  ['wrong limit',passage({limit_chars:1199})],
  ['full text over source',passage({full_text_returned:true})],
  ['scope contradicts origin',passage({source_scope:'extracted_text'})]
 ];
 for(const [label,selection] of malformed){
  const document={origin:'user_excerpt',passages:TEXT_1200,passage_selection:selection};
  assert.equal(passageSelectionValid(document),false,label+' must be invalid metadata');
  const verdict=checkReceipt(passageReceipt(TEXT_1200,selection));
  assert.equal(verdict.ok,false,label+' must be refused by the receipt check');
  assert.ok(typeof verdict.message==='string'&&verdict.message.length>0&&!verdict.message.includes(hostile),label+' must use a fixed message');
  const html=passageHtml(passageReceipt(TEXT_1200,selection));
  assert.ok(html.includes('片段范围未能核验'),label+' must show the generic range note');
  assert.ok(!html.includes(hostile),label+' must never echo invalid metadata');
 }
 assert.equal(passageSelectionValid({origin:'fetched',passages:TEXT_1200,passage_selection:passage({source_scope:'saved_excerpt'})}),false,'saved_excerpt scope cannot label extracted text');
 assert.equal(checkReceipt(passageReceipt(TEXT_1200,passage({source_scope:'saved_excerpt'}),{origin:'fetched'})).ok,false,'origin/scope mismatch is refused');
 assert.deepEqual(PASSAGE_KEYS.slice().sort(),Object.keys(passage()).sort(),'exactly six documented fields');
 console.log('PASS: passage_selection (six bounded fields, codepoint counting 1200/1201, both scopes, full/partial, truncation, legacy) and fixed panel range note.');
}
