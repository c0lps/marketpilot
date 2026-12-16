// Deterministic tests for frontend/src/lib/personalHome.ts: sorting with
// 0/missing/NaN at the end, no input mutation, quote provenance (source time
// vs retrieval time), status labels, date-precision today / overdue exact /
// timezone, risk daily_close, and task statistics.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('../frontend/node_modules/typescript');

const code = ts.transpileModule(fs.readFileSync('frontend/src/lib/personalHome.ts', 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const exportsObject = {};
vm.runInNewContext(code, { exports: exportsObject, require: () => { throw new Error('no require in module'); } });
const m = exportsObject;
const plain = (v) => JSON.parse(JSON.stringify(v)); // normalize cross-realm arrays/objects

// --- sorting / filtering -----------------------------------------------------
const quotes = {
  AAPL: { data: { name: 'Apple', regular: { change_pct: 1.25 } } },
  ZM: { data: { name: 'Zoom', regular: { change_pct: 0 } } },
  MSFT: { data: { name: 'Microsoft', regular: { change_pct: -2.1 } } },
  BAD: { data: { name: 'Bad NaN', regular: { change_pct: NaN } } },
  EMPTY: {},
};
const symbols = ['ZM', 'BAD', 'AAPL', 'EMPTY', 'MSFT'];
const original = symbols.slice();
assert.deepEqual(plain(m.sortWatchlist(symbols, quotes, 'original')), original);
assert.deepEqual(symbols, original, 'sortWatchlist must not mutate input');
assert.deepEqual(plain(m.sortWatchlist(symbols, quotes, 'code')), ['AAPL', 'BAD', 'EMPTY', 'MSFT', 'ZM']);
// up: highest gain first, 0 is a real value, missing/NaN last (stable).
assert.deepEqual(plain(m.sortWatchlist(symbols, quotes, 'up')), ['AAPL', 'ZM', 'MSFT', 'BAD', 'EMPTY']);
// down: most negative first, missing/NaN last.
assert.deepEqual(plain(m.sortWatchlist(symbols, quotes, 'down')), ['MSFT', 'ZM', 'AAPL', 'BAD', 'EMPTY']);
assert.deepEqual(symbols, original, 'input still intact after all sorts');

const groups = { AAPL: '持仓研究', ZM: '重点观察', MSFT: '持仓研究', BAD: '', EXPL: '未分组' };
// groupOptions: real group names only; missing/empty/explicit 未分组 are never
// listed (they belong to the fixed 未分组 option).
assert.deepEqual(plain(m.groupOptions(groups)), ['持仓研究', '重点观察']);
assert.deepEqual(plain(m.groupOptions(groups, ['AAPL', 'ZM'])), ['持仓研究', '重点观察']);
assert.deepEqual(plain(m.groupOptions({ A: '组X', B: '组Y' }, ['A'])), ['组X'], 'symbols-limited options');
assert.deepEqual(plain(m.filterWatchlist(symbols, quotes, groups, { query: 'app' })), ['AAPL']);
assert.deepEqual(plain(m.filterWatchlist(symbols, quotes, groups, { query: 'microsoft' })), ['MSFT']);
assert.deepEqual(plain(m.filterWatchlist(symbols, quotes, groups, { group: '持仓研究' })), ['AAPL', 'MSFT']);
// UNGROUPED_VALUE sentinel matches missing + empty + explicit '未分组' together.
const ungroupedSymbols = ['ZM', 'BAD', 'AAPL', 'EMPTY', 'MSFT', 'EXPL'];
assert.deepEqual(plain(m.filterWatchlist(ungroupedSymbols, quotes, groups, { group: m.UNGROUPED_VALUE })), ['BAD', 'EMPTY', 'EXPL']);
assert.deepEqual(plain(m.filterWatchlist(symbols, quotes, groups, {})), original);
assert.deepEqual(symbols, original, 'filterWatchlist must not mutate input');

// --- quote provenance ---------------------------------------------------------
const tv = { status: 'ok', source: 'TradingView scanner', timestamp: null, retrieved_at: '2026-10-06T18:05:00Z', _received_at: 1750000000000, data: { regular: { price: 10, change_pct: 0.5, timestamp: null } } };
assert.equal(m.sourceTime(tv), undefined, 'no source time must stay unprovided');
assert.equal(m.retrievalTime(tv), '2026-10-06T18:05:00Z');
assert.equal(m.quoteStatus(tv), 'ok');
assert.equal(m.quoteChangePct(tv), 0.5);
assert.equal(m.statusLabel('ok'), '已获取');
assert.notEqual(m.statusLabel('ok'), '实时', 'ok must not be labelled real-time');
assert.equal(m.statusLabel('stale'), '旧数据');
assert.equal(m.statusLabel('unavailable'), '暂不可用');
assert.equal(m.statusLabel('missing'), '—');
assert.equal(m.statusLabel('unknown'), '未核验');

const yahoo = { status: 'ok', source: 'Yahoo Finance', timestamp: '2026-10-06T20:00:00Z', retrieved_at: '2026-10-06T20:00:02Z', _received_at: 1750000000001, data: { regular: { change_pct: 1.1, timestamp: '2026-10-06T20:00:00Z' } } };
assert.equal(m.sourceTime(yahoo), '2026-10-06T20:00:00Z');
const daily = { status: 'ok', source: 'Cboe', timestamp: null, retrieved_at: '2026-10-07T00:00:01Z', _received_at: 1750000000002, data: { as_of: '2026-10-02' } };
assert.equal(m.sourceTime(daily), '2026-10-02', 'daily close uses as_of, not retrieval');
assert.equal(m.sourceTime({ timestamp: null, as_of: '2026-10-03', data: {} }), '2026-10-03', 'top-level q.as_of fallback');
assert.equal(m.sourceTime({ ...daily, _received_at: 1750000000003, retrieved_at: '2026-10-07T00:00:02Z' }), '2026-10-02');

// quoteSourceTimeDisplay: daily close / date-only as_of never become a clock time.
const dailyClose = { status: 'ok', source: 'Cboe', timestamp: null, data: { as_of: '2026-10-02', observation_basis: 'daily_close' } };
assert.equal(m.quoteSourceTimeDisplay(dailyClose), '2026-10-02 日收盘（非盘中）');
assert.equal(m.quoteSourceTimeDisplay({ timestamp: null, data: { as_of: '2026-10-02' } }), '2026-10-02 日收盘（非盘中）', 'date-only as_of must not invent a time');
assert.match(m.quoteSourceTimeDisplay(yahoo), /2026\/10\/07/);
assert.equal(m.quoteSourceTimeDisplay(tv), '—', 'no source time shows an em dash, not repeated 源时间未提供');

// --- time formatting / calendar ----------------------------------------------
assert.equal(m.beijingDate('2026-10-06T18:05:00Z'), '2026-10-07');
assert.match(m.formatBeijing('2026-10-06T18:05:00Z'), /2026\/10\/07 02:05/);
assert.equal(m.formatEventTime({ scheduled_at: '2026-10-07T04:00:00Z', time_precision: 'date' }), '2026-10-07', 'date precision shows date only');
assert.match(m.formatEventTime({ scheduled_at: '2026-10-07T04:30:00Z', time_precision: 'timestamp' }), /2026\/10\/07/);

const clock = Date.parse('2026-10-06T18:05:00Z'); // Beijing 2026-10-07 02:05
const events = [
  { id: 'overdue-exact', scheduled_at: '2026-10-06T12:00:00Z', time_precision: 'timestamp' },
  { id: 'yesterday-date', scheduled_at: '2026-10-05T04:00:00Z', time_precision: 'date' },
  { id: 'today-date', scheduled_at: '2026-10-07T04:00:00Z', time_precision: 'date' },
  { id: 'future-exact', scheduled_at: '2026-10-07T04:30:00Z', time_precision: 'timestamp' },
  { id: 'future-date', scheduled_at: '2026-10-09T04:00:00Z', time_precision: 'date' },
];
const up = m.upcomingEvents(events, clock, 5);
assert.deepEqual(plain(up.map(e => e.id)), ['today-date', 'future-exact', 'future-date'], 'date-precision today kept, overdue exact dropped, sorted by valid time');
assert.equal(m.upcomingEvents(events, clock, 2).length, 2, 'limit respected');

// --- risk provenance ----------------------------------------------------------
const riskDaily = { observation_basis: 'daily_close', as_of: '2026-10-02', timestamp: null, delay: 'historical daily close; not intraday' };
assert.equal(m.riskSourceTime(riskDaily), '2026-10-02');
assert.equal(m.basisLabel('daily_close'), '日收盘（非盘中）');
assert.equal(m.basisLabel('scanner_snapshot'), '行情快照', 'snapshot must not claim intraday');
const riskScan = { observation_basis: 'scanner_snapshot', as_of: null, timestamp: null, delay: undefined };
assert.equal(m.riskSourceTime(riskScan), '源时间未提供');
assert.equal(m.riskDelay(riskScan), '未核验');
assert.equal(m.basisLabel(undefined), '口径未提供');
const riskYahoo = { timestamp: '2026-10-06T20:00:00Z', as_of: '2026-10-06', delay: 'provider delay unverified' };
assert.equal(m.riskSourceTime(riskYahoo), '2026-10-06T20:00:00Z');
assert.equal(m.riskSourceTimeDisplay(riskDaily), '2026-10-02', 'daily close shows date only, no fabricated time');
assert.match(m.riskSourceTimeDisplay(riskYahoo), /2026\/10\/07/);

// riskDelayLabel: known delay strings get short Chinese labels; unknown long
// delays collapse (raw stays on title), 未核验 is the default.
assert.equal(m.riskDelayLabel({ delay: 'provider delay unverified' }), '延迟未核验');
assert.equal(m.riskDelayLabel({ delay: 'per input quote; provider delay unverified' }), '延迟未核验');
assert.equal(m.riskDelayLabel({ delay: 'historical daily close; not intraday' }), '历史日收盘');
assert.equal(m.riskDelayLabel({ delay: undefined }), '未核验');
assert.equal(m.riskDelayLabel({ delay: 'some very long unknown english delay string here' }), '延迟未核验');
assert.equal(m.riskDelayLabel({ delay: '15 minutes' }), '15 分钟');
assert.equal(m.sourceShort('Yahoo Finance'), 'Yahoo Finance');
assert.equal(m.sourceShort(undefined), '未提供');
assert.equal(m.sourceShort('a'.repeat(40)), 'a'.repeat(28) + '…');

// --- task statistics ----------------------------------------------------------
const tasks = [
  { status: 'running' },
  { status: 'queued' },
  { status: 'failed', result_status: 'unavailable' },
  { status: 'completed', evidence_status: 'limited' },
  { status: 'completed', evidence_status: 'not_assessed' },
  { status: 'completed', result_status: 'ok' },
  { status: 'completed', fallback: true, evidence_status: 'limited' },
  { status: 'cancelled', evidence_status: 'limited' },
  { status: 'interrupted', evidence_status: 'not_assessed' },
];
// active=2, failed=1, pending=all completed (4); cancelled/interrupted excluded.
assert.deepEqual(plain(m.taskStats(tasks)), { active: 2, failed: 1, pending: 4, total: 9 });

// taskStatusLabel / taskEngineLabel: Chinese execution status, not raw dexter
// completed/failed; completed keeps evidence-gap / not-reviewed tags.
assert.equal(m.taskStatusLabel({ status: 'completed', evidence_status: 'limited' }), '结果已返回 · 资料缺口');
assert.equal(m.taskStatusLabel({ status: 'completed', evidence_status: 'not_assessed' }), '结果已返回 · 证据未审核');
assert.equal(m.taskStatusLabel({ status: 'completed' }), '结果已返回');
assert.equal(m.taskStatusLabel({ status: 'failed' }), '失败');
assert.equal(m.taskStatusLabel({ status: 'cancelled' }), '已停止');
assert.equal(m.taskStatusLabel({ status: 'interrupted' }), '中断');
assert.equal(m.taskStatusLabel({ status: 'running' }), '运行中');
assert.equal(m.taskEngineLabel({ actual_engine: 'Dexter' }), 'Dexter');
assert.equal(m.taskEngineLabel({ actual_engine: 'Vibe-Trading' }), 'Vibe');
assert.equal(m.taskEngineLabel({ actual_engine: 'MarketPilot evidence reasoning' }), 'MarketPilot 证据深研');
assert.equal(m.taskEngineLabel({ actual_engine: 'not_recorded' }), '未记录引擎');
assert.equal(m.taskKindLabel('dexter'), '深研');
assert.equal(m.taskKindLabel('backtest'), '回测');
assert.equal(m.taskKindLabel('vibe'), '策略研究');
assert.equal(m.taskKindLabel(undefined), '—');

// quoteHealth: ok is fetch success (not real-time), missing covers unavailable/partial/absent.
assert.deepEqual(plain(m.quoteHealth(['AAPL', 'MSFT', 'ZM', 'BAD'], {
  AAPL: { status: 'ok' }, MSFT: { status: 'stale' }, ZM: { status: 'unavailable' },
})), { total: 4, ok: 1, stale: 1, missing: 2 });
assert.deepEqual(plain(m.quoteHealth([], {})), { total: 0, ok: 0, stale: 0, missing: 0 });

// --- news association ----------------------------------------------------------
assert.equal(m.isRelatedToSymbols({ related_symbols: ['AAPL'] }, ['AAPL', 'MSFT']), true);
assert.equal(m.isRelatedToSymbols({ stock_impacts: [{ ticker: 'MSFT' }] }, ['AAPL', 'MSFT']), true);
assert.equal(m.isRelatedToSymbols({ related_symbols: ['NVDA'], stock_impacts: [] }, ['AAPL', 'MSFT']), false);
assert.equal(m.isRelatedToSymbols({}, ['AAPL']), false);

console.log('PASS: sorting (0/missing/NaN last, no mutation), filtering, provenance (source vs retrieval), status labels (ok != realtime, missing —), Beijing time, date-precision today, overdue exact, daily_close as_of, task stats, news association');
const pw = fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8");
assert.match(pw, /homeMoversOnly/);
assert.match(pw, /home-sort-toggle/);
assert.match(pw, /btMoversOnly/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-copy-scan/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-copy-scan/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /显示全部/);
// check_home_dashboard.cjs renders this CTA and verifies its actual search label.
assert.match(pw, /home-stocks-empty[^\n]*<PathCtas extras=\{\['search'\]\}/);

assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /home-gaps/);
assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /watchGapMovers/);

assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /home-session-hit/);
assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /home-focus-copy/);

assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /bt-session-hit/);
assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /mp\.desk\.tab/);
assert.match(fs.readFileSync("frontend/src/main.tsx","utf8"), /mp\.desk\.tab/);
assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /movers\.note[\s\S]*显示全部/);

assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /Alt开图 · Alt\+Shift价量 · Shift复制扫读|Shift\+点击复制扫读/);

assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /盯盘时可打开/);

assert.match(fs.readFileSync("frontend/src/components/PersonalWorkspace.tsx","utf8"), /期权布局偏表格/);
assert.match(pw, /开盘相对昨收' \+ SOFT_SHIFT_ALT_PRICE_SCROLL_MID/);
