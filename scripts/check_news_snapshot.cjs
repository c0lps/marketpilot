#!/usr/bin/env node
// News snapshot isolation: offline assertions against the real NewsIntelligence
// component plus an isolated synthetic acceptance page for visual review.
//
//   node scripts/check_news_snapshot.cjs            # offline checks only
//   node scripts/check_news_snapshot.cjs --serve    # + synthetic page on 127.0.0.1:0
//
// --serve bundles the *real* component with esbuild behind a small React fixture
// wrapper. The wrapper owns symbol/scenario state and calls the real
// refreshApiPrefix('/intelligence/') so the same mounted component rereads the
// fake backend; nothing is remounted with a key. Every GET is answered from
// synthetic fixtures, every POST is rejected with 409 and counted. It never
// reads production data, never calls a provider and never starts a service.
// The default run is headless.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.resolve(__dirname, '..');
const uiRequire = require('node:module').createRequire(path.join(ROOT, 'frontend/package.json'));
const ts = uiRequire('typescript');
const compile = (file) => ts.transpileModule(fs.readFileSync(path.join(ROOT, file), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

// Fixture dates are generated at run time so the 7-day window never expires.
const NOW_ISO = new Date().toISOString();
const BEIJING_DAY = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai' }).format(new Date());

// ------------------------------------------------------------------ offline
const readiness = {};
vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts'), { exports: readiness });
const evidence = {};
vm.runInNewContext(compile('frontend/src/components/EvidencePreview.tsx'), {
  exports: evidence, require: (name) => (name === 'react/jsx-runtime' ? uiRequire(name) : { default: () => null }),
  Date, Number, JSON, Math, console,
});

function fixtureEvent(id, title) {
  return {
    event_id: id, title, label: '公司', verification: '未核实', pathway: '待核查影响路径', association_note: '关联待核查',
    source: 'Fixture wire', source_status: 'ok',
    sources: [{ source: 'Fixture wire', url: 'https://example.com/' + id }],
    published_at: NOW_ISO, first_seen_at: NOW_ISO,
    stock_impacts: [], tracking: {}, matched_scope: 'company',
  };
}
function payload(ticker, events) {
  return { ticker, events, sources: [], limitations: [], quick_reports: [], deep_reports: [] };
}
const TSLA = () => payload('TSLA', Array.from({ length: 83 }, (_, i) => fixtureEvent('tsla-' + i, 'TSLA 事件 ' + i)));
const AAPL = () => payload('AAPL', [fixtureEvent('aapl-1', 'AAPL 新品发布'), fixtureEvent('aapl-2', 'AAPL 财报超预期')]);

function harness() {
  const state = [], deps = [], cleanups = [];
  let slot = 0, effects = [], dirty = false;
  const hooks = {
    useState(value) { const i = slot++; if (!(i in state)) state[i] = value; return [state[i], (v) => { const next = typeof v === 'function' ? v(state[i]) : v; if (!Object.is(next, state[i])) { state[i] = next; dirty = true; } }]; },
    useRef(value) { const i = slot++; return state[i] || (state[i] = { current: value }); },
    useEffect(fn, values) { const i = slot++; if (!deps[i] || values.some((v, j) => v !== deps[i][j])) { deps[i] = values; effects.push(() => { cleanups[i]?.(); cleanups[i] = fn(); }); } },
  };
  let data = TSLA(), error = '';
  let props = { symbol: 'TSLA', mode: 'news', onMode() {}, onBacktest() {} };
  const api = {
    dateTime: () => 'fixture',
    useApi: (key) => key === '/llm-budget' ? { data: { configured: false }, error: '' }
      : typeof key === 'string' && key.startsWith('/intelligence/') ? { data, error } : { data: null, error: '' },
    refreshApiPrefix: () => { throw new Error('snapshot check must not refresh'); },
    api: () => { throw new Error('snapshot check must not submit a request'); },
  };
  const readerStub = function EventReader() { return null; };
  const output = {};
  vm.runInNewContext(compile('frontend/src/components/NewsIntelligence.tsx'), {
    exports: output,
    require: (name) => name === 'react' ? hooks
      : name === '../lib/api' ? api
      : name === '../lib/llmReadiness' ? readiness
      : name === './EventReader' ? { default: readerStub }
      : name === './EvidencePreview' ? evidence
      : name === '../lib/quickProgress' ? { useQuickProgress: () => ({ data: null, error: '', revision: '', done: false }) }
      : name.endsWith('/FormFields') ? { FormInput: 'input', FormSelect: 'select', FormTextarea: 'textarea' }
      : name === 'react/jsx-runtime' ? uiRequire(name) : { default: () => null },
    Date, Number, JSON, Math, console, localStorage: { getItem: () => '' },
  });
  function render() {
    let tree, turns = 0;
    do { dirty = false; slot = 0; tree = output.default(props); const jobs = effects; effects = []; jobs.forEach((fn) => fn()); assert.ok(++turns < 10); } while (dirty);
    return tree;
  }
  // Same component body with effects left unflushed: this is the first paint a
  // symbol switch produces, before any effect can hide stale content.
  function probe() { slot = 0; return output.default(props); }
  return {
    render, probe, readerStub,
    stock(value) { props = { ...props, symbol: value }; },
    setData(value) { data = value; },
    loading() { data = null; error = ''; },
    incoming(id, title) { data = { ...data, events: [fixtureEvent(id, title), ...(data?.events || [])] }; },
    unmount() { cleanups.forEach((fn) => fn?.()); },
  };
}
const nodes = (tree) => Array.isArray(tree) ? tree.flatMap(nodes) : tree && typeof tree === 'object' ? [tree, ...nodes(tree.props?.children)] : [];
const text = (tree) => Array.isArray(tree) ? tree.map(text).join('') : tree && typeof tree === 'object' ? text(tree.props?.children) : typeof tree === 'string' || typeof tree === 'number' ? String(tree) : '';
const articles = (tree) => nodes(tree).filter((n) => n.type === 'article' && n.props.className === 'news-event');
const heading = (article) => { const node = nodes(article).find((n) => n.type === 'h3'); return node ? text(node.props.children) : ''; };
const titles = (tree) => articles(tree).map(heading);
const button = (tree, label) => nodes(tree).find((n) => n.type === 'button' && text(n.props.children) === label);
const allText = (tree) => text(tree);

function checkOffline() {
  // 1) A snapshot only belongs to the symbol that produced it; the first paint
  //    after a switch never shows the previous stock.
  let h = harness(), tree = h.render();
  assert.equal(articles(tree).length, 40, 'the first payload fills the first page');
  h.stock('AAPL'); h.setData(AAPL()); tree = h.probe();
  assert.equal(titles(tree)[0], 'AAPL 新品发布');
  assert.equal(titles(tree).some((t) => t.startsWith('TSLA')), false, 'old snapshot leaked on switch');
  tree = h.render();
  assert.equal(titles(tree).some((t) => t.startsWith('TSLA')), false, 'old snapshot leaked after effects');
  assert.equal(button(tree, '查看 1 条新消息'), undefined, 'a fresh payload is never announced as a new message');
  h.unmount();

  // 2) Loading, a late payload for the wrong ticker, and an empty list stay
  //    honest: nothing from the previous stock is borrowed.
  h = harness(); h.render(); h.stock('AAPL'); h.loading(); tree = h.probe();
  assert.equal(articles(tree).length, 0); assert.match(allText(tree), /正在读取后台新闻/);
  assert.equal(button(tree, '查看 1 条新消息'), undefined, 'no current snapshot means no new-message button');
  h.setData(TSLA()); tree = h.probe();
  assert.equal(articles(tree).length, 0, 'a payload for TSLA must be rejected while AAPL is selected');
  assert.equal(titles(tree).some((t) => t.startsWith('TSLA')), false);
  h.setData(payload('AAPL', [])); tree = h.probe();
  assert.equal(articles(tree).length, 0); assert.match(allText(tree), /当前窗口暂无匹配条目/);
  h.unmount();

  // 3) A -> B -> A returns to A without mixing either list.
  h = harness(); tree = h.render();
  h.stock('AAPL'); h.setData(AAPL()); tree = h.render();
  assert.deepEqual(titles(tree), ['AAPL 新品发布', 'AAPL 财报超预期']);
  h.stock('TSLA'); h.setData(TSLA()); tree = h.render();
  assert.equal(articles(tree).length, 40); assert.equal(titles(tree)[0], 'TSLA 事件 0');
  assert.equal(titles(tree).some((t) => t.startsWith('AAPL')), false);
  h.unmount();

  // 4) Arrival counting is a Set over event_id: a reused title is a new event,
  //    a changed title on a known id is not.
  h = harness(); tree = h.render();
  h.incoming('tsla-new-1', 'TSLA 事件 0'); tree = h.render();
  assert.ok(button(tree, '查看 1 条新消息'), 'a new id with a reused title counts as an arrival');
  assert.equal(articles(tree).length, 40, 'the frozen position survives the arrival');
  button(tree, '查看 1 条新消息').props.onClick(); tree = h.render();
  assert.equal(articles(tree).length, 40, 'the explicit click resets paging to 40');
  assert.equal(titles(tree)[0], 'TSLA 事件 0');
  h.incoming('tsla-new-1', 'TSLA 事件 0 标题改写'); tree = h.render();
  assert.equal(button(tree, '查看 1 条新消息'), undefined, 'a known id is never counted again');
  h.unmount();

  // 5) Pause and an open reader belong to one symbol only.
  h = harness(); tree = h.render();
  button(tree, '暂停更新').props.onClick(); tree = h.render();
  assert.equal(button(tree, '恢复更新').props['aria-pressed'], true);
  h.stock('AAPL'); h.setData(AAPL()); tree = h.render();
  assert.equal(button(tree, '暂停更新').props['aria-pressed'], false, 'pause must not follow the symbol');
  const open = nodes(tree).find((n) => n.type === 'button' && n.props.className === 'event-open');
  open.props.onClick(); tree = h.render();
  assert.ok(nodes(tree).some((n) => n.type === h.readerStub), 'reader opens for AAPL');
  h.stock('TSLA'); h.setData(TSLA()); tree = h.probe();
  assert.equal(nodes(tree).some((n) => n.type === h.readerStub), false, 'the AAPL reader must not render under TSLA');
  h.unmount();
  console.log('PASS: 快照仅绑定当前 symbol；切股首帧即屏蔽旧快照/旧payload；加载中/旧ticker回执/空列表诚实；A→B→A 隔离；event_id Set 计数（同标题新ID计数、同ID改标题不计数）；暂停与 reader 不跨 symbol');
}

// ---------------------------------------------------------------- synthetic
function budgetPayload() {
  return {
    currency: 'CNY', day: BEIJING_DAY, day_boundary: 'Asia/Shanghai', configured: false,
    daily_limit: null, charged_today: '0', committed: '0', reserved_open: '0', uncertain_today: '0',
    remaining: null, paused: false, needs_review: false,
    pending_unknown_charges: [], pending_unknown_count: 0, pending_unknown_limit: 50, pending_unknown_truncated: false,
    recent: [], pricing: {}, pricing_checked_at: BEIJING_DAY,
    disclaimer: '合成验收夹具：不读取本机台账，不是平台账单。', synthetic: true,
  };
}
const SYNTHETIC_TIME = NOW_ISO;
function syntheticEvents(ticker, count) {
  return Array.from({ length: count }, (_, i) => ({
    event_id: ticker.toLowerCase() + '-synthetic-' + String(i).padStart(3, '0'),
    title: ticker + ' 合成快讯 ' + String(i + 1).padStart(3, '0'),
    label: '公司', verification: '未核实', priority: i === 0 ? 'high' : '',
    pathway: '合成影响路径，仅用于版面验收', association_note: '合成关联说明',
    source: 'Fixture wire', source_status: 'ok',
    sources: [{ source: 'Fixture wire', url: 'https://example.com/approx' }, { source: 'Second wire', url: 'https://example.org/approx' }],
    published_at: SYNTHETIC_TIME, first_seen_at: SYNTHETIC_TIME,
    stock_impacts: [{ ticker, direction: 'uncertain', magnitude: 'unknown', basis: 'rule_scan', analysis_action: 'verify', association: 'synthetic', reason: '合成夹具', horizon: '未定' }],
    tracking: {}, matched_scope: 'company',
  }));
}
function syntheticPayload(ticker, events) {
  return {
    ticker, events, sources: [], limitations: ['合成验收夹具，非生产数据；未调用模型。'], quick_reports: [], deep_reports: [],
    config: { terms: [], excluded: [], company_interval: 300, auto_quick: false, sources: [] },
  };
}

const SCENARIOS = {
  tsla: { symbol: 'TSLA', label: 'TSLA · 83 条合成快讯', button: '切换 TSLA（83 条）' },
  aapl: { symbol: 'AAPL', label: 'AAPL · 41 条合成快讯', button: '切换 AAPL（41 条）' },
  loading: { symbol: 'AAPL', label: '加载中（GET 挂起）', button: '加载中（GET 挂起）' },
  stale: { symbol: 'AAPL', label: '旧 ticker(TSLA) 回执', button: '注入旧 ticker(TSLA) 回执' },
  empty: { symbol: 'AAPL', label: '空列表', button: '空列表' },
  incoming: { symbol: 'TSLA', label: '后台 1 条新消息', button: '注入 1 条新消息' },
};
const DEFAULT_SCENARIO = 'tsla';

// Real component + React fixture wrapper. The wrapper holds symbol/scenario in
// its own useState and calls the production refreshApiPrefix so the same
// mounted NewsIntelligence instance rereads the fake backend. No key remount.
function fixtureSource() {
  return `import {useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import NewsIntelligence from './components/NewsIntelligence';
import {refreshApiPrefix} from './lib/api';

const SCENARIOS=${JSON.stringify(Object.fromEntries(Object.entries(SCENARIOS).map(([key, item]) => [key, { symbol: item.symbol, label: item.label, button: item.button }])))};
type Name=keyof typeof SCENARIOS;

function Fixture(){
 const [symbol,setSymbol]=useState('${SCENARIOS[DEFAULT_SCENARIO].symbol}');
 const [scenario,setScenario]=useState<Name>('${DEFAULT_SCENARIO}');
 const [counts,setCounts]=useState({gets:0,posts:0,serverScenario:'${DEFAULT_SCENARIO}',synthetic:true});
 const [busy,setBusy]=useState(false);
 useEffect(()=>{let alive=true;const tick=async()=>{try{const c=await(await fetch('/__counts')).json();if(alive)setCounts(c)}catch{}};tick();const timer=setInterval(tick,2000);return()=>{alive=false;clearInterval(timer)}},[]);
 async function pick(name:Name, twice?:boolean){
  setBusy(true);
  try{await fetch('/__scenario?name='+name)}catch{setBusy(false);return}
  setScenario(name);setSymbol(SCENARIOS[name].symbol);
  // After the commit the mounted component (no key change) rereads via the real
  // api module. The incoming scenario needs a second read: 83 baseline first,
  // then the fake backend returns 83 + exactly 1 new event_id.
  setTimeout(()=>refreshApiPrefix('/intelligence/'),80);
  if(twice)setTimeout(()=>refreshApiPrefix('/intelligence/'),1500);
  setTimeout(()=>setBusy(false),1800);
 }
 return <div className="fixture-root">
  <div className="fixture-controls">
   <span className="fixture-controls-title">切换（同一 React 实例，不重挂载）：</span>
   {(Object.keys(SCENARIOS) as Name[]).map((name)=><button key={name} type="button" data-scenario={name} aria-pressed={scenario===name} disabled={busy} onClick={()=>pick(name,name==='incoming')}>{SCENARIOS[name].button}</button>)}
  </div>
  <p className="fixture-state" data-testid="fixture-state" role="status">当前 symbol={symbol} · 场景={scenario} · GET {counts.gets} 次 · POST {counts.posts} 次（全部 409 拒绝） · 服务器场景={counts.serverScenario}{busy?' · 夹具切换中…':''}</p>
  <NewsIntelligence symbol={symbol} mode="news" onMode={()=>{}} onBacktest={()=>{}}/>
 </div>;
}
createRoot(document.getElementById('root')).render(<Fixture/>);
`;
}

function buildBundle() {
  const esbuild = require(path.join(ROOT, 'frontend/node_modules/esbuild'));
  const outdir = fs.mkdtempSync(path.join(os.tmpdir(), 'marketpilot-news-snapshot-review-'));
  esbuild.buildSync({
    stdin: {
      contents: fixtureSource(),
      resolveDir: path.join(ROOT, 'frontend/src'), sourcefile: 'news-snapshot-fixture.tsx', loader: 'tsx',
    },
    bundle: true, outfile: path.join(outdir, 'NewsSnapshot.js'), format: 'iife', platform: 'browser', target: 'es2020',
    jsx: 'automatic', loader: { '.tsx': 'tsx', '.ts': 'ts', '.css': 'css' },
    define: { 'process.env.NODE_ENV': '"development"' }, write: true, logLevel: 'silent',
  });
  const js = fs.readdirSync(outdir).find((name) => name.endsWith('.js'));
  const css = fs.readdirSync(outdir).find((name) => name.endsWith('.css')) || null;
  assert.ok(js, 'esbuild produced no bundle');
  const dist = path.join(ROOT, 'frontend/dist');
  const indexHtml = path.join(dist, 'index.html');
  assert.ok(fs.existsSync(indexHtml), '先构建前端（npm --prefix frontend run build），合成页需要同版本公共样式');
  const mainStyle = fs.readFileSync(indexHtml, 'utf8').match(/href="(\/assets\/[^"?]+\.css)"/);
  assert.ok(mainStyle, 'frontend/dist/index.html 未找到公共样式');
  const baseCss = fs.readFileSync(path.join(dist, mainStyle[1]), 'utf8');
  return { outdir, js, css, baseCss };
}

function pageHtml(css) {
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>合成验收 · 新闻快照按股票隔离</title>
<style>
body{margin:0;padding:16px;background:#0b1420;color:#c1d0de;font-family:system-ui,-apple-system,"PingFang SC",sans-serif}
.synthetic-banner{padding:10px 12px;border:1px solid #7d6f45;background:#302d26;color:#e8cd8c;font-size:12px;line-height:1.7;border-radius:5px}
.synthetic-banner strong{color:#f2dfa8}
.fixture-root{max-width:1280px;margin:0 auto}
.fixture-controls{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:12px 0 6px;font-size:11px;color:#93aabd}
.fixture-controls-title{color:#c1d0de}
.fixture-controls button{font-size:11px;padding:4px 8px;border:1px solid #314254;background:#142131;color:#a6b7c8;border-radius:3px}
.fixture-controls button[aria-pressed="true"]{border-color:#7d6f45;background:#302d26;color:#e8cd8c}
.fixture-controls button:disabled{opacity:.55}
.fixture-state{margin:4px 0 14px;font-size:11px;color:#93aabd;font-family:ui-monospace,Menlo,monospace}
</style><link rel="stylesheet" href="/fixture-base.css">${css ? `<link rel="stylesheet" href="/${css}">` : ''}</head><body>
<div class="synthetic-banner"><strong>合成验收，非生产数据。</strong> 页面只渲染真实 NewsIntelligence 组件；切换按钮在同一 React 实例内改 symbol/场景，并经真实 refreshApiPrefix('/intelligence/') 触发重读；GET 由本页夹具按场景返回，POST 一律拒绝并计数；不读取真实 data/、不调用模型、不启停服务。控件与计数在组件上方可见。</div>
<div id="root"></div>
<script src="/NewsSnapshot.js"></script>
</body></html>`;
}

function serve() {
  const bundle = buildBundle();
  const state = { scenario: DEFAULT_SCENARIO, switches: 0, started_at: new Date().toISOString(), synthetic: true };
  const counts = { gets: 0, posts: 0 };
  const hits = new Map();
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const send = (status, type, body) => {
      res.writeHead(status, { 'Content-Type': type, 'Cache-Control': 'no-store' });
      res.end(body);
    };
    if (req.method === 'GET' && url.pathname === '/') return send(200, 'text/html; charset=utf-8', pageHtml(bundle.css));
    if (req.method === 'GET' && url.pathname === '/__scenario') {
      const requested = url.searchParams.get('name');
      if (!SCENARIOS[requested]) return send(400, 'application/json; charset=utf-8', JSON.stringify({ detail: '未知合成场景；未改变任何状态。' }));
      state.scenario = requested;
      state.switches += 1;
      hits.clear(); // every switch restarts the staged fixture response
      return send(200, 'application/json; charset=utf-8', JSON.stringify({ scenario: state.scenario, synthetic: true }));
    }
    if (req.method === 'GET' && url.pathname === '/__counts') {
      return send(200, 'application/json; charset=utf-8', JSON.stringify({
        gets: counts.gets, posts: counts.posts, switches: state.switches,
        scenario: state.scenario, serverScenario: state.scenario, started_at: state.started_at, synthetic: true,
      }));
    }
    if (req.method === 'GET' && url.pathname === '/fixture-base.css') return send(200, 'text/css; charset=utf-8', bundle.baseCss);
    if (req.method === 'GET' && url.pathname === '/NewsSnapshot.js') return send(200, 'text/javascript; charset=utf-8', fs.readFileSync(path.join(bundle.outdir, bundle.js)));
    if (req.method === 'GET' && bundle.css && url.pathname === `/${bundle.css}`) return send(200, 'text/css; charset=utf-8', fs.readFileSync(path.join(bundle.outdir, bundle.css)));
    if (req.method === 'GET' && url.pathname === '/api/llm-budget') {
      counts.gets += 1;
      return send(200, 'application/json; charset=utf-8', JSON.stringify(budgetPayload()));
    }
    const news = url.pathname.match(/^\/api\/intelligence\/([A-Z.]+)(\/.*)?$/);
    if (req.method === 'GET' && news) {
      counts.gets += 1;
      const ticker = news[1], tail = news[2] || '';
      if (tail === '/quick-cache') {
        return send(404, 'application/json; charset=utf-8', JSON.stringify({ detail: '合成验收页没有快析回执；未调用模型、未创建任务。' }));
      }
      if (tail) return send(404, 'application/json; charset=utf-8', JSON.stringify({ detail: '合成验收页不支持该只读回执。' }));
      if (state.scenario === 'loading') return; // hold the socket: the component must keep its loading state
      const key = ticker + state.scenario;
      hits.set(key, (hits.get(key) || 0) + 1);
      if (state.scenario === 'stale') {
        // The stale reply belongs to the previous symbol and must be rejected.
        return send(200, 'application/json; charset=utf-8', JSON.stringify(syntheticPayload('TSLA', syntheticEvents('TSLA', 83))));
      }
      if (state.scenario === 'empty') return send(200, 'application/json; charset=utf-8', JSON.stringify(syntheticPayload(ticker, [])));
      if (state.scenario === 'incoming') {
        // 83 base events on the first read, then exactly one extra event_id.
        const events = syntheticEvents('TSLA', 83);
        if (hits.get(key) > 1) events.unshift({ ...syntheticEvents('TSLA', 1)[0], event_id: 'tsla-synthetic-incoming', title: 'TSLA 合成快讯 · 后台新到达' });
        return send(200, 'application/json; charset=utf-8', JSON.stringify(syntheticPayload('TSLA', events)));
      }
      const count = ticker === 'AAPL' ? 41 : 83;
      return send(200, 'application/json; charset=utf-8', JSON.stringify(syntheticPayload(ticker, syntheticEvents(ticker, count))));
    }
    if (req.method !== 'GET') {
      counts.posts += 1;
      req.resume();
      return send(409, 'application/json; charset=utf-8', JSON.stringify({ detail: '合成验收页拒绝写入：不会调用模型、不会创建任务、不会修改任何本地台账。POST 已被计数。' }));
    }
    counts.gets += 1;
    return send(404, 'text/plain; charset=utf-8', 'not found');
  });
  server.listen(0, '127.0.0.1', () => {
    const { port } = server.address();
    console.log(`合成验收页已启动（仅本机 loopback）：http://127.0.0.1:${port}/`);
    console.log('页面控件可切换：TSLA / AAPL / 加载中 / 旧 ticker 回执 / 空列表 / 注入 1 条新消息；同一 React 实例，不重挂载。');
    console.log('“注入 1 条新消息”会切到 TSLA 并重读两次：先 83 条基线，再 83+1 条；约 1.5 秒后出现“查看 1 条新消息”。');
    console.log(`临时 bundle：${bundle.outdir}（os.tmpdir，可随时删除）`);
    console.log('GET 夹具按场景返回；所有 POST 一律 409 拒绝并计数；Ctrl+C 结束。');
  });
  server.on('error', (error) => { console.error('合成页启动失败：', error.message); process.exit(1); });
}

checkOffline();
if (process.argv.includes('--build')) {
  // Build the fixture bundle only (no server): proves the real component still
  // bundles with the React wrapper after frontend changes.
  const built = buildBundle();
  console.log(`PASS: 合成验收 bundle 可构建 → ${path.join(built.outdir, built.js)}${built.css ? ' + ' + built.css : ''}`);
} else if (process.argv.includes('--serve')) serve();
