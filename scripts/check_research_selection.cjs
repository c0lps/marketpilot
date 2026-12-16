// 开发回归：用真实 TS AST 校验 main.tsx 的单一股票选择联动，并以假 React hooks 执行真实
// QuantResearchDesk；同时 AST 校验两处重复搜索/费用句子已删除。只读源码，无网络、模型或数据写入。
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createRequire}=require('node:module'),requireUI=createRequire(path.resolve('frontend/package.json'));
const ts=requireUI('typescript'),jsxRuntime=requireUI('react/jsx-runtime');
const TSX={module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX};

function parse(file){const source=fs.readFileSync(file,'utf8');return {source,file:ts.createSourceFile(file,source,ts.ScriptTarget.ES2022,true,ts.ScriptKind.TSX)}}
function walk(node,visit){visit(node);ts.forEachChild(node,child=>walk(child,visit))}
function tagName(node){const name=node.tagName;if(!name)return '';return ts.isIdentifier(name)?name.text:name.getText()}
function jsxAttributes(node){return (node.attributes&&node.attributes.properties||[]).filter(ts.isJsxAttribute)}
function attribute(node,name){const list=jsxAttributes(node).filter(a=>a.name.getText()===name);if(!list.length)return null;const init=list[list.length-1].initializer;if(!init)return {kind:'bare'};if(ts.isStringLiteral(init))return {kind:'literal',value:init.text};if(ts.isJsxExpression(init))return {kind:'expression',node:init.expression};return null}
function literalAttribute(node,name){const value=attribute(node,name);return value&&value.kind==='literal'?value.value:null}
function expressionText(node,name,source){const value=attribute(node,name);return value&&value.kind==='expression'&&value.node?value.node.getText(source):null}
function jsxElements(parsed){const out=[];walk(parsed.file,n=>{if(ts.isJsxOpeningElement(n)||ts.isJsxSelfClosingElement(n))out.push(n)});return out}
const plain=value=>JSON.parse(JSON.stringify(value));

// ---- 1. 真实 main.tsx：sections 与根 symbol 绑定 ---------------------------------
const main=parse('frontend/src/main.tsx'),mainJsx=jsxElements(main);
let sectionsInit=null;
walk(main.file,n=>{if(ts.isVariableDeclaration(n)&&ts.isIdentifier(n.name)&&n.name.text==='sections')sectionsInit=n.initializer});
assert.ok(sectionsInit&&ts.isArrayLiteralExpression(sectionsInit),'main.tsx 应保留可直接求值的 sections 常量');
const sections=vm.runInNewContext('('+sectionsInit.getText(main.file)+')',{});
const research=sections.find(section=>section.id==='research');
assert.deepEqual(plain(research.tabs.map(([key])=>key)),['dexter','vibe','research','experiments'],'研究首次必须是公司深研，并保留 vibe/research/experiments');

const symbolStates=[];
walk(main.file,n=>{
 if(!ts.isVariableDeclaration(n)||!ts.isArrayBindingPattern(n.name)||!n.initializer)return;
 if(!ts.isCallExpression(n.initializer)||!ts.isIdentifier(n.initializer.expression)||n.initializer.expression.text!=='useState')return;
 symbolStates.push(n.name.elements.map(element=>ts.isBindingElement(element)&&ts.isIdentifier(element.name)?element.name.text:null));
});
const rootState=symbolStates.filter(names=>names[0]==='symbol');
assert.equal(rootState.length,1,'根 symbol/setSymbol 只能来自同一个 useState');
assert.equal(rootState[0][1],'setSymbol');

const researchSelect=mainJsx.find(node=>tagName(node)==='FormSelect'&&literalAttribute(node,'aria-label')==='研究股票');
assert.ok(researchSelect,'研究标题应保留 aria-label=研究股票 的 FormSelect');
const valueBinding=attribute(researchSelect,'value');
assert.equal(valueBinding.kind,'expression');assert.ok(ts.isIdentifier(valueBinding.node)&&valueBinding.node.text==='symbol','研究股票 select 必须绑定根 symbol');
const changeHandler=attribute(researchSelect,'onChange');
assert.equal(changeHandler.kind,'expression');assert.ok(ts.isArrowFunction(changeHandler.node),'研究股票 select 的 onChange 必须是真实箭头函数');
const changeBody=changeHandler.node.body;
assert.ok(ts.isCallExpression(changeBody)&&ts.isIdentifier(changeBody.expression)&&changeBody.expression.text==='setSymbol','onChange 必须调用根 setSymbol');
assert.ok(!/api|fetch|request/i.test(changeHandler.node.getText(main.file)),'onChange 不应夹带请求');

const picked=[];let apiCalls=0,fetchCalls=0;
const mainSandbox={module:{exports:{}},exports:{},setSymbol:value=>picked.push(value),api:()=>{apiCalls++;throw new Error('选择股票不应调用 api')},console};
Object.defineProperty(mainSandbox,'fetch',{get(){fetchCalls++;throw new Error('选择股票不应发起网络请求')}});
vm.runInNewContext(ts.transpileModule('module.exports = ('+changeHandler.node.getText(main.file)+');',{compilerOptions:TSX}).outputText,mainSandbox);
assert.equal(typeof mainSandbox.module.exports,'function');
mainSandbox.module.exports({target:{value:'INTC'}});
assert.deepEqual(picked,['INTC'],'onChange 应把 target.value 交给根 setSymbol');
assert.equal(apiCalls,0);assert.equal(fetchCalls,0);

const elementWith=name=>mainJsx.find(node=>tagName(node)===name);
const stockWorkspace=elementWith('StockWorkspace');
assert.equal(expressionText(stockWorkspace,'onSelect',main.file),'setSymbol','StockWorkspace.onSelect 必须直接复用根 setSymbol');
for(const name of ['StrategyEvidence','ResearchDesk']){
 const node=elementWith(name);
 assert.ok(node,'main.tsx 应渲染 '+name);
 assert.equal(expressionText(node,'symbol',main.file),'symbol',name+' 的 symbol 必须来自根 symbol');
}
const quant=elementWith('QuantResearchDesk');
assert.ok(quant);
assert.equal(expressionText(quant,'symbol',main.file),'symbol');
assert.equal(expressionText(quant,'key',main.file),'symbol','QuantResearchDesk 换股票时必须靠 key=symbol 重建');

// ---- 2. 已删除的两处原文：AST 校验 ------------------------------------------------
const watch=parse('frontend/src/components/WatchTools.tsx'),watchJsx=jsxElements(watch);
assert.ok(!watchJsx.some(node=>String(literalAttribute(node,'aria-label')||'').includes('按代码或名称过滤自选')),'WatchTools 不应再有重复的自选过滤输入');
assert.ok(watchJsx.some(node=>literalAttribute(node,'aria-label')==='按公司名称查找股票'),'WatchTools 仍应保留公司名称查找输入');
assert.ok(mainJsx.some(node=>literalAttribute(node,'aria-label')==='查找股票代码'),'顶部全局股票搜索应保留');

const desk=parse('frontend/src/components/ResearchDesk.tsx'),deskJsx=jsxElements(desk);
assert.ok(!deskJsx.some(node=>String(literalAttribute(node,'className')||'').includes('research-cost-note')),'ResearchDesk 不应再有 research-cost-note 节点');
let submitsWithSymbol=false;
walk(desk.file,n=>{
 if(!ts.isCallExpression(n)||n.arguments.length<2)return;
 if(!ts.isStringLiteral(n.arguments[0])||n.arguments[0].text!=='/tasks'||!ts.isObjectLiteralExpression(n.arguments[1]))return;
 const ticker=n.arguments[1].properties.find(property=>ts.isPropertyAssignment(property)&&property.name.getText()==='ticker');
 if(ticker&&ts.isIdentifier(ticker.initializer)&&ticker.initializer.text==='symbol')submitsWithSymbol=true;
});
assert.ok(submitsWithSymbol,'ResearchDesk 提交任务仍应携带 ticker:symbol');

// ---- 3. 真实 QuantResearchDesk + 假 hooks ---------------------------------------
const libModule={exports:{}};
vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/lib/experiments.ts','utf8'),{compilerOptions:TSX}).outputText,{exports:libModule.exports,require:requireUI,console,Number,Date,Set,Map,JSON});
const experiments=libModule.exports;
let normalizeCalls=0;
const lib=Object.assign({},experiments,{normalizeExperiments:payload=>{normalizeCalls++;return experiments.normalizeExperiments(payload)}});
const catalogPayload={data:[
 {run_id:'run-intc',config:{codes:['INTC'],start_date:'2024-01-01',end_date:'2025-01-01',interval:'1D',source:'fixture'},metrics:{annual_return:.1,sharpe:1.2,max_drawdown:-.2,trade_count:3},code_sha256:'a'.repeat(64)},
 {run_id:'run-tsla',config:{codes:['TSLA'],start_date:'2024-01-01',end_date:'2025-01-01',interval:'1D',source:'fixture'},metrics:{annual_return:.2,sharpe:1.5,max_drawdown:-.3,trade_count:4},code_sha256:'b'.repeat(64)}
],source:'fixture catalog',retrieved_at:'2026-10-28T00:00:00Z'};
const catalogBefore=JSON.stringify(catalogPayload);

function makeInstance(component){
 const state=[],deps=[],memos=[];let slot=0,dirty=false,props=null,effects=[];
 const hooks={
  useState(initial){const index=slot++;if(!(index in state))state[index]=initial;return [state[index],value=>{const next=typeof value==='function'?value(state[index]):value;if(!Object.is(next,state[index])){state[index]=next;dirty=true}}]},
  useMemo(fn,values){const index=slot++;const previous=memos[index];const changed=!previous||!values||values.length!==previous.deps.length||values.some((value,i)=>!Object.is(value,previous.deps[i]));if(changed)memos[index]={value:fn(),deps:values||null};return memos[index].value},
  useEffect(fn,values){const index=slot++;const previous=deps[index];const changed=!previous||!values||values.length!==previous.length||values.some((value,i)=>!Object.is(value,previous[i]));if(changed){deps[index]=values||null;effects.push(fn)}}
 };
 function render(next){if(next!==undefined)props=next;let tree,turns=0;do{dirty=false;slot=0;tree=component(props);const jobs=effects.splice(0);jobs.forEach(job=>job());assert.ok(++turns<20,'渲染未收敛：useMemo/useEffect 依赖可能每次重建')}while(dirty);return tree}
 return {hooks,render};
}
let instance=null;
const hooksProxy={useState:(...args)=>instance.hooks.useState(...args),useMemo:(...args)=>instance.hooks.useMemo(...args),useEffect:(...args)=>instance.hooks.useEffect(...args)};
const componentModule={exports:{}};let configured=0,refreshCalls=0,stockCalls=0,fetchCalls2=0;
const resolve=name=>{
 if(name==='react')return hooksProxy;
 if(name==='react/jsx-runtime')return jsxRuntime;
 if(name==='lucide-react')return new Proxy({},{get:()=>()=>null});
 if(name==='../lib/api')return {useApi:path=>({data:path==='/runs'?catalogPayload:null,error:''}),refreshApiPrefix:()=>{refreshCalls++},dateTime:()=>'2026/10/28'};
 if(name==='../lib/FormFields')return {FormInput:props=>jsxRuntime.jsx('input',props),FormSelect:props=>jsxRuntime.jsx('select',props)};
 if(name==='../lib/download')return {download:()=>{}};
 if(name==='../lib/experiments')return lib;
 if(name==='./ResearchPreflight')return {default:()=>null};
 if(name.endsWith('.css'))return {};
 throw new Error('QuantResearchDesk 不应导入 '+name);
};
const componentSandbox={module:componentModule,exports:componentModule.exports,require:resolve,console};
Object.defineProperty(componentSandbox,'fetch',{get(){fetchCalls2++;throw new Error('QuantResearchDesk 不应发起网络请求')}});
vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'),{compilerOptions:TSX}).outputText,componentSandbox);
const Component=componentModule.exports.default;
assert.equal(typeof Component,'function');

const nodes=tree=>Array.isArray(tree)?tree.flatMap(nodes):tree&&typeof tree==='object'?[tree,...nodes(tree.props&&tree.props.children)]:[];
const texts=(tree,out=[])=>{if(Array.isArray(tree)){tree.forEach(item=>texts(item,out));return out}if(typeof tree==='string'||typeof tree==='number'){out.push(String(tree));return out}if(tree&&typeof tree==='object')texts(tree.props&&tree.props.children,out);return out};
const flat=tree=>texts(tree).join(' ').replace(/\s+/g,' ');
const byAria=(tree,label)=>nodes(tree).find(node=>node.props&&node.props['aria-label']===label);
const buttonByText=(tree,label)=>nodes(tree).find(node=>node.type==='button'&&flat(node).includes(label));

instance=makeInstance(Component);
const baseProps={symbol:'INTC',onConfigure:()=>{configured++},onStock:()=>{stockCalls++}};
let tree=instance.render(baseProps);
assert.equal(byAria(tree,'实验标的筛选').props.value,'INTC','初始筛选应等于当前股票');
assert.equal(normalizeCalls,1,'useMemo 必须按 catalog.data 缓存归一化数组');
const options=nodes(tree).filter(node=>node.type==='option').map(node=>texts(node).join(''));
assert.deepEqual([...new Set(options)].slice(0,3),['全部标的','INTC','TSLA']);
assert.ok(flat(tree).includes('run-intc')&&!flat(tree).includes('run-tsla'),'INTC 目录只显示 INTC 的 run');

byAria(tree,'实验证据筛选').props.onChange({target:{value:'hash'}});tree=instance.render();
assert.equal(normalizeCalls,1,'无关筛选变化不应重建归一化数组');
byAria(tree,'实验证据筛选').props.onChange({target:{value:'all'}});tree=instance.render();

byAria(tree,'比较 run-intc').props.onChange();tree=instance.render();
assert.ok(flat(tree).includes('1 / 3'),'选中 1 个 run 后比较计数应为 1 / 3');
assert.ok(byAria(tree,'移除比较 run-intc'),'比较区应出现已选 run 的移除按钮');

tree=instance.render({...baseProps,symbol:'TSLA'});
assert.equal(byAria(tree,'实验标的筛选').props.value,'TSLA','切换股票后筛选应重置为当前股票');
assert.ok(flat(tree).includes('0 / 3')&&!flat(tree).includes('移除比较 run-intc'),'切换股票应清空旧比较');
assert.ok(flat(tree).includes('run-tsla')&&!flat(tree).includes('run-intc'),'TSLA 目录只显示 TSLA 的 run');

byAria(tree,'实验标的筛选').props.onChange({target:{value:'all'}});tree=instance.render();
assert.equal(byAria(tree,'实验标的筛选').props.value,'all');
assert.ok(flat(tree).includes('run-intc')&&flat(tree).includes('run-tsla'),'用户显式选择 all 时应显示全部 run');
buttonByText(tree,'清除筛选').props.onClick();tree=instance.render();
assert.equal(byAria(tree,'实验标的筛选').props.value,'TSLA','清除筛选应回到当前股票而不是 all');

buttonByText(tree,'配置策略研究').props.onClick();instance.render();
assert.equal(configured,1,'配置按钮只回调 onConfigure');
assert.equal(refreshCalls,0,'未点击刷新时不得请求 /runs');
assert.equal(stockCalls,0,'未点击标的时不得触发换股');
assert.equal(fetchCalls2,0,'不得发起真实网络请求');
assert.equal(JSON.stringify(catalogPayload),catalogBefore,'组件不得改写原始 catalog');
assert.ok(!/method\s*:\s*['"]POST['"]/i.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')),'QuantResearchDesk 不应包含 POST 提交');

console.log('PASS: research tabs/root symbol binding, one global setter, QuantResearchDesk filtering/key reset (memoized catalog, no POST), and both deletions verified by AST');
