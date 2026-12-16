// 开发回归：编译真实的 InfoHint.tsx，用假的 React hooks / document / timer 驱动，
// 验证真交互（默认隐藏、悬浮、移入气泡、聚焦、Escape、点击钉住、外部点击、卸载清理），
// 不连后端、不发网络、不调模型。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const {createRequire} = require('node:module');
const ui = createRequire(path.resolve('frontend/package.json'));
const ts = ui('typescript');
const jsxRuntime = ui('react/jsx-runtime');

const TSX = {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX};
const FILE = 'frontend/src/components/InfoHint.tsx';
const CSS = 'frontend/src/components/infoHint.css';
const source = fs.readFileSync(FILE, 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions: TSX}).outputText;

const el = (type, props = {}, ...kids) =>
 jsxRuntime.jsx(type, {...props, children: kids.length === 0 ? undefined : kids.length === 1 ? kids[0] : kids});

// ---- 假的 DOM / timer -------------------------------------------------------
function makeDocument() {
 const listeners = [];
 return {
  listeners,
  addEventListener(type, fn, capture) {
   listeners.push({type, fn, capture});
  },
  removeEventListener(type, fn) {
   const index = listeners.findIndex((item) => item.type === type && item.fn === fn);
   if (index >= 0) listeners.splice(index, 1);
  },
  dispatch(type, event) {
   listeners.filter((item) => item.type === type).forEach((item) => item.fn(event));
  },
 };
}

function makeTimers() {
 let seq = 0;
 const pending = new Map();
 return {
  setTimeout(fn, ms) {
   const id = ++seq;
   pending.set(id, {fn, ms});
   return id;
  },
  clearTimeout(id) {
   pending.delete(id);
  },
  runAll() {
   const jobs = [...pending.values()];
   pending.clear();
   jobs.forEach((job) => job.fn());
  },
  get size() {
   return pending.size;
  },
 };
}

// ---- 假的 React hooks -------------------------------------------------------
const focusCalls = [];
const doms = new WeakMap();
const domOf = (node) => doms.get(node);
let instance = null;

function attach(tree, parent) {
 if (Array.isArray(tree)) {
  tree.forEach((item) => attach(item, parent));
  return;
 }
 if (!tree || typeof tree !== 'object') return;
 const dom = {
  type: tree.type,
  parent,
  focus() {
   focusCalls.push(tree);
  },
 };
 dom.contains = (other) => {
  let cur = other;
  while (cur) {
   if (cur === dom) return true;
   cur = cur.parent;
  }
  return false;
 };
 doms.set(tree, dom);
 if (tree.props && tree.props.ref && typeof tree.props.ref === 'object') tree.props.ref.current = dom;
 attach(tree.props && tree.props.children, dom);
}

function makeInstance() {
 const state = [];
 const deps = [];
 const cleanups = [];
 const effects = [];
 let slot = 0;
 let dirty = false;
 let props = null;
 let root = null;
 const hooks = {
  useState(initial) {
   const index = slot++;
   if (!(index in state)) state[index] = initial;
   return [
    state[index],
    (value) => {
     const next = typeof value === 'function' ? value(state[index]) : value;
     if (!Object.is(next, state[index])) {
      state[index] = next;
      dirty = true;
     }
    },
   ];
  },
  useRef(initial) {
   const index = slot++;
   if (!(index in state)) state[index] = {current: initial};
   return state[index];
  },
  useEffect(fn, values) {
   const index = slot++;
   const previous = deps[index];
   const changed = !previous || !values || values.length !== previous.length || values.some((value, i) => !Object.is(value, previous[i]));
   if (changed) {
    deps[index] = values || null;
    effects.push(() => {
     if (typeof cleanups[index] === 'function') cleanups[index]();
     cleanups[index] = fn();
    });
   }
  },
 };
 function render(next) {
  if (next !== undefined) props = next;
  let turns = 0;
  do {
   dirty = false;
   slot = 0;
   root = componentModule.exports.default(props);
   attach(root, null);
   const jobs = effects.splice(0);
   jobs.forEach((job) => job());
   assert.ok(++turns < 10, 'render loop did not settle');
  } while (dirty);
  return root;
 }
 function unmount() {
  cleanups.forEach((fn) => {
   if (typeof fn === 'function') fn();
  });
  cleanups.length = 0;
 }
 return {hooks, render, unmount, get root() { return root; }};
}

const hooksProxy = {
 useState: (...args) => instance.hooks.useState(...args),
 useRef: (...args) => instance.hooks.useRef(...args),
 useEffect: (...args) => instance.hooks.useEffect(...args),
};

// ---- 加载真实组件 -----------------------------------------------------------
const doc = makeDocument();
const timers = makeTimers();
const componentModule = {exports: {}};
const sandbox = {
 module: componentModule,
 exports: componentModule.exports,
 require(name) {
  if (name === 'react') return hooksProxy;
  if (name === 'react/jsx-runtime') return jsxRuntime;
  if (name === './infoHint.css') return {};
  throw new Error('InfoHint must not import ' + name);
 },
 document: doc,
 setTimeout: timers.setTimeout,
 clearTimeout: timers.clearTimeout,
 console,
};
Object.defineProperty(sandbox, 'fetch', {get() { throw new Error('InfoHint must not fetch'); }});
Object.defineProperty(sandbox, 'XMLHttpRequest', {get() { throw new Error('InfoHint must not use XMLHttpRequest'); }});
vm.runInNewContext(compiled, sandbox);
const InfoHint = componentModule.exports.default;
assert.equal(componentModule.exports.hintShift(136, 320, 600), 196, 'narrow desktop window keeps the popup inside the left edge');
assert.equal(componentModule.exports.hintShift(1275, 320, 1280), -7, 'right edge stays within the viewport');
assert.equal(componentModule.exports.hintShift(500, 320, 1280), 0, 'well-positioned popup stays anchored');
assert.equal(typeof InfoHint, 'function', 'InfoHint 默认导出必须是组件');

// ---- 虚拟树查询 -------------------------------------------------------------
const nodes = (tree) => (Array.isArray(tree) ? tree.flatMap(nodes) : tree && typeof tree === 'object' ? [tree, ...nodes(tree.props && tree.props.children)] : []);
function texts(tree, out = []) {
 if (Array.isArray(tree)) {
  tree.forEach((item) => texts(item, out));
  return out;
 }
 if (typeof tree === 'string' || typeof tree === 'number') {
  out.push(String(tree));
  return out;
 }
 if (tree && typeof tree === 'object') texts(tree.props && tree.props.children, out);
 return out;
}
const flat = (tree) => texts(tree).join(' ');
const byClass = (tree, name) => nodes(tree).find((node) => String((node.props && node.props.className) || '').includes(name));
const triggerOf = (tree) => nodes(tree).find((node) => node.type === 'button');
const panelOf = (tree) => nodes(tree).find((node) => node.props && node.props.role === 'tooltip');
const bodyOf = (tree) => nodes(tree).find((node) => String((node.props && node.props.className) || '') === 'info-hint-body');
const described = (tree) => nodes(tree).find((node) => node.type === 'button').props['aria-describedby'];

function mount(label, children, warning) {
 instance = makeInstance();
 const props = {label, children, ...(warning === undefined ? {} : {warning})};
 let tree = instance.render(props);
 return {
  get tree() { return tree; },
  rerender(next) { tree = instance.render(next); return tree; },
  unmount: instance.unmount,
 };
}

// 1) 默认：气泡隐藏，按钮只做入口，aria 关系正确
{
 const hint = mount('阅读说明与来源状态', [el('p', {}, '说明A'), el('p', {}, '说明B')]);
 let tree = hint.tree;
 const trigger = triggerOf(tree);
 const panel = panelOf(tree);
 assert.ok(trigger, '必须有提示按钮');
 assert.equal(trigger.props.type, 'button', '不能用 span 冒充按钮');
 assert.equal(trigger.props['aria-expanded'], false, '默认收起');
 assert.equal(trigger.props['aria-describedby'], undefined, '收起时不声明描述目标');
 assert.match(String(trigger.props['aria-label']), /阅读说明与来源状态/, '按钮有可读名称');
 assert.ok(trigger.props['aria-controls'], '按钮用 aria-controls 指向气泡');
 assert.equal(trigger.props['aria-controls'], panel.props.id, 'aria-controls 必须等于气泡 id');
 assert.match(String(panel.props.id), /^info-hint-\d+$/, '气泡必须有稳定唯一 id');
 assert.equal(panel.props.role, 'tooltip', '气泡角色必须是 tooltip');
 assert.equal(panel.props.hidden, true, '默认视觉隐藏');
 assert.match(flat(tree), /说明A\s+说明B/, '子内容仍完整保留在气泡里');
 const id = panel.props.id;

 // 2) 悬浮进入即显示，离开先保留以便移入气泡
 const wrapper = byClass(tree, 'info-hint');
 wrapper.props.onMouseEnter();
 tree = hint.rerender();
 assert.equal(triggerOf(tree).props['aria-expanded'], true);
 assert.equal(described(tree), id, '展开时 aria-describedby 指向气泡');
 assert.equal(panelOf(tree).props.hidden, false, '悬浮展开');
 wrapperOf(hint.tree).props.onMouseLeave();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, false, '离开图标不立刻消失');
 assert.equal(timers.size, 1, '离开后用一个延时关闭 timer');
 timers.runAll();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, true, '延时结束才收起');

 // 3) 鼠标从图标移进气泡仍可阅读
 wrapperOf(tree).props.onMouseEnter();
 tree = hint.rerender();
 wrapperOf(tree).props.onMouseLeave();
 tree = hint.rerender();
 assert.equal(timers.size, 1);
 bodyOf(tree).props.onMouseEnter();
 timers.runAll();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, false, '移入气泡后计时器被取消，长文字可读');
 assert.equal(timers.size, 0);
 // 离开气泡（同一 hover 容器）再延时收起
 wrapperOf(tree).props.onMouseLeave();
 timers.runAll();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, true);

 // 4) 键盘聚焦显示、Escape 关闭并把焦点还给按钮
 wrapperOf(tree).props.onFocus();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, false, '聚焦也显示提示');
 assert.equal(doc.listeners.length, 2, '展开时才挂 pointerdown/keydown');
 doc.dispatch('keydown', {key: 'Escape', target: doc});
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, true, 'Escape 关闭');
 assert.equal(doc.listeners.length, 0, '关闭后立即移除全局监听');

 // 5) 焦点移出关闭
 wrapperOf(tree).props.onFocus();
 tree = hint.rerender();
 wrapperOf(tree).props.onBlur({relatedTarget: null});
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, true, '焦点离开关闭');

 // 6) 点击钉住、再次点击关闭；点击外部关闭；点击内部不关闭
 triggerOf(tree).props.onClick();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, false, '点击打开');
 triggerOf(tree).props.onClick();
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, true, '再次点击关闭');
 triggerOf(tree).props.onClick();
 tree = hint.rerender();
 assert.equal(doc.listeners.length, 2, '钉住时监听外部点击');
 doc.dispatch('pointerdown', {target: domOf(bodyOf(tree))});
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, false, '点击气泡内部不关闭');
 doc.dispatch('pointerdown', {target: {}});
 tree = hint.rerender();
 assert.equal(panelOf(tree).props.hidden, true, '点击外部关闭');

 // 7) 动态 label/children 不丢内容，id 稳定
 const firstId = panelOf(tree).props.id;
 hint.rerender({label: '新的说明', children: [el('p', {}, '替换后的说明')], warning: true});
 tree = hint.tree;
 assert.equal(panelOf(tree).props.id, firstId, '重渲染 id 稳定');
 assert.match(String(triggerOf(tree).props['aria-label']), /新的说明/);
 assert.match(String(triggerOf(tree).props['aria-label']), /来源状态异常/);
 assert.ok(String(triggerOf(tree).props.className).includes('is-warning'), '来源异常用按钮状态提醒');
 assert.match(flat(tree), /替换后的说明/);
 assert.doesNotMatch(flat(tree), /说明A/, '旧内容不残留');

 // 8) 卸载清理待执行 timer 与全局监听
 wrapperOf(tree).props.onMouseEnter();
 tree = hint.rerender();
 wrapperOf(tree).props.onMouseLeave();
 assert.equal(timers.size, 1);
 assert.equal(doc.listeners.length, 2);
 hint.unmount();
 assert.equal(timers.size, 0, '卸载后不遗留 timer 回调');
 assert.equal(doc.listeners.length, 0, '卸载后不遗留监听器');
}

// 9) 同一模块内重新挂载会得到新的唯一 id（不冲突）
{
 const one = mount('甲', [el('p', {}, '甲说明')]);
 const idOne = panelOf(one.tree).props.id;
 one.unmount();
 const two = mount('乙', [el('p', {}, '乙说明')]);
 const idTwo = panelOf(two.tree).props.id;
 assert.notEqual(idOne, idTwo, '不同实例不能共用同一个 id');
 assert.match(flat(two.tree), /乙说明/);
 two.unmount();
}

function wrapperOf(tree) {
 return byClass(tree, 'info-hint');
}

// 10) CSS 必须显式兜底 hidden，窄屏改成固定阅读层，宽度不越屏
{
 const css = fs.readFileSync(CSS, 'utf8');
 assert.match(css, /\.info-hint-panel\[hidden\]\s*\{[^}]*display:\s*none\s*!important/, 'hidden 必须有 display:none!important 兜底');
 assert.doesNotMatch(css, /details[^{]*\.info-hint-panel/, '不能依赖 details 的可视状态');
 assert.match(css, /width:\s*min\(320px,\s*calc\(100vw\s*-\s*24px\)\)/, '宽屏气泡宽度有上限');
 assert.match(css, /max-height:\s*min\(60vh,\s*340px\)/, '长文字可滚动而不是撑破页面');
 assert.match(css, /@media \(max-width:\s*480px\)/, '窄屏单独规则');
 assert.match(css, /position:\s*fixed;\s*left:\s*12px;\s*right:\s*12px;/, '390 窄屏改为左右 12px 的固定阅读层');
}

// 11) 组件本身不发起任何业务请求/回调：只接受 label/children/warning 三个展示 props
{
 const propsType = source.match(/type Props = \{([^}]*)\}/);
 assert.ok(propsType, 'InfoHint 必须显式声明展示型 props');
 assert.match(propsType[1], /label:\s*string/);
 assert.match(propsType[1], /children:\s*ReactNode/);
 assert.match(propsType[1], /warning\?:\s*boolean/);
 assert.doesNotMatch(source, /\buseApi\b|\bapi\(|fetch\(|XMLHttpRequest|localStorage|sessionStorage/, '提示组件不得触达请求/存储');
}

console.log('check_info_hint: all assertions passed');
