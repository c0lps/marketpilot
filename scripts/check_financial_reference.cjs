// Offline interaction check for the "财务参考" (standardized financial reference) tab.
// It transpiles the real TSX (FinancialReference.tsx + StockWorkspace.tsx) with the
// local TypeScript compiler and stubs React/useApi: no backend, no network, no worker,
// no model, no production data. It asserts real component state transitions, not
// source-code strings. Request counting follows the subscription path, not per-render
// useApi calls (a re-render of the same path is not a new request).
const assert=require('node:assert/strict'),fs=require('node:fs'),ts=require('../frontend/node_modules/typescript');

// --------------------------------------------------------------- React stub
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
function children(node){const value=node?.props?.children;const list=Array.isArray(value)?value:value===undefined?[]:[value];return list.flat(Infinity)}
function texts(node,out=[]){if(node===null||node===undefined||typeof node==='boolean')return out;if(typeof node==='string'||typeof node==='number'){out.push(String(node));return out}if(Array.isArray(node)){node.forEach(child=>texts(child,out));return out}if(node.props)texts(node.props.children,out);return out}
function find(node,predicate,out=[]){if(!node||typeof node!=='object')return out;if(Array.isArray(node)){node.forEach(child=>find(child,predicate,out));return out}if(node.props&&predicate(node))out.push(node);if(node.props)find(node.props.children,predicate,out);return out}
function text(tree){return texts(tree).join('')}
function button(tree,label){return find(tree,node=>node.type==='button'&&texts(node.props?.children).join('')===label)[0]}
function table(tree){return find(tree,node=>node.type==='table')[0]}
function bodyRows(tree){const body=find(tree,node=>node.type==='tbody')[0];return body?children(body):[]}
function cells(row){return children(row)}
function metaValue(tree,className,label){const list=find(tree,node=>node.type==='dl'&&String(node.props?.className||'').includes(className))[0];if(!list)return undefined;for(const row of children(list)){const group=children(row),term=group.find(cell=>cell?.type==='dt');if(term&&texts(term).join('')===label){const value=group.find(cell=>cell?.type==='dd');return texts(value).join('')}}return undefined}

// ------------------------------------------------------------ module loader
function load(file,overrides){const modules={'react':React,'react/jsx-runtime':jsxRuntime,'lucide-react':icons,'./../lib/FormFields':{FormInput,FormSelect},...overrides};
 const code=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod={exports:{}};new Function('require','module','exports',code)(id=>{if(!(id in modules))throw new Error('unexpected import: '+id);return modules[id]},mod,mod.exports);return mod.exports.default}
const mod=label=>({__esModule:true,default:(()=>{const Component=function Stub(){return null};Component.__label=label;return Component})()});

// ===================================================== FinancialReference.tsx
const METRICS=[
 {id:'total_revenue',stem:'revenue',label:'营业收入',statement:'income',kind:'duration'},
 {id:'net_income',stem:'net_income',label:'净利润',statement:'income',kind:'duration'},
 {id:'cash_f_operating_activities',stem:'cf_operating',label:'经营现金流',statement:'cash_flow',kind:'duration'},
 {id:'capital_expenditures',stem:'capex',label:'资本开支',statement:'cash_flow',kind:'duration'},
 {id:'free_cash_flow',stem:'fcf',label:'自由现金流（供应商口径）',statement:'cash_flow',kind:'duration'},
 {id:'total_assets',stem:'assets',label:'总资产',statement:'balance',kind:'instant'},
 {id:'total_liabilities',stem:'liabilities',label:'总负债',statement:'balance',kind:'instant'},
 {id:'total_debt',stem:'debt',label:'总债务',statement:'balance',kind:'instant'},
 {id:'cash_n_short_term_invest',stem:'cash_sti',label:'现金及短期投资',statement:'balance',kind:'instant'},
];
const anchors=[],labels=[];
for(let i=0;i<14;i++){anchors.push(`${2012+i}-01-31`);labels.push(`FY${2011+i}`)}
anchors.push('2026-01-31');labels.push('FY2025');
function rowValues(index){
 const newest=index===14,second=index===13;
 return {
  total_revenue:newest?394328000000:second?NaN:1000000000+index,
  net_income:newest?-120000000:second?0:50000000+index,
  cash_f_operating_activities:118254000000+index,
  capital_expenditures:newest?2500:11000000000+index,
  free_cash_flow:newest?null:9700000000+index,
  total_assets:364980000000+index,
  total_liabilities:308030000000+index,
  total_debt:111088000000+index,
  cash_n_short_term_invest:newest?29965000000:second?NaN:25000000000+index,
 };
}
function fyRows(){return anchors.map((anchor,index)=>({provider_period_label:labels[index],source_period_anchor:anchor,values:rowValues(index),reported_period_end:null,published_at:null,filed_at:null}))}
function okSnapshot(overrides={}){
 const rows=overrides.rows||fyRows();
 const data={ticker:'AAPL',company_symbol:'NASDAQ:AAPL',instrument_type:'stock',applicability:'applicable',
  amount_currency:'USD',quote_currency:'USD',issuer_reporting_currency:null,fx_rate:null,fx_conversion_verified:false,
  metrics:METRICS,
  periods:{FY:{rows,issues:[],available:true},FQ:{rows:[],issues:[],available:false}},
  quality:{available_cells:396,total_cells:423,missing_cells:27,issue_count:2,
   issues:[{code:'MISSING_CELL',message:'部分金额缺失（27 个可对齐单元格），保持 null。'},'供应商期间标签与锚点仅供参照。']},
  limitations:['标准化来源，不代表发行人披露。'],
  eligibility:{point_in_time:false,valuation:false},
  source_url:'https://www.tradingview.com/symbols/NASDAQ-AAPL/financials/'};
 return {status:'ok',source:'TradingView reference (anonymous)',retrieved_at:'2026-10-20T02:00:00+00:00',timestamp:null,dataset_hash:'abc123',data:{...data,...overrides.data},...overrides.envelope};
}
const snapshots=new Map(),frCalls=[];
const frApi={useApi:(path,period)=>{frCalls.push([path,period]);const snapshot=snapshots.get(path);return snapshot?{data:snapshot.data,error:snapshot.error||''}:{data:null,error:''}},dateTime:value=>value?`TIME(${value})`:'—'};
const FR=load('frontend/src/components/FinancialReference.tsx',{'../lib/api':frApi,'./financialReference.css':{}});
const frHooks=[];
function renderFR(symbol='AAPL',selects=[]){
 bucket=frHooks;cursor=0;
 return FR({symbol,onSelect:value=>selects.push(value)});
}
function freshFR(symbol='AAPL',selects=[]){frHooks.length=0;frCalls.length=0;return renderFR(symbol,selects)}

// 1. One subscription path, 300s period, no request loop from local toggles.
snapshots.set('/fundamentals/AAPL',{data:okSnapshot()});
let tree=freshFR('AAPL');
assert.deepEqual(frCalls,[['/fundamentals/AAPL',300000]],'initial load subscribes the single fundamentals path at 300s');
assert.equal(text(tree).includes('标准化财务参考'),true,'the reference badge/title is always visible');
assert.equal(table(tree).type,'table','an ok receipt renders the period table');
assert.equal(bodyRows(tree).length,6,'latest 6 source periods are shown first');
let copy=text(tree);
for(const expected of ['来源：TradingView reference (anonymous)','获取于 TIME(2026-10-20T02:00:00+00:00)（北京）',
 '全快照缺失 27 / 423 个可对齐单元格','期间 × 9','FY 期间 15 个，已显示 6 个',
 'Point-in-Time 就绪：否','估值 / DCF 就绪：否','三种币种分别记录，不能互相推定',
 '来源期间标签与日期锚点可能不同于发行人真实财年或报告期结束日','不能当作原始财报',
 '打开来源财务页（新窗口）','受控 TradingView 财务页，不是申报原文'])assert.ok(copy.includes(expected),'missing copy: '+expected);

// 2. Rows are newest-anchor first (a reversed copy), while the source array is untouched.
const sourceRows=snapshots.get('/fundamentals/AAPL').data.data.periods.FY.rows;
assert.deepEqual(sourceRows.map(row=>row.source_period_anchor),anchors,'source rows keep the backend ascending order');
let rows=bodyRows(tree);
assert.equal(texts(cells(rows[0])[1]).join('').includes('2026-01-31'),true,'newest source anchor is rendered first');
assert.equal(texts(cells(rows[0])[0]).join(''),'FY2025','provider label is shown verbatim');
assert.ok(texts(cells(rows[0])[1]).join('').includes('供应商锚点，非发行人报告期'),'anchor is labelled as a provider anchor');
assert.ok(!copy.includes('2025-09-27'),'no issuer-reported period end is invented');

// 3. Amount scaling: 亿/万/raw, zero and negatives kept, null/NaN as —.
assert.equal(texts(cells(rows[0])[2]).join(''),'3,943.28 亿','revenue is divided by 1e8 exactly once');
assert.equal(texts(cells(rows[0])[3]).join(''),'-1.2 亿','negative net income keeps its sign');
assert.equal(cells(rows[0])[2].props.title,'原值 394,328,000,000','hover carries the exact original amount');
assert.equal(texts(cells(rows[1])[3]).join(''),'0','zero stays zero, not a dash');
assert.equal(texts(cells(rows[1])[2]).join(''),'—','NaN is shown as a dash');
assert.ok(!copy.includes('3,943.28 万'),'amounts are not scaled to the wrong magnitude');

// 4. FY/FQ and the three statement groups only change local rendering.
const beforePaths=frCalls.length;
button(tree,'季度参考 FQ').props.onClick();tree=renderFR();
assert.ok(frCalls.slice(beforePaths).every(([path])=>path==='/fundamentals/AAPL'),'switching to FQ does not change the subscription path');
assert.equal(text(tree).includes('该周期没有可用的标准化期间'),true,'an unavailable FQ period explains itself');
assert.equal(table(tree),undefined,'no stale FY table is reused for an unavailable FQ period');
button(tree,'年度参考 FY').props.onClick();tree=renderFR();
assert.equal(bodyRows(tree).length,6,'period switch restores the first 6 rows');
assert.equal(button(tree,'年度参考 FY').props['aria-pressed'],true,'FY is marked pressed');
assert.deepEqual([...new Set(frCalls.map(([path])=>path))],['/fundamentals/AAPL'],'all local toggles share one GET path');
assert.ok(frCalls.every(([,period])=>period===300000),'cache period is unchanged by toggles');

button(tree,'现金流').props.onClick();tree=renderFR();
let head=find(table(tree),node=>node.type==='thead')[0],headerCells=children(children(head)[0]);
assert.equal(headerCells.length,5,'cash-flow group renders 2 label columns + 3 metrics');
assert.deepEqual(headerCells.slice(2).map(cell=>texts(cell).join('')),['经营现金流','资本开支','自由现金流（供应商口径）']);
rows=bodyRows(tree);
assert.equal(texts(cells(rows[0])[2]).join(''),'1,182.54 亿','operating cash flow scales once');
assert.equal(texts(cells(rows[0])[3]).join(''),'2,500','small amounts stay raw');
assert.equal(texts(cells(rows[0])[4]).join(''),'—','null free cash flow is a dash');
assert.equal(button(tree,'现金流').props['aria-pressed'],true);
button(tree,'资产负债').props.onClick();tree=renderFR();
head=find(table(tree),node=>node.type==='thead')[0];headerCells=children(children(head)[0]);
assert.equal(headerCells.length,6,'balance group renders 2 label columns + 4 metrics');
assert.equal(headerCells.every(cell=>cell.props.scope==='col'),true,'header cells declare column scope');
assert.equal(find(table(tree),node=>node.type==='caption')[0].props.children.join('').includes('资产负债'),true,'caption names the selected group');

// 5. “更多期间”: 6 → 12 → all 15, then period switch resets to 6.
let more=button(tree,'更多期间（再加 6 个）');assert.ok(more,'more-periods button exists while periods remain');
more.props.onClick();tree=renderFR();assert.equal(bodyRows(tree).length,12,'first append shows 12');
button(tree,'更多期间（再加 6 个）').props.onClick();tree=renderFR();assert.equal(bodyRows(tree).length,15,'second append shows all 15');
assert.equal(button(tree,'更多期间（再加 6 个）'),undefined,'no more button after all periods are shown');
assert.ok(text(tree).includes('已显示全部 15 个来源期间'));
button(tree,'季度参考 FQ').props.onClick();tree=renderFR();button(tree,'年度参考 FY').props.onClick();tree=renderFR();
assert.equal(bodyRows(tree).length,6,'period switch resets the displayed window to 6');

// 6. Currency fields stay separate; a missing issuer currency is not filled with USD.
const adr=okSnapshot({data:{amount_currency:'USD',quote_currency:'HKD',issuer_reporting_currency:null}});
snapshots.set('/fundamentals/AAPL',{data:adr});tree=renderFR();
assert.equal(metaValue(tree,'fin-reference-currencies','供应商金额币种'),'USD');
assert.equal(metaValue(tree,'fin-reference-currencies','报价币种'),'HKD');
assert.equal(metaValue(tree,'fin-reference-currencies','发行人报告币种'),'—','unknown issuer currency stays unknown');
assert.equal(metaValue(tree,'fin-reference-currencies','汇率换算'),'未核验');
assert.ok(text(tree).includes('发行人报告币种未知时显示 —'),'the separation rule is stated next to the values');

// 7. Partial quality is shown with real counts and dynamic Chinese issues.
snapshots.set('/fundamentals/AAPL',{data:okSnapshot({envelope:{status:'partial'}})});tree=renderFR();
assert.equal(text(tree).includes('状态：部分可用'),true);
assert.equal(text(tree).includes('部分金额缺失（27 个可对齐单元格），保持 null。'),true);
assert.equal(text(tree).includes('来源与质量提示（2 项）'),true);
assert.equal(table(tree).type,'table','partial receipts still render their valid cells');

// 8. Stale cache is labelled and keeps its original retrieval time.
snapshots.set('/fundamentals/AAPL',{data:okSnapshot({envelope:{status:'stale',retrieved_at:'2026-10-19T01:00:00+00:00'}})});tree=renderFR();
assert.ok(text(tree).includes('状态：过期缓存')&&text(tree).includes('过期缓存，保留原始获取时间'));
assert.ok(text(tree).includes('TIME(2026-10-19T01:00:00+00:00)'));

// 9. A refresh error keeps the last same-ticker table but marks it as old; no data → no table.
snapshots.set('/fundamentals/AAPL',{data:okSnapshot(),error:'请求超时'});tree=renderFR();
assert.equal(table(tree).type,'table','last valid table is retained after a refresh error');
assert.ok(text(tree).includes('刷新失败，显示上次结果：请求超时'));
assert.ok(text(tree).includes('获取于 TIME(2026-10-20T02:00:00+00:00)'),'the retained retrieval time is still shown');
snapshots.set('/fundamentals/AAPL',{data:null,error:'network unavailable'});tree=freshFR('AAPL');
assert.equal(table(tree),undefined,'an error without data renders no table');
assert.ok(text(tree).includes('读取失败：network unavailable'));

// 10. Cross-symbol / bad receipts are dropped: nothing old is repainted.
snapshots.set('/fundamentals/AAPL',{data:okSnapshot({data:{ticker:'MSFT',company_symbol:'NASDAQ:MSFT'}})});tree=freshFR('AAPL');
assert.equal(table(tree),undefined,'a receipt for another ticker never renders its table');
assert.ok(text(tree).includes('回执的股票代码与当前选择不一致'));
assert.ok(!text(tree).includes('NASDAQ:MSFT'),'a rejected receipt leaks no metadata');
for(const bad of [okSnapshot({data:{ticker:null}}),okSnapshot({envelope:{status:'unexpected'}})]){
 snapshots.set('/fundamentals/AAPL',{data:bad});tree=freshFR('AAPL');
 assert.equal(table(tree),undefined,'missing identity or invalid status rejects the whole receipt');
 assert.ok(!text(tree).includes('NASDAQ:AAPL'),'invalid receipt metadata is hidden');
}
snapshots.set('/fundamentals/AAPL',{data:okSnapshot({envelope:{status:'unavailable'},data:{reason:null}})});tree=freshFR('AAPL');
assert.equal(table(tree),undefined,'unavailable receipt must not render residual numbers');
assert.ok(text(tree).includes('该来源当前不可用，未返回可用财务期间'),'missing reason has a useful fallback');
snapshots.delete('/fundamentals/MSFT');tree=freshFR('MSFT');
assert.equal(table(tree),undefined,'a symbol change with no receipt shows no previous table');
assert.ok(!text(tree).includes('NASDAQ:AAPL'),'no AAPL metadata survives a symbol change');

// 11. known ETF: not_applicable, and the underlying is followed only on click.
const etf={status:'not_applicable',source:'TradingView reference (anonymous)',retrieved_at:'2026-10-20T02:00:00+00:00',timestamp:null,dataset_hash:'etf',
 data:{ticker:'TSLL',company_symbol:'NASDAQ:TSLL',instrument_type:'etf',applicability:'not_applicable',
  amount_currency:null,quote_currency:'USD',issuer_reporting_currency:null,fx_rate:null,fx_conversion_verified:false,
  metrics:[],periods:{FY:{rows:[],issues:[],available:false},FQ:{rows:[],issues:[],available:false}},
  quality:{available_cells:0,total_cells:0,missing_cells:0,issue_count:0,issues:[]},limitations:[],
  eligibility:{point_in_time:false,valuation:false},underlying_company:'TSLA',underlying_lookup:'not_performed',source_url:null}};
snapshots.set('/fundamentals/TSLL',{data:etf});const selects=[];tree=freshFR('TSLL',selects);
assert.equal(table(tree),undefined,'an ETF never gets a company statement table');
assert.equal(selects.length,0,'the underlying is not switched to automatically');
assert.ok(text(tree).includes('该标的为 ETF / 基金：没有这套公司三表报表'));
assert.ok(text(tree).includes('underlying_lookup=not_performed'));
assert.ok(text(tree).includes('点击后切换到该底层公司的财务参考；不会自动读取或加入自选'));
const underlyingButton=button(tree,'查看底层 TSLA 财务参考');assert.ok(underlyingButton,'an explicit underlying button exists');
underlyingButton.props.onClick();assert.deepEqual(selects,['TSLA'],'clicking the button selects the underlying company');
const plainEtf={...etf,data:{...etf.data,ticker:'SPY',company_symbol:'AMEX:SPY',underlying_company:undefined,underlying_lookup:undefined}};
snapshots.set('/fundamentals/SPY',{data:plainEtf});tree=freshFR('SPY');
assert.equal(button(tree,'查看底层 TSLA 财务参考'),undefined,'a plain ETF invents no underlying company');
assert.ok(text(tree).includes('这只 ETF 没有已关联的底层公司，不虚构公司财务'));

// 12. unavailable / empty periods explain themselves; unknown identity stays unknown.
const unavailable={status:'unavailable',source:'TradingView reference (anonymous)',retrieved_at:'2026-10-20T02:00:00+00:00',timestamp:null,dataset_hash:'x',
 data:{ticker:'ZZZZ',instrument_type:'unknown',applicability:'unknown',amount_currency:null,quote_currency:null,
  issuer_reporting_currency:null,fx_rate:null,fx_conversion_verified:false,metrics:[],quality:{available_cells:0,total_cells:0,missing_cells:0,issue_count:0,issues:[]},
  periods:{FY:{rows:[],issues:[],available:false},FQ:{rows:[],issues:[],available:false}},limitations:[],eligibility:{point_in_time:false,valuation:false},source_url:null,reason:'来源未返回该标的的标准化财务期间。'}};
snapshots.set('/fundamentals/ZZZZ',{data:unavailable});tree=freshFR('ZZZZ');
assert.equal(table(tree),undefined);assert.ok(text(tree).includes('来源未返回该标的的标准化财务期间'));
const empty=okSnapshot({rows:[],data:{ticker:'AAPL'}});snapshots.set('/fundamentals/AAPL',{data:empty});tree=freshFR('AAPL');
assert.equal(table(tree),undefined,'an empty period set draws no table');
assert.ok(text(tree).includes('该周期没有可用的标准化期间'));
assert.ok(text(tree).includes('Point-in-Time 就绪：否'));

// ======================================================== StockWorkspace.tsx
const swCalls=[];
const swApi={useApi:(path,period)=>{swCalls.push([path,period]);return path&&String(path).startsWith('/history/')?{data:{data:{bars:[{time:1,open:1,high:2,low:1,close:2,volume:10}],indicators:{}}},error:''}:{data:null,error:''}},useQuote:()=>({data:{},error:'',notice:''}),money:()=>'—',pct:()=>'',tone:()=>'',signed:()=>'',dateTime:()=>'',dateET:()=>''};
const SW=load('frontend/src/components/StockWorkspace.tsx',{'../lib/api':swApi,
 './ChartWorkbench':mod('./ChartWorkbench'),'./MultiTimeframeStudy':mod('./MultiTimeframeStudy'),'./CatalystCalendar':mod('./CatalystCalendar'),
 './StockStrategyPanel':mod('./StockStrategyPanel'),'./DataSource':mod('./DataSource'),'./WatchTools':mod('./WatchTools'),'./NewsSummary':mod('./NewsSummary'),
 './NewsIntelligence':mod('./NewsIntelligence'),'./FundsFlow':mod('./FundsFlow'),'./TradingViewHistory':mod('./TradingViewHistory'),
 './FinancialReference':mod('./FinancialReference')});
const swHooks=[];const preferences={groups:{},aliases:{},groupNames:['核心']};
const swProps={preferences,onPreferences(){},onReorder(){},symbol:'AAPL',symbols:['AAPL','MSFT'],quotes:{},onSelect(){},onAdd:()=>true,onRemove(){},onResearch(){},onBacktest(){},backtestBusy:false,onAlert(){},onOptions(){},connected:false};
const renderSW=symbol=>{bucket=swHooks;cursor=0;return SW({...swProps,symbol})};
const labelled=(tree,label)=>find(tree,node=>node.type?.__label===label);

// 13. Default tab: the reference component is not mounted and /fundamentals is never requested.
swCalls.length=0;let swTree=renderSW('AAPL');
assert.equal(labelled(swTree,'./FinancialReference').length,0,'default tab does not mount the reference component');
assert.ok(!swCalls.some(([path])=>typeof path==='string'&&path.startsWith('/fundamentals/')),'first screen makes zero fundamentals requests');
assert.ok(swCalls.some(([path,period])=>path==='/history/AAPL?interval=1d'&&period===60000),'default Yahoo history is still subscribed');

// 14. Selecting 财务参考 mounts it with the current symbol and pauses the default history.
const tab=button(swTree,'财务参考');assert.ok(tab,'财务参考 tab exists');
tab.props.onClick();swCalls.length=0;swTree=renderSW('AAPL');
let mounted=labelled(swTree,'./FinancialReference');
assert.equal(mounted.length,1,'the reference component mounts only after selecting the tab');
assert.equal(mounted[0].props.symbol,'AAPL','the component receives the current symbol');
assert.equal(mounted[0].key,'AAPL','key=symbol forces a clean remount on symbol change');
assert.equal(typeof mounted[0].props.onSelect,'function','the component receives the onSelect callback');
assert.equal(labelled(swTree,'./NewsSummary').length,0,'the reference tab does not mount NewsSummary');
assert.equal(labelled(swTree,'./ChartWorkbench').length,0,'the reference tab does not mount the chart workbench');
assert.ok(swCalls.some(([path])=>path===null),'default Yahoo history is paused on the reference tab');
assert.ok(!swCalls.some(([path,period])=>path==='/history/AAPL?interval=1d'&&period===60000),'no Yahoo history request while the reference tab is open');
assert.ok(!swCalls.some(([path])=>typeof path==='string'&&path.startsWith('/fundamentals/')),'the tab itself issues no search/fundamentals request');

// 15. Leaving the tab unmounts the component and restores default history.
swTree=renderSW('AAPL');button(swTree,'行情与指标').props.onClick();swCalls.length=0;swTree=renderSW('AAPL');
assert.equal(labelled(swTree,'./FinancialReference').length,0,'switching away unmounts the reference component');
assert.ok(swCalls.some(([path,period])=>path==='/history/AAPL?interval=1d'&&period===60000),'default history resumes after leaving');

// 16. Existing reference tabs keep their pause behaviour; symbol changes keep the tab.
swTree=renderSW('AAPL');button(swTree,'TradingView对照').props.onClick();swCalls.length=0;swTree=renderSW('AAPL');
assert.ok(swCalls.some(([path])=>path===null),'TradingView tab still pauses default history');
swTree=renderSW('AAPL');button(swTree,'财务参考').props.onClick();swTree=renderSW('MSFT');
mounted=labelled(swTree,'./FinancialReference');
assert.equal(mounted.length,1,'the reference tab survives a symbol change');
assert.equal(mounted[0].props.symbol,'MSFT','the component receives the new symbol');
assert.equal(mounted[0].key,'MSFT','the new symbol remounts with a fresh 6-row window');

console.log('PASS: financial-reference tab mounts on demand only; one /fundamentals path at 300s; FY/FQ and statement groups never change it; 6→12→all periods with reset; 亿/万/raw scaling once; zero/negative/NaN handled; provider label/anchor kept separate from issuer dates; currency fields separate and unknown issuer not filled; partial/stale/refresh-error retention labelled; cross-symbol receipts dropped; ETF underlying only on click; unavailable/empty explained; no request on first screen');
