// 只读投影：把已有的 /intelligence 与 /signals 负载收敛成“结论优先”视图。
// 这里不生成方向、不推断资产类型、不改写后端字段；所有文案都注明证据来源。
export const COMPANY_NAMES: Record<string, string> = {
 TSLA: '特斯拉',
 AAPL: '苹果',
 MSFT: '微软',
 NVDA: '英伟达',
 AMZN: '亚马逊',
 GOOGL: '谷歌',
 META: 'Meta',
 AVGO: '博通',
 AMD: '超威半导体',
 NFLX: '奈飞',
 COIN: 'Coinbase',
 MSTR: 'Strategy',
 PLTR: 'Palantir',
};
// 只映射公司中文名用于显示；ETF/指数不在这里伪造公司身份。
export const ISSUER_URL = 'https://www.direxion.com/product/daily-tsla-bull-and-bear-leveraged-single-stock-etfs';
export const MAX_EVENTS = 3;
export const WINDOW_DAYS = 7;
const DAY = 86400000;
// 后端任务状态白名单：未知状态既不是“正在生成”，也不是“已完成”。
export const KNOWN_STATUSES = ['queued', 'preparing', 'running', 'stopping', 'completed', 'failed', 'cancelled', 'interrupted'];
const ACTIVE = ['queued', 'preparing', 'running', 'stopping'];
const TERMINAL = ['completed', 'failed', 'cancelled', 'interrupted'];
const SINGLE_TICKER = /^[A-Z][A-Z0-9.\-]{0,9}$/;
const DIRECTIONS: Record<string, string> = {positive: '可能偏利多', negative: '可能偏利空', mixed: '影响分化', uncertain: '方向待判断'};
const EVIDENCE_KNOWN = ['matched', 'not_analyzed', 'context_changed', 'context_unknown', 'invalid', 'ambiguous'];
const ACTIONS_KNOWN = ['watch', 'verify', 'archive'];

const upper = (value: any) => (typeof value === 'string' ? value.trim().toUpperCase() : '');
const text = (value: any) => (typeof value === 'string' ? value.trim() : '');
const isObject = (value: any) => !!value && typeof value === 'object' && !Array.isArray(value);

export function displayName(symbol: string) {
 const key = upper(symbol);
 return COMPANY_NAMES[key] || key;
}

// 日期精度只显示日期，绝不补 08:00 这种不存在的发布时间。
export function eventTimeLabel(event: any) {
 const raw = text(event?.published_at);
 if (!raw) return '发布时间未提供';
 const time = Date.parse(raw);
 if (!Number.isFinite(time)) return '发布时间未提供';
 const dateOnly = text(event?.time_precision) === 'date' || /^\d{4}-\d{2}-\d{2}$/.test(raw);
 if (dateOnly) {
  const original = raw.match(/^\d{4}-\d{2}-\d{2}/)?.[0];
  return (original || new Date(time).toISOString().slice(0,10)) + '（来源日期，时间未提供）';
 }
 return new Intl.DateTimeFormat('zh-CN', {timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit'}).format(time).replace(/\//g, '-') + '（北京）';
}

export function knownStatus(status: any) {
 return typeof status === 'string' && KNOWN_STATUSES.includes(status);
}
export function isTerminal(status: any) {
 return typeof status === 'string' && TERMINAL.includes(status);
}
export function isActiveStatus(status: any) {
 return typeof status === 'string' && ACTIVE.includes(status);
}
// 纯 helper 自身也拒绝跨股负载：不能把别的 ticker 的 identity/events/deepId 投影出来。
export function foreignPayload(payload: any, symbol: string) {
 if (!isObject(payload)) return false;
 const declared = upper(payload.ticker);
 return !!declared && declared !== upper(symbol);
}

export type SubjectKind = 'leveraged' | 'fund' | 'company';

export type SubjectView = {
 symbol: string;
 subjectSymbol: string;
 subjectName: string;
 heading: string;
 question: string;
 small: string;
 company: boolean;
 underlying: string;
 leveragedNote: string;
 fundNote: string;
 kind: SubjectKind;
 productLabel: string;
 foreign: boolean;
};

// 只有后端明确给出单个 underlying 时才把底层公司当作事件主体；宽基 ETF 或
// 缺 instrument 时用当前 symbol，绝不猜另一只股票，也不据此推断资产类型。
// 杠杆与每日重置只对已核对的 TSLL→TSLA 组合说明，其它基金只做一般区分。
export function resolveSubject(payload: any, symbol: string): SubjectView {
 const target = upper(symbol);
 const instrument = isObject(payload) && isObject(payload.instrument) ? payload.instrument : null;
 const declared = upper(payload?.ticker);
 const fund = text(instrument?.asset_type).toLowerCase() === 'etf';
 const listed = upper(instrument?.underlying);
 const hasUnderlying = !!listed && listed !== target && SINGLE_TICKER.test(listed);
 const leveraged = target === 'TSLL' && listed === 'TSLA';
 if (declared && declared !== target) {
  return {
   symbol: target,
   subjectSymbol: target,
   subjectName: displayName(target),
   heading: `${displayName(target)}发生了什么`,
   question: `这些事可能怎样影响${target}`,
   small: '事件材料与当前股票不一致，已忽略',
   company: false,
   underlying: '',
   leveragedNote: '',
   fundNote: '',
   kind: fund ? 'fund' : 'company',
   productLabel: `${target}相关事件`,
   foreign: true,
  };
 }
 if (!hasUnderlying) {
  return {
   symbol: target,
   subjectSymbol: target,
   subjectName: displayName(target),
   heading: `${displayName(target)}发生了什么`,
   question: `这些事可能怎样影响${target}`,
   small: `正在查看${target} · 事件主体${target}`,
   company: !fund,
   underlying: '',
   leveragedNote: '',
   fundNote: '',
   kind: fund ? 'fund' : 'company',
   productLabel: fund ? `${target}自身产品事件` : '公司事件',
   foreign: false,
  };
 }
 return {
  symbol: target,
  subjectSymbol: listed,
  subjectName: displayName(listed),
  heading: `${displayName(listed)}发生了什么`,
  question: '这些事可能怎样影响股价',
  small: `正在查看${target} · 事件主体${listed}`,
  company: false,
  underlying: listed,
  leveragedNote: leveraged ? `杠杆、每日重置与路径会影响${target}，不能直接把${displayName(listed)}的涨跌乘成多日收益。` : '',
  fundNote: leveraged ? '' : `${target}是挂钩${listed}的基金，基金价格与${listed}并不等同，不能把${listed}的涨跌直接当作${target}的收益。`,
  kind: leveraged ? 'leveraged' : 'fund',
  productLabel: leveraged ? `${target}产品事件` : `${target}自身产品事件`,
  foreign: false,
 };
}

// 有底层公司时，底层公司事件优先；普通个股仍是自身公司事件优先。
const scopeRank = (event: any, subject: SubjectView) => {
 const scope = text(event?.matched_scope);
 if (subject.underlying) {
  if (scope === 'underlying') return 0;
  if (scope === 'company') return 1;
  if (scope === 'macro') return 2;
  return 3;
 }
 if (scope === 'macro') return 2;
 if (scope === 'theme') return 3;
 return 0;
};

export type PickedEvent = {event: any; background: boolean; scopeText: string};

// 事件归属文案：只有 matched_scope==='underlying' 才能说“特斯拉/TSLA公司事件”，
// company 是当前产品自身事件，macro 是市场背景，theme 只是主题线索。
export function eventScopeText(event: any, subject: SubjectView) {
 const scope = text(event?.matched_scope);
 if (scope === 'macro') return '市场背景';
 if (scope === 'theme') return '主题线索';
 if (scope === 'underlying') {
  return subject.underlying ? `${subject.subjectName}/${subject.underlying}公司事件` : subject.productLabel;
 }
 return subject.productLabel;
}

// 最近 7 天最多 3 条：同 symbol 公司事件与明确 underlying 关联优先，其次宏观
// （必须标成“市场背景”）。没有发布时间的事件不能证明是近期材料，时间在未来的
// 也不能混作“已经发生”，都不进入列表，也不拿抓取时间冒充发布或今天。
export function selectKeyEvents(payload: any, symbol: string, now = Date.now()) {
 const subject = resolveSubject(payload, symbol);
 const empty = {picked: [] as PickedEvent[], undated: 0, older: 0, future: 0, hasRecent: false, subject, foreign: subject.foreign};
 if (subject.foreign) return empty;
 const events = Array.isArray(payload?.events) ? payload.events : [];
 const recent: {event: any; rank: number; time: number}[] = [];
 let undated = 0;
 let older = 0;
 let future = 0;
 for (const event of events) {
  if (!isObject(event)) continue;
  const raw = text(event.published_at);
  const time = raw ? Date.parse(raw) : NaN;
  if (!raw || !Number.isFinite(time)) {
   undated += 1;
   continue;
  }
  if (time > now) {
   future += 1;
   continue;
  }
  if (time < now - WINDOW_DAYS * DAY) {
   older += 1;
   continue;
  }
  recent.push({event, rank: scopeRank(event, subject), time});
 }
 recent.sort((a, b) => a.rank - b.rank || b.time - a.time);
 const picked: PickedEvent[] = recent.slice(0, MAX_EVENTS).map(({event}) => {
  const background = text(event.matched_scope) === 'macro';
  return {event, background, scopeText: eventScopeText(event, subject)};
 });
 return {picked, undated, older, future, hasRecent: picked.length > 0, subject, foreign: false};
}

export type Impact = {
 ticker: string;
 has: boolean;
 headline: string;
 reason: string;
 horizon: string;
 basis: string;
 caveat: string;
 tone: string;
};

// 只投影后端已有的 stock_impacts 中 ticker === 当前 symbol 的 direction /
// reason / horizon；不转用 candidate_direction，也不从标题或数量编造方向。
// 只有“模型摘要评估 + 证据 matched + 未标记待核实/归档”才给出方向文案，
// 其余一律“尚不能判断方向”，并保留后端原因与依据标签。
export function impactProjection(event: any, symbol: string): Impact {
 const ticker = upper(symbol);
 const declared = upper(event?.ticker);
 if (declared && declared !== ticker) {
  return {ticker, has: false, headline: '尚不能判断', reason: '', horizon: '', basis: '', caveat: '事件数据不属于当前股票，不据此判断方向。', tone: ''};
 }
 const items = (Array.isArray(event?.stock_impacts) ? event.stock_impacts : []).filter((row: any) => upper(row?.ticker) === ticker);
 const item = items[0];
 if (!item) {
  return {ticker, has: false, headline: '尚不能判断', reason: '', horizon: '', basis: '', caveat: '还没有针对这只股票的影响标签，不据此判断方向。', tone: ''};
 }
 const basisKey = text(item.basis);
 const action = text(item.analysis_action);
 const evidence = text(item.model_evidence_status);
 const basis = basisKey === 'model_excerpt' ? '模型摘要评估' : basisKey === 'rule_screen' ? '规则初筛（非模型确认）' : '初筛（来源未标注）';
 const confirmed = ['watch','deep_research_candidate'].includes(action) &&
  (basisKey === 'model_excerpt' && evidence === 'matched' || basisKey === 'rule_screen' && ['matched','not_analyzed'].includes(evidence));
 const direction = DIRECTIONS[text(item.direction)] || '方向待判断';
 const caveats: string[] = [];
 if (action === 'verify') caveats.push('后端标记为待核实');
 if (action === 'archive') caveats.push('历史资料，不在当前观察窗');
 if (evidence === 'context_changed') caveats.push('分析上下文已变化');
 if (evidence === 'context_unknown') caveats.push('分析上下文不完整');
 if (evidence === 'not_analyzed') caveats.push('只有规则初筛，未经模型摘要核对');
 if (evidence === 'invalid') caveats.push('模型证据无效');
 if (evidence === 'ambiguous') caveats.push('模型证据存在歧义');
 if (!EVIDENCE_KNOWN.includes(evidence)) caveats.push(`模型证据状态未知（${evidence || '缺失'}）`);
 if (!ACTIONS_KNOWN.includes(action)) caveats.push(`处理建议未知（${action || '缺失'}）`);
 if (basisKey !== 'model_excerpt') caveats.push('结论来自规则初筛，不是模型确认');
 if (!confirmed) caveats.push('方向尚未确认，不据此判断涨跌');
 return {
  ticker,
  has: true,
  headline: confirmed ? direction : '尚不能判断方向',
  reason: text(item.reason) || '后端未提供原因说明',
  horizon: text(item.horizon) || '未提供时间尺度',
  basis,
  caveat: caveats.join('；') || '初筛/摘要评估，未经价格幅度校准',
  tone: confirmed ? (text(item.direction) === 'positive' ? 'up' : text(item.direction) === 'negative' ? 'down' : '') : '',
 };
}

// 每张卡给一条可执行的确认动作：优先后端已有 analysis_note，否则用固定兜底。
export function confirmationAction(event: any, symbol: string) {
 const point = (Array.isArray(event?.stock_impacts)?event.stock_impacts:[]).find((p:any)=>upper(p?.ticker)===upper(symbol));
 const note = text(point?.analysis_note);
 return note || '核对原始公告与完整上下文；现有材料不能确认价格方向';
}

// 深度页默认读当前 ticker 最新已保存任务：只认同一 ticker 的 deep_reports。
export function deepReportId(payload: any, symbol: string) {
 const ticker = upper(symbol);
 if (foreignPayload(payload, ticker)) return null;
 const rows = Array.isArray(payload?.deep_reports) ? payload.deep_reports : [];
 const same = rows.filter((row: any) => isObject(row) && typeof row.id === 'string' && row.id.trim() && upper(row.ticker) === ticker);
 same.sort((a: any, b: any) => (Date.parse(text(b.created_at)) || 0) - (Date.parse(text(a.created_at)) || 0));
 return same.length ? same[0].id : null;
}

export type ActiveJob = {id: string; ticker: string; mode: 'news' | 'deep'; status: string};

// 页面上已有的活跃任务（同 ticker + 已知 active 状态）只做跟踪/禁用新收费，
// 绝不自动创建新任务；旧 completed 或别的 ticker 不算 active。
export function activeReportJob(payload: any, symbol: string, mode: string): ActiveJob | null {
 const ticker = upper(symbol);
 if (!isObject(payload) || upper(payload.ticker) !== ticker) return null;
 const source = mode === 'deep' ? payload.deep_reports : payload.quick_reports;
 const rows = Array.isArray(source) ? source : [];
 const active = rows.filter((row: any) => isObject(row) && text(row.id) && upper(row.ticker) === ticker && isActiveStatus(text(row.status)));
 active.sort((a: any, b: any) => (Date.parse(text(b.created_at)) || 0) - (Date.parse(text(a.created_at)) || 0));
 return active.length ? {id: text(active[0].id), ticker, mode: mode === 'deep' ? 'deep' : 'news', status: text(active[0].status)} : null;
}

export type DeepView = {
 kind: 'loading' | 'running' | 'ready' | 'excerpt' | 'failed' | 'foreign' | 'invalid' | 'unknown' | 'error' | 'empty';
 status: string;
 summary: string;
 horizons: {horizon: string; direction: string; confirmation: string}[];
 generatedAt: string;
 note: string;
};

const HEADING = /^(#{1,6}\s|\*\*[^*\n]+\*\*\s*[:：]?$)/;

// 取报告第一段完整原段：不按长度截断、不切句、不拼多段，也不冒充自动总结。
export function firstCompleteParagraph(answer: any) {
 const body = text(answer);
 if (!body) return '';
 const paragraphs = body.split(/\n{2,}|\r\n{2,}/).map((part) => part.trim()).filter(Boolean);
 for (const paragraph of paragraphs) {
  const clean = paragraph.replace(/\s*\n\s*/g, ' ').trim();
  if (!clean || HEADING.test(clean)) continue;
  return clean;
 }
 return '';
}

// 任务投影必须同时匹配请求 id、ticker 和已知状态；未知/错 id 不能释放已接受任务，
// 也不能被当作“正在生成”或“已完成”。
export function deepSummary(task: any, symbol: string, error = '', expectedId = ''): DeepView {
 const ticker = upper(symbol);
 const base: DeepView = {kind: 'loading', status: '', summary: '', horizons: [], generatedAt: '', note: ''};
 if (error) return {...base, kind: 'error', note: `已保存报告读取失败：${error}`};
 if (!isObject(task)) return base;
 if (typeof task.id !== 'string' || !task.id.trim()) return {...base, kind: 'unknown', note: '任务回执缺少 id，不能当作已保存报告。'};
 const id = task.id.trim();
 const status = text(task.status);
 const generatedAt = text(task.finished_at) || text(task.created_at);
 if (expectedId && id !== expectedId) return {...base, kind: 'invalid', status, generatedAt, note: '任务回执 id 与当前请求不一致，已忽略；不能当作已完成，也不会释放这次任务。'};
 if (upper(task.ticker) !== ticker) return {...base, kind: 'foreign', status, generatedAt, note: '这份报告不属于当前股票，已忽略。'};
 if (!knownStatus(status)) {
  return {...base, kind: 'invalid', status, generatedAt, note: `任务状态无法识别（${status || '缺失'}），不能当作完成，也不能当作正在生成。`};
 }
 if (isActiveStatus(status)) return {...base, kind: 'running', status, generatedAt, note: '报告仍在生成，完成后自动显示，不会重复提交。'};
 if (status !== 'completed') {
  return {...base, kind: 'failed', status, generatedAt, note: status === 'failed' ? '上次生成失败，可重新发起一次新的解读。' : `任务状态：${status}，没有可展示的结论。`};
 }
 const result = isObject(task.result) ? task.result : null;
 const data = result && isObject(result.data) ? result.data : null;
 const structured = data && isObject(data.structured) ? data.structured : null;
 const summary = text(structured?.summary);
 if (summary) {
  const horizons = (Array.isArray(structured?.horizons) ? structured.horizons : [])
   .filter((row: any) => isObject(row) && text(row.horizon))
   .slice(0, 3)
   .map((row: any) => ({horizon: text(row.horizon), direction: DIRECTIONS[text(row.direction)] || text(row.direction) || '方向未提供', confirmation: text(row.confirmation) || '未提供确认条件'}));
  return {kind: 'ready', status, summary, horizons, generatedAt, note: '这是历史生成的解读，可能未覆盖后续事件，也不是当前价格预测。'};
 }
 const answer = firstCompleteParagraph(data?.answer);
 if (answer) return {...base, kind: 'excerpt', status, summary: answer, generatedAt, note: '历史报告摘录（未做结构化），完整内容在高级工具。'};
 return {...base, kind: 'empty', status, generatedAt, note: '这份报告没有可展示的结论，完整内容在高级工具。'};
}

export function fixedQuestion(symbol: string) {
 return `请用简短中文说明：1) 最近发生了什么；2) 这些事对${upper(symbol)}的价格可能有什么影响、成立条件和时间尺度；3) 接下来还需要确认什么。不要给出确定性涨跌预测或买卖建议。`;
}

// 自动使用当前展示的最多 3 条事件，不要求用户勾选。
export function actionEventIds(picked: PickedEvent[], max = MAX_EVENTS) {
 const ids: string[] = [];
 for (const item of Array.isArray(picked) ? picked : []) {
  const id = text(item?.event?.event_id);
  if (id && !ids.includes(id)) ids.push(id);
  if (ids.length >= max) break;
 }
 return ids;
}

export function evidenceLinks(event: any) {
 const rows = Array.isArray(event?.sources) ? event.sources : [];
 const out: {source: string; url: string; status: string}[] = [];
 for (const row of rows) {
  if (!isObject(row)) continue;
  const url = text(row.url);
  if (!/^https?:\/\//i.test(url)) continue;
  out.push({source: text(row.source) || '来源', url, status: text(row.status)});
  if (out.length >= 3) break;
 }
 const source = text(event?.source);
 if (source && !out.some((row) => row.source === source)) out.unshift({source, url: '', status: ''});
 return out.slice(0, 3);
}

export function sourceLabel(event: any) {
 const source = text(event?.source);
 if (source) return source;
 const first = evidenceLinks(event)[0];
 return first ? first.source : '来源未提供';
}

export type ReplayView = {kind: 'loading' | 'error' | 'unavailable' | 'stale' | 'foreign' | 'none' | 'validated'; headline: string; note: string; sourceLine: string};

// 只读 /signals 负载：envelope 的 ticker 必须与当前 symbol 一致；全局 status 或
// 其它 ticker 的回测都不能算通过。默认不给买卖建议、仓位或价格目标。
// 已审核回测还要求：ok、payload.status validated、run_id、codes 恰为 [TICKER.US]、interval 1D。
export function replayView(signals: any, symbol: string, error = ''): ReplayView {
 const ticker = upper(symbol);
 const empty = {headline: '', note: '', sourceLine: ''};
 if (error) return {...empty, kind: 'error', headline: `暂时读不到${ticker}的历史回放`, note: `回放数据刷新失败：${error}。没有数据时不能据此判断这次会上涨或下跌。`};
 if (!isObject(signals)) return {...empty, kind: 'loading', headline: '正在读取历史回放…', note: '只读取已保存的审核回测，不会自动发起回测。'};
 const status = text(signals.status);
 if (!['ok', 'stale', 'unavailable'].includes(status)) return {...empty, kind: 'error', headline: '回放数据状态无法识别', note: '未知状态不当作已验证，没有可用结论。'};
 const payload = isObject(signals.data) ? signals.data : null;
 if (!payload) return {...empty, kind: 'unavailable', headline: `还没有能用于${ticker}的已审核回放，不能据此判断这次会上涨或下跌`, note: '数据源没有返回回放内容。'};
 if (upper(payload.ticker) !== ticker) return {...empty, kind: 'foreign', headline: '回放数据与当前股票不一致，已忽略', note: `返回的是 ${upper(payload.ticker) || '未知标的'} 的数据，不能用于${ticker}。`};
 const sourceLine = text(payload.price_timestamp) ? `回放参考价源时间 ${text(payload.price_timestamp)}` : '';
 if (status === 'stale') return {...empty, kind: 'stale', sourceLine, headline: '回放数据是陈（过期缓存），不能据此判断这次事件', note: '陈价格证据只作历史参考，需要重新审核后才能用于当前判断。'};
 if (status === 'unavailable') return {...empty, kind: 'unavailable', sourceLine, headline: `还没有能用于${ticker}的已审核回放，不能据此判断这次会上涨或下跌`, note: '当前没有可用的价格证据。'};
 const rows = isObject(payload.validated_backtests) ? payload.validated_backtests : {};
 const match = Object.keys(rows).find((key) => {
  const row = rows[key];
  if (!isObject(row) || row.validated !== true || !text(row.run_id)) return false;
  const config = isObject(row.config) ? row.config : null;
  const codes = config && Array.isArray(config.codes) ? config.codes.map((code: any) => upper(code)) : [];
  return codes.length === 1 && codes[0] === `${ticker}.US` && text(config?.interval) === '1D';
 });
 const validated = status === 'ok' && text(payload.status) === 'validated' && !!match;
 if (!validated) return {...empty, kind: 'none', sourceLine, headline: `还没有能用于${ticker}的已审核回放，不能据此判断这次会上涨或下跌`, note: '策略候选不等于买卖建议；历史回测也不能证明这次事件会重演。'};
 return {...empty, kind: 'validated', sourceLine, headline: '已有匹配历史回测可供参考，但不代表这次事件会重演', note: '历史回测只说明过去的价格序列表现，是技术策略参考，不是对这次事件的因果验证。'};
}
