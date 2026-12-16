/**
 * 只读投影：把报价、路径涨跌、事件、宏观 regime、样本宽度与信号复盘合成「走势判断参考」。
 * 不写笔记、不生成交易指令；缺数保持未知。
 */

export type JudgmentTone = '偏多参考' | '偏空参考' | '观望' | '证据不足';

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function upper(value: unknown) {
  return typeof value === 'string' ? value.trim().toUpperCase() : '';
}

function text(value: unknown) {
  return typeof value === 'string' ? value.trim() : '';
}

/** 相对发布时间：扫描用，不替代源时间。 */
export function ageLabel(iso: string | null | undefined, nowMs = Date.now()) {
  if (!iso) return null;
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return null;
  const delta = Math.max(0, nowMs - ts);
  const mins = Math.floor(delta / 60000);
  if (mins < 1) return '刚刚';
  if (mins < 60) return `${mins} 分钟前`;
  // 与 etaLabel 一致：小时档四舍五入，避免 2h59m 显示成「2 小时前」
  const hours = Math.max(1, Math.round(delta / 3600000));
  if (hours < 48) return `${hours} 小时前`;
  return `${Math.max(1, Math.round(hours / 24))} 天前`;
}

/** 美股会话态：对齐看盘扫读，不伪造实时。 */
export function sessionLabel(session: unknown): string | null {
  const raw = upper(typeof session === 'string' ? session : text(session));
  if (!raw) return null;
  if (raw === 'CLOSED' || raw === 'HOLIDAY') return '休市';
  if (raw.includes('PRE') || raw === 'PREMARKET') return '盘前';
  if (raw.includes('POST') || raw.includes('AFTER') || raw === 'EXTENDED') return '盘后';
  if (raw.includes('REGULAR') || raw === 'OPEN' || raw === 'RTH') return '盘中';
  return null;
}

export function quoteSnapshot(quote: any) {
  const data = quote?.data || {};
  const regular = data.regular || data;
  const change = regular?.change_pct ?? data.change_pct;
  const clock = data.market_clock && typeof data.market_clock === 'object' ? data.market_clock : {};
  const clockSession = clock.session || data.session || null;
  const previousClose = finite(data.previous_close) ? data.previous_close
    : finite(regular?.previous_close) ? regular.previous_close
    : finite(regular?.reference) ? regular.reference
    : null;
  const dayHigh = finite(data.day_high) ? data.day_high : null;
  const dayLow = finite(data.day_low) ? data.day_low : null;
  const price = finite(regular?.price) ? regular.price : finite(data.price) ? data.price : null;
  let dayRangePos: number | null = null;
  if (price != null && dayHigh != null && dayLow != null && dayHigh > dayLow) {
    dayRangePos = ((price - dayLow) / (dayHigh - dayLow)) * 100;
  }
  const dayOpen = finite(data.day_open) ? data.day_open : null;
  let gapPct: number | null = null;
  if (dayOpen != null && previousClose != null && previousClose !== 0) {
    gapPct = ((dayOpen - previousClose) / previousClose) * 100;
  }
  const extended = data.extended && typeof data.extended === 'object' ? data.extended : null;
  const extPrice = extended && finite(extended.price) ? Number(extended.price) : null;
  const extChange = extended && finite(extended.change_pct) ? Number(extended.change_pct) : null;
  const extSession = extended ? (extended.session || null) : null;
  const showExtended = extPrice != null && (price == null || Math.abs(extPrice - price) > 1e-6 || sessionLabel(extSession) === '盘前' || sessionLabel(extSession) === '盘后');
  let fromOpenPct: number | null = null;
  if (price != null && dayOpen != null && dayOpen !== 0) {
    fromOpenPct = ((price - dayOpen) / dayOpen) * 100;
  }
  let distHighPct: number | null = null;
  let distLowPct: number | null = null;
  if (price != null && dayHigh != null && dayHigh !== 0) {
    distHighPct = ((price - dayHigh) / dayHigh) * 100;
  }
  if (price != null && dayLow != null && dayLow !== 0) {
    distLowPct = ((price - dayLow) / dayLow) * 100;
  }
  return {
    price,
    change_pct: finite(change) ? change : null,
    previous_close: previousClose,
    day_open: dayOpen,
    day_high: dayHigh,
    day_low: dayLow,
    day_range_pos: dayRangePos,
    from_open_pct: fromOpenPct,
    dist_high_pct: distHighPct,
    dist_low_pct: distLowPct,
    gap_pct: gapPct,
    extended_price: showExtended ? extPrice : null,
    extended_change_pct: showExtended ? extChange : null,
    extended_session_label: showExtended ? sessionLabel(extSession) : null,
    name: typeof data.name === 'string' && data.name.trim() ? data.name.trim() : null,
    exchange: typeof data.listing_exchange === 'string' ? data.listing_exchange : null,
    currency: typeof data.currency === 'string' ? data.currency : null,
    status: quote?.status || 'unavailable',
    source: quote?.source || null,
    timestamp: data.regular?.timestamp || quote?.timestamp || null,
    retrieved_at: typeof quote?.retrieved_at === 'string' ? quote.retrieved_at : null,
    source_time_note: typeof data.source_time_note === 'string' ? data.source_time_note : null,
    session: clockSession,
    session_label: sessionLabel(clockSession),
    next_regular_open: typeof clock.next_regular_open === 'string' ? clock.next_regular_open : null,
    date_et: typeof clock.date_et === 'string' ? clock.date_et : null,
  };
}

/** 大盘指数脉搏：SPY/QQQ/DIA/IWM 快扫，对齐 OpenStock/TV 指数条。 */
export function indexPulseBrief(overview: any, prefer = ['SPY', 'QQQ', 'DIA', 'IWM']) {
  const rows = Array.isArray(overview?.data?.indices) ? overview.data.indices
    : Array.isArray(overview?.indices) ? overview.indices
    : [];
  const byTicker = new Map<string, any>();
  for (const row of rows) {
    const data = row?.data || row || {};
    const ticker = upper(data.ticker || data.symbol);
    if (ticker) byTicker.set(ticker, data);
  }
  const items = prefer.map((id) => {
    const data = byTicker.get(upper(id));
    if (!data) return null;
    const regular = data.regular || data;
    const change = finite(regular?.change_pct) ? Number(regular.change_pct)
      : finite(data.change_pct) ? Number(data.change_pct)
      : null;
    const price = finite(regular?.price) ? Number(regular.price)
      : finite(data.price) ? Number(data.price)
      : null;
    return {
      ticker: upper(id),
      name: typeof data.name === 'string' ? data.name : null,
      price,
      change_pct: change,
    };
  }).filter(Boolean) as {ticker: string; name: string | null; price: number | null; change_pct: number | null}[];
  return {
    items,
    note: items.length
      ? '指数脉搏取自 overview 常规时段涨跌；不等于个股方向。'
      : '指数脉搏暂不可用。',
  };
}

/** 分时路径：近段 1m 收盘序列，用于「今日」观感；不编造。 */
export function sessionPathSummary(history1m: any) {
  const bars = Array.isArray(history1m?.data?.bars) ? history1m.data.bars
    : Array.isArray(history1m?.bars) ? history1m.bars
    : [];
  const closes = bars
    .map((b: any) => finite(b?.close) ? Number(b.close) : null)
    .filter((v: number | null): v is number => v != null);
  const spark = closes.slice(-240);
  const windowBars = bars.slice(-Math.max(spark.length, 0));
  const highs = windowBars.map((b: any) => finite(b?.high) ? Number(b.high) : finite(b?.close) ? Number(b.close) : null)
    .filter((v: number | null): v is number => v != null);
  const lows = windowBars.map((b: any) => finite(b?.low) ? Number(b.low) : finite(b?.close) ? Number(b.close) : null)
    .filter((v: number | null): v is number => v != null);
  if (spark.length < 2) {
    return {
      status: history1m?.status || 'unavailable',
      source: history1m?.source || history1m?.data?.source || null,
      bar_count: spark.length,
      spark,
      session_change_pct: null as number | null,
      session_high: highs.length ? Math.max(...highs) : null,
      session_low: lows.length ? Math.min(...lows) : null,
    };
  }
  const first = spark[0];
  const last = spark[spark.length - 1];
  return {
    status: history1m?.status || 'ok',
    source: history1m?.source || history1m?.data?.source || null,
    bar_count: spark.length,
    spark,
    session_change_pct: first ? ((last - first) / first) * 100 : null,
    session_high: highs.length ? Math.max(...highs) : null,
    session_low: lows.length ? Math.min(...lows) : null,
  };
}

/** 距日程多久：扫读用，不编造精确开盘 bell。 */
export function etaLabel(iso: string | null | undefined, nowMs = Date.now()) {
  if (!iso) return null;
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return null;
  const delta = ts - nowMs;
  if (delta <= 0) return '已过或临近';
  const mins = Math.floor(delta / 60000);
  if (mins < 60) return `约 ${Math.max(1, mins)} 分钟后`;
  // 近整点用四舍五入，避免 2h59m 显示成「约 2 小时后」
  const hours = Math.max(1, Math.round(delta / 3600000));
  if (hours < 48) return `约 ${hours} 小时后`;
  return `约 ${Math.max(1, Math.round(hours / 24))} 天后`;
}

/** ETF/公司身份：只读 registry，缺则未知。 */
export function instrumentIdentityBrief(payload: any, symbol: string) {
  const ticker = upper(symbol);
  const items = payload?.items || payload?.data?.items || {};
  const row = items && typeof items === 'object' ? items[ticker] : null;
  if (!row || typeof row !== 'object') {
    return {
      available: false as const,
      asset_type: null as string | null,
      underlying: null as string | null,
      note: null as string | null,
      related: [] as string[],
    };
  }
  const underlying = upper(row.underlying) || null;
  const related = Array.isArray(row.related_symbols)
    ? row.related_symbols.map((s: any) => upper(s)).filter(Boolean)
    : [];
  return {
    available: true as const,
    asset_type: typeof row.asset_type === 'string' ? row.asset_type : null,
    underlying: underlying && underlying !== ticker ? underlying : null,
    note: typeof row.note === 'string' ? row.note : null,
    related: related.filter((s: string) => s && s !== ticker).slice(0, 4),
  };
}

/** 临近日历：只读 upcoming；缺公司专属时仍可展示宏观。 */
export function calendarUpcoming(calendar: any, limit = 3, nowMs = Date.now()) {
  const events = Array.isArray(calendar?.events) ? calendar.events
    : Array.isArray(calendar?.data?.events) ? calendar.data.events
    : [];
  const horizon = nowMs - 6 * 3600 * 1000;
  const rows = events.map((event: any) => {
    const when = event?.scheduled_at || event?.published_at || null;
    const ts = typeof when === 'string' ? Date.parse(when) : NaN;
    return {
      id: event?.id || null,
      title: typeof event?.title === 'string' ? event.title : '（无标题）',
      scheduled_at: typeof when === 'string' ? when : null,
      scope: typeof event?.scope === 'string' ? event.scope : null,
      importance: event?.importance ?? null,
      ts: Number.isFinite(ts) ? ts : null,
      eta: typeof when === 'string' ? etaLabel(when, nowMs) : null,
    };
  }).filter((row: {ts: number | null}) => row.ts != null && (row.ts as number) >= horizon);
  rows.sort((a: {ts: number | null}, b: {ts: number | null}) => (a.ts as number) - (b.ts as number));
  const company = rows.filter((r: {scope: string | null}) => r.scope && r.scope !== 'macro');
  const pool = company.length ? company : rows;
  // 保持时间顺序扫读；高重要只打标，不抢占更近事项。
  const picked = pool.slice(0, limit).map((row: any) => ({
    ...row,
    importance_label: String(row.importance || '') === 'high' ? '高重要' : null,
  }));
  return {
    items: picked,
    note: company.length
      ? '优先展示与个股相关的临近事项。'
      : '当前日历以宏观发布为主；未编造个股专属日程。',
  };
}

/** 判断页数据新鲜度扫读：只拼已有取得时间，不伪造实时。 */
export function judgmentFreshness(input: {
  quote_status?: string | null;
  quote_retrieved_at?: string | null;
  sentiment_observed_at?: string | null;
  pulse_retrieved_at?: string | null;
}, nowMs = Date.now()) {
  const bits: string[] = [];
  if (input.quote_status === 'stale') bits.push('报价陈（过期缓存）');
  else if (input.quote_retrieved_at) {
    const age = ageLabel(input.quote_retrieved_at, nowMs);
    if (age) bits.push(`报价取得 ${age}`);
  }
  if (input.sentiment_observed_at) {
    const age = ageLabel(input.sentiment_observed_at, nowMs);
    if (age) bits.push(`情绪观察 ${age}`);
  }
  if (input.pulse_retrieved_at) {
    const age = ageLabel(input.pulse_retrieved_at, nowMs);
    if (age) bits.push(`脉搏取得 ${age}`);
  }
  return {
    line: bits.length ? bits.join(' · ') : null,
    bits,
  };
}

/** 日线路径摘要：近 N 日收盘涨跌与样本高低位置；不补 0。 */
export function pathSummary(history: any) {
  const bars = Array.isArray(history?.data?.bars) ? history.data.bars
    : Array.isArray(history?.bars) ? history.bars
    : [];
  const closes = bars
    .map((b: any) => finite(b?.close) ? Number(b.close) : null)
    .filter((v: number | null): v is number => v != null);
  const volumes = bars
    .map((b: any) => finite(b?.volume) && Number(b.volume) >= 0 ? Number(b.volume) : null)
    .filter((v: number | null): v is number => v != null);
  const spark = closes.slice(-40);
  const ret = (n: number) => {
    if (closes.length < n + 1) return null;
    const a = closes[closes.length - 1 - n];
    const b = closes[closes.length - 1];
    if (!a || a === 0) return null;
    return ((b - a) / a) * 100;
  };
  let volume_ratio: number | null = null;
  let last_volume: number | null = null;
  if (volumes.length >= 21) {
    const last = volumes[volumes.length - 1];
    const avg = volumes.slice(-21, -1).reduce((a: number, b: number) => a + b, 0) / 20;
    last_volume = last;
    volume_ratio = avg > 0 ? last / avg : null;
  }
  const highs = bars
    .map((b: any) => finite(b?.high) ? Number(b.high) : finite(b?.close) ? Number(b.close) : null)
    .filter((v: number | null): v is number => v != null);
  const lows = bars
    .map((b: any) => finite(b?.low) ? Number(b.low) : finite(b?.close) ? Number(b.close) : null)
    .filter((v: number | null): v is number => v != null);
  const range_high = highs.length ? Math.max(...highs) : null;
  const range_low = lows.length ? Math.min(...lows) : null;
  const last_close = closes.length ? closes[closes.length - 1] : null;
  let range_pos: number | null = null;
  let range_label: string | null = null;
  if (last_close != null && range_high != null && range_low != null && range_high > range_low) {
    range_pos = ((last_close - range_low) / (range_high - range_low)) * 100;
    if (range_pos >= 90) range_label = '接近样本高位';
    else if (range_pos <= 10) range_label = '接近样本低位';
    else range_label = '样本高低中段';
  }
  return {
    status: history?.status || (closes.length ? 'ok' : 'unavailable'),
    source: history?.source || history?.data?.source || null,
    bar_count: closes.length,
    spark,
    ret_1d: ret(1),
    ret_5d: ret(5),
    ret_20d: ret(20),
    last_close,
    last_volume,
    volume_ratio,
    range_high,
    range_low,
    range_pos,
    range_label,
    range_bars: highs.length && lows.length ? Math.min(highs.length, lows.length) : 0,
  };
}

/** 相对近20日均价位置：TradingView 式弱提示，非信号。 */
export function maContext(path: ReturnType<typeof pathSummary> | null) {
  const spark = path?.spark || [];
  if (spark.length < 20) {
    return {
      available: false as const,
      ma20: null as number | null,
      last: null as number | null,
      distance_pct: null as number | null,
      label: null as string | null,
      note: '日线不足 20 根，暂不算相对均价位置。',
    };
  }
  const window = spark.slice(-20);
  const ma20 = window.reduce((a: number, b: number) => a + b, 0) / window.length;
  const last = window[window.length - 1];
  if (!ma20) {
    return {
      available: false as const,
      ma20: null,
      last: null,
      distance_pct: null,
      label: null,
      note: '均价分母无效，跳过。',
    };
  }
  const distance_pct = ((last - ma20) / ma20) * 100;
  let label = '接近近20日均价';
  if (distance_pct >= 2) label = '收盘高于近20日均价';
  else if (distance_pct <= -2) label = '收盘低于近20日均价';
  return {
    available: true as const,
    ma20,
    last,
    distance_pct,
    label,
    note: '相对近20日简单均价，非策略信号。',
  };
}

/** 相对基准强弱：个股近5日 − 基准近5日；缺一侧则未知。另附近1日 α（可单独缺失）。 */
export function relativeStrength(path: ReturnType<typeof pathSummary> | null, benchmark: ReturnType<typeof pathSummary> | null, benchSymbol = 'SPY') {
  const alpha1 = (path?.ret_1d != null && benchmark?.ret_1d != null)
    ? path.ret_1d - benchmark.ret_1d
    : null;
  if (!path || path.ret_5d == null || !benchmark || benchmark.ret_5d == null) {
    return {
      available: false as const,
      bench: benchSymbol,
      stock_5d: path?.ret_5d ?? null,
      bench_5d: benchmark?.ret_5d ?? null,
      alpha_5d: null as number | null,
      alpha_1d: alpha1,
      label: null as string | null,
      note: `相对 ${benchSymbol} 的近5日强弱暂不可算（缺日线样本）。`,
    };
  }
  const alpha = path.ret_5d - benchmark.ret_5d;
  let label = '与基准大致同步';
  if (alpha >= 1.5) label = `近5日强于 ${benchSymbol}`;
  else if (alpha <= -1.5) label = `近5日弱于 ${benchSymbol}`;
  return {
    available: true as const,
    bench: benchSymbol,
    stock_5d: path.ret_5d,
    bench_5d: benchmark.ret_5d,
    alpha_5d: alpha,
    alpha_1d: alpha1,
    label,
    note: `相对强弱 = 个股近5日 − ${benchSymbol} 近5日；样本统计，非因果。`,
  };
}

/** 标题情绪：只用后端已给 score；不编造。 */
export function newsSentimentBrief(news: any) {
  const data = news?.data || news || {};
  const sentiment = data.sentiment || {};
  const score = finite(sentiment.score) ? Number(sentiment.score)
    : finite(data.score) ? Number(data.score)
    : null;
  let label: string | null = null;
  if (score != null) {
    if (score >= 0.15) label = '偏正面标题情绪';
    else if (score <= -0.15) label = '偏负面标题情绪';
    else label = '标题情绪中性附近';
  }
  const chip_label = score == null ? null
    : score >= 0.15 ? '偏正面'
    : score <= -0.15 ? '偏负面'
    : '中性';
  const scope = typeof sentiment.scope === 'string' ? sentiment.scope
    : typeof sentiment.note === 'string' ? sentiment.note
    : '标题情绪不等于股价方向；只反映已采样新闻文本。';
  const trend = Array.isArray(data.trend_7d) ? data.trend_7d
    : Array.isArray(data.trend_24h) ? data.trend_24h
    : [];
  const trendScores = trend
    .map((row: any) => finite(row?.score) ? Number(row.score) : null)
    .filter((v: number | null): v is number => v != null);
  const window = trendScores.slice(-14);
  let trend_delta: number | null = null;
  let trend_delta_label: string | null = null;
  if (window.length >= 4) {
    const earlier = window.slice(0, Math.max(1, Math.floor(window.length / 3)));
    const later = window.slice(-Math.max(1, Math.floor(window.length / 3)));
    const avg = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
    trend_delta = avg(later) - avg(earlier);
    if (trend_delta >= 0.05) trend_delta_label = '近段标题情绪回升';
    else if (trend_delta <= -0.05) trend_delta_label = '近段标题情绪转弱';
    else trend_delta_label = '近段标题情绪变化不大';
  }
  const lastTrend = trend.length ? trend[trend.length - 1] : null;
  const observed_at = typeof lastTrend?.time === 'string' ? lastTrend.time : null;
  return {
    score,
    label,
    chip_label,
    model: typeof sentiment.model === 'string' ? sentiment.model : null,
    note: scope,
    item_count: Array.isArray(data.items) ? data.items.length : null,
    trend_scores: window,
    trend_delta,
    trend_delta_label,
    trend_note: typeof data.trend_note === 'string' ? data.trend_note : null,
    observed_at,
  };
}

function eventDirection(event: any, symbol: string): {direction: string | null; why: string | null; confirm: string | null; tone: string} {
  const ticker = upper(symbol);
  const impacts = Array.isArray(event?.stock_impacts) ? event.stock_impacts : [];
  const item = impacts.find((row: any) => upper(row?.ticker) === ticker);
  if (item) {
    const basisKey = text(item.basis);
    const action = text(item.analysis_action);
    const evidence = text(item.model_evidence_status);
    const confirmed = ['watch', 'deep_research_candidate'].includes(action) && (
      (basisKey === 'model_excerpt' && evidence === 'matched')
      || (basisKey === 'rule_screen' && ['matched', 'not_analyzed'].includes(evidence))
    );
    const raw = text(item.direction).toLowerCase();
    if (confirmed && (raw === 'positive' || raw === 'negative' || raw === 'neutral')) {
      return {
        direction: raw === 'positive' ? '偏利多（已确认标签）' : raw === 'negative' ? '偏利空（已确认标签）' : '中性（已确认标签）',
        why: text(item.reason) || null,
        confirm: text(item.analysis_note) || null,
        tone: raw === 'positive' ? 'up' : raw === 'negative' ? 'down' : '',
      };
    }
    return {
      direction: '尚不能判断方向',
      why: text(item.reason) || null,
      confirm: text(item.analysis_note) || '方向未确认，不据此判断涨跌',
      tone: '',
    };
  }
  const impact = event?.impact || event?.news_impact || {};
  const direction = impact?.direction || impact?.label || event?.direction;
  return {
    direction: typeof direction === 'string' ? direction : null,
    why: typeof impact?.summary === 'string' ? impact.summary
      : typeof event?.summary === 'string' ? event.summary
      : null,
    confirm: typeof impact?.next_check === 'string' ? impact.next_check
      : typeof event?.next_check === 'string' ? event.next_check
      : null,
    tone: '',
  };
}

/** 大事扫读桶：近 18 小时算「今天」；对齐盯盘「今日要紧事」习惯，不伪造日历归属。 */
export function eventDayBucket(iso: string | null | undefined, nowMs = Date.now()): 'today' | 'earlier' | 'unknown' {
  if (!iso) return 'unknown';
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return 'unknown';
  if (nowMs - ts <= 18 * 3600 * 1000) return 'today';
  return 'earlier';
}

export function eventBriefs(intelligence: any, symbol: string, limit = 5) {
  const ticker = upper(symbol);
  if (!intelligence || upper(intelligence.ticker) !== ticker) return [];
  const events = Array.isArray(intelligence.events) ? intelligence.events : [];
  const scoped = events.filter((event: any) => {
    const scope = text(event?.matched_scope || event?.scope).toLowerCase();
    return !scope || ['company', 'underlying', 'unlabeled', 'ticker', ticker.toLowerCase()].includes(scope);
  });
  const pool = scoped.length ? scoped : events;
  const ranked = [...pool].sort((a: any, b: any) => {
    const ta = Date.parse(a?.published_at || a?.first_seen_at || '') || 0;
    const tb = Date.parse(b?.published_at || b?.first_seen_at || '') || 0;
    return tb - ta;
  });
  return ranked.slice(0, limit).map((event: any) => {
    const dir = eventDirection(event, ticker);
    const published_at = event?.published_at || event?.first_seen_at || null;
    return {
      event_id: event?.event_id || event?.id || null,
      title: typeof event?.title === 'string' ? event.title : '（无标题）',
      published_at,
      age: ageLabel(typeof published_at === 'string' ? published_at : null),
      day_bucket: eventDayBucket(typeof published_at === 'string' ? published_at : null),
      source: event?.source || (Array.isArray(event?.sources) ? event.sources[0]?.name : null) || null,
      scope: typeof event?.matched_scope === 'string' ? event.matched_scope
        : typeof event?.scope === 'string' ? event.scope
        : null,
      direction: dir.direction,
      why: dir.why,
      confirm: dir.confirm,
      tone: dir.tone,
    };
  });
}

/** 宏观标签中文扫读（研究标签，非仓位指令）。 */
export function regimeLabelZh(regime: unknown): string {
  const key = String(regime || '').toLowerCase();
  const map: Record<string, string> = {
    risk_on: '偏风险偏好',
    risk_off: '偏避险',
    volatility_stress: '波动压力',
    mixed: '混合',
    unknown: '未知',
  };
  return map[key] || (typeof regime === 'string' && regime ? regime : '未知');
}

/** 样本宽度语气中文。 */
export function breadthToneLabelZh(tone: unknown): string {
  const key = String(tone || '').toLowerCase();
  const map: Record<string, string> = {
    risk_on_sample: '样本偏强',
    risk_off_sample: '样本偏弱',
    mixed_sample: '样本混合',
    neutral_sample: '样本中性',
  };
  return map[key] || (typeof tone === 'string' && tone ? tone : '宽度未提供');
}

export function marketContext(regime: any, breadth: any) {
  const regimeData = regime?.data || regime || {};
  const breadthData = breadth?.data || breadth || {};
  const regimeKey = typeof regimeData.regime === 'string' ? regimeData.regime : 'unknown';
  const breadthTone = typeof breadthData.tone === 'string' ? breadthData.tone : null;
  return {
    regime: regimeKey,
    regime_label: regimeLabelZh(regimeKey),
    regime_confidence: finite(regimeData.confidence) ? regimeData.confidence : null,
    regime_reasons: Array.isArray(regimeData.reasons) ? regimeData.reasons.slice(0, 3) : [],
    breadth_tone: breadthTone,
    breadth_tone_label: breadthToneLabelZh(breadthTone),
    breadth_ratio: finite(breadthData.breadth_ratio) ? breadthData.breadth_ratio : null,
    breadth_scope: breadthData.scope || 'source-covered sample',
  };
}

/** 样本板块强弱扫读（来自 market-breadth sector_leaders，非个股归因）。 */
export function sectorLeadersBrief(breadth: any, limit = 3) {
  const data = breadth?.data || breadth || {};
  const rows = Array.isArray(data.sector_leaders) ? data.sector_leaders : [];
  const items = rows
    .map((row: any) => ({
      name: typeof row?.name === 'string' ? row.name : null,
      change_pct: finite(row?.change_pct) ? Number(row.change_pct) : null,
      count: finite(row?.count) ? Number(row.count) : null,
    }))
    .filter((row: {name: string | null}) => !!row.name)
    .sort((a: {change_pct: number | null}, b: {change_pct: number | null}) => (b.change_pct ?? -Infinity) - (a.change_pct ?? -Infinity))
    .slice(0, Math.max(0, limit));
  return {
    items: items as {name: string; change_pct: number | null; count: number | null}[],
    note: items.length
      ? '板块强弱取自覆盖样本，不等于个股所属板块表现。'
      : '板块强弱暂不可用。',
  };
}

/** 顶部收起时仍可用的市场脉搏：VIX / 期限结构 / 信用。 */
export function marketPulseBrief(sentiment: any) {
  const items = Array.isArray(sentiment?.data?.items) ? sentiment.data.items
    : Array.isArray(sentiment?.items) ? sentiment.items
    : [];
  const byId = (id: string) => items.find((i: any) => i?.id === id) || null;
  const pick = (id: string) => {
    const row = byId(id);
    if (!row) return null;
    return {
      id,
      label: typeof row.label === 'string' ? row.label : id,
      value: finite(row.value) ? Number(row.value) : null,
      change_pct: finite(row.change_pct) ? Number(row.change_pct) : null,
      status: row.status || null,
      as_of: typeof row.as_of === 'string' ? row.as_of : null,
      retrieved_at: typeof row.retrieved_at === 'string' ? row.retrieved_at : null,
      source: typeof row.source === 'string' ? row.source : null,
    };
  };
  const vix = pick('vix');
  const term = pick('term');
  const credit = pick('credit');
  let note = '市场脉搏为源观察指标，不是个股预测。';
  if (vix?.value != null) {
    if (vix.value >= 30) note = 'VIX 偏高：波动压力上升，判断宜降权；非个股方向信号。';
    else if (vix.value <= 15) note = 'VIX 偏低：波动偏平静，亦不等于趋势确认。';
  }
  const asOfBits = [vix?.as_of && `VIX as_of ${vix.as_of}`, vix?.source].filter(Boolean);
  if (asOfBits.length) note = `${note}（${asOfBits.join(' · ')}）`;
  return {vix, term, credit, note};
}

export function signalBrief(postmortem: any) {
  const data = postmortem?.data || postmortem || {};
  return {
    action: data.action || 'HOLD',
    status: data.status || null,
    hold_reasons: Array.isArray(data.hold_reasons) ? data.hold_reasons.slice(0, 4) : [],
    evidence_gaps: Array.isArray(data.evidence_gaps) ? data.evidence_gaps : [],
  };
}

/** 只读投影已有快析/深研：不触发新的收费调用。 */
export function modelReferenceBrief(intelligence: any, symbol: string) {
  const ticker = upper(symbol);
  const reports = [
    ...(Array.isArray(intelligence?.quick_reports) ? intelligence.quick_reports : []),
    ...(Array.isArray(intelligence?.deep_reports) ? intelligence.deep_reports : []),
  ].filter((r: any) => upper(r?.ticker) === ticker && r?.status === 'completed' && r?.result);
  if (!reports.length) {
    return {
      available: false as const,
      summary: null as string | null,
      direction: null as string | null,
      model: null as string | null,
      finished_at: null as string | null,
      note: '暂无已保存的模型解析。不会在此页自动发起收费分析。',
    };
  }
  const latest = [...reports].sort((a: any, b: any) => {
    const ta = Date.parse(a.finished_at || a.created_at || '') || 0;
    const tb = Date.parse(b.finished_at || b.created_at || '') || 0;
    return tb - ta;
  })[0];
  const impacts = Array.isArray(latest.result?.stock_impacts) ? latest.result.stock_impacts : [];
  const hit = impacts.find((p: any) => upper(p?.ticker) === ticker);
  const raw = text(hit?.direction).toLowerCase();
  let direction: string | null = null;
  if (raw === 'positive') direction = '偏多标签（历史解析）';
  else if (raw === 'negative') direction = '偏空标签（历史解析）';
  else if (raw === 'uncertain' || raw === 'neutral') direction = '方向未定（历史解析）';
  else if (raw) direction = raw;
  const finished_at = latest.finished_at || latest.created_at || null;
  const age = ageLabel(finished_at);
  const ageMs = finished_at ? Date.now() - Date.parse(finished_at) : NaN;
  const stale_days = Number.isFinite(ageMs) ? ageMs / 86400000 : null;
  let freshness_note = '以下为已保存解析只读回放；不会自动重新调用模型。';
  if (stale_days != null && stale_days >= 7) {
    freshness_note = `历史解析已较旧（约 ${age}）；仅作回放，不代表今日结论。不会自动重新调用模型。`;
  } else if (age) {
    freshness_note = `以下为已保存解析只读回放（${age}）；不会自动重新调用模型。`;
  }
  return {
    available: true as const,
    summary: typeof latest.result?.summary === 'string' ? latest.result.summary : null,
    direction,
    model: typeof latest.model === 'string' ? latest.model : null,
    finished_at,
    age,
    stale_days,
    note: freshness_note,
  };
}

/** 合成走势参考：规则透明，不做黑箱预测。 */
export function synthesizeJudgment(input: {
  quote: ReturnType<typeof quoteSnapshot>;
  events: ReturnType<typeof eventBriefs>;
  market: ReturnType<typeof marketContext>;
  signal: ReturnType<typeof signalBrief>;
  path?: ReturnType<typeof pathSummary> | null;
  session?: ReturnType<typeof sessionPathSummary> | null;
  relative?: ReturnType<typeof relativeStrength> | null;
  ma?: ReturnType<typeof maContext> | null;
  sentiment?: ReturnType<typeof newsSentimentBrief> | null;
  pulse?: ReturnType<typeof marketPulseBrief> | null;
}): {tone: JudgmentTone; headline: string; bullets: string[]; caution: string[]} {
  const bullets: string[] = [];
  const caution: string[] = [];
  const pushCaution = (line: string) => {
    if (!caution.includes(line)) caution.push(line);
  };
  let score = 0;
  let evidence = 0;

  if (input.quote.change_pct != null) {
    evidence += 1;
    if (input.quote.change_pct > 1) { score += 1; bullets.push(`近时报价涨幅约 ${input.quote.change_pct.toFixed(2)}%（仅反映已取到报价，不等于趋势确认）`); }
    else if (input.quote.change_pct < -1) { score -= 1; bullets.push(`近时报价跌幅约 ${input.quote.change_pct.toFixed(2)}%（仅反映已取到报价）`); }
    else bullets.push(`近时报价涨跌约 ${input.quote.change_pct.toFixed(2)}%，波动不大`);
  } else {
    pushCaution(input.quote.status === 'unavailable' && input.quote.price == null ? '报价同步中或暂不可用，价格侧暂不作结论' : '报价缺失或不可用，价格侧证据不足');
  }
  if (input.quote.status === 'stale') pushCaution('报价为陈（过期缓存），判断需降权');

  const staleSession = input.session?.status === 'stale';
  const stalePath = input.path?.status === 'stale';
  if (staleSession || stalePath) {
    pushCaution([staleSession && '分时', stalePath && '日线'].filter(Boolean).join('、') + '为过期缓存，仅供回看，不参与评分');
  }
  const session = staleSession ? null : input.session;
  if (session && session.session_change_pct != null && session.bar_count >= 10) {
    evidence += 1;
    bullets.push(`近段分时约 ${session.session_change_pct.toFixed(2)}%（1m 收盘序列片段，非完整交易日保证）`);
    if (session.session_change_pct > 1) score += 1;
    if (session.session_change_pct < -1) score -= 1;
  }
  if (
    session?.session_high != null
    && session?.session_low != null
    && input.quote.price != null
    && session.session_high > session.session_low
  ) {
    const span = session.session_high - session.session_low;
    const dayPos = ((input.quote.price - session.session_low) / span) * 100;
    bullets.push(`报价落在近段高低区间约 ${dayPos.toFixed(0)}% 位置（高 ${session.session_high.toFixed(2)} / 低 ${session.session_low.toFixed(2)}）`);
  }

  const path = stalePath ? null : input.path;
  if (path && path.bar_count >= 6) {
    evidence += 1;
    const parts: string[] = [];
    if (path.ret_1d != null) parts.push(`近1日约 ${path.ret_1d.toFixed(2)}%`);
    if (path.ret_5d != null) parts.push(`近5日约 ${path.ret_5d.toFixed(2)}%`);
    if (path.ret_20d != null) parts.push(`近20日约 ${path.ret_20d.toFixed(2)}%`);
    if (parts.length) {
      bullets.push(`日线路径：${parts.join('；')}（收盘序列，非预测）`);
      if (path.ret_5d != null && path.ret_5d > 2) score += 1;
      if (path.ret_5d != null && path.ret_5d < -2) score -= 1;
    }
    if (path.range_pos != null && path.range_label && path.range_bars >= 60) {
      bullets.push(
        `${path.range_label}（近 ${path.range_bars} 根日线高低约 ${path.range_pos.toFixed(0)}%；高 ${path.range_high?.toFixed(2)} / 低 ${path.range_low?.toFixed(2)}，非预测）`,
      );
      if (path.range_pos >= 90) score += 0; // 仅观察，不因高位自动加分
    }
  } else if (path && path.bar_count > 0 && path.bar_count < 6) {
    pushCaution('日线样本过短，路径涨跌仅作弱参考');
  } else if (path) {
    pushCaution('日线历史未就绪，暂无路径涨跌摘要');
  }

  if (input.quote.extended_price != null && input.quote.extended_session_label) {
    evidence += 1;
    const extPct = input.quote.extended_change_pct;
    bullets.push(
      `${input.quote.extended_session_label}报价 ${input.quote.extended_price.toFixed(2)}`
      + (extPct != null ? `（相对参考 ${extPct >= 0 ? '+' : ''}${extPct.toFixed(2)}%）` : '')
      + '；与常规时段分开看',
    );
  }
  if (input.quote.gap_pct != null && Math.abs(input.quote.gap_pct) >= 0.3) {
    evidence += 1;
    bullets.push(
      `开盘相对昨收跳空约 ${input.quote.gap_pct >= 0 ? '+' : ''}${input.quote.gap_pct.toFixed(2)}%（开 ${input.quote.day_open?.toFixed(2) ?? '—'} / 昨收 ${input.quote.previous_close?.toFixed(2) ?? '—'}）`,
    );
  }

  const relative = stalePath ? null : input.relative;
  if (relative?.available && relative.alpha_5d != null) {
    evidence += 1;
    bullets.push(`${relative.label}（α≈${relative.alpha_5d.toFixed(2)}pct；${relative.note}）`);
    if (relative.alpha_5d >= 1.5) score += 1;
    if (relative.alpha_5d <= -1.5) score -= 1;
  }

  const ma = stalePath ? null : input.ma;
  if (ma?.available && ma.distance_pct != null) {
    evidence += 1;
    bullets.push(`${ma.label}（距均价 ${ma.distance_pct.toFixed(2)}%；${ma.note}）`);
    if (ma.distance_pct >= 2) score += 1;
    if (ma.distance_pct <= -2) score -= 1;
  }

  if (path && path.volume_ratio != null) {
    evidence += 1;
    let volLabel = '量能大致正常';
    if (path.volume_ratio >= 1.5) volLabel = '相对放量';
    else if (path.volume_ratio <= 0.6) volLabel = '相对缩量';
    bullets.push(`${volLabel}：最近一日成交量约为近20日均量的 ${path.volume_ratio.toFixed(2)} 倍（量能观察，非方向确认）`);
  }

  const dirs = input.events.map((e: {direction: string | null}) => String(e.direction || '').toLowerCase());
  const pos = dirs.filter((d: string) => (d.includes('pos') || d.includes('利多')) && !d.includes('不能')).length;
  const neg = dirs.filter((d: string) => (d.includes('neg') || d.includes('利空')) && !d.includes('不能')).length;
  const unclear = input.events.length - pos - neg;
  if (input.events.length) {
    evidence += 1;
    bullets.push(`近期事件 ${input.events.length} 条：已确认偏利多 ${pos} / 偏利空 ${neg}；未确认方向 ${unclear}（媒体线索需核实）`);
    if (pos > neg + 1) score += 1;
    else if (neg > pos + 1) score -= 1;
  } else {
    pushCaution('近期事件列表为空或未同步，大事小事侧证据不足');
  }

  const sentiment = input.sentiment;
  if (sentiment && sentiment.score != null) {
    evidence += 1;
    bullets.push(`${sentiment.label || '标题情绪'}（score ${sentiment.score.toFixed(2)}）；不等于股价方向`);
    if (sentiment.score >= 0.25) score += 1;
    else if (sentiment.score <= -0.25) score -= 1;
    if (sentiment.trend_delta_label && sentiment.trend_delta != null) {
      bullets.push(`${sentiment.trend_delta_label}（Δ≈${sentiment.trend_delta >= 0 ? '+' : ''}${sentiment.trend_delta.toFixed(3)}；观察快照，非刊发时间）`);
    }
  } else if (sentiment) {
    pushCaution('标题情绪分数不可用（源未返回或未采样）');
  }

  if (relative?.alpha_1d != null) {
    bullets.push(`近1日相对 ${relative.bench} α≈${relative.alpha_1d.toFixed(2)}pct（收盘差，非盘中保证）`);
  }

  const pulse = input.pulse;
  if (pulse?.vix?.value != null) {
    evidence += 1;
    bullets.push(`VIX ${pulse.vix.value.toFixed(2)}` + (pulse.vix.change_pct != null ? `（${pulse.vix.change_pct > 0 ? '+' : ''}${pulse.vix.change_pct.toFixed(2)}%）` : '') + '；不等于个股涨跌');
    if (pulse.vix.value >= 30) score -= 1;
  }

  const regime = input.market.regime;
  const regimeZh = input.market.regime_label || regimeLabelZh(regime);
  const breadthZh = input.market.breadth_tone_label || breadthToneLabelZh(input.market.breadth_tone);
  if (regime && regime !== 'unknown') {
    evidence += 1;
    bullets.push(`宏观标签 ${regimeZh}` + (input.market.regime_reasons[0] ? `：${input.market.regime_reasons[0]}` : ''));
    if (regime === 'risk_on' || regime === 'calm') score += 1;
    if (regime === 'risk_off' || regime === 'volatility_stress') score -= 1;
    const stock5 = path?.ret_5d;
    if (stock5 != null) {
      const macroSoft = regime === 'risk_on' || regime === 'calm';
      const macroHard = regime === 'risk_off' || regime === 'volatility_stress';
      if (macroSoft && stock5 < -2) {
        bullets.push('对照：宏观偏缓和/风险偏好，但个股近5日偏弱（个股与宏观可能背离，需核对个股事件）');
      } else if (macroHard && stock5 > 2) {
        bullets.push('对照：宏观偏压力，但个股近5日偏强（个股与宏观可能背离，需核对个股事件）');
      } else if ((macroSoft && stock5 > 0) || (macroHard && stock5 < 0)) {
        bullets.push('对照：个股近5日方向与宏观标签大致同向（仍非因果）');
      }
    }
  } else if (input.market) {
    pushCaution('宏观 regime 未知或不完整');
  }

  if (input.market.breadth_tone) {
    evidence += 1;
    bullets.push(`样本宽度 ${breadthZh}` + (input.market.breadth_ratio != null ? `（涨家占比 ${(input.market.breadth_ratio * 100).toFixed(0)}%）` : '') + '；非全市场');
    if (input.market.breadth_tone === 'risk_on_sample') score += 1;
    if (input.market.breadth_tone === 'risk_off_sample') score -= 1;
  }

  if (input.signal.action === 'HOLD' && input.signal.hold_reasons.length) {
    for (const line of input.signal.hold_reasons.slice(0, 2)) pushCaution(line);
  } else if (input.signal.action === 'BUY') {
    evidence += 1; score += 1; bullets.push('策略复盘动作 BUY（需已审核回测才有参考价值）');
  } else if (input.signal.action === 'SELL') {
    evidence += 1; score -= 1; bullets.push('策略复盘动作 SELL（需已审核回测才有参考价值）');
  }
  if (input.signal.evidence_gaps.length) {
    const gapLine = '策略证据缺口：' + input.signal.evidence_gaps.join('、');
    const already = input.signal.hold_reasons.some((r: string) => input.signal.evidence_gaps.every((g: string) => String(r).includes(g)));
    if (!already) pushCaution(gapLine);
  }

  let tone: JudgmentTone = '证据不足';
  if (evidence < 2) tone = '证据不足';
  else if (score >= 2) tone = '偏多参考';
  else if (score <= -2) tone = '偏空参考';
  else tone = '观望';

  pushCaution('仅供研究参考，不构成投资建议；不做自动下单。');

  // 首屏优先：报价/路径/事件情绪/宏观对照；量能、VIX、宽度等次要依据后置。
  const rank = (line: string) => {
    if (line.includes('报价') || line.includes('盘前') || line.includes('盘后')) return 0;
    if (line.includes('分时') || line.includes('日线路径') || line.includes('高低区间') || line.includes('样本高') || line.includes('样本低') || line.includes('样本高低')) return 1;
    if (line.includes('事件') || line.includes('情绪')) return 2;
    if (line.includes('对照') || line.includes('宏观')) return 3;
    if (line.includes('相对') || line.includes('均价')) return 4;
    return 5;
  };
  bullets.sort((a, b) => rank(a) - rank(b));

  // 一句扫读摘要（对齐日报式「今日要点」）：只拼接已有证据，不新增预测。
  const bits: string[] = [tone];
  if (input.quote.session_label) bits.push(input.quote.session_label);
  if (input.quote.change_pct != null) bits.push(`报价 ${input.quote.change_pct >= 0 ? '+' : ''}${input.quote.change_pct.toFixed(2)}%`);
  if (sentiment?.label) bits.push(sentiment.label);
  const todayEvents = input.events.filter((e: {day_bucket?: string}) => e.day_bucket === 'today').length;
  if (todayEvents) bits.push(`今天事件 ${todayEvents}`);
  else if (input.events.length) bits.push(`事件 ${input.events.length} 条`);
  if (regime && regime !== 'unknown') bits.push(`宏观 ${regimeZh}`);
  if (input.market.breadth_tone) bits.push(breadthZh);
  const headline = bits.join(' · ');

  return {tone, headline, bullets, caution};
}

/** 自选报价涨跌%：regular 优先。 */
export function quoteChangePct(quote: any): number | null {
  const q = quote?.data?.regular || quote?.data || quote || {};
  return finite(q?.change_pct) ? Number(q.change_pct) : null;
}

/** 相对基准 α：个股涨跌 − 基准涨跌（仅已取到报价，非完整日保证）。 */
export function alphaVsBench(symbolChange: number | null, benchChange: number | null): number | null {
  if (symbolChange == null || benchChange == null) return null;
  return symbolChange - benchChange;
}

/** 自选异动：对齐盯盘「今日要紧事」扫读；阈值默认 2%，不编造方向。 */
export function watchMovers(
  symbols: string[],
  quotes: Record<string, any>,
  thresholdPct = 2,
  limit = 3,
): {items: {symbol: string; change_pct: number}[]; note: string} {
  const rows = (symbols || [])
    .map((symbol) => {
      const change = quoteChangePct(quotes?.[symbol]);
      return {
        symbol: upper(symbol),
        change_pct: change,
      };
    })
    .filter((row): row is {symbol: string; change_pct: number} => row.change_pct != null && Math.abs(row.change_pct) >= thresholdPct)
    .sort((a, b) => Math.abs(b.change_pct) - Math.abs(a.change_pct))
    .slice(0, limit);
  if (!symbols?.length) {
    return {items: [], note: '暂无自选，无法扫描异动。'};
  }
  if (!rows.length) {
    return {items: [], note: `自选暂无 |涨跌|≥${thresholdPct}% 的异动（仅看已取到报价）。`};
  }
  return {items: rows, note: `自选异动（|涨跌|≥${thresholdPct}%）：幅度大者优先，非买卖信号。`};
}

/** 相对基准 α 异动：对齐相对强弱扫读；默认 |α|≥1.5，不含基准自身。 */
export function watchAlphaMovers(
  symbols: string[],
  quotes: Record<string, any>,
  benchChange: number | null,
  benchSymbol: string,
  thresholdPct = 1.5,
  limit = 3,
): {items: {symbol: string; change_pct: number; alpha: number}[]; note: string} {
  const bench = upper(benchSymbol) || 'SPY';
  if (benchChange == null) {
    return {items: [], note: `需要 ${bench} 报价才能扫 α 异动。`};
  }
  const rows = (symbols || [])
    .map((symbol) => {
      const sym = upper(symbol);
      if (sym === bench) return null;
      const change = quoteChangePct(quotes?.[symbol]);
      const alpha = alphaVsBench(change, benchChange);
      if (alpha == null || Math.abs(alpha) < thresholdPct) return null;
      return {symbol: sym, change_pct: change as number, alpha};
    })
    .filter((row): row is {symbol: string; change_pct: number; alpha: number} => !!row)
    .sort((a, b) => Math.abs(b.alpha) - Math.abs(a.alpha))
    .slice(0, limit);
  if (!symbols?.length) {
    return {items: [], note: '暂无自选，无法扫描 α 异动。'};
  }
  if (!rows.length) {
    return {items: [], note: `自选暂无 |α|≥${thresholdPct} 相对 ${bench}（仅看已取到报价）。`};
  }
  return {items: rows, note: `α 异动（|α|≥${thresholdPct} vs ${bench}）：相对强弱扫读，非买卖信号。`};
}


/** 自选跳空：开盘相对昨收；默认 |跳空|≥0.5%，盘前/开盘扫读。 */
export function quoteGapPct(quote: any): number | null {
  const d = quote?.data || {};
  const dayOpen = typeof d.day_open === 'number' && Number.isFinite(d.day_open) ? d.day_open : null;
  const prev = typeof d.previous_close === 'number' && Number.isFinite(d.previous_close) ? d.previous_close : null;
  if (dayOpen == null || prev == null || prev === 0) return null;
  return ((dayOpen - prev) / prev) * 100;
}

export function watchGapMovers(
  symbols: string[],
  quotes: Record<string, any>,
  thresholdPct = 0.5,
  limit = 3,
): {items: {symbol: string; gap_pct: number}[]; note: string} {
  const rows = (symbols || [])
    .map((symbol) => {
      const gap = quoteGapPct(quotes?.[symbol]);
      return {
        symbol: upper(symbol),
        gap_pct: gap,
      };
    })
    .filter((row): row is {symbol: string; gap_pct: number} => row.gap_pct != null && Math.abs(row.gap_pct) >= thresholdPct)
    .sort((a, b) => Math.abs(b.gap_pct) - Math.abs(a.gap_pct))
    .slice(0, limit);
  if (!symbols?.length) {
    return {items: [], note: '暂无自选，无法扫描跳空。'};
  }
  if (!rows.length) {
    return {items: [], note: `自选暂无 |跳空|≥${thresholdPct}%（需日开与昨收）。`};
  }
  return {items: rows, note: `自选跳空（|开盘−昨收|≥${thresholdPct}%）：开盘扫读，非买卖信号。`};
}

/** 迷你走势 SVG path：输入收盘序列。 */
export function sparklinePath(values: number[], width = 160, height = 40, pad = 2) {
  if (!values.length) return '';
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const n = values.length;
  return values.map((v, i) => {
    const x = pad + (n === 1 ? width / 2 : (i / (n - 1)) * (width - pad * 2));
    const y = pad + (1 - (v - min) / span) * (height - pad * 2);
    return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
}

/** 迷你面积：线路径封到底边，营造 TV 式轻填充。 */
export function sparkAreaPath(values: number[], width = 160, height = 40, pad = 2) {
  if (values.length < 2) return '';
  const line = sparklinePath(values, width, height, pad);
  if (!line) return '';
  const n = values.length;
  const x0 = pad;
  const x1 = pad + (width - pad * 2);
  const yBase = height - pad;
  return `${line} L${x1.toFixed(1)},${yBase.toFixed(1)} L${x0.toFixed(1)},${yBase.toFixed(1)} Z`;
}

/**
 * 双线相对走势：各自相对窗口起点归一化为涨跌%，共用纵轴。
 * 对齐 TradingView「相对基准」扫读，不是叠加绝对价格。
 */
export function dualSparklinePaths(
  primary: number[],
  secondary: number[],
  width = 160,
  height = 40,
  pad = 2,
) {
  const n = Math.min(primary.length, secondary.length);
  if (n < 2) return {primary: '', secondary: '', primaryArea: '', points: 0};
  const a = primary.slice(-n);
  const b = secondary.slice(-n);
  const toPct = (xs: number[]) => {
    const base = xs[0];
    if (!base) return xs.map(() => 0);
    return xs.map((v) => ((v - base) / Math.abs(base)) * 100);
  };
  const pa = toPct(a);
  const pb = toPct(b);
  const min = Math.min(...pa, ...pb);
  const max = Math.max(...pa, ...pb);
  const span = max - min || 1;
  const point = (v: number, i: number) => {
    const x = pad + (i / (n - 1)) * (width - pad * 2);
    const y = pad + (1 - (v - min) / span) * (height - pad * 2);
    return {x, y};
  };
  const pathOf = (values: number[]) => values.map((v, i) => {
    const {x, y} = point(v, i);
    return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const primaryLine = pathOf(pa);
  const x0 = point(pa[0], 0).x;
  const x1 = point(pa[n - 1], n - 1).x;
  const yBase = height - pad;
  const primaryArea = `${primaryLine} L${x1.toFixed(1)},${yBase.toFixed(1)} L${x0.toFixed(1)},${yBase.toFixed(1)} Z`;
  return {primary: primaryLine, secondary: pathOf(pb), primaryArea, points: n};
}

/** 最近浏览代码：本机记忆，便于无笔记快速回看。 */
export function loadRecentSymbols(key = 'mp.judgment.recent', limit = 6): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(key) || '[]');
    if (!Array.isArray(raw)) return [];
    return raw.map((s) => upper(s)).filter(Boolean).slice(0, limit);
  } catch {
    return [];
  }
}

export function pushRecentSymbol(symbol: string, key = 'mp.judgment.recent', limit = 6): string[] {
  const ticker = upper(symbol);
  if (!ticker) return loadRecentSymbols(key, limit);
  const next = [ticker, ...loadRecentSymbols(key, limit).filter((s) => s !== ticker)].slice(0, limit);
  try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* ignore */ }
  return next;
}
