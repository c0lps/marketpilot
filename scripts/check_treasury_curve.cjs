// Execute the real TSX with React/useApi stubs; no network/model/production data.
const assert=require('node:assert/strict'),fs=require('node:fs'),ts=require('../frontend/node_modules/typescript');
let state=[],cursor=0,receipt=null,error='',calls=[];
const useState=initial=>{let n=cursor++;if(!(n in state))state[n]=initial;return[state[n],v=>state[n]=typeof v==='function'?v(state[n]):v]};
const jsx=(type,props,key)=>typeof type==='function'?type(props):({type,props,key});
const modules={'react':{useState,useRef:()=>({current:null}),useEffect:()=>{}},'react/jsx-runtime':{jsx,jsxs:jsx,Fragment:'Fragment'},'./treasuryCurve.css':{},'../lib/api':{useApi:(path,period)=>{calls.push([path,period]);return path?{data:receipt,error}:{data:null,error:''}},dateTime:v=>v?'TIME('+v+')':'—'}};
const code=ts.transpileModule(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const mod={exports:{}};new Function('require','module','exports',code)(id=>{assert.ok(id in modules,id);return modules[id]},mod,mod.exports);const Component=mod.exports.default;
const children=n=>[n?.props?.children].flat(Infinity).filter(x=>x!==null&&x!==undefined&&typeof x!=='boolean');
function find(node,pred,out=[]){if(Array.isArray(node)){node.forEach(x=>find(x,pred,out));return out}if(!node||typeof node!=='object')return out;if(pred(node))out.push(node);children(node).forEach(x=>find(x,pred,out));return out}
function text(node){if(Array.isArray(node))return node.map(text).join('');if(node===null||node===undefined||typeof node==='boolean')return '';if(typeof node!=='object')return String(node);return children(node).map(text).join('')}
const button=(tree,label)=>find(tree,n=>n.type==='button'&&text(n)===label)[0];
const render=()=>{cursor=0;return Component()};
const clone=x=>JSON.parse(JSON.stringify(x));
const defs=[['1m',1],['1.5m',1.5],['2m',2],['3m',3],['4m',4],['6m',6],['1y',12],['2y',24],['3y',36],['5y',60],['7y',84],['10y',120],['20y',240],['30y',360]];
const tenors=defs.map(([id,months])=>({id,months,label:id}));
const values=Object.fromEntries(defs.map(([id])=>[id,null]));Object.assign(values,{'1m':0,'10y':5.15,'30y':-.5});
const previousValues=Object.fromEntries(defs.map(([id])=>[id,4.0]));previousValues['10y']=5.09;
const original={status:'partial',source:'U.S. Treasury official daily par yield curve',timestamp:null,retrieved_at:'2026-10-20T05:00:00+00:00',data:{dataset:'treasury_par_yield_curve',observation_basis:'daily_treasury_par_yield_curve',unit:'percent',spread_unit:'basis_points',as_of:'2026-10-19',previous_as_of:'2026-10-16',latest:{as_of:'2026-10-19',values},previous:{as_of:'2026-10-16',values:previousValues},tenors,changes_bp:{'1m':0,'10y':6,'30y':-170},spreads_bp:{'10y_2y':38,'10y_3m':null},spread_changes_bp:{'10y_2y':3,'10y_3m':null},quality:{issues:[{code:'missing_cells',message:'缺值保留为空。'}]},limitations:[],observation_age_days:1}};
receipt=clone(original);let tree=render();
assert.equal(calls.length,1);assert.equal(calls[0][0],null);assert.equal(find(tree,n=>n.type==='svg').length,0);
button(tree,'展开官方曲线').props.onClick();tree=render();
assert.deepEqual(calls.at(-1),['/official/treasury-curve',300000]);
for(const copy of ['2026-10-19','2026-10-16','TIME(2026-10-20T05:00:00+00:00)','5.15%','0.00%','-0.50%','+6 bp','+38 bp','+3 bp','部分可用','未知'])assert.ok(text(tree).includes(copy),copy);
assert.equal(find(tree,n=>n.type==='tbody')[0].props.children.length,14);
const paths=find(tree,n=>n.type==='path');assert.equal(paths.length,2);assert.equal((paths[0].props.d.match(/M/g)||[]).length,3,'missing yields split the curve');
const circles=find(tree,n=>n.type==='circle');assert.equal(circles.length,17,'three valid latest points + fourteen previous points');
const a=+circles[0].props.cx,b=+circles[1].props.cx,c=+circles[2].props.cx;
assert.ok(Math.abs((b-a)/(c-a)-119/359)<.001,'x positions reflect actual maturity months');
const allPaths=new Set(calls.filter(x=>x[0]).map(x=>x[0]));
find(tree,n=>n.type==='input'&&n.props.type==='checkbox')[0].props.onChange({target:{checked:false}});tree=render();assert.equal(find(tree,n=>n.type==='path').length,1);assert.deepEqual(new Set(calls.filter(x=>x[0]).map(x=>x[0])),allPaths,'comparison changes no request path');
button(tree,'收起官方曲线').props.onClick();tree=render();assert.equal(calls.at(-1)[0],null);assert.equal(find(tree,n=>n.type==='table').length,0);
button(tree,'展开官方曲线').props.onClick();tree=render();
receipt={...clone(original),status:'stale',retrieved_at:'2026-10-18T01:00:00+00:00'};tree=render();assert.ok(text(tree).includes('过期缓存：保留原观测日与抓取时间'));assert.ok(text(tree).includes('TIME(2026-10-18T01:00:00+00:00)'));
error='请求超时';tree=render();assert.ok(text(tree).includes('刷新失败，显示上次结果：请求超时'));assert.equal(find(tree,n=>n.type==='table').length,1);
for(const change of [{source:'Yahoo Finance'},{data:{...original.data,dataset:'other'}},{data:{...original.data,observation_basis:'intraday'}},{data:{...original.data,unit:'fraction'}},{data:{...original.data,spread_unit:'percent'}},{data:{...original.data,as_of:'bad-date'}},{data:{...original.data,previous_as_of:'2026-10-22'}}]){
 receipt={...clone(original),...change};tree=render();assert.equal(find(tree,n=>n.type==='table').length,0);assert.ok(text(tree).includes('已忽略'));assert.ok(!text(tree).includes('显示上次结果'),'bad receipts never claim retained values');
}
error='';receipt={...clone(original),status:'unavailable',data:{...original.data,latest:null,previous:null,as_of:null,previous_as_of:null,reason:'官方来源不可用'}};tree=render();assert.ok(text(tree).includes('官方来源不可用'));assert.equal(find(tree,n=>n.type==='svg').length,0);
receipt=clone(original);receipt.data.previous=null;receipt.data.previous_as_of=null;tree=render();assert.equal(find(tree,n=>n.type==='input')[0].props.disabled,true);assert.ok(text(tree).includes('源未提供上一观测日'));
receipt=clone(original);receipt.data.latest=null;tree=render();assert.equal(find(tree,n=>n.type==='table').length,0);assert.ok(text(tree).includes('没有可用观测日'));
receipt=null;tree=render();assert.ok(text(tree).includes('正在读取官方日度曲线'));error='失败';tree=render();assert.ok(text(tree).includes('读取失败：失败'));
console.log('PASS TreasuryCurve: on-demand path, local comparison, true maturity spacing, missing gaps, percent/bp/zero/negative, provenance/date/unit guards, stale/error/empty states.');
