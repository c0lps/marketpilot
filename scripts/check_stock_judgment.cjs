// 开发回归：编译 stockJudgment helper，校验合成规则；并检查主导航已收成判断路径。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const {createRequire} = require('node:module');
const ui = createRequire(path.resolve('frontend/package.json'));
const ts = ui('typescript');
const compile = (file) => ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
}).outputText;

const H = {};
vm.runInNewContext(compile('frontend/src/lib/stockJudgment.ts'), {exports: H, module: {exports: H}});

const quote = H.quoteSnapshot({
  status: 'ok',
  timestamp: '2026-12-14T20:00:00+00:00',
  data: {
    price: 100, change_pct: 2.5, previous_close: 97.5, day_high: 101, day_low: 96, day_open: 98,
    market_clock: {session: 'closed'},
    regular: {price: 100, change_pct: 2.5},
  },
});
assert.equal(quote.change_pct, 2.5);
assert.equal(quote.session_label, '休市');
assert.equal(quote.previous_close, 97.5);
assert.ok(quote.day_range_pos != null && quote.day_range_pos > 0);
assert.ok(quote.dist_high_pct != null && quote.dist_high_pct <= 0);
assert.ok(quote.dist_low_pct != null && quote.dist_low_pct >= 0);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /距高/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /距低/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /近高位/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /近低位/);
assert.ok(Math.abs(quote.from_open_pct - ((100 - 98) / 98 * 100)) < 1e-9);
assert.equal(H.regimeLabelZh('mixed'), '混合');
assert.equal(H.breadthToneLabelZh('risk_off_sample'), '样本偏弱');
const mctx = H.marketContext(
  {data: {regime: 'mixed', confidence: 0.35, reasons: ['指标未形成一致方向']}},
  {data: {tone: 'risk_off_sample', breadth_ratio: 0.3253, scope: 'sample'}},
);
assert.equal(mctx.regime_label, '混合');
assert.equal(mctx.breadth_tone_label, '样本偏弱');
const named = H.quoteSnapshot({
  status: 'ok',
  data: {name: 'Tesla, Inc.', listing_exchange: 'NASDAQ', currency: 'USD', price: 1, change_pct: 0, regular: {price: 1, change_pct: 0}},
});
assert.equal(named.name, 'Tesla, Inc.');
assert.equal(named.exchange, 'NASDAQ');
const idx = H.indexPulseBrief({
  data: {indices: [
    {data: {ticker: 'SPY', name: 'S&P', regular: {price: 100, change_pct: -1.1}}},
    {data: {ticker: 'QQQ', regular: {price: 200, change_pct: -1.3}}},
  ]},
});
assert.equal(idx.items.length, 2);
assert.equal(idx.items[0].ticker, 'SPY');
assert.equal(H.sessionLabel('premarket'), '盘前');
assert.equal(H.sessionLabel('regular'), '盘中');
const quoteClock = H.quoteSnapshot({
  status: 'ok',
  data: {
    price: 10, change_pct: 0, day_high: 12, day_low: 8,
    market_clock: {session: 'closed', next_regular_open: '2026-12-15T14:30:00+00:00', date_et: '2026-12-14'},
    regular: {price: 10, change_pct: 0},
  },
});
assert.equal(quoteClock.next_regular_open, '2026-12-15T14:30:00+00:00');
assert.equal(quoteClock.day_range_pos, 50);
const gapQuote = H.quoteSnapshot({
  status: 'ok',
  data: {
    price: 105, change_pct: 5, previous_close: 100, day_open: 103, day_high: 106, day_low: 102,
    regular: {price: 105, change_pct: 5},
  },
});
assert.equal(gapQuote.gap_pct, 3);
assert.equal(H.quoteSnapshot({
  status: 'ok', retrieved_at: '2026-12-14T18:22:44Z',
  data: {price: 1, change_pct: 0, source_time_note: 'no trade ts', regular: {price: 1, change_pct: 0, timestamp: null}},
}).retrieved_at, '2026-12-14T18:22:44Z');

const _now = Date.now();
const events = H.eventBriefs({
  ticker: 'AAPL',
  events: [
    {event_id: 'e0', title: 'FOMC', matched_scope: 'macro', published_at: new Date(_now - 2 * 3600000).toISOString()},
    {event_id: 'e1', title: '新品发布', matched_scope: 'company', published_at: new Date(_now - 3 * 3600000).toISOString(), source: 'Reuters', impact: {direction: 'positive', summary: '关注销量'}},
    {event_id: 'e2', title: '诉讼', matched_scope: 'company', published_at: new Date(_now - 40 * 3600000).toISOString(), direction: 'negative'},
  ],
}, 'AAPL', 5);
assert.equal(events.length, 2);
assert.equal(events[0].title, '新品发布');
assert.equal(events.every((e) => e.title !== 'FOMC'), true);
assert.equal(H.ageLabel(new Date(Date.now() - 5 * 60000).toISOString()), '5 分钟前');
assert.equal(H.eventDayBucket(new Date(Date.now() - 2 * 3600000).toISOString()), 'today');
assert.equal(H.eventDayBucket(new Date(Date.now() - 40 * 3600000).toISOString()), 'earlier');
assert.equal(events[0].day_bucket, 'today');

const sessionHi = H.sessionPathSummary({
  data: {bars: [
    {close: 100, high: 101, low: 99},
    {close: 102, high: 103, low: 100},
    {close: 101, high: 104, low: 98},
  ].concat(Array.from({length: 20}, () => ({close: 101, high: 102, low: 100})))},
});
assert.equal(sessionHi.session_high, 104);
assert.equal(sessionHi.session_low, 98);

const market = H.marketContext(
  {data: {regime: 'risk_on', confidence: 0.55, reasons: ['波动偏低']}},
  {data: {tone: 'risk_on_sample', breadth_ratio: 0.62, scope: 'sample'}},
);
assert.equal(market.regime, 'risk_on');

const pathSum = H.pathSummary({
  status: 'ok',
  data: {bars: Array.from({length: 25}, (_, i) => ({close: 100 + i, volume: 1000 + i * 10}))},
});
assert.equal(pathSum.bar_count, 25);
assert.ok(pathSum.ret_5d != null && pathSum.ret_5d > 0);
assert.ok(pathSum.ret_1d != null);
assert.ok(pathSum.volume_ratio != null && pathSum.volume_ratio > 0);
assert.ok(pathSum.range_pos != null);
assert.ok(H.sparklinePath(pathSum.spark).startsWith('M'));

const pathBars = H.pathSummary({
  status: 'ok',
  data: {bars: Array.from({length: 80}, (_, i) => ({
    close: 100 + i, high: 100 + i + 2, low: 100 + i - 2, volume: 1000,
  }))},
});
assert.equal(pathBars.range_low, 98);
assert.equal(pathBars.range_high, 100 + 79 + 2);
assert.ok(pathBars.range_pos != null && pathBars.range_pos > 90);
assert.match(pathBars.range_label || '', /高位/);

const sentiment = H.newsSentimentBrief({
  data: {sentiment: {score: 0.4}, items: [1, 2], trend_7d: [{score: 0.1}, {score: 0.2}, {score: 0.4}]},
});
assert.equal(sentiment.label, '偏正面标题情绪');
assert.equal(sentiment.trend_scores.length, 3);
const sentTrend = H.newsSentimentBrief({
  data: {
    sentiment: {score: -0.2, model: 'x'},
    items: [1],
    trend_7d: [
      {score: -0.3}, {score: -0.28}, {score: -0.25}, {score: -0.22},
      {score: -0.1}, {score: -0.08}, {score: -0.05}, {score: -0.02},
    ],
  },
});
assert.ok(sentTrend.trend_delta != null && sentTrend.trend_delta > 0);
assert.match(sentTrend.trend_delta_label || '', /回升/);

const pulse = H.marketPulseBrief({
  data: {items: [{id: 'vix', label: 'VIX', value: 24.3, change_pct: 4.7, status: 'ok'}, {id: 'term', label: 'term', value: 0.97}, {id: 'credit', label: 'HYG', value: 76}]},
});
assert.equal(pulse.vix.value, 24.3);

const session = H.sessionPathSummary({
  data: {bars: Array.from({length: 30}, (_, i) => ({close: 100 + i * 0.1}))},
});
assert.ok(session.session_change_pct != null && session.session_change_pct > 0);

const upcoming = H.calendarUpcoming({
  events: [
    {id: '1', title: 'Past', scheduled_at: '2020-01-01T00:00:00Z', scope: 'macro'},
    {id: '2', title: 'FOMC', scheduled_at: new Date(Date.now() + 86400000).toISOString(), scope: 'macro'},
  ],
}, 3);
assert.equal(upcoming.items.length, 1);
assert.equal(upcoming.items[0].title, 'FOMC');
assert.match(upcoming.items[0].eta || '', /后|临近|小时|天|分钟/);
(()=>{const _n=Date.now();assert.equal(H.etaLabel(new Date(_n + 3 * 3600000).toISOString(), _n), '约 3 小时后');})();
(()=>{const _n=Date.now();assert.equal(H.etaLabel(new Date(_n + 3 * 3600000 - 60000).toISOString(), _n), '约 3 小时后');})();
(()=>{const _n=Date.now();assert.equal(H.ageLabel(new Date(_n - (3 * 3600000 - 60000)).toISOString(), _n), '3 小时前');})();
const calHigh = H.calendarUpcoming({
  events: [
    {id: '1', title: 'Soon', scheduled_at: new Date(Date.now() + 2 * 86400000).toISOString(), scope: 'macro', importance: 'normal'},
    {id: '2', title: 'LaterHigh', scheduled_at: new Date(Date.now() + 3 * 86400000).toISOString(), scope: 'macro', importance: 'high'},
  ],
}, 2);
assert.equal(calHigh.items[0].title, 'Soon');
assert.equal(calHigh.items[1].title, 'LaterHigh');
assert.equal(calHigh.items[1].importance_label, '高重要');
const fresh = H.judgmentFreshness({
  quote_status: 'ok',
  quote_retrieved_at: new Date(Date.now() - 120000).toISOString(),
  sentiment_observed_at: new Date(Date.now() - 600000).toISOString(),
});
assert.match(fresh.line || '', /报价取得/);
assert.match(fresh.line || '', /情绪观察/);
const idEtf = H.instrumentIdentityBrief({
  items: {TSLL: {asset_type: 'etf', underlying: 'TSLA', note: '杠杆ETF', related_symbols: ['TSLL', 'TSLA']}},
}, 'TSLL');
assert.equal(idEtf.available, true);
assert.equal(idEtf.underlying, 'TSLA');

const rel = H.relativeStrength(
  {ret_5d: 3, ret_20d: 1, bar_count: 30, spark: [], status: 'ok', source: null, last_close: 1},
  {ret_5d: 1, ret_20d: 0.5, bar_count: 30, spark: [], status: 'ok', source: null, last_close: 1},
  'SPY',
);
assert.equal(rel.available, true);
assert.ok(rel.alpha_5d > 0);
assert.match(rel.label || '', /强于/);
const rel1 = H.relativeStrength(
  {ret_1d: 2, ret_5d: 3, ret_20d: 1, bar_count: 30, spark: [], status: 'ok', source: null, last_close: 1},
  {ret_1d: 0.5, ret_5d: 1, ret_20d: 0.5, bar_count: 30, spark: [], status: 'ok', source: null, last_close: 1},
  'SPY',
);
assert.ok(rel1.alpha_1d != null && rel1.alpha_1d > 1);

const ma = H.maContext({
  ret_5d: 1, ret_20d: 2, bar_count: 40, status: 'ok', source: null, last_close: 120,
  spark: Array.from({length: 40}, (_, i) => 100 + i),
});
assert.equal(ma.available, true);
assert.match(ma.label || '', /高于|低于|接近/);

const bullish = H.synthesizeJudgment({
  quote,
  events,
  market,
  signal: {action: 'HOLD', status: 'insufficient_backtest_evidence', hold_reasons: ['缺回测 filings'], evidence_gaps: ['filings']},
  path: pathSum,
  session,
  sentiment,
  pulse,
});
assert.ok(['偏多参考', '观望'].includes(bullish.tone), bullish.tone);
assert.match(bullish.headline || '', /观望|偏多|偏空|证据不足/);
assert.ok(bullish.bullets.some((b) => b.includes('日线路径')));
assert.ok(bullish.bullets.some((b) => b.includes('分时')));
assert.ok(bullish.bullets.some((b) => b.includes('VIX')));
assert.ok(bullish.bullets.some((b) => b.includes('对照')));
assert.ok(bullish.caution.some((c) => c.includes('不构成投资建议') || c.includes('研究参考')));
assert.equal(bullish.caution.filter((c) => /filings/i.test(c)).length, 1);

const baseEvidence = {quote, events, market, signal: {action:'HOLD', hold_reasons:[], evidence_gaps:[]}};
const staleEvidence = H.synthesizeJudgment({
  ...baseEvidence, path:{...pathSum,status:'stale'}, session:{...session,status:'stale'},
  ma, relative:{available:true, label:'过期对照', alpha_5d:12}
});
const noHistory = H.synthesizeJudgment(baseEvidence);
assert.equal(staleEvidence.tone, noHistory.tone);
assert.deepEqual(staleEvidence.bullets, noHistory.bullets);
assert.ok(staleEvidence.caution.some(line => line.includes('过期缓存')));

const empty = H.synthesizeJudgment({
  quote: {
    price: null, change_pct: null, previous_close: null, day_open: null, day_high: null, day_low: null,
    day_range_pos: null, from_open_pct: null, gap_pct: null, extended_price: null, extended_change_pct: null, extended_session_label: null,
    name: null, exchange: null, currency: null,
    status: 'unavailable', source: null, timestamp: null, retrieved_at: null,
    source_time_note: null, session: null, session_label: null, next_regular_open: null, date_et: null,
  },
  events: [],
  market: {regime: 'unknown', regime_confidence: null, regime_reasons: [], breadth_tone: null, breadth_ratio: null, breadth_scope: 'x'},
  signal: {action: 'HOLD', status: null, hold_reasons: [], evidence_gaps: []},
});
assert.equal(empty.tone, '证据不足');
assert.match(empty.headline || '', /证据不足/);

const sjx = fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8');
assert.match(sjx, /watchSort/);
assert.match(sjx, /涨跌序/);
assert.match(sjx, /sj-headline/);
assert.match(sjx, /session_label/);
assert.match(sjx, /watchMovers/);
assert.match(sjx, /ArrowDown/);
assert.match(sjx, /next_regular_open/);
assert.match(sjx, /day_range_pos/);
assert.match(sjx, /extended_price/);
assert.match(sjx, /range_pos/);
assert.match(sjx, /gap_pct/);
assert.match(sjx, /sj-sent-meter/);
assert.match(sjx, /alpha_1d/);
assert.match(sjx, /trend_delta_label/);
assert.match(sjx, /mp\.judgment\.watchSort/);
assert.match(sjx, /stale_days/);
assert.match(sjx, /eventsToday/);
assert.match(sjx, /sj-breadth-meter/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /j\/k/);
assert.match(sjx, /sj-ticker-copy/);
assert.match(sjx, /放量/);
assert.ok(bullish.bullets.some((b) => b.includes('量能') || b.includes('放量') || b.includes('缩量')));
assert.match(sjx, /instrumentIdentityBrief/);
assert.match(sjx, /watch-identities/);
assert.match(sjx, /item\.eta/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-move-bar/);
assert.match(sjx, /dualSparklinePaths/);
assert.match(sjx, /pushRecentSymbol/);
assert.match(sjx, /sessionDual/);
assert.match(sjx, /judgmentFreshness/);
assert.match(sjx, /importance_label/);
assert.match(sjx, /sj-vix-chip/);
assert.match(sjx, /sparkAreaPath/);
assert.match(sjx, /key === 'c'/);
assert.match(sjx, /indexPulseBrief/);
assert.match(sjx, /sj-index-pulse/);
assert.match(sjx, /sj-name/);
assert.match(sjx, /sj-macro-chip/);
assert.match(sjx, /from_open_pct/);
assert.match(sjx, /etaLabel\(quote\.next_regular_open\)/);
const sectors = H.sectorLeadersBrief({
  data: {sector_leaders: [
    {name: '公用事业', change_pct: 0.6, count: 10},
    {name: '通信', change_pct: 0.4, count: 5},
    {name: '科技', change_pct: -0.2, count: 8},
  ]},
}, 2);
assert.equal(sectors.items.length, 2);
assert.equal(sectors.items[0].name, '公用事业');
assert.match(sjx, /sectorLeadersBrief/);
assert.match(sjx, /sj-sector-pulse/);
assert.match(sjx, /pulse\?\.term/);
assert.match(sjx, /key === 'n'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /n 打开舆情/);
assert.match(sjx, /sj-sent-chip/);
assert.match(sjx, /情绪 \{sentiment\.chip_label \|\| sentiment\.label\}/);
assert.match(sjx, /sj-event-chip/);
assert.match(sjx, /pulse\?\.credit/);
assert.match(sjx, /临近 \{upcoming\.items\[0\]\.title/);
assert.equal(H.alphaVsBench(3.8, -1.1), 4.9);
assert.equal(H.alphaVsBench(null, -1.1), null);
assert.match(sjx, /sj-watch-alpha/);
assert.match(sjx, /alphaVsBench/);
assert.match(sjx, /'alpha'/);
assert.match(sjx, /α序/);
assert.match(sjx, /indexPulse\.items\.find/);
assert.match(sjx, /sj-market-more/);
assert.match(sjx, /mp\.judgment\.marketMore/);
assert.match(sjx, /市场对照/);
assert.match(sjx, /benchChange != null \? ` · \$\{benchSymbol\} \$\{pct\(benchChange\)\}`/);
assert.match(sjx, /f 仅异动\{moversOnly \? '·开' : ''\}/);
assert.match(sjx, /sj-hotkey-alpha/);
assert.match(sjx, /α异动\{alphaMovers\.items\.length\}/);
assert.match(sjx, /movers\.items\.map\([\s\S]*alphaVsBench\(m\.change_pct, benchChange\)/);
assert.match(sjx, /sj-watch-near/);
assert.match(sjx, /nearTag/);
assert.match(sjx, /sj-recent[\s\S]*sessionLabel\(raw\.market_clock/);
assert.match(sjx, /sj-recent[\s\S]*近高/);
assert.match(sjx, /sj-recent[\s\S]*gapTag/);
assert.match(sjx, /sj-watch-gap/);
assert.match(sjx, /gapTag/);
assert.match(sjx, /sj-watch-stale/);
assert.match(sjx, /staleAge/);
assert.match(sjx, /α=涨跌−\$\{benchSymbol\}（\$\{pct\(benchChange\)\}）/);
assert.match(sjx, /sj-copy-brief[\s\S]*α\$\{alpha >= 0 \? '\+' : ''\}\$\{alpha\.toFixed\(1\)\} vs \$\{benchSymbol\}/);
assert.match(sjx, /sj-bench-pulse/);
assert.match(sjx, /item\.ticker === benchSymbol \? '·基' : ''/);
assert.match(sjx, /sj-sector-pulse[\s\S]*onOpenTrends/);
assert.match(sjx, /setBenchSymbol\(item\.ticker\)/);
assert.match(sjx, /点击设为 α 基准并进入/);
assert.match(sjx, /sj-alpha-movers[\s\S]*复制 α 异动一行/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /α异动/);
assert.match(sjx, /首次默认收起/);
assert.match(sjx, /复制异动一行/);
assert.match(sjx, /key === 'a'/);
assert.match(sjx, /key === 's'/);
assert.match(sjx, /今天事件/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /a 切换自选排序/);
assert.match(sjx, /benchSymbol/);
assert.match(sjx, /setBenchSymbol\('QQQ'\)/);
assert.match(sjx, /setBenchSymbol\('DIA'\)/);
assert.match(sjx, /setBenchSymbol\('IWM'\)/);
assert.match(sjx, /mp\.judgment\.bench/);
assert.match(sjx, /sj-bench-toggle/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /SPY\/QQQ\/DIA\/IWM/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '量能'"));
assert.match(sjx, /量能 \{vr\.toFixed/);
assert.match(sjx, /sj-copy-brief/);
assert.match(sjx, /复制摘要/);
assert.match(compile('frontend/src/lib/stockJudgment.ts'), /宏观 \$\{regimeZh\}/);
assert.match(compile('frontend/src/lib/stockJudgment.ts'), /样本宽度 \$\{breadthZh\}/);
assert.match(sjx, /key === 'b'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /b 切换相对基准/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-quote-alpha/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /alphaVsBench/);
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /loadRecentSymbols\(\)\.slice\(0,5\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /\.\.\.recent/);
assert.match(sjx, /benchChange/);
assert.match(sjx, /α=涨跌−\$\{benchSymbol\}/);
assert.match(sjx, /moversOnly/);
assert.match(sjx, /仅异动/);
assert.match(sjx, /mp\.judgment\.moversOnly/);
assert.match(sjx, /event\.key === 'f'/);
assert.match(sjx, /f 仅异动/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /f 切换仅异动/);
assert.match(sjx, /sj-watch-session/);
assert.match(sjx, /sessionLabel/);
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css', 'utf8'), /\.sj-watch-session/);
assert.match(sjx, /sj-watch-fromopen/);
assert.match(sjx, /自开/);
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css', 'utf8'), /\.sj-watch-fromopen/);
assert.match(sjx, /ageLabel\(quote\.retrieved_at\)/);
assert.match(sjx, /取得 \$\{ageLabel/);
assert.match(sjx, /sj-bench-chg/);
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css', 'utf8'), /\.sj-bench-chg/);
assert.match(sjx, /仅异动：暂无其他/);
assert.match(sjx, /watchRows\.length\}\/\$\{symbols\.length/);
assert.match(sjx, /sj-recent[\s\S]*quoteChangePct\(quotes\[s\]\)/);
assert.match(sjx, /sj-recent[\s\S]*alphaVsBench\(ch, benchChange\)/);
assert.match(sjx, /event\.key === 'e'/);
assert.match(sjx, /e 日历/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /e 打开大事日历/);
assert.match(sjx, /sj-events-panel/);
assert.match(sjx, /mpScrollChart|scrollIntoView/);
assert.match(sjx, /今天事件 \{eventsToday\.length\}/);
assert.match(sjx, /sj-sent-chip[\s\S]*scrollIntoView/);
assert.match(sjx, /sj-vix-chip[\s\S]*onOpenTrends/);
assert.match(sjx, /setMarketMoreOpen\(true\)/);
assert.match(sjx, /宏观 \{market\.regime_label\}/);
assert.match(sjx, /sj-movers[\s\S]*onSelect\(m\.symbol\)/);
assert.match(sjx, /event\.key === 'r'/);
assert.match(sjx, /r 最近/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /r 循环最近浏览/);
assert.match(sjx, /quote\.name \? `\$\{ticker\} \$\{quote\.name\}`/);
assert.match(sjx, /再点进入 SPY 判断/);
assert.match(sjx, /benchSymbol === 'SPY' \? onSelect\('SPY'\)/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /ageLabel\(got\)/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /st==='stale'/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*alphaVsBench/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*bt-session/);
assert.match(fs.readFileSync('frontend/src/style.css', 'utf8'), /\.bt-session/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*自开/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*fromOpen/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*benchCh/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*bt-near/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*bt-stale/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*btSymbols/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /BottomTicker[\s\S]*α vs \$\{bench\}/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-session/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /sessionLabel/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /自开/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /fromOpen/);
{
  const pw = fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8');
  assert.match(pw, /首页契约：不发起 useApi/);
  const home = pw.match(/export function PersonalHome[\s\S]*?(?=\nexport function |\nfunction [A-Z])/);
  assert.ok(home, 'PersonalHome block');
  assert.doesNotMatch(home[0], /useApi\(/);
}

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /gapPct/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /跳空/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /dayPos/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /近高/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /watchMovers/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-movers/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-mover-link/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /mp\.judgment\.bench/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /benchCh/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /α=涨跌−\$\{bench\}（\$\{bench\}/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /benchCh\.toFixed\(2\)/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /陈\$\{ageLabel\(got\)\}/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-movers[\s\S]*alphaVsBench\(m\.change_pct,benchCh\)/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-movers[\s\S]*复制异动一行/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /watchAlphaMovers/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /homeSymbols/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /homeMoversOnly/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /btMoversOnly/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /mp\.judgment\.moversOnly/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /mp\.judgment\.watchSort/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-alpha-movers/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-alpha-count/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /α异动 \{alphaMovers\.items\.length\}/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-alpha-movers[\s\S]*复制 α 异动一行/);
assert.match(fs.readFileSync('frontend/src/components/homeDashboard.css', 'utf8'), /\.home-movers/);
assert.match(fs.readFileSync('frontend/src/components/homeDashboard.css', 'utf8'), /\.home-mover-link/);
assert.match(sjx, /sj-model-chip/);
assert.match(sjx, /modelRef\.available/);
assert.equal(H.newsSentimentBrief({data: {sentiment: {score: 0.4}, items: []}}).chip_label, '偏正面');
assert.equal(H.newsSentimentBrief({data: {sentiment: {score: -0.4}, items: []}}).chip_label, '偏负面');
assert.match(sjx, /chip_label/);
assert.match(sjx, /当前\{watchSort/);
assert.match(sjx, /a 排序/);
assert.match(sjx, /b 基准\(\{benchSymbol\}\)/);
const dual = H.dualSparklinePaths([100, 110, 105, 120], [100, 102, 101, 103]);
assert.ok(dual.primary.startsWith('M'));
assert.ok(dual.secondary.startsWith('M'));
assert.ok(dual.primaryArea.includes('Z'));
assert.equal(dual.points, 4);
assert.ok(H.sparkAreaPath([100, 110, 105, 120]).includes('Z'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /c 打开行情图/);

const extQuote = H.quoteSnapshot({
  status: 'ok',
  data: {
    price: 100, change_pct: 1, previous_close: 99,
    market_clock: {session: 'closed'},
    regular: {price: 100, change_pct: 1},
    extended: {price: 100.5, change_pct: 0.5, session: 'post'},
  },
});
assert.equal(extQuote.extended_price, 100.5);
assert.equal(extQuote.extended_session_label, '盘后');

const movers = H.watchMovers(['AAA', 'BBB', 'CCC'], {
  AAA: {data: {change_pct: 0.5}},
  BBB: {data: {regular: {change_pct: -3.2}}},
  CCC: {data: {change_pct: 4.1}},
}, 2, 3);
assert.equal(movers.items.length, 2);
assert.equal(movers.items[0].symbol, 'CCC');
assert.equal(movers.items[1].symbol, 'BBB');
assert.equal(H.watchMovers([], {}).items.length, 0);

const alphaMovers = H.watchAlphaMovers(['AAA', 'BBB', 'SPY', 'CCC'], {
  AAA: {data: {change_pct: 0.5}},
  BBB: {data: {regular: {change_pct: -3.2}}},
  SPY: {data: {change_pct: -0.5}},
  CCC: {data: {change_pct: 4.1}},
}, -0.5, 'SPY', 1.5, 3);
assert.equal(alphaMovers.items.length, 2);
assert.equal(alphaMovers.items[0].symbol, 'CCC');
assert.ok(Math.abs(alphaMovers.items[0].alpha - 4.6) < 1e-9);
assert.equal(H.watchAlphaMovers(['AAA'], {}, null, 'SPY').items.length, 0);
assert.match(sjx, /watchAlphaMovers/);
assert.match(sjx, /sj-alpha-movers/);
assert.match(sjx, /sj-alpha-count/);
assert.match(sjx, /sj-alpha-count[\s\S]*setWatchSort\('alpha'\)/);
assert.match(sjx, /benchChange != null \? <small>\{alphaMovers\.note\}/);


assert.ok(Math.abs(H.quoteGapPct({data:{day_open:102,previous_close:100}}) - 2) < 1e-9);
assert.equal(H.quoteGapPct({data:{}}), null);
const gapMovers = H.watchGapMovers(['AAA', 'BBB', 'CCC'], {
  AAA: {data: {day_open: 101, previous_close: 100}},
  BBB: {data: {day_open: 98, previous_close: 100}},
  CCC: {data: {day_open: 100.2, previous_close: 100}},
}, 0.5, 3);
assert.equal(gapMovers.items.length, 2);
assert.equal(gapMovers.items[0].symbol, 'BBB');
assert.ok(Math.abs(gapMovers.items[0].gap_pct - (-2)) < 1e-9);
assert.equal(H.watchGapMovers([], {}).items.length, 0);
assert.match(sjx, /watchGapMovers/);
assert.match(sjx, /aria-label="跳空"/);

const modelRef = H.modelReferenceBrief({
  quick_reports: [{
    ticker: 'AAPL', status: 'completed', model: 'deepseek-v4-pro', finished_at: '2026-10-06T18:32:18Z',
    result: {summary: '线索待核实', stock_impacts: [{ticker: 'AAPL', direction: 'uncertain'}]},
  }],
}, 'AAPL');
assert.equal(modelRef.available, true);
const reportFor = impacts => H.modelReferenceBrief({quick_reports:[{
  ticker:'TSLA',status:'completed',finished_at:new Date(Date.now()-71.75*86400000).toISOString(),
  result:{stock_impacts:impacts}
}]}, 'TSLA');
const other = {ticker:'MSFT',direction:'positive'};
const mismatched = reportFor([other]);
assert.equal(mismatched.direction, null);
assert.ok(mismatched.note.includes(mismatched.age));
assert.match(reportFor([other,{ticker:'tsla',direction:'negative'}]).direction, /偏空/);
assert.match(modelRef.direction || '', /未定|uncertain/i);
assert.ok(modelRef.stale_days == null || modelRef.stale_days > 30);
assert.match(modelRef.note || '', /较旧|回放/);

const main = fs.readFileSync('frontend/src/main.tsx', 'utf8');
assert.match(main, /大事小事 · 市场 · 判断/);
assert.match(main, /\['judgment','个股判断'\]/);
assert.match(main, /更多工具/);
assert.match(main, /StockJudgment/);
assert.match(main, /parseSymbolParam/);
assert.match(main, /searchParams\.set\('symbol'/);
assert.match(main, /加入自选并进入判断/);
assert.match(main, /addStock\(query\)/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('看盘判断 · 大事小事') || /看盘判断 · 大事小事/.test(main));
assert.match(main, /judgment.*symbol\?`\$\{name\} · \$\{symbol\}`/);

const home = fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8');
assert.match(home, /不需要写笔记/);
assert.match(home, /home-quote-card.*focus/);
assert.doesNotMatch(main, /label:'工作流'/);
assert.doesNotMatch(main, /label:'研究与回测'/);
assert.match(main, /Digit1:'judgment'/);

const help = fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8');
assert.match(help, /不需要写笔记/);
assert.match(help, /高级研究辅助与数据能力/);

const workspace = fs.readFileSync('frontend/src/components/StockWorkspace.tsx', 'utf8');
assert.match(workspace, /mp\.pendingChartTab[\s\S]{0,900}return 'price'/);
assert.match(workspace, /更多工具/);


assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页\/底栏同步/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-gap/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-empty/);
assert.match(sjx, /sj-recent[\s\S]*fromOpen/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页 α异动 N 可点/);
assert.match(fs.readFileSync('frontend/src/style.css', 'utf8'), /\.bt-gap/);
assert.match(fs.readFileSync('frontend/src/style.css', 'utf8'), /\.bt-empty/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-movers-only-toggle/);
assert.match(sjx, /sj-copy-brief[\s\S]*from_open_pct/);
assert.match(sjx, /sj-copy-brief[\s\S]*gap_pct/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-sort-toggle/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /btSort==='alpha'\?' · 按α序'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页可点循环排序/);
assert.match(sjx, /sj-hotkey-alpha/);
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css', 'utf8'), /sj-hotkey-alpha/);
assert.match(sjx, /sj-copy-brief[\s\S]*sentiment\?\.score/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-quote-ext/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-ext/);
assert.match(sjx, /sj-watch-ext/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /盘前盘后显示扩展涨跌短标/);
assert.match(sjx, /sj-recent[\s\S]*extTag/);
assert.match(sjx, /sj-copy-brief[\s\S]*extended_session_label/);
assert.match(sjx, /sj-vix-stale/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /仅异动时仍显示/);
assert.match(sjx, /sj-sent-age/);
assert.match(sjx, /sj-sent-chip[\s\S]*observed_at/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-alpha-count[\s\S]*setHomeSort\('alpha'\)/);
assert.match(sjx, /今天事件 \{eventsToday\.length\}[\s\S]*eventsToday\[0\]/);
assert.match(sjx, /sj-copy-brief[\s\S]*upcoming\.items\[0\]/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /情绪芯片显示取得年龄/);
assert.match(sjx, /sj-spark-hit/);
assert.match(sjx, /sj-copy-brief[\s\S]*sessAlpha/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /迷你走势图也可点/);
assert.match(sjx, /sj-spark-hint/);
assert.match(sjx, /sj-copy-brief[\s\S]*a5/);
assert.match(sjx, /sj-copy-brief[\s\S]*breadth_ratio/);
assert.match(sjx, /sj-copy-brief[\s\S]*volume_ratio/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /「复制摘要」可带走/);
assert.match(sjx, /sj-copy-brief[\s\S]*sectors\.items/);
assert.match(sjx, /sj-copy-brief[\s\S]*identity\.available/);
assert.match(sjx, /sj-copy-brief[\s\S]*freshness\.line/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /mp\.judgment\.prefs/);
assert.match(sjx, /mp\.judgment\.prefs/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /setHomeSort\(s==='move'/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /setHomeBench/);
assert.match(sjx, /sj-copy-brief[\s\S]*ma\.label/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /偏好跨面板即时同步/);
assert.match(sjx, /sj-rel-hit/);
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css', 'utf8'), /sj-rel-hit/);
assert.match(sjx, /sj-copy-brief[\s\S]*range_pos/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CHART_STAT_COPY_MID') || fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_TREND_STAT_COPY_MID'));
assert.match(sjx, /量能[\s\S]*onOpenChart/);
assert.match(sjx, /sj-copy-brief[\s\S]*relative\.label/);
assert.match(sjx, /sj-copy-brief[\s\S]*modelRef\.available/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /均线\/量能\/样本高低可点开K线/);
assert.match(sjx, /分时高低/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /mp\.judgment\.tickerPaused/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /底栏暂停会记住/);
assert.match(sjx, /sj-copy-brief[\s\S]*session_high/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-mode/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /相对强弱标签可点开趋势/);
assert.match(sjx, /sj-copy-brief[\s\S]*pulse\?\.vix/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-mode-toggle/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /底栏模式短标可点/);
assert.match(sjx, /sj-event-copy/);
assert.match(sjx, /sj-events-news/);
assert.match(sjx, /sj-sent-spark-hit/);
assert.match(sjx, /sj-tone-copy/);
assert.match(sjx, /sj-market-trends-btn/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /大事小事标题可点复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-upcoming-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日程标题可点开日程/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /eventsToday\[0\] \? \[`大事/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /摘要带走大事标题/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-model-panel/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-event-group-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /模型芯片可定位模型区/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /今天\/更早分组可开新闻|今天\/更早分组可看舆情/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-events-copy-today/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /可一键复制今天大事/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-stat-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /路径涨跌\/量能可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /分时涨跌可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /分时相对\{benchSymbol\}/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-headline-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /今日摘要可点复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-caution-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /注意点可跳大事区/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-identity-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /ETF可复制标的身份/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-freshness-hit/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-bullet-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /依据可单条复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-model-summary-hit/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-model-meta-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /模型摘要\/元信息可复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /分时区间位置可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /event\.key === 'y'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /y 复制摘要/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /底栏可复制扫读/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-event-why-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /事件影响说明可复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-event-confirm-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /待确认点可复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /自开盘\/跳空可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日区间\/距高距低可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /近高近低与昨收高低开可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /近高位<\/button>/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-extended-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /扩展时段可点开K线/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-readiness-hit/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-auto-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /就绪\/自动化说明可复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /期限\/信用可点开趋势/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-recent-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /最近浏览可复制扫读/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-next-open-hit/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-pulse-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /下次开盘可点开日历/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-sector-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /板块强弱可复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-market-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /市场对照可复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /双线说明可点开趋势/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx', 'utf8'), /trend-copy-quote/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx', 'utf8'), /\$\{staleCount\} 陈/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /市场趋势可复制当前行/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-sent-note-hit/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-sent-delta-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /情绪说明\/变化可复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-upcoming-copy/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-watch-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /临近大事\/自选可复制扫读/);
assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx', 'utf8'), /cal-copy-scan/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日历可复制可见日程/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-price-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /报价可复制一行/);
assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx', 'utf8'), /inbox-copy-scan/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /舆情收件箱可复制可见/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-session-hit/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx', 'utf8'), /market-copy-sectors/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /总览可复制行业/);
assert.match(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx', 'utf8'), /陈：显示上次成功快照/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /热力图过期标「陈」/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /更多依据也可单条复制/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-model-note-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /模型说明\/偏旧提醒可复制/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx', 'utf8'), /alerts-copy-rules/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx', 'utf8'), /alerts-copy-inbox/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /提醒规则\/收件箱可复制/);
assert.match(fs.readFileSync('frontend/src/components/FundsFlow.tsx', 'utf8'), /flow-copy-scan/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /资金分布可复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /总览\/行情页过期统一「陈」/);
assert.match(fs.readFileSync('frontend/src/lib/stockJudgment.ts', 'utf8'), /报价陈（过期缓存）/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx', 'utf8'), /market-copy-breadth/);
assert.match(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx', 'utf8'), /陈：保留原观测日/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /总览可复制涨跌分布/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /多周期\/期权\/财务页过期标「陈」/);
assert.match(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx', 'utf8'), /stale:'陈（保留原时间）'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /mp\.help\.open/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /\? 打开指引/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /e\.key==='Escape'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /Esc 关闭/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /help-tips/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /扫读提示与可点路径/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx', 'utf8'), /trend-copy-watch/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /趋势指数卡可复制/);
assert.match(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx', 'utf8'), /参考可读（陈）/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /研究回执过期标「陈」/);
assert.ok(/看舆情核对[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /无事件时可看舆情页/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /显示全部自选/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /仅异动空态可显示全部/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /暂无标题情绪样本/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /无情绪样本可看舆情/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /打开大事日历核对/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /无临近日程可开日历/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /无自选可去搜索/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /分时样本不足' : '分时加载中/);
assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx', 'utf8'), /重置筛选/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx', 'utf8'), /用涨跌幅3%/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /分时\/日线暂无可开K线/);
assert.ok(/顶部搜索代码后即可判断[\s\S]*?<PathCtas extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8')));

assert.match(fs.readFileSync('frontend/src/components/CalendarTimeline.tsx', 'utf8'), /展开已发生/);
assert.match(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx', 'utf8'), /没有匹配的证券[\s\S]*重置筛选/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx', 'utf8'), /options-reset-hit/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx', 'utf8'), /overview-reset-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日历空可展开已发生/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /当前即基准 · 点此切换对照/);
assert.ok(/暂无自选[\s\S]*?<PathCtas extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-watch-stale[\s\S]*点击复制/);
assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx', 'utf8'), /恢复更新/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /当前即基准可切换对照/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /等待分时对照 · 开趋势/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-fresh-copy/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-stale[\s\S]*点击复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页获取时间可复制/);

assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx', 'utf8'), /放宽窗口/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日历空可放宽窗口/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /role="button"[\s\S]*点击复制/);

assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx', 'utf8'), /暂无触发记录/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /提醒收件箱空可填预设/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /报价刷新失败/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /取\{benchSymbol\}脉搏/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /报价失败可开K线/);

assert.match(fs.readFileSync('frontend/src/lib/stockJudgment.ts', 'utf8'), /export function watchGapMovers/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-gaps/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /aria-label="跳空"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /quoteLive/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页\/侧栏可扫跳空/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /跳空\{gapMovers\.items\.length\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /热键行跳空N可复制/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /跳空 \{gapMovers\.items\.length\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页跳空N可复制/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /btGaps/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /底栏跳空N可复制/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /α异动 \$\{alphaMovers\.items\.map/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /跳空 \$\{gapMovers\.items\.map/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /摘要可带走α异动与跳空/);

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx', 'utf8'), /news-widen-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /新闻空可放宽窗口/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /·跳\{gapMovers\.items\.length\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /自选标题·跳N切首票/);

assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx', 'utf8'), /qr-reset-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /回测空可清除筛选/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /history1m\.data && !history1m\.error && !bench1m\.error && history1m\.data\.status !== 'stale'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /对照等待不抢加载/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /下方另有跳空扫读/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /异动空可看跳空/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /下方另有跳空扫读/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页异动空可看跳空/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /quoteGapPct/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /列表扫读含跳空/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /quoteGapPct\(q\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /底栏扫读含跳空/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /quoteGapPct\(quotes\[sym\]\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /最近浏览扫读含跳空/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /自选列表扫读含跳空/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-watch-copy[\s\S]*quoteGapPct/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /gapBit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /报价复制含跳空/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /跳空公式有单测/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /含跳空若有/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-gaps[\s\S]*home-scan-copy/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页跳空紧挨异动/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-gaps[\s\S]*<small>跳空 /);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页跳空条有标签/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /自选异动[\s\S]*home-strip-label[\s\S]*<small>异动/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /α异动[\s\S]*<small>α异动 /);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页异动α条有标签/);

assert.match(fs.readFileSync('frontend/src/components/homeDashboard.css', 'utf8'), /home-movers>small/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页扫读标签次要色/);

assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css', 'utf8'), /sj-alpha-movers small/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /侧栏扫读标签次要色/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-movers[\s\S]*sj-strip-label[\s\S]*异动/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /侧栏异动条有标签/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-strip-label[\s\S]*异动\{moversOnly/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-strip-label[\s\S]*α异动/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-strip-label[\s\S]*切到首只跳空票/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-strip-label[\s\S]*异动\{homeMoversOnly/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-strip-label[\s\S]*切到 α 序/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-strip-label[\s\S]*切到首只跳空票/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /扫读条标签可点切筛选/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /event\.key === 'g'/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /切到首只跳空票（热键 g 循环）/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), / · g 跳空/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-gap-count[\s\S]*切到首只跳空票/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /g 循环跳空/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /event\.key === 'x'/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /循环α异动票（热键 x）/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /bt-gap-count/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /x 循环α异动/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /循环最近浏览（热键 r）/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /aria-label=\{moversOnly \? '关闭仅异动'/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /moversOnly \? <>\{' '\}<button[\s\S]*显示全部/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /clipboard\.writeText\(`\$\{ticker\} \$\{quote\.session_label\}`\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /最近标签可循环/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /点击复制α并切到 α 序 · Shift仅复制 · 热键 x 循环/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /取脉搏/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /开趋势核对/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-gap-count[\s\S]*Shift/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /home-alpha-count[\s\S]*Shift/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /开趋势/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_CHECK_SRC_HINT'));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /本票α/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-stock-alpha/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /本票α可复制/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页休市会话开日历/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /分时样本不足[^\n]+打开K线/);
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /mp\.desk\.expandMarket/);
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /session-badge-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /顶栏日期展开市场背景/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /复制自选代码列表/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /自选数量可复制代码/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_PLAIN'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_EARLIER_HDR'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CHART_EXTENDED_TITLE'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /今天\/更早标题可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('打开大事日历台核对临近日程') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_NEAR_TITLE'));
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /qh-stale-hit/);
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /qh-missing-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /临近大事计数开日历/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-watch-session-hit/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /自选较少/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /自选过少提示去搜索/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-sent-meter-hit/);
assert.ok(/Shift[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(/Shift[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /情绪条可复制/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /sj-bench-chg[\s\S]*点击复制/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_SCAN_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /自选行Shift复制扫读/);

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_HOME_ENTER_JUDGMENT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /首页卡片Shift复制扫读/);

assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(!fs.readFileSync('frontend/src/components/MarketTrends.tsx', 'utf8').includes('回判断看路径'));
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx', 'utf8'), /陈 · .*不可用/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /趋势页空态可回判断/);

assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日历空态可回判断/);

assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(/extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(/extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/DataSource.tsx','utf8').includes('<PathCtas'));
assert.ok(/extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(/extras=\{\['inbox'\]\}/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));
assert.ok(/extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8'))||fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8').includes("extras={['trends']}"));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /aria-label=\{\`\$\{health\.stale\} 陈/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /打开舆情收件箱/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /hideChart/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /afterJudgment/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /extrasOnly/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /stopProp/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /onAfterJudgment/);
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /chartPrimary/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /热力图空态可回判断/);

assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /wordmark-hit/);
assert.match(fs.readFileSync('frontend/src/main.tsx', 'utf8'), /footer-judgment-hit/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /字标回自选首页/);

assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /期权空态可回判断/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /!connected &&/);
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /新闻情报空态可回判断/);

assert.ok(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /资金流空态可回判断/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /底栏关闭时有提示/);

assert.ok(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /量化研究空态可回判断/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /期权布局有回看盘提示/);

assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('<PathCtas'));

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /本地工作流空态可回判断/);

assert.ok(/暂无策略证据[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /策略证据空态可回判断/);

assert.ok(/暂无可用策略数据[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx', 'utf8'), /宽阅读偏长文/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /股票策略空态可回判断/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /宽阅读布局有回看盘提示/);

assert.match(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx', 'utf8'), /开K线/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /多周期无K可开图/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx', 'utf8'), /复制区间/);
assert.ok(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx', 'utf8'), /日内区间可复制/);

assert.doesNotMatch(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /detail:\{tab:/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /typeof d==='string'/);
assert.match(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8'), /detail:'inbox'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /desk\.tab 兼容/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /可选图表笔记（默认不用）/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /图表笔记默认收起/);
assert.ok(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8').includes('<PathCtas'));

assert.match(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8'), /复制事件扫读/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '量能'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /事件详情可复制扫读/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '近高位'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '近低位'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /近高近低跳空可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/OptionsChart.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '自开盘'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期权图空态可回判断/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '日区间'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '距高'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '距低'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /日区间距高距低可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '昨收'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '日高'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '日低'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '开盘'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /OHLC可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '分时α'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '分时区间'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /分时α与区间可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '1日α'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '相对强弱'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '均线位置'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_RANGE_HL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /相对强弱均线样本可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '近1日'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '近5日'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '近20日'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_5D_ALPHA_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /路径涨跌与5日α可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '路径量能'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '双线说明'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /路径量能与双线可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '分时高低'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /分时高低可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '分时双线'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /分时双线可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '等待说明'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /分时等待说明可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '日线等待说明'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /日线等待说明可Shift复制/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Shift切换对照/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /当前基准说明可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_SPARK_TITLE}'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /迷你走势可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_SENTIMENT'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /情绪轨迹可Shift复制/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /指数脉搏可Shift复制/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /VIX \$\{vix\.value/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /信用 \$\{credit\.value/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /VIX与信用可Shift复制/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /clipboard\.writeText\(`期限/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期限结构可Shift复制/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /clipboard\.writeText\(`\$\{ticker\} \$\{quote\.session_label\}`\)/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /分时 \$\{pct\(ch\)\}/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /宏观 \$\{market\.regime_label\}/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /宽度 \$\{market\.breadth_tone_label\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /单板块可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_TREND_OPEN_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '依据'"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /宏观依据可Shift复制/);
assert.ok(/报价[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /模型 \$\{modelRef\.direction/);
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_ALT_PRICE_SCROLL_MID'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /首页异动条可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /trend-quote-card[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /trend-index-list[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /趋势指数卡可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /market-sector-list[\s\S]*?shiftKey/);
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /总览行业\/排行可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/CalendarTimeline.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /资金净流入可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /提醒记录可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期权观察\/排行与事件标题可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8'), /复制曲线扫读一行/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /国债期限\/利差可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /量化run可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /财务单元格\/工作流记录可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8'), /复制当前对照扫读/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /策略证据\/TV对照可复制/);
assert.ok(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /策略回放结论可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TREND_CLICK_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /宽度条可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8'), /复制费用扫读/);
assert.ok(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /本机费用\/用量可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/ResearchPreflight.tsx','utf8'), /复制准备扫读/);
assert.ok(fs.readFileSync('frontend/src/components/ResearchPreflight.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /研究准备可复制/);
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL')||fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_EVENT_LOC'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /图表事件可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期权异动\/情景可Shift复制/);
assert.ok(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /财务研究预览可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8'), /options-analysis-stats[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期权分析统计可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /订阅预览标题可Shift复制/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /trend-map-marker[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /趋势地图点可Shift复制/);
assert.ok(/正在读取官方日度曲线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(/暂无可展示的最终回答[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/尚无可展示的资金曲线[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/尚无该股新闻深研报告[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/ResearchPreflight.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /回判断/);
assert.ok(fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /Shift\+点击复制/);
assert.ok(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8').includes('<PathCtas'));
assert.ok(/Pulse\ 读取失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/TaskTrust.tsx','utf8').includes('<PathCtas'));
assert.ok(/正在读取标准化财务参考[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/DataSource.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/DataSource.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/SubscriptionTools.tsx','utf8').includes('<PathCtas'));
assert.ok(/不生成虚假排名[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));

assert.ok(fs.readFileSync('frontend/src/components/StockChart.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(/正在读取 TradingView 对照K线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MTFReplaySlider.tsx','utf8').includes('SOFT_SHIFT_COPY_'));

assert.ok(fs.readFileSync('frontend/src/components/StockChart.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(/指标计算暂不可用[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_PLAIN'));

assert.ok(fs.readFileSync('frontend/src/components/StockChart.tsx','utf8').includes('SOFT_SHIFT_COPY_'));

assert.ok(fs.readFileSync('frontend/src/components/InfoHint.tsx','utf8').includes('SOFT_SHIFT_COPY_'));

assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(/正在加载官方曲线面板[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(/正在载入当前股票策略[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8')));
assert.ok(/加载中…[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8')));
assert.ok(/正在读取所选 run 的资金曲线[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/正在载入观察记录[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8')));
assert.ok(/正在加载资金流图表[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /正在同步近期事件/);
assert.ok(/正在读取这只股票已保存的解读[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(/载入完成后更新[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(/已完成K线不足[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(/事件读取失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /status==='stale'\?'陈（保留原成功时点）'/);
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /陈（保留原时间） · 样本快照过期/);
assert.match(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8'), /陈（保留原时间） · 缓存行情已过期/);
assert.ok(/回执没有可用观测日[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /点击复制这条依据 · Shift 亦可/);

assert.ok(fs.readFileSync('frontend/src/components/TaskTrust.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/TaskTrust.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(/展开后才请求本机只读扫描[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8')));
assert.ok(/options-chart-empty[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsChart.tsx','utf8')));

assert.ok(/缺失金额显示[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8')));
assert.ok(/正在读取本机记录[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8')));
assert.ok(/用量记录读取失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8'), /stale:'陈（保留原时间）'/);
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes("ok:'抓取成功'"));
assert.ok(/日历刷新失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /health\.stale\} 陈/);
assert.ok(/陈（过期）[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('SOFT_SHIFT_COPY_'));

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /顶栏报价健康「陈」可点/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /顶栏陈可展开市场背景/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /看舆情设日额/);
assert.ok(/automation[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('正在加载页面…<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /回判断/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /limitations\.map[\s\S]*?打开费用控制/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('onAfterJudgment'));
assert.ok(/尚未设置日金额[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8')));
assert.ok(/日金额为 0[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /重新连接中 · 回判断/);
assert.ok(/抓取时间不能代替成交时间[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN')||fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/TradeReplay.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(/已保存报告不属于当前股票[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('SOFT_SHIFT_COPY_STATUS_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8').includes("extras={['inbox']}"));
assert.ok(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));

assert.ok(/options-delay[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(/暂无走势[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(/官方日度曲线当前不可用[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(/暂无有效K线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(/不会回退为当前行情[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(/刷新失败，保留当前阅读列表[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(/目录读取失败[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8')));
assert.ok(/观察暂停[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8')));
assert.ok(/正在载入事件材料[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /暂无临近日程/);
assert.ok(/暂时保留上次K线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));

assert.ok(/无法计算情景[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8')));
assert.ok(/notice&&[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8'), /无法核实的保守计费记录[\s\S]*?看舆情设日额/);
assert.ok(/暂无规则[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(/暂无触发记录[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(/statusLine[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(/暂无该平台的任务或项目[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /暂无新行情[\s\S]*?SoftJudgmentBtn/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /重试监测同步[\s\S]*?SoftJudgmentBtn/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('回判断'));
assert.ok(!fs.readFileSync('frontend/src/main.tsx','utf8').includes('{false&&<'));
assert.ok(!fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('行业证券图 <button'));
assert.ok(/basis\.state==='empty'[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/策略数据刷新失败[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /正在获取指标[\s\S]*?<PathCtas/);
assert.match(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8'), /INTERVALS\.map[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8'), /onKeyDown=\{async e=\>\{[\s\S]*?shiftKey/);
assert.ok(/terminalText\(quickHandoff\.status\)[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/OptionsChart.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_BT_STATUS'));
assert.ok(/复制指数卡[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));

assert.ok(/复制可见[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /更多工具[\s\S]*?回判断/);
assert.ok(/标普板块 ETF[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(/复制可见[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/复制行业[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));

assert.ok(/刷新记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/策略证据[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8')));
assert.ok(/个股行情[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(/提醒与待处理记录[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));

assert.ok(/全平台任务与项目[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8')));
assert.ok(/联合工作台[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/本机服务在线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8')));
assert.ok(/标准化财务参考[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8')));

assert.ok(/当日舆情雷达[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/多周期研究[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(/subject\.heading[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /工具出口[\s\S]*?回判断[\s\S]*?TradingView/);

assert.ok(/研究报告目录与版本[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(/查看原始行情[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').includes('<PathCtas'));
assert.ok(/周K[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /周K[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /options-mode-[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /未加入自选[\s\S]*?回判断/);
assert.ok(/本地成本回测[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8')));

assert.ok(fs.readFileSync('frontend/src/components/MTFReplaySlider.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /stock-header-metrics[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /看舆情[\s\S]*?回判断/);

assert.ok(/板块行情热力图[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8')));
assert.ok(/WorkspaceSettings[\s\S]{0,2800}?工作台设置[\s\S]{0,4000}?onAfterJudgment/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));

assert.ok(/异动筛选[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/ResearchPreflight.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /回判断/);

assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/TradeReplay.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /marketActive[\s\S]*?你当前在「市场」[\s\S]*?回判断/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /个股期权[\s\S]*?回判断/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /当日舆情[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /市场区、个股图与自选首页提示条/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /shiftKey[\s\S]{0,120}?催化日历/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /图表周期[\s\S]*?shiftKey[\s\S]*?回判断/);

assert.ok(/载入事件与报告[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(/载入多周期研究[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(/载入K线路图[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));

assert.ok(/载入高级工具[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(/等待 TradingView 回执[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8')));
assert.ok(/正在读取两个周期的历史数据[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /均线 ·a[\s\S]{0,80}?shiftKey|shiftKey[\s\S]{0,200}?均线 ·a/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /深度解析[\s\S]*?shiftKey|shiftKey[\s\S]{0,120}?深度解析/);

assert.ok(/已隐藏他股日程[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/影响评估进度读取暂时失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8')));
assert.ok(/membershipNotice[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(/重试底图[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(/报告正在生成[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));

assert.ok(/快析进度读取暂时失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/recoveryNotice[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/表单参数已更改[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8')));
assert.ok(/已有任务进行中[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(/定位事件[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8'), /经济与财报日历[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?经济与财报日历/);
assert.match(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8'), /本地成本回测[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?本地成本回测/);
assert.match(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8'), /板块行情热力图[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/TradeReplay.tsx','utf8'), /历史成交与净值联动[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8'), /研究报告目录与版本[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8'), /数据能力与权限[\s\S]*?shiftKey/);

assert.ok(/显式陈数据[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8')));
assert.ok(/notice&&[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /均线开关/);
assert.ok(/notice&&[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/refreshError[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));

assert.ok(/目录读取失败[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/选择 2–3 个实验[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /下一步研究准备[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /回测实验目录[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /MiroFish · 情景推演[\s\S]*?shiftKey|shiftKey[\s\S]{0,200}?MiroFish/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /保存布局[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8'), /官方日度平价收益率曲线[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /真实执行验收[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /个股期权[\s\S]*?shiftKey|shiftKey[\s\S]{0,120}?个股期权/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /自选 \$\{health\.stale\} 陈|health\.stale\} 陈[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /notice&&[\s\S]*?shiftKey[\s\S]*?SoftJudgmentBtn/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /overviewActive[\s\S]*?个股图[\s\S]*?回判断/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /主导航\/二级导航/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /health\.missing[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /MarketPilot · 大事小事/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /overviewActive[\s\S]*?个股图[\s\S]*?回判断/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /footer-judgment-hit[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /stock-chart-caption[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /homeActive[\s\S]*?自选首页[\s\S]*?回判断/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /市场背景：收起|市场背景：展开/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /期货\/货币：显示|期货\/货币：隐藏/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /个股更多工具：展开|个股更多工具：收起/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /source_note&&[\s\S]*?回判断/);
assert.ok(/fetchedQuote\.notice&&[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));

assert.ok(/overview\.error&&[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /全球指数 · \$\{label\}/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /美股排行 · \$\{name\}/);

assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8'), /自选舆情收件箱[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /提醒与待处理记录[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /当日舆情雷达[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?当日舆情雷达/);

assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /联合工作台[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /自选首页提示条/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /复制周期/);
assert.match(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8'), /所有日期待核记录[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8'), /材料核对快照[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8'), /热力图 · \$\{line\}/);

assert.match(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8'), /标准化财务参考[\s\S]*?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8'), /shiftKey[\s\S]{0,2800}?研究辅助（Pulse|dc-toggle/);
assert.ok(/只读研究建议[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /optimized-page-title[\s\S]*?shiftKey/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /回到判断[\s\S]*?shiftKey|shiftKey[\s\S]{0,120}?回到判断/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /工作台设置[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?工作台设置/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /复制布局/);
assert.ok(/期权布局偏表格[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8'), /分组与名称查找[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?分组与名称查找/);
assert.ok(/底栏跳空\/α扫读不可见[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8'), /全平台任务与项目[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?全平台任务与项目/);

assert.match(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8'), /策略证据[\s\S]*?shiftKey|shiftKey[\s\S]{0,180}?策略证据/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /合约详情[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?合约详情/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /原生推演工作流[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?原生推演工作流/);
assert.match(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8'), /策略回放[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?策略回放/);
assert.match(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8'), /多周期研究[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?多周期研究/);
assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /报价详情[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?报价详情/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /工作站使用指引[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?工作站使用指引/);

assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /行业表现[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?行业表现/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /股票排行[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?股票排行/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /自选切换[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?自选切换/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /走势参考[\s\S]*?shiftKey|shiftKey[\s\S]{0,200}?走势参考/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /模型涨跌参考[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?模型涨跌参考/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /观察标的[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?观察标的/);
assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /Vibe 回测资料库[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?Vibe 回测资料库/);
assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /技术快照[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?技术快照/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /自选[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?自选/);
assert.ok(/官方源没有返回可用收益率[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /新建 Jev 工作流[\s\S]*?shiftKey|shiftKey[\s\S]{0,180}?新建 Jev/);
assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /新闻与事件[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?新闻与事件/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /样本涨跌分布[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?样本涨跌分布/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /美股 \/ ETF[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?美股 \/ ETF/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /options-identity[\s\S]{0,3500}?shiftKey/);

assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /全球市场脉动[\s\S]*?shiftKey|shiftKey[\s\S]{0,220}?全球市场脉动/);
assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /current\?\.label\|\|selected[\s\S]*?shiftKey|shiftKey[\s\S]{0,200}?current\?\.label/);
assert.match(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8'), /subject\.heading[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?subject\.heading/);

assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /\{label\}[\s\S]{0,80}?shiftKey|shiftKey[\s\S]{0,120}?\{label\}/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /current\.name[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?current\.name/);
assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /Vibe · 历史 run[\s\S]*?shiftKey|shiftKey[\s\S]{0,220}?Vibe · 历史 run/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /临近大事[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?临近大事/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /持续监测设置[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?持续监测设置/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /自选同窗口统计[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?自选同窗口统计/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /合约排行[\s\S]*?shiftKey|shiftKey[\s\S]{0,3500}?合约排行/);

assert.match(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8'), /成交量分布[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?成交量分布/);
assert.match(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8'), /波动率微笑[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?波动率微笑/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /已保存规则[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?已保存规则/);
assert.match(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8'), /资金分布[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?资金分布/);

assert.match(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8'), /异动筛选[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?异动筛选/);
assert.match(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8'), /TradingView 对照[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?TradingView 对照/);
assert.ok(/stock-understanding-empty[\s\S]{0,2800}最近 7 天没有可用的近期材料[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(/暂无规则[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /α 需自选含|α需自选含/);

assert.match(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8'), /免费财务参考核对[\s\S]*?shiftKey|shiftKey[\s\S]{0,220}?免费财务参考核对/);
assert.ok(/暂无触发记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /触发收件箱[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?触发收件箱/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /α 需自选含该基准报价/);
assert.match(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8'), /periods\[f\?\.interval\][\s\S]*?shiftKey|shiftKey[\s\S]{0,200}?periods\[f/);
assert.match(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8'), /\{title\}[\s\S]{0,2800}?shiftKey|shiftKey[\s\S]{0,2800}?\{title\}/);
assert.match(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8'), /names\[s\.strategy\][\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?names\[s\.strategy\]/);

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /最近快速解析[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?最近快速解析/);
assert.match(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8'), /row\.label[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?row\.label/);
assert.ok(/当前窗口暂无匹配条目[\s\S]{0,2800}?<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/暂无有效K线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8'), /e\.title[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?e\.title/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /onClick=\{async\(ev\)=>\{if\(!ev\.shiftKey\)[\s\S]{0,2800}?e\.title/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /steps\[step\]\[0\][\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?steps\[step\]/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /onAdd\(benchSymbol\)[\s\S]{0,200}?α 需自选含|α 需自选含[\s\S]{0,200}?onAdd\(benchSymbol\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mp\.softnote\.dismissed/);
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /不再提示/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /!softDismissed/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /恢复判断提示/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /mp\.softnote\.dismissed/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mp\.softnote\.reset/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /不再提示/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /更多依据[\s\S]{0,120}?shiftKey|shiftKey[\s\S]{0,80}?更多依据/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreSoftText[\s\S]{0,80}?shiftKey|shiftKey[\s\S]{0,120}?moreSoftText|你当前在「更多工具」/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('你当前在「自选首页」') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_HOME'));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /s\.id==='focus'\?'judgment'/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /layout==='options'\?'options':'judgment'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /看盘判断」默认进个股判断/);

assert.doesNotMatch(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /正在同步近期事件[\s\S]{0,2800}?回判断/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /正在同步近期事件/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /请输入美股代码[\s\S]{0,160}?#main-field-1/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /id:'focus'[\s\S]{0,80}?\['judgment','个股判断'\]/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /toneLabel/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /quotePending/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /同步中/);
assert.match(fs.readFileSync('frontend/src/lib/stockJudgment.ts','utf8'), /报价同步中或暂不可用/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /二级导航以个股判断为首/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /\$\{toneLabel\}/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /连接在线 · 暂无新行情[\s\S]*?shiftKey|shiftKey[\s\S]{0,2800}?连接在线 · 暂无新行情/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /推送连接正常[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?推送连接正常/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /soft-judgment-note/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /更多注意[\s\S]{0,120}?shiftKey|shiftKey[\s\S]{0,80}?更多注意/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /detail:'alerts'/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /打开价格提醒/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /走势参考仅供研究 · 涨绿跌红[\s\S]*?shiftKey|shiftKey[\s\S]{0,160}?走势参考仅供研究/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /自选较少[\s\S]{0,40}?上限 20/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /key === 'p'[\s\S]{0,900}?alerts/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /热键 p/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /p 提醒/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /同步中/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /sj-ticker-copy[\s\S]{0,900}?shiftKey/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_SCAN_ROW_TAIL'));

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /判断页代码 Shift\+点击复制扫读行/);

assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_JUDGMENT_TITLE}'));
assert.doesNotMatch(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8'), /className="ghost" onClick=\{goJudgment\}>回判断/);
assert.ok(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('onAfterJudgment'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SJ_DESK_TRENDS_SHORT_TITLE}'));
assert.ok(/title=\{SJ_DESK_CALENDAR_TITLE\}[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /报价同步中 · 点击仍可复制当前摘要/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /点击复制新鲜度说明/);

assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note[\s\S]{0,120}?border-left/);

assert.match(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8'), /title="关闭事件详情（Esc）"/);
assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8'), /title="保存日程备注"/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="返回期权合约列表"/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="保存价格提醒规则"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="保存新闻监测设置"/);

assert.match(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8'), /title="提交趋势回测任务"/);
assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /title="基于当前证据提问/);

assert.match(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8'), /title="可能消耗模型额度"/);

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="深度解析可能计费"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="保存摘录到本机草稿，不调用模型"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="快析可能计费/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /title="重新载入当前前端版本"/);
assert.ok(/title="打开策略研究配置"[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /title="仅启动本机已配置服务，不远程部署"/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /title="提交本机模拟工作流，不实盘下单"/);
assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /title="会消耗现有模型额度；提交后可切换页面"/);

assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('title={SOFT_DESK_HEATMAP_TITLE}') && fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('SOFT_DESK_HEATMAP_LABEL'));
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /title="清除行业筛选，显示全部样本"/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /title=\{`切换到正股 \$\{identity\.underlying\}`\}/);
assert.ok(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').includes('<PathCtas'));

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="触发本机采集；不自动计费"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="编辑本机来源与关键词"/);
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="保存本机监测偏好"/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="回到个股判断看行情"/);

assert.match(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8'), /title=\{`切换资金周期：\$\{label\}`\}/);
assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /title="清空已选回测比较"/);
assert.match(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8'), /title="再加载 6 个报告期"/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /title="关闭工作台设置（Esc）"/);
assert.match(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8'), /title="展开或收起数据能力说明"/);
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="停止当前快析任务"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="重新读取已有报告，不新建任务"/);

assert.match(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8'), /title="关闭数据能力面板（Esc）"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="仅核对材料覆盖，不调用模型"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="从公开PDF提取摘录，不调用模型"/);
assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8'), /title="手动补充本机发布值，不自动抓取"/);
assert.match(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8'), /title="定位到该报告对应图表"/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /资金页数据不可用时可开K线/);

assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /title="打开价格提醒（热键 p）[^"]*"/);
assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /title="打开深度研究（可能计费）"/);
assert.ok(/title=\{SJ_DESK_CALENDAR_TITLE\}[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /title="切换到策略回测模式（不实盘）"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="切换到当日舆情雷达视图"/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /title="展开或收起使用指引（热键 \?）"/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /title="重试本机监测同步"/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /title="加入自选并进入个股判断"/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreSoftByTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /你当前在「舆情收件箱」/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /\{moreSoftText\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /更多工具页会按子页提示回到判断/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /title="关闭当前 soft 提示条（Esc；面板\/监测同步优先时不抢；也可 \? 指引恢复；收束 Shift\+q）"/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="关闭期权合约详情（Esc）"/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /title="管理本机自选列表"/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note\{[^}]*border-left:3px solid #4a7fa0/);

assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8'), /title="删除本机自选分组"/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="查看 Call 合约详情"/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="查看 Put 合约详情"/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /title="加入或移出自选"/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /title="上移自选顺序"/);

assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8'), /title="暂停或恢复情报列表刷新"|title="暂停本页情报列表自动刷新"/);
assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8'), /title="复制当前可见情报扫读一行"/);

assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8'), /title=\{`打开 \$\{s\} 判断`\}/);
assert.match(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8'), /title="加载刚到达的新情报"/);

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));

assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="填入涨跌幅 3% 提醒模板"/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="标记本机提醒已读"/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /导航悬停显示分区名/);

assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="试算条件是否满足，不创建通知"/);
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="启用或暂停本机提醒规则"/);
assert.ok(/报价[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /\/报价\|同步\|陈\|价格侧\/\.test\(line\)/);
assert.equal((fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').match(/报价\/同步类点开K线/g)||[]).length, 2);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="刷新期权链数据（只读）"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /title="加入本机自选"/);
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /title="停止当前研究任务"/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /注意点里报价\/同步类一点开K线/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /title="暂停本机模拟工作流"/);

assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /title="填入研究问题模板"/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /title="复制到剪贴板"/);
assert.match(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8'), /title=\{`切换报告期 \$\{key\}`\}/);

assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /title="重新扫描回测目录"/);
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /title="重试本机模拟工作流"/);
assert.match(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8'), /title="分析该事件影响（可能计费/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /quotePending /);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /语气为「同步中」时可先开K线/);

assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css','utf8'), /\.sj-tone-同步中 \{ color: #4a7fa0; font-style: italic; \}/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /quotePending /);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /marketSoftByTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /你当前在「市场趋势」/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /你当前在「大事日历台」/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /\{marketSoftText\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /市场区分趋势\/日历\/总览/);

assert.ok(/暂无近期事件[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /自选较少[\s\S]{0,900}title=\{`加入基准 \$\{benchSymbol\} 以便算 α`\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /自选较少时可一键加基准以便算 α/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /暂无标题情绪样本/);
(() => {
  const main = fs.readFileSync('frontend/src/main.tsx','utf8');
  const moreTabs = [...main.matchAll(/\['(\w+)','[^']+'\]/g)].map(m=>m[1]);
  // from more section only - approximate: ensure keys in moreSoftByTab exist for known more tabs
  for (const key of ['inbox','alerts','options','research','heatmap','experiments','tasks','dexter','vibe','jev','mirofish']) {
    assert.match(main, new RegExp(key + ":'你当前在"));
  }
  for (const key of ['trends','calendar','market']) {
    assert.match(main, new RegExp(key + ":'你当前在"));
  }
})();

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /暂无板块强弱样本/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /暂无指数脉搏/);

assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /无指数脉搏时可开趋势/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /title="展开还需确认的缺口"/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="展开添加公开材料（不自动调用模型）"/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /title="展开扫读习惯说明"/);
assert.match(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8'), /title="展开资金分档与口径说明"/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /title="展开或收起「降噪、开关与静默时段」"/);
assert.match(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8'), /title="展开市场快照来源说明"/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /title="展开或收起市场对照"/);
assert.match(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8'), /title="展开存储与归档状态"/);
assert.match(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8'), /title="展开成本与仓位假设"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /title="展开或收起模型涨跌参考"/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(/仅异动：暂无 \|涨跌\|≥2% 自选[\s\S]*?<PathCtas extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /homeActive&&!softDismissed[\s\S]{0,8000}showSearch/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={SOFT_DESK_SEARCH_TITLE}'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /homeActive&&!softDismissed[\s\S]{0,8000}\{softChartLabel\}/);
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(/前收非正[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="仅显示中间价与希腊值列"/);
assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /title="滚动到近平值行权价"/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftNewsBtn'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /打开当日舆情（热键 n）/);
assert.ok(/今日自选暂无 [\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /今日自选暂无 \|α\|≥1\.5%[\s\S]{0,2800}加 \{benchSymbol\}/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /const marketSoftCta=/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title={marketSoftCta.title}'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /const moreSoftCta=/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('moreSoftUsesChart?<SoftChartPathBtn') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('title={moreSoftCta.title}'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /自选暂无跳空时可开趋势核对隔夜/);
assert.ok(/暂无规则[\s\S]*?<PathCtas extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_DESK_SEARCH_TITLE}'));
assert.ok(/暂无触发记录[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(/没有匹配的证券[\s\S]*?<PathCtas hideChart extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_DESK_SEARCH_TITLE}'));
assert.ok(/没有滑点或数据版本时[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(!/用涨跌幅3%[\s\S]{0,8000}sj-linkish[\s\S]{0,8000}回判断/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['search']}"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_GAP_EMPTY'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_ALPHA_EMPTY'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_RECENT_EMPTY'));
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /title="关闭宏观影响面板（Esc）"/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /跳空\/α\/最近空态可 Shift\+点击复制/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /tab==='options'\|\|tab==='vibe'\|\|tab==='experiments'/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_WATCH_FEW'));
assert.ok(/这些消息尚未独立核实[\s\S]{0,2800}<PathCtas hideChart extras=\{\['inbox'\]\}/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_INBOX_TITLE}'));
assert.ok(/事件材料刷新失败[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(/事件材料与当前股票不一致[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.match(sjx, /<details className="sj-keys"><summary>快捷键<\/summary><small className="sj-hotkeys">/);
assert.equal((sjx.match(/>u 标题<\/button>/g) || []).length, 1);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /source-note sj-hotkeys-hint/);
assert.ok(!/<p className="source-note">\s*\{symbols\.length > 0 && gapMovers/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(/复制可见[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_TRENDS_TITLE}'));
assert.ok(/extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /日历工具条可开趋势/);
assert.ok(/market-snapshot-head[\s\S]*?<PathCtas extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('<PathCtas'));
assert.ok(/当前范围没有匹配记录[\s\S]*?<PathCtas extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /工作台设置可恢复判断提示/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_HOTKEY_HINT'));
assert.ok(/暂无策略证据[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8')));
assert.ok(/signals\.error[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8')));
assert.ok(/暂无工作流[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8')));
assert.ok(/没有可读取的 Vibe 回测记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/当前筛选没有结果[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/正在读取已有回测记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/正在读取所选 run[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/最近有效快照[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(/未返回可用财务期间[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(/<PathCtas extras=\{\['trends', 'inbox'\]\} hideChart afterJudgment/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_TRENDS_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_INBOX_TITLE}'));
assert.ok(/尚未设置日金额[\s\S]{0,2800}<PathCtas[^>]*extras=\{\['inbox'\]\}/.test(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_INBOX_TITLE}'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /行情图 soft 可开K线或看舆情/);
assert.ok(/暂无自选股票[\s\S]*?<PathCtas extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(/暂无自选[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note button\.ghost\+\.ghost/);
assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /title="打开本机日金额控制（设置后才允许收费模型）"/);
assert.ok(/固定行权价的可得IV[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8')));
assert.ok(/展示真实IV快照[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(!/detail:'chart'/.test(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8')));
assert.ok(/暂无走势[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(/pending\.shown===0[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /title="刷新本机服务状态（不启动推演）"/);
assert.ok(/treasury-note[\s\S]*?<PathCtas hideChart extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /title="清除搜索与筛选条件"/);
assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /title="导出已选实验对照 JSON（本机文件）"/);
assert.match(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8'), /切换年度财务参考 FY/);

assert.match(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8'), /title="下载事件证据 JSON（本机）"/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8'), /保存本机日金额（非平台余额）/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /趋势迷你图无效可回判断/);
assert.ok(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8').includes("extras={['trends']}"));
assert.ok(/本次未返回可显示的期间行[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8')));
assert.ok(/官方源没有返回可用收益率[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8'), /title="打开或关闭时间轴光标核对"/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8'), /title="重新读取本事件标记（不重新计费采集）"/);
assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8'), /title="在图表工作台定位该日程"/);
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8'), /切换个股资料/);
assert.ok(/尚未完成真实金融验收[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8')));
assert.ok(/尚未完成样本外验证[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/新闻状态读取失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['search']}"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['search']}"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /α\/跳空空态可去搜索/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note\{[\s\S]{0,220}position:sticky/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note\{[\s\S]{0,220}position:sticky/);
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(/读取结果…[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/读取结果…[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('label:SOFT_DESK_HEATMAP_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_DESK_HEATMAP_LABEL = '开热力'"));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /tab==='research'\|\|tab==='tasks'/);
assert.ok(/run 未提供资金曲线[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/TradeReplay.tsx','utf8')));
assert.ok(/options-delay[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('<PathCtas'));
assert.ok(/期权明细暂不可用[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8')));
assert.ok(/候选不等于买卖建议[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css','utf8'), /sj-watch \.panel-title[\s\S]{0,160}position:sticky/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /判断自选栏标题吸顶/);
assert.match(fs.readFileSync('frontend/src/components/stockJudgment.css','utf8'), /sj-watch \.sj-movers[\s\S]{0,200}position:sticky/);
assert.ok(/源数据校验[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(/此历史解析引用了现已过滤[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/历史波动率输入补充之前[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/\{issue\}[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/fin-reference-meta[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note\{[\s\S]{0,900}font-size:\.92rem/);
assert.ok(/没有真实预期来源时不填预期[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/标题情绪读取失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /日历读取失败[\s\S]{0,2800}开日历/);
assert.ok(/费用台账读取失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8')));
assert.ok(/results\.error[\s\S]{0,2800}<PathCtas hideChart extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8')));
assert.ok(/进度回执异常[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('onAfterJudgment'));
assert.ok(/research-error[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(/research-error[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8')));
assert.ok(/role="alert">\{result\.error\}[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /overviewActive&&!softDismissed[\s\S]{0,4500}softAlreadyLabel/);
assert.ok(/解析偏旧[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.pendingChartTab[\s\S]{0,900}return 'price'/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /个股图表内容[\s\S]{0,900}>行情图<\/button>[\s\S]{0,900}>当日舆情<\/button>/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /行情图页默认打开K线路径/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /'price','flow'\]\.includes\(chartTab\)\?null:<NewsSummary/);
assert.doesNotMatch(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /title="聚焦搜索（热键 \/）(?:· Shift\+点击复制)?"/);
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /切换到当日舆情|当日舆情看当日舆情/);
assert.ok(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.stock-chart-tabs\{[^}]*position:sticky/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.stock-chart-toolbar\{[^}]*position:sticky/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /stock-chart-caption[\s\S]{0,900}取得 \$\{dateTime\(history\.data\.retrieved_at\)\}/);
assert.ok(/status==='unavailable'[\s\S]{0,2800}<PathCtas extrasOnly extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.stock-ohlc\{[^}]*position:sticky/);
assert.match(fs.readFileSync('frontend/src/components/StockChart.tsx','utf8'), /显示或隐藏 \$\{n\} 副图/);
assert.ok(/暂无K线可绘制[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.chart-note-details\{/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /openNews=useCallback\(\(\)=>goOverview\('news'\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /openStock=useCallback\(\(\)=>goOverview\(\),\[\]\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /const goOverview=/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /resolveOverviewChartTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mp\.lastChartTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /onOpenNews=\{openNews\}/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathNews'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.desk\.chartTab/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftNewsBtn'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /打开当日舆情（热键 n）/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-path-tools[\s\S]{0,900}路径工具（范围\/对照\/指标）/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /绘图与导出/);
assert.ok(/当前周期未取得可用资金曲线[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /key==='overview'[\s\S]{0,220}resolveOverviewChartTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /onDeskTab=[\s\S]{0,900}t==='overview'[\s\S]{0,500}allowed\.includes\(pending\)[\s\S]{0,400}detail:chartTab/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathNews'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /pendingChartTab','price'[\s\S]{0,160}marketpilot-chart-event/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /next==='overview'[\s\S]{0,160}resolveOverviewChartTab/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /pendingChartTab/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /Alt\+2 与 chart-event 强制路径页/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.primary-nav\{[\s\S]{0,80}top:0/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.secondary-nav\{[\s\S]{0,40}top:2\.4rem/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note[\s\S]{0,200}top:4\.6rem/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /主导航\/二级导航吸顶/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /const next=lastTabs\[s\.id\][\s\S]{0,220}resolveOverviewChartTab/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /stock-subindicator-controls[\s\S]{0,900}top:6\.55rem/);
assert.ok(/指标计算暂不可用[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /副图控件吸顶/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /c 开K线/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL')||fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_EVENT_LOC'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('>{SOFT_DESK_OPEN_CALENDAR_LABEL}</button>') && fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /趋势空态可开日历/);
assert.ok(/overviewActive&&!softDismissed[\s\S]{0,4500}SoftPathExits/.test(fs.readFileSync('frontend/src/main.tsx','utf8')) && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_NEWS_LABEL'));
assert.ok(/当前窗口没有可得日程[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/日历刷新失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /日历空可开K线或看舆情/);
assert.ok(/来源数据暂不可用[\s\S]*?<PathCtas hideChart extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /热力不可用可开趋势/);
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('SOFT_DESK_OPEN_CALENDAR_LABEL') && /当前筛选没有当日舆情/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('SOFT_DESK_OPEN_CALENDAR_LABEL') && /当前筛选没有当日舆情/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note[\s\S]{0,80}gap:\.2rem/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /情报空可开日历/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-keyshortcuts="c t"[\s\S]{0,900}>行情图</);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-keyshortcuts="n"[\s\S]{0,900}>当日舆情</);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-keyshortcuts="e"[\s\S]{0,900}>催化日历</);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /const onKey=[\s\S]{0,1200}k==='c'[\s\S]{0,500}setChartTab\('price'\)[\s\S]{0,800}k==='n'[\s\S]{0,500}setChartTab\('news'\)[\s\S]{0,500}k==='e'[\s\S]{0,500}setChartTab\('calendar'\)/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /addEventListener\('keydown',onKey,true\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /行情图页本机监听 c→路径/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='j'[\s\S]{0,200}onSelect\(next\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /j\/k 切自选/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='1'[\s\S]{0,200}setInterval\('1m'\)[\s\S]{0,400}k==='2'[\s\S]{0,200}setInterval\('1d'\)[\s\S]{0,400}k==='3'[\s\S]{0,200}setInterval\('1wk'\)/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-keyshortcuts=\{hk\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /1\/2\/3 分时日周/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='m'[\s\S]{0,120}detail:'trends'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /m 开趋势/);
assert.ok(/stock-understanding-empty[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /当日舆情空态可开K线/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /本页 c\/n\/e · w\/Shift\+w · t\/Shift\+t · 1–6 · j\/k · m\/p\/r · a\/l · i\/Shift\+i · d绘图 · 对照 b\/Shift\+b（跟α\/恢复·y复制） · 范围 \[ \]\/Shift粗跳\/=\/再点回全部 · Esc分层（面板\/说明优先；先工具） · q回上一台 · Shift\+q判断 · u复制标题 · \?指引 · o路径工具 · 总览记页签 · Alt复制路径标签 · 布局跨票记 · 各页筛选记/);
assert.ok(/新闻状态刷新失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/不能当作实时消息[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(/新闻来源待首次采集[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /新闻源异常可开K线/);
assert.ok(/官方源没有返回可用收益率[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(/正在读取官方日度曲线[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(/载入K线路图[\s\S]*?<PathCtas extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(/正在加载行情图表[\s\S]*?<PathCtas extras=\{\['trends'/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'))||/正在加载行情图表[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /债曲线空可开K线/);
assert.ok(/正在加载自选事件[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('SOFT_DESK_OPEN_CALENDAR_LABEL') && /当前筛选没有当日舆情/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /收件箱可开K线/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-quick-range[\s\S]{0,900}5日[\s\S]{0,200}1月[\s\S]{0,200}3月[\s\S]{0,120}半年[\s\S]{0,80}1年/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.chart-quick-range\{[^}]*position:sticky/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.chart-quick-compare\{[^}]*top:7\.35rem/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /快速范围条/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('也可 soft 回路径') && /softChartLabel/.test(fs.readFileSync('frontend/src/main.tsx','utf8')));
assert.ok(/options-chart-empty[\s\S]{0,2800}<PathCtas hideChart stopProp/.test(fs.readFileSync('frontend/src/components/OptionsChart.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /mp\.desk\.openChart/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /首页 soft 开K线/);
assert.ok(/正在加载合约[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(/暂无可排名合约[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(/这些消息尚未独立核实[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期权加载\/排行空可开K线/);
assert.ok(/暂无自选股票[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(/暂无自选[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /首页\/底栏无自选可开K线/);
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /快速范围含半年/);
assert.ok(/recoveryNotice[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /策略恢复可开K线/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /Escape'[\s\S]{0,120}tool!=='cursor'/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /Esc 清对照\/b 循环对照（图↔判断基准同步）\/跟α钮\/对照可见α条/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /范围含1年/);
assert.ok(/仅异动：暂无 \|涨跌\|≥2% 自选[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /\['SPY','QQQ','DIA','IWM','XLK'/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.ok(/暂无该平台的任务[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8')));
assert.ok(/离线证券目录不可用[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8')));
assert.ok(/暂无记录[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8')));
assert.ok(/暂无影响标记[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /Esc分层（面板\/说明优先；先工具） · q回上一台 · Shift\+q判断 · u复制标题 · \?指引 · o路径工具 · 总览记页签 · Alt复制路径标签 · 布局跨票记 · 各页筛选记/);
assert.ok(/等待 TradingView 回执[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8')));
assert.ok(/正在读取标准化财务参考[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8')));
assert.ok(/暂无触发记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8')));
assert.ok(/heatmap-stage-status[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /报价刷新失败[\s\S]{0,2800}\{priceChartLabel\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /异动筛空可开K线/);











assert.ok(/正在载入当前股票策略[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /对照条 sticky/);
assert.ok(/暂无K线可绘制[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8')));
assert.ok(/重试底图[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /chart-interval-hk[\s\S]{0,40}· \{hk\}/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.chart-interval-hk\{/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /周期钮显热键/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('<PathCtas'));
assert.ok(/正在读取官方日程[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /对照 Shift 复制/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /行情图 soft 提示本页热键/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.stock-watch\{[^}]*top:5\.2rem/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.stock-info\{[^}]*top:5\.2rem/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /行情图自选\/信息栏贴导航下/);
assert.ok(/正在读取图表[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.ok(/暂无有效K线[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /正在同步当前股票与自选的新闻监测范围[\s\S]{0,1600}\{softChartLabel\}/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /趋势 soft 可开K线/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('PathCtas'));
assert.ok(/仅异动：暂无其他[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /暂无新行情可开趋势/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /仅异动空可开K线/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='p'[\s\S]{0,40}onAlert\(\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /p 提醒/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /stock-chart-tabs\{[^}]*gap:14px/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /行情图标签更紧凑/);
assert.ok(/暂无成交占比[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /期权占比空可开K线/);
assert.ok(/没有可读取的回测记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8').includes("extras={['trends']}"));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /量化无记录可开K线/);
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(/目录读取失败[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(/暂无可核对条件[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(/空K线，未绘制图表[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8')));
assert.ok(/没有已关联的底层公司[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8')));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /多周期空可开K线/);
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /正在加载行情图表[\s\S]{0,900}title=\{priceChartTitle\}/);
assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /对照 b\/Shift\+b（跟α\/恢复·y复制）/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /localStorage\.setItem\('mp\.judgment\.bench'/);
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/DataSource.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /总览记页签 · Alt复制路径标签 · 布局跨票记 · 各页筛选记/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /均线 ·a/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /onChange=\{e=>\{const next=e\.target\.value;setCompare\(next\)/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /\['730','2年'\]/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /范围 \[ \]\/Shift粗跳\/=\/再点回全部/);
assert.ok(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.judgment\.bench/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /saved\(\)\.compare/);
console.log('check_stock_judgment: ok');
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /key\.toLowerCase\(\)==='b'[\s\S]{0,900}mp\.judgment\.bench/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /对照 b\/Shift\+b/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.judgment\.prefs[\s\S]{0,900}setCompare/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-compare-hint[\s\S]{0,900}·b/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /setBenchSymbol\(\(prev\) => \(prev === b \? prev : b\)\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /对照 b\/Shift\+b（跟α\/恢复·y复制）/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /e\.key===\'\[\'[\s\S]{0,500}ranges=\['5'/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-range-hint[\s\S]{0,1400}·\[ \]/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /范围 \[ \]\/Shift粗跳\/=\/再点回全部/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /compareStats[\s\S]{0,1200}chart-compare-stats/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /Esc分层（面板\/说明优先；先工具） · q回上一台 · Shift\+q判断 · u复制标题 · \?指引 · o路径工具/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-compare-stats[\s\S]{0,400}点击复制 · 热键 y/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /e\.key==='='[\s\S]{0,120}setRange\('all'\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /范围 \[ \]\/Shift粗跳\/=\/再点回全部/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.range/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /布局跨票记 · 各页筛选记/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-follow-bench[\s\S]{0,400}>跟α \{/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /跟α\/恢复/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /b 基准 · a 排序/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.averages/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.log/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /a\/l · i\/Shift\+i · d绘图 · 对照 b/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /pendingChartTab[\s\S]{0,400}allowed\.includes\(pending\)/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /desk\.tab 进总览尊重 pending 新闻；总览恢复上次图页签；对照跨票记住；指标预设跨票；均线周期跨票；切票载本票布局；soft 布局跨票记；Esc后可恢复对照；Shift\+b反向；更多工具随页签展开；判断页Shift\+b基准；soft热键压缩；基准钮题注Shift\+b；t 循环图页；总览自选排序记住；Esc分层收更多；Shift\+t反向图页；自选分组记住；重置清对照记忆；i 循环指标预设；Shift\+i反向预设；非默认预设可见提示；图页y复制α条；对照条·y提示；KDJ\/CRSI跨票；布局自动保存；切票冲刷布局；空布局不冲掉对照；更多条去重开K线；周期条去重开K线；手动保存题注；对照aria含y；资金周期记住；资金曲线度量记住；多周期对\/TV周期记住；财务周期\/分组记住；期权台筛选记住；热力筛选记住；趋势区筛选记住；日历筛选记住；新闻筛选记住；提醒类型记住；soft各页筛选记；量化筛选记住；策略筛选记住；研究台筛选记住；工作流模板记住；w 切换更多工具；Shift\+w循环更多页；期权列记住；标签页标题含票与图页；排序\/更多写入补回；标题含周期；非总览标题分区；总览标题不抢写；更多分区标题；soft回路径标签；soft回路径多入口；openChart总线；openChart批量空态；开K线跟上次页签题注；残留开K线收口；绘图工具记住·回价量；非十字线工具提示；d循环绘图工具；路径工具展开记住；回放速度记住·工具·d；Alt\+Shift\+2强制价量；自选筛选记住；Esc先回十字线；soft Esc先工具；q回上一台；总览soft上一台钮；首页市场soft上一台；标题含对照票；Shift\+q回判断；更多区soft上一台；u复制路径标题；soft开图aria；工作台开K线收口；再点范围回全部；soft再点范围；对照再点取消题注；标题含范围；soft问号开指引；标题含对数；标题含非默认预设；标题含绘图工具；事件页soft已在舆情；回路径细标签；回路径全图页标签；soft Shift强制价量；已在舆情可再点；soft去日历；soft乐观更新页签；soft新闻日历热键aria；soft开K线题注Alt2；α条单击复制；预设工具提示可点；判断α单击复制；o切换路径工具；总览已在价量；总览内已在价量标签；均线关提示；均线关可点开；对数开提示可关；更多区开K线走总线；更多区soft回路径标签；当日舆情题注；日历题注同日催化；分时范围条提示；分时可点切日K；日K可点切分时；周K可点切日K；周期芯片回价量；周期双写mp\.chart\.interval；判断开图跟上次页签；标题事件当日日历催化；重置含绘图工具；对照·b可点循环；对照提示显示当前票；独立·y复制钮；同步中开K线强制价量；goOverview同步lastTab；范围提示可点循环；范围提示Shift粗跳；范围提示双击全部；激活范围题注再点；均线开也可点关；对数线性芯片常驻；去重对数芯片；首页Alt点开图；首页卡片题注Alt；异动条Alt开图；判断异动Alt开图；soft首页Alt开图；Alt开图不经判断；总览自选Alt价量；openPrice总线；范围提示显示当前；判断开K线强制价量；自选行Alt开图；范围提示含全部；Alt\+Shift强制价量/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.lastChartTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /resolveOverviewChartTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /总览记页签/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.compare/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.preset/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.fast/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.slow/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /setNote\(typeof s\.note/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /切票载本票布局；soft 布局跨票记；Esc后可恢复对照；Shift\+b反向；更多工具随页签展开；判断页Shift\+b基准；soft热键压缩；基准钮题注Shift\+b；t 循环图页；总览自选排序记住；Esc分层收更多；Shift\+t反向图页；自选分组记住；重置清对照记忆；i 循环指标预设；Shift\+i反向预设；非默认预设可见提示；图页y复制α条；对照条·y提示；KDJ\/CRSI跨票；布局自动保存；切票冲刷布局；空布局不冲掉对照；更多条去重开K线；周期条去重开K线；手动保存题注；对照aria含y；资金周期记住；资金曲线度量记住；多周期对\/TV周期记住；财务周期\/分组记住；期权台筛选记住；热力筛选记住；趋势区筛选记住；日历筛选记住；新闻筛选记住；提醒类型记住；soft各页筛选记；量化筛选记住；策略筛选记住；研究台筛选记住；工作流模板记住；w 切换更多工具；Shift\+w循环更多页；期权列记住；标签页标题含票与图页；排序\/更多写入补回；标题含周期；非总览标题分区；总览标题不抢写；更多分区标题；soft回路径标签；soft回路径多入口；openChart总线；openChart批量空态；开K线跟上次页签题注；残留开K线收口；绘图工具记住·回价量；非十字线工具提示；d循环绘图工具；路径工具展开记住；回放速度记住·工具·d；Alt\+Shift\+2强制价量；自选筛选记住；Esc先回十字线；soft Esc先工具；q回上一台；总览soft上一台钮；首页市场soft上一台；标题含对照票；Shift\+q回判断；更多区soft上一台；u复制路径标题；soft开图aria；工作台开K线收口；再点范围回全部；soft再点范围；对照再点取消题注；标题含范围；soft问号开指引；标题含对数；标题含非默认预设；标题含绘图工具；事件页soft已在舆情；回路径细标签；回路径全图页标签；soft Shift强制价量；已在舆情可再点；soft去日历；soft乐观更新页签；soft新闻日历热键aria；soft开K线题注Alt2；α条单击复制；预设工具提示可点；判断α单击复制；o切换路径工具；总览已在价量；总览内已在价量标签；均线关提示；均线关可点开；对数开提示可关；更多区开K线走总线；更多区soft回路径标签；当日舆情题注；日历题注同日催化；分时范围条提示；分时可点切日K；日K可点切分时；周K可点切日K；周期芯片回价量；周期双写mp\.chart\.interval；判断开图跟上次页签；标题事件当日日历催化；重置含绘图工具；对照·b可点循环；对照提示显示当前票；独立·y复制钮；同步中开K线强制价量；goOverview同步lastTab；范围提示可点循环；范围提示Shift粗跳；范围提示双击全部；激活范围题注再点；均线开也可点关；对数线性芯片常驻；去重对数芯片；首页Alt点开图；首页卡片题注Alt；异动条Alt开图；判断异动Alt开图；soft首页Alt开图；Alt开图不经判断；总览自选Alt价量；openPrice总线；范围提示显示当前；判断开K线强制价量；自选行Alt开图；范围提示含全部；Alt\+Shift强制价量/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /e\.shiftKey\?coarse/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /恢复上次对照/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /e\.shiftKey\)\{next=i<=0/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.more/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /event\.shiftKey\) return prev === 'SPY' \? 'IWM'/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /热键 b\/Shift\+b/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='t'/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.watchSort/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /stopImmediatePropagation/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.more.\)==='1'/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /e\.shiftKey\?order/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.watchGroup/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /removeItem\('mp\.chart\.compare'\)/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /key\.toLowerCase\(\)==='i'/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /e\.shiftKey\)return v==='momentum'\?'volume'/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-preset-hint/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /key\.toLowerCase\(\)!=='y'/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /复制α条 · 热键 y/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.kdj/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.crsi/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /clearTimeout\(id\);try\{save\(\)/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /s\.compare&&s\.compare!==symbol\)setCompare/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /个股期权<\/button><\/>/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /回判断<\/button><FormSelect id="stockworkspace-field-3"/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /已自动保存/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /aria-keyshortcuts="b Shift\+b Escape y"/);

assert.match(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8'), /mp\.chart\.flowPeriod/);

assert.match(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8'), /mp\.chart\.flowMetric/);

assert.match(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8'), /mp\.chart\.mtfPair/);
assert.match(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8'), /mp\.chart\.tvInterval/);

assert.match(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8'), /mp\.chart\.finPeriod/);
assert.match(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8'), /mp\.chart\.finGroup/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /mp\.options\.mode/);

assert.match(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8'), /mp\.heatmap\.period/);

assert.match(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8'), /mp\.trends\.region/);

assert.match(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8'), /mp\.cal\.days/);

assert.match(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8'), /mp\.news\.windowDays/);

assert.match(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8'), /mp\.alerts\.kind/);

assert.match(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8'), /mp\.quant\.evidence/);

assert.match(fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8'), /mp\.strategy\.filter/);
assert.match(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8'), /mp\.strategy\.kind/);

assert.match(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8'), /mp\.research\.taskType/);

assert.match(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8'), /mp\.workflow\.template/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='w'/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /e\.shiftKey\)\{const more=/);

assert.match(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8'), /mp\.options\.columns/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /document\.title/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.watchSort',sort/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /chartTab==='price'\?` · \$\{interval\}\$\{rangeTitle/);

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('判断${bench}'));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /tab==='overview'\)return/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /lastOverviewChartTab/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_DEFAULT_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_DEFAULT_LABEL'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.lastTab/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /lastOverviewChartTab\|\|'price'/);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_DEFAULT_RETURN_TITLE') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_DEFAULT_RETURN_TITLE'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mp\.desk\.openChart/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /mp\.desk\.openChart/);
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /mp\.desk\.openChart/);
assert.ok(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/OptionsChart.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /mp\.desk\.openChart/);
assert.ok(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /mp\.desk\.openChart/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.tool/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /goPriceChart/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /已在价量/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /回价量/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-tool-hint/);
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /chart-tool-hint/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /key\.toLowerCase\(\)==='d'/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /d绘图/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.pathTools/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.drawTools/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.replaySpeed/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /·d<\/button>/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /e\.shiftKey\?'price':resolveOverviewChartTab/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.watchFilter/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /tool!=='cursor'[\s\S]{0,80}setTool\('cursor'\)/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mp\.desk\.prev/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /key\.toLowerCase\(\)==='q'/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /goPrevDesk/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /prevDeskLabel/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /homeActive&&!softDismissed[\s\S]{0,8000}goPrevDesk/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /marketActive&&!softDismissed[\s\S]{0,4000}goPrevDesk/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.compareChange/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /compareTitle\?` vs/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /e\.shiftKey\)\{setTab\('judgment'\)/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreActive&&!softDismissed[\s\S]{0,4000}goPrevDesk/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='u'/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /u复制标题 · \?指引 · o路径工具/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /keyshortcuts=\{lastOverviewChartTab/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /\(v:string\)=>v===k&&k!=='all'\?'all':k/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /再点回全部/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /再点取消/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.rangeChange/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /rangeTitle/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /\?指引 · o路径工具/);
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /热键 \?/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.logChange/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /logOn\?' · 对数'/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.presetChange/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /presetTitle/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.toolChange/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /toolTitle/);

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_NEWS_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_NEWS_LABEL'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_NEWS_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_NEWS_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_CALENDAR_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_CALENDAR_LABEL'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_DEEP_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_DEEP_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_TV_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_TV_LABEL'));

assert.ok(/goSoftChart\(!!e\.shiftKey\)/.test(fs.readFileSync('frontend/src/main.tsx','utf8')) || /onChart\(!!e\.shiftKey\)/.test(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('Shift强制价量') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('Shift强制价量'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_'));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /setLastOverviewChartTab\('news'\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /setLastOverviewChartTab\('calendar'\)/);

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('热键 n') && fs.readFileSync('frontend/src/main.tsx','utf8').includes("==='news'?'n'"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('热键 e') && fs.readFileSync('frontend/src/main.tsx','utf8').includes("==='calendar'?'e'"));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_PRICE_RETURN_TITLE') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('price:SOFT_CHART_PRICE_RETURN_TITLE'));

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /点击复制 · 热键 y/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /button type="button" className="chart-preset-hint"/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /button type="button" className="chart-tool-hint"/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /点击复制α并切到/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /key\.toLowerCase\(\)==='o'/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /o路径工具/);

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /均线关 ·a/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.toggleAverages/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.toggleAverages/);


assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /tab==='options'[\s\S]{0,400}mp\.desk\.openChart/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreSoftUsesChart[\s\S]{0,200}softChartLabel|moreSoftUsesChart\?softChartLabel/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /当日舆情 · 热键 n/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /同日催化 · 热键 e/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /interval==='1m'&&[\s\S]{0,400}·分时/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /mp\.chart\.setInterval/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.setInterval/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /点击切到分时看当日路径/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /interval==='1wk'/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /setInterval\(d\);setChartTab\('price'\)/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /mp\.chart\.interval/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /openStock=useCallback\(\(\)=>goOverview\(\),\[\]\)/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /openPrice=useCallback\(\(\)=>goOverview\('price'\)/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /舆情·当日/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /日历·催化/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /setTool\('cursor'\);setPathToolsOpen\(false\)/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_ALPHA_Y'));

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /onOpenPrice\|\|onOpenChart/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /onOpenPrice=\{openPrice\}/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /goOverview=[\s\S]{0,900}mp\.chart\.lastTab/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /chart-range-hint"[\s\S]{0,200}title="点击细调 · Shift粗跳 · Alt复制 · 双击全部/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /再点回全部':''\}/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /averages\?'·均线 ·a':'·均线关 ·a'/);


assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /e\.altKey[\s\S]{0,120}mp\.desk\.openChart/);

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_HOME_ENTER_JUDGMENT_TITLE'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_ALT_CHART_TAIL'));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Alt\+开图/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /onStock\(s,true\)/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /Alt\+价量/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /e\.altKey[\s\S]{0,80}setChartTab\('price'\)/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mp\.desk\.openPrice/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /all:'全部'/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').split('onOpenPrice||onOpenChart').length>5);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Alt\+开图（跟上次页签）/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /all:'全部'/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /e\.shiftKey\?'mp\.desk\.openPrice'/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /e\.shiftKey\?'mp\.desk\.openPrice'/);

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('Alt+Shift 强制价量') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('Alt+Shift 强制价量'));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Alt\/Alt\+Shift开图/);

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_SCAN_TAIL'));

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /log\?'对数开 ·l':'对数关 ·l'/);

assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /Alt开图 · Alt\+Shift价量 · Shift复制扫读/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /shiftKey && onOpenPrice\) onOpenPrice\(\)/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Shift\+c \/ Shift\+点击强制价量/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /m 趋势<\/button> · <button[\s\S]{0,5000}n 舆情<\/button> · <button[\s\S]{0,5000}e 日历<\/button>/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /a 排序\{watchSort==='move'\?'·涨跌'/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /b 基准\(\{benchSymbol\}\)<\/button>/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /r 最近<\/button>/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /y 复制摘要<\/button>/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /\? 指引<\/button>/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /s 市场对照\{marketMoreOpen\?'·开':''\}/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /onOpenChart, onOpenPrice, onOpenTrends/);


assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /s 市场对照\{marketMoreOpen\?'·开':''\}/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /"动量"\} ·i/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /"十字"\} ·d/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /预设\$\{label\}/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /工具\$\{label\}/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /均线\$\{averages\?'开':'关'\}/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /`\$\{symbol\} · 分时`/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /无最近时去搜索/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /key === 'r'[\s\S]{0,220}#main-field-1/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /对照\$\{compare\|\|'无'\}/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-pressed=\{moversOnly\}/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-pressed=\{marketMoreOpen\}/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /当前\$\{watchSort===/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /Alt复制/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('aria-pressed={!!compare}'));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /摘要暂无/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes("aria-pressed={preset!=='momentum'}"));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes("aria-pressed={tool!=='cursor'}"));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('判断${bench}'));

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='r'[\s\S]{0,160}#main-field-1/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('aria-label={`范围'));

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="b Shift\+b"/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="c Shift\+c"/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="m"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="n"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="e"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="f"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="a"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="s"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="r"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="y"/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-keyshortcuts="\?"/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /aria-keyshortcuts="i Shift\+i"/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /aria-keyshortcuts="d Shift\+d"/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /aria-keyshortcuts="b Shift\+b y"/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /aria-keyshortcuts="\[ \] ="/);

assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /路径工具（范围\/对照\/指标）\{pathToolsOpen\?' ·开':''\}/);
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /绘图与导出\{drawToolsOpen\?' ·开':''\}/);

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('aria-keyshortcuts="a"'));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('aria-pressed={averages}'));
assert.match(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8'), /复制α条 · 热键 y" aria-keyshortcuts="y"/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /key === 'u'/);
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /u 标题<\/button>/);

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /toLowerCase\(\)==='u'[\s\S]{0,200}document\.title/);

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("`${symbol} · 自选 · MarketPilot`"));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /tab==='trends'\|\|tab==='calendar'/);

assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('看舆情') || fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('已在舆情'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('u 复制标题；也可 soft') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('u 复制标题；也可 soft'));

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /当日舆情/);

assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /symbol\} · 价格提醒/);

assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Shift\+c 强制价量/);

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goSoftChart')&&fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathChart'));


assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_JUDGMENT_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('回到个股判断 · Shift+点击复制 · Shift+q'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('`${SOFT_PREV_DESK_DEFAULT_LABEL} · ${prevDeskTab}`'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('不再提示 soft'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('writeText(SOFT_DESK_SEARCH_LABEL)'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['search']}"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_SEARCH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('extrasOnly'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['trends']}"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['trends']}"));
assert.ok(/hideChart afterJudgment/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SW区间条留回判断'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ去搜索extrasOnly'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ开趋势专称保留'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_TITLE_SUFFIX') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_TITLE'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title={marketSoftCta.title}'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL')||fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_SHIFT_COPY_TIP'));

assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /\{notice&&[\s\S]{0,600}stopPropagation/);

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goSoftChart')&&fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathChart'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('Alt复制路径标签'));

assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回到个股判断 · Shift+点击复制 · Shift+q') && fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('aria-keyshortcuts="Shift+q"'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes("writeText('回判断')"));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('Alt复制路径'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('clipboard.writeText(priceChartLabel)'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_JUDGMENT_TITLE}'));
assert.ok(/extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title:SOFT_DESK_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SJ_DESK_TRENDS_TITLE}') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_TRENDS_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('核对隔夜/指数/板块'));
assert.ok(/extras=\{\['trends', 'inbox'\]\}/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_NEWS_CTA_LABEL)'));

assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('title={SOFT_JUDGMENT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(!/title="回到个股判断"/.test(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8')));

assert.ok(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('<PathCtas'));
assert.match(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8'), /打开全球市场趋势/);
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_FULL_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_TITLE'));
assert.match(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8'), /切到 α 序[\s\S]{0,800}alphaMovers\.items\[0\]/);
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('切到首只跳空票 · Alt开图'));
assert.ok(!/正在对齐历史收盘[\s\S]{0,5000}>开K线[\s\S]{0,5000}>开K线[\s\S]{0,2800}>开趋势</.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('当日标题情绪（示意≠涨跌）'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("writeText(`当日窗事件 ${eventsToday.length}${head}`)"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('>e 日历</button>') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("writeText('自选序')"));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /aria-pressed=\{watchSort === 'list'\}/);
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('aria-pressed={moversOnly}'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('aria-pressed={homeMoversOnly}'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('stock-session-hit'));
assert.ok(fs.readFileSync('frontend/src/components/homeDashboard.css','utf8').includes('.stock-session-hit'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("aria-pressed={benchSymbol === 'SPY'}"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("writeText('QQQ')"));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("writeText('显示全部')"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('aria-keyshortcuts="f"'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('Alt+点击复制'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(benchSymbol)'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('>u 标题</button>'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("writeText('? 指引')"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_NEWS_ALT_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes("writeText(replay?'回放·开':'回放·关')"));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('aria-keyshortcuts="1"'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_PENDING_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_MACRO_NE_STOCK = '宏观脉搏≠个股'") && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_MACRO_NE_STOCK'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('heatmap:') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('label:SOFT_DESK_TRENDS_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_DESK_TRENDS_LABEL = '开趋势'"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('板块是背景≠个股结论；点进个股后请回「个股判断」收束'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('本页即当日舆情核对；收束请回「个股判断」'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('只读链上结构'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('只读实验、不实盘'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("title:SOFT_DESK_INBOX_TITLE,label:SOFT_NEWS_CTA_LABEL"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('news:SOFT_CHART_NEWS_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_NEWS_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('>n 舆情</button>'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('newsCopyText="当日舆情"') || fs.readFileSync('frontend/src/main.tsx','utf8').includes("writeText('当日舆情')"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft回舆情·n舆情芯片'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('eta/age小时四舍五入'));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /n 舆情 · p 提醒/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /overviewSoftByTab/);
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft舆情已在分流'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("inbox: '回舆情'") && fs.readFileSync('frontend/src/main.tsx','utf8').includes('softPrevDeskLabel(prevDeskTab)'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('label:SOFT_NEWS_CTA_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft看舆情CTA'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_NEWS_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('n 打开舆情'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('空态看舆情出口'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /inbox:'舆情'/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('标题栏inbox舆情'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签当日舆情'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), />当日舆情<\/button>/);
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('看当日舆情'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('侧栏舆情深度'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('当日舆情雷达'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情雷达用语'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('题注当日舆情压缩'));
assert.ok(!/>去新闻</.test(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8')));
assert.ok(!/>去新闻</.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('残留去新闻收口'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('看舆情设日额'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情设日额用语'));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('当日舆情 ·'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('摘要条当日舆情'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /\['inbox','舆情收件箱'\]/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('导航舆情收件箱'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft全页签已在'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /overviewSoftByTab/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft图页文案分流'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /softAlreadyLabel/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft已在标签常量'));
assert.match(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8'), /mp\.softnote\.reset/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('恢复路径提示'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('空态舆情用语'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("homeActive&&!softDismissed") && fs.readFileSync('frontend/src/main.tsx','utf8').includes("lastOverviewChartTab!=='news'?<SoftNewsBtn"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft看舆情'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-label="当日舆情"/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签aria舆情'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('当日舆情样本'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /背景≠个股结论/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('空态舆情样本'));
assert.ok(!/开新闻/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开新闻题注收口'));
assert.ok(!/短期事件/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('残留短期事件清扫'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('短期事件清零'));
assert.ok(!fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('短期事件'));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /Alt\/Alt\+Shift开图/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热键AltShift开图提示'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /marketActive&&!softDismissed[\s\S]{0,5500}SoftNewsBtn/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft看舆情'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreSoftUsesChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft含inbox路径'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreSoftUsesChart&&moreSoftCta\.label!==softChartLabel/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft次要CTA'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('>看舆情</button>'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页台看舆情出口'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('宏观指标是背景≠个股结论'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MacroImpact宏观≠个股'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /不再显示 soft 路径提示（Esc；面板\/监测同步优先时不抢；\? 指引可恢复；收束仍可用 Shift\+q）/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft不再提示可恢复'));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场台看舆情出口'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究期权看舆情出口'));
assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工作流债市看舆情'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-label="行情图"/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-label="催化日历"/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签aria齐全'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-label="资金流向"/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-label="TV对照"/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多图页签aria'));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-judgment-note\{display:flex;flex-wrap:wrap/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft条移动换行'));
assert.match(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8'), /sj-rel-hit[\s\S]{0,120}aria-keyshortcuts="b Shift\+b"/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('对照条aria-b'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /soft-on-news/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft-on-news态'));
assert.ok((fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').match(/soft-on-news/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('softOnClass') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SoftChartPathBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页市场soft-on-news'));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /\.soft-on-cal\{/);
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /soft-on-cal/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft-on-cal态'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /soft-on-path/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft-on-path态'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mpScrollChart|scrollIntoView/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('已在路径可滚到图'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /lastOverviewChartTab==='news'[\s\S]{0,500}mpScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('已在舆情可滚到图'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /chartTab==='news'[\s\S]{0,200}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签再点滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='n'[\s\S]{0,200}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热键再点滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='w'[\s\S]{0,500}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Shift+w滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='t'[\s\S]{0,500}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('t循环滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='1'[\s\S]{0,200}setChartTab\('price'\)/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('周期键回价量滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /k==='4'[\s\S]{0,200}setChartTab\('price'\)/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('456周期回价量'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('再点可滚到') && (fs.readFileSync('frontend/src/main.tsx','utf8').includes('再点可滚到') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('路径题注再点滚动'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').includes('再点可滚到') || fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('再点可滚到')) && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('全路径题注再点滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /切换到当日舆情[\s\S]{0,400}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('头栏舆情再点滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /再点可滚到并高亮图区·会播报/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('价量题注再点滚动'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_LABEL_SCROLL_MID')||fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('页签题注再点滚动'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /soft-on-news/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('头栏soft视觉态'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /onInterval[\s\S]{0,400}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('周期事件滚动'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /不再提示 soft（Esc；面板\/监测同步优先时不抢；\? 指引可恢复）/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('不再提示复制可恢复'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /aria-current=\{chartTab==='news'\?'page':undefined\}/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签aria-current'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /tv-reference'[\s\S]{0,80}aria-current/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多页签aria-current'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /chartTab === 'news'\)\s*return 'ghost soft-on-news'/);
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /chartTab === 'calendar'\)\s*return 'ghost soft-on-cal'/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('已在钮按页签着色'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /homeActive&&!softDismissed[\s\S]{0,3500}SoftPathExits/);
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /softOnClass/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页市场路径钮着色'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /moreSoftUsesChart\?<SoftChartPathBtn/);
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /mode="gated" gatedOn/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多路径钮着色'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /const goOverview=[\s\S]{0,900}mpScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('goOverview再点滚动'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /forcePrice\?\(lastOverviewChartTab/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('强制价量也可滚动'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /setTab\(key\);if\(key==='overview'\)[\s\S]{0,400}mpScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('二级导航再点滚动'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /next==='overview'[\s\S]{0,400}mpScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('一级导航再点滚动'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /keys\[e\.code\][\s\S]{0,700}mpScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Alt+2再点滚动'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('再点 soft「已在路径」或页签可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft文案再点滚动'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('已在舆情·再点 soft「已在舆情」或页签可滚到并高亮图区·会播报') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情日历soft再点'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/再点 soft「/g)||[]).length>=6 && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft再点滚动'));
assert.match(fs.readFileSync('frontend/src/style.css','utf8'), /soft-on-news,\.soft-on-cal,\.soft-on-path\{cursor:pointer\}/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft态可点光标'));
assert.match(fs.readFileSync('frontend/src/main.tsx','utf8'), /function mpScrollChart/);
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /prefers-reduced-motion/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('滚动尊重减动效'));
assert.match(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8'), /chartTab==='tv-reference'[\s\S]{0,200}mpSwScrollChart/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多页签再点滚动'));
assert.match(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8'), /chartTab && chartTab !== 'price'\)\s*return 'ghost soft-on-path'/);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('非价量路径钮着色'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft回路径提示'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS_CALENDAR_DESK') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS_CALENDAR_DESK') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('大事日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日历热力soft路径'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱提醒soft路径'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究区soft回路径'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工作流soft回路径'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('再点可滚到') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft再点滚动'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('各台soft再点滚动'));
const _main1484=fs.readFileSync('frontend/src/main.tsx','utf8');
assert.ok(_main1484.includes("heatmap:'你当前在「更多·行业热力」"));
assert.ok(!_main1484.slice(_main1484.indexOf('marketSoftByTab'),_main1484.indexOf('marketSoftText')).includes("heatmap:"));
assert.ok(!_main1484.includes('再点路径可滚到图区。再点路径可滚到图区。'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/再点 soft「/g)||[]).length>=6 && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力soft入更多'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("tab==='mirofish'"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft回路径默认'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('关闭宏观影响面板'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').slice(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').indexOf('export function MacroImpact')).includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('宏观面板看舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("price:'你当前在「个股图·价量」"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('价量soft+监测看舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft已在舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('moreSoftCta.label===SOFT_NEWS_CTA_LABEL&&(softChartLabel===SOFT_CHART_NEWS_LABEL||lastOverviewChartTab===\'news\')'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft去重舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("lastOverviewChartTab!=='news'?<SoftNewsBtn"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft舆情去重'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft舆情去重'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/lastOverviewChartTab!=='news'\?<SoftNewsBtn/g)||[]).length>=1 || (fs.readFileSync('frontend/src/main.tsx','utf8').match(/lastOverviewChartTab!=='news'\?<>/g)||[]).length>=2);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('监测条舆情去重'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/lastOverviewChartTab!=='news'\?<SoftNewsBtn/g)||[]).length>=2);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("chartTab !== 'news'"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft补看舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("lastOverviewChartTab!=='news'&&moreSoftCta.label!==SOFT_NEWS_CTA_LABEL"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft显式看舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("lastOverviewChartTab!=='calendar'?<SoftCalendarBtn"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('总览soft路径去重'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('aria-keyshortcuts="Escape"') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('不再显示 soft 路径提示（Esc；面板/监测同步优先时不抢；? 指引可恢复；收束仍可用 Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft不再提示aria'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('moreSoftCta.label===SOFT_DESK_OPEN_CALENDAR_LABEL&&(softChartLabel===SOFT_CHART_CALENDAR_LABEL||lastOverviewChartTab===\'calendar\')'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft日历去重'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('marketSoftCta.label===SOFT_DESK_OPEN_CALENDAR_LABEL&&(softChartLabel===SOFT_CHART_CALENDAR_LABEL||lastOverviewChartTab===\'calendar\')'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft日历去重'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('重新显示 soft 路径提示（? 与不再提示对应）') && fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_RESTORE_SOFTNOTE_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('恢复路径提示aria'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_BTN_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('监测条舆情aria'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('aria-expanded={open}') && fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('指引钮aria-?'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('重试本机监测同步') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftJudgmentBtn') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_JUDGMENT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('监测条回判断aria'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('关闭使用指引（Esc）') && fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('aria-keyshortcuts="Escape"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('关闭指引Esc-aria'));
assert.ok(/homeActive&&!softDismissed[\s\S]{0,8000}SoftPathExits/.test(fs.readFileSync('frontend/src/main.tsx','utf8')) && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_HOME'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft去日历'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftCalendarBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft去日历'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftCalendarBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft去日历'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('正在加载页面…<PathCtas') && /aria-keyshortcuts="Shift\+q"/.test(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('加载态回判断aria'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftChartPathBtn') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('onChart={goSoftChart}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('onChart(!!e.shiftKey)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('监测条路径aria'));

assert.ok(/watchSync\.status[\s\S]{0,5000}SoftCalendarBtn/.test(fs.readFileSync('frontend/src/main.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('监测条去日历'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftCalendarBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft文案日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes("writeText('恢复路径提示（?）')"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('恢复提示复制?'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftCalendarBtn'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('去日历') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftCalendarBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场更多soft文案日历'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('soft-judgment-note" role="note" aria-live="polite"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft条aria-live'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('footer-judgment-hit') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('aria-keyshortcuts="Shift+q"') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('FOOTER_JUDGMENT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('底栏判断aria'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('softDeskKeyshortcuts(marketSoftCta.label)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('市场soft次CTA-aria'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('softDeskKeyshortcuts(moreSoftCta.label)') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('softDeskKeyshortcuts(marketSoftCta.label)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多soft次CTA-aria'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softAlready题注再点'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/再点 soft「/g)||[]).length>=6 && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('催化日历soft已在文案'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('情绪空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('事件空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日程空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('脉搏空态去日历'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('板块空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('情绪失败去日历'));
assert.ok(/日历读取失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日历失败去日历'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/再点 soft「/g)||[]).length>=6 && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('价量舆情soft已在文案'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('跳空空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('α空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('最近空态去日历'));

assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/再点 soft「/g)||[]).length>=6 && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('更多图页soft已在文案'));
assert.ok(/事件读取失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('事件失败去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('同步中去日历'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('再点 soft「已在路径」或页签可滚到并高亮图区·会播报') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('再点 soft「已在'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('默认soft已在文案'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('const goChartCalendar'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('仅异动空态去日历'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('mp-chart-flash') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('mpScrollChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图区再点高亮'));
assert.ok(fs.readFileSync('frontend/src/style.css','utf8').includes('mp-chart-flash') && fs.readFileSync('frontend/src/style.css','utf8').includes('@keyframes mp-chart-flash'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图区高亮样式'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softAlready题注高亮'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('自选较少去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('无自选去日历'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('function mpFlashChart') && fs.readFileSync('frontend/src/main.tsx','utf8').includes("addEventListener('mp.chart.flash'"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('mpFlashChart拆分'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('mpSwScrollChart') && fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('mp-chart-flash'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签再点高亮'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft题注再点高亮'));

assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('再点可滚到并高亮图'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签题注高亮'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('或页签可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft文案滚到高亮'));
assert.ok(/仅异动：暂无 \|涨跌\|≥2% 自选[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页仅异动空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页α空态去日历'));
assert.ok(/movers\.note[\s\S]{0,700}goHomeChartCalendar/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页异动条空态去日历'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('function mpAnnounceFlash') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('mp-chart-flash-live') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('已滚到并高亮图区'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图区高亮aria播报'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('mp.chart.announce') && fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('已滚到并高亮图区'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签高亮aria播报'));
assert.ok(fs.readFileSync('frontend/src/style.css','utf8').includes('.sr-only{'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('sr-only样式'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft再点高亮'));
assert.ok(/暂无自选股票[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页无自选去日历'));
assert.ok(/bt-empty" role="status">暂无自选[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('底栏无自选去日历'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softAlready题注会播报'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('inbox:') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱soft再点高亮'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_RETURN_MID') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft题注会播报'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('再点可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签题注会播报'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("addEventListener('mp.chart.announce'") && fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('mp.chart.announce'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图区announce事件'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('已在价量图（再点可滚到并高亮图区·会播报；Alt复制路径）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('价量题注会播报'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("reduce?'已定位图区':'已滚到并高亮图区'") || fs.readFileSync('frontend/src/main.tsx','utf8').includes('已定位图区'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('减动效定位播报'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('const goSoftCalendar=') && (fs.readFileSync('frontend/src/main.tsx','utf8').match(/goSoftCalendar/g)||[]).length>=4);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('goSoftCalendar共用'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('打开个股图·催化日历（热键 e；≠大事日历台 Alt+4）· 再点可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft去日历题注播报'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_BTN_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft看舆情题注播报'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('const goSoftNews=') && (fs.readFileSync('frontend/src/main.tsx','utf8').match(/goSoftNews/g)||[]).length>=4);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('goSoftNews共用'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("lastOverviewChartTab==='news'?'n':lastOverviewChartTab==='calendar'?'e':'Alt+2'"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft开图aria按页签'));
assert.ok(/alphaMovers\.note[\s\S]{0,2800}看舆情/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页α空态看舆情'));
assert.ok(/movers\.note[\s\S]{0,2800}看舆情/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页异动条空态看舆情'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('或页签可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft文案会播报'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('各台soft再点会播报'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("setAttribute('aria-relevant','additions text')"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('高亮播报aria-relevant'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('已在则可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图页签已在题注播报'));
assert.ok((fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').match(/goHomeChartNews\(\)/g)||[]).length>=3);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页看舆情走helper'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_CHECK_TITLE') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('aria-keyshortcuts="e"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断开日历aria'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_NEWS_INTEL_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断看舆情aria'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势空态去日历'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势看舆情题注播报'));
assert.ok(/当前筛选没有当日舆情[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱空态去日历'));
assert.ok(/正在加载自选事件[\s\S]{0,3200}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱加载去日历'));
assert.ok((fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力空态去日历'));
assert.ok(/当前窗口没有可得日程[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日历空态去日历'));
assert.ok(/日历刷新失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日历失败去日历路径'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日历看舆情题注'));
assert.ok(/snapshot\.error[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('总览失败去日历'));
assert.ok(/样本涨跌分布[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('总览面板去日历'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('总览看舆情题注'));
assert.ok(/正在获取 TradingView 期权链[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权加载路径出口'));
assert.ok(/当前筛选条件下暂无合约[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权空链路径出口'));
assert.ok(/源未提供成交量[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权成交空态路径'));
assert.ok((fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('提醒台路径去日历'));
assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('策略证据去日历'));
assert.ok((fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8').match(/<PathCtas/g)||[]).length>=2);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('财务参考路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('资金流向路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('量化台路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工作流台路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('多周期路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('TV对照路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图工作台路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/StockStrategyPanel.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('策略面板路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('去日历'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchPreflight.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究预检路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究台路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('事件详情路径出口'));
assert.ok(/新闻状态刷新失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情情报空态路径'));
assert.ok(/官方源没有返回可用收益率[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('国债曲线空态路径'));
assert.ok(/读取失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')) || /刷新失败[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('国债读取失败路径'));
assert.ok((fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('理解页路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('去日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('情绪条路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('费用台路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究辅助路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权事件路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/TradeReplay.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('回放工具路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('数据能力路径出口'));
assert.ok(/正在读取官方日度曲线[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('国债读取中路径'));
assert.ok((fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情摘要路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8').match(/<PathCtas/g)||[]).length>=1);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('自选工具路径出口'));
assert.ok((fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').match(/<PathCtas/g)||[]).length>=2 || fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('个股信息路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('板块热力路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('统一历史路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('存储状态路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Shift+q"') && fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('回测台回判断aria'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('回测台开K线aria'));
assert.ok(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('回测台去日历会播报'));
assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Shift+q"') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="e"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('报告目录路径aria'));
assert.ok(fs.readFileSync('frontend/src/components/SubscriptionTools.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Shift+q"') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('订阅工具路径aria'));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('去日历题注会播报扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Shift+q"') && fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('回判断Shift+q扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Alt+2"') && fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开K线Alt+2扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('打开个股图·催化日历（热键 e；≠大事日历台 Alt+4）· 再点可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft去日历会播报已齐'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('或页签可滚到并高亮图区·会播报') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft文案会播报复核'));
assert.ok(/extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8')) && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Alt+3"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开趋势Alt+3扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE') || fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('再点可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('home去日历会播报'));















assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('function goHomeChartNews'));






assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('function goHomeChartCalendar'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('moreSoftUsesChart?<SoftChartPathBtn') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('title={moreSoftCta.title}'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('softDeskKeyshortcuts(moreSoftCta.label)') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('softDeskKeyshortcuts(marketSoftCta.label)'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('SOFT_DESK_OPEN_CALENDAR_LABEL') && /当前筛选没有当日舆情/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Shift+q"'));
assert.ok(/extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Alt+3"'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft开趋势主钮aria'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft题注去重Shift'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开日历大事台题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('去日历催化图题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工作台回判断Shift+q'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱开日历台'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势台开日历aria'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断开日历台题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('债市开趋势Alt+3'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断开趋势Alt+3'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('边界回判断Shift+q'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}') && fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('writeText(SOFT_NEWS_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('打开舆情收件箱（热键 n）'));
assert.ok(/extras=\{\['inbox'\]\}/.test(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_HEATMAP_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开热力题注统一'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('看舆情n扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开K线Alt2扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Alt+2"') && fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Alt+2"') && fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('calendar:SOFT_CHART_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('calendar:SOFT_ALREADY_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("大事日历台请用「'+SOFT_DESK_OPEN_CALENDAR_LABEL+'」") || fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_OPEN_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft回催化标签'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('已在催化vs开日历'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('你当前在「大事日历台」'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CTA_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CTA_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('大事台soft文案'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势soft开日历提示'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title:SOFT_DESK_HEATMAP_TITLE'));
assert.ok(!/开热力'?\s*\?\s*'Alt\+5'/.test(fs.readFileSync('frontend/src/main.tsx','utf8')));
assert.ok(!fs.readFileSync('frontend/src/main.tsx','utf8').includes('Alt+5') || !/开热力[\s\S]{0,200}Alt\+5/.test(fs.readFileSync('frontend/src/main.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('本台无独立热键'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_TIP_PATH_EXITS_HEAT_ESC = '也可 soft「' + SOFT_DESK_HEATMAP_LABEL + '」找板块标的"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('图·催化·再点会播报'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('title={SOFT_DESK_HEATMAP_TITLE}') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_HEATMAP_TITLE'));
assert.ok(/membershipNotice[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开热力无独立热键'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('总览热力题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力台soft文案'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势soft会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力membership路径'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('label === SOFT_DESK_OPEN_CALENDAR_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('label === SOFT_DESK_TRENDS_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_DESK_HEATMAP_TITLE}') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_HEATMAP_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('title={SOFT_DESK_HEATMAP_TITLE}') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_HEATMAP_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开热力aria-label无热键'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Alt页签不含热力'));
assert.ok(!/Digit[1-6]:'heatmap'/.test(fs.readFileSync('frontend/src/main.tsx','utf8')));

assert.ok(/市场背景部分失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(/正在读取 TradingView 对照K线[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8')));
assert.ok(/匿名参考源不可用[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(/刷新失败，保留当前阅读列表[\s\S]{0,3500}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('本页即当日舆情核对'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('收束（Shift+q）') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('收束（Shift+q）。'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('收束请回「个股判断」（Shift+q）。Alt+点开图'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('空态看舆情去日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft收束Shift+q'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱soft本页舆情'));

assert.ok(/日历刷新失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/没有真实预期来源[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8')));
assert.ok(/日历读取失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(/来源数据暂不可用，请稍后重新读取[\s\S]{0,4000}<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('样本宽度是背景；请回「个股判断」收束（Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('催化空态路径'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('TV空态路径'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究台空态路径'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('关闭宏观影响面板（Esc）') && fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('aria-keyshortcuts="Escape"'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('关闭工作台设置（Esc）'));
assert.ok(!fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('title="打开当日舆情（热键 n）· Shift+点击复制"'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(/current\.error[\s\S]{0,2500}<PathCtas/.test(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8')));
assert.ok(/signals\.error[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('收束请回「个股判断」（Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW布局题注aria'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW看舆情会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工作流错误路径'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('策略证据错误路径'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱soft Shift+q'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('aria-label="工作台布局预设（工具条）"'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('aria-label="暂停或继续底栏行情更新"'));
assert.ok(!/期权布局偏表格[\s\S]{0,900}看舆情/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(/暂无可核对条件[\s\S]{0,2500}<PathCtas/.test(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('打开个股图·催化日历（热键 e；≠大事日历台 Alt+4）· 再点可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('不再显示 soft 路径提示（Esc；面板/监测同步优先时不抢；? 指引可恢复；收束仍可用 Shift+q）'));
assert.ok(/报价刷新失败[\s\S]{0,2500}>看舆情</.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW布局工具条题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('多周期条件空态路径'));


assert.ok(/报价刷新失败[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(/正在核对财务参考[\s\S]{0,2500}<PathCtas/.test(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title:SOFT_DESK_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('行情图空态路径'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('财务预览空态路径'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(/仅异动：暂无其他[\s\S]{0,2500}>看舆情</.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(/当前筛选没有当日舆情[\s\S]{0,2500}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(/正在加载自选事件[\s\S]{0,2500}<PathCtas/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断α空态看舆情'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('板块强弱空态看舆情'));

assert.ok(/没有可读取的 Vibe 回测记录[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('关闭事件详情（Esc）') && fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('aria-keyshortcuts="Escape"'));
assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('关闭数据能力面板（Esc）'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('calendar:SOFT_CHART_CALENDAR_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Vibe空态路径'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('回到上一台 ${prevDeskTab}（非判断收束；收束用 Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('选股后请回判断收束（Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft回上一台非判断收束'));

assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('关闭期权合约详情（Esc）') && fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('aria-keyshortcuts="Escape"'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('关闭日历详情（Esc）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权详情Esc'));

assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('关闭报告比较（Esc）'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('关闭任务恢复提示（Esc）'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('关闭当前 soft 提示条'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('报告比较Esc'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('收束请回「个股判断」（Shift+q）。Alt+点开图'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页soft收束Shift+q'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('不再显示 soft 路径提示') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('aria-keyshortcuts="Escape"'));
assert.ok((fs.readFileSync('frontend/src/main.tsx','utf8').match(/SoftDismissBtn/g)||[]).length>=3);

assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft不再提示Escape'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('资金流加载路径紧邻'));

assert.ok(!(/不再显示 soft 路径提示[^"]*" aria-keyshortcuts="Escape" aria-keyshortcuts="\?"/.test(fs.readFileSync('frontend/src/main.tsx','utf8'))));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("querySelector('.soft-judgment-note')"));
assert.ok(/载入多周期研究[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(/载入标准化财务[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft Esc dismiss'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('不再显示 soft 路径提示（Esc；面板/监测同步优先时不抢；? 指引可恢复；收束仍可用 Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft不再提示Esc题注'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DISMISS_BTN_COPY') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('writeText(SOFT_DISMISS_BTN_COPY)'));
assert.ok(/notice&&[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8')));
assert.ok(/notice&&[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8')));
assert.ok(!(/回判断<\/button>" className="ghost"/.test(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8'))));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('watch-sync-notice'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("querySelector('.watch-sync-notice')"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("if(notice){e.preventDefault();setNotice('')"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('panel/dialog/event-reader/recovery > moreCharts > watchSync notice > soft tip notice > soft path strip'));
assert.ok(/当前筛选没有结果[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MTF notice路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究台读取结果路径'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Esc分层watchSync优先'));

assert.ok(/fetchedQuote\.notice[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(/q\.source_note&&[\s\S]{0,8000}<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(/role="status">\{statusLine\}[\s\S]{0,2200}<PathCtas/.test(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8')));
assert.ok(/正在读取本机记录[\s\S]{0,2800}<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8')));
assert.ok(/正在读取本机记录[\s\S]{0,3600}<PathCtas/.test(fs.readFileSync('frontend/src/components/LLMUsage.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("e.preventDefault();e.stopPropagation();setOpen(false);onOpen(false)"));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("e.preventDefault();e.stopPropagation();onClose()"));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes("e.preventDefault();e.stopPropagation();setSelected(null)"));
assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes("e.preventDefault();e.stopPropagation();setComparison('')"));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes("e.preventDefault();e.stopPropagation();onClose()"));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('task-recovery-notice'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('.task-recovery-notice'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权notice路径出口'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力status看舆情'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('面板Esc键关闭'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('LLMUsage读取路径'));

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes("e.stopImmediatePropagation();setTool('cursor')"));
assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes("e.stopImmediatePropagation();setCompare('')"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("sessionStorage.getItem('mp.chart.more')==='1'"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft Esc让路moreCharts'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图工具Esc停冒泡'));

assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes("e.preventDefault();e.stopPropagation();setOpen(false)"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('.dc-panel'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('数据能力Esc键关闭'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('面板/监测同步优先时不抢'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft不再提示分层说明'));

assert.ok(!fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('回判断看路径'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势回判断看路径收口'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('关闭当前 soft 提示条（Esc；面板/监测同步优先时不抢'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft tip Esc分层'));

assert.ok(!fs.readFileSync('frontend/src/main.tsx','utf8').includes('Shift=价量'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_CHART_NEWS_RETURN_TITLE = '回到当日舆情（热键 n；' + SOFT_CHART_RETURN_MID") && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_RETURN_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_CALENDAR_RETURN_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_RETURN_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_RETURN_MID') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('Alt点复制标签'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('.info-hint-panel:not([hidden])'));
assert.ok(fs.readFileSync('frontend/src/components/InfoHint.tsx','utf8').includes('aria-keyshortcuts="Escape"'));
assert.ok(fs.readFileSync('frontend/src/components/InfoHint.tsx','utf8').includes('Esc 关闭'));
assert.ok(fs.readFileSync('frontend/src/components/InfoHint.tsx','utf8').includes('SOFT_SHIFT_COPY_'));
assert.ok(fs.readFileSync('frontend/src/components/InfoHint.tsx','utf8').includes('stopPropagation'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('选股后请回判断收束 Shift+q') || fs.readFileSync('frontend/src/main.tsx','utf8').includes('选股后请回判断收束（Shift+q）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft题注Shift强制价量统一'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('InfoHint Esc分层'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft tip监测同步对齐'));

assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开热力aria收束对齐'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_OVERVIEW_SOFT_ESC') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_OVERVIEW_SOFT_ESC'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('Esc分层（面板/说明优先；先工具）'));
assert.ok(!fs.readFileSync('frontend/src/main.tsx','utf8').includes('Esc分层 · q回上一台'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('aria-label="关闭 soft 提示条（Esc）"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft Esc分层文案展开'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft tip aria Esc'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('Esc可收 soft（面板/说明优先）') && (fs.readFileSync('frontend/src/main.tsx','utf8').match(/SOFT_TIP_PATH_EXITS_ESC/g)||[]).length>=8);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('你当前在「自选首页」') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('Esc可收 soft（面板/说明优先）'));
assert.ok(!fs.readFileSync('frontend/src/main.tsx','utf8').includes('Esc可收 soft（面板/说明优先）。Esc可收 soft（面板/说明优先）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft正文Esc可收'));

assert.ok(!fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('打开个股图·催化日历（热键 e）· Shift+点击复制"'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('<PathCtas'));
assert.ok(!fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title="打开当日舆情（热键 n）· Shift+点击复制"'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('再点可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('已在则可滚到并高亮图区·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(!fs.readFileSync('frontend/src/main.tsx','utf8').includes('再点滚到并高亮图·会播报'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('核对隔夜/指数/板块'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('会播报图区对齐announce'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('ResearchAids去日历会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开趋势宏观脉搏题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开K线题注会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断舆情短题注会播报'));
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SJ_DESK_TRENDS_TITLE}') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_TRENDS_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_NEAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('切换到深度解析视图（可能计费）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开趋势目的题注宏观脉搏'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('开日历台短题注宏观日程'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('深度视图切换题注'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断开K线短题注会播报'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('回判断短题注Shift+q'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('desk题注高亮图区'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft题注再点可统一'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Alt开图题注会播报'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('ResearchAids回判断aria'));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes("e.preventDefault();e.stopPropagation();onClose()"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('空态回判断补齐'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Esc面板stopPropagation'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('{health.ok} 抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('ok=抓取成功≠实时'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('保留原取得时间'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('顶栏ok抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('陈保留原取得时间'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力ok≠实时'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes("status==='ok'?'抓取成功'"));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes("ok:'抓取成功'"));
assert.ok(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8').includes("stale'?'陈·保留原时间'"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情源健康抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('多周期状态抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('情绪陈保留原时间'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes("stale'?' · 陈（保留原时间）'") || fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes("stale'?'· 陈（保留原时间）'"));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('ok=抓取成功≠实时') || fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('ok/抓取成功≠实时'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('正在加载页面…<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('去日历'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('趋势陈保留原时间'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('日历源抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('加载页PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8').includes("stale:'陈（保留原时间）'"));
assert.ok(fs.readFileSync('frontend/src/components/DataSource.tsx','utf8').includes("stale'?' · 陈（保留原时间）'"));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes("stale'?' · 陈（保留原时间）'"));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('陈（保留原时间）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('财务陈保留原时间'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('总览陈保留原时间'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("陈（保留原时间）"));
assert.ok(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断陈保留原时间'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('资金流CTA去重'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes("stale'?'陈（保留原时间）'"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('抓取成功`') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('health.ok} 抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('顶栏复制抓取成功'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('热力脚注陈保留'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('陈=缓存回退并保留原取得时间'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('失败页PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('首页获取陈保留'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('aria-keyshortcuts="Shift+q"') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').includes('陈（保留原时间）'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('关闭宏观影响面板（Esc）') && /<PathCtas[\s\S]{0,400}关闭宏观影响面板/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')) && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('宏观影响去日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('TV对照陈保留'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8').includes('<PathCtas'));
assert.ok((fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').match(/<PathCtas/g)||[]).length>=8);
assert.ok((fs.readFileSync('frontend/src/components/TreasuryCurve.tsx','utf8').match(/<PathCtas/g)||[]).length>=5);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('舆情PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('国债PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/FundsFlow.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('陈${staleAge}（保留原时间）') || fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('陈${ageLabel(got)}（保留原时间）') || fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('（保留原时间）'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('多台PathCtas迁移'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('短标陈补保留'));









assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究台PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('财务预览 PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('LLMUsage PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsAnalysis.tsx','utf8').includes('<PathCtas'));
assert.ok(/extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/WatchTools.tsx','utf8')));
assert.ok(/extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));

assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('目录台 PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/UnifiedHistory.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/TaskTrust.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/MTFReplaySlider.tsx','utf8').includes('<PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('stopProp'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsChart.tsx','utf8').includes('stopProp'));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}') && fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('SOFT_DESK_OPEN_CALENDAR_LABEL') && /当前筛选没有当日舆情/.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/CalendarTimeline.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('收件箱PathCtas开日历保留'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas stopProp'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('onAfterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes("chartPrimary === 'overview'") || fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('chartPrimary'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('onAfterJudgment={()=>{setOpen(false);onOpen(false)}}'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('>关闭</button>'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('标题情绪读取失败') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('<PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('>回判断</button>'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW设置onAfterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas chartPrimary'));

assert.ok(/extras=\{\['search'\]\}/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('goHomeChartNews'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('>回判断</button>'));
assert.ok(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(!/>开K线</.test(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8')));
assert.ok(/extras=\{\['inbox'\]\}/.test(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('onClick={goChart}'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW半链goHome≡PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MTF goChart hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SW区间条仍留回判断'));

assert.ok(!/>看舆情</.test(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/FinancialResearchPreview.tsx','utf8').includes("extras={['trends']}"));
assert.ok(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8').includes("extras={['trends']}"));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("extras={['trends']}"));
assert.ok(!/>看舆情</.test(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8')));
assert.ok(!/>看舆情</.test(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/NewsImpactBadges.tsx','utf8').includes("extras={['inbox']}"));
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes("extras={['inbox']}"));
assert.ok(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').includes("extras={['inbox']}"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('存储失败去重舆情日历'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('NIB/SI/SU inbox PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('看事件'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('退出快照复核'));
assert.ok(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('NewsSummary看事件afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究台chartPrimary overview'));

assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('afterJudgment'));
assert.ok(!/<PathCtas \/>\{' '\}<button[^>]*>开日历</.test(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工具台overview PathCtas'));

assert.ok(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('理解/信息/研究辅助overview'));

assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('用涨跌幅3%'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('补充官方日程'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Alerts预设afterJudgment'));

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('stopProp'));
assert.ok(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图台空态stopProp'));

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图台/市场overview'));

assert.ok(/事件读取失败[\s\S]{0,120}<PathCtas/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(!/事件读取失败[\s\S]{0,200}>看舆情</.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ事件失败去重看舆情'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('onAfterJudgment'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('onAfterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('行业热力图'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('错误页onAfterJudgment'));

assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('刷新期权数据'));
assert.ok(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('afterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('期权刷新afterJudgment'));

assert.ok(/日历读取失败[\s\S]{0,200}afterJudgment/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('onOpenCalendar'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ日历失败开日历afterJudgment'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('onAfterJudgment={onClose}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MacroImpact onAfterJudgment关闭'));

assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('onAfterJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('关闭工作台设置'));
assert.ok(/afterJudgment[\s\S]{0,200}关闭工作台设置/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('数据能力/设置关闭afterJudgment'));

assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('onAfterJudgment={onClose}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('EventReader onAfterJudgment'));

assert.ok(!/extrasOnly/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['search']}"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("extras={['search','trends']}"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ空态PathCtas search/trends'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('打开全球市场趋势核对隔夜/指数/板块'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('goHomeChartNews'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('>回判断</button>'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('onClick={goChart}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas开趋势核对隔夜题注'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('goHomeChartNews'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('home-mover-link'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('>回判断</button>'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('stockworkspace-field-3'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('goExpandJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(/暂无指数脉搏[\s\S]{0,200}extras=\{\['trends'\]\}/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(/暂无板块强弱样本[\s\S]{0,400}afterJudgment/.test(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goSoftJudgment'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('重新连接中 · 回判断'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('mp.desk.expandMarket'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW home-mover goHome保留'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('main goSoftJudgment'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('btnClass'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('核对隔夜/指数/板块'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('btnClass="qh-hint-hit"'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("extrasOnly extras={['trends']}"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas btnClass'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export function goPathNews'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export function goPathCalendar'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('goPathNews'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('goHomeChartNews'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('goPathCalendar'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('goPathNews/Calendar共享'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathNews()'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathCalendar()'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softNews/Calendar委托goPath'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export function goPathChart'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goPathChart(next)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('goPathChart统一图页签'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export function goExpandJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('goExpandJudgment'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('重新连接中 · 回判断'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('goExpandJudgment MTF/reconnect'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('开趋势核对'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('打开全球市场趋势'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('onOpenTrends'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ正文开趋势onOpenTrends保留'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('watch-sync-notice'));
assert.ok(/SoftJudgmentBtn[\s\S]{0,500}SoftChartPathBtn/.test(fs.readFileSync('frontend/src/main.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('监测条开图走goSoftChart'));

assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("from './components/SoftPathExits'"));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('<SoftPathExits'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export function softOnClass'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftPathExits抽取soft出口'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('判断页m趋势≠Alt+3共存'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('判断页亦可用 m'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('判断页热键 m；全局 Alt+3'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('home-mover-link'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('goHomeChartNews'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export function SoftChartPathBtn'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftChartPathBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftChartPathBtn抽取开图钮'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes(' · m 趋势 · '));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('className="home-mover-link"') && !/PathCtas[\s\S]{0,80}home-movers/.test(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('moreSoft开图SoftChartPathBtn'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('marketSoft开图SoftChartPathBtn'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export function SoftDeskCta'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export function softDeskKeyshortcuts'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftDeskCta'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('FOOTER_JUDGMENT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title={FOOTER_JUDGMENT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export function goExpandJudgment'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SW稠密回判断邻FormSelect不迁PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftDeskCta开热力开趋势中钮'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('footer回判断复制定位变体'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('reconnect用goExpandJudgment勿并PathCtas'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('Expand market strip and return to judgment'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export function softDeskAriaLabel'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softDeskAriaLabel开热力'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_JUDGMENT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SoftJudgmentBtn className="qh-hint-hit"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('头栏qh SoftJudgmentBtn'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('重新连接中 · 回判断'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('判断页亦可用 e') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('判断页热键 e；全局 Alt+4') && fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('FOOTER_JUDGMENT_COPY'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('FOOTER_JUDGMENT_COPY'));
assert.ok(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').includes('<PathCtas'));
assert.ok(!/>\s*<PathCtas chartPrimary="overview" \/>\s*<InfoHint/.test(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes("extras={['inbox']} hideChart"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftDesk开日历Alt+4≠判断页e'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SU标题栏PathCtas已减'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('NIB标题PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('FOOTER_JUDGMENT_COPY分流'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok((fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').match(/hideChart chartPrimary="overview"/g)||[]).length>=2);
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('QR常显PathCtas hideChart'));

assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/LLMBudget.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/TradingViewHistory.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/FinancialReference.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export const PATH_CHART_CALENDAR_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('≠大事日历台 Alt+4') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export {PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export const PATH_CHART_CALENDAR_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('≠大事日历台 Alt+4') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export {PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('RD/LB等常显PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('图催化e≠SoftDesk大事日历Alt+4'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/AlertsDesk.tsx','utf8').includes('hideChart chartPrimary="overview"'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MO/Alerts标题PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export const PATH_CHART_CALENDAR_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('≠大事日历台 Alt+4') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export {PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('label === SOFT_DESK_OPEN_CALENDAR_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('label === SOFT_DESK_TRENDS_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export const PATH_CHART_CALENDAR_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('≠大事日历台 Alt+4') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export {PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('hideChart chartPrimary="overview"') || fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MTF/OptionsEvents等标题hideChart'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('说明行PathCtas hideChart扫尾'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftCalendar≠SoftDesk题注边界'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('常显chrome PathCtas hideChart续'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/EventReader.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SJ_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ_DESK_CALENDAR_TITLE常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('status/alert PathCtas hideChart续'));
assert.ok(fs.readFileSync('frontend/src/components/StockUnderstanding.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('工具栏/加载态 PathCtas hideChart续'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('空态保留·工具栏hideChart续'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/CatalystCalendar.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('目录/存储/证据标题 hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StorageStatus.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SJ_DESK_CALENDAR_TITLE') && fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export {PATH_CHART_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('PATH_CHART_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas题注边界注释'));
assert.ok(fs.readFileSync('frontend/src/components/StrategyEvidence.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/MTFBacktest.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_CALENDAR_RETURN_TITLE') && fs.readFileSync('frontend/src/main.tsx','utf8').includes('calendar:SOFT_CHART_CALENDAR_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft回催化≠SoftDesk Alt+4'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('OptionsEvents观测行 hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/OptionsEvents.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_CALENDAR_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_CALENDAR_RETURN_TITLE') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_RETURN_MID'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('calendar:SOFT_CHART_CALENDAR_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_CALENDAR_RETURN_TITLE常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_NEWS_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('news:SOFT_CHART_NEWS_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_NEWS_RETURN_TITLE常量化'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchAids.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/MarketSentiment.tsx','utf8').includes('hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_PRICE_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_DEFAULT_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('price:SOFT_CHART_PRICE_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_CHART_DEFAULT_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_PRICE/DEFAULT_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_FLOW_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_MULTI_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_DEEP_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_STRATEGY_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_TV_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_FIN_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('flow:SOFT_CHART_FLOW_RETURN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftChart回路径题注全集常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_HEATMAP_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title:SOFT_DESK_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title:SOFT_DESK_HEATMAP_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_DESK中钮题注常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('calendar:SOFT_CHART_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftChart标签常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS_ESC'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS_TRENDS'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TIP_PATH_EXITS_CALENDAR_DESK'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_ALREADY_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_PATH_EXITS_ESC'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('softChartLabel===SOFT_CHART_NEWS_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('softChartLabel===SOFT_CHART_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_TIP_HOME'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('soft正文路径出口常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softAlready题注常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('softChartLabel比较用常量'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_OVERVIEW_SOFT_TAIL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_OVERVIEW_SOFT_TAIL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('SOFT_ALREADY_PRICE_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('overview soft 已在*常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_BTN_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={SOFT_DESK_SEARCH_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('title={SOFT_DISMISS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT共用'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_RETURN_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_CHART_PRICE_RETURN_TITLE = '打开完整K线核对路径（Alt+2；' + SOFT_CHART_RETURN_MID"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_RETURN_MID共用'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_PREV_DESK_LABELS'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('softPrevDeskLabel'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('softPrevDeskTitle'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('softPrevDeskLabel(prevDeskTab)'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('label:SOFT_DESK_TRENDS_LABEL'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('label:SOFT_DESK_HEATMAP_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('label === SOFT_DESK_OPEN_CALENDAR_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('prevDeskLabel映射常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftDesk中钮label常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CALENDAR_CTA_LABEL') && fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CTA_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_TIP_PATH_EXITS_HEAT_ESC = '也可 soft「' + SOFT_DESK_HEATMAP_LABEL"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_PRICE_LABEL = SOFT_DESK_CHART_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('title={SOFT_DESK_HEATMAP_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('aria-label={softDeskAriaLabel(SOFT_DESK_HEATMAP_LABEL)}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SoftDesk tip拼接label'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART≡DESK开K线'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MT开日历SJ_DESK常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('MO热力SOFT_DESK常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_DESK_HEATMAP_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_HEATMAP_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_NEWS_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ热力SOFT_DESK常量化'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ写剪贴板SoftDesk/News'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('title={SJ_DESK_CALENDAR_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SJ_DESK_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SJ_DESK_TRENDS_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_JUDGMENT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_DESK_SEARCH_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('writeText(SOFT_DESK_CHART_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('{SOFT_DESK_TRENDS_LABEL}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('NIB开日历SJ_DESK'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ_DESK_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas SoftDesk/News标签'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_INTEL_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_NEWS_INTEL_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_DESK_CHART_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockInfo.tsx','utf8').includes('title={SOFT_NEWS_BTN_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('title={SOFT_JUDGMENT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_NEWS_INTEL_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ/PW/SI SoftNews题注'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('title={SOFT_CHART_OPEN_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes("大事日历台请用「'+SOFT_DESK_OPEN_CALENDAR_LABEL+'」"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('main催化soft开日历拼接'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_TIP_PATH_EXITS = '也可 soft 回路径/' + SOFT_NEWS_CTA_LABEL + '/' + SOFT_CALENDAR_CTA_LABEL"));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('writeText(SOFT_CALENDAR_CTA_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('Soft tip SoftCalendar拼接'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas/SJ/PW去日历常量化'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('export const PATH_CHART_CALENDAR_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export {PATH_CHART_CALENDAR_TITLE}'));
assert.ok(!/from '\.\/PathCtas'/.test(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PATH_CHART_CALENDAR归SoftPathExits'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PathCtas再导出图催化题注'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_VERIFY_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_VERIFY_EXISTING_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_VERIFY_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_VERIFY_EXISTING_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_VERIFY题注'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export const PATH_TRENDS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('export const PATH_INBOX_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_TRENDS_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('title={PATH_INBOX_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("vibe: '回回测'"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("mirofish: '回MiroFish'"));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PATH_TRENDS/INBOX题注'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('prevDesk更多台映射'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_DESK_INBOX_LABEL = '开收件箱'"));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('writeText(SOFT_DESK_INBOX_LABEL)'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_DESK_INBOX_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_FULL_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_PENDING_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_FULL_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_PENDING_ALT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_FULL/PENDING题注'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_SPARK_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SOFT_CHART_SPARK_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_SPARK_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_NEWS_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT'));
assert.ok(fs.readFileSync('frontend/src/components/DataCapabilities.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/ReportCatalog.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/EvidencePreview.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/DataSource.tsx','utf8').includes('<PathCtas hideChart'));
assert.ok(/fetchedQuote\.notice[\s\S]*?<PathCtas/.test(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8')));
assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('个股行情</button><PathCtas hideChart'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('PW Soft滚动高亮拼接'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('研究预览PathCtas hideChart密度'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SJ_DESK_TRENDS_SHORT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('title={SJ_DESK_TRENDS_SHORT_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_FULL_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CHART_FULL_LABEL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('≠ SoftChart OPEN_ALT'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('title:SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SJ_DESK_TRENDS_SHORT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('CHART_PATH≠OPEN_ALT保持'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_STAT_COPY_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TREND_STAT_COPY_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SJ_TRENDS_CHECK_MID'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_CHART_STAT_COPY_MID + '昨收'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SOFT_TREND_STAT_COPY_MID + '相对强弱'"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_TRENDS_CHECK_MID'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SJ_DESK_CALENDAR_OPEN_TIME_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_CHART_STAT_COPY_MID'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('docs/ADAPT_ITERATION_20H_20261215.md','utf8').includes('## 20h 窗口收束纪要'));
assert.ok(fs.readFileSync('docs/ADAPT_ITERATION_20H_20261215.md','utf8').includes('### R2031 ·'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('20h窗口收束纪要'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_MACRO_REGIME_FALLBACK'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_EXTENDED_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CALENDAR_OPEN_CONTEXT_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_SESSION_MID'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_MACRO_REGIME_FALLBACK'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CHART_EXTENDED_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CALENDAR_OPEN_CONTEXT_MID'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_CHART_SESSION_MID'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_MACRO_REGIME_FALLBACK'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));

assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('SOFT_CALENDAR_OPEN_CONTEXT_MID'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_CALENDAR_OPEN_CONTEXT_MID'));
assert.ok(!fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('打开大事日历看开盘语境'));
assert.ok(!fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('打开大事日历看开盘语境'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_N_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_PUBLISHED_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_INTEL_SRC_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_SRC_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_EVENT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_INTEL_SLASH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_TODAY_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_EARLIER_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_CHECK_PUBLISHED_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_CHECK_TODAY_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_NEWS_INTEL_SLASH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_NEWS_CHECK_PUBLISHED_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TREND_CLICK_OPEN_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_TREND_OPEN_SEMI_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_MARKET_EXPAND_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_BREADTH_SCOPE_FALLBACK'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_BENCH_HK_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_NEWS_CHECK_SRC_HINT'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_TREND_CLICK_OPEN_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_BENCH_HK_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_MODEL_LOCATE_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_MODEL_READONLY_NOTE'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_MODEL_LOCATE_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_CALENDAR_OPEN_CONTEXT_MID'));
assert.ok(!fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("'打开大事日历'"));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_ALT_CHART_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_ALT_PRICE_SCROLL_MID'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_ALT_CHART_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('SOFT_SHIFT_ALT_PRICE_SCROLL_MID'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("{'切到 α 序' + SOFT_SHIFT_ALT_PRICE_SCROLL_MID"));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes("{'切到首只跳空票' + SOFT_SHIFT_ALT_PRICE_SCROLL_MID"));
assert.ok(!fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes(' · Shift+点击复制 · Alt+开图 · Alt+Shift价量 · '));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SJ_TRENDS_CHECK_MID + '宏观标签' + SOFT_SHIFT_COPY_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes("SJ_TRENDS_CHECK_MID + '样本宽度' + SOFT_SHIFT_COPY_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_NEWS_TITLE_TAIL = SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_STAT_COPY_MID = SOFT_DESK_CHART_LABEL + SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/PathCtas.tsx','utf8').includes('SOFT_MACRO_NE_STOCK + SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_TREND_OPEN_COPY_TAIL = ' · 打开趋势' + SOFT_SHIFT_COPY_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_SHIFT_ALT_CHART_TAIL = SOFT_SHIFT_COPY_TAIL + ' · Alt+开图'"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_DESK_SEARCH_TITLE = '聚焦搜索加自选（热键 /）' + SOFT_SHIFT_COPY_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SJ_DESK_CALENDAR_OPEN_SIMPLE_TITLE = '打开大事日历' + SOFT_SHIFT_COPY_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_SPARK_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_OPEN_TIME_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_SPARK_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes("SOFT_NEWS_CHECK_TODAY_TITLE = '打开舆情核对今天事件' + SOFT_SHIFT_COPY_TITLE_TAIL"));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('{"按自选顺序排列" + SOFT_SHIFT_COPY_TAIL}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('{"按当日涨跌排序" + SOFT_SHIFT_COPY_TAIL}'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('{"打开日程" + SOFT_SHIFT_COPY_TAIL}'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('{"关闭仅异动" + SOFT_SHIFT_COPY_TAIL}'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));

assert.ok(fs.readFileSync('frontend/src/components/ChartWorkbench.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/MarketOverview.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/NewsInbox.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/HeatmapDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/MarketTrends.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));

assert.ok(fs.readFileSync('frontend/src/components/OptionsDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/CalendarTimeline.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/QuantResearchDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/MultiTimeframeStudy.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/LocalWorkflowDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));

assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_BENCH_NOTE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_INTRADAY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_5D_ALPHA_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_CAL_CLICK_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_BENCH_NOTE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_5D_ALPHA_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/NewsSummary.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/NewsIntelligence.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回到个股判断 · Shift+点击复制 · Shift+q'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/ResearchDesk.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/SectorHeatmap.tsx','utf8').includes('SOFT_SHIFT_COPY_TAIL'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_PLAIN'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_PLAIN'));
assert.ok(fs.readFileSync('frontend/src/components/StockJudgment.tsx','utf8').includes('SOFT_SHIFT_COPY_TITLE_PLAIN'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));

assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回到个股判断 · Shift+点击复制 · Shift+q'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
assert.notStrictEqual(
  fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').match(/export const SOFT_DESK_CHART_PATH_TITLE = [^;]+;/)?.[0],
  fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').match(/export const SOFT_CHART_OPEN_ALT_TITLE = [^;]+;/)?.[0]
);
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_RESTORE_SOFTNOTE_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_RESTORE_SOFTNOTE_SETTINGS_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('title={SOFT_RESTORE_SOFTNOTE_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/PersonalWorkspace.tsx','utf8').includes('title={SOFT_RESTORE_SOFTNOTE_SETTINGS_TITLE}'));
assert.ok(fs.readFileSync('frontend/src/components/WorkspaceHelp.tsx','utf8').includes('恢复路径Soft常量'));
assert.ok(fs.readFileSync('frontend/src/components/StockWorkspace.tsx','utf8').includes('回判断</button><FormSelect'));
assert.ok(fs.readFileSync('frontend/src/main.tsx','utf8').includes('goExpandJudgment()'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_DESK_CHART_PATH_TITLE'));
assert.ok(fs.readFileSync('frontend/src/components/SoftPathExits.tsx','utf8').includes('SOFT_CHART_OPEN_ALT_TITLE'));
