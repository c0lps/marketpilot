// 开发回归：直接编译真实的 stockUnderstanding helper、StockUnderstanding.tsx 与
// StockStrategyPanel.tsx，用假的 React/useApi 驱动，不连后端、不发网络、不调模型。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const {createRequire} = require('node:module');
const ui = createRequire(path.resolve('frontend/package.json'));
const ts = ui('typescript');
const jsxRuntime = ui('react/jsx-runtime');
const TS = {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022};
const TSX = {...TS, jsx: ts.JsxEmit.ReactJSX};
const read = (file) => fs.readFileSync(file, 'utf8');
// VM 里的数组与宿主数组原型不同，用 JSON 比较避免跨 realm 的引用差异。
const same = (actual, expected, message = 'values differ') => assert.equal(JSON.stringify(actual), JSON.stringify(expected), message);
const compile = (file, options) => ts.transpileModule(read(file), {compilerOptions: options}).outputText;

// ---- 真实 helper ------------------------------------------------------------
const H = {};
vm.runInNewContext(compile('frontend/src/lib/stockUnderstanding.ts', TS), {exports: H});

const readiness = {};
vm.runInNewContext(compile('frontend/src/lib/llmReadiness.ts', TS), {exports: readiness});

const NOW = Date.UTC(2026, 9, 28, 0, 0, 0);
const iso = (ms) => new Date(ms).toISOString();
const DAY = 86400000;

const EVENTS = [
 {
  event_id: 'ev-company',
  title: '特斯拉交付预期下修',
  matched_scope: 'company',
  published_at: iso(NOW - 2 * 3600e3),
  source: 'Reuters',
  sources: [{source: 'Reuters', url: 'https://example.com/tsll', status: 'ok'}],
  stock_impacts: [
   {
    ticker: 'TSLL',
    event_id: 'ev-company',
    direction: 'negative',
    reason: '杠杆产品对正股波动敏感，交付下修可能放大回撤，但这不是对特斯拉方向的确认。',
    horizon: '1-3个交易日',
    basis: 'rule_screen',
    model_evidence_status: 'not_analyzed',
    analysis_action: 'verify',
   },
  ],
 },
 {
  event_id: 'ev-underlying',
  title: '特斯拉工厂停产',
  matched_scope: 'underlying',
  published_at: iso(NOW - 3 * 3600e3),
  source: 'Bloomberg',
  analysis_note: '等公司回应停产时长。',
  sources: [{source: 'Bloomberg', url: 'https://example.com/tsla', status: 'ok'}],
  stock_impacts: [
   {
    ticker: 'TSLL',
    event_id: 'ev-underlying',
    direction: 'uncertain',
    candidate_direction: 'positive',
    reason: '影响方向取决于停产时长。',
    horizon: '1-5个交易日',
    basis: 'model_excerpt',
    model_evidence_status: 'matched',
    analysis_action: 'watch',
   },
   {ticker: 'TSLA', event_id: 'ev-underlying', direction: 'positive', reason: '不得借用', horizon: 'x', basis: 'rule_screen', model_evidence_status: 'matched', analysis_action: 'watch'},
  ],
 },
 {
  event_id: 'ev-macro',
  title: '美联储官员讲话',
  matched_scope: 'macro',
  published_at: iso(NOW - 5 * 3600e3),
  source: 'AP',
  sources: [],
  stock_impacts: [],
 },
 {
  event_id: 'ev-undated',
  title: '没有发布时间的老材料',
  matched_scope: 'company',
  published_at: null,
  source: '旧资料',
  sources: [],
  stock_impacts: [{ticker: 'TSLL', event_id: 'ev-undated', direction: 'positive', reason: 'x', horizon: 'y', basis: 'rule_screen'}],
 },
 {
  event_id: 'ev-old',
  title: '三十天前的旧事件',
  matched_scope: 'company',
  published_at: iso(NOW - 30 * DAY),
  sources: [],
  stock_impacts: [],
 },
];

const tsllPayload = (events = EVENTS, deepReports = [], quickReports = []) => ({
 ticker: 'TSLL',
 instrument: {ticker: 'TSLL', asset_type: 'etf', underlying: 'TSLA', note: ''},
 events,
 deep_reports: deepReports,
 quick_reports: quickReports,
});

// 模型完整证据（唯一允许出现方向文案的形态）
const CONFIRMED = {
 event_id: 'ev-confirmed',
 title: '分析师上调目标价（夹具）',
 matched_scope: 'company',
 published_at: iso(NOW - 3600e3),
 source: 'Fixture',
 sources: [],
 analysis_note: '核对公告原文与分析师报告是否同一口径。',
 stock_impacts: [{ticker: 'TSLL', event_id: 'ev-confirmed', direction: 'positive', reason: '模型摘要给出的条件式方向。', horizon: '1-3个交易日', basis: 'model_excerpt', model_evidence_status: 'matched', analysis_action: 'watch'}],
};
const THEME = {event_id: 'ev-theme', title: '新能源板块轮动', matched_scope: 'theme', published_at: iso(NOW - 4 * 3600e3), source: 'Fixture', sources: []};
// 相对真实时钟+2小时，对固定 NOW 与组件里的 Date.now() 都必须是未来。
const FUTURE = {event_id: 'ev-future', title: '尚未发生的会议', matched_scope: 'company', published_at: new Date(Date.now() + 2 * 3600e3).toISOString(), source: 'Fixture', sources: []};

// 页首对象与底层公司
{
 const subject = H.resolveSubject(tsllPayload(), 'TSLL');
 assert.equal(subject.heading, '特斯拉发生了什么');
 assert.equal(subject.small, '正在查看TSLL · 事件主体TSLA');
 assert.match(subject.leveragedNote, /杠杆/);
 assert.match(subject.leveragedNote, /TSLL/);
 assert.equal(subject.underlying, 'TSLA');

 const own = H.resolveSubject({ticker: 'TSLA'}, 'TSLA');
 assert.equal(own.heading, '特斯拉发生了什么');
 assert.equal(own.small, '正在查看TSLA · 事件主体TSLA');
 assert.equal(own.leveragedNote, '');

 const unknown = H.resolveSubject({ticker: 'XYZ'}, 'XYZ');
 assert.equal(unknown.heading, 'XYZ发生了什么');
 assert.equal(unknown.underlying, '', '没有 instrument 时不能猜另一只股票');

 const broad = H.resolveSubject({ticker: 'SPY', instrument: {ticker: 'SPY', asset_type: 'etf', underlying: ''}}, 'SPY');
 assert.equal(broad.heading, 'SPY发生了什么');
 assert.equal(broad.leveragedNote, '');
 assert.equal(broad.underlying, '');
 assert.equal(broad.kind, 'fund', '宽基 ETF 不标成已确认公司');

 // 其它 ETF 保留一般基金区分，但不推断杠杆/每日重置，也不挂 TSLL 链接
 const otherEtf = H.resolveSubject({ticker: 'XYZ', instrument: {ticker: 'XYZ', asset_type: 'etf', underlying: 'NVDA'}}, 'XYZ');
 assert.equal(otherEtf.underlying, 'NVDA');
 assert.equal(otherEtf.leveragedNote, '', '非 TSLL 不能套用 TSLL 的杠杆/每日重置说明');
 assert.match(otherEtf.fundNote, /基金/);
 assert.doesNotMatch(otherEtf.fundNote, /每日重置/);
 assert.equal(otherEtf.kind, 'fund');

 // payload.ticker 与 symbol 不一致时拒绝投影身份/事件
 const foreignSubject = H.resolveSubject({ticker: 'TSLA', instrument: {ticker: 'TSLA', underlying: ''}}, 'TSLL');
 assert.equal(foreignSubject.foreign, true);
 assert.equal(foreignSubject.underlying, '');
 assert.equal(H.selectKeyEvents({ticker: 'TSLA', events: EVENTS}, 'TSLL', NOW).picked.length, 0);
 assert.equal(H.deepReportId({ticker: 'TSLA', deep_reports: [{id: 'a', ticker: 'TSLA'}]}, 'TSLL'), null);
}

// 最近 7 天最多 3 条，宏观标成市场背景，无发布时间/过期/未来材料不混入
{
 const picked = H.selectKeyEvents(tsllPayload(), 'TSLL', NOW);
 // TSLL 挂底层公司时，underlying 事件优先于 TSLL 自身产品事件
 same(picked.picked.map((item) => item.event.event_id), ['ev-underlying', 'ev-company', 'ev-macro']);
 assert.equal(picked.picked[0].scopeText, '特斯拉/TSLA公司事件', '只有 underlying 才归属底层公司');
 assert.equal(picked.picked[1].scopeText, 'TSLL产品事件', 'company 是产品自身事件');
 assert.equal(picked.picked[2].background, true);
 assert.equal(picked.picked[2].scopeText, '市场背景');
 assert.equal(picked.picked[0].background, false);
 assert.equal(picked.undated, 1);
 assert.equal(picked.older, 1);
 assert.equal(H.eventTimeLabel({published_at: null}), '发布时间未提供');
 assert.notEqual(H.eventTimeLabel(EVENTS[0]), '发布时间未提供');

 // theme 只是主题线索，不能断言来自底层公司
 const themed = H.selectKeyEvents(tsllPayload([THEME]), 'TSLL', NOW);
 assert.equal(themed.picked[0].scopeText, '主题线索');

 // 未来事件不能当作已经发生
 const futureOnly = H.selectKeyEvents(tsllPayload([FUTURE]), 'TSLL', NOW);
 assert.equal(futureOnly.hasRecent, false);
 assert.equal(futureOnly.future, 1);
 assert.equal(futureOnly.picked.length, 0);

 // 日期精度只显示日期，不补 08:00
 const dateOnly = H.eventTimeLabel({published_at: '2026-10-27'});
 assert.match(dateOnly, /2026-10-27/);
 assert.doesNotMatch(dateOnly, /08:00/);
 const precision = H.eventTimeLabel({published_at: iso(NOW - DAY), time_precision: 'date'});
 assert.doesNotMatch(precision, /08:00|00:00/, 'time_precision=date 不能捏造小时');

 const empty = H.selectKeyEvents(tsllPayload([EVENTS[3], EVENTS[4]]), 'TSLL', NOW);
 assert.equal(empty.hasRecent, false);
 assert.equal(empty.picked.length, 0);
}

// 影响标签只投影当前 ticker 的 direction/reason/horizon
{
 const first = H.impactProjection(EVENTS[0], 'TSLL');
 assert.equal(first.has, true);
 assert.equal(first.headline, '尚不能判断方向', 'verify 项不能显示“可能偏利空”');
 assert.equal(first.tone, '', 'gated 不能保留利多/利空色调');
 assert.match(first.headline, /尚不能判断/);
 assert.match(first.basis, /规则初筛/);
 assert.equal(first.reason, '杠杆产品对正股波动敏感，交付下修可能放大回撤，但这不是对特斯拉方向的确认。', '原因必须完整保留');
 assert.match(first.caveat, /待核实/);
 assert.match(first.caveat, /规则初筛/);
 assert.doesNotMatch(first.headline + first.caveat, /偏利多|偏利空/);

 const second = H.impactProjection(EVENTS[1], 'TSLL');
 assert.equal(second.headline, '方向待判断', '不能改用 candidate_direction');
 assert.equal(second.tone, '');
 assert.equal(second.basis, '模型摘要评估');
 assert.doesNotMatch(second.reason, /不得借用/);

 const none = H.impactProjection(EVENTS[2], 'TSLL');
 assert.equal(none.has, false);
 assert.equal(none.headline, '尚不能判断');

 // 只有模型完整证据才给方向文案
 const confirmed = H.impactProjection(CONFIRMED, 'TSLL');
 assert.equal(confirmed.headline, '可能偏利多');
 assert.equal(confirmed.tone, 'up');
 assert.equal(confirmed.basis, '模型摘要评估');

 // verify / archive / context_changed / context_unknown / invalid / ambiguous / 未知字段都必须保守
 const gatedCases = [
  {analysis_action: 'archive', model_evidence_status: 'matched'},
  {analysis_action: 'watch', model_evidence_status: 'context_changed'},
  {analysis_action: 'watch', model_evidence_status: 'context_unknown'},
  {analysis_action: 'watch', model_evidence_status: 'invalid'},
  {analysis_action: 'watch', model_evidence_status: 'ambiguous'},
  {analysis_action: 'watch', model_evidence_status: 'new_unknown_state'},
  {analysis_action: 'brand_new_action', model_evidence_status: 'matched'},
 ];
 for (const patch of gatedCases) {
  const view = H.impactProjection({stock_impacts: [{ticker: 'TSLL', direction: 'positive', reason: '原原因', horizon: '1天', basis: 'model_excerpt', ...patch}]}, 'TSLL');
  assert.equal(view.headline, '尚不能判断方向', `gated 组合不能提升方向：${JSON.stringify(patch)}`);
  assert.equal(view.tone, '');
  assert.equal(view.reason, '原原因', '不改写后端原因');
  assert.doesNotMatch(view.headline, /偏利多/);
 }

 // 跨股事件与串 ticker 的标签都不能返回
 const crossEvent = H.impactProjection({ticker: 'TSLA', stock_impacts: [{ticker: 'TSLL', direction: 'positive'}]}, 'TSLL');
 assert.equal(crossEvent.has, false);
 assert.match(crossEvent.caveat, /不属于当前股票/);
 assert.equal(H.impactProjection({stock_impacts: [{ticker: 'TSLA', direction: 'positive'}]}, 'TSLL').has, false);

 // 确认动作：优先 analysis_note，否则固定兜底
 assert.equal(H.confirmationAction({stock_impacts:[{ticker:'TSLL',analysis_note:'等公司回应停产时长。'},{ticker:'TSLA',analysis_note:'不得借用'}]},'TSLL'), '等公司回应停产时长。');
 assert.equal(H.confirmationAction({stock_impacts:[{ticker:'TSLA',analysis_note:'不得借用'}]},'TSLL'), '核对原始公告与完整上下文；现有材料不能确认价格方向');
}

// 深度报告只认同一 ticker 的最新记录
{
 const payload = tsllPayload(EVENTS, [
  {id: 'tsll-old', ticker: 'TSLL', status: 'completed', created_at: iso(NOW - 10 * DAY)},
  {id: 'tsll-new', ticker: 'TSLL', status: 'completed', created_at: iso(NOW - 1 * DAY)},
  {id: 'tsla-report', ticker: 'TSLA', status: 'completed', created_at: iso(NOW)},
 ]);
 assert.equal(H.deepReportId(payload, 'TSLL'), 'tsll-new');
 assert.equal(H.deepReportId(payload, 'AAPL'), null);
}

// 任务终态与历史摘录
{
 const structured = {
  id: 'task-1',
  ticker: 'TSLL',
  status: 'completed',
  finished_at: iso(NOW - 3600e3),
  result: {data: {structured: {summary: '模型给出的条件式结论。', horizons: [
   {horizon: '1天', direction: 'uncertain', confirmation: '看成交量'},
   {horizon: '3天', direction: 'positive', confirmation: '看交付数据'},
   {horizon: '1周', direction: 'mixed', confirmation: '看工厂复工'},
   {horizon: '1月', direction: 'positive', confirmation: '看宏观'},
  ]}}},
 };
 const ready = H.deepSummary(structured, 'TSLL');
 assert.equal(ready.kind, 'ready');
 assert.equal(ready.horizons.length, 3);
 assert.match(ready.note, /可能未覆盖后续事件/);
 assert.equal(H.deepSummary({...structured, ticker: 'AAPL'}, 'TSLL').kind, 'foreign');
 assert.notEqual(H.deepSummary({...structured, status: 'weird'}, 'TSLL').kind, 'ready', '未知状态不认完成');

 const excerpt = H.deepSummary({id: 'task-2', ticker: 'TSLL', status: 'completed', result: {data: {answer: '第一段完整句子。这里还有第二句。\n\n第二段不应出现。'}}}, 'TSLL');
 assert.equal(excerpt.kind, 'excerpt');
 assert.equal(excerpt.summary, '第一段完整句子。这里还有第二句。');
 assert.doesNotMatch(excerpt.summary, /第二段不应出现/);
 assert.match(excerpt.summary, /。$/);
 assert.match(excerpt.note, /历史报告摘录/);

 // expected id：错 id / 未知状态 / 错 ticker 都不能释放已接受任务或说已完成
 assert.equal(H.deepSummary(structured, 'TSLL', '', 'task-1').kind, 'ready');
 const wrongId = H.deepSummary(structured, 'TSLL', '', 'task-other');
 assert.equal(wrongId.kind, 'invalid');
 assert.match(wrongId.note, /id 与当前请求不一致/);
 assert.equal(H.deepSummary({...structured, status: 'brand_new_status'}, 'TSLL', '', 'task-1').kind, 'invalid');
 assert.match(H.deepSummary({...structured, status: 'brand_new_status'}, 'TSLL', '', 'task-1').note, /状态无法识别/);
 assert.equal(H.deepSummary({...structured, status: 'running'}, 'TSLL', '', 'task-1').kind, 'running');

 // 第一段完整原段：不按 700 截断、不切句、跳过标题、不拼多段
 {
  const long = '这是完整段落开头，' + '数字3.14不能截断，'.repeat(80) + '最后是否定结论：不能确认上涨。';
  assert.equal(H.firstCompleteParagraph('## 小标题\n\n' + long + '\n\n第二段不应出现。'), long, '完整原段必须原样返回');
  assert.match(H.firstCompleteParagraph(long), /不能确认上涨。$/);
  const sentence = H.firstCompleteParagraph('第一句有3.14这个数字。第二句不应被丢掉。\n\n下一段不应出现。');
  assert.equal(sentence, '第一句有3.14这个数字。第二句不应被丢掉。');
  assert.equal(H.firstCompleteParagraph('# 只有标题'), '');
  assert.equal(H.firstCompleteParagraph(''), '');
 }

 // 已有活跃任务只跟踪，不当作已完成，也不自动创建
 {
  const live = H.activeReportJob(tsllPayload(EVENTS, [], [
   {id: 'quick-done', ticker: 'TSLL', status: 'completed', created_at: iso(NOW - DAY)},
   {id: 'quick-live', ticker: 'TSLL', status: 'running', created_at: iso(NOW - 3600e3)},
   {id: 'quick-foreign', ticker: 'AAPL', status: 'running', created_at: iso(NOW)},
  ]), 'TSLL', 'news');
  assert.equal(live.id, 'quick-live', '只跟踪同 ticker 的已知 active 任务');
  assert.equal(live.mode, 'news');
  assert.equal(H.activeReportJob({ticker: 'TSLL', quick_reports: [{id: 'a', ticker: 'TSLL', status: 'completed'}]}, 'TSLL', 'news'), null, '旧 completed 不是 active');
  assert.equal(H.activeReportJob({ticker: 'AAPL', quick_reports: [{id: 'a', ticker: 'AAPL', status: 'running'}]}, 'TSLL', 'news'), null, '错 ticker 不跟踪');
  assert.equal(H.activeReportJob(tsllPayload(EVENTS, [{id: 'd1', ticker: 'TSLL', status: 'queued'}]), 'TSLL', 'deep').id, 'd1');
  assert.equal(H.activeReportJob(tsllPayload(EVENTS, [{id: 'd1', ticker: 'TSLL', status: 'completed'}]), 'TSLL', 'deep'), null);
 }
}

// 回放结论只认同 ticker 的已审核证据
{
 const base = {
  status: 'ok',
  source: 'vibe',
  timestamp: iso(NOW),
  data: {
   ticker: 'TSLL',
   status: 'validated',
   price_timestamp: iso(NOW - DAY),
   strategies: [{strategy: 'trend', action: 'BUY', rationale: 'x', validation: 'validated'}],
   validated_backtests: {trend: {validated: true, run_id: 'run-1', config: {codes: ['TSLL.US'], interval: '1D'}, metrics: {}}},
   rejected_backtests: [],
  },
 };
 assert.equal(H.replayView(base, 'TSLL').kind, 'validated');
 assert.match(H.replayView(base, 'TSLL').headline, /已有匹配历史回测可供参考/);
 assert.match(H.replayView(base, 'TSLL').note, /不是对这次事件的因果验证/);
 assert.equal(H.replayView({...base, status: 'stale'}, 'TSLL').kind, 'stale');
 assert.equal(H.replayView({...base, data: {...base.data, ticker: 'TSLA'}}, 'TSLL').kind, 'foreign');
 assert.equal(H.replayView({...base, data: {...base.data, status: 'insufficient_backtest_evidence'}}, 'TSLL').kind, 'none');
 assert.equal(H.replayView(null, 'TSLL').kind, 'loading');
 assert.equal(H.replayView(base, 'TSLL', 'boom').kind, 'error');

 // 已审核回测的严格匹配：混合标的、缺 run_id、错 interval、payload 未 validated 都不算
 const strict = (patch) => H.replayView({...base, data: {...base.data, validated_backtests: {trend: {validated: true, run_id: 'run-1', config: {codes: ['TSLL.US'], interval: '1D'}, ...patch}}}}, 'TSLL').kind;
 assert.equal(strict({config: {codes: ['TSLL.US', 'TSLA.US'], interval: '1D'}}), 'none', '混合标的不能算匹配');
 assert.equal(strict({run_id: ''}), 'none', '缺 run_id 不能算已审核');
 assert.equal(strict({validated: false}), 'none');
 assert.equal(strict({config: {codes: ['TSLL.US'], interval: '1h'}}), 'none', 'interval 必须为 1D');
 assert.equal(strict({config: {codes: ['TSLA.US'], interval: '1D'}}), 'none');
 assert.equal(H.replayView({...base, data: {...base.data, status: 'insufficient_backtest_evidence'}}, 'TSLL').kind, 'none');
}

// 自动事件选择最多 3 条
{
 const picked = H.selectKeyEvents(tsllPayload(), 'TSLL', NOW).picked;
 same(H.actionEventIds(picked), ['ev-underlying', 'ev-company', 'ev-macro']);
 assert.equal(H.fixedQuestion('TSLL').includes('TSLL'), true);
}

// ---- 组件驱动 ---------------------------------------------------------------
const nodes = (tree) => (Array.isArray(tree) ? tree.flatMap(nodes) : tree && typeof tree === 'object' ? [tree, ...nodes(tree.props?.children)] : []);
function texts(tree, out = []) {
 if (Array.isArray(tree)) {
  tree.forEach((item) => texts(item, out));
  return out;
 }
 if (typeof tree === 'string' || typeof tree === 'number') {
  out.push(String(tree));
  return out;
 }
 if (tree && typeof tree === 'object') texts(tree.props?.children, out);
 return out;
}
const flat = (tree) => texts(tree).join(' ');
const buttonByLabel = (tree, label) => nodes(tree).find((node) => node.type === 'button' && flat(node) === label);
const hasType = (tree, type) => nodes(tree).some((node) => node.type === type);
const detailsByClass = (tree, name) => nodes(tree).find((node) => node.type === 'details' && String(node.props.className || '').includes(name));

function mount(file, options = {}) {
 const state = [];
 const deps = [];
 const cleanups = [];
 const calls = [];
 const paths = [];
 const refreshes = [];
 const modes = [];
 const backtests = [];
 const researches = [];
 let slot = 0;
 let effects = [];
 let dirty = false;
 let props = {
  symbol: options.symbol || 'TSLL',
  mode: options.mode || 'news',
  onMode: (value) => modes.push(value),
  onBacktest: () => backtests.push(1),
  onResearch: () => researches.push(1),
  busy: false,
 };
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
  lazy: () => 'lazy-news',
  Suspense: 'Suspense',
 };
 const fixture = {
  budget: {configured: true, paused: false, needs_review: false, daily_limit: '10', remaining: '9'},
  budgetError: '',
  news: options.news || null,
  newsError: '',
  tasks: {},
  tasksError: {},
  quick: {data: null, error: '', revision: '', done: false},
  signals: null,
  signalsError: '',
 };
 const apiStub = {
  useApi: (key) => {
   paths.push(key);
   const value = String(key || '');
   if (value === '/llm-budget') return {data: fixture.budget, error: fixture.budgetError};
   if (value.startsWith('/intelligence/')) return {data: fixture.news, error: fixture.newsError};
   if (value.startsWith('/tasks/')) {
    const id = value.slice('/tasks/'.length);
    return {data: fixture.tasks[id] || null, error: fixture.tasksError[id] || ''};
   }
   if (value.startsWith('/signals/')) return {data: fixture.signals, error: fixture.signalsError};
   return {data: null, error: ''};
  },
  api: (...args) => {
   const call = {args};
   call.promise = new Promise((resolve, reject) => {
    call.resolve = resolve;
    call.reject = reject;
   });
   calls.push(call);
   return call.promise;
  },
  refreshApiPrefix: (prefix) => refreshes.push(prefix),
  money: (value) => (typeof value === 'number' ? value.toFixed(2) : '—'),
  dateTime: () => 'fixture',
 };
 const output = {};
 vm.runInNewContext(compile(file, TSX), {
  exports: output,
  require: (name) => {
   if (name === 'react') return hooks;
   if (name === 'react/jsx-runtime') return jsxRuntime;
   if (name === '../lib/api') return apiStub;
   if (name === '../lib/llmReadiness') return readiness;
   if (name === '../lib/quickProgress') return {useQuickProgress: () => fixture.quick};
   if (name === './stockUnderstanding' || name === '../lib/stockUnderstanding') return H;
   if (name === './stockUnderstanding.css') return {};
   if (name === './../lib/FormFields' || name === '../lib/FormFields') return {FormSelect: 'select', FormInput: 'input'};
   return {default: () => null};
  },
 });
 function render(next) {
  if (next) props = next;
  let tree;
  let turns = 0;
  do {
   dirty = false;
   slot = 0;
   tree = output.default(props);
   const jobs = effects;
   effects = [];
   jobs.forEach((job) => job());
   assert.ok(++turns < 12, 'render loop did not settle');
  } while (dirty);
  return tree;
 }
 return {
  render,
  calls,
  paths,
  refreshes,
  modes,
  backtests,
  researches,
  fixture,
  get props() {
   return props;
  },
  setProps(next) {
   props = next;
  },
  symbol(value) {
   props = {...props, symbol: value};
  },
  mode(value) {
   props = {...props, mode: value};
  },
  budget(value, error = '') {
   fixture.budget = value;
   fixture.budgetError = error;
  },
  task(id, value, error = '') {
   if (value === undefined) delete fixture.tasks[id];
   else fixture.tasks[id] = value;
   if (error) fixture.tasksError[id] = error;
  },
  quick(value) {
   fixture.quick = value;
  },
  signals(value, error = '') {
   fixture.signals = value;
   fixture.signalsError = error;
  },
  news(value, error = '') {
   fixture.news = value;
   fixture.newsError = error;
  },
  unmount() {
   cleanups.forEach((fn) => {
    if (typeof fn === 'function') fn();
   });
  },
 };
}

const tick = () => new Promise((resolve) => setImmediate(resolve));

(async function run() {
 // 1) 默认阅读页只给结论，不挂高级工具、不渲染表单
 let h = mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()});
 let tree = h.render();
 let page = flat(tree);
 assert.match(page, /特斯拉发生了什么/);
 assert.match(page, /正在查看TSLL · 事件主体TSLA/);
 assert.match(page, /对\s*TSLL\s*可能有什么影响/);
 assert.match(page, /接下来确认什么/);
 assert.equal(hasType(tree, 'lazy-news'), false, '默认不能挂载旧 NewsIntelligence');
 assert.equal(nodes(tree).filter((node) => node.type === 'article').length, 3, '最多展示 3 条事件');
 assert.equal(nodes(tree).filter((node) => ['select', 'input', 'textarea', 'form'].includes(node.type)).length, 0, '默认不渲染表单');
 assert.equal(nodes(tree).filter((node) => node.type === 'button').length, 1, '只保留一个主动作');
 assert.match(page, /规则初筛/);
 assert.match(page, /模型摘要评估/);
 assert.match(page, /市场背景/);
 assert.doesNotMatch(page, /没有发布时间的老材料|三十天前的旧事件/, '无发布时间/过期材料不能混入最近7天');
 assert.doesNotMatch(page, /偏利多/, '不得用 candidate_direction 强化方向');
 assert.doesNotMatch(page, /BUY|SELL|买入建议|卖出建议/);
 assert.match(page, /杠杆、每日重置与路径会影响TSLL/);
 assert.ok(nodes(tree).some((node) => node.type === 'a' && node.props.href === H.ISSUER_URL));

 // 2) 一个动作：自动带当前展示的最多 3 条 event_id
 let button = buttonByLabel(tree, '更新事件解读（模型额度）');
 assert.ok(button, '必须有唯一主动作按钮');
 assert.equal(button.props.disabled, false);
 button.props.onClick();
 assert.equal(h.calls.length, 1);
 assert.equal(h.calls[0].args[0], '/intelligence/TSLL/quick');
 same(h.calls[0].args[1].event_ids, ['ev-underlying', 'ev-company', 'ev-macro']);

 // 双击只允许一次收费
 h.calls[0].resolve({id: 'quick-1', ticker: 'TSLL', status: 'queued'});
 const duplicate = button.props.onClick();
 await duplicate;
 await tick();
 tree = h.render();
 assert.equal(h.calls.length, 1, '重复点击只允许一次提交');

 // 3) 已完成/失败终态不重复 POST
 h.quick({data: {id:'quick-1',ticker:'TSLL',status: 'failed'}, error: '', revision: 'r'.repeat(64), done: true});
 tree = h.render();
 assert.match(flat(tree), /生成失败/);
 assert.equal(h.calls.length, 1, '终态后不得自动重试提交');
 h.unmount();

 // 4) 费用未知时按钮禁用且 0 调用
 h = mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()});
 h.budget({configured: false});
 tree = h.render();
 button = buttonByLabel(tree, '更新事件解读（模型额度）');
 assert.equal(button.props.disabled, true);
 button.props.onClick();
 assert.equal(h.calls.length, 0, '费用状态未知时不能提交');

 // 5) 旧 handler 在预算收紧后仍然守卫
 h.budget({configured: true, paused: false, needs_review: false, daily_limit: '10', remaining: '9'});
 tree = h.render();
 const staleHandler = buttonByLabel(tree, '更新事件解读（模型额度）').props.onClick;
 h.budget({configured: true, paused: true, needs_review: false, daily_limit: '10', remaining: '9'});
 h.render();
 staleHandler();
 assert.equal(h.calls.length, 0, '旧闭包 handler 也必须读当前费用状态');
 h.unmount();

 // 6) 回执坏 id / 错 ticker 不认完成
 h = mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()});
 tree = h.render();
 buttonByLabel(tree, '更新事件解读（模型额度）').props.onClick();
 h.calls[0].resolve({id: 'job-x', ticker: 'AAPL'});
 await tick();
 tree = h.render();
 assert.match(flat(tree), /回执无效/);
 assert.equal(h.paths.includes('/tasks/job-x'), false, '错 ticker 回执不能变成被跟踪任务');
 h.unmount();

 // 7) 卸载后的晚回执不刷新、不崩
 h = mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()});
 tree = h.render();
 buttonByLabel(tree, '更新事件解读（模型额度）').props.onClick();
 h.unmount();
 h.calls[0].resolve({id: 'late-job', ticker: 'TSLL', status: 'queued'});
 await tick();
 same(h.refreshes, []);
 assert.equal(h.paths.includes('/tasks/late-job'), false);

 // 8) 换股后的晚回执不污染新股票
 h = mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()});
 tree = h.render();
 buttonByLabel(tree, '更新事件解读（模型额度）').props.onClick();
 h.symbol('AAPL');
 h.render();
 h.calls[0].resolve({id: 'tsll-late', ticker: 'TSLL', status: 'queued'});
 await tick();
 tree = h.render();
 assert.equal(h.paths.includes('/tasks/tsll-late'), false);
 same(h.refreshes, []);
 h.unmount();

 // 9) 深度页默认直接读同 ticker 最新已保存任务
 const deepReport = {
  id: 'tsll-report',
  ticker: 'TSLL',
  status: 'completed',
  created_at: iso(NOW - 7200e3),
  finished_at: iso(NOW - 7000e3),
  result: {data: {structured: {summary: '历史生成的结论：先看交付与工厂复工。', horizons: [
   {horizon: '1天', direction: 'uncertain', confirmation: '看成交量是否放大'},
   {horizon: '3天', direction: 'uncertain', confirmation: '看交付数据'},
   {horizon: '1周', direction: 'mixed', confirmation: '看工厂复工'},
   {horizon: '1月', direction: 'positive', confirmation: '会被裁掉'},
  ]}}},
 };
 h = mount('frontend/src/components/StockUnderstanding.tsx', {
  mode: 'deep',
  news: tsllPayload(EVENTS, [
   {id: 'tsla-report', ticker: 'TSLA', status: 'completed', created_at: iso(NOW)},
   {id: 'tsll-report', ticker: 'TSLL', status: 'completed', created_at: iso(NOW - 7200e3)},
  ]),
 });
 h.task('tsll-report', deepReport);
 h.task('tsla-report', {id: 'tsla-report', ticker: 'TSLA', status: 'completed', result: {data: {structured: {summary: '错误股票的总结。'}}}});
 tree = h.render();
 page = flat(tree);
 assert.match(page, /历史生成的结论/);
 assert.doesNotMatch(page, /错误股票的总结/);
 assert.match(page, /可能未覆盖后续事件/);
 assert.equal(h.paths.filter((p) => String(p).startsWith('/tasks/')).at(-1), '/tasks/tsll-report');
 assert.equal(nodes(tree).filter((node) => node.type === 'dt').length, 3, '至多 3 个 horizon');
 assert.equal(h.calls.length, 0, '默认不得自动提交');
 assert.equal(h.refreshes.length, 0, '历史报告不触发刷新');

 // 10) 失败的历史任务准确显示，不永远 loading
 h = mount('frontend/src/components/StockUnderstanding.tsx', {mode: 'deep', news: tsllPayload(EVENTS, [{id: 'bad', ticker: 'TSLL', status: 'failed', created_at: iso(NOW)}])});
 h.task('bad', {id: 'bad', ticker: 'TSLL', status: 'failed', created_at: iso(NOW)});
 tree = h.render();
 assert.match(flat(tree), /生成失败|没有可展示的结论/);
 assert.equal(h.calls.length, 0);
 h.unmount();

 // 11) 深度动作：固定中文问题 + 自动 event_id
 h = mount('frontend/src/components/StockUnderstanding.tsx', {mode: 'deep', news: tsllPayload()});
 tree = h.render();
 assert.match(flat(tree), /还没有为\s*TSLL\s*保存过影响解读/);
 button = buttonByLabel(tree, '生成影响解读（模型额度）');
 assert.ok(button);
 button.props.onClick();
 assert.equal(h.calls[0].args[0], '/intelligence/TSLL/deep');
 same(h.calls[0].args[1].event_ids, ['ev-underlying', 'ev-company', 'ev-macro']);
 assert.match(h.calls[0].args[1].question, /TSLL/);
 assert.match(h.calls[0].args[1].question, /不要给出确定性涨跌预测或买卖建议/);

 // 12) 深度任务终态成功后只读刷新一次，不重复 POST
 h.calls[0].resolve({id: 'deep-job', ticker: 'TSLL', status: 'queued'});
 await tick();
 tree = h.render();
 assert.match(flat(tree), /正在生成|准备中|已提交/);
 h.task('deep-job', {...deepReport,id:'deep-job'});
 tree = h.render();
 assert.match(flat(tree), /历史生成的结论/);
 same(h.refreshes, ['/intelligence/TSLL']);
 assert.equal(h.calls.length, 1);
 tree = h.render();
 same(h.refreshes, ['/intelligence/TSLL'], '刷新不能循环触发');
 assert.equal(h.calls.length, 1, '不得自动重试 POST');

 // 13) 高级工具首次展开才挂载，收起不卸载
 h = mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()});
 tree = h.render();
 assert.equal(hasType(tree, 'lazy-news'), false);
 let details = nodes(tree).find((node) => node.type === 'details' && node.props.className === 'stock-understanding-advanced');
 assert.ok(details, '页末必须有一个明确的折叠入口');
 details.props.onToggle({currentTarget: {open: true}});
 tree = h.render();
 assert.equal(hasType(tree, 'lazy-news'), true, '展开后才挂载原高级工具');
 const advancedProps = nodes(tree).find((node) => node.type === 'lazy-news').props;
 assert.equal(advancedProps.symbol, 'TSLL');
 assert.equal(advancedProps.mode, 'news');
 h.render();
 nodes(tree).find((node) => node.type === 'details' && node.props.className === 'stock-understanding-advanced').props.onToggle({currentTarget: {open: false}});
 tree = h.render();
 assert.equal(hasType(tree, 'lazy-news'), true, '收起不卸载已打开的高级工具');
 assert.equal(nodes(tree).find((node) => node.type === 'details' && node.props.className === 'stock-understanding-advanced').props.open, false);
 h.unmount();

 // 14) 旧版高级工具在默认新闻页不被 CSS 藏掉，而是根本没挂载
 assert.equal(hasType(mount('frontend/src/components/StockUnderstanding.tsx', {news: tsllPayload()}).render(), 'lazy-news'), false);

 // ---- 策略回放默认页 ------------------------------------------------------
 const signalsBase = {
  status: 'ok',
  source: 'vibe',
  timestamp: iso(NOW),
  data: {
   ticker: 'TSLL',
   status: 'validated',
   price_timestamp: iso(NOW - DAY),
   strategies: [
    {strategy: 'trend', action: 'BUY', rationale: '趋势候选', validation: 'validated'},
    {strategy: 'mean_reversion', action: 'SELL', rationale: '回归候选', validation: 'candidate'},
    {strategy: 'momentum', action: 'BUY', rationale: '动量候选', validation: 'candidate'},
    {strategy: 'event', action: 'BUY', rationale: '事件候选', validation: 'candidate'},
    {strategy: 'options_flow', action: 'BUY', rationale: '期权流候选', validation: 'candidate'},
    {strategy: 'ml_factor', action: 'SELL', rationale: '因子候选', validation: 'candidate'},
   ],
   validated_backtests: {trend: {validated: true, run_id: 'run-1', config: {codes: ['TSLL.US'], interval: '1D'}, metrics: {}}},
   rejected_backtests: [],
  },
 };
 h = mount('frontend/src/components/StockStrategyPanel.tsx', {});
 h.signals({status: 'unavailable', source: 'vibe', timestamp: iso(NOW), data: {ticker: 'TSLL', status: 'insufficient_backtest_evidence', price_timestamp: ''}});
 tree = h.render();
 page = flat(tree);
 assert.match(page, /还没有能用于TSLL的已审核回放，不能据此判断这次会上涨或下跌/);
 assert.doesNotMatch(page, /趋势跟踪|均值回归|动量|事件|期权流|ML因子/);
 assert.doesNotMatch(page, /BUY|SELL|进行趋势回测|目标价|仓位/);
 assert.equal(nodes(tree).filter((node) => node.type === 'select').length, 0);
 const researchButton = buttonByLabel(tree, '查看影响解读');
 assert.ok(researchButton, '只保留查看影响解读按钮');
 researchButton.props.onClick();
 same(h.researches, [1], '查看影响解读必须可用');
 same(h.backtests, [], '默认折叠不得自动调用 onBacktest');
 h.signals(signalsBase);
 tree = h.render();
 assert.match(flat(tree), /已有匹配历史回测可供参考/);
 assert.doesNotMatch(flat(tree), /BUY|SELL/);
 h.signals({...signalsBase, data: {...signalsBase.data, ticker: 'TSLA'}});
 tree = h.render();
 assert.doesNotMatch(flat(tree), /已有匹配历史回测可供参考/, '其它 ticker 的数据不能算通过');
 assert.match(flat(tree), /不一致/);
 h.signals({...signalsBase, status: 'stale'});
 tree = h.render();
 assert.match(flat(tree), /过期缓存/);
 h.signals(null);
 tree = h.render();
 assert.match(flat(tree), /正在读取历史回放/);

 // 高级回放工具展开后才出现六策略、筛选、回测入口
 h.signals(signalsBase);
 tree = h.render();
 details = nodes(tree).find((node) => node.type === 'details');
 assert.ok(details);
 details.props.onToggle({currentTarget: {open: true}});
 tree = h.render();
 page = flat(tree);
 assert.match(page, /趋势跟踪/);
 assert.match(page, /进行趋势回测/);
 assert.equal(nodes(tree).filter((node) => node.type === 'select').length, 1);
 assert.match(page, /计算依据与回放记录/);
 const backtest = buttonByLabel(tree, '进行趋势回测');
 backtest.props.onClick();
 same(h.backtests, [1], '展开后也只在点击时回测');
 h.unmount();

 // Independent acceptance: completion is not the same as the full GET landing.
 h = mount('frontend/src/components/StockUnderstanding.tsx', {news:tsllPayload()});
 button = buttonByLabel(h.render(),'更新事件解读（模型额度）');button.props.onClick();
 h.calls[0].resolve({id:'handoff',ticker:'TSLL',status:'queued'});await tick();h.render();
 h.quick({data:{id:'foreign',ticker:'TSLL',status:'completed'},done:true,error:''});h.render();
 same(h.refreshes,[],'foreign progress must not refresh');
 h.quick({data:{id:'handoff',ticker:'TSLL',status:'completed'},done:true,error:''});tree=h.render();
 assert.match(flat(tree),/正在读取解读/);assert.equal(buttonByLabel(tree,'更新事件解读（模型额度）').props.disabled,true);
 button.props.onClick();assert.equal(h.calls.length,1,'terminal-to-GET gap blocks a retained handler');
 h.render();same(h.refreshes,['/intelligence/TSLL'],'terminal refresh once');
 h.budget({configured:false});h.news(tsllPayload(),'GET failed');tree=h.render();
 buttonByLabel(tree,'重新读取解读').props.onClick();assert.equal(h.calls.length,1,'retry is read-only even without budget');
 const finished=tsllPayload(EVENTS,[{id:'deep-existing',ticker:'TSLL',status:'running'}]);
 finished.quick_reports=[{id:'handoff',ticker:'TSLL',status:'completed'}];
 h.news(finished);h.budget({configured:true,paused:false,needs_review:false,daily_limit:'10',remaining:'9'});
 tree=h.render();assert.equal(buttonByLabel(tree,'更新事件解读（模型额度）').props.disabled,false);
 h.mode('deep');tree=h.render();assert.ok(h.paths.includes('/tasks/deep-existing'));
 assert.equal(buttonByLabel(tree,'生成影响解读（模型额度）').props.disabled,true,'existing deep job stays protected after news completes');
 h.task('deep-existing',{id:'wrong',ticker:'TSLL',status:'completed'});tree=h.render();
 assert.equal(buttonByLabel(tree,'生成影响解读（模型额度）').props.disabled,true,'foreign task cannot release payment guard');h.unmount();
 for(const [basis,status,direction,expected] of [['model_excerpt','matched','positive','可能偏利多'],['rule_screen','not_analyzed','negative','可能偏利空']]){
  const p=H.impactProjection({stock_impacts:[{ticker:'TSLL',basis,model_evidence_status:status,analysis_action:'deep_research_candidate',direction}]},'TSLL');
  assert.equal(p.headline,expected,'valid backend directions must not be silently suppressed');
 }
 assert.match(H.eventTimeLabel({published_at:'2026-10-27T23:00:00-04:00',time_precision:'date'}),/^2026-10-27/,'date-only evidence keeps source day');
 console.log('check_stock_understanding: all assertions passed');
})().catch((error) => {
 console.error(error);
 process.exitCode = 1;
});
