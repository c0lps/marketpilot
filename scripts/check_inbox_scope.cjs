// Actual TSX with keyed component lifecycle, synthetic read receipts only.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createRequire}=require('node:module'),ui=createRequire(path.resolve('frontend/package.json')),ts=ui('typescript');
const source=process.env.INBOX_SCOPE_SOURCE||'frontend/src/components/NewsInbox.tsx';
const compiled=ts.transpileModule(fs.readFileSync(source,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const nodes=t=>Array.isArray(t)?t.flatMap(nodes):t&&typeof t==='object'?[t,...nodes(t.props?.children)]:[];
const text=t=>Array.isArray(t)?t.map(text).join(''):t&&typeof t==='object'?text(t.props?.children):typeof t==='string'||typeof t==='number'?String(t):'';
const button=(t,label)=>nodes(t).find(n=>n.type==='button'&&text(n)===label);
const field=(t,label)=>nodes(t).find(n=>n.props?.['aria-label']===label);
const articles=t=>nodes(t).filter(n=>n.type==='article');
const event=(id,symbol)=>({event_id:symbol+'-'+id,title:symbol+' '+id,published_at:new Date().toISOString(),first_seen_at:new Date().toISOString(),related_symbols:[symbol],sources:[],tracking:{},verification:'Fixture only'});
const payload=(stocks,events)=>({watchlist:stocks,events:events||stocks.map(s=>event('initial',s))});
function harness(){
 let data=payload(['TSLA','AAPL']),error='',current,dirty=false,effects=[],seen;
 const instances=new Map(),requests=[],Reader=function EventReader(){};
 const hooks={useState(value){const instance=current,i=instance.slot++;if(!(i in instance.state))instance.state[i]=typeof value==='function'?value():value;return[instance.state[i],next=>{next=typeof next==='function'?next(instance.state[i]):next;if(!Object.is(next,instance.state[i])){instance.state[i]=next;dirty=true}}]},useEffect(fn,values){const instance=current,i=instance.slot++;if(!instance.deps[i]||values.some((v,j)=>v!==instance.deps[i][j])){instance.deps[i]=values;effects.push(()=>{instance.cleanups[i]?.();instance.cleanups[i]=fn()})}}};
 const output={};vm.runInNewContext(compiled,{exports:output,require:name=>name==='react'?hooks:name==='../lib/api'?{useApi:()=>({data,error}),dateTime:()=> 'fixture',api:(...args)=>{requests.push(args);throw Error('read-only browsing must not call API')}}:name==='./EventReader'?{default:Reader}:name.endsWith('/FormFields')?{FormInput:'input',FormSelect:'select',FormTextarea:'textarea'}:name==='react/jsx-runtime'?ui(name):{default:()=>null},Date,Number,JSON,Math,console});
 function run(Component,props,id){seen.add(id);let instance=instances.get(id);if(!instance){instance={state:[],deps:[],cleanups:[],slot:0};instances.set(id,instance)}current=instance;instance.slot=0;const tree=Component(props);return typeof tree?.type==='function'?run(tree.type,tree.props,id+'/'+String(tree.key)):tree}
 function paint(){dirty=false;seen=new Set();const tree=run(output.default,{symbol:'TSLA',onStock(){}},'root');for(const [id,i] of instances)if(!seen.has(id)){i.cleanups.forEach(fn=>fn?.());instances.delete(id)}return tree}
 function settle(){let tree,turns=0;do{tree=paint();const jobs=effects;effects=[];jobs.forEach(fn=>fn());assert.ok(++turns<12)}while(dirty);return tree}
 return{settle,paint,requests,reader:tree=>nodes(tree).find(n=>n.type===Reader),receipt(value){data=value},error(value){error=value},close(){for(const i of instances.values())i.cleanups.forEach(fn=>fn?.())}};
}
const results=[];
function test(name,fn){try{fn();results.push({name,pass:true});console.log('PASS '+name)}catch(e){results.push({name,pass:false,error:e.message});console.error('FAIL '+name+': '+e.message)}}
test('new scope never paints a previous-scope headline',()=>{const h=harness();h.settle();h.receipt(payload(['NVDA']));const first=h.paint();assert.ok(articles(first).every(n=>!text(n).includes('TSLA')&&!text(n).includes('AAPL')));assert.match(text(h.settle()),/NVDA initial/);h.close()});
test('paused old scope and open reader cannot cross into a new scope',()=>{const h=harness();let t=h.settle();button(t,'暂停更新').props.onClick();t=h.settle();button(t,'TSLA initial').props.onClick();t=h.settle();assert.ok(h.reader(t));h.receipt(payload(['NVDA']));const first=h.paint();assert.equal(h.reader(first),undefined);t=h.settle();assert.ok(button(t,'暂停更新'));assert.match(text(t),/NVDA initial/);assert.equal(h.requests.length,0);h.close()});
test('same-scope arrivals preserve the reading snapshot until accepted',()=>{const h=harness();let t=h.settle();button(t,'TSLA initial').props.onClick();t=h.settle();h.receipt(payload(['TSLA','AAPL'],[event('new','TSLA'),event('initial','TSLA'),event('initial','AAPL')]));t=h.settle();assert.equal(articles(t).length,2);assert.ok(h.reader(t));button(t,'查看 1 条新消息').props.onClick();t=h.settle();assert.equal(articles(t).length,3);assert.match(text(t),/TSLA new/);h.close()});
test('reordering the same watchlist preserves pause and reader',()=>{const h=harness();let t=h.settle();button(t,'暂停更新').props.onClick();t=h.settle();button(t,'TSLA initial').props.onClick();h.settle();h.receipt(payload(['AAPL','TSLA']));t=h.settle();assert.ok(button(t,'恢复更新'));assert.ok(h.reader(t));h.close()});
test('removed selected stock cannot leave an invisible active filter',()=>{const h=harness();let t=h.settle();field(t,'情报股票筛选').props.onChange({target:{value:'AAPL'}});h.settle();h.receipt(payload(['NVDA']));t=h.settle();assert.equal(field(t,'情报股票筛选').props.value,'all');assert.equal(articles(t).length,1);h.close()});
test('read failures retain the current scoped snapshot and warning',()=>{const h=harness();let t=h.settle();button(t,'暂停更新').props.onClick();h.settle();h.error('fixture failure');t=h.settle();assert.equal(articles(t).length,2);assert.ok(button(t,'恢复更新'));assert.match(text(t),/刷新失败/);assert.equal(h.requests.length,0);h.close()});
test('loading then first scope displays the received events',()=>{const h=harness();h.receipt(null);assert.match(text(h.settle()),/正在加载/);h.receipt(payload(['NVDA']));assert.equal(articles(h.settle()).length,1);h.close()});
test('adding a stock resets old reader even when some events are shared',()=>{const h=harness();let t=h.settle();button(t,'TSLA initial').props.onClick();h.settle();h.receipt(payload(['TSLA','AAPL','NVDA']));assert.equal(h.reader(h.paint()),undefined);assert.equal(articles(h.settle()).length,3);h.close()});
if(process.env.INBOX_SCOPE_REPORT)fs.writeFileSync(process.env.INBOX_SCOPE_REPORT,JSON.stringify(results,null,2));
if(results.some(r=>!r.pass))process.exitCode=1;
