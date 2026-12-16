// 真实 frontend/src/lib/api.ts + useApi，只替换 fetch/时钟/hooks。
// 覆盖：首包、省略包、事件变化、坏协议有界恢复、空数组、旧后端 422/legacy
// 回退、非新闻请求不变、共享订阅/隐藏恢复/切股/最后卸载、强制刷新复用修订。
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const { createRequire } = require('node:module');
const ui = createRequire(path.resolve('frontend/package.json')), ts = ui('typescript');
const compile = p => ts.transpileModule(fs.readFileSync(p, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const apiCode = compile('frontend/src/lib/api.ts');
async function tick() { for (let i = 0; i < 20; i++) await Promise.resolve(); }

const H = 'X-MarketPilot-News-Revision';
const REV_A = 'a'.repeat(64), REV_B = 'b'.repeat(64), REV_C = 'c'.repeat(64), REV_EMPTY = 'd'.repeat(64);
const EV = (id, title, symbol = 'AAPL') => ({ event_id: id, title, published_at: '2026-10-27T01:00:00+00:00', first_seen_at: '2026-10-27T01:00:01+00:00', sources: [{ source_id: 'yahoo-rss:' + symbol, name: 'Yahoo RSS · ' + symbol, status: 'ok', published_at: '2026-10-27T01:00:00+00:00' }], tags: ['earnings'], saved: false, notes: '' });
const meta = (served, symbol = 'AAPL', extra = {}) => ({ ticker: symbol, instrument: { symbol }, collection: { status: 'healthy', usable_sources: 4 }, automation: { enabled: false, status: 'disabled' }, sources: [{ id: 'yahoo-rss:' + symbol, status: 'ok', retry_after_seconds: 0 }], quick_reports: [], config: { terms: [], excluded: [] }, limitations: ['x'], served_at: served, deep_reports: [], ...extra });
const full = (served, events, symbol = 'AAPL', extra = {}) => ({ ...meta(served, symbol, extra), events });
const pollFull = (served, events, revision, symbol = 'AAPL', extra = {}) => ({ ...full(served, events, symbol, extra), _news_poll: { version: 'news-poll:v1', events_revision: revision, events_unchanged: false, events_count: events.length } });
const pollMeta = (served, revision, count, symbol = 'AAPL', extra = {}) => ({ ...meta(served, symbol, extra), _news_poll: { version: 'news-poll:v1', events_revision: revision, events_unchanged: true, events_count: count } });

function environment() {
 let active = null, serial = 0; const timers = new Map(), fetches = [], listeners = new Map();
 const document = { hidden: false, addEventListener: (name, fn) => listeners.set(name, fn) };
 const hooks = {
  useState(initial) { const h = active, i = h.cursor++; if (!(i in h.slots)) h.slots[i] = typeof initial === 'function' ? initial() : initial; return [h.slots[i], value => { if (h.dead) h.lateUpdates++; const next = typeof value === 'function' ? value(h.slots[i]) : value; if (!Object.is(next, h.slots[i])) { h.slots[i] = next; h.dirty = true } }] },
  useRef(initial) { const h = active, i = h.cursor++; if (!(i in h.slots)) h.slots[i] = { current: initial }; return h.slots[i] },
  useEffect(fn, deps) { const h = active, i = h.cursor++, old = h.effects[i]; if (!old || !deps || deps.some((v, k) => v !== old.deps[k])) h.scheduled.push({ i, fn, deps }) },
  useMemo(fn, deps) { const h = active, i = h.cursor++, old = h.slots[i]; if (!old || deps.some((v, k) => v !== old.deps[k])) h.slots[i] = { deps, value: fn() }; return h.slots[i].value },
 };
 hooks.useCallback = (fn, deps) => hooks.useMemo(() => fn, deps);
 const context = {
  document, AbortController, DOMException, queueMicrotask, Date, Intl, Map, Set, Math, Number, JSON, console, String, Object, Array, RegExp, Promise,
  setTimeout(fn, ms) { const id = ++serial; timers.set(id, { fn, ms }); return id }, clearTimeout: id => timers.delete(id),
  setInterval(fn, ms) { const id = ++serial; timers.set(id, { fn, ms, interval: true }); return id }, clearInterval: id => timers.delete(id),
  fetch(url, options = {}) {
   return new Promise((resolve, reject) => {
    const row = {
     path: url.replace(/^\/api/, ''), options, settled: false,
     resolve(value, status = 200) { if (row.settled) return; row.settled = true; resolve({ ok: status >= 200 && status < 300, status, json: async () => value }); },
     reject(error) { if (row.settled) return; row.settled = true; reject(error); },
    };
    if (options.signal) {
     if (options.signal.aborted) { row.reject(new DOMException('aborted', 'AbortError')); return; }
     options.signal.addEventListener('abort', () => row.reject(new DOMException('aborted', 'AbortError')), { once: true });
    }
    fetches.push(row);
   });
  },
 };
 const exports = {};
 vm.runInNewContext(apiCode, { ...context, exports, require: name => name === 'react' ? hooks : {} });
 const api = exports;
 function mount(Component, props) {
  const h = { slots: [], effects: [], scheduled: [], cursor: 0, dirty: false, dead: false, lateUpdates: 0, props,
   render() { let tree, round = 0; do { h.dirty = false; h.cursor = 0; h.scheduled = []; active = h; tree = Component(h.props); active = null; for (const e of h.scheduled) { h.effects[e.i]?.cleanup?.(); h.effects[e.i] = { deps: e.deps, cleanup: e.fn() } } assert.ok(++round < 12, 'render settled'); } while (h.dirty); return tree },
   unmount() { if (h.dead) return; h.dead = true; for (const e of h.effects) e?.cleanup?.() },
  };
  return h;
 }
 function news(props) { return api.useApi(props.path, props.period ?? 10000) }
 function mountNews(path, period) { const h = mount(news, { path, period }); h.render(); return h; }
 const pending = p => fetches.filter(r => r.path === p && !r.settled);
 const count = p => fetches.filter(r => r.path === p).length;
 function resolve(p, value, status) { const rows = pending(p); assert.ok(rows.length > 0, 'pending ' + p); for (const r of rows) r.resolve(value, status); return rows[rows.length - 1]; }
 function reject(p, error) { const rows = pending(p); assert.ok(rows.length > 0, 'pending ' + p); rows[rows.length - 1].reject(error); }
 function fire(ms) { for (const [id, t] of [...timers]) if (t.ms === ms) { if (!t.interval) timers.delete(id); t.fn() } }
 function visibility(hidden) { document.hidden = hidden; listeners.get('visibilitychange')(); }
 async function cleanup(...components) {
  components.forEach(h => h?.unmount()); await tick();
  for (let round = 0; round < 2; round++) { for (const row of fetches) if (!row.settled) row.resolve({}); await tick(); }
  assert.ok(components.every(h => !h || h.lateUpdates === 0), 'no updates after unmount');
 }
 return { api, mountNews, pending, count, resolve, reject, fire, visibility, cleanup, fetches, timers };
}

const AAPL = '/intelligence/AAPL', MSFT = '/intelligence/MSFT', POLL = AAPL + '?view=poll', POLL_MSFT = MSFT + '?view=poll';
const EVENTS = [EV('e1', 'Tesla deliveries'), EV('e2', 'Tesla robotaxi 提示')];
const header = row => row.options.headers ? row.options.headers[H] : undefined;

const cases = [
 ['首包完整且不泄露内部协议', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  const rows = e.pending(POLL); assert.equal(rows.length, 1); assert.equal(header(rows[0]), undefined);
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); const r = h.render();
  assert.deepEqual(r.data.events, EVENTS); assert.equal(r.error, '');
  assert.equal('_news_poll' in r.data, false);
  assert.equal(e.fetches.filter(x => x.options.method === 'POST').length, 0, 'polling creates no POST');
  await e.cleanup(h);
 }],
 ['修订相符只更新 metadata 且复用 events 引用', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render();
  const firstEvents = h.render().data.events;
  e.fire(10000); await tick(); const rows = e.pending(POLL); assert.equal(rows.length, 1);
  assert.equal(header(rows[0]), REV_A, 'revision header reused');
  e.resolve(POLL, pollMeta('t2', REV_A, 2, 'AAPL', { sources: [{ id: 'yahoo-rss:AAPL', status: 'ok', retry_after_seconds: 30 }], automation: { enabled: false, status: 'idle' } }));
  await tick(); const r = h.render();
  assert.equal(r.data.events, firstEvents, 'same events array reference');
  assert.equal(r.data.served_at, 't2'); assert.equal(r.data.sources[0].retry_after_seconds, 30);
  assert.equal(r.data.automation.status, 'idle'); assert.equal('_news_poll' in r.data, false);
  assert.equal(r.error, '');
  await e.cleanup(h);
 }],
 ['事件变化返回全包并换用新修订', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render();
  const firstEvents = h.render().data.events;
  e.fire(10000); await tick(); e.resolve(POLL, pollFull('t2', [EVENTS[0], EV('e3', 'new event')], REV_B)); await tick();
  const r = h.render(); assert.notEqual(r.data.events, firstEvents); assert.equal(r.data.events.length, 2);
  assert.equal(r.data.events[1].event_id, 'e3');
  e.fire(10000); await tick(); assert.equal(header(e.pending(POLL)[0]), REV_B);
  await e.cleanup(h);
 }],
 ['坏协议做一次无修订恢复，坏恢复保留旧数据并报错', async () => {
  const bad = {
   'wrong ticker': p => ({ ...p, ticker: 'MSFT' }),
   'bad revision hex': p => ({ ...p, _news_poll: { ...p._news_poll, events_revision: 'a'.repeat(63) } }),
   'uppercase revision': p => ({ ...p, _news_poll: { ...p._news_poll, events_revision: REV_B.toUpperCase() } }),
   'count mismatch': p => ({ ...p, _news_poll: { ...p._news_poll, events_count: 3 } }),
   'non-bool unchanged': p => ({ ...p, _news_poll: { ...p._news_poll, events_unchanged: 'no' } }),
   'unknown schema': p => ({ ...p, _news_poll: { ...p._news_poll, version: 'news-poll:v0' } }),
   'unchanged carries events': p => ({ ...p, events: EVENTS, _news_poll: { ...p._news_poll, events_unchanged: true } }),
   'events not array': p => ({ ...p, events: { 0: EVENTS[0] }, _news_poll: { ...p._news_poll, events_unchanged: false } }),
  };
  for (const [name, make] of Object.entries(bad)) {
   const e = environment(), h = e.mountNews(AAPL); await tick();
   e.resolve(POLL, pollFull('t1', EVENTS, REV_A));
   await tick(); h.render();
   e.fire(10000); await tick(); const rows = e.pending(POLL); assert.equal(rows.length, 1);
   e.resolve(POLL, make(pollFull('t2', EVENTS, REV_A))); await tick();
   const recover = e.pending(POLL); assert.equal(recover.length, 1, name + ': exactly one recovery read');
   assert.equal(header(recover[0]), undefined, name + ': recovery has no revision');
   const good = pollFull('t3', [EV('e9', 'recovered')], REV_C);
   e.resolve(POLL, good); await tick(); const r = h.render();
   assert.deepEqual(r.data.events, [EV('e9', 'recovered')], name); assert.equal(r.error, '');
   assert.equal(e.count(POLL), 3, name + ': no extra requests');
   await e.cleanup(h);
  }
  // 坏恢复：保留上次正确 data 并显示错误，不递归
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render(); const prior = h.render().data;
  e.fire(10000); await tick(); e.resolve(POLL, { ...pollFull('t2', EVENTS, REV_A), ticker: 'MSFT' }); await tick();
  const recover = e.pending(POLL); assert.equal(recover.length, 1); e.resolve(POLL, { nope: true }); await tick();
  const r = h.render(); assert.equal(r.data, prior, 'last correct data kept'); assert.ok(r.error, 'error surfaced');
  assert.equal(e.count(POLL), 3, 'no recursive retry');
  e.fire(10000); await tick(); assert.equal(header(e.pending(POLL)[0]), undefined, 'revision cleared after failure');
  await e.cleanup(h);
 }],
 ['unchanged 包缺少 base 时做一次无修订完整读取', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollMeta('t1', REV_A, 2)); await tick();
  const recover = e.pending(POLL); assert.equal(recover.length, 1); assert.equal(header(recover[0]), undefined);
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); const r = h.render();
  assert.deepEqual(r.data.events, EVENTS); assert.equal(r.error, '');
  assert.equal(e.count(POLL), 2, 'no base -> one recovery, no recursion');
  await e.cleanup(h);
 }],
 ['空事件数组与 count=0 合法', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', [], REV_EMPTY)); await tick(); let r = h.render();
  assert.deepEqual(r.data.events, []); assert.equal(r.error, '');
  const empty = r.data.events;
  e.fire(10000); await tick(); e.resolve(POLL, pollMeta('t2', REV_EMPTY, 0)); await tick(); r = h.render();
  assert.equal(r.data.events, empty); assert.equal(r.data.served_at, 't2');
  await e.cleanup(h);
 }],
 ['旧后端 422 只回退一次原 full GET 并停用协议', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, { detail: 'unexpected value' }, 422); await tick();
  assert.equal(e.pending(POLL).length, 0); const fallback = e.pending(AAPL); assert.equal(fallback.length, 1);
  assert.equal(header(fallback[0]), undefined); assert.equal(fallback[0].options.cache, undefined);
  e.resolve(AAPL, full('t1', EVENTS)); await tick(); const r = h.render();
  assert.deepEqual(r.data.events, EVENTS); assert.equal(r.error, '');
  e.fire(10000); await tick(); assert.equal(e.pending(POLL).length, 0); assert.equal(e.pending(AAPL).length, 1);
  await e.cleanup(h);
 }],
 ['忽略 view 的 legacy 完整 JSON 被接受并停用协议', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, full('t1', EVENTS)); await tick(); const r = h.render();
  assert.deepEqual(r.data.events, EVENTS); assert.equal(e.count(AAPL), 0);
  e.fire(10000); await tick(); assert.equal(e.pending(AAPL).length, 1); assert.equal(e.pending(POLL).length, 0);
  await e.cleanup(h);
 }],
 ['摘要/其它 GET/POST/job 不改传输', async () => {
  const e = environment();
  const summary = e.mountNews('/intelligence/AAPL?view=summary'); await tick();
  assert.equal(e.pending('/intelligence/AAPL?view=summary').length, 1); assert.equal(e.pending(POLL).length, 0);
  const quote = e.mountNews('/quote/AAPL'); await tick();
  assert.equal(e.pending('/quote/AAPL').length, 1); assert.equal(e.pending(POLL).length, 0);
  const cache = e.mountNews('/intelligence/AAPL/quick-cache?event_id=e1'); await tick();
  assert.equal(e.pending('/intelligence/AAPL/quick-cache?event_id=e1').length, 1);
  const job = e.mountNews('/intelligence-job/job-1/updates'); await tick();
  assert.equal(e.pending('/intelligence-job/job-1/updates').length, 1);
  const posted = e.api.api('/intelligence/AAPL/quick', { event_ids: ['e1'] }); await tick();
  const post = e.fetches.find(x => x.path === '/intelligence/AAPL/quick'); assert.ok(post);
  assert.equal(post.options.method, 'POST'); assert.equal(post.options.headers['Content-Type'], 'application/json');
  assert.equal(post.options.headers[H], undefined);
  e.resolve('/intelligence/AAPL/quick', { id: 'job-9' }); await tick(); assert.deepEqual(await posted, { id: 'job-9' });
  assert.equal(e.count(POLL), 0, 'no poll transport outside full news view');
  await e.cleanup(summary, quote, cache, job);
 }],
 ['两个订阅共享一次请求，最后卸载清空 entry', async () => {
  const e = environment(), a = e.mountNews(AAPL), b = e.mountNews(AAPL); await tick();
  assert.equal(e.pending(POLL).length, 1, 'one shared poll');
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); a.render(); b.render();
  assert.deepEqual(a.render().data.events, EVENTS); assert.deepEqual(b.render().data.events, EVENTS);
  a.unmount(); await tick(); assert.equal(e.pending(POLL).length, 0);
  e.fire(10000); await tick(); assert.equal(e.pending(POLL).length, 1);
  e.resolve(POLL, pollMeta('t2', REV_A, 2)); await tick(); b.render();
  assert.equal(b.render().data.served_at, 't2');
  await e.cleanup(b);
  const c = e.mountNews(AAPL); await tick(); assert.equal(header(e.pending(POLL)[0]), undefined, 'remount has no base');
  await e.cleanup(c);
 }],
 ['隐藏页中断请求，恢复后只续一次且保留修订', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render();
  e.fire(10000); await tick(); const inflight = e.pending(POLL); assert.equal(inflight.length, 1); assert.equal(header(inflight[0]), REV_A);
  e.visibility(true); await tick(); assert.ok(inflight[0].options.signal.aborted, 'hidden aborts in-flight poll');
  const before = e.count(POLL); e.fire(10000); await tick(); assert.equal(e.count(POLL), before, 'hidden schedules nothing');
  e.visibility(false); await tick(); const resumed = e.pending(POLL); assert.equal(resumed.length, 1); assert.equal(header(resumed[0]), REV_A);
  e.resolve(POLL, pollMeta('t2', REV_A, 2)); await tick(); h.render();
  assert.equal(h.render().data.served_at, 't2');
  await e.cleanup(h);
 }],
 ['切股不继承上一只股票的修订或事件', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render();
  h.props.path = MSFT; h.render(); await tick();
  const rows = e.pending(POLL_MSFT); assert.equal(rows.length, 1); assert.equal(header(rows[0]), undefined);
  assert.equal(h.render().data, null, 'old projection cleared on path switch');
  e.resolve(POLL_MSFT, pollFull('t1', [EV('m1', 'Microsoft update', 'MSFT')], REV_B, 'MSFT')); await tick();
  assert.equal(h.render().data.ticker, 'MSFT'); assert.equal(h.render().data.events[0].event_id, 'm1');
  h.props.path = AAPL; h.render(); await tick();
  assert.equal(header(e.pending(POLL)[0]), undefined, 'no AAPL inheritance');
  await e.cleanup(h);
 }],
 ['强制刷新复用已有修订', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render();
  e.api.refreshApiPrefix(AAPL); await tick(); const rows = e.pending(POLL); assert.equal(rows.length, 1);
  assert.equal(header(rows[0]), REV_A);
  e.resolve(POLL, pollMeta('t2', REV_A, 2)); await tick(); const r = h.render();
  assert.deepEqual(r.data.events, EVENTS); assert.equal(r.data.served_at, 't2');
  await e.cleanup(h);
 }],
 ['读取失败保留正确 data，重试仍带修订', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render(); const prior = h.render().data;
  e.fire(10000); await tick(); e.reject(POLL, new Error('network down')); await tick(); const r = h.render();
  assert.equal(r.data, prior); assert.equal(r.error, 'network down');
  e.fire(10000); await tick(); assert.equal(header(e.pending(POLL)[0]), REV_A);
  await e.cleanup(h);
 }],
 ['payload 自有 __proto__ 键不污染原型且保留值（full）', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  const raw = pollFull('t1', EVENTS, REV_A);
  Object.defineProperty(raw, '__proto__', { value: { polluted: 'unexpected' }, enumerable: true });
  e.resolve(POLL, raw); await tick(); const r = h.render();
  assert.equal(Object.getPrototypeOf(r.data).polluted, undefined, 'no prototype pollution');
  const desc = Object.getOwnPropertyDescriptor(r.data, '__proto__');
  assert.ok(desc && desc.value && desc.value.polluted === 'unexpected', 'own JSON key value kept');
  assert.deepEqual(r.data.events, EVENTS); assert.equal(r.error, '');
  await e.cleanup(h);
 }],
 ['payload 自有 __proto__ 键不污染原型且保留值（metadata-only）', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render();
  e.fire(10000); await tick();
  const raw = pollMeta('t2', REV_A, 2);
  Object.defineProperty(raw, '__proto__', { value: { polluted: 'unexpected' }, enumerable: true });
  e.resolve(POLL, raw); await tick(); const r = h.render();
  assert.equal(Object.getPrototypeOf(r.data).polluted, undefined, 'no prototype pollution');
  const desc = Object.getOwnPropertyDescriptor(r.data, '__proto__');
  assert.ok(desc && desc.value && desc.value.polluted === 'unexpected', 'own JSON key value kept');
  assert.equal(r.data.served_at, 't2'); assert.equal(r.error, '');
  await e.cleanup(h);
 }],
 ['编码 ticker 解码后匹配回执', async () => {
  const e = environment(), path = '/intelligence/%5EVIX', network = path + '?view=poll';
  const h = e.mountNews(path); await tick();
  assert.equal(e.pending(network).length, 1);
  e.resolve(network, pollFull('t1', [], REV_A, '^VIX')); await tick();
  const r = h.render(); assert.equal(r.data.ticker, '^VIX'); assert.equal(r.error, '');
  assert.equal(e.count(network), 1, 'valid encoded symbol needs no recovery');
  await e.cleanup(h);
 }],
 ['非法编码不误用回执数据', async () => {
  const e = environment(), path = '/intelligence/%E0%A4%A', network = path + '?view=poll';
  const h = e.mountNews(path); await tick();
  e.resolve(network, pollFull('t1', EVENTS, REV_A, '%E0%A4%A')); await tick();
  const recover = e.pending(network); assert.equal(recover.length, 1, 'one no-revision recovery');
  assert.equal(header(recover[0]), undefined);
  e.resolve(network, pollFull('t2', EVENTS, REV_A, '%E0%A4%A')); await tick();
  const r = h.render();
  assert.equal(r.data, null, 'malformed encoding produces no data');
  assert.ok(r.error, 'error surfaced');
  await e.cleanup(h);
 }],
 ['新闻修订头只出现在精确 poll GET', async () => {
  const e = environment();
  const send = async (path, body, method, options) => {
   const p = e.api.api(path, body, method, options); await tick();
   const row = e.pending(path)[0]; assert.ok(row, 'fetch ' + path);
   const sent = header(row); e.resolve(path, {}); await p; return sent;
  };
  assert.equal(await send(POLL, undefined, 'GET', { newsRevision: REV_A }), REV_A, 'exact poll GET keeps header');
  for (const [name, path, body, method, options] of [
   ['POST', '/intelligence/AAPL/quick', { event_ids: ['e1'] }, 'POST', { newsRevision: REV_A }],
   ['summary GET', '/intelligence/AAPL?view=summary', undefined, 'GET', { newsRevision: REV_A }],
   ['plain GET', AAPL, undefined, 'GET', { newsRevision: REV_A }],
   ['preview GET', '/intelligence/AAPL/preview', undefined, 'GET', { newsRevision: REV_A }],
   ['extra query', '/intelligence/AAPL?view=poll&x=1', undefined, 'GET', { newsRevision: REV_A }],
   ['uppercase revision', POLL, undefined, 'GET', { newsRevision: REV_A.toUpperCase() }],
   ['short revision', POLL, undefined, 'GET', { newsRevision: 'a'.repeat(63) }],
   ['newline revision', POLL, undefined, 'GET', { newsRevision: REV_A + '\n' }],
  ]) assert.equal(await send(path, body, method, options), undefined, name + ': no revision header');
  await e.cleanup();
 }],
 ['422 后的非本股 legacy 回执不覆盖旧数据', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('t1', EVENTS, REV_A)); await tick(); h.render(); const prior = h.render().data;
  e.fire(10000); await tick(); e.resolve(POLL, { detail: 'old backend' }, 422); await tick();
  const fallback = e.pending(AAPL); assert.equal(fallback.length, 1); assert.equal(header(fallback[0]), undefined);
  e.resolve(AAPL, full('t2', [], 'MSFT')); await tick();
  const r = h.render(); assert.equal(r.data, prior, 'prior snapshot kept'); assert.ok(r.error);
  assert.equal(e.pending(POLL).length, 0, 'no poll recursion');
  e.fire(10000); await tick(); assert.equal(e.pending(AAPL).length, 1, 'plain legacy polling stays');
  e.resolve(AAPL, meta('t3')); await tick();
  const missing = h.render(); assert.equal(missing.data, prior, 'missing events keeps prior data'); assert.ok(missing.error);
  e.fire(10000); await tick(); e.resolve(AAPL, full('t4', EVENTS)); await tick();
  const good = h.render();
  assert.deepEqual(good.data.events, EVENTS); assert.equal(good.data.served_at, 't4'); assert.equal(good.error, '');
  await e.cleanup(h);
 }],
 ['结尾换行修订拒收并进行一次完整恢复', async () => {
  const e = environment(), h = e.mountNews(AAPL); await tick();
  e.resolve(POLL, pollFull('bad', EVENTS, REV_A + '\n')); await tick();
  assert.equal(e.pending(POLL).length, 1, 'malformed revision requires recovery');
  assert.equal(header(e.pending(POLL)[0]), undefined);
  e.resolve(POLL, pollFull('recovered', EVENTS, REV_A)); await tick();
  const r = h.render(); assert.equal(r.data.served_at, 'recovered'); assert.equal(r.error, '');
  e.fire(10000); await tick(); assert.equal(header(e.pending(POLL)[0]), REV_A);
  await e.cleanup(h);
 }],
];

(async () => {
 let failed = 0;
 for (const [name, run] of cases) {
  try { await run(); console.log('PASS: ' + name); } catch (error) { failed++; console.error('FAIL: ' + name + '\n' + error.stack); }
 }
 if (failed) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
