// Exercise actual TSX callbacks with delayed accepted jobs, no backend/model.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const compiled=ts.transpileModule(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const readiness={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/lib/llmReadiness.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{exports:readiness});

const evidencePreviewExports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,{exports:evidencePreviewExports,require:name=>name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
function harness(mode='deep'){
 const state=[],deps=[],cleanups=[],calls=[],refreshes=[],modes=[],paths=[];let slot=0,effects=[],dirty=false;
 const hooks={useState(value){const i=slot++;if(!(i in state))state[i]=value;return[state[i],v=>{const next=typeof v==='function'?v(state[i]):v;if(!Object.is(next,state[i])){state[i]=next;dirty=true}}]},useRef(value){const i=slot++;return state[i]||(state[i]={current:value})},useEffect(fn,values){const i=slot++;if(!deps[i]||values.some((v,j)=>v!==deps[i][j])){deps[i]=values;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn()})}}};
 const event={event_id:'event-1',title:'Tesla deliveries',published_at:new Date().toISOString(),sources:[],tracking:{}};
 const history=['saved-one','chosen-history'].map(id=>({id,ticker:'TSLA',status:'completed',created_at:new Date().toISOString()}));
 const data={ticker:'TSLA',events:[event],sources:[],limitations:[],quick_reports:[],deep_reports:history};
 let props={symbol:'TSLA',mode,onMode:value=>modes.push(value),onBacktest(){}};
 let budget={configured:true,paused:false,needs_review:false,daily_limit:'1',remaining:'1'},budgetError='';
 const api={dateTime:()=> 'fixture',useApi:key=>{paths.push(key);return key==='/llm-budget'?{data:budget,error:budgetError}:{error:'',data:key?.startsWith('/intelligence/')?{...data,ticker:props.symbol}:key?.startsWith('/tasks/')?{id:key.slice(7),ticker:props.symbol,status:'completed',evidence:[]}:null}},refreshApiPrefix:key=>refreshes.push(key),api:(...args)=>new Promise((resolve,reject)=>calls.push({args,resolve,reject}))};
 const output={};
 vm.runInNewContext(compiled,{exports:output,require:name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/llmReadiness'?readiness:name==='./EvidencePreview'?evidencePreviewExports:name==='../lib/quickProgress'?{useQuickProgress:()=>({data:null,error:'',revision:'',done:false})}:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console,localStorage:{getItem:()=>''}});
 function render(){let tree,turns=0;do{dirty=false;slot=0;tree=output.default(props);const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<10)}while(dirty);return tree}
 return{render,calls,refreshes,modes,paths,unmount(){cleanups.forEach(fn=>fn?.())},mode(value){props={...props,mode:value}},symbol(value){props={...props,symbol:value}},quickReports(value){data.quick_reports=value},budget(value,error=''){budget=value;budgetError=error}};
}
function nodes(tree){return Array.isArray(tree)?tree.flatMap(nodes):tree&&typeof tree==='object'?[tree,...nodes(tree.props?.children)]:[]}
const button=(tree,label)=>nodes(tree).find(n=>n.type==='button'&&n.props.children===label);
const receipt={id:'accepted-tsla-job',ticker:'TSLA',status:'queued'};
(async()=>{
 let h=harness(),tree=h.render(),pending=button(tree,'生成深度解析').props.onClick();
 h.unmount();h.calls[0].resolve(receipt);await pending;
 assert.deepEqual(h.modes,[],'unmounted TSLA action must not navigate its still-mounted parent');
 assert.deepEqual(h.refreshes,[],'late unmounted results must not refresh another active screen');
 assert.equal(h.calls.length,1,'navigation must not cancel/restart the accepted backend task');

 h=harness();tree=h.render();pending=button(tree,'生成深度解析').props.onClick();
 h.mode('news');h.render();h.calls[0].resolve(receipt);await pending;
 assert.deepEqual(h.modes,[],'late deep acceptance must respect the user choosing news');h.unmount();

 h=harness();tree=h.render();pending=button(tree,'生成深度解析').props.onClick();
 nodes(tree).find(n=>n.props?.['aria-label']==='选择已保存深度报告').props.onChange({target:{value:'chosen-history'}});
 h.render();h.calls[0].resolve(receipt);await pending;h.render();
 assert.equal(h.paths.filter(p=>p?.startsWith('/tasks/')).at(-1),'/tasks/chosen-history','manual report selection wins over late acceptance');h.unmount();

 h=harness();tree=h.render();const start=button(tree,'生成深度解析').props.onClick;
 pending=start();const duplicate=start();assert.equal(h.calls.length,1,'rapid duplicate handlers must admit one mutation');
 h.calls[0].resolve(receipt);await Promise.all([pending,duplicate]);h.render();
 assert.equal(h.paths.filter(p=>p?.startsWith('/tasks/')).at(-1),'/tasks/accepted-tsla-job','valid current action still follows its job');h.unmount();

 h=harness();tree=h.render();pending=button(tree,'生成深度解析').props.onClick();
 h.calls[0].resolve({...receipt,ticker:'AAPL'});await pending;tree=h.render();
 assert.equal(h.paths.includes('/tasks/accepted-tsla-job'),false,'wrong-stock receipt cannot become the tracked task');
 assert.ok(nodes(tree).some(n=>n.props?.role==='status'&&String(n.props.children).includes('标的')));h.unmount();

 h=harness();tree=h.render();pending=button(tree,'生成深度解析').props.onClick();
 h.symbol('AAPL');h.render();h.calls[0].resolve(receipt);await pending;tree=h.render();
 assert.equal(h.paths.includes('/tasks/accepted-tsla-job'),false);assert.deepEqual(h.refreshes,[]);
 pending=button(tree,'生成深度解析').props.onClick();assert.equal(h.calls.length,2,'new stock remains usable');
 h.calls[1].resolve({id:'aapl-job',ticker:'AAPL',status:'queued'});await pending;h.render();
 assert.equal(h.paths.filter(p=>p?.startsWith('/tasks/')).at(-1),'/tasks/aapl-job');h.unmount();

 h=harness();tree=h.render();pending=button(tree,'生成深度解析').props.onClick();
 h.quickReports([{id:'quick-existing',ticker:'TSLA',status:'running'}]);h.mode('news');tree=h.render();
 const stopping=button(tree,'停止快析').props.onClick();assert.equal(h.calls.length,2);
 h.calls[0].reject(new Error('late deep failure'));await pending;tree=h.render();
 assert.equal(button(tree,'停止快析').props.disabled,true,'late older finally must not clear the active cancellation');
 assert.equal(nodes(tree).some(n=>n.props?.children==='late deep failure'),false);
 h.calls[1].resolve({id:'quick-existing',ticker:'TSLA',status:'cancelled'});await stopping;
 tree=h.render();assert.ok(nodes(tree).some(n=>n.props?.children==='停止请求已处理，请查看任务状态。'));h.unmount();

 h=harness();tree=h.render();pending=button(tree,'生成深度解析').props.onClick();h.unmount();
 h.calls[0].reject(new Error('late unmounted error'));await pending;assert.deepEqual(h.refreshes,[]);

 h=harness();h.budget({configured:false});tree=h.render();
 assert.equal(button(tree,'生成深度解析').props.disabled,true);await button(tree,'生成深度解析').props.onClick();assert.equal(h.calls.length,0,'handler guard also rejects new paid analysis');
 h.mode('news');tree=h.render();pending=button(tree,'读取已有快析').props.onClick();
 assert.equal(h.calls[0].args[0],'/intelligence/TSLA/quick-cache');assert.equal(h.calls[0].args[2],'GET');
 h.calls[0].resolve({ticker:'TSLA',status:'miss',report:null,read_only:true,llm_calls:false,task_started:false});await pending;
 tree=h.render();assert.ok(nodes(tree).some(n=>String(n.props?.children).includes('未创建任务、未调用模型')));assert.equal(h.calls.length,1);h.unmount();

 h=harness('news');h.budget({configured:false});tree=h.render();pending=button(tree,'读取已有快析').props.onClick();
 const cached={id:'old-report',ticker:'TSLA',status:'completed',created_at:'2026-01-01T00:00:00Z',result:{summary:'original cached summary',facts:[],scenarios:[],limitations:[]}};
 h.calls[0].resolve({ticker:'TSLA',status:'hit',report:cached,read_only:true,llm_calls:false,task_started:false});await pending;
 tree=h.render();assert.ok(nodes(tree).some(n=>n.props?.children==='original cached summary'));
 assert.ok(nodes(tree).some(n=>n.type==='h3'&&Array.isArray(n.props.children)&&n.props.children.includes('已读取的快析')));h.unmount();
 // The same material form is available in news/deep while paid analysis is paused.
 function draft(h){let t=h.render();for(const [label,value] of [['公开材料标题','Tesla public post excerpt'],['公开材料原始链接','https://x.com/example/status/12345'],['公开材料摘录','Public opinion about Tesla margins, unverified and synthetic for this UI test.']])nodes(t).find(n=>n.props?.['aria-label']===label).props.onChange({target:{value}});return h.render()}
 h=harness('news');h.budget({configured:false});tree=h.render();assert.ok(nodes(tree).some(n=>n.type==='summary'&&n.props.children==='添加公开材料 / X、Reddit 摘录'));
 assert.equal(button(tree,'保存摘录（不调用模型）').props.disabled,true);
 tree=draft(h);assert.equal(button(tree,'保存摘录（不调用模型）').props.disabled,false);pending=button(tree,'保存摘录（不调用模型）').props.onClick();
 assert.equal(h.calls.length,1);assert.equal(h.calls[0].args[0],'/intelligence/TSLA/material');assert.ok(h.calls[0].args[1].text.includes('synthetic'));
 h.symbol('AAPL');tree=h.render();for(const label of ['公开材料标题','公开材料原始链接','公开材料摘录'])assert.equal(nodes(tree).find(n=>n.props?.['aria-label']===label).props.value,'','draft must not move to a different ticker');
 assert.equal(button(tree,'保存摘录（不调用模型）').props.disabled,true);h.calls[0].resolve({status:'saved',event_id:'fixture'});await pending;h.render();assert.deepEqual(h.refreshes,[],'late TSLA save does not refresh AAPL');assert.equal(h.calls.length,1);h.unmount();
 h=harness('news');h.budget({configured:false});tree=draft(h);pending=button(tree,'保存摘录（不调用模型）').props.onClick();h.calls[0].resolve({status:'saved',event_id:'fixture'});await pending;tree=h.render();assert.ok(nodes(tree).some(n=>String(n.props.children).includes('本地证据库')));assert.equal(h.calls.length,1,'saving never chains an analysis request');
 h.mode('deep');assert.equal(nodes(h.render()).filter(n=>n.type==='summary'&&n.props.children==='添加公开材料 / X、Reddit 摘录').length,1);h.mode('summary');assert.equal(button(h.render(),'保存摘录（不调用模型）'),undefined);h.unmount();
 console.log('PASS: async ownership/history/fee/cache guards; social excerpts in news/deep, fee-free save only, ticker-bound drafts and late receipts.');
})().catch(error=>{console.error(error);process.exitCode=1});
