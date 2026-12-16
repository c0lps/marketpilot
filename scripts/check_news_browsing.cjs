// Exercise actual TSX state transitions for the news browsing list: paging,
// merged-source search, filters, six-event selection, incoming snapshots,
// symbol isolation, loading/empty/error states and reader/pause ownership.
// The payload can be replaced between renders so a stale symbol cannot hide
// behind the effect-based flush. No server mutations.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compile=file=>ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const readiness={};vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts'),{exports:readiness});

const evidencePreviewExports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:evidencePreviewExports,require:name=>name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
// One fixture event: sources are complete so the list can render the exact
// content instead of relying on a partially populated shape.
function fixtureEvent(id,title,extra={}){
 return {event_id:id,title,label:'公司',verification:'未核实',pathway:'待核查影响路径',association_note:'关联待核查',source:'Main source',source_status:'ok',sources:[{source:'Main source',url:'https://example.com/'+id},{source:id==='event-82'?'Only-Wire':'Other wire',url:'https://example.org/'+id}],published_at:new Date().toISOString(),first_seen_at:new Date().toISOString(),tracking:{},matched_scope:'company',...extra};
}
const tslaData=()=>({ticker:'TSLA',events:Array.from({length:83},(_,i)=>fixtureEvent('event-'+i,'Fixture '+String(i).padStart(3,'0'))),sources:[],limitations:[],quick_reports:[],deep_reports:[]});
const aaplData=()=>({ticker:'AAPL',events:[fixtureEvent('aapl-1','AAPL 财报超预期'),fixtureEvent('aapl-2','AAPL 新品发布'),...Array.from({length:39},(_,i)=>fixtureEvent('aapl-'+i,'AAPL 事件 '+i))],sources:[],limitations:[],quick_reports:[],deep_reports:[]});
function harness(){
 const state=[],deps=[],cleanups=[];let slot=0,effects=[],dirty=false;
 const hooks={useState(value){const i=slot++;if(!(i in state))state[i]=value;return[state[i],v=>{const next=typeof v==='function'?v(state[i]):v;if(!Object.is(next,state[i])){state[i]=next;dirty=true}}]},useRef(value){const i=slot++;return state[i]||(state[i]={current:value})},useEffect(fn,values){const i=slot++;if(!deps[i]||values.some((v,j)=>v!==deps[i][j])){deps[i]=values;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn()})}}};
 let data=tslaData(),error='';
 let props={symbol:'TSLA',mode:'news',onMode(){},onBacktest(){}};
 const api={dateTime:()=> 'fixture',useApi:key=>{if(key==='/llm-budget')return{data:{configured:false},error:''};if(typeof key==='string'&&key.startsWith('/intelligence/'))return{data,error};return{data:null,error:''}},refreshApiPrefix:()=>{throw Error('browsing must not refresh/mutate')},api:()=>{throw Error('browsing must not submit a request')}};
 const readerStub=function EventReader(){return null};
 const output={};vm.runInNewContext(compile('frontend/src/components/NewsIntelligence.tsx'),{exports:output,require:name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/llmReadiness'?readiness:name==='./EvidencePreview'?evidencePreviewExports:name==='./EventReader'?{default:readerStub}:name==='../lib/quickProgress'?{useQuickProgress:()=>({data:null,error:'',revision:'',done:false})}:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console,localStorage:{getItem:()=>''}});
 function render(){let tree,turns=0;do{dirty=false;slot=0;tree=output.default(props);const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<10)}while(dirty);return tree}
 // probe() is the same component body with the effects left unflushed: it is
 // what the user would see in the very first render after a prop/payload swap.
 function probe(){slot=0;return output.default(props)}
 return {render,probe,stock(value){props={...props,symbol:value}},replaceData(value){data=value},loading(){data=null;error=''},apiError(message){data=null;error=message},
  incoming(id='event-99',title='Fixture incoming'){data={...data,events:[fixtureEvent(id,title),...(data?.events||[])]}},
  revise(id,changes){data={...data,events:(data?.events||[]).map(e=>e.event_id===id?{...e,...changes}:e)}},
  readerStub,unmount(){cleanups.forEach(fn=>fn?.())}};
}
const nodes=tree=>Array.isArray(tree)?tree.flatMap(nodes):tree&&typeof tree==='object'?[tree,...nodes(tree.props?.children)]:[];
const text=tree=>Array.isArray(tree)?tree.map(text).join(''):tree&&typeof tree==='object'?text(tree.props?.children):typeof tree==='string'||typeof tree==='number'?String(tree):'';
const articles=tree=>nodes(tree).filter(n=>n.type==='article'&&n.props.className==='news-event');
const button=(tree,label)=>nodes(tree).find(n=>n.type==='button'&&text(n.props.children)===label);
const field=(tree,label)=>nodes(tree).find(n=>n.props?.['aria-label']===label);
const more=tree=>nodes(tree).find(n=>n.type==='button'&&text(n.props.children).startsWith('显示接下来'));
const pause=tree=>nodes(tree).find(n=>n.type==='button'&&['暂停更新','恢复更新'].includes(text(n.props.children)));
const readerOpen=(tree,stub)=>nodes(tree).find(n=>n.type===stub);
const heading=article=>{const node=nodes(article).find(n=>n.type==='h3');return node?text(node.props.children):''};
const titles=tree=>articles(tree).map(heading);

// 1) Paging, merged-source search, filters, six-event selection.
let h=harness(),tree=h.render();assert.equal(articles(tree).length,40);
assert.ok(more(tree),'40/83 shown must expose a way to reach the remaining events');
more(tree).props.onClick();tree=h.render();assert.equal(articles(tree).length,80);
assert.match(text(more(tree)),/3 条事件/);more(tree).props.onClick();tree=h.render();assert.equal(articles(tree).length,83);assert.equal(more(tree),undefined);
assert.match(text(tree),/已显示 83 \/ 83 条匹配事件/);assert.match(text(tree),/筛选仅限当前已加载/);
for(const i of [1,2,3,41,42,82]){field(tree,'选择事件 Fixture '+String(i).padStart(3,'0')).props.onChange();tree=h.render()}
assert.equal(nodes(tree).filter(n=>n.props?.checked===true&&n.props['aria-label']?.startsWith('选择事件')).length,6);
assert.equal(field(tree,'选择事件 Fixture 010').props.disabled,true,'paging must preserve six-event admission limit');
field(tree,'搜索个股事件').props.onChange({target:{value:'  only-WIRE  '}});tree=h.render();assert.equal(articles(tree).length,1);assert.match(text(articles(tree)[0]),/Fixture 082/);assert.equal(field(tree,'选择事件 Fixture 082').props.checked,true);
field(tree,'搜索个股事件').props.onChange({target:{value:'Fixture'}});tree=h.render();assert.equal(articles(tree).length,40,'filter change resets the display limit');
more(tree).props.onClick();tree=h.render();field(tree,'新闻观察窗口').props.onChange({target:{value:'30'}});tree=h.render();assert.equal(articles(tree).length,40,'time window change resets paging');
h.unmount();

// 2) Same-symbol incoming events keep the frozen snapshot until an explicit click;
//    identity is event_id, never title/source/time.
h=harness();tree=h.render();more(tree).props.onClick();tree=h.render();
h.incoming();tree=h.render();assert.equal(articles(tree).length,80,'background arrivals preserve the current snapshot and position');
assert.ok(button(tree,'查看 1 条新消息'));button(tree,'查看 1 条新消息').props.onClick();tree=h.render();
assert.equal(articles(tree).length,40);assert.equal(titles(tree)[0],'Fixture incoming');
more(tree).props.onClick();tree=h.render();
h.incoming('event-100','Fixture 000');tree=h.render();
assert.ok(button(tree,'查看 1 条新消息'),'a same title with a new event id is still a new message');
button(tree,'查看 1 条新消息').props.onClick();tree=h.render();
assert.equal(titles(tree).filter(t=>t==='Fixture 000').length,2,'both same-title events are listed');
h.revise('event-1',{title:'Fixture 001 revised'});tree=h.render();
assert.equal(button(tree,'查看 1 条新消息'),undefined,'a changed title on a known id is not a new message');
assert.ok(titles(tree).includes('Fixture 001 revised'),'a same-id content update is not an arrival and is applied in place');
h.unmount();

// 3) First render after a symbol switch (effects unflushed) must already mask the
//    old stock's snapshot and payload.
h=harness();tree=h.render();assert.equal(articles(tree).length,40);
h.stock('AAPL');h.replaceData(aaplData());const probeTree=h.probe();
assert.equal(titles(probeTree).some(t=>t.includes('Fixture')),false,'old stock titles leaked before effects ran');
assert.equal(titles(probeTree)[0],'AAPL 财报超预期');
h.render();h.unmount();

// 4) Loading, stale old-ticker payload, empty list and error without a valid
//    current-stock payload: no old-stock content, no phantom new-message button.
h=harness();h.render();
h.stock('AAPL');h.loading();tree=h.probe();
assert.equal(articles(tree).length,0);assert.equal(titles(tree).some(t=>t.includes('Fixture')),false);assert.match(text(tree),/正在读取后台新闻/);
assert.equal(button(tree,'查看 1 条新消息'),undefined,'no current snapshot means no new-message button');
h.replaceData(tslaData());tree=h.probe();
assert.equal(articles(tree).length,0,'a late TSLA payload is rejected for AAPL');assert.equal(titles(tree).some(t=>t.includes('Fixture')),false);
assert.equal(button(tree,'查看 1 条新消息'),undefined);
h.replaceData({ticker:'AAPL',events:[],sources:[],limitations:[],quick_reports:[],deep_reports:[]});tree=h.probe();
assert.equal(articles(tree).length,0);assert.match(text(tree),/当前窗口暂无匹配条目/);
h.apiError('boom');tree=h.probe();
assert.match(text(tree),/新闻状态读取失败，当前标的没有可用事件/);assert.match(text(tree),/boom/);
tree=h.render();assert.equal(titles(tree).some(t=>t.includes('Fixture')),false);
h.unmount();

// 5) A -> B -> A: every visit shows only its own stock.
h=harness();tree=h.render();h.stock('AAPL');h.replaceData(aaplData());tree=h.render();
assert.equal(titles(tree)[0],'AAPL 财报超预期');assert.equal(titles(tree).some(t=>t.includes('Fixture')),false);
h.stock('TSLA');h.replaceData(tslaData());tree=h.render();
assert.equal(articles(tree).length,40);assert.equal(titles(tree)[0],'Fixture 000');assert.equal(titles(tree).some(t=>t.includes('AAPL')),false);
h.unmount();

// 6) Pause belongs to one symbol: pausing TSLA must not pause AAPL, and the
//    explicit click while paused still replaces the snapshot and resets paging.
h=harness();tree=h.render();pause(tree).props.onClick();tree=h.render();
assert.equal(pause(tree).props['aria-pressed'],true);assert.equal(text(pause(tree)),'恢复更新');
h.incoming();tree=h.render();assert.equal(articles(tree).length,40,'paused keeps the snapshot');
assert.ok(button(tree,'查看 1 条新消息'));button(tree,'查看 1 条新消息').props.onClick();tree=h.render();
assert.equal(titles(tree)[0],'Fixture incoming');
h.stock('AAPL');h.replaceData(aaplData());tree=h.render();
assert.equal(pause(tree).props['aria-pressed'],false,'pause state must not follow the symbol');assert.equal(text(pause(tree)),'暂停更新');
assert.equal(titles(tree)[0],'AAPL 财报超预期');
h.unmount();

// 7) A reader opened on one symbol is never passed to another symbol's render.
h=harness();tree=h.render();
const firstOpen=nodes(tree).find(n=>n.type==='button'&&n.props.className==='event-open');firstOpen.props.onClick();tree=h.render();
const open=readerOpen(tree,h.readerStub);assert.ok(open,'reader opens for TSLA');assert.equal(open.props.symbol,'TSLA');
h.stock('AAPL');h.replaceData(aaplData());tree=h.probe();
assert.equal(readerOpen(tree,h.readerStub),undefined,'old reader must not render under AAPL before effects');
tree=h.render();assert.equal(readerOpen(tree,h.readerStub),undefined,'old reader stays closed after effects');
h.unmount();

console.log('PASS: 83 条分页可达；合并来源/大小写/空格搜索；筛选与窗口重置分页；六选上限；同股后台新消息冻结位置并按 event_id 计数（同标题新ID计数、同ID改标题不计数）；切股首次渲染即屏蔽旧快照/旧payload；加载中/旧ticker回执/空列表/错误均有诚实空态且无新消息按钮；A→B→A 隔离；paused 与 reader 不跨 symbol；浏览路径不产生 API 变更');
