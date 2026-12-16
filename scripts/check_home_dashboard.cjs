// Render the actual PersonalHome (stocks-only homepage) without network/model calls.
// Contract: cards only; no h1/intro/self-select title/form/management/risk/news/calendar/task.
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const assert = require('node:assert/strict');
const ui = require('node:module').createRequire(path.resolve(__dirname, '../frontend/package.json'));
const ts = ui('typescript'), React = ui('react'), jsx = ui('react/jsx-runtime');
const {renderToStaticMarkup} = ui('react-dom/server');
const root = path.resolve(__dirname, '..');
function load(file, imports) {
  const exports = {};
  const code = ts.transpileModule(fs.readFileSync(path.join(root, file), 'utf8'), {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX},
  }).outputText;
  vm.runInNewContext(code, {exports, require: name => {
    if (name in imports) return imports[name];
    throw Error('Unexpected import: ' + name);
  }, Date, Intl, Number, Math, Set, Object, JSON, Map, document: undefined,
  queueMicrotask, AbortController, setTimeout, clearTimeout});
  return exports;
}
const helper = load('frontend/src/lib/personalHome.ts', {});
const api = load('frontend/src/lib/api.ts', {react: React});
const stockJudgment = load('frontend/src/lib/stockJudgment.ts', {});
// A fetch in PersonalHome would be a contract breach, so any useApi call throws.
const useApi = () => { throw Error('PersonalHome must not call useApi'); };
const runtime = {react: React, 'react/jsx-runtime': jsx};
const exits = load('frontend/src/components/SoftPathExits.tsx', runtime);
const paths = load('frontend/src/components/PathCtas.tsx', {...runtime, './SoftPathExits': exits});
const {PersonalHome} = load('frontend/src/components/PersonalWorkspace.tsx', {
  './SoftPathExits': exits, './PathCtas': paths,
  react: React, 'react/jsx-runtime': jsx,
  '../lib/FormFields': {FormInput: p => React.createElement('input', p), FormSelect: p => React.createElement('select', p)},
  '../lib/personalHome': helper,
  '../lib/stockJudgment': stockJudgment,
  '../lib/api': {...api, useApi},
});
const base = {focus: 'NVDA', groups: {NVDA: '重点观察'}, onTab: () => {}};
function render(props) {
  return renderToStaticMarkup(React.createElement(PersonalHome, {...base, onStock: () => {}, ...props}));
}
function element(props) { return PersonalHome({...base, onStock: () => {}, ...props}); }
function collect(node, out = []) {
  if (!node || typeof node !== 'object') return out;
  if (Array.isArray(node)) { for (const n of node) collect(n, out); return out; }
  if (node.props) { out.push(node); collect(node.props.children, out); }
  return out;
}
const quoteA = {status: 'ok', source: 'polygon', delay: 'scanner delay',
  retrieved_at: '2026-10-28T08:10:00Z',
  data: {name: 'NVIDIA Corp', regular: {price: 101.5, change_pct: 1.25, timestamp: '2026-10-27T20:00:00Z'}}};
const quoteB = {status: 'stale', source: 'A very long provider name that overflows the card', delay: 'provider delay unverified',
  retrieved_at: '2026-10-28T08:11:00Z',
  data: {name: 'Apple Inc', regular: {price: 0, change_pct: -3.5, timestamp: '2026-10-27T21:30:00Z'}}};
const symbols = ['NVDA', 'AAPL'];
const quotes = {NVDA: quoteA, AAPL: quoteB};
const frozen = JSON.stringify({symbols, quotes});
const html = render({symbols, quotes});

// 1. Shell: one section, no two-column frame, card grid only.
assert.match(html, /<section class="personal-home personal-home-cards"[^>]*aria-label="自选股票"/);
assert.equal((html.match(/<section/g) || []).length, 1);
assert.match(html, /class="home-quotes"/);
assert.equal((html.match(/class="home-quote-card(?:\s|")/g) || []).length, 2);
for (const gone of [/<h1/, /个人观察台/, /我的市场/, /从自选行情开始/, /自选行情/, /home-watch/, /home-controls/,
  /home-shortcuts/, /home-risk/, /home-task/, /home-event/, /home-columns/, /<input/, /<select/, /<form/,
  /快捷入口/, /未分组/, /查看 \/ 管理自选/]) {
  assert.doesNotMatch(html, gone, 'homepage must not render ' + gone);
}
assert.doesNotMatch(html, /实时/, 'ok must never be labelled real-time');

// 2. Card content and provenance stay intact; source time differs from retrieval time.
assert.match(html, /进入 NVDA 个股判断/);
assert.ok(html.indexOf('>NVDA<') < html.indexOf('>AAPL<'), 'input symbol order preserved');
assert.match(html, /NVIDIA Corp/);
assert.match(html, /101\.50/);
assert.match(html, /\+1\.25%/);
assert.match(html, /源 polygon/);
assert.match(html, /延迟 · scanner delay/);
assert.match(html, new RegExp('源时间 ' + helper.formatBeijing(quoteA.data.regular.timestamp)));
assert.match(html, new RegExp('获取 ' + helper.formatBeijing(quoteA.retrieved_at)));
assert.notEqual(helper.formatBeijing(quoteA.data.regular.timestamp), helper.formatBeijing(quoteA.retrieved_at));
// 0 and negative values are valid data, not missing.
assert.match(html, /<strong>0\.00<\/strong>/);
assert.match(html, /-3\.50%/);
assert.match(html, /home-quote-change down/);
assert.match(html, /qs-stale[^>]*>旧数据/);
assert.doesNotMatch(html, />延迟 · provider delay unverified</, 'long delay text collapses to 延迟未核验');
assert.match(html, /title="provider delay unverified"/, 'full delay string stays on the title');
assert.match(html, /延迟 · 延迟未核验/);

// 3. Status labels; unknown is surfaced instead of silently dropped.
for (const [status, label] of [['stale', '旧数据'], ['unavailable', '暂不可用'], ['unknown', '未核验'], ['partial', '部分']]) {
  const card = render({symbols: ['NVDA'], quotes: {NVDA: {...quoteA, status}}});
  assert.match(card, new RegExp('qs-' + status + '[^>]*>' + label));
}
assert.match(render({symbols: ['NVDA'], quotes: {NVDA: {...quoteA, status: 'ok'}}}), /home-quote-card/);
assert.doesNotMatch(render({symbols: ['NVDA'], quotes: {NVDA: {...quoteA, status: 'ok'}}}), /quote-status/);

// 4. Missing values become em dashes; daily close keeps date and says non-intraday.
const missing = render({symbols: ['NVDA'], quotes: {}});
assert.match(missing, /<strong>—<\/strong>/);
assert.match(missing, /home-quote-name">—</);
assert.match(missing, /源 等待报价/);
assert.match(missing, /延迟 · 未核验/);
assert.match(missing, /源时间 —/);
assert.match(missing, /获取 —/);
assert.match(missing, /qs-missing[^>]*>—/);
const daily = render({symbols: ['NVDA'], quotes: {NVDA: {status: 'ok', source: 'cboe',
  data: {name: 'Index', observation_basis: 'daily_close', as_of: '2026-10-22'}}}});
assert.match(daily, /源时间 2026-10-22 日收盘（非盘中）/);
assert.doesNotMatch(daily, /00:00/);

// 5. Empty watchlist: status + exit CTAs only (回判断/去搜索); no cards/forms/auto-added symbol.
const empty = render({symbols: [], quotes: {}});
assert.match(empty, /role="status"[^>]*>暂无自选股票，顶部搜索代码即可加入并进入判断/);
assert.match(empty, /回判断/);
assert.match(empty, /去搜索/);
assert.doesNotMatch(empty, /home-quote-card|<input|<select|<form/);

// 6. Cards remain buttons into judgment; inputs are not mutated.
// PersonalHome uses hooks, so avoid calling the function component outside React render.
assert.match(html, /aria-label="进入 NVDA 个股判断"/);
assert.match(html, /aria-label="进入 AAPL 个股判断"/);
assert.equal((html.match(/class="home-quote-card(?:\s|")/g) || []).length, 2);
assert.equal(JSON.stringify({symbols, quotes}), frozen, 'render must not mutate caller data');
console.log('PASS: stocks-only homepage renders one card grid, preserves quote provenance/order/zero/negative/missing/daily-close semantics, issues no fetch, mutates nothing, and keeps judgment entry cards.');
