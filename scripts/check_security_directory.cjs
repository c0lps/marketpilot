// Offline interaction check for the watchlist name search (watch tools).
// It transpiles the real WatchTools.tsx with the local TypeScript compiler and
// stubs React/useApi/FormFields: no backend, no network, no worker, no model, no
// production data. It drives real component state transitions (debounced query,
// click handlers) instead of matching source-code strings.
const assert = require('node:assert/strict'), fs = require('node:fs'), ts = require('../frontend/node_modules/typescript');

// ---------------------------------------------------------------- React stub
let bucket = [], cursor = 0, effects = [];
const timerDelays = [];
function useState(initial) {
  const index = cursor++;
  if (!(index in bucket)) bucket[index] = typeof initial === 'function' ? initial() : initial;
  return [bucket[index], value => { bucket[index] = typeof value === 'function' ? value(bucket[index]) : value; }];
}
function useEffect(effect) { cursor++; effects.push(effect); }
globalThis.setTimeout = (fn, ms) => { timerDelays.push(ms); fn(); return timerDelays.length; };
globalThis.clearTimeout = () => {};

const React = { useState, useEffect };
const apiState = { data: null, error: '', calls: [] };
const apiModule = {
  useApi: (path, period) => {
    apiState.calls.push([path, period]);
    return path ? { data: apiState.data, error: apiState.error } : { data: null, error: '' };
  },
};
const FormInput = props => ({ type: 'input', props });
const FormSelect = props => ({ type: 'select', props });
const jsx = (type, props, key) => (typeof type === 'function' ? type(props) : { type, props, key });
const jsxRuntime = { jsx, jsxs: jsx, Fragment: 'Fragment' };

function load(file, overrides) {
  const modules = { react: React, 'react/jsx-runtime': jsxRuntime, '../lib/FormFields': { FormInput, FormSelect }, '../lib/api': apiModule, './watchTools.css': {}, ...overrides };
  const code = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const mod = { exports: {} };
  new Function('require', 'module', 'exports', code)(id => {
    if (!(id in modules)) throw new Error('unexpected import: ' + id);
    return modules[id];
  }, mod, mod.exports);
  return mod.exports.default;
}

// --------------------------------------------------------------- tree helpers
function children(node) {
  const value = node?.props?.children;
  const list = Array.isArray(value) ? value : value === undefined ? [] : [value];
  return list.flat(Infinity);
}
function texts(node, out = []) {
  if (node === null || node === undefined || typeof node === 'boolean') return out;
  if (typeof node === 'string' || typeof node === 'number') { out.push(String(node)); return out; }
  if (Array.isArray(node)) { node.forEach(child => texts(child, out)); return out; }
  if (node.props) texts(node.props.children, out);
  return out;
}
function text(node) { return texts(node).join(''); }
function find(node, predicate, out = []) {
  if (!node || typeof node !== 'object') return out;
  if (Array.isArray(node)) { node.forEach(child => find(child, predicate, out)); return out; }
  if (node.props && predicate(node)) out.push(node);
  if (node.props) find(node.props.children, predicate, out);
  return out;
}
function input(tree, label) { return find(tree, node => node.type === 'input' && node.props?.['aria-label'] === label)[0]; }
function symbolButtons(tree) { return find(tree, node => node.type === 'button' && String(node.props?.className || '').includes('symbol-result')); }
function buttonBySymbol(tree, symbol) { return symbolButtons(tree).find(node => text(node).includes(symbol)); }

const WatchTools = load('frontend/src/components/WatchTools.tsx');
const props = {
  symbols: [], quotes: {},
  preferences: { groupNames: ['科技', 'ETF'], groups: { AAPL: '科技' } },
  onPreferences: () => {}, group: 'all', onGroup: () => {}, filter: '', onFilter: () => {},
  onAdd: symbol => { props.adds.push(symbol); return true; },
  adds: [],
};
function render() {
  let tree;
  for (let pass = 0; pass < 8; pass++) {
    cursor = 0; effects = [];
    tree = WatchTools(props);
    const before = JSON.stringify(bucket);
    effects.forEach(effect => effect());
    if (JSON.stringify(bucket) === before) break;
  }
  return tree;
}
function mount(data, errorValue = '') {
  bucket = []; cursor = 0; effects = [];
  apiState.data = data; apiState.error = errorValue; apiState.calls.length = 0;
  timerDelays.length = 0; props.adds.length = 0;
  return render();
}
function type(tree, value) {
  input(tree, '按公司名称查找股票').props.onChange({ target: { value } });
  return render();
}

function item(overrides) {
  return {
    symbol: 'AAPL', name: 'Apple Inc.', directory_asset_type: 'equity', directory_exchange: 'NMS',
    currency: 'USD', mic: 'XNAS', candidate_id: 'AAPL:equity:NMS', selectable: true,
    directory_reference_status: 'reference_only', listing_verified: false,
    asset_type: 'company', identity_state: 'confirmed', ...overrides,
  };
}
const metadata = { source_commit: '7a441e3faa4df27a8e67c212c9db95e9e828a1b8', source_as_of: null, data_basis: 'directory_reference' };
function okBody(items) {
  return { status: 'ok', source: 'FinanceDatabase pinned directory reference (offline)', source_count: 12195, data_basis: 'directory_reference', metadata, items, ambiguous_symbols: [] };
}

// ================================================= 1. results, source and status
const duplicate = {
  symbol: 'DUP', directory_exchange: 'NMS', currency: 'USD', selectable: false,
  asset_type: 'unknown', identity_state: 'unconfirmed',
  ambiguity: { symbol: 'DUP', candidate_count: 2, candidate_ids: ['DUP:equity:NMS', 'DUP:etf:PCX'], note: '同代码多候选' },
};
let tree = mount(okBody([
  item(),
  item({ symbol: 'VTI', name: 'Vanguard Total Stock Market ETF', directory_asset_type: 'etf', directory_exchange: 'PCX', candidate_id: 'VTI:etf:PCX', asset_type: 'unknown', identity_state: 'unconfirmed' }),
  item({ ...duplicate, name: 'Dup Equity', directory_asset_type: 'equity', directory_exchange: 'NMS', candidate_id: 'DUP:equity:NMS' }),
  item({ ...duplicate, name: 'Dup ETF', directory_asset_type: 'etf', directory_exchange: 'PCX', candidate_id: 'DUP:etf:PCX' }),
  item({ symbol: 'TAGX', name: 'Literal <b>not html</b> & Co', directory_asset_type: 'equity', candidate_id: 'TAGX:equity:NMS', selectable: true, asset_type: 'unknown', identity_state: 'unconfirmed' }),
]));
assert.equal(timerDelays.length, 1, 'mount uses the existing debounce timer');
assert.equal(timerDelays[0], 400, 'debounce stays 400ms');
assert.equal(apiState.calls[0][0], null, 'no request before the query reaches two characters');
assert.equal(props.adds.length, 0, 'results are never auto-added');

tree = type(tree, 'aapl');
assert.equal(apiState.calls.at(-1)[0], '/symbol-search?q=aapl', 'search uses the existing useApi path');
assert.equal(apiState.calls.at(-1)[1], 60000, 'polling interval unchanged');
assert.ok(text(tree).includes('离线目录参考，交易状态未核验'), 'directory reference disclaimer is visible');
assert.ok(text(tree).includes('仓库提交 7a441e3faa4d'), 'snapshot commit shown as repository commit only');
assert.ok(!text(tree).includes('2026-10-18'), 'no invented record effective date');

const aapl = buttonBySymbol(tree, 'AAPL');
assert.ok(text(aapl).includes('股票 · 目录参考 · NMS') && text(aapl).includes('USD'), 'directory type and raw exchange shown');
assert.ok(text(aapl).includes('Apple Inc.') && text(aapl).includes('＋'), 'name, code, add affordance');
assert.notEqual(aapl.props.disabled, true, 'unique candidate stays clickable');

const vti = buttonBySymbol(tree, 'VTI');
assert.ok(text(vti).includes('ETF · 目录参考 · PCX'), 'ETF directory classification is labelled as reference');
assert.ok(text(vti).includes('本地身份未确认'), 'local unknown identity is shown separately');
assert.ok(!text(vti).includes('已确认'), 'directory classification never confirms local identity');

const tagx = buttonBySymbol(tree, 'TAGX');
assert.ok(text(tagx).includes('Literal <b>not html</b> & Co'), 'source strings render as literal text');
assert.equal(find(tree, node => node.type === 'b').length, 0, 'no HTML element is created from source text');

const dupButtons = symbolButtons(tree).filter(node => text(node).includes('DUP'));
assert.equal(dupButtons.length, 2, 'ambiguous candidates are listed, not merged');
for (const node of dupButtons) {
  assert.equal(node.props.disabled, true, 'ambiguous candidate button is disabled');
  assert.ok(text(node).includes('同代码多候选，需人工核对，不能直接加入'));
  assert.ok(!text(node).includes('＋'));
  node.props.onClick();
}
tree = render();
assert.deepEqual(props.adds, [], 'disabled ambiguous candidates never call onAdd');

tree = type(tree, 'apple');
assert.equal(props.adds.length, 0, 'still no automatic add');
buttonBySymbol(tree, 'AAPL').props.onClick();
tree = render();
assert.deepEqual(props.adds, ['AAPL'], 'a click adds exactly once');
assert.equal(apiState.calls.at(-1)[0], null, 'query is cleared after adding');
assert.equal(input(tree, '按公司名称查找股票').props.value, '');
assert.equal(props.group, 'all', 'searching never switches the active group');

assert.equal(find(tree, node => node.type === 'select' && node.props?.['aria-label'] === '筛选自选分组').length, 1, 'group selector preserved');
assert.ok(text(tree).includes('全部自选') && text(tree).includes('未分组') && text(tree).includes('科技'), 'existing group options preserved');
assert.ok(find(tree, node => node.type === 'button' && text(node) === '创建分组').length === 1, 'group creation preserved');
assert.ok(text(tree).includes('管理自选后可拖拽排序'), 'existing help note preserved');
assert.equal(find(tree, node => node.props && node.props.dangerouslySetInnerHTML).length, 0, 'no raw HTML injection');

// ========================================================= 2. empty and broken
tree = mount(okBody([]));
tree = type(tree, 'zzzz');
assert.ok(text(tree).includes('离线目录未匹配到名称；仍可直接输入代码。'), 'empty result explains direct code entry');
assert.equal(symbolButtons(tree).length, 0);
const emptyMessage = text(tree);

tree = mount({ data_basis: 'directory_reference', status: 'unavailable', reason: 'directory_hash_mismatch', source_count: 0, metadata: {}, items: [] });
tree = type(tree, 'aapl');
assert.ok(text(tree).includes('离线证券目录不可用（directory_hash_mismatch）；仍可直接输入代码。'), 'unavailable names the reason and the direct-code fallback');
assert.ok(!text(tree).includes('离线目录未匹配到名称'), 'unavailable and empty are different messages');
assert.notEqual(text(tree), emptyMessage);
assert.equal(symbolButtons(tree).length, 0, 'no heatmap fallback results');
assert.equal(props.adds.length, 0);

tree = mount(null, '查询暂不可用');
tree = type(tree, 'aapl');
assert.equal(find(tree, node => node.props?.role === 'alert').length, 1, 'transport errors still surface as an alert');
assert.ok(text(tree).includes('查询暂不可用'));

// A one-character query keeps the request idle; two characters starts it.
tree = mount(okBody([item()]));
tree = type(tree, 'a');
assert.equal(apiState.calls.at(-1)[0], null, 'one character does not search');
tree = type(tree, 'aa');
assert.equal(apiState.calls.at(-1)[0], '/symbol-search?q=aa', 'two characters search');



// A rolling deployment may return the old heatmap search receipt. Do not call it
// an offline directory, render candidates, or allow adding through this receipt.
tree = mount({status:'ok',source:'Nasdaq Stock Screener',items:[item()],source_count:5432});
tree = type(tree,'AAPL');
assert.equal(symbolButtons(tree).length,0);
assert.ok(text(tree).includes('目录版本未就绪'));
assert.deepEqual(props.adds,[]);

console.log('check_security_directory: all assertions passed');
