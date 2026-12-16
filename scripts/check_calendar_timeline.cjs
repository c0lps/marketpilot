// Deterministic regression for frontend/src/lib/calendarTimeline.ts and
// frontend/src/components/CalendarTimeline.tsx: date grouping, auto-vs-history,
// date-only today, time precision, ET DST and zone day split, stable ordering,
// invalid dates, 0/negative/missing/non-finite values, stale/date_confirmed
// labels that must not be promoted, no direction wording, row onOpen identity,
// and no generic NewsImpactBadges / no auto request in the new list.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('../frontend/node_modules/typescript');

const read = (p) => fs.readFileSync(p, 'utf8');
const transpile = (source, jsx) => ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    ...(jsx ? {jsx: ts.JsxEmit.React} : {}),
  },
}).outputText;

const react = {
  Fragment: Symbol('Fragment'),
  createElement: (type, props, ...children) => ({
    type,
    props: {...(props || {}), children: children.length <= 1 ? children[0] : children},
  }),
};
const helper = {};
const registry = {
  react,
  '../lib/calendarTimeline': helper,
  './calendarTimeline.css': {},
  'react/jsx-runtime': react,
};
function requireStub(id) {
  if (id in registry) return registry[id];
  throw new Error('unexpected module import: ' + id);
}

// 每个模块用自己的 exports 绑定，避免跨模块互相覆盖。
function loadModule(file, jsx) {
  const module = {exports: {}};
  const fn = vm.compileFunction(transpile(read(file), jsx), ['exports', 'require', 'module', 'React', '__filename', '__dirname']);
  fn(module.exports, requireStub, module, react, file, require('node:path').dirname(file));
  return module.exports;
}

const helperModule = loadModule('frontend/src/lib/calendarTimeline.ts', false);
Object.assign(helper, helperModule);
const timelineComponent = loadModule('frontend/src/components/CalendarTimeline.tsx', true).default;
assert.equal(typeof timelineComponent, 'function', 'CalendarTimeline default export');

// --- fixtures ---------------------------------------------------------------
const clock = Date.parse('2026-10-28T15:00:00Z');
const events = [
  {id: 'past-earnings', title: 'INTC 财报（过去）', scope: 'INTC', scheduled_at: '2026-10-22T20:00:00Z', time_precision: 'timestamp', date_confirmed: true, source_status: 'ok', actual: 0.12, consensus: 0.1, previous: 0.08, unit: 'USD/股', sources: [{name: 'IR', url: 'https://example.com/ir'}]},
  {id: 'past-missing', title: '耐用品订单', scope: 'macro', scheduled_at: '2026-10-27T12:30:00Z', time_precision: 'timestamp', date_confirmed: true, source_status: 'stale', actual: null, consensus: null, previous: -5.3, unit: null},
  {id: 'date-only-today', title: 'INTC 投资者日', scope: 'INTC', scheduled_at: '2026-10-28T13:00:00Z', time_precision: 'date', date_confirmed: false, source_status: 'ok', previous: 7.41, unit: null},
  {id: 'future-confirmed', title: 'INTC Q4 财报', scope: 'INTC', scheduled_at: '2026-10-29T20:00:00Z', time_precision: 'timestamp', date_confirmed: true, source_status: 'ok', actual: null, consensus: 0.35, previous: 0.31, unit: 'USD/股', importance: 'high'},
  {id: 'future-macro', title: 'FOMC 决议', scope: 'macro', scheduled_at: '2026-11-04T19:00:00Z', time_precision: 'timestamp', date_confirmed: true, source_status: 'ok', consensus: 4.25, previous: 4.5, unit: '%'},
  {id: 'date-only-future', title: 'CPI 发布（仅日期）', scope: 'macro', scheduled_at: '2026-11-12T13:00:00Z', time_precision: 'date', date_confirmed: false, source_status: 'ok', previous: 3.1, unit: null},
  {id: 'other-ticker', title: 'AAPL 活动', scope: 'AAPL', scheduled_at: '2026-10-30T16:00:00Z', time_precision: 'timestamp', date_confirmed: true, source_status: 'ok'},
  {id: 'invalid-date', title: '待核实日程', scope: 'macro', scheduled_at: 'not-a-date', time_precision: 'timestamp', date_confirmed: false, source_status: 'stale'},
  {id: 'zero-values', title: '零值与负值', scope: 'macro', scheduled_at: '2026-10-30T12:30:00Z', time_precision: 'timestamp', date_confirmed: true, source_status: 'ok', actual: 0, consensus: -0.5, previous: null, previous_revised: Infinity, unit: ''},
];
const orderBefore = events.map((e) => e.id).join('|');
const h = helperModule;

// --- grouping / windows -----------------------------------------------------
const timeline = h.buildTimeline(events, {zone: 'America/New_York', clock, symbol: 'INTC'});
assert.equal(events.map((e) => e.id).join('|'), orderBefore, 'input array order untouched');
assert.equal(events.length, 9, 'input array not shrunk');
assert.equal(events[8].actual, 0, '0 preserved');
assert.equal(events[1].previous, -5.3, 'negative preserved');
assert.equal(events[8].previous_revised, Infinity, 'Infinity preserved (not coerced)');
assert.deepEqual(Array.from(timeline.upcoming, (g) => g.key), ['2026-10-28', '2026-10-29', '2026-10-30', '2026-11-04', '2026-11-12', h.UNKNOWN_DAY]);
assert.deepEqual(Array.from(timeline.history, (g) => g.key), ['2026-10-22', '2026-10-27']);
assert.equal(timeline.historyCount, 2);
assert.equal(timeline.upcomingCount, 6);
assert.ok(!timeline.upcoming.concat(timeline.history).some((g) => g.rows.some((r) => r.event.id === 'other-ticker')), 'other ticker scope dropped');

// --- date-only today stays upcoming even though its instant already passed ---
const dateOnlyRow = timeline.upcoming[0].rows[0];
assert.equal(dateOnlyRow.event.id, 'date-only-today');
assert.equal(dateOnlyRow.dayKey, '2026-10-28');
assert.equal(dateOnlyRow.timeText, '仅日期');
assert.equal(dateOnlyRow.precisionNote, '具体时刻待确认');
assert.equal(dateOnlyRow.stateLabel, '时间待核实', 'future date-only uses 时间待核实');
assert.equal(dateOnlyRow.confirmLabel, '日期待核实', 'date_confirmed false never promoted');

// --- past rows: values, state wording, stale label ---------------------------
const historyRows = timeline.history.flatMap((g) => g.rows);
const pastMissing = historyRows.find((r) => r.event.id === 'past-missing');
assert.equal(pastMissing.stateLabel, '结果待获取', 'past without actual says 结果待获取');
assert.ok(!pastMissing.stateLabel.includes('尚未公布'), 'never says 尚未公布');
assert.equal(pastMissing.sourceLabel, '来源待更新', 'stale labelled 来源待更新');
assert.equal(pastMissing.previousText, '-5.3');
assert.equal(pastMissing.actualText, '—');
assert.equal(pastMissing.hasUnit, false);
const pastEarnings = historyRows.find((r) => r.event.id === 'past-earnings');
assert.equal(pastEarnings.stateLabel, '已取得数值');
assert.equal(pastEarnings.sourceLabel, '');
assert.equal(pastEarnings.hasUnit, true);

// --- invalid date: no throw, 待确认, not treated as today --------------------
const invalidRow = timeline.upcoming[timeline.upcoming.length - 1].rows[0];
assert.equal(invalidRow.event.id, 'invalid-date');
assert.equal(invalidRow.dayKey, h.UNKNOWN_DAY);
assert.equal(invalidRow.timeText, '待确认');
assert.equal(invalidRow.stateLabel, '日期待确认');
assert.equal(invalidRow.precisionNote, '日期待确认');
assert.equal(timeline.upcoming[timeline.upcoming.length - 1].label, '日期待确认');
assert.doesNotThrow(() => h.buildTimeline([{id: 'x', scheduled_at: null}], {zone: 'America/New_York', clock}));

// --- 0 / negative / missing / non-finite ------------------------------------
const zeroRow = timeline.upcoming.find((g) => g.key === '2026-10-30').rows.find((r) => r.event.id === 'zero-values');
assert.equal(zeroRow.actualText, '0');
assert.equal(zeroRow.consensusText, '-0.5');
assert.equal(zeroRow.previousText, '—');
assert.equal(zeroRow.hasUnit, false);
assert.equal(h.formatNumber(NaN), '—');
assert.equal(h.formatNumber(Infinity), '—');
assert.equal(h.formatNumber(null), '—');
assert.equal(h.formatNumber('1.2'), '—');
assert.equal(h.hasUnit(' '), false);

// --- labels never imply direction / probability -----------------------------
const allLabels = timeline.upcoming.concat(timeline.history).flatMap((g) => g.rows.flatMap((r) => [r.title, r.scopeLabel, r.stateLabel, r.confirmLabel, r.sourceLabel, r.timeText, r.precisionNote])).join(' ');
['方向', '潜在影响', '规则初筛', '买入', '卖出', '利好', '利空', '概率', '预期差'].forEach((word) => {
  assert.ok(!allLabels.includes(word), 'row labels must not contain ' + word);
});
assert.equal(h.scopeLabel('macro', 'INTC'), '经济数据');
assert.equal(h.scopeLabel('INTC', 'INTC'), 'INTC 公司日程');

// --- timezone / DST ---------------------------------------------------------
assert.equal(h.timeText({scheduled_at: '2026-11-01T05:30:00Z', time_precision: 'timestamp'}, 'America/New_York'), '01:30');
assert.equal(h.timeText({scheduled_at: '2026-11-01T06:30:00Z', time_precision: 'timestamp'}, 'America/New_York'), '01:30');
assert.equal(h.dayKeyOf(Date.parse('2026-11-01T05:30:00Z'), 'America/New_York'), '2026-11-01');
assert.equal(h.dayKeyOf(Date.parse('2026-11-01T06:30:00Z'), 'America/New_York'), '2026-11-01');
assert.equal(h.dayKeyOf(Date.parse('2026-10-29T01:00:00Z'), 'America/New_York'), '2026-10-28');
assert.equal(h.dayKeyOf(Date.parse('2026-10-29T01:00:00Z'), 'Asia/Shanghai'), '2026-10-29');
assert.equal(h.zoneLabel('America/New_York'), '纽约 ET');
assert.equal(h.zoneLabel('Asia/Shanghai'), '北京');
assert.equal(h.safeZone('Not/AZone'), 'UTC');

// --- stable ordering for identical timestamps -------------------------------
const ties = [
  {id: 'b', title: 'B', scope: 'INTC', scheduled_at: '2026-10-30T12:00:00Z'},
  {id: 'a', title: 'A', scope: 'INTC', scheduled_at: '2026-10-30T12:00:00Z'},
];
const tied = h.buildTimeline(ties, {zone: 'America/New_York', clock, symbol: 'INTC'});
assert.deepEqual(Array.from(tied.upcoming[0].rows, (r) => r.event.id), ['b', 'a']);
assert.deepEqual(ties.map((e) => e.id), ['b', 'a']);
assert.deepEqual(Array.from(h.buildTimeline([], {zone: 'America/New_York', clock}).upcoming), []);
assert.equal(h.buildTimeline(null, {zone: 'America/New_York', clock}).upcomingCount, 0);

// --- component rendering ----------------------------------------------------
function json(value) {
  return JSON.stringify(value, (k, v) => (typeof v === 'number' && !Number.isFinite(v) ? String(v) : v));
}
const noop = () => {};
function walk(node, visit, parent) {
  if (node === null || node === undefined || typeof node === 'boolean') return;
  if (Array.isArray(node)) {
    node.forEach((child) => walk(child, visit, parent));
    return;
  }
  if (typeof node !== 'object') return;
  if (typeof node.type === 'function') {
    visit(node, parent);
    walk(node.type({...node.props}), visit, node);
    return;
  }
  visit(node, parent);
  walk(node.props && node.props.children, visit, node);
}
function collect(root, predicate) {
  const hits = [];
  walk(root, (el) => {
    if (predicate(el)) hits.push(el);
  });
  return hits;
}
// 只数 details 之外的可见行按钮，折叠内容不计入默认列表。
function collectPrimaryRows(root) {
  const hits = [];
  (function step(node, inDetails) {
    if (node === null || node === undefined || typeof node === 'boolean' || typeof node === 'string' || typeof node === 'number') return;
    if (Array.isArray(node)) {
      node.forEach((child) => step(child, inDetails));
      return;
    }
    if (typeof node !== 'object') return;
    if (typeof node.type === 'function') {
      step(node.type({...node.props}), inDetails);
      return;
    }
    const nextIn = inDetails || node.type === 'details';
    if (!nextIn && node.type === 'button' && String(node.props.className || '').includes('calendar-timeline-row')) hits.push(node);
    step(node.props && node.props.children, nextIn);
  })(root, false);
  return hits;
}

function expand(node) {
  if (node === null || node === undefined || typeof node === 'boolean') return node;
  if (Array.isArray(node)) return node.map(expand);
  if (typeof node !== 'object') return node;
  if (typeof node.type === 'function') return expand(node.type({...node.props}));
  return {...node, props: {...node.props, children: expand(node.props && node.props.children)}};
}
function textOf(node) {
  if (node === null || node === undefined || typeof node === 'boolean') return '';
  if (typeof node === 'string') return node;
  if (typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (typeof node.type === 'function') return textOf(node.type({...node.props}));
  return textOf(node.props && node.props.children);
}

let opened = null;
const tree = timelineComponent({events, symbol: 'INTC', zone: 'America/New_York', clock, compact: false, onOpen: (event) => { opened = event; }});
assert.ok(tree, 'renders a tree');
const rows = collect(tree, (el) => el.type === 'button' && String(el.props.className || '').includes('calendar-timeline-row'));
assert.equal(rows.length, 8, 'one row button per rendered event (6 upcoming + 2 history)');
assert.equal(collectPrimaryRows(tree).length, 6, 'default list shows the 6 upcoming rows');
assert.equal(collect(tree, (el) => el.type === 'NewsImpactBadges').length, 0);
assert.ok(!json(tree).includes('NewsImpactBadges'), 'no generic badge component in list tree');
assert.ok(!json(tree).includes('方向待判断'), 'no 方向待判断 text');

// each row button holds no nested button/link
rows.forEach((row) => {
  const nested = collect(row.props.children, (el) => el.type === 'button' || el.type === 'a');
  assert.equal(nested.length, 0, 'row button must not nest button/link');
});
// row text is horizontal (no writing-mode) and carries values + chips
const flatJson = json(expand(tree));
assert.ok(flatJson.includes('calendar-timeline-values'));
assert.ok(flatJson.includes('calendar-timeline-chip'));
assert.match(tree.props['aria-label'], /按日期分组/);
assert.match(tree.props['aria-label'], /纽约 ET/);
assert.ok(!flatJson.includes('writing-mode'));

// date groups render day headers in order
const dayHeaders = collect(tree, (el) => String(el.props.className || '') === 'calendar-timeline-day').map(textOf);
// 未来分组在前；历史分组只出现在折叠块内。
assert.deepEqual(dayHeaders, ['2026-10-28 周三', '2026-10-29 周四', '2026-10-30 周五', '2026-11-04 周三', '2026-11-12 周四', '日期待确认', '2026-10-22 周四', '2026-10-27 周二']);

// history is collapsed into a details element, not shown as upcoming
const details = collect(tree, (el) => el.type === 'details');
const historyBox = details.find((el) => textOf(el.props.children).includes('已发生的日程（2）'));
assert.ok(historyBox, 'history details with count');
const historyUiRows = collect(historyBox.props.children, (el) => el.type === 'button' && String(el.props.className || '').includes('calendar-timeline-row'));
assert.equal(historyUiRows.length, 2, 'history rows stay inside the collapsed details');
assert.ok(!historyBox.props.open, 'history collapsed by default');
assert.ok(textOf(historyBox).includes('不是即将发生的事件'));

// clicking a row opens the original event object (same identity, same id)
rows[0].props.onClick();
assert.equal(opened, events[2], 'onOpen receives the exact original event object');
assert.equal(opened.id, 'date-only-today');

// compact 5 / default 40 limits and read-only expansion
const many = Array.from({length: 8}, (_, i) => ({id: 'm' + i, title: '日程 ' + i, scope: 'INTC', scheduled_at: '2026-11-0' + ((i % 8) + 1) + 'T14:00:00Z', time_precision: 'timestamp'}));
const compactTree = timelineComponent({events: many, symbol: 'INTC', zone: 'America/New_York', clock, compact: true, onOpen: noop});
const compactRows = collectPrimaryRows(compactTree);
assert.equal(compactRows.length, 5, 'compact shows 5 rows');
const compactDetails = collect(compactTree, (el) => el.type === 'details' && textOf(el.props.children).includes('还有 3 条日程'));
assert.equal(compactDetails.length, 1, 'compact overflow lives in a details block');
assert.ok(!compactDetails[0].props.open, 'overflow collapsed by default');
const huge = Array.from({length: 45}, (_, i) => ({id: 'h' + i, title: '日程 ' + i, scope: 'INTC', scheduled_at: '2026-12-01T14:00:00Z', time_precision: 'timestamp'}));
const hugeTree = timelineComponent({events: huge, symbol: 'INTC', zone: 'America/New_York', clock, onOpen: noop});
const hugeRows = collectPrimaryRows(hugeTree);
assert.equal(hugeRows.length, 40, 'default shows 40 rows');
assert.equal(collect(hugeTree, (el) => el.type === 'details' && textOf(el.props.children).includes('还有 5 条日程')).length, 1);
assert.equal(timelineComponent({events: [], symbol: 'INTC', zone: 'America/New_York', clock, onOpen: noop}), null, 'empty list renders nothing');

// --- source-level wiring checks (read only) --------------------------------
const componentSource = read('frontend/src/components/CalendarTimeline.tsx');
['fetch(', 'XMLHttpRequest', 'useApi', 'from \'../lib/api\'', 'open(\'', 'onClick={() => onOpen(undefined)'].forEach((bad) => {
  assert.ok(!componentSource.includes(bad), 'CalendarTimeline must not ' + bad);
});
assert.ok(componentSource.includes('buildTimeline'), 'component uses the real helper');
const parent = read('frontend/src/components/CatalystCalendar.tsx');
['CalendarTimeline', 'className="calendar-tools"', 'FormSelect aria-label="日历范围"', 'download(', 'eventResearch(', 'chartEvent(', 'selected.sources', 'data?.sources', 'calendar-values/', 'calendar-entry'].forEach((token) => {
  assert.ok(parent.includes(token), 'parent keeps ' + token);
});
assert.ok(!parent.includes('NewsImpactBadges'), 'old generic badges removed from calendar');
assert.ok(parent.includes('<details className="calendar-tools">'), 'controls live in collapsed tools');
assert.ok(parent.includes('InfoHint'), 'calendar explanation hint kept outside the list');
const css = read('frontend/src/components/calendarTimeline.css');
assert.ok(/\.calendar-tools:not\(\[open\]\)\s*>\s*\*:not\(summary\)/.test(css), 'closed tools content hidden by CSS');
assert.ok(/@container \(max-width: 720px\)/.test(css), 'calendar width controls responsive layout, including embedded panes');
assert.ok(/\.calendar-timeline-row/.test(css) && /grid-template-columns/.test(css), 'row uses horizontal grid');
assert.ok(!/writing-mode\s*:\s*vertical/.test(css), 'never vertical text');

const typedUnit = {id:'unit-acceptance',title:'Unit check',scope:'macro',scheduled_at:new Date(clock+3600000).toISOString(),time_precision:'timestamp',actual:0,consensus:-1,previous:null,unit:'%',date_confirmed:true,source_status:'stale'};
const unitRow=h.buildTimeline([typedUnit],{zone:'America/New_York',clock,symbol:'INTC'}).upcoming[0].rows[0];
assert.equal(unitRow.unitText,'%');assert.equal(unitRow.confirmLabel,'原定安排');
const unitTree=timelineComponent({events:[typedUnit],symbol:'INTC',zone:'America/New_York',clock,onOpen:()=>{}});
assert.ok(textOf(unitTree).includes('%'),'source unit stays visible alongside the figures');
assert.ok(!textOf(unitTree).includes('官方日程'),'stored date flag does not upgrade source authority');
assert.equal(h.timeText({...typedUnit,time_precision:undefined},'America/New_York'),'仅日期','unknown precision cannot invent a clock time');
assert.equal(h.scopeLabel(undefined,'INTC'),'关联范围待核对','missing scope is not silently attributed to the company');
const underlyingEvent={...typedUnit,id:'tsla-related',scope:'TSLA'};
assert.equal(h.buildTimeline([underlyingEvent],{zone:'America/New_York',clock,symbol:'TSLL'}).upcomingCount,0);
const etfRelated=h.buildTimeline([underlyingEvent],{zone:'America/New_York',clock,symbol:'TSLL',relatedSymbols:['TSLL','TSLA']});
assert.equal(etfRelated.upcomingCount,1,'explicit server instrument linkage preserves underlying-company calendar entries');
assert.equal(etfRelated.upcoming[0].rows[0].scopeLabel,'TSLA 公司日程','underlying company event is not called an ETF earnings event');
console.log('calendar timeline checks passed:', timeline.upcomingCount, 'upcoming /', timeline.historyCount, 'history events');
