// 开发回归：直接编译真实 HeatmapDesk.tsx，用假的 React hooks / useApi / echarts /
// usePersistentEChart 驱动真实交互（图内点击钻取、面包屑、图内设置、成分明细），
// 验证默认不再有顶排筛选和批量历史更新按钮，也不发 POST；不连后端、不发网络、不调模型。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const {createRequire} = require('node:module');

const ui = createRequire(path.resolve('frontend/package.json'));
const ts = ui('typescript');
const jsxRuntime = ui('react/jsx-runtime');

const TSX = {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX};
const FILE = 'frontend/src/components/HeatmapDesk.tsx';
const CSS = 'frontend/src/components/heatmapControls.css';
const source = fs.readFileSync(FILE, 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions: TSX}).outputText;

// ---- 合成数据：按 query 的 view 返回板块 / 行业 / 个股三层 -------------------
const envelope = (data, status = 'ok') => ({status, timestamp: '2026-10-28T12:00:00Z', data});
const base = {
  universe: {covered_count: 180, requested_count: 180, membership: null},
  missing_price_count: 2,
  missing_return_count: 3,
  period_note: '周期：1 交易日',
  history_dates: ['2026-10-27', '2026-10-27'],
  source_url: 'https://example.test/nasdaq',
  retrieved_at: '2026-10-28T12:00:00Z',
  source_time_note: '来源时点为前一交易日收盘',
  excluded_count: 7,
};
function sectorData() {
  return {
    ...base,
    chart_data: [
      {kind: 'sector', sector: 'tech', name: '科技', value: 5e12, change_pct: 1.25, count: 120, coverage_pct: 88.5},
      {kind: 'sector', sector: 'fin', name: '金融', value: 2e12, change_pct: -0.8, count: 60, coverage_pct: 75},
    ],
    list: [
      {sector: 'tech', sector_name: '科技', name: '科技', value: 5e12, change_pct: 1.25, count: 120},
      {sector: 'fin', sector_name: '金融', name: '金融', value: 2e12, change_pct: -0.8, count: 60},
    ],
    sectors: [{id: 'tech', name: '科技'}, {id: 'fin', name: '金融'}],
    industries: [],
    totals: {count: 180, value: 7e12, coverage_pct: 83.2, up: 100, down: 80, sectors: 2, industries: 11},
    total_items: 2,
  };
}
function industryData() {
  return {
    ...base,
    chart_data: [
      {kind: 'industry', sector: 'tech', industry: 'semis', name: '半导体', value: 3e12, change_pct: 2.1, count: 50, coverage_pct: 90},
      {kind: 'industry', sector: 'tech', industry: 'software', name: '软件', value: 2e12, change_pct: -1.4, count: 40, coverage_pct: 61},
    ],
    list: [{sector: 'tech', sector_name: '科技', industry: 'semis', name: '半导体', value: 3e12, change_pct: 2.1, count: 50}],
    sectors: [{id: 'tech', name: '科技'}],
    industries: [{id: 'semis', name: '半导体'}, {id: 'software', name: '软件'}],
    totals: {count: 90, value: 5e12, coverage_pct: 77.4, up: 50, down: 40, sectors: 1, industries: 2},
    total_items: 2,
  };
}
function stockData() {
  return {
    ...base,
    chart_data: [
      {kind: 'stock', symbol: 'AAA', name: 'AAA 公司', sector: 'tech', industry: 'semis', value: 1.5e12, change_pct: 2.4, count: 1, coverage_pct: 100},
      {kind: 'stock', symbol: 'BBB', name: 'BBB 公司', sector: 'tech', industry: 'semis', value: 1e12, change_pct: null, count: 1, coverage_pct: 0},
    ],
    list: [
      {symbol: 'AAA', name: 'AAA 公司', market_cap: 1.5e12, change_pct: 2.4},
      {symbol: 'BBB', name: 'BBB 公司', market_cap: null, change_pct: null},
    ],
    sectors: [{id: 'tech', name: '科技'}],
    industries: [{id: 'semis', name: '半导体'}],
    totals: {count: 2, value: 2.5e12, coverage_pct: 60, up: 1, down: 0, sectors: 1, industries: 1},
    total_items: 2,
  };
}

// ---- 假 React hooks ---------------------------------------------------------
const focus = [];
const doms = new WeakMap();
let instance = null;
function attach(tree, parent) {
  if (Array.isArray(tree)) {
    tree.forEach((item) => attach(item, parent));
    return;
  }
  if (!tree || typeof tree !== 'object') return;
  const dom = {type: tree.type, parent};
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
function makeInstance(component) {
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
      const i = slot++;
      if (!(i in state)) state[i] = initial;
      return [state[i], (value) => {
        const next = typeof value === 'function' ? value(state[i]) : value;
        if (!Object.is(next, state[i])) {
          state[i] = next;
          dirty = true;
        }
      }];
    },
    useRef(initial) {
      const i = slot++;
      if (!(i in state)) state[i] = {current: initial};
      return state[i];
    },
    useMemo(fn, values) {
      const i = slot++;
      const prev = deps[i];
      const changed = !prev || !values || values.length !== prev.length || values.some((v, k) => !Object.is(v, prev[k]));
      if (changed) {
        deps[i] = values || null;
        state[i] = fn();
      }
      return state[i];
    },
    useEffect(fn, values) {
      const i = slot++;
      const prev = deps[i];
      const changed = !prev || !values || values.length !== prev.length || values.some((v, k) => !Object.is(v, prev[k]));
      if (changed) {
        deps[i] = values || null;
        effects.push(() => {
          if (typeof cleanups[i] === 'function') cleanups[i]();
          cleanups[i] = fn();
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
      root = expand(component(props));
      attach(root, null);
      effects.splice(0).forEach((job) => job());
      assert.ok(++turns < 12, '渲染未收敛，可能有状态循环');
    } while (dirty);
    return root;
  }
  return {hooks, render, get root() { return root; }};
}
// 组件树里的函数组件（FormSelect/InfoHint/SectorHeatmap 等）只在测试里展开一层，
// 不模拟 hooks，只为断言真实传入的 props。
function expand(tree) {
  if (Array.isArray(tree)) return tree.map(expand);
  if (!tree || typeof tree !== 'object') return tree;
  const props = {...(tree.props || {})};
  if ('children' in props) props.children = expand(props.children);
  if (typeof tree.type === 'function') return expand(tree.type(props));
  return {...tree, props};
}
const hooksProxy = {
  useState: (...args) => instance.hooks.useState(...args),
  useRef: (...args) => instance.hooks.useRef(...args),
  useMemo: (...args) => instance.hooks.useMemo(...args),
  useEffect: (...args) => instance.hooks.useEffect(...args),
  memo: (component) => component,
};

// ---- 假定时器 ---------------------------------------------------------------
function makeTimers() {
  let seq = 0;
  const pending = new Map();
  return {
    setTimeout(fn) { const id = ++seq; pending.set(id, fn); return id; },
    clearTimeout(id) { pending.delete(id); },
    runAll() { const jobs = [...pending.values()]; pending.clear(); jobs.forEach((fn) => fn()); },
    get size() { return pending.size; },
  };
}
const timers = makeTimers();

// ---- 假 echarts / chart / api ----------------------------------------------
const chart = {
  options: [],
  handlers: {},
  setOption(option) { this.options.push(option); },
  off(name) { delete this.handlers[name]; },
  on(name, handler) { this.handlers[name] = handler; },
};
const getChartStub = () => chart;
const usePersistentEChartStub = () => getChartStub;
const echartsStub = {use() {}, init() { return chart; }};
const echartsCharts = {TreemapChart: {}};
const echartsComponents = {TooltipComponent: {}};
const echartsRenderers = {CanvasRenderer: {}};

let apiMode = 'ok';
const useApiLog = [];
const apiCalls = [];
function fakeUseApi(route) {
  useApiLog.push(route);
  if (!route) return {data: null, error: ''};
  if (route.startsWith('/market-history-coverage')) {
    return {data: {counts: {'1wk': 0, '1mo': 0, ytd: 0}, pool: 'all'}, error: ''};
  }
  if (route.startsWith('/industry-heatmap')) {
    if (apiMode === 'error') return {data: null, error: '来源不可用'};
    if (apiMode === 'unavailable') return {data: envelope({reason:'未取得来源数据'},'unavailable'),error:''};
    const query = new URLSearchParams(route.slice(route.indexOf('?') + 1));
    const view = query.get('view');
    const data = view === 'industry' ? industryData() : view === 'stock' ? stockData() : sectorData();
    return {data: envelope(data, apiMode === 'stale' ? 'stale' : 'ok'), error: ''};
  }
  return {data: null, error: ''};
}
async function fakeApi(route, body, method) {
  apiCalls.push({route, body, method});
  return {};
}

// ---- 假组件：只暴露真实接口用到的展示契约 -----------------------------------
const el = (type, props, ...kids) => { const merged = {...(props || {})}; if (kids.length) merged.children = kids.length > 1 ? kids : kids[0]; return {type, props: merged}; };
const FormSelect = (props) => el('select', props);
const FormInput = (props) => el('input', props);
const SectorHeatmap = (props) => el('div', {className: 'sector-heatmap-stub'}, '标普板块 ETF 视图');
const InfoHint = (props) => el('span', {className: 'info-hint-stub', 'data-label': props.label, 'data-warning': props.warning}, props.children);

// ---- 加载真实组件 -----------------------------------------------------------
const componentModule = {exports: {}};
const sandbox = {
  module: componentModule,
  exports: componentModule.exports,
  require(name) {
    if (name === 'react') return hooksProxy;
    if (name === 'react/jsx-runtime') return jsxRuntime;
    if (name === './../lib/FormFields') return {FormSelect, FormInput};
    if (name === '../lib/chart') return {usePersistentEChart: usePersistentEChartStub};
    if (name === 'echarts/core') return echartsStub;
    if (name === 'echarts/charts') return echartsCharts;
    if (name === 'echarts/components') return echartsComponents;
    if (name === 'echarts/renderers') return echartsRenderers;
    if (name === './SectorHeatmap') return {default: SectorHeatmap};
    if (name === './InfoHint') return {default: InfoHint};
    if (name === '../lib/api') return {api: fakeApi, useApi: fakeUseApi, refreshApiPrefix() {}};
    if (name === './heatmapControls.css') return {};
    throw new Error('HeatmapDesk 不得额外引入 ' + name);
  },
  localStorage: {getItem() { return null; }},
  setTimeout: timers.setTimeout,
  clearTimeout: timers.clearTimeout,
  console,
  URLSearchParams,
  Intl,
};
vm.runInNewContext(compiled, sandbox);
const HeatmapDesk = componentModule.exports.default;
assert.equal(typeof HeatmapDesk, 'function', 'HeatmapDesk 默认导出必须是组件');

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
const flatNorm = (tree) => flat(tree).replace(/\s+/g, ' ');
const byAria = (tree, label) => nodes(tree).find((node) => node.props && node.props['aria-label'] === label);
const byId = (tree, id) => nodes(tree).find((node) => node.props && node.props.id === id);
const buttonByText = (tree, label) => nodes(tree).find((node) => node.type === 'button' && texts(node).join(' ').trim() === label);
const detailToggle = (tree) => nodes(tree).find((node) => node.type === 'button' && String((node.props && node.props.className) || '').includes('heatmap-controls-detail-toggle'));
function lastHeatmapRequest() {
  return [...useApiLog].reverse().find((route) => route && route.startsWith('/industry-heatmap'));
}
function params(route) {
  const out = {};
  route.split('?')[1].split('&').forEach((pair) => {
    const [key, value] = pair.split('=');
    out[key] = decodeURIComponent(value || '');
  });
  return out;
}
function lastParams() {
  return params(lastHeatmapRequest());
}
function mount(props) {
  instance = makeInstance(HeatmapDesk);
  let tree = instance.render(props);
  return {
    get tree() { return tree; },
    rerender(next) { tree = instance.render(next); return tree; },
  };
}

const calls1 = [];
const calls2 = [];
let tree = mount({sectorValue: null, sectorError: '', onSelect: (symbol) => calls1.push(symbol)}).tree;

// 1) 默认没有顶排筛选、没有批量历史更新区、没有 POST
{
  assert.equal(nodes(tree).filter((node) => ['select', 'input', 'textarea'].includes(node.type)).length, 0, '默认不渲染任何筛选表单');
  const text = flat(tree);
  assert.doesNotMatch(text, /行业全景热力图/, '不再有重复的大标题');
  assert.doesNotMatch(text, /小样本更新|更新当前股票池历史|历史更新：|取消更新|继续未完成更新|只重试未取得历史/, '批量历史更新整块必须消失');
  assert.equal(useApiLog.filter((route) => /^\/market-history(\?|$)/.test(route || '')).length, 0, '不再读取 /market-history 任务');
  assert.ok(useApiLog.some((route) => route && route.startsWith('/market-history-coverage')), '覆盖度查询可保留');
  assert.equal(apiCalls.length, 0, '挂载不发起任何 POST');
}

// 2) 默认先给板块块，参数仍是原 GET
{
  const p = lastParams();
  assert.equal(p.view, 'sector', '默认层级是板块');
  assert.equal(p.sector, 'all');
  assert.equal(p.industry, 'all');
  assert.equal(p.universe, 'all');
  assert.equal(p.period, '1d');
  assert.match(flat(tree), /面积：证券市值 · 颜色：所选周期涨跌幅/, '保留细小图例');
  assert.ok(chart.options.length > 0, '真实 setOption 被调用');
  assert.equal(chart.options.at(-1).series[0].data.length, 2, '板块视图渲染 2 个板块块');
  assert.equal(typeof chart.handlers.click, 'function', '真实 chart.on(click) 被注册');
}

// 3) 统计块与口径说明进 InfoHint；缺失值显示 —，不写 0/NaN
{
  const hint = nodes(tree).find((node) => node.props && node.props['data-label'] === '图表口径与覆盖');
  assert.ok(hint, '图例旁必须有“图表口径与覆盖”说明入口');
  const hintText = flatNorm(hint);
  assert.match(hintText, /2 \/ 11/, '4 大统计块移入说明');
  assert.match(hintText, /83\.2%/, '市值覆盖保留一位小数');
  assert.match(hintText, /不等于全部美股公司/, '保留样本不是全市场的事实');
  assert.match(hintText, /不是同一件事/, '区分来源时点与抓取时间');
  assert.match(hintText, /不代表实时行情/, 'ok 不写成实时');
  assert.match(hintText, /缺价格 2/, '覆盖数字取自接口');
  assert.match(flat(tree), /来源快照：抓取成功不等于实时/, '正常状态直接可见');
  assert.ok(chart.options.at(-1).series[0].data.every((row) => row.change_pct === null || typeof row.change_pct === 'number'), '图表数据不产生 NaN');
  assert.equal(chart.options.at(-1).series[0].data[0].itemStyle.color, '#277c61', '涨跌幅映射为颜色');
}

// 4) 点板块 → 进入该板块行业（真实 click 回调驱动）
{
  chart.handlers.click({data: {kind: 'sector', sector: 'tech', name: '科技'}});
  tree = instance.render();
  let p = lastParams();
  assert.equal(p.view, 'industry', '点板块后层级切到行业');
  assert.equal(p.sector, 'tech');
  assert.equal(p.industry, 'all');
  assert.ok(buttonByText(tree, '科技'), '面包屑显示板块名称而不是机器 id');
  assert.equal(buttonByText(tree, '科技').props['aria-current'], 'page', '当前层在面包屑上标出');
  assert.equal(chart.options.at(-1).series[0].data.length, 2, '板块内行业块已渲染');
}

// 5) 点行业 → 进入该行业个股
{
  chart.handlers.click({data: {kind: 'industry', sector: 'tech', industry: 'semis', name: '半导体'}});
  tree = instance.render();
  const p = lastParams();
  assert.equal(p.view, 'stock');
  assert.equal(p.sector, 'tech');
  assert.equal(p.industry, 'semis');
  assert.match(flat(tree), /科技[\s\S]*半导体/, '面包屑依次显示板块与行业名称');
  assert.equal(buttonByText(tree, '科技').props['aria-current'], undefined, '上级层不再是当前页');
}

// 6) 点股票 → onSelect；换回调后使用最新 ref
{
  chart.handlers.click({data: {kind: 'stock', symbol: 'AAA', industry: 'semis', sector: 'tech'}});
  assert.deepEqual(calls1, ['AAA'], '点击个股打开行情');
  tree = instance.render({sectorValue: null, sectorError: '', onSelect: (symbol) => calls2.push(symbol)});
  chart.handlers.click({data: {kind: 'stock', symbol: 'BBB', industry: 'semis', sector: 'tech'}});
  assert.deepEqual(calls1, ['AAA'], '旧回调不再被调用');
  assert.deepEqual(calls2, ['BBB'], '替换后的 onSelect 立即生效');
}

// 7) 面包屑返回上层 / 全部，重置不发 POST
{
  buttonByText(tree, '科技').props.onClick();
  tree = instance.render();
  let p = lastParams();
  assert.equal(p.view, 'industry');
  assert.equal(p.industry, 'all');
  assert.equal(p.sector, 'tech');
  buttonByText(tree, '全部').props.onClick();
  tree = instance.render();
  p = lastParams();
  assert.equal(p.view, 'sector');
  assert.equal(p.sector, 'all');
  assert.equal(p.industry, 'all');
  assert.equal(apiCalls.length, 0, '返回/重置不触发 POST');
}

// 8) 图表设置：默认不挂表单，显式打开才出现，参数仍作用原 GET
{
  assert.equal(byAria(tree, '热力图股票池'), undefined, '收起时没有表单');
  buttonByText(tree, '图表设置').props.onClick();
  tree = instance.render();
  assert.ok(byAria(tree, '热力图股票池'), '展开后出现股票池');
  assert.ok(byAria(tree, '热力图收益周期'));
  assert.ok(byAria(tree, '热力图市值筛选'));
  assert.ok(byAria(tree, '热力图搜索'));
  assert.equal(byAria(tree, '热力图层级'), undefined, '层级下拉已删除');
  assert.equal(byAria(tree, '热力图板块'), undefined, '板块下拉已删除');
  assert.equal(byAria(tree, '热力图行业'), undefined, '行业下拉已删除');
  const week = nodes(byAria(tree, '热力图收益周期')).find((node) => node.type === 'option' && node.props.value === '1wk');
  assert.equal(week.props.disabled, true, '覆盖不足的非 1d 周期禁用');
  byAria(tree, '热力图股票池').props.onChange({target: {value: 'watchlist'}});
  tree = instance.render();
  assert.equal(lastParams().universe, 'watchlist', '股票池仍进入原 GET');
  byAria(tree, '热力图搜索').props.onChange({target: {value: 'AAA'}});
  tree = instance.render();
  timers.runAll();
  tree = instance.render();
  assert.equal(lastParams().query, 'AAA', '搜索参数仍进入原 GET');
  byAria(tree, '热力图市值筛选').props.onChange({target: {value: '1000000000'}});
  tree = instance.render();
  assert.equal(lastParams().minimum, '1000000000', '市值参数仍进入原 GET');
  assert.equal(apiCalls.length, 0, '改设置不发 POST');
}

// 9) 回到个股层，成分明细：默认不挂，显式展开才出现；收起不丢筛选值
{
  chart.handlers.click({data: {kind: 'sector', sector: 'tech', name: '科技'}});
  tree = instance.render();
  chart.handlers.click({data: {kind: 'industry', sector: 'tech', industry: 'semis', name: '半导体'}});
  tree = instance.render();
  assert.equal(lastParams().view, 'stock', '明细测试在个股层进行');
  assert.equal(byId(tree, 'heatmap-components-detail'), undefined, '默认不渲染明细表');
  detailToggle(tree).props.onClick();
  tree = instance.render();
  assert.ok(byId(tree, 'heatmap-components-detail'), '展开后出现明细区');
  assert.ok(byAria(tree, '热力图排序'), '明细内保留排序');
  assert.match(flatNorm(tree), /1 \/ 1/, '分页信息保留');
  assert.equal(apiCalls.length, 0, '展开明细不触发 POST');
  const bbb = nodes(tree).find((node) => node.type === 'button' && flat(node).includes('BBB'));
  assert.ok(bbb, '明细行存在');
  assert.match(flat(bbb), /—/, '缺失的市值/涨跌显示 —');
  assert.doesNotMatch(flat(tree), /NaN|undefined/, '不输出 NaN/undefined');
  byAria(tree, '热力图排序').props.onChange({target: {value: 'up'}});
  tree = instance.render();
  assert.equal(lastParams().sort, 'up', '排序仍进入原 GET');
  detailToggle(tree).props.onClick();
  tree = instance.render();
  assert.equal(byId(tree, 'heatmap-components-detail'), undefined, '收起后明细卸载');
  assert.equal(lastParams().sort, 'up', '收起不丢排序值');
  assert.equal(lastParams().query, 'AAA', '收起不丢搜索值');
  detailToggle(tree).props.onClick();
  tree = instance.render();
  assert.equal(byAria(tree, '热力图排序').props.value, 'up', '重新展开恢复排序选择');
  assert.equal(byAria(tree, '热力图搜索').props.value, 'AAA', '重新展开恢复搜索词');
}

// 10) 过期缓存状态直接可见，且提示改为 warning
{
  apiMode = 'stale';
  tree = instance.render();
  assert.match(flat(tree), /过期缓存：显示上次成功快照，不是实时数据/, 'stale 状态直接显示');
  const hint = nodes(tree).find((node) => node.props && node.props['data-label'] === '图表口径与覆盖');
  assert.equal(hint.props['data-warning'], true, '过期缓存时说明入口标记异常');
  assert.equal(apiCalls.length, 0);
}

// 11) 错误状态直接可见，缺失统计显示 —
{
  apiMode = 'error';
  tree = instance.render();
  assert.match(flat(tree), /数据错误：来源不可用/, '错误状态直接显示');
  assert.match(flat(tree), /来源不可用/, '空状态回退错误原因');
  const hint = nodes(tree).find((node) => node.props && node.props['data-label'] === '图表口径与覆盖');
  assert.match(flatNorm(hint), /—/, '未取到的统计值显示 —');
  assert.equal(apiCalls.length, 0, '错误状态也不发 POST');
}

// 12) 局部 CSS：只服务图内组件，390 不横向溢出，设置不覆盖画布
{
  const css = fs.readFileSync(CSS, 'utf8');
  assert.match(css, /\.heatmap-controls-panel\{[^}]*max-width:100%/, '设置面板宽度受限');
  assert.match(css, /\.heatmap-controls-panel\{[^}]*display:grid/, '设置面板参与文档流而不是覆盖画布');
  assert.match(css, /@media\(max-width:480px\)/, '窄屏单独规则');
  assert.match(css, /overflow-wrap:anywhere/, '长名称可换行，390 不横向溢出');
  assert.doesNotMatch(css, /\.industry-treemap\s*\{/, '不覆盖原热力图尺寸');
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const selectors = [...clean.matchAll(/(?:^|\})\s*([^{}]+)\{/g)].map((match) => match[1].trim());
  assert.ok(selectors.length > 0, 'CSS 必须可解析');
  for (const selector of selectors) {
    for (const part of selector.split(',')) {
      const one = part.trim();
      if (!one || one.startsWith('@')) continue;
      assert.match(one, /^\.(heatmap-stage|heatmap-controls-)/, 'CSS 选择器必须使用 heatmap-controls-/heatmap-stage 局部类: ' + one);
    }
  }
}

apiMode='unavailable';tree=instance.render();
assert.match(flat(tree),/来源数据暂不可用/);
assert.doesNotMatch(flat(tree),/没有匹配的证券，请调整筛选/,'a missing source must not be described as an empty user filter');
assert.equal(apiCalls.length,0,'source failure never starts history updates');
console.log('check_heatmap_controls: all assertions passed');
