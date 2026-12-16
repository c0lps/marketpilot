// Offline interaction check for the independent TradingView reference tab.
// It transpiles the real TSX (TradingViewHistory.tsx + StockWorkspace.tsx) with
// local TypeScript and stubs React/useApi: no backend, no network, no worker,
// no model, no production data. It checks real component logic, not strings.
const assert=require('node:assert/strict'),fs=require('node:fs'),ts=require('../frontend/node_modules/typescript');

// ---------------------------------------------------------------- React stub
let bucket=null,cursor=0;
function useState(initial){const index=cursor++;if(!(index in bucket))bucket[index]=typeof initial==='function'?initial():initial;return [bucket[index],value=>{bucket[index]=typeof value==='function'?value(bucket[index]):value}]}
function useEffect(){cursor++}
function useMemo(factory){cursor++;return factory()}
function lazy(factory){const source=String(factory),match=source.match(/require\('([^']+)'\)/),label=match?match[1]:'lazy';function Lazy(props){return {type:'Lazy',props:{__label:label,...props}}}Lazy.__label=label;return Lazy}
const memo=component=>component,Suspense=props=>props.children;
const React={useState,useEffect,useMemo,lazy,memo,Suspense};
const jsx=(type,props,key)=>({type,props,key});const jsxRuntime={jsx,jsxs:jsx,Fragment:'Fragment'};
const icons=new Proxy({},{get:()=>function Icon(){return null}});
const FormInput=props=>({type:'input',props}),FormSelect=props=>({type:'select',props});
globalThis.localStorage={getItem:()=>null,setItem(){},removeItem(){}};

// ------------------------------------------------------------- tree helpers
function children(node){const value=node?.props?.children;return Array.isArray(value)?value:value===undefined?[]:[value]}
function texts(node,out=[]){if(node===null||node===undefined||typeof node==='boolean')return out;if(typeof node==='string'||typeof node==='number'){out.push(String(node));return out}if(Array.isArray(node)){node.forEach(child=>texts(child,out));return out}if(node.props)texts(node.props.children,out);return out}
function find(node,predicate,out=[]){if(!node||typeof node!=='object')return out;if(Array.isArray(node)){node.forEach(child=>find(child,predicate,out));return out}if(node.props&&predicate(node))out.push(node);if(node.props)find(node.props.children,predicate,out);return out}
function text(tree){return texts(tree).join('|')}
function metaValue(tree,label){const list=find(tree,node=>node.type==='dl'&&String(node.props?.className||'').includes('tv-history-meta'))[0];if(!list)return undefined;for(const row of children(list)){const cells=children(row),term=cells.find(cell=>cell?.type==='dt');if(term&&texts(term).join('')===label){const value=cells.find(cell=>cell?.type==='dd');return texts(value).join('')}}return undefined}
function button(tree,label){return find(tree,node=>node.type==='button'&&texts(node.props?.children).join('')===label)[0]}

// ------------------------------------------------------------- module loader
function load(file,overrides){const modules={'react':React,'react/jsx-runtime':jsxRuntime,'lucide-react':icons,'./../lib/FormFields':{FormInput,FormSelect},...overrides};
 const code=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod={exports:{}};new Function('require','module','exports',code)(id=>{if(!(id in modules))throw new Error('unexpected import: '+id);return modules[id]},mod,mod.exports);return mod.exports.default}
const stub=label=>{const Component=function Stub(){return null};Component.__label=label;return Component};
const mod=label=>({__esModule:true,default:stub(label)});

// =================================================== TradingViewHistory.tsx
const tvCalls=[],snapshots=new Map();
const tvApi={useApi:(path,period)=>{tvCalls.push([path,period]);const snapshot=snapshots.get(path);return snapshot?{data:snapshot.data,error:snapshot.error||''}:{data:null,error:''}},dateTime:value=>value?`TIME(${value})`:'—'};
const TV=load('frontend/src/components/TradingViewHistory.tsx',{'../lib/api':tvApi,'./StockChart':mod('./StockChart'),'./tradingViewHistory.css':{}});
const tvHooks=[];const renderTV=symbol=>{bucket=tvHooks;cursor=0;return TV({symbol})};
const chartProps=tree=>find(tree,node=>node.type?.__label==='./StockChart')[0]?.props;
const DAY=86400,base=1760702400;
const bar=(time,open,high,low,close,volume,closed=true)=>({time,open,high,low,close,volume,available_at:time+DAY,availability_basis:'bar_end',closed_when_fetched:closed});
function tvOk(){return {status:'ok',source:'TradingView reference (anonymous; BATS)',retrieved_at:'2026-10-19T06:00:00+00:00',timestamp:'2026-10-18T20:00:00+00:00',delay:'unknown',delay_level:'unknown',data:{ticker:'AAPL',interval:'1d',
 bars:[bar(base-3*DAY,100,105,99,104,0),bar(base-2*DAY,104,108,103,107,1200),bar(base-DAY,107,109,105,108,900,false)],
 meta:{currency:'USD',requested_symbol:'NASDAQ:AAPL',actual_symbol:'BATS:AAPL',listing_exchange:'NASDAQ',market_data_exchange:'BATS',timezone:'America/New_York',requested_adjustment:'splits',requested_session:'extended',returned_session:'regular',subsession_id:'regular',authentication:'anonymous'},
 indicators:{latest:{rsi14:55},series:{ma20:[{time:base-3*DAY,value:101}]}}}}}
const tvPath=(symbol,interval)=>`/history/${symbol}?interval=${interval}&provider=tradingview`;

// 1. Default 1d subscription: anonymous TradingView path only, loading first.
let tree=renderTV('AAPL');
assert.deepEqual(tvCalls,[[tvPath('AAPL','1d'),60000]],'default interval subscribes the TV provider path at 60s');
assert.ok(!chartProps(tree),'no chart before a receipt');
assert.ok(text(tree).includes('正在读取 TradingView 对照K线'),'loading state before receipt');

// 2. Successful receipt renders StockChart with the returned bars/indicators only.
snapshots.set(tvPath('AAPL','1d'),{data:tvOk()});tree=renderTV('AAPL');
let props=chartProps(tree);assert.ok(props,'chart rendered for a matching ok receipt');
assert.equal(props.interval,'1d');assert.equal(props.averages,true,'daily averages are on');
assert.equal(props.bars.length,3,'exactly the returned bars');assert.equal(props.bars[0].volume,0,'zero volume is kept as zero');
assert.deepEqual(props.indicators.latest,{rsi14:55});assert.ok(!('symbol'in props.extra),'chart must not receive a symbol, so no default layout key is written');
let copy=text(tree);
for(const expected of ['BATS','NASDAQ','USD','anonymous（匿名）','splits','extended','regular','未核验','最后K线起始时间','获取于','TIME(2026-10-19T06:00:00+00:00)','非最后成交时间','未完成K线：1 根','不构成授权或审计证明','不改变默认 Yahoo 图表','独立对照视图'])assert.ok(copy.includes(expected),'missing copy: '+expected);
assert.equal(metaValue(tree,'行情数据交易所'),'BATS','market data exchange is BATS, not relabelled');
assert.equal(metaValue(tree,'上市交易所'),'NASDAQ','listing exchange stays separate');
assert.equal(metaValue(tree,'实际代码'),'BATS:AAPL');
assert.equal(metaValue(tree,'请求复权'),'splits');
assert.equal(metaValue(tree,'请求时段'),'extended');
assert.equal(metaValue(tree,'延迟'),'未核验','unknown delay is labelled as unverified');

// 3. Every one of the six periods changes the actual request path.
for(const [label,interval]of [['1分钟','1m'],['5分钟','5m'],['15分钟','15m'],['1小时','1h'],['日K','1d'],['周K','1wk']]){
 const target=button(tree,label);assert.ok(target,'missing period button '+label);target.props.onClick();tree=renderTV('AAPL');
 assert.equal(tvCalls.at(-1)[0],tvPath('AAPL',interval),'period '+label+' requests '+interval);
}
assert.equal(button(tree,'周K').props['aria-pressed'],true,'selected period is reflected');

// 4. 1m turns averages off; still only the matching receipt is charted.
snapshots.set(tvPath('AAPL','1wk'),{data:{...tvOk(),data:{...tvOk().data,interval:'1wk'}}});
button(tree,'1分钟').props.onClick();tree=renderTV('AAPL');
assert.equal(tvCalls.at(-1)[0],tvPath('AAPL','1m'));
assert.ok(!chartProps(tree),'a 1m request has no receipt yet, so the 1wk chart is not reused');
snapshots.set(tvPath('AAPL','1m'),{data:{...tvOk(),data:{...tvOk().data,interval:'1m'}}});
tree=renderTV('AAPL');props=chartProps(tree);
assert.equal(props.interval,'1m');assert.equal(props.averages,false,'1m averages are off');
button(tree,'日K').props.onClick();tree=renderTV('AAPL');

// 5. Changing symbol never shows the previous symbol's receipt or metadata.
const before=tvCalls.length;tree=renderTV('MSFT');
assert.equal(tvCalls.at(-1)[0],tvPath('MSFT','1d'),'symbol change requests the new symbol');
assert.equal(tvCalls.length,before+1);
assert.ok(!chartProps(tree),'old AAPL bars are never shown for MSFT');
assert.ok(!text(tree).includes('BATS:AAPL'),'old metadata is not shown for MSFT');
assert.ok(text(tree).includes('正在读取 TradingView 对照K线'));

// 6. A receipt whose symbol/interval does not match the current selection is dropped.
const cross=tvOk();cross.data={...cross.data,interval:'1h'};
snapshots.set(tvPath('MSFT','1d'),{data:cross});tree=renderTV('MSFT');
assert.ok(!chartProps(tree),'cross-interval receipt must not draw');
assert.ok(text(tree).includes('回执的股票或周期与当前选择不一致'),'mismatch is explained plainly');
const wrongTicker=tvOk();wrongTicker.data={...wrongTicker.data,ticker:'AAPL'};
snapshots.set(tvPath('MSFT','1d'),{data:wrongTicker});tree=renderTV('MSFT');
assert.ok(!chartProps(tree),'cross-symbol receipt must not draw');
assert.ok(!text(tree).includes('BATS:AAPL'),'a rejected receipt must not expose old-source metadata');

// 7. Empty / unavailable results keep an explicit reason and draw nothing.
snapshots.set(tvPath('MSFT','1d'),{data:{status:'unavailable',source:'TradingView reference (anonymous)',retrieved_at:'2026-10-19T06:00:00+00:00',timestamp:null,delay_level:'unknown',data:{ticker:'MSFT',interval:'1d',bars:[],reason:'TradingView 匿名历史行情暂不可用（PROVIDER_ERROR）。'}}});
tree=renderTV('MSFT');
assert.ok(!chartProps(tree));assert.ok(text(tree).includes('暂不可用（PROVIDER_ERROR）'),'unavailable reason shown');
snapshots.set(tvPath('MSFT','1d'),{data:{status:'ok',source:'TradingView reference (anonymous)',retrieved_at:'2026-10-19T06:00:00+00:00',timestamp:null,delay_level:'unknown',data:{ticker:'MSFT',interval:'1d',bars:[],reason:'TradingView 未返回该周期的历史K线。'}}});
tree=renderTV('MSFT');
assert.ok(!chartProps(tree));assert.ok(text(tree).includes('未返回该周期的历史K线'),'empty result reason shown');

// 8. Stale cache is labelled and never presented as current.
const stale={...tvOk(),status:'stale',data:{...tvOk().data,ticker:'MSFT'}};snapshots.set(tvPath('MSFT','1d'),{data:stale});tree=renderTV('MSFT');
assert.ok(chartProps(tree),'a stale receipt may still be shown as last result');
assert.ok(text(tree).includes('过期缓存（stale）'),'stale cache is labelled');

// 9. A refresh error keeps the last valid bars but says it is stale.
const failure={...tvOk(),data:{...tvOk().data,ticker:'MSFT'}};
snapshots.set(tvPath('MSFT','1d'),{data:failure,error:'network unavailable'});tree=renderTV('MSFT');
assert.ok(chartProps(tree),'last valid bars are retained after a refresh error');
copy=text(tree);
assert.ok(copy.includes('刷新失败，显示上次结果')&&copy.includes('network unavailable'),'refresh failure labelled with the retained result');
snapshots.set(tvPath('MSFT','1d'),{data:null,error:'请求超时'});tree=renderTV('MSFT');
assert.ok(!chartProps(tree));assert.ok(text(tree).includes('读取失败')&&text(tree).includes('请求超时'),'error without data shows a clear failure');

// 10. Unknown metadata stays — and is not confused with a real zero.
const unknown=tvOk();unknown.data={...unknown.data,meta:{currency:null,requested_symbol:'NASDAQ:AAPL',actual_symbol:'BATS:AAPL',listing_exchange:null,market_data_exchange:'BATS',authentication:'anonymous',requested_adjustment:'splits',requested_session:'extended',returned_session:null,subsession_id:null}};
snapshots.set(tvPath('AAPL','1d'),{data:unknown});tree=renderTV('AAPL');
assert.equal(metaValue(tree,'子时段'),'—');assert.equal(metaValue(tree,'计价币种'),'—');assert.equal(metaValue(tree,'返回时段'),'—');
assert.equal(metaValue(tree,'行情数据交易所'),'BATS','known exchange survives missing siblings');

// New source bars update the existing chart instead of resetting its viewport.
snapshots.set(tvPath('AAPL','1d'),{data:tvOk()});tree=renderTV('AAPL');
const beforeChart=find(tree,node=>node.type?.__label==='./StockChart')[0];
const nextBar=tvOk();nextBar.timestamp='2026-10-20T13:30:00Z';nextBar.data.bars.push(bar(base,108,111,107,110,800));
snapshots.set(tvPath('AAPL','1d'),{data:nextBar});tree=renderTV('AAPL');
const afterChart=find(tree,node=>node.type?.__label==='./StockChart')[0];
assert.equal(afterChart.key,beforeChart.key,'new bar must preserve the mounted chart identity');
assert.equal(afterChart.props.bars.length,beforeChart.props.bars.length+1,'new source bar reaches existing chart');

// ======================================================= StockWorkspace.tsx
const swCalls=[];
const swApi={useApi:(path,period)=>{swCalls.push([path,period]);return path&&path.startsWith('/history/')?{data:{data:{bars:[bar(base,1,2,.5,1.5,10)],indicators:{}}},error:''}:{data:null,error:''}},useQuote:()=>({data:{},error:'',notice:''}),money:()=>'—',pct:()=>'',tone:()=>'',signed:()=>'',dateTime:()=>'',dateET:()=>''};
const SW=load('frontend/src/components/StockWorkspace.tsx',{'../lib/api':swApi,
 './ChartWorkbench':mod('./ChartWorkbench'),'./MultiTimeframeStudy':mod('./MultiTimeframeStudy'),'./CatalystCalendar':mod('./CatalystCalendar'),
 './StockStrategyPanel':mod('./StockStrategyPanel'),'./DataSource':mod('./DataSource'),'./WatchTools':mod('./WatchTools'),'./NewsSummary':mod('./NewsSummary'),
 './NewsIntelligence':mod('./NewsIntelligence'),'./FundsFlow':mod('./FundsFlow'),'./TradingViewHistory':mod('./TradingViewHistory')});
const swHooks=[];const preferences={groups:{},aliases:{},groupNames:['核心']};
const swProps={preferences,onPreferences(){},onReorder(){},symbol:'AAPL',symbols:['AAPL','MSFT'],quotes:{},onSelect(){},onAdd:()=>true,onRemove(){},onResearch(){},onBacktest(){},backtestBusy:false,onAlert(){},onOptions(){},connected:false};
const renderSW=symbol=>{bucket=swHooks;cursor=0;return SW({...swProps,symbol})};
const labelled=(tree,label)=>find(tree,node=>node.type?.__label===label);
const tvLazy=tree=>find(tree,node=>node.type?.__label==='./TradingViewHistory');

// 11. First screen stays on the default tab: no TV component, no TV request.
swCalls.length=0;tree=renderSW('AAPL');
assert.equal(tvLazy(tree).length,0,'default tab must not mount the TV component');
assert.ok(!swCalls.some(([path])=>typeof path==='string'&&path.includes('provider=tradingview')),'first screen makes zero TV requests');
assert.ok(swCalls.some(([path,period])=>path==='/history/AAPL?interval=1d'&&period===60000),'default Yahoo history is still the only history request');
assert.ok(swCalls.every(([path])=>typeof path!=='string'||!path.startsWith('/chart-view')),'never requests /chart-view');

// 12. Selecting the tab mounts the component with the current symbol and
//     pauses the default Yahoo history subscription.
const tab=button(tree,'TradingView对照');assert.ok(tab,'TradingView对照 tab exists');
tab.props.onClick();swCalls.length=0;tree=renderSW('AAPL');
let mounted=tvLazy(tree);assert.equal(mounted.length,1,'TV component mounts only after selecting the tab');assert.equal(mounted[0].props.symbol,'AAPL');
assert.equal(labelled(tree,'./NewsSummary').length,0,'TV tab does not mount NewsSummary');
assert.equal(labelled(tree,'./ChartWorkbench').length,0,'TV tab does not mount the main chart workbench');
assert.ok(swCalls.some(([path])=>path===null),'default Yahoo history is paused on the TV tab');
assert.ok(!swCalls.some(([path,period])=>path==='/history/AAPL?interval=1d'&&period===60000),'no Yahoo history request while TV tab is open');
assert.ok(swCalls.every(([path])=>typeof path!=='string'||!path.includes('provider=tradingview')||path.startsWith('/history/')),'only the TV component may use the reference provider');

// 13. Leaving the tab unmounts the component and restores the default history.
tree=renderSW('AAPL');button(tree,'行情与指标').props.onClick();swCalls.length=0;tree=renderSW('AAPL');
assert.equal(tvLazy(tree).length,0,'switching away unmounts the TV component');
assert.ok(swCalls.some(([path,period])=>path==='/history/AAPL?interval=1d'&&period===60000),'default history resumes after leaving');

// 14. Switching symbols on the TV tab keeps the tab and updates the symbol.
tree=renderSW('AAPL');button(tree,'TradingView对照').props.onClick();tree=renderSW('AAPL');
tree=renderSW('MSFT');mounted=tvLazy(tree);
assert.equal(mounted.length,1,'TV tab survives a symbol change');assert.equal(mounted[0].props.symbol,'MSFT','TV component receives the new symbol');

console.log('PASS: TV tab mounts on demand only; six intervals request distinct provider paths; cross-symbol/interval receipts are dropped; BATS/anonymous/unknown-delay/last-bar-start copy; empty/unavailable reasons; stale cache and refresh-error retention labelled; no TV request on first screen and no /chart-view; unmount on tab switch');
