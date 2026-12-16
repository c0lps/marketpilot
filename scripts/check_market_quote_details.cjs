// Run real MarketTrends TSX. No browser, network, chart engine or production state.
const assert=require('node:assert/strict'),fs=require('node:fs'),ts=require('../frontend/node_modules/typescript');
const q={source:'Yahoo Finance',timestamp:'2026-10-19T18:59:53+00:00',status:'ok',data:{symbol:'^IRX',value:4.075,previous_close:4.07,day_high:null,day_low:null,open:0,volume:0,change:.005,change_pct:.12285,detail_diagnostics:[{fields:['day_high','day_low'],code:'inconsistent_day_range'}]}};
let hooks=[],cursor=0,history=null;
const market={symbol:'^IRX',label:'13周国库券贴现率',group:'bonds',unit:'%',quote:q};
const react={memo:fn=>fn,lazy:()=>function Lazy(){},Suspense:function Suspense(){},useState:initial=>{let i=cursor++;if(!(i in hooks))hooks[i]=typeof initial==='function'?initial():initial;return[hooks[i],v=>hooks[i]=typeof v==='function'?v(hooks[i]):v]},useMemo:fn=>fn(),useRef:()=>({current:null}),useEffect:()=>{}};
const jsx=(type,props,key)=>({type,props,key});
globalThis.localStorage={getItem:()=>null,setItem:()=>{}};
const modules={'react':react,'react/jsx-runtime':{jsx,jsxs:jsx,Fragment:'Fragment'},'../lib/chartViewport':{preserveViewport:(a,b,range)=>range},'lightweight-charts':{},'lucide-react':{},'../lib/api':{api:()=>{throw Error('no actions expected')},useApi:path=>({data:path==='/global-markets'?{data:{items:[market]}}:history,error:''})}};
const code=ts.transpileModule(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const mod={exports:{}};new Function('require','module','exports',code)(id=>{assert.ok(id in modules,id);return modules[id]},mod,mod.exports);
function children(n){return[n?.props?.children].flat(Infinity).filter(x=>x!==null&&x!==undefined&&typeof x!=='boolean')}
function text(n){return Array.isArray(n)?n.map(text).join(''):n&&typeof n==='object'?children(n).map(text).join(''):typeof n==='boolean'||n==null?'':String(n)}
function find(n,p,out=[]){if(Array.isArray(n)){n.forEach(x=>find(x,p,out));return out}if(!n||typeof n!=='object')return out;if(p(n))out.push(n);children(n).forEach(x=>find(x,p,out));return out}
const render=()=>{cursor=0;return mod.exports.default({initialSymbol:'^IRX',onOpenStock:()=>{throw Error('must not select automatically')}})};
let tree=render(),stats=find(tree,n=>n.props?.className==='trend-detail-stats')[0];
assert.ok(text(stats).includes('最高—最低—'),'missing range fields are dashes');
assert.ok(text(stats).includes('今开0.000'),'legitimate zero is still numeric');
assert.ok(text(stats).includes('前收4.070'),'previous close preserved');
assert.ok(text(stats).includes('成交量（源口径）0'),'zero volume remains zero');
assert.ok(text(tree).includes('部分日内字段缺失或与报价矛盾，已显示 —。'));
assert.ok(text(tree).includes('4.075'),'main quote kept');
q.data.day_high=4.2;q.data.day_low=4;q.data.detail_diagnostics=[];tree=render();stats=find(tree,n=>n.props?.className==='trend-detail-stats')[0];assert.ok(text(stats).includes('最高4.200最低4.000'));assert.ok(!text(tree).includes('部分日内字段缺失'));

// Signed rate snapshots are synthetic fixtures, never live browser overrides.
for(const value of [0,-.001]){
 q.data.value=value;q.data.previous_close=0;q.data.day_high=Math.max(value,0);q.data.day_low=Math.min(value,0);q.data.open=0;q.data.change=value;q.data.change_pct=null;
 tree=render();const main=find(tree,n=>String(n.props?.className||'').startsWith('trend-detail-price'))[0];
 assert.equal(text(main),value===0?'0.000%':'-0.001%');
 assert.ok(text(tree).includes('前收非正，相对涨跌幅未计算；利率变化以 bp 展示。'));
}
q.data.value=4.075;q.data.previous_close=4.07;q.data.change=.005;q.data.change_pct=.12285;
market.unit='点';tree=render();assert.equal(text(find(tree,n=>String(n.props?.className||'').startsWith('trend-detail-price'))[0]),'4.08点','non-rate display keeps existing precision');
market.unit='%';history={status:'ok',data:{symbol:'^IRX',interval:'1d',bars:[{time:1792368000,open:4,high:4.1,low:3.9,close:4.075,volume:0}]}};
history.data.history_validation={invalid_bar_rows:2,conflicting_timestamps:1,invalid_volume_rows:3,duplicate_rows:4};
let validated=render();assert.ok(text(validated).includes('源数据校验：跳过 2 条无效K线；排除 1 个冲突时点；3 条异常成交量保留为缺失；合并 4 条重复记录。'));
history.data.history_validation={invalid_bar_rows:'2',conflicting_timestamps:NaN,invalid_volume_rows:-1,duplicate_rows:true};assert.ok(!text(render()).includes('源数据校验：'),'invalid counters must not invent warnings');
history.data.history_validation={invalid_bar_rows:0,conflicting_timestamps:0,invalid_volume_rows:0,duplicate_rows:0};assert.ok(!text(render()).includes('源数据校验：'));
history.data.symbol='^TNX';history.data.history_validation.invalid_bar_rows=2;assert.ok(!text(render()).includes('源数据校验：'),'late different-symbol receipt must not attach a warning to the selected chart');
history.data.symbol='^IRX';delete history.data.history_validation;
hooks[2]='bonds';assert.ok(find(render(),n=>n.props?.className==='trend-shell trend-focused').length,'selected category gives the chart a focus layout');hooks[2]='all';assert.ok(find(render(),n=>n.props?.className==='trend-shell').length,'overview keeps its map layout');
tree=render();const chartNode=find(tree,n=>typeof n.type==='function'&&Array.isArray(n.props?.bars))[0];assert.equal(chartNode.props.precision,3);
const cardNode=find(tree,n=>typeof n.type==='function'&&n.props?.market===market)[0];assert.ok(cardNode&&text(cardNode.type(cardNode.props)).includes('4.075'),'rate cards keep three decimals');
// A late unit receipt updates price formatting without recreating/panning the chart.
let effects=[],refs=[{current:{}},{current:null}],refIndex=0,created=0,removed=0,options=[],ranges=[];
const savedRef=react.useRef,savedEffect=react.useEffect;
react.useRef=()=>refs[refIndex++];react.useEffect=fn=>effects.push(fn);
const range={from:-5,to:5};const scale={getVisibleLogicalRange:()=>range,setVisibleLogicalRange:v=>ranges.push(v),fitContent:()=>{throw Error('must preserve visible range')}};
const priceSeries={setData:()=>{},applyOptions:o=>options.push(o.priceFormat)};
Object.assign(modules['lightweight-charts'],{ColorType:{Solid:'solid'},LineSeries:'line',CandlestickSeries:'candle',HistogramSeries:'volume',createChart:()=>{created++;return {remove:()=>removed++,timeScale:()=>scale,addSeries:(kind,o)=>{if(kind==='volume')return {setData:()=>{},priceScale:()=>({applyOptions:()=>{}})};options.push(o.priceFormat);return priceSeries}}}});
function draw(precision){refIndex=0;effects=[];chartNode.type({...chartNode.props,precision});effects[1]()}
draw(2);draw(3);assert.equal(created,1);assert.equal(removed,0);assert.deepEqual(options.map(x=>[x.precision,x.minMove]),[[2,.01],[3,.001]]);assert.ok(ranges.every(x=>x===range));
react.useRef=savedRef;react.useEffect=savedEffect;
// The header monetary strip uses the same precision and accepts actual zero.
const cardsCode=ts.transpileModule(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const cardsModule={exports:{}};new Function('require','module','exports',cardsCode)(id=>modules[id],cardsModule,cardsModule.exports);
for(const value of [4.075,0,-.001]){
 const card=cardsModule.exports.Cards({items:[{id:'^IRX',label:'13周国库券贴现率',unit:'%',value,change:0,status:'ok'}],error:''});
 assert.ok(text(card).includes(value===0?'0.000%':value===-.001?'-0.001%':'4.075%'));
 assert.ok(!text(card).includes('等待来源'));
}


// Real quote-card thumbnail: unequal time gaps must have unequal x spacing.
q.data.sparkline=[{time:1000,value:1},{time:1030,value:2},{time:1300,value:0}];
const thumbnailCard=cardNode.type(cardNode.props);
const thumbnail=find(thumbnailCard,n=>typeof n.type==='function'&&Array.isArray(n.props?.points))[0];
const irregular=thumbnail.type(thumbnail.props);
const line=find(irregular,n=>n.type==='polyline')[0];
const coords=line.props.points.split(' ').map(pair=>pair.split(',').map(Number));
assert.ok(Math.abs((coords[1][0]-coords[0][0])/(coords[2][0]-coords[0][0])-.1)<.002,'30s / 300s must occupy 10%, not 50%, of the time axis');

const reversed=[{time:1300,value:0},{time:1000,value:1},{time:1030,value:2}],saved=JSON.stringify(reversed);
const sortedThumbnail=thumbnail.type({...thumbnail.props,points:reversed});assert.equal(find(sortedThumbnail,n=>n.type==='polyline')[0].props.points,line.props.points);assert.equal(JSON.stringify(reversed),saved,'plot never mutates API samples');
const conflict=thumbnail.type({...thumbnail.props,points:[{time:1000,value:1},{time:1000,value:2},{time:1300,value:0}]});assert.equal(find(conflict,n=>n.type==='polyline').length,0,'ambiguous price + one valid point cannot produce a made-up chart');
const zeros=thumbnail.type({...thumbnail.props,points:[{time:1000,value:0},{time:1030,value:-.001},{time:1300,value:0}]});assert.equal(find(zeros,n=>n.type==='polyline')[0].props.points.split(' ').length,3,'real zero/negative samples are preserved');
const bad=thumbnail.type({...thumbnail.props,points:[{time:true,value:1},{time:1000,value:NaN},{time:1300,value:0}]});assert.equal(find(bad,n=>n.type==='polyline').length,0);
console.log('PASS quote details, rates, chart precision/viewport, and thumbnails: true time spacing, sorted copies, conflicts/invalid points, valid zero/negative samples.');
