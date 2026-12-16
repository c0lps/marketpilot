import {SJ_DESK_CALENDAR_TITLE, SJ_DESK_CALENDAR_CHECK_TITLE, SJ_DESK_CALENDAR_NEAR_TITLE, SJ_DESK_TRENDS_TITLE, SOFT_DESK_TRENDS_LABEL, SOFT_NEWS_CTA_LABEL, SOFT_DESK_OPEN_CALENDAR_LABEL, SOFT_DESK_HEATMAP_LABEL, SOFT_DESK_HEATMAP_TITLE, softDeskAriaLabel, SOFT_NEWS_BTN_TITLE, SOFT_NEWS_INTEL_TITLE, SOFT_DESK_CHART_LABEL, SOFT_CHART_OPEN_ALT_TITLE, SOFT_CALENDAR_CTA_LABEL, SOFT_CHART_VERIFY_TITLE, SOFT_CHART_VERIFY_EXISTING_TITLE, SOFT_CHART_FULL_TITLE, SOFT_CHART_PENDING_ALT_TITLE, SOFT_CHART_SPARK_TITLE, SOFT_NEWS_TITLE_TAIL, SOFT_SCROLL_HIGHLIGHT, SJ_DESK_TRENDS_SHORT_TITLE, SOFT_CHART_FULL_LABEL, SOFT_CHART_STAT_COPY_MID, SOFT_TREND_STAT_COPY_MID, SJ_TRENDS_CHECK_MID, SJ_DESK_CALENDAR_OPEN_TIME_TITLE, SJ_DESK_CALENDAR_OPEN_SIMPLE_TITLE, SOFT_MACRO_NE_STOCK, SOFT_TREND_OPEN_COPY_TAIL, SOFT_MACRO_REGIME_FALLBACK, SOFT_CHART_EXTENDED_TITLE, SOFT_CALENDAR_OPEN_CONTEXT_MID, SOFT_CHART_SESSION_MID, SOFT_NEWS_CHECK_PUBLISHED_TITLE, SOFT_NEWS_CHECK_INTEL_SRC_TITLE, SOFT_NEWS_CHECK_SRC_TITLE, SOFT_NEWS_CHECK_EVENT_TITLE, SOFT_NEWS_INTEL_SLASH_TITLE, SOFT_NEWS_CHECK_TODAY_TITLE, SOFT_NEWS_CHECK_EARLIER_TITLE, SOFT_SHIFT_COPY_TAIL, SOFT_TREND_CLICK_OPEN_TAIL, SOFT_TREND_OPEN_SEMI_TAIL, SOFT_MARKET_EXPAND_TAIL, SOFT_BREADTH_SCOPE_FALLBACK, SOFT_BENCH_HK_COPY_TAIL, SOFT_NEWS_CHECK_SRC_HINT, SOFT_MODEL_LOCATE_COPY_TAIL, SOFT_MODEL_READONLY_NOTE, SOFT_SHIFT_ALT_CHART_TAIL, SOFT_SHIFT_COPY_SCAN_TAIL, SOFT_SHIFT_COPY_SCAN_ROW_TAIL, SOFT_SHIFT_COPY_STATUS_TAIL, SOFT_SHIFT_COPY_BENCH_NOTE_TAIL, SOFT_SHIFT_COPY_INTRADAY_TAIL, SOFT_SHIFT_COPY_5D_ALPHA_TAIL, SOFT_SHIFT_COPY_CAL_CLICK_TAIL, SOFT_SHIFT_COPY_NEWS_ALT_TAIL, SOFT_SHIFT_COPY_TREND_CLICK_TAIL, SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_GAP_EMPTY, SOFT_SHIFT_COPY_ALPHA_EMPTY, SOFT_SHIFT_COPY_RECENT_EMPTY, SOFT_SHIFT_COPY_HOTKEY_HINT, SOFT_SHIFT_COPY_WATCH_FEW, SOFT_SHIFT_COPY_RANGE_HL, SOFT_SHIFT_COPY_SENTIMENT, SOFT_SHIFT_COPY_TODAY_HDR, SOFT_SHIFT_COPY_EARLIER_HDR, SOFT_SHIFT_COPY_COPYTEXT_TAIL} from './SoftPathExits';
import {useEffect, useMemo, useState} from 'react';
import {useApi, useQuote, money, pct, tone, dateTime} from '../lib/api';
import {modelReadiness} from '../lib/llmReadiness';
import InfoHint from './InfoHint';
import {
  calendarUpcoming,
  ageLabel,
  alphaVsBench,
  dualSparklinePaths,
  etaLabel,
  eventBriefs,
  indexPulseBrief,
  instrumentIdentityBrief,
  judgmentFreshness,
  loadRecentSymbols,
  maContext,
  marketContext,
  marketPulseBrief,
  modelReferenceBrief,
  newsSentimentBrief,
  pathSummary,
  pushRecentSymbol,
  quoteChangePct,
  quoteSnapshot,
  relativeStrength,
  sectorLeadersBrief,
  sessionLabel,
  sessionPathSummary,
  signalBrief,
  sparkAreaPath,
  sparklinePath,
  synthesizeJudgment,
  watchAlphaMovers,
  quoteGapPct,
  watchGapMovers,
  watchMovers,
} from '../lib/stockJudgment';
import './stockJudgment.css';
import PageOutlook, {type Evidence, type EvidenceKind} from './PageOutlook';
import PathCtas, {goPathCalendar, PATH_CHART_CALENDAR_TITLE} from './PathCtas';

type Props = {
  symbol: string;
  symbols: string[];
  quotes: Record<string, any>;
  connected: boolean;
  onSelect: (s: string) => void;
  onAdd?: (s: string) => boolean | void;
  onOpenChart: () => void;
  onOpenPrice?: () => void;
  onOpenCalendar: () => void;
  onOpenTrends: () => void;
  onOpenNews?: () => void;
};

// useApi keeps the previous payload after a failed refresh. Treat it as cache.
function historySnapshot(result: ReturnType<typeof useApi>) {
  if (!result.data || result.data.status === 'unavailable') return null;
  return result.error ? {...result.data, status: 'stale'} : result.data;
}

function historyNote(result: ReturnType<typeof useApi>, label: string) {
  const source = historySnapshot(result);
  if (source?.status !== 'stale') return null;
  const stamp = (value?: string) => value && Number.isFinite(Date.parse(value)) ? dateTime(value) : '—';
  return <small className="sj-cache">
    {label} · 过期缓存 · 不参与评分<br />
    源时间 {stamp(source.timestamp)} · 原获取 {stamp(source.retrieved_at)}（北京）
  </small>;
}

export default function StockJudgment({
  symbol, symbols, quotes, connected, onSelect, onAdd, onOpenChart, onOpenPrice, onOpenCalendar, onOpenTrends, onOpenNews,
}: Props) {
  const ticker = String(symbol || '').toUpperCase();

  const goChartCalendar = () => { goPathCalendar(); };
  const quoteLive = useQuote(ticker, quotes, connected);
  const intelligence = useApi(ticker ? '/intelligence/' + ticker : null, 30000);
  const [benchSymbol, setBenchSymbol] = useState<'SPY' | 'QQQ' | 'DIA' | 'IWM'>(() => {
    try {
      const b = localStorage.getItem('mp.judgment.bench');
      return b === 'QQQ' || b === 'DIA' || b === 'IWM' ? b : 'SPY';
    } catch {
      return 'SPY';
    }
  });
  useEffect(() => {
    try { localStorage.setItem('mp.judgment.bench', benchSymbol); window.dispatchEvent(new Event('mp.judgment.prefs')); } catch { /* ignore */ }
  }, [benchSymbol]);
  useEffect(() => {
    const sync = () => {
      try {
        const b = localStorage.getItem('mp.judgment.bench');
        if (b === 'SPY' || b === 'QQQ' || b === 'DIA' || b === 'IWM') setBenchSymbol((prev) => (prev === b ? prev : b));
      } catch { /* ignore */ }
    };
    window.addEventListener('mp.judgment.prefs', sync);
    window.addEventListener('storage', sync);
    return () => { window.removeEventListener('mp.judgment.prefs', sync); window.removeEventListener('storage', sync); };
  }, []);
  const history = useApi(ticker ? `/history/${ticker}?interval=1d` : null, 60000);
  const benchHistory = useApi(ticker && ticker !== benchSymbol ? `/history/${benchSymbol}?interval=1d` : null, 60000);
  const history1m = useApi(ticker ? `/history/${ticker}?interval=1m` : null, 60000);
  const bench1m = useApi(ticker && ticker !== benchSymbol ? `/history/${benchSymbol}?interval=1m` : null, 60000);
  const calendar = useApi(ticker ? '/calendar/' + ticker : null, 300000);
  const news = useApi(ticker ? '/news/' + ticker : null, 60000);
  const regime = useApi('/macro-regime', 60000);
  const breadth = useApi('/market-breadth', 60000);
  const marketMood = useApi('/market-sentiment', 60000);
  const postmortem = useApi(ticker ? '/signals/' + encodeURIComponent(ticker) + '/postmortem' : null, 60000);
  const budget = useApi('/llm-budget', 60000);
  const identityQuery = useMemo(() => {
    const set = new Set<string>([...symbols, ticker].map((s) => String(s || '').toUpperCase()).filter(Boolean));
    return set.size ? '/watch-identities?symbols=' + encodeURIComponent([...set].join(',')) : null;
  }, [symbols, ticker]);
  const identities = useApi(identityQuery, 120000);
  const overview = useApi('/overview', 60000);
  const readiness = modelReadiness(budget.data, budget.error);

  const quote = quoteSnapshot(quoteLive.data);
  const path = useMemo(() => {
    const data = historySnapshot(history);
    return data ? pathSummary(data) : null;
  }, [history.data, history.error]);
  const benchPath = useMemo(() => {
    if (path?.status === 'stale') return null;
    if (ticker === benchSymbol) return path;
    const data = historySnapshot(benchHistory);
    return data && data.status !== 'stale' ? pathSummary(data) : null;
  }, [ticker, benchSymbol, path, benchHistory.data, benchHistory.error]);
  const relative = useMemo(
    () => relativeStrength(ticker === benchSymbol ? null : path, ticker === benchSymbol ? null : benchPath, benchSymbol),
    [ticker, benchSymbol, path, benchPath],
  );
  const ma = useMemo(() => maContext(path), [path]);
  const session = useMemo(() => {
    const data = historySnapshot(history1m);
    return data ? sessionPathSummary(data) : null;
  }, [history1m.data, history1m.error]);
  const benchSession = useMemo(() => {
    const data = historySnapshot(bench1m);
    if (ticker === benchSymbol || session?.status === 'stale' || !data || data.status === 'stale') return null;
    return sessionPathSummary(data);
  }, [ticker, benchSymbol, session?.status, bench1m.data, bench1m.error]);
  const sessionAlpha = useMemo(() => {
    if (ticker === benchSymbol || session?.session_change_pct == null || benchSession?.session_change_pct == null) return null;
    return session.session_change_pct - benchSession.session_change_pct;
  }, [ticker, benchSymbol, session, benchSession]);
  const upcoming = useMemo(() => calendarUpcoming(calendar.data), [calendar.data]);
  const sentiment = useMemo(() => (news.data ? newsSentimentBrief(news.data) : null), [news.data]);
  const pulse = useMemo(() => (marketMood.data ? marketPulseBrief(marketMood.data) : null), [marketMood.data]);
  const identity = useMemo(
    () => instrumentIdentityBrief(identities.data, ticker),
    [identities.data, ticker],
  );
  const indexPulse = useMemo(() => indexPulseBrief(overview.data), [overview.data]);
  const events = useMemo(
    () => eventBriefs(intelligence.data, ticker, 5),
    [intelligence.data, ticker],
  );
  const market = useMemo(
    () => marketContext(regime.data, breadth.data),
    [regime.data, breadth.data],
  );
  const sectors = useMemo(() => sectorLeadersBrief(breadth.data, 3), [breadth.data]);
  const signal = useMemo(() => signalBrief(postmortem.data), [postmortem.data]);
  const modelRef = useMemo(
    () => modelReferenceBrief(intelligence.data, ticker),
    [intelligence.data, ticker],
  );
  const judgment = useMemo(
    () => synthesizeJudgment({quote, events, market, signal, path, session, relative, ma, sentiment, pulse}),
    [quote, events, market, signal, path, session, relative, ma, sentiment, pulse],
  );
  const quotePending = Boolean(ticker) && connected && !quoteLive.error && quote.price == null && (quote.status === 'unavailable' || !quoteLive.data);
  const toneLabel = judgment.tone === '证据不足' && quotePending ? '同步中' : judgment.tone;

  const spark = useMemo(() => sparklinePath(path?.spark || []), [path]);
  const dualSpark = useMemo(() => {
    if (ticker === benchSymbol || !path?.spark?.length || !benchPath?.spark?.length) {
      return {primary: '', secondary: '', primaryArea: '', points: 0};
    }
    return dualSparklinePaths(path.spark, benchPath.spark, 160, 40);
  }, [ticker, benchSymbol, path, benchPath]);
  const sessionDual = useMemo(() => {
    if (ticker === benchSymbol || !session?.spark?.length || !benchSession?.spark?.length) {
      return {primary: '', secondary: '', primaryArea: '', points: 0};
    }
    return dualSparklinePaths(session.spark, benchSession.spark, 160, 36);
  }, [ticker, benchSymbol, session, benchSession]);
  const sessionSpark = useMemo(() => sparklinePath(session?.spark || [], 160, 36), [session]);
  const sessionArea = useMemo(() => sparkAreaPath(session?.spark || [], 160, 36), [session]);
  const dayArea = useMemo(() => sparkAreaPath(path?.spark || [], 160, 40), [path]);
  const pathTone = path?.ret_5d != null ? tone(path.ret_5d) : '';
  const sessionTone = session?.session_change_pct != null ? tone(session.session_change_pct) : '';
  const freshness = useMemo(
    () => judgmentFreshness({
      quote_status: quote.status,
      quote_retrieved_at: quote.retrieved_at,
      sentiment_observed_at: sentiment?.observed_at || null,
      pulse_retrieved_at: pulse?.vix?.retrieved_at || null,
    }),
    [quote.status, quote.retrieved_at, sentiment?.observed_at, pulse?.vix?.retrieved_at],
  );
  const loading = !intelligence.data && !intelligence.error;
  const [copied, setCopied] = useState(false);
  const [copiedBrief, setCopiedBrief] = useState(false);
  const [recent, setRecent] = useState<string[]>(() => loadRecentSymbols());
  const [marketMoreOpen, setMarketMoreOpen] = useState(() => {
    try {
      const raw = localStorage.getItem('mp.judgment.marketMore');
      if (raw === '1') return true;
      if (raw === '0') return false;
      return false; // 首次默认收起，首屏只留 VIX/情绪/大事
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try { localStorage.setItem('mp.judgment.marketMore', marketMoreOpen ? '1' : '0'); } catch { /* ignore */ }
  }, [marketMoreOpen]);
  useEffect(() => {
    if (!ticker) return;
    setRecent(pushRecentSymbol(ticker));
  }, [ticker]);
  const [watchSort, setWatchSort] = useState<'list' | 'move' | 'alpha'>(() => {
    try {
      const raw = localStorage.getItem('mp.judgment.watchSort');
      return raw === 'move' || raw === 'alpha' ? raw : 'list';
    } catch {
      return 'list';
    }
  });
  useEffect(() => {
    try { localStorage.setItem('mp.judgment.watchSort', watchSort); window.dispatchEvent(new Event('mp.judgment.prefs')); } catch { /* ignore */ }
  }, [watchSort]);
  const [moversOnly, setMoversOnly] = useState(() => {
    try { return localStorage.getItem('mp.judgment.moversOnly') === '1'; } catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem('mp.judgment.moversOnly', moversOnly ? '1' : '0'); window.dispatchEvent(new Event('mp.judgment.prefs')); } catch { /* ignore */ }
  }, [moversOnly]);
  const benchChange = useMemo(() => {
    const key = benchSymbol;
    const fromQuote = quoteChangePct(quotes[key] || quotes[key.toLowerCase()]);
    if (fromQuote != null) return fromQuote;
    const fromPulse = indexPulse.items.find((item) => item.ticker === key);
    return fromPulse?.change_pct ?? null;
  }, [quotes, indexPulse.items, benchSymbol]);
  const watchRows = useMemo(() => {
    let base = symbols.includes(ticker) ? [...symbols] : ticker ? [ticker, ...symbols] : [...symbols];
    if (moversOnly) {
      base = base.filter((s) => {
        if (s === ticker) return true;
        const ch = quoteChangePct(quotes[s]);
        return ch != null && Math.abs(ch) >= 2;
      });
    }
    if (watchSort === 'list') return base;
    return base.sort((a, b) => {
      const ca = quoteChangePct(quotes[a]);
      const cb = quoteChangePct(quotes[b]);
      if (watchSort === 'alpha') {
        const aa = String(a).toUpperCase() === benchSymbol ? null : alphaVsBench(ca, benchChange);
        const ab = String(b).toUpperCase() === benchSymbol ? null : alphaVsBench(cb, benchChange);
        if (aa == null && ab == null) return 0;
        if (aa == null) return 1;
        if (ab == null) return -1;
        return Math.abs(ab) - Math.abs(aa);
      }
      if (ca == null && cb == null) return 0;
      if (ca == null) return 1;
      if (cb == null) return -1;
      return Math.abs(cb) - Math.abs(ca);
    });
  }, [symbols, ticker, watchSort, quotes, benchChange, benchSymbol, moversOnly]);
  const movers = useMemo(() => watchMovers(symbols, quotes, 2, 3), [symbols, quotes]);
  const alphaMovers = useMemo(
    () => watchAlphaMovers(symbols, quotes, benchChange, benchSymbol, 1.5, 3),
    [symbols, quotes, benchChange, benchSymbol],
  );
  const gapMovers = useMemo(() => watchGapMovers(symbols, quotes, 0.5, 3), [symbols, quotes]);
  const eventsToday = useMemo(() => events.filter((e: {day_bucket?: string}) => e.day_bucket === 'today'), [events]);
  const eventsEarlier = useMemo(() => events.filter((e: {day_bucket?: string}) => e.day_bucket !== 'today'), [events]);
  const inWatch = symbols.includes(ticker);

  const renderEvent = (event: {
    event_id: string | null; title: string; published_at: string | null; age: string | null;
    source: string | null; direction: string | null; why: string | null; confirm: string | null; tone: string;
  }) => (
    <li key={event.event_id || event.title}>
      <button
        type="button"
        className="sj-event-copy"
        title="复制事件标题"
        onClick={async () => {
          try { await navigator.clipboard.writeText(event.title); } catch { /* ignore */ }
        }}
      >
        <strong>{event.title}</strong>
      </button>
      <small>
        {event.age ? `${event.age} · ` : ''}
        {event.published_at ? dateTime(event.published_at) : (onOpenNews ? <button type="button" className="sj-linkish" title={SOFT_NEWS_CHECK_PUBLISHED_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews()}}>发布时间未提供 · 看舆情</button> : '发布时间未提供')}
        {event.source ? ` · ${event.source}` : ''}
        {event.direction ? (
          <span className={event.tone === 'up' ? 'up' : event.tone === 'down' ? 'down' : ''}>
            {` · ${event.direction}`}
          </span>
        ) : null}
      </small>
      {event.why && (
        <button
          type="button"
          className="sj-event-why-hit"
          title="复制可能影响说明"
          onClick={async () => { try { await navigator.clipboard.writeText(event.why || ''); } catch { /* ignore */ } }}
        >
          {event.why}
        </button>
      )}
      {event.confirm && (
        <details className="sj-confirm">
          <summary title="展开还需确认的缺口">还需确认</summary>
          <button
            type="button"
            className="sj-event-confirm-hit"
            title="复制待确认点"
            onClick={async () => { try { await navigator.clipboard.writeText(event.confirm || ''); } catch { /* ignore */ } }}
          >
            {event.confirm}
          </button>
          {onOpenNews ? (
            <button type="button" className="sj-linkish" title={SOFT_NEWS_CHECK_INTEL_SRC_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews()}}>看舆情核对</button>
          ) : null}
        </details>
      )}
    </li>
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === 'c' || event.key === 'C') {
        event.preventDefault();
        if (event.shiftKey && onOpenPrice) onOpenPrice();
        else onOpenChart();
        return;
      }
      if (event.key === 'm' || event.key === 'M') {
        event.preventDefault();
        onOpenTrends();
        return;
      }
      if ((event.key === 'n' || event.key === 'N') && onOpenNews) {
        event.preventDefault();
        onOpenNews();
        return;
      }
      if (event.key === 'e' || event.key === 'E') {
        event.preventDefault();
        onOpenCalendar();
        return;
      }
      if (event.key === 'p' || event.key === 'P') {
        event.preventDefault();
        try { window.dispatchEvent(new CustomEvent('mp.desk.tab', { detail: 'alerts' })); } catch { /* ignore */ }
        return;
      }
      if (event.key === 'a' || event.key === 'A') {
        event.preventDefault();
        setWatchSort((prev) => {
          if (prev === 'list') return 'move';
          if (prev === 'move') return benchChange != null ? 'alpha' : 'list';
          return 'list';
        });
        return;
      }
      if (event.key === 's' || event.key === 'S') {
        event.preventDefault();
        setMarketMoreOpen((open) => !open);
        return;
      }
      if (event.key === 'b' || event.key === 'B') {
        event.preventDefault();
        setBenchSymbol((prev) => {
          if (event.shiftKey) return prev === 'SPY' ? 'IWM' : prev === 'IWM' ? 'DIA' : prev === 'DIA' ? 'QQQ' : 'SPY';
          return prev === 'SPY' ? 'QQQ' : prev === 'QQQ' ? 'DIA' : prev === 'DIA' ? 'IWM' : 'SPY';
        });
        return;
      }
      if (event.key === 'f' || event.key === 'F') {
        event.preventDefault();
        setMoversOnly((v) => !v);
        return;
      }
      if (event.key === 'r' || event.key === 'R') {
        const pool = recent.filter((s) => s && s !== ticker);
        event.preventDefault();
        if (!pool.length) {
          document.querySelector<HTMLInputElement>('#main-field-1')?.focus();
          return;
        }
        // recent[0] 常为当前票；取下一项即可轮换
        onSelect(pool[0]);
        return;
      }
      if (event.key === 'g' || event.key === 'G') {
        const pool = gapMovers.items.map((m) => m.symbol);
        if (!pool.length) return;
        event.preventDefault();
        const idx = pool.indexOf(ticker);
        const next = pool[(idx + 1) % pool.length];
        if (next) onSelect(next);
        return;
      }
      if (event.key === 'x' || event.key === 'X') {
        const pool = alphaMovers.items.map((m) => m.symbol);
        if (!pool.length) return;
        event.preventDefault();
        const idx = pool.indexOf(ticker);
        const next = pool[(idx + 1) % pool.length];
        if (next) onSelect(next);
        return;
      }
      if (event.key === 'y' || event.key === 'Y') {
        event.preventDefault();
        const btn = document.querySelector('.sj-copy-brief') as HTMLButtonElement | null;
        if (btn) { btn.click(); return; }
        void navigator.clipboard.writeText(`${ticker} · 摘要暂无`);
        return;
      }
      if (event.key === 'u' || event.key === 'U') {
        event.preventDefault();
        try { void navigator.clipboard.writeText(document.title.replace(/ · MarketPilot$/, '')); } catch { /* ignore */ }
        return;
      }
      if (event.key !== 'j' && event.key !== 'k' && event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      if (!watchRows.length) return;
      event.preventDefault();
      const idx = Math.max(0, watchRows.indexOf(ticker));
      const next = (event.key === 'j' || event.key === 'ArrowDown')
        ? watchRows[(idx + 1) % watchRows.length]
        : watchRows[(idx - 1 + watchRows.length) % watchRows.length];
      if (next && next !== ticker) onSelect(next);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [watchRows, ticker, onSelect, onOpenChart, onOpenPrice, onOpenTrends, onOpenNews, onOpenCalendar, benchChange, recent, gapMovers.items, alphaMovers.items, moversOnly]);

  // Project only the current security and public market context. Never serialize
  // a service response, watch list, personal material or an earlier model answer.
  const rows: Evidence[] = [];
  const short = (v: unknown, size = 120) => typeof v === 'string'
    ? v.replace(/https?:\/\/\S+/gi, '').replace(/\s+/g, ' ').trim().slice(0, size) || null : null;
  const add = (kind: EvidenceKind, meta: any, values: Record<string, unknown>, symbol?: string) => {
    const status = meta?.status === 'ok' || meta?.status === 'delayed' ? meta.status
      : meta?.status === 'stale' ? 'stale' : 'unavailable';
    const fields: Evidence['values'] = {};
    for (const [k,v] of Object.entries(values)) {
      const value = typeof v === 'number' && Number.isFinite(v) ? v : short(v);
      if (value != null) fields[k] = value;
    }
    if (!Object.keys(fields).length) return;
    rows.push({id: kind + '-' + (rows.length + 1), kind, symbol, status,
      source: short(meta?.source, 64), timestamp: short(meta?.timestamp, 40),
      retrieved_at: short(meta?.retrieved_at, 40), values: fields});
  };
  const current = (r: ReturnType<typeof useApi>) => r.error ? null : r.data;
  const stockQuote = quoteLive.data?.data?.ticker === ticker && !quoteLive.error && quoteLive.transport !== 'quiet';
  add('quote', stockQuote ? quote : null, {
    price: quote.price, change_pct: quote.change_pct, prev_close: quote.previous_close,
    open: quote.day_open, high: quote.day_high, low: quote.day_low, gap_pct: quote.gap_pct,
    session: quote.session_label, extended_price: quote.extended_price,
    extended_session: quote.extended_session_label, extended_change_pct: quote.extended_change_pct,
    currency: quote.currency, exchange: quote.exchange, delay: quoteLive.data?.delay,
    date_et: quote.date_et, next_open: quote.next_regular_open,
  }, ticker);
  if (path) add('daily', historySnapshot(history), {
    close:path.last_close, change_pct:path.ret_1d, ret_5d:path.ret_5d, ret_20d:path.ret_20d,
    ma20:ma.ma20, volume_ratio:path.volume_ratio, range_pct:path.range_pos, bars:path.bar_count,
  }, ticker);
  if (session) add('intraday', historySnapshot(history1m), {
    change_pct:session.session_change_pct, high:session.session_high, low:session.session_low, bars:session.bar_count,
  }, ticker);
  if (ticker !== benchSymbol) {
    if (benchPath) add('benchmark', current(benchHistory), {
      close:benchPath.last_close, change_pct:benchPath.ret_1d, ret_5d:benchPath.ret_5d, ret_20d:benchPath.ret_20d,
    }, benchSymbol);
    if (benchSession) add('benchmark', current(bench1m), {intraday_pct:benchSession.session_change_pct}, benchSymbol);
    if (path?.status === 'ok' && benchPath?.status === 'ok') {
      add('relative', current(history), {rs_1d:relative.alpha_1d,rs_5d:relative.alpha_5d}, ticker);
    }
  }
  if (current(intelligence)) for (const event of events) {
    const raw = intelligence.data.events?.find((r:any) => (r.event_id || r.id) === event.event_id);
    if (!event.event_id || !raw || raw.user_material || String(raw.source_id).startsWith('material:')) continue;
    const published = Date.parse(event.published_at || '');
    const age = Date.now() - published;
    const status = !Number.isFinite(age) || age < 0 ? 'unavailable'
      : age > 7 * 86400000 || raw.source_status === 'stale' ? 'stale' : raw.source_status || 'ok';
    add('events', {status, source:event.source, timestamp:event.published_at, retrieved_at:raw.retrieved_at},
      {title:event.title, event_type:event.scope, impact:event.direction, event_id:event.event_id}, ticker);
  }
  for (const item of upcoming.items) add('calendar', current(calendar),
    {title:item.title, date:item.scheduled_at, event_type:item.scope, impact:item.importance_label}, ticker);
  if (sentiment) add('sentiment', current(news),
    {score:sentiment.score, label:sentiment.label, sample_size:sentiment.item_count, trend:sentiment.trend_delta}, ticker);
  if (market.regime && market.regime !== 'unknown') add('macro', current(regime),
    {indicator:'regime', value:market.regime, trend:market.regime_label});
  add('breadth', current(breadth), {ratio:market.breadth_ratio, scope:market.breadth_scope, tone:market.breadth_tone});
  for (const item of sectors.items) add('sector', current(breadth),
    {sector:item.name, change_pct:item.change_pct, count:item.count});
  for (const index of indexPulse.items) {
    const raw = current(overview)?.data?.indices?.find((i:any) => (i.data || i).ticker === index.ticker);
    add('index', current(overview)?.status === 'ok' && raw?.status ? raw : current(overview),
      {index:index.ticker, price:index.price, change_pct:index.change_pct});
  }
  for (const metric of [pulse?.vix,pulse?.term,pulse?.credit]) {
    if (!metric || !current(marketMood) || marketMood.data.status === 'stale') continue;
    add('pulse', {...metric, timestamp:metric.as_of}, {indicator:metric.id,value:metric.value,move_pct:metric.change_pct});
  }
  if (current(postmortem)?.data?.action) add('strategy', current(postmortem),
    {state:signal.status, signal:signal.action, note:[...signal.hold_reasons,...signal.evidence_gaps].join('；')}, ticker);

  return (
    <div className="stock-judgment" aria-label="个股判断">
      <aside className="panel sj-watch" aria-label="自选快速切换判断">
        <div className="panel-title">
          <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('自选切换')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('自选切换')}catch{}}}}>自选切换</span></h2>
          <span title={(moversOnly ? `仅异动筛选后 ${watchRows.length} / 自选 ${symbols.length}` : `自选 ${symbols.length}`) + (alphaMovers.items.length ? ` · α异动 ${alphaMovers.items.length}` : '')}>
            <button
              type="button"
              className="sj-alpha-count"
              title="复制自选代码列表"
              onClick={async () => {
                try { await navigator.clipboard.writeText((moversOnly ? watchRows : symbols).join(' ')); } catch { /* ignore */ }
              }}
            >
              {moversOnly ? `${watchRows.length}/${symbols.length}` : symbols.length}
            </button>
            {alphaMovers.items.length ? (
              <button
                type="button"
                className="sj-alpha-count"
                title={`点击复制α并切到 α 序 · Shift仅复制 · 热键 x 循环 · 相对 ${benchSymbol}`}
                onClick={async (e) => {
                  const line = alphaMovers.items.map((m) => `${m.symbol} α${m.alpha >= 0 ? '+' : ''}${m.alpha.toFixed(1)}`).join(' · ');
                  try { await navigator.clipboard.writeText(`${line} · vs ${benchSymbol}`); } catch { /* ignore */ }
                  if (!e.shiftKey) setWatchSort('alpha');
                }}
                disabled={benchChange == null}
              >
                {' '}·α{alphaMovers.items.length}
              </button>
            ) : null}
            {gapMovers.items.length ? (
              <button
                type="button"
                className="sj-alpha-count"
                title={"切到首只跳空票" + SOFT_SHIFT_COPY_TAIL + " · 热键 g 循环"}
                onClick={async (e) => {
                  if (e.shiftKey) {
                    const line = gapMovers.items.map((m) => `${m.symbol} 跳${m.gap_pct >= 0 ? '+' : ''}${m.gap_pct.toFixed(1)}%`).join(' · ');
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onSelect(gapMovers.items[0].symbol);
                }}
              >
                {' '}·跳{gapMovers.items.length}
              </button>
            ) : null}
            {!!watchRows.length && (
              <button
                type="button"
                className="sj-watch-copy"
                title="复制当前自选列表扫读"
                onClick={async () => {
                  const line = watchRows.map((sym) => {
                    const ch = quoteChangePct(quotes[sym]);
                    const alpha = String(sym).toUpperCase() === benchSymbol ? null : alphaVsBench(ch, benchChange);
                    const gap = quoteGapPct(quotes[sym]);
                    const gapTag = gap != null && Math.abs(gap) >= 0.5 ? gap : null;
                    return `${sym}${ch != null ? ` ${ch >= 0 ? '+' : ''}${ch.toFixed(1)}%` : ''}${alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : ''}${gapTag != null ? ` 跳${gapTag >= 0 ? '+' : ''}${gapTag.toFixed(1)}` : ''}`;
                  }).join(' · ');
                  try { await navigator.clipboard.writeText(line + (benchChange != null ? ` · vs ${benchSymbol}` : '')); } catch { /* ignore */ }
                }}
              >
                {' '}复制
              </button>
            )}
          </span>
        </div>
        {symbols.length > 0 && <>
        <div className="sj-watch-sort" role="group" aria-label="自选排序">
          <button type="button" title={"按自选顺序排列" + SOFT_SHIFT_COPY_TAIL} aria-pressed={watchSort === 'list'} className={watchSort === 'list' ? 'active' : ''} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('自选序')}catch{};return}setWatchSort('list')}}>自选序</button>
          <button type="button" title={"按当日涨跌排序" + SOFT_SHIFT_COPY_TAIL} aria-pressed={watchSort === 'move'} className={watchSort === 'move' ? 'active' : ''} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('涨跌序')}catch{};return}setWatchSort('move')}}>涨跌序</button>
          <button type="button" className={watchSort === 'alpha' ? 'active' : ''} aria-pressed={watchSort === 'alpha'} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('α序')}catch{};return}setWatchSort('alpha')}} disabled={benchChange == null} title={benchChange == null ? `需要 ${benchSymbol} 报价或指数脉搏` : `按 |α| 相对 ${benchSymbol}` + SOFT_SHIFT_COPY_TAIL}>α序</button>
          {benchChange == null && (
            <button type="button" className="sj-linkish" title={`打开市场趋势核对 ${benchSymbol}（判断页热键 m；全局 Alt+3）· ${SOFT_MACRO_NE_STOCK}`} onClick={() => onOpenTrends?.()}>取{benchSymbol}脉搏</button>
          )}
          <button type="button" className={moversOnly ? 'active' : ''} aria-pressed={moversOnly} aria-keyshortcuts="f" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(moversOnly?'仅异动·开':'仅异动·关')}catch{};return}setMoversOnly((v) => !v)}} title={"仅显示 |涨跌|≥2%（当前票始终保留）· 热键 f" + SOFT_SHIFT_COPY_STATUS_TAIL}>仅异动</button>{benchChange == null && symbols.length > 0 ? (<button type="button" className="sj-linkish source-note" title="α 相对基准当日涨跌差，需自选内已有基准报价；点击尝试加入自选" onClick={()=>{if(onAdd){onAdd(benchSymbol)} else {try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'judgment'}))}catch{}}}}>α 需自选含 {benchSymbol}</button>) : null}
        </div>
        <p className="sj-movers" aria-label="自选异动">
          {movers.items.length
            ? (
              <>
                <button type="button" className="sj-linkish sj-strip-label" aria-label={moversOnly ? '关闭仅异动' : '开启仅异动'} title={moversOnly ? '关闭仅异动' : '开启仅异动（|涨跌|≥2%）'} onClick={() => setMoversOnly((v) => !v)}><small>异动{moversOnly ? '·开' : ''} </small></button>
                {movers.items.map((m, i) => {
                  const alpha = String(m.symbol).toUpperCase() === benchSymbol ? null : alphaVsBench(m.change_pct, benchChange);
                  return (
                    <span key={m.symbol}>
                      {i > 0 ? ' · ' : null}
                      <button type="button" className="sj-linkish" title={alpha != null ? `α vs ${benchSymbol} · Alt+开图` : `切换到 ${m.symbol} · Alt+开图`} onClick={(e) => {if(e.altKey){e.preventDefault();onSelect(m.symbol);try{window.dispatchEvent(new CustomEvent(e.shiftKey?'mp.desk.openPrice':'mp.desk.openChart'))}catch{}return}onSelect(m.symbol)}}>
                        {m.symbol} {m.change_pct >= 0 ? '+' : ''}{m.change_pct.toFixed(2)}%
                        {alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : ''}
                      </button>
                    </span>
                  );
                })}
                {' '}
                <button
                  type="button"
                  className="sj-linkish"
                  title="复制异动一行"
                  onClick={async () => {
                    const line = movers.items.map((m) => {
                      const alpha = String(m.symbol).toUpperCase() === benchSymbol ? null : alphaVsBench(m.change_pct, benchChange);
                      return `${m.symbol} ${m.change_pct >= 0 ? '+' : ''}${m.change_pct.toFixed(2)}%${alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : ''}`;
                    }).join(' · ');
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  }}
                >
                  复制
                </button>
              </>
            )
            : (
              <small>
                {movers.note}
                {gapMovers.items.length ? ' · 下方另有跳空扫读' : ''}
                {moversOnly ? <>{' '}<button type="button" className="sj-linkish" title={"关闭仅异动（热键 f）" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="f" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('显示全部')}catch{};return}setMoversOnly(false)}}>显示全部</button></> : null}
              </small>
            )}
        </p>
        <p className="sj-alpha-movers" aria-label="α异动">
          {alphaMovers.items.length
            ? (
              <>
                <button type="button" className="sj-linkish sj-strip-label" aria-label="切到 α 序" title={`切到 α 序 · vs ${benchSymbol}`} onClick={() => setWatchSort('alpha')} disabled={benchChange == null}><small>α异动 </small></button>
                {alphaMovers.items.map((m, i) => (
                  <span key={m.symbol}>
                    {i > 0 ? ' · ' : null}
                    <button type="button" className="sj-linkish" title={`α vs ${benchSymbol} · Alt+开图`} onClick={(e) => {if(e.altKey){e.preventDefault();onSelect(m.symbol);try{window.dispatchEvent(new CustomEvent(e.shiftKey?'mp.desk.openPrice':'mp.desk.openChart'))}catch{}return}onSelect(m.symbol)}}>
                      {m.symbol} α{m.alpha >= 0 ? '+' : ''}{m.alpha.toFixed(1)}
                    </button>
                  </span>
                ))}
                {' '}
                <button
                  type="button"
                  className="sj-linkish"
                  title="复制 α 异动一行"
                  onClick={async () => {
                    const line = alphaMovers.items.map((m) => `${m.symbol} α${m.alpha >= 0 ? '+' : ''}${m.alpha.toFixed(1)}`).join(' · ');
                    try { await navigator.clipboard.writeText(`${line} · vs ${benchSymbol}`); } catch { /* ignore */ }
                  }}
                >
                  复制
                </button>
              </>
            )
            : (benchChange != null ? <small>{alphaMovers.note}</small> : null)}
        </p>
          {gapMovers.items.length > 0 && (
            <p className="sj-alpha-movers" aria-label="跳空">
              <button type="button" className="sj-linkish sj-strip-label" aria-label="切到首只跳空票" title="切到首只跳空票（热键 g 循环）" onClick={() => onSelect(gapMovers.items[0].symbol)}><small>跳空 </small></button>
              {gapMovers.items.map((m, i) => (
                <span key={m.symbol}>
                  {i > 0 ? ' · ' : null}
                  <button type="button" className="sj-linkish" title={'开盘相对昨收 · Alt+开图 · Alt+Shift价量 · ' + SOFT_SCROLL_HIGHLIGHT} onClick={(e) => {if(e.altKey){e.preventDefault();onSelect(m.symbol);try{window.dispatchEvent(new CustomEvent(e.shiftKey?'mp.desk.openPrice':'mp.desk.openChart'))}catch{}return}onSelect(m.symbol)}}>
                    {m.symbol} 跳{m.gap_pct >= 0 ? '+' : ''}{m.gap_pct.toFixed(1)}%
                  </button>
                </span>
              ))}
              {' '}
              <button
                type="button"
                className="sj-linkish"
                title="复制跳空一行"
                onClick={async () => {
                  const line = gapMovers.items.map((m) => `${m.symbol} 跳${m.gap_pct >= 0 ? '+' : ''}${m.gap_pct.toFixed(1)}%`).join(' · ');
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                }}
              >
                复制
              </button>
            </p>
          )}
          {symbols.length > 0 && gapMovers.items.length === 0 ? (
            <p className="source-note" role="status"><span title={SOFT_SHIFT_COPY_GAP_EMPTY} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('今日自选暂无 |跳空|≥0.5%（不编造）')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('今日自选暂无 |跳空|≥0.5%（不编造）')}catch{}}}}>今日自选暂无 |跳空|≥0.5%（不编造）。</span>{' '}<PathCtas extras={['search','trends']} /></p>
          ) : null}
          {symbols.length > 0 && benchChange != null && alphaMovers.items.length === 0 ? (
            <p className="source-note" role="status"><span title={SOFT_SHIFT_COPY_ALPHA_EMPTY} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`今日自选暂无 |α|≥1.5% vs ${benchSymbol}（不编造）`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`今日自选暂无 |α|≥1.5% vs ${benchSymbol}（不编造）`)}catch{}}}}>今日自选暂无 |α|≥1.5% vs {benchSymbol}（不编造）。</span>{' '}<button type="button" className="sj-linkish" title={`需要自选含 ${benchSymbol} 才有α；点击尝试加入`} onClick={()=>{if(onAdd){onAdd(benchSymbol)}}}>加 {benchSymbol}</button>{' '}<PathCtas extras={['search']} /></p>
          ) : null}
          {recent.length === 0 ? (
            <p className="source-note" role="status"><span title={SOFT_SHIFT_COPY_RECENT_EMPTY} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('暂无最近浏览（本机）')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('暂无最近浏览（本机）')}catch{}}}}>暂无最近浏览（本机）。切票后会出现在此。</span>{' '}<PathCtas extras={['search']} /></p>
          ) : null}
        </>}
        <details className="sj-keys"><summary>切换快捷键</summary>
          <p className="source-note sj-hotkeys-hint" role="status"><span title={SOFT_SHIFT_COPY_HOTKEY_HINT} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('键盘 j/k 切票 · Alt/Alt+Shift开图 · u 复制标题 · c 开K线/Shift+c价量 · m 趋势 · n 舆情 · p 提醒 · a 排序 · b/Shift+b 基准 · f 仅异动 · g 跳空 · x α')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('键盘 j/k 切票 · Alt/Alt+Shift开图 · u 复制标题 · c 开K线/Shift+c价量 · m 趋势 · n 舆情 · p 提醒 · a 排序 · b/Shift+b 基准 · f 仅异动 · g 跳空 · x α')}catch{}}}}>键盘 j/k 切票 · Alt/Alt+Shift开图 · u标题{quotePending ? ' · 同步中可开K线' : ''} · c 开K线/Shift+c价量 · m 趋势 · n 舆情 · p 提醒 · b/Shift+b 基准 · a 排序（当前{watchSort === 'list' ? '自选序' : watchSort === 'move' ? '涨跌序' : 'α序'}）{moversOnly ? ' · 仅异动' : ''}{gapMovers.items.length ? ' · g 跳空' : ''}{alphaMovers.items.length ? ' · x α' : ''}
          {benchChange != null ? ` · α=涨跌−${benchSymbol}（${pct(benchChange)}）` : ''}
        </span></p>
        </details>
        <div className="sj-watch-list">
          {watchRows.length ? watchRows.map((s) => {
            const raw = quotes[s]?.data || {};
            const q = raw.regular || raw;
            const ch = quoteChangePct(quotes[s]);
            const alpha = String(s).toUpperCase() === benchSymbol ? null : alphaVsBench(ch, benchChange);
            const sess = sessionLabel(raw.market_clock?.session || raw.session);
            const dayOpen = typeof raw.day_open === 'number' && Number.isFinite(raw.day_open) ? raw.day_open : null;
            const px = typeof q.price === 'number' && Number.isFinite(q.price) ? q.price : null;
            const fromOpen = (px != null && dayOpen != null && dayOpen !== 0) ? ((px - dayOpen) / dayOpen) * 100 : null;
            const dayHigh = typeof raw.day_high === 'number' && Number.isFinite(raw.day_high) ? raw.day_high : null;
            const dayLow = typeof raw.day_low === 'number' && Number.isFinite(raw.day_low) ? raw.day_low : null;
            const dayPos = (px != null && dayHigh != null && dayLow != null && dayHigh > dayLow) ? ((px - dayLow) / (dayHigh - dayLow)) * 100 : null;
            const nearTag = dayPos != null && dayPos >= 90 ? '近高' : dayPos != null && dayPos <= 10 ? '近低' : null;
            const prevClose = typeof raw.previous_close === 'number' && Number.isFinite(raw.previous_close) ? raw.previous_close : null;
            const gapPct = (dayOpen != null && prevClose != null && prevClose !== 0) ? ((dayOpen - prevClose) / prevClose) * 100 : null;
            const gapTag = gapPct != null && Math.abs(gapPct) >= 0.3 ? gapPct : null;
            const staleAge = quotes[s]?.status === 'stale' ? ageLabel(quotes[s]?.retrieved_at) : null;
            const bar = ch == null ? 0 : Math.min(100, Math.abs(ch) * 12);
            return (
              <button key={s} type="button" className={s === ticker ? 'active' : ''} title={'点击切换 · Alt+开图（跟上次页签） · Alt+Shift 强制价量 · ' + SOFT_SCROLL_HIGHLIGHT + SOFT_SHIFT_COPY_SCAN_TAIL} onClick={async (e) => {
                if (e.altKey) {
                  e.preventDefault();
                  onSelect(s);
                  try {
                    window.dispatchEvent(new CustomEvent(e.shiftKey ? 'mp.desk.openPrice' : 'mp.desk.openChart'));
                  } catch { /* ignore */ }
                  return;
                }
                if (e.shiftKey) {
                  const gapBit = gapTag != null ? ` 跳${gapTag >= 0 ? '+' : ''}${gapTag.toFixed(1)}` : '';
                  const alphaBit = alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : '';
                  const line = `${s}${ch != null ? ` ${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%` : ''}${alphaBit}${gapBit}${benchChange != null ? ` · vs ${benchSymbol}` : ''}`;
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  return;
                }
                onSelect(s);
              }}>
                <span className="sj-watch-row">
                  <b>{s}{s === ticker && !inWatch ? ' · 当前' : ''}{sess ? <span role="button" tabIndex={0} className="sj-watch-session sj-watch-session-hit" title={(sess==='休市'?SOFT_CALENDAR_OPEN_CONTEXT_MID:'会话')+SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{e.stopPropagation();if(e.shiftKey){try{await navigator.clipboard.writeText(`${s} ${sess}`)}catch{};return}if(sess==='休市')onOpenCalendar?.()}} onKeyDown={(e)=>{if((e.key==='Enter'||e.key===' ')&&sess==='休市'){e.preventDefault();e.stopPropagation();onOpenCalendar?.()}}}> {sess}</span> : null}{nearTag ? <small className="sj-watch-near" title="日高低区间位置"> {nearTag}</small> : null}{staleAge ? (
                  <span
                    role="button"
                    tabIndex={0}
                    className="sj-watch-stale sj-linkish"
                    title={`陈·缓存取得年龄 ${staleAge} · 保留原取得时间 · 点击复制`}
                    onClick={async (e) => {
                      e.stopPropagation();
                      const gotAt = quotes[s]?.retrieved_at;
                      const line = `${s} 陈${staleAge}（保留原时间）` + (gotAt ? ` · 取得 ${dateTime(gotAt)}` : '');
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    }}
                  >
                    {' '}陈{staleAge}
                  </span>
                ) : null}</b>
                  <span className={'sj-watch-bar ' + tone(ch)} style={{width: bar + '%'}} aria-hidden />
                </span>
                <span className={tone(ch)}>
                  {money(q.price)} {pct(ch)}
                  {fromOpen != null && Math.abs(fromOpen) >= 1 && (
                    <small className={'sj-watch-fromopen ' + tone(fromOpen)} title="相对当日开盘">
                      {' 自开'}{fromOpen >= 0 ? '+' : ''}{fromOpen.toFixed(1)}
                    </small>
                  )}
                  {gapTag != null && (
                    <small className={'sj-watch-gap ' + tone(gapTag)} title="开盘相对昨收">
                      {' 跳'}{gapTag >= 0 ? '+' : ''}{gapTag.toFixed(1)}
                    </small>
                  )}
                  {alpha != null && (
                    <small className={'sj-watch-alpha ' + tone(alpha)} title={`相对 ${benchSymbol} 当日涨跌差，仅已取到报价`}>
                      {' α'}{alpha >= 0 ? '+' : ''}{alpha.toFixed(1)}
                    </small>
                  )}
                  {(() => {
                    const ext = raw?.extended && typeof raw.extended === 'object' ? raw.extended : null;
                    if (!ext) return null;
                    const ec = typeof ext.change_pct === 'number' && Number.isFinite(ext.change_pct) ? ext.change_pct : null;
                    const es = sessionLabel(ext.session);
                    if (es !== '盘前' && es !== '盘后') return null;
                    return (
                      <small className={'sj-watch-ext ' + tone(ec)} title={es || '扩展时段'}>
                        {' '}{es}{ec != null ? ` ${ec >= 0 ? '+' : ''}${ec.toFixed(1)}` : ''}
                      </small>
                    );
                  })()}
                </span>
              </button>
            );
          }) : <p className="source-note" role="status">顶部搜索代码后即可判断；可再加入自选便于切换。 <PathCtas hideChart extras={['search']} /></p>}
          {moversOnly && symbols.length > 0 && watchRows.filter((s) => s !== ticker).length === 0 && (
            <p className="source-note" role="status">
              仅异动：暂无其他 |涨跌|≥2% 自选
              {' '}
              <button type="button" className="sj-linkish" title={"关闭仅异动（热键 f）" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="f" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('显示全部自选')}catch{};return}setMoversOnly(false)}}>显示全部自选</button>
              {' '}
              <button type="button" className="sj-linkish" title={SOFT_CHART_OPEN_ALT_TITLE} aria-keyshortcuts="Alt+2" onClick={async(e)=>{if(e.altKey){e.preventDefault();try{window.dispatchEvent(new CustomEvent(e.shiftKey?'mp.desk.openPrice':'mp.desk.openChart'))}catch{};return}if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)?.()}}>开K线</button>
              {' '}
              {' '}<button type="button" className="sj-linkish" title={SOFT_NEWS_BTN_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>看舆情</button><button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button>
            </p>
          )}
          {ticker && !inWatch && onAdd && (
            <button type="button" title="加入本机自选" className="sj-add-watch" onClick={() => onAdd(ticker)}>将 {ticker} 加入自选</button>
          )}
          {symbols.length > 0 && symbols.length < 3 && (
            <p className="source-note" role="status">
              <span title={SOFT_SHIFT_COPY_WATCH_FEW} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('自选较少，扫读异动/跳空更有用时建议再加几只（上限 20）')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('自选较少，扫读异动/跳空更有用时建议再加几只（上限 20）')}catch{}}}}>自选较少，扫读异动/跳空更有用时建议再加几只（上限 20）</span>
              {' '}
              <PathCtas extras={['search']} />
              {onAdd && !symbols.map((x)=>String(x).toUpperCase()).includes(benchSymbol) ? (
                <>
                  {' '}
                  <button type="button" className="sj-linkish" title={`加入基准 ${benchSymbol} 以便算 α`} onClick={() => onAdd(benchSymbol)}>加 {benchSymbol}</button>
                </>
              ) : null}
            </p>
          )}
          {!!recent.filter((s) => s !== ticker).length && (
            <div className="sj-recent" aria-label="最近浏览">
              <button type="button" className="sj-linkish sj-strip-label" title="循环最近浏览（热键 r）" onClick={() => { const pool = recent.filter((sym) => sym && sym !== ticker); if (pool[0]) onSelect(pool[0]); }}><small>最近 </small></button>
              <button
                type="button"
                className="sj-recent-copy"
                title="复制最近浏览扫读"
                onClick={async () => {
                  const lines = recent.filter((sym) => sym !== ticker).slice(0, 5).map((sym) => {
                    const ch = quoteChangePct(quotes[sym]);
                    const alpha = String(sym).toUpperCase() === benchSymbol ? null : alphaVsBench(ch, benchChange);
                    const gap = quoteGapPct(quotes[sym]);
                    const gapTag = gap != null && Math.abs(gap) >= 0.5 ? gap : null;
                    return `${sym}${ch != null ? ` ${ch >= 0 ? '+' : ''}${ch.toFixed(1)}%` : ''}${alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : ''}${gapTag != null ? ` 跳${gapTag >= 0 ? '+' : ''}${gapTag.toFixed(1)}` : ''}`;
                  });
                  try { await navigator.clipboard.writeText(lines.join(' · ')); } catch { /* ignore */ }
                }}
              >
                复制
              </button>
              {recent.filter((s) => s !== ticker).slice(0, 5).map((s) => {
                const ch = quoteChangePct(quotes[s]);
                const alpha = String(s).toUpperCase() === benchSymbol ? null : alphaVsBench(ch, benchChange);
                const raw = quotes[s]?.data || {};
                const sess = sessionLabel(raw.market_clock?.session || raw.session);
                const px = typeof (raw.regular || raw).price === 'number' ? (raw.regular || raw).price : null;
                const dayHigh = typeof raw.day_high === 'number' && Number.isFinite(raw.day_high) ? raw.day_high : null;
                const dayLow = typeof raw.day_low === 'number' && Number.isFinite(raw.day_low) ? raw.day_low : null;
                const dayPos = (px != null && dayHigh != null && dayLow != null && dayHigh > dayLow) ? ((px - dayLow) / (dayHigh - dayLow)) * 100 : null;
                const near = dayPos != null && dayPos >= 90 ? '近高' : dayPos != null && dayPos <= 10 ? '近低' : null;
                const dayOpen = typeof raw.day_open === 'number' && Number.isFinite(raw.day_open) ? raw.day_open : null;
                const prevClose = typeof raw.previous_close === 'number' && Number.isFinite(raw.previous_close) ? raw.previous_close : null;
                const gapPct = (dayOpen != null && prevClose != null && prevClose !== 0) ? ((dayOpen - prevClose) / prevClose) * 100 : null;
                const gapTag = gapPct != null && Math.abs(gapPct) >= 0.3 ? gapPct : null;
                const fromOpen = (px != null && dayOpen != null && dayOpen !== 0) ? ((px - dayOpen) / dayOpen) * 100 : null;
                const ext = raw.extended && typeof raw.extended === 'object' ? raw.extended : null;
                const extCh = ext && typeof ext.change_pct === 'number' && Number.isFinite(ext.change_pct) ? ext.change_pct : null;
                const extSess = ext ? sessionLabel(ext.session) : null;
                const extTag = (extSess === '盘前' || extSess === '盘后') ? extSess : null;
                return (
                  <button key={s} type="button" className={ch != null ? tone(ch) : undefined} title={(alpha != null ? `α vs ${benchSymbol} · ` : '') + 'Alt+开图 · Alt+Shift价量' + SOFT_SHIFT_COPY_SCAN_TAIL} onClick={async (e) => {
                    if (e.altKey) {
                      e.preventDefault();
                      onSelect(s);
                      try { window.dispatchEvent(new CustomEvent(e.shiftKey ? 'mp.desk.openPrice' : 'mp.desk.openChart')); } catch { /* ignore */ }
                      return;
                    }
                    if (e.shiftKey) {
                      const gapBit = gapTag != null ? ` 跳${gapTag >= 0 ? '+' : ''}${gapTag.toFixed(1)}` : '';
                      const alphaBit = alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : '';
                      const line = `${s}${ch != null ? ` ${ch >= 0 ? '+' : ''}${ch.toFixed(1)}%` : ''}${alphaBit}${gapBit}`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onSelect(s);
                  }}>
                    {s}{sess ? ` ${sess}` : ''}{near ? ` ${near}` : ''}{gapTag != null ? ` 跳${gapTag >= 0 ? '+' : ''}${gapTag.toFixed(1)}` : ''}{fromOpen != null && Math.abs(fromOpen) >= 1 ? ` 自开${fromOpen >= 0 ? '+' : ''}${fromOpen.toFixed(1)}` : ''}{ch != null ? ` ${ch >= 0 ? '+' : ''}${ch.toFixed(1)}%` : ''}{alpha != null ? ` α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : ''}{extTag ? ` ${extTag}${extCh != null ? `${extCh >= 0 ? '+' : ''}${extCh.toFixed(1)}` : ''}` : ''}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </aside>

      <section className="sj-main">
        <PageOutlook key={ticker + ':' + benchSymbol} ticker={ticker} benchmark={benchSymbol}
          rows={rows} readiness={readiness}
          localTone={stockQuote && quote.status === 'ok' && quote.price != null ? toneLabel : quotePending ? '同步中' : '证据不足'} />

        <header className="panel sj-hero">
          <div>
            <h1>
              <button
                type="button"
                className="sj-ticker-copy"
                title={quote.name ? `点击复制 ${ticker} ${quote.name}` + SOFT_SHIFT_COPY_SCAN_ROW_TAIL : '点击复制代码' + SOFT_SHIFT_COPY_SCAN_ROW_TAIL}
                onClick={async (e) => {
                  try {
                    let text = quote.name ? `${ticker} ${quote.name}` : ticker;
                    if (e.shiftKey) {
                      const ch = quote.change_pct;
                      const alpha = String(ticker).toUpperCase() === benchSymbol ? null : alphaVsBench(ch, benchChange);
                      const gap = quote.gap_pct != null && Math.abs(quote.gap_pct) >= 0.3 ? quote.gap_pct : null;
                      text = [
                        ticker,
                        quote.name || '',
                        quote.price != null ? String(quote.price) : '',
                        ch != null ? `${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%` : '',
                        gap != null ? `跳${gap >= 0 ? '+' : ''}${gap.toFixed(1)}%` : '',
                        alpha != null ? `α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)}` : '',
                      ].filter(Boolean).join(' ');
                    }
                    await navigator.clipboard.writeText(text);
                    setCopied(true);
                    window.setTimeout(() => setCopied(false), 1500);
                  } catch { /* ignore */ }
                }}
              >
                {ticker}
              </button>
              {quote.session_label && (
                <button type="button" className="sj-session sj-session-hit" title={(quote.session_label === '休市' ? `${quote.session || quote.session_label} · ${SOFT_CALENDAR_OPEN_CONTEXT_MID}` : `${quote.session || quote.session_label} · ${SOFT_CHART_SESSION_MID}`)+SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} ${quote.session_label}`); } catch { /* ignore */ }
                    return;
                  }
                  if (quote.session_label === '休市') onOpenCalendar();
                  else onOpenChart();
                }}>
                  {quote.session_label}
                </button>
              )}
              {copied && <span className="sj-copied" role="status">已复制</span>}
              <InfoHint label="判断页说明">
                本页自动汇总日线路径、大事小事、标题情绪、市场背景与策略复盘，供走势参考。你不需要写笔记。结论不是投资建议。
              </InfoHint>
            </h1>
            {(quote.name || quote.exchange) && (
              <p className="sj-name">
                {quote.name || '名称未提供'}
                {quote.exchange ? ` · ${quote.exchange}` : ''}
                {quote.currency ? ` · ${quote.currency}` : ''}
              </p>
            )}
            <button type="button" className="sj-price sj-price-hit" title="复制报价一行（含跳空若有）" onClick={async () => { const gapBit = quote.gap_pct != null && Math.abs(quote.gap_pct) >= 0.3 ? ` · 跳${quote.gap_pct >= 0 ? '+' : ''}${quote.gap_pct.toFixed(1)}%` : ''; const line = `${ticker} ${money(quote.price)} ${pct(quote.change_pct)}${gapBit}${quote.status === 'stale' ? ' · 陈（保留原时间）' : ''}`; try { await navigator.clipboard.writeText(line); } catch { /* ignore */ } }}>
              <strong className={tone(quote.change_pct)}>{money(quote.price)}</strong>
              <span className={tone(quote.change_pct)}>{pct(quote.change_pct)}</span>
              <small title={quote.source_time_note || undefined}>
                {quote.status === 'stale' ? '陈（保留原时间） · ' : ''}
                {quote.timestamp
                  ? dateTime(quote.timestamp)
                  : quote.retrieved_at
                    ? `本机取得 ${dateTime(quote.retrieved_at)} · 源时间未提供`
                    : '源时间未提供'}
                {quote.retrieved_at && ageLabel(quote.retrieved_at) ? ` · 取得 ${ageLabel(quote.retrieved_at)}` : ''}
                {quote.source ? ` · ${quote.source}` : ''}
              </small>
            </button>
            {quote.extended_price != null && (
              <button type="button" className="sj-extended sj-extended-hit" aria-label="扩展时段报价" title={SOFT_CHART_EXTENDED_TITLE} onClick={async (e) => {
                if (e.shiftKey) {
                  const line = `${ticker} ${quote.extended_session_label || '扩展'} ${money(quote.extended_price)} ${pct(quote.extended_change_pct)} · 相对常规参考价`;
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  return;
                }
                onOpenChart();
              }}>
                <span>{quote.extended_session_label || '扩展时段'}</span>
                <strong className={tone(quote.extended_change_pct)}>{money(quote.extended_price)}</strong>
                <span className={tone(quote.extended_change_pct)}>{pct(quote.extended_change_pct)}</span>
                <small>相对常规参考价，非完整成交保证</small>
              </button>
            )}
            {(quote.previous_close != null || quote.day_high != null || quote.day_low != null) && (
              <p className="sj-day-range" aria-label="日内区间">
                {quote.previous_close != null && (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '昨收'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 昨收 ${money(quote.previous_close)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>昨收 {money(quote.previous_close)}</button>
                )}
                {quote.day_high != null && (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '日高'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 日高 ${money(quote.day_high)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>高 {money(quote.day_high)}</button>
                )}
                {quote.day_low != null && (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '日低'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 日低 ${money(quote.day_low)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>低 {money(quote.day_low)}</button>
                )}
                {quote.day_open != null && (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '开盘'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 开盘 ${money(quote.day_open)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>开 {money(quote.day_open)}</button>
                )}
                {quote.from_open_pct != null && (
                  <button type="button" className={'sj-stat-hit ' + (tone(quote.from_open_pct) || '')} title={SOFT_CHART_STAT_COPY_MID + '自开盘'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 自开盘 ${pct(quote.from_open_pct)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>自开盘 {pct(quote.from_open_pct)}</button>
                )}
                {quote.day_range_pos != null && (() => {
                  const pos = quote.day_range_pos as number;
                  return (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '日区间'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 日区间 ${pos.toFixed(0)}%`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>日区间 {pos.toFixed(0)}%</button>
                  );
                })()}
                {quote.dist_high_pct != null && (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '距高'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 距高 ${pct(quote.dist_high_pct)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>距高 {pct(quote.dist_high_pct)}</button>
                )}
                {quote.dist_low_pct != null && (
                  <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '距低'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 距低 ${pct(quote.dist_low_pct)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>距低 {pct(quote.dist_low_pct)}</button>
                )}
                {quote.day_range_pos != null && quote.day_range_pos >= 90 && (() => {
                  const pos = quote.day_range_pos as number;
                  return (
                  <button type="button" className="sj-stat-hit up" title={SOFT_CHART_STAT_COPY_MID + '近高位'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 近高位 区间${pos.toFixed(0)}%`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>近高位</button>
                  );
                })()}
                {quote.day_range_pos != null && quote.day_range_pos <= 10 && (() => {
                  const pos = quote.day_range_pos as number;
                  return (
                  <button type="button" className="sj-stat-hit down" title={SOFT_CHART_STAT_COPY_MID + '近低位'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 近低位 区间${pos.toFixed(0)}%`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>近低位</button>
                  );
                })()}
                {quote.gap_pct != null && Math.abs(quote.gap_pct) >= 0.3 && (
                  <button type="button" className={'sj-stat-hit ' + (tone(quote.gap_pct) || '')} title={SOFT_CHART_STAT_COPY_MID + '跳空'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 跳空 ${pct(quote.gap_pct)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>跳空 {pct(quote.gap_pct)}</button>
                )}
                {path?.status !== 'stale' && path?.volume_ratio != null && (() => {
                  const vr = path.volume_ratio as number;
                  return (
                  <button type="button" className="sj-rel-hit" title={SOFT_CHART_STAT_COPY_MID + '量能'} onClick={async (e) => {
                    if (e.shiftKey) {
                      const tag = vr >= 1.5 ? '放量' : vr <= 0.6 ? '缩量' : '量能';
                      const line = `${ticker} ${tag} ${vr.toFixed(2)}x`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}>
                    量能 {vr.toFixed(2)}x
                    {vr >= 1.5 ? ' · 放量' : ''}
                    {vr <= 0.6 ? ' · 缩量' : ''}
                  </button>
                  );
                })()}
                <button type="button" className="sj-rel-hit" title="复制日内区间扫读一行" onClick={async () => {
                  const bits = [`${ticker}`];
                  if (quote.previous_close != null) bits.push(`昨收 ${money(quote.previous_close)}`);
                  if (quote.day_open != null) bits.push(`开 ${money(quote.day_open)}`);
                  if (quote.day_high != null) bits.push(`高 ${money(quote.day_high)}`);
                  if (quote.day_low != null) bits.push(`低 ${money(quote.day_low)}`);
                  if (quote.price != null) bits.push(`现 ${money(quote.price)}`);
                  if (quote.day_range_pos != null) bits.push(`区间 ${quote.day_range_pos.toFixed(0)}%`);
                  if (quote.gap_pct != null && Math.abs(quote.gap_pct) >= 0.3) bits.push(`跳${quote.gap_pct >= 0 ? '+' : ''}${quote.gap_pct.toFixed(1)}%`);
                  if (quote.status === 'stale') bits.push('陈（保留原时间）');
                  try { await navigator.clipboard.writeText(bits.join(' · ')); } catch { /* ignore */ }
                }}>复制区间</button>
              </p>
            )}
            {quote.session_label === '休市' && quote.next_regular_open && (
              <button
                type="button"
                className="source-note sj-next-open-hit"
                role="status"
                title={SJ_DESK_CALENDAR_OPEN_TIME_TITLE}
                onClick={async (e) => {
                  if (e.shiftKey) {
                    const line = `${ticker} 下次常规开盘 ${dateTime(quote.next_regular_open)}${etaLabel(quote.next_regular_open) ? ` · ${etaLabel(quote.next_regular_open)}` : ''}${quote.date_et ? ` · 行情日 ET ${quote.date_et}` : ''}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenCalendar();
                }}
              >
                下次常规开盘 {dateTime(quote.next_regular_open)}
                {etaLabel(quote.next_regular_open) ? ` · ${etaLabel(quote.next_regular_open)}` : ''}
                {quote.date_et ? ` · 行情日 ET ${quote.date_et}` : ''}
              </button>
            )}
            {identity.available && (identity.underlying || identity.asset_type === 'etf') && (
              <p className="sj-identity" role="status">
                {identity.asset_type === 'etf' ? 'ETF' : identity.asset_type || '标的'}
                {identity.underlying ? ` · 底层 ${identity.underlying}` : ''}
                {identity.note ? ` · ${identity.note}` : ''}
                {identity.underlying && (
                  <>
                    {' '}
                    <button type="button" className="sj-linkish" title={`切换到正股 ${identity.underlying}`} onClick={() => onSelect(identity.underlying!)}>
                      切换看 {identity.underlying}
                    </button>
                    {' '}
                    <button
                      type="button"
                      className="sj-linkish sj-identity-copy"
                      title="复制标的身份一行"
                      onClick={async () => {
                        const line = `${ticker} · ${identity.asset_type === 'etf' ? 'ETF' : identity.asset_type || '标的'}${identity.underlying ? ` · 底层 ${identity.underlying}` : ''}${identity.note ? ` · ${identity.note}` : ''}`;
                        try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      }}
                    >
                      复制身份
                    </button>
                  </>
                )}
              </p>
            )}
            {freshness.line && (
              <button
                type="button"
                className="sj-freshness sj-freshness-hit"
                role="status"
                title="点击复制新鲜度说明"
                onClick={async () => { try { await navigator.clipboard.writeText(freshness.line || ''); } catch { /* ignore */ } }}
              >
                {freshness.line}
              </button>
            )}
            {quoteLive.notice && (
              <p className="source-note" role="status">
                {quoteLive.notice}
                {' '}
                <button type="button" className="sj-linkish" title={SOFT_CHART_VERIFY_EXISTING_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)()}}>打开K线</button>{' '}<button type="button" className="sj-linkish" title={SOFT_NEWS_BTN_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>看舆情</button>{' '}<button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button>
              </p>
            )}
            {quoteLive.error && <p className="source-note" role="alert">报价刷新失败，已有数值以源时间为准。 <button type="button" className="sj-linkish" title={SOFT_CHART_VERIFY_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)()}}>打开K线核对</button>{' '}<button type="button" className="sj-linkish" title={SOFT_NEWS_BTN_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>看舆情</button>{' '}<button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button></p>}
            {!connected && <p className="source-note" role="status">推送暂未连上，已有报价仍可看；刷新可能变慢。 <button type="button" className="sj-linkish" title={SOFT_CHART_OPEN_ALT_TITLE} aria-keyshortcuts="Alt+2" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)()}}>开K线</button>{' '}<button type="button" className="sj-linkish" title={SOFT_NEWS_BTN_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>看舆情</button>{' '}<button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button></p>}
          </div>
          <div className="sj-path" aria-label="路径摘要">
            <div className="sj-bench-toggle" role="group" aria-label="相对基准" aria-keyshortcuts="b Shift+b">
              <span>相对基准</span>
              <button type="button" className={benchSymbol === 'SPY' ? 'active' : ''} aria-pressed={benchSymbol === 'SPY'} title={(benchSymbol === 'SPY' ? '再点进入 SPY 判断' : '相对 SPY') + SOFT_BENCH_HK_COPY_TAIL} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('SPY')}catch{};return}benchSymbol === 'SPY' ? onSelect('SPY') : setBenchSymbol('SPY')}}>SPY</button>
              <button type="button" className={benchSymbol === 'QQQ' ? 'active' : ''} aria-pressed={benchSymbol === 'QQQ'} title={(benchSymbol === 'QQQ' ? '再点进入 QQQ 判断' : '相对 QQQ') + SOFT_BENCH_HK_COPY_TAIL} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('QQQ')}catch{};return}benchSymbol === 'QQQ' ? onSelect('QQQ') : setBenchSymbol('QQQ')}}>QQQ</button>
              <button type="button" className={benchSymbol === 'DIA' ? 'active' : ''} aria-pressed={benchSymbol === 'DIA'} title={(benchSymbol === 'DIA' ? '再点进入 DIA 判断' : '相对 DIA') + SOFT_BENCH_HK_COPY_TAIL} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('DIA')}catch{};return}benchSymbol === 'DIA' ? onSelect('DIA') : setBenchSymbol('DIA')}}>DIA</button>
              <button type="button" className={benchSymbol === 'IWM' ? 'active' : ''} aria-pressed={benchSymbol === 'IWM'} title={(benchSymbol === 'IWM' ? '再点进入 IWM 判断' : '相对 IWM') + SOFT_BENCH_HK_COPY_TAIL} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('IWM')}catch{};return}benchSymbol === 'IWM' ? onSelect('IWM') : setBenchSymbol('IWM')}}>IWM</button>
              {benchChange != null && (
                <button
                  type="button"
                  className={'sj-linkish sj-bench-chg ' + (tone(benchChange) || '')}
                  title={`${benchSymbol} 当日涨跌 · 点击复制 · α=个股涨跌−此值`}
                  onClick={async () => {
                    try { await navigator.clipboard.writeText(`${benchSymbol} ${benchChange >= 0 ? '+' : ''}${benchChange.toFixed(2)}%`); } catch { /* ignore */ }
                  }}
                >
                  {benchSymbol} {pct(benchChange)}
                </button>
              )}
              {benchChange != null && String(ticker).toUpperCase() !== benchSymbol && quote.change_pct != null && (
                <button
                  type="button"
                  className={'sj-linkish sj-stock-alpha ' + (tone(quote.change_pct - benchChange) || '')}
                  title="复制本票相对基准 α"
                  onClick={async () => {
                    const a = quote.change_pct! - benchChange;
                    try { await navigator.clipboard.writeText(`${ticker} α${a >= 0 ? '+' : ''}${a.toFixed(1)} · vs ${benchSymbol}`); } catch { /* ignore */ }
                  }}
                >
                  本票α{((quote.change_pct - benchChange) >= 0 ? '+' : '')}{(quote.change_pct - benchChange).toFixed(1)}
                </button>
              )}
            </div>
            <div className="sj-path-block">
              <small>近分时{sessionDual.points ? ` · vs ${benchSymbol}` : ''}</small>
              {historyNote(history1m, '分时')}
              {historyNote(bench1m, benchSymbol + ' 分时')}
              {sessionDual.primary ? (
                <button type="button" className="sj-spark-hit" title={SOFT_CHART_SPARK_TITLE} onClick={async (e) => { if (e.shiftKey) { try { await navigator.clipboard.writeText(`${ticker} 迷你走势`); } catch { /* ignore */ } return; } onOpenChart(); }}>
                  <svg className={'sj-spark sj-spark-dual ' + sessionTone} viewBox="0 0 160 36" width="160" height="36" role="img" aria-label={`近段分时相对${benchSymbol}`}>
                    {sessionDual.primaryArea && <path className="sj-spark-area" d={sessionDual.primaryArea} stroke="none" />}
                    <path className="sj-spark-bench" d={sessionDual.secondary} fill="none" strokeWidth="1.5" />
                    <path d={sessionDual.primary} fill="none" strokeWidth="2" />
                  </svg>
                </button>
              ) : sessionSpark ? (
                <button type="button" className="sj-spark-hit" title={SOFT_CHART_SPARK_TITLE} onClick={async (e) => { if (e.shiftKey) { try { await navigator.clipboard.writeText(`${ticker} 迷你走势`); } catch { /* ignore */ } return; } onOpenChart(); }}>
                  <svg className={'sj-spark ' + sessionTone} viewBox="0 0 160 36" width="160" height="36" role="img" aria-label="近段1分钟收盘">
                    {sessionArea && <path className="sj-spark-area" d={sessionArea} stroke="none" />}
                    <path d={sessionSpark} fill="none" strokeWidth="2" />
                  </svg>
                </button>
              ) : (
                <p className="source-note">{history1m.error ? `分时失败：${history1m.error}` : history1m.data ? '分时样本不足' : '分时加载中…'}{' '}<button type="button" className="sj-linkish" title={SOFT_CHART_FULL_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)()}}>打开K线</button></p>
              )}
              {!!sessionDual.points && (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_TREND_STAT_COPY_MID + '分时双线'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} 分时双线：灰=${benchSymbol} 色=${ticker}`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends?.();
                }}>
                  灰线 {benchSymbol} · 色线 {ticker}
                </button>
              )}
              {!sessionDual.points && ticker === benchSymbol && (
                <button
                  type="button"
                  className="sj-rel-hit sj-rel-label"
                  aria-keyshortcuts="b Shift+b"
                  title={"切换对照" + SOFT_SHIFT_COPY_BENCH_NOTE_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 当前即基准 ${benchSymbol} · Shift切换对照`); } catch { /* ignore */ }
                      return;
                    }
                    setBenchSymbol((prev) => (prev === 'SPY' ? 'QQQ' : prev === 'QQQ' ? 'DIA' : prev === 'DIA' ? 'IWM' : 'SPY'));
                  }}
                >
                  当前即基准 · 点此切换对照
                </button>
              )}
              {!sessionDual.points && ticker !== benchSymbol && history1m.data && !history1m.error && !bench1m.error && history1m.data.status !== 'stale' && bench1m.data?.status !== 'stale' && (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_TREND_STAT_COPY_MID + '等待说明'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} 等待分时双线对照 vs ${benchSymbol}`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends?.();
                }}>
                  等待分时对照 · 开趋势
                </button>
              )}
              <button type="button" className={'sj-stat-hit ' + (sessionTone || '')} title={SOFT_CHART_FULL_LABEL + "查看分时" + SOFT_SHIFT_COPY_INTRADAY_TAIL} onClick={async (e) => {
                if (e.shiftKey) {
                  const ch = session?.session_change_pct;
                  if (ch == null) return;
                  try { await navigator.clipboard.writeText(`${ticker} 分时 ${pct(ch)}`); } catch { /* ignore */ }
                  return;
                }
                onOpenChart();
              }}>
                {session?.session_change_pct != null ? pct(session.session_change_pct) : '—'}
              </button>
              {(session?.session_high != null || session?.session_low != null) && (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_CHART_STAT_COPY_MID + '分时高低'} onClick={async (e) => {
                  if (e.shiftKey) {
                    const line = `${ticker} 分时高 ${session?.session_high != null ? money(session.session_high) : '—'} · 低 ${session?.session_low != null ? money(session.session_low) : '—'}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenChart();
                }}>
                  高 {session?.session_high != null ? money(session.session_high) : '—'}
                  {' · '}
                  低 {session?.session_low != null ? money(session.session_low) : '—'}
                </button>
              )}
              {sessionAlpha != null && (
                <button type="button" className={'sj-rel-hit sj-rel-label ' + (tone(sessionAlpha) || '')} title={SOFT_TREND_STAT_COPY_MID + '分时α'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} 分时α ${pct(sessionAlpha)} vs ${benchSymbol}`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends?.();
                }}>
                  分时相对{benchSymbol} {pct(sessionAlpha)}
                </button>
              )}
              {session?.status !== 'stale' && session?.session_high != null && session?.session_low != null && quote.price != null && session.session_high > session.session_low && (() => {
                const pos = ((quote.price - session.session_low) / (session.session_high - session.session_low)) * 100;
                return (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_CHART_STAT_COPY_MID + '分时区间'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} 分时区间 ${pos.toFixed(0)}%`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenChart();
                }}>
                  区间位置 {pos.toFixed(0)}%
                </button>
                );
              })()}
            </div>
            <div className="sj-path-block">
              <small>日线{dualSpark.points ? ` · vs ${benchSymbol}` : ''}</small>
              {historyNote(history, '日线')}
              {historyNote(benchHistory, benchSymbol + ' 日线')}
              {dualSpark.primary ? (
                <button type="button" className="sj-spark-hit" title={SOFT_CHART_SPARK_TITLE} onClick={async (e) => { if (e.shiftKey) { try { await navigator.clipboard.writeText(`${ticker} 迷你走势`); } catch { /* ignore */ } return; } onOpenChart(); }}>
                  <svg className={'sj-spark sj-spark-dual ' + pathTone} viewBox="0 0 160 40" width="160" height="40" role="img" aria-label={`近段相对${benchSymbol}归一化走势`}>
                    {dualSpark.primaryArea && <path className="sj-spark-area" d={dualSpark.primaryArea} stroke="none" />}
                    <path className="sj-spark-bench" d={dualSpark.secondary} fill="none" strokeWidth="1.5" />
                    <path d={dualSpark.primary} fill="none" strokeWidth="2" />
                  </svg>
                </button>
              ) : spark ? (
                <button type="button" className="sj-spark-hit" title={SOFT_CHART_SPARK_TITLE} onClick={async (e) => { if (e.shiftKey) { try { await navigator.clipboard.writeText(`${ticker} 迷你走势`); } catch { /* ignore */ } return; } onOpenChart(); }}>
                  <svg className={'sj-spark ' + pathTone} viewBox="0 0 160 40" width="160" height="40" role="img" aria-label="近40日收盘走势">
                    {dayArea && <path className="sj-spark-area" d={dayArea} stroke="none" />}
                    <path d={spark} fill="none" strokeWidth="2" />
                  </svg>
                </button>
              ) : (
                <p className="source-note">{history.error ? `日线失败：${history.error}` : history.data ? '日线样本不足' : '日线加载中…'}{' '}<button type="button" className="sj-linkish" title={SOFT_CHART_FULL_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)()}}>打开K线</button></p>
              )}
              {!!dualSpark.points && (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_TREND_STAT_COPY_MID + '双线说明'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} 双线：灰=${benchSymbol} 色=${ticker}（同起点涨跌%）`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends?.();
                }}>
                  灰线 {benchSymbol} · 色线 {ticker}（同起点涨跌%）
                </button>
              )}
              {!dualSpark.points && ticker === benchSymbol && (
                <button
                  type="button"
                  className="sj-rel-hit sj-rel-label"
                  aria-keyshortcuts="b Shift+b"
                  title={"切换日线对照" + SOFT_SHIFT_COPY_BENCH_NOTE_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(`${ticker} 当前即基准 ${benchSymbol} · Shift切换对照`); } catch { /* ignore */ }
                      return;
                    }
                    setBenchSymbol((prev) => (prev === 'SPY' ? 'QQQ' : prev === 'QQQ' ? 'DIA' : prev === 'DIA' ? 'IWM' : 'SPY'));
                  }}
                >
                  当前即基准 · 点此切换对照
                </button>
              )}
              {!dualSpark.points && ticker !== benchSymbol && history.data && !history.error && !benchHistory.error && history.data.status !== 'stale' && benchHistory.data?.status !== 'stale' && (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_TREND_STAT_COPY_MID + '日线等待说明'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} 等待日线双线对照 vs ${benchSymbol}`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends?.();
                }}>
                  等待日线对照 · 开趋势
                </button>
              )}
              <dl className="sj-path-stats">
                <div>
                  <dt>近1日</dt>
                  <dd>
                    <button type="button" className={'sj-stat-hit ' + (tone(path?.ret_1d) || '')} title={SOFT_CHART_STAT_COPY_MID + '近1日'} onClick={async (e) => {
                      if (e.shiftKey) {
                        try { await navigator.clipboard.writeText(`${ticker} 近1日 ${path?.ret_1d != null ? pct(path.ret_1d) : '—'}`); } catch { /* ignore */ }
                        return;
                      }
                      onOpenChart();
                    }}>
                      {path?.ret_1d != null ? pct(path.ret_1d) : '—'}
                    </button>
                  </dd>
                </div>
                <div>
                  <dt>近5日</dt>
                  <dd>
                    <button type="button" className={'sj-stat-hit ' + (tone(path?.ret_5d) || '')} title={SOFT_CHART_STAT_COPY_MID + '近5日'} onClick={async (e) => {
                      if (e.shiftKey) {
                        try { await navigator.clipboard.writeText(`${ticker} 近5日 ${path?.ret_5d != null ? pct(path.ret_5d) : '—'}`); } catch { /* ignore */ }
                        return;
                      }
                      onOpenChart();
                    }}>
                      {path?.ret_5d != null ? pct(path.ret_5d) : '—'}
                    </button>
                  </dd>
                </div>
                <div>
                  <dt>近20日</dt>
                  <dd>
                    <button type="button" className={'sj-stat-hit ' + (tone(path?.ret_20d) || '')} title={SOFT_CHART_STAT_COPY_MID + '近20日'} onClick={async (e) => {
                      if (e.shiftKey) {
                        try { await navigator.clipboard.writeText(`${ticker} 近20日 ${path?.ret_20d != null ? pct(path.ret_20d) : '—'}`); } catch { /* ignore */ }
                        return;
                      }
                      onOpenChart();
                    }}>
                      {path?.ret_20d != null ? pct(path.ret_20d) : '—'}
                    </button>
                  </dd>
                </div>
                {ticker !== benchSymbol && (
                  <div>
                    <dt>相对{benchSymbol}·5日</dt>
                    <dd>
                      <button type="button" className={'sj-stat-hit ' + (tone(relative.alpha_5d) || '')} title={(relative.note || '打开趋势') + SOFT_SHIFT_COPY_5D_ALPHA_TAIL} onClick={async (e) => {
                        if (e.shiftKey) {
                          try { await navigator.clipboard.writeText(`${ticker} 5日α ${relative.alpha_5d != null ? pct(relative.alpha_5d) : '—'} vs ${benchSymbol}`); } catch { /* ignore */ }
                          return;
                        }
                        onOpenTrends?.();
                      }}>
                        {relative.alpha_5d != null ? pct(relative.alpha_5d) : '—'}
                      </button>
                    </dd>
                  </div>
                )}
                {ticker !== benchSymbol && (
                  <div>
                    <dt>相对{benchSymbol}·1日</dt>
                    <dd>
                      <button type="button" className={'sj-stat-hit ' + (tone(relative.alpha_1d) || '')} title={SOFT_TREND_STAT_COPY_MID + '1日α'} onClick={async (e) => {
                        if (e.shiftKey) {
                          try { await navigator.clipboard.writeText(`${ticker} 1日α ${relative.alpha_1d != null ? pct(relative.alpha_1d) : '—'} vs ${benchSymbol}`); } catch { /* ignore */ }
                          return;
                        }
                        onOpenTrends?.();
                      }}>
                        {relative.alpha_1d != null ? pct(relative.alpha_1d) : '—'}
                      </button>
                    </dd>
                  </div>
                )}
                <div>
                  <dt>量/均量</dt>
                  <dd>
                    <button type="button" className="sj-stat-hit" title={SOFT_CHART_STAT_COPY_MID + '路径量能'} onClick={async (e) => {
                      if (e.shiftKey) {
                        const vr = path?.volume_ratio;
                        const tag = vr == null ? '量能' : vr >= 1.5 ? '放量' : vr <= 0.6 ? '缩量' : '量能';
                        const line = `${ticker} 路径${tag} ${vr != null ? vr.toFixed(2) + 'x' : '—'}`;
                        try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                        return;
                      }
                      onOpenChart();
                    }}>
                      {path?.volume_ratio != null ? `${path.volume_ratio.toFixed(2)}x` : '—'}
                      {path?.volume_ratio != null && path.volume_ratio >= 1.5 ? ' · 放量' : ''}
                      {path?.volume_ratio != null && path.volume_ratio <= 0.6 ? ' · 缩量' : ''}
                    </button>
                  </dd>
                </div>
              </dl>
              {ticker !== benchSymbol && relative.label && (
                <button type="button" className="sj-rel-hit sj-rel-label" title={SOFT_TREND_STAT_COPY_MID + '相对强弱'} onClick={async (e) => {
                  if (e.shiftKey) {
                    try { await navigator.clipboard.writeText(`${ticker} ${relative.label} vs ${benchSymbol}`); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends?.();
                }}>
                  {relative.label}
                </button>
              )}
              {ma.label && (
                <button
                  type="button"
                  className={'sj-rel-hit sj-rel-label ' + tone(ma.distance_pct)}
                  title={SOFT_CHART_STAT_COPY_MID + '均线位置'}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      const line = `${ticker} ${ma.label}${ma.distance_pct != null ? ` · ${pct(ma.distance_pct)}` : ''}`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}
                >
                  {ma.label}{ma.distance_pct != null ? ` · ${pct(ma.distance_pct)}` : ''}
                </button>
              )}
              {path?.range_pos != null && path.range_bars >= 60 && (() => {
                const pos = path.range_pos as number;
                const bars = path.range_bars;
                const label = path.range_label || '样本高低';
                return (
                <button
                  type="button"
                  className="sj-rel-hit sj-rel-label"
                  title={`高 ${path.range_high} / 低 ${path.range_low}` + SOFT_SHIFT_COPY_RANGE_HL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      const line = `${ticker} ${label} · ${pos.toFixed(0)}%（${bars}日）`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onOpenChart();
                  }}
                >
                  {label} · {pos.toFixed(0)}%（{bars}日）
                </button>
                );
              })()}
            </div>
            <button type="button" title={'打开行情图（热键 c · Shift+c 强制价量）· ' + SOFT_SCROLL_HIGHLIGHT} onClick={()=>(onOpenPrice||onOpenChart)()}>{SOFT_CHART_FULL_LABEL}</button>
            <small className="sj-spark-hint">也可点击上方迷你走势图</small>
          </div>
          <div className="sj-actions">
            {pulse?.vix?.value != null && (
              <button
                type="button"
                className={'sj-vix-chip ' + tone(pulse.vix.change_pct)}
                title={(pulse.note || 'VIX 观察') + (pulse.vix.retrieved_at && ageLabel(pulse.vix.retrieved_at) ? ` · 取得 ${ageLabel(pulse.vix.retrieved_at)}` : '') + SOFT_TREND_CLICK_OPEN_TAIL}
                onClick={async (e) => {
                  if (e.shiftKey) {
                    const vix = pulse?.vix;
                    if (vix?.value == null) return;
                    const line = `VIX ${vix.value.toFixed(1)}${vix.change_pct != null ? ` ${pct(vix.change_pct)}` : ''}${vix.status === 'stale' ? ' · 陈（保留原时间）' : ''}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends();
                }}
              >
                VIX {pulse.vix.value.toFixed(1)}
                {pulse.vix.change_pct != null ? ` ${pct(pulse.vix.change_pct)}` : ''}
                {pulse.vix.status === 'stale' && pulse.vix.retrieved_at && ageLabel(pulse.vix.retrieved_at) ? (
                  <small className="sj-vix-stale" title="陈=缓存回退，保留原取得时间"> 陈{ageLabel(pulse.vix.retrieved_at)}</small>
                ) : null}
              </button>
            )}
            {market.regime && market.regime !== 'unknown' && (
              <button
                type="button"
                className="sj-macro-chip"
                title={((market.regime_reasons || []).join('；') || SOFT_MACRO_REGIME_FALLBACK) + SOFT_MARKET_EXPAND_TAIL}
                onClick={() => setMarketMoreOpen(true)}
              >
                宏观 {market.regime_label}
              </button>
            )}
            {market.breadth_ratio != null && (
              <button
                type="button"
                className="sj-macro-chip"
                title={(market.breadth_scope || SOFT_BREADTH_SCOPE_FALLBACK) + SOFT_MARKET_EXPAND_TAIL}
                onClick={() => setMarketMoreOpen(true)}
              >
                宽度 {market.breadth_tone_label}
                {` · ${(market.breadth_ratio * 100).toFixed(0)}%`}
              </button>
            )}
            {sentiment?.score != null && (
              <button
                type="button"
                className={'sj-sent-chip ' + tone(sentiment.score)}
                title={'当日标题情绪（示意≠涨跌） · ' + (sentiment.note || '标题情绪') + (sentiment.trend_delta_label ? ` · ${sentiment.trend_delta_label}` : '') + (sentiment.observed_at && ageLabel(sentiment.observed_at) ? ` · 取得 ${ageLabel(sentiment.observed_at)}` : '') + '；点击跳到大事区情绪条 · Shift+点击看舆情'}
                onClick={(e) => {
                  if (e.shiftKey) { onOpenNews?.(); return; }
                  document.getElementById('sj-events-panel')?.scrollIntoView({behavior: 'smooth', block: 'start'});
                }}
              >
                情绪 {sentiment.chip_label || sentiment.label}
                {` ${sentiment.score >= 0 ? '+' : ''}${sentiment.score.toFixed(2)}`}
                {sentiment.trend_delta_label ? ` · ${sentiment.trend_delta_label.replace('近段标题情绪', '')}` : ''}
                {sentiment.observed_at && ageLabel(sentiment.observed_at) ? (
                  <small className="sj-sent-age" title="情绪样本取得年龄"> ·{ageLabel(sentiment.observed_at)}</small>
                ) : null}
              </button>
            )}
            {upcoming.items[0] && (
              <button
                type="button"
                className="sj-event-chip"
                title={`${upcoming.note || ''} ${upcoming.items[0].scheduled_at || ''}`.trim() + SOFT_SHIFT_COPY_CAL_CLICK_TAIL}
                onClick={async(e)=>{if(e.shiftKey){const it=upcoming.items[0];const line=`${it.title}${it.eta?` · ${it.eta}`:''}${it.importance_label?` · ${it.importance_label}`:''}`;try{await navigator.clipboard.writeText(line)}catch{};return}onOpenCalendar?.()}}
              >
                临近 {upcoming.items[0].title.length > 18 ? upcoming.items[0].title.slice(0, 18) + '…' : upcoming.items[0].title}
                {upcoming.items[0].importance_label ? ` · ${upcoming.items[0].importance_label}` : ''}
                {upcoming.items[0].eta ? ` · ${upcoming.items[0].eta}` : ''}
              </button>
            )}
            {!!eventsToday.length && (
              <button
                type="button"
                className="sj-macro-chip"
                title={"近18小时≈当日盯盘窗已匹配事件数，非完整舆情；点击跳到大事区" + SOFT_SHIFT_COPY_NEWS_ALT_TAIL}
                onClick={async(e)=>{if(e.altKey){e.preventDefault();onOpenNews?.();return}if(e.shiftKey){const head=eventsToday[0]?.title?` · ${eventsToday[0].title}`:'';try{await navigator.clipboard.writeText(`当日窗事件 ${eventsToday.length}${head}`)}catch{};return}document.getElementById('sj-events-panel')?.scrollIntoView({behavior:'smooth',block:'start'})}}
              >
                今天事件 {eventsToday.length}
                {eventsToday[0]?.title ? ` · ${(eventsToday[0].title.length > 14 ? eventsToday[0].title.slice(0, 14) + '…' : eventsToday[0].title)}` : ''}
              </button>
            )}
            {modelRef.available && (
              <button
                type="button"
                className={'sj-model-chip' + (modelRef.stale_days != null && modelRef.stale_days >= 7 ? ' sj-model-stale' : '')}
                title={(modelRef.note || SOFT_MODEL_READONLY_NOTE) + SOFT_MODEL_LOCATE_COPY_TAIL}
                onClick={async (e) => {
                  if (e.shiftKey) {
                    const line = `模型 ${modelRef.direction || '已有解析'}${modelRef.age ? ` · ${modelRef.age}` : ''}${modelRef.stale_days != null && modelRef.stale_days >= 7 ? ' · 偏旧' : ''}（只读）`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  const panel = document.getElementById('sj-model-panel');
                  const details = panel?.querySelector('details');
                  if (details) details.open = true;
                  panel?.scrollIntoView({behavior: 'smooth', block: 'start'});
                }}
              >
                模型 {modelRef.direction || '已有解析'}
                {modelRef.age ? ` · ${modelRef.age}` : ''}
                {modelRef.stale_days != null && modelRef.stale_days >= 7 ? ' · 偏旧' : ''}
              </button>
            )}
            <button type="button" title={SJ_DESK_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>大事日历</button>
            <button type="button" title={SJ_DESK_TRENDS_SHORT_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_TRENDS_LABEL)}catch{};return}onOpenTrends}}>市场趋势</button>
            <details className="sj-keys"><summary>快捷键</summary><small className="sj-hotkeys"><button type="button" className="sj-hotkey-alpha" title={'开图跟上次页签（热键 c）· Shift+c / Shift+点击强制价量 · ' + SOFT_SCROLL_HIGHLIGHT} aria-keyshortcuts="c Shift+c" onClick={(e)=>{if(e.shiftKey&&onOpenPrice)onOpenPrice();else onOpenChart()}}>c 行情</button> · <button type="button" className="sj-hotkey-alpha" title={SJ_DESK_TRENDS_TITLE} aria-keyshortcuts="m" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_TRENDS_LABEL)}catch{};return}onOpenTrends?.()}}>m 趋势</button> · <button type="button" className="sj-hotkey-alpha" title={SOFT_NEWS_BTN_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>n 舆情</button> · <button type="button" className="sj-hotkey-alpha" title={SJ_DESK_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>e 日历</button> · <button type="button" className="sj-hotkey-alpha" title={"打开价格提醒（热键 p）" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="p" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('开提醒')}catch{};return}try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'alerts'}))}catch{}}}>提醒</button> · <button type="button" className="sj-hotkey-alpha" title={`循环自选排序（热键 a）· 当前${watchSort==='move'?'涨跌序':watchSort==='alpha'?'α序':'自选序'}` + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="a" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(watchSort==='move'?'涨跌序':watchSort==='alpha'?'α序':'自选序')}catch{};return}setWatchSort((prev)=>{if(prev==='list')return 'move';if(prev==='move')return benchChange!=null?'alpha':'list';return 'list'})}}>a 排序{watchSort==='move'?'·涨跌':watchSort==='alpha'?'·α':''}</button> · <button type="button" className="sj-hotkey-alpha" title={`切换相对基准（热键 b/Shift+b）· 当前 ${benchSymbol} · Alt+点击复制`} aria-keyshortcuts="b Shift+b" onClick={async(e)=>{if(e.altKey){e.preventDefault();try{await navigator.clipboard.writeText(benchSymbol)}catch{};return}const order=['SPY','QQQ','DIA','IWM'] as const;setBenchSymbol((v)=>{const i=order.indexOf(v as any);const next=e.shiftKey?order[(i-1+order.length)%order.length]:order[(i+1)%order.length];try{localStorage.setItem('mp.judgment.bench',next);window.dispatchEvent(new Event('mp.judgment.prefs'))}catch{}return next})}}>b 基准({benchSymbol})</button> · <button type="button" className="sj-hotkey-alpha" title={"仅异动筛选（热键 f）" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="f" aria-pressed={moversOnly} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(moversOnly?'仅异动·开':'仅异动·关')}catch{};return}setMoversOnly(v=>!v)}}>f 仅异动{moversOnly ? '·开' : ''}</button> · <button type="button" className="sj-hotkey-alpha" title={"循环最近浏览（热键 r）；无最近时去搜索" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="r" onClick={async(e)=>{if(e.shiftKey){const pool=recent.filter((s)=>s&&s!==ticker);try{await navigator.clipboard.writeText(pool.length?`最近 · ${pool.slice(0,5).join(' · ')}`:'最近 · 空')}catch{};return}const pool=recent.filter((s)=>s&&s!==ticker);if(pool[0])onSelect(pool[0]);else document.querySelector<HTMLInputElement>('#main-field-1')?.focus()}}>r 最近</button> · <button type="button" className="sj-hotkey-alpha" title="复制今日摘要（热键 y）" aria-keyshortcuts="y" onClick={async()=>{const btn=document.querySelector('.sj-copy-brief') as HTMLButtonElement|null;if(btn){btn.click();return}try{await navigator.clipboard.writeText(`${ticker} · 摘要暂无`)}catch{}}}>y 复制摘要</button> · <button type="button" className="sj-hotkey-alpha" title={"复制路径标题（热键 u）" + SOFT_SHIFT_COPY_COPYTEXT_TAIL} aria-keyshortcuts="u" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('复制标题')}catch{};return}try{await navigator.clipboard.writeText(document.title.replace(/ · MarketPilot$/,''))}catch{}}}>u 标题</button> · <button type="button" className="sj-hotkey-alpha" title={"打开使用指引（热键 ?）" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="?" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText('? 指引')}catch{};return}try{window.dispatchEvent(new Event('mp.help.open'))}catch{}}}>? 指引</button> · <button type="button" className="sj-hotkey-alpha" title={"展开/收起市场对照（热键 s）" + SOFT_SHIFT_COPY_TAIL} aria-keyshortcuts="s" aria-pressed={marketMoreOpen} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(marketMoreOpen?'市场对照·开':'市场对照·关')}catch{};return}setMarketMoreOpen((o)=>!o)}}>s 市场对照{marketMoreOpen?'·开':''}</button> · j/k 切票{alphaMovers.items.length ? <> · <button type="button" className="sj-hotkey-alpha" title={"循环α异动票（热键 x）" + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => { if (e.shiftKey) { const line = alphaMovers.items.map((m) => `${m.symbol} α${m.alpha >= 0 ? '+' : ''}${m.alpha.toFixed(1)}`).join(' · '); try { await navigator.clipboard.writeText(`${line} · vs ${benchSymbol}`); } catch { /* ignore */ } return; } const pool = alphaMovers.items.map((m) => m.symbol); const idx = pool.indexOf(ticker); onSelect(pool[(idx + 1) % pool.length]); }}>α异动{alphaMovers.items.length}</button></> : null}{gapMovers.items.length ? <> · <button type="button" className="sj-hotkey-alpha" title={"循环跳空票（热键 g）" + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => { if (e.shiftKey) { const line = gapMovers.items.map((m) => `${m.symbol} 跳${m.gap_pct >= 0 ? '+' : ''}${m.gap_pct.toFixed(1)}%`).join(' · '); try { await navigator.clipboard.writeText(line); } catch { /* ignore */ } return; } const pool = gapMovers.items.map((m) => m.symbol); const idx = pool.indexOf(ticker); onSelect(pool[(idx + 1) % pool.length]); }}>跳空{gapMovers.items.length}</button></> : null}</small></details>
          </div>
          <details
            className="sj-market-more"
            open={marketMoreOpen}
            onToggle={(e) => setMarketMoreOpen((e.target as HTMLDetailsElement).open)}
          >
            <summary title="展开或收起市场对照">
              市场对照
              {market.regime && market.regime !== 'unknown' ? ` · ${market.regime_label}` : ''}
              {market.breadth_ratio != null ? ` · 宽度 ${(market.breadth_ratio * 100).toFixed(0)}%` : ''}
              {benchChange != null ? ` · ${benchSymbol} ${pct(benchChange)}` : ''}
            </summary>
            <div className="sj-market-more-body">
              <button
                type="button"
                className="sj-pulse-copy sj-market-copy"
                title="复制市场对照一行"
                onClick={async () => {
                  const parts = [
                    market.regime && market.regime !== 'unknown' ? `宏观${market.regime_label}` : '',
                    market.breadth_ratio != null ? `宽度${(market.breadth_ratio * 100).toFixed(0)}%` : '',
                    benchChange != null ? `${benchSymbol} ${benchChange >= 0 ? '+' : ''}${benchChange.toFixed(2)}%` : '',
                    pulse?.vix?.value != null ? `VIX ${pulse.vix.value.toFixed(1)}` : '',
                  ].filter(Boolean);
                  try { await navigator.clipboard.writeText(parts.join(' · ')); } catch { /* ignore */ }
                }}
              >
                复制对照
              </button>
              {pulse?.term?.value != null && (
                <button
                  type="button"
                  className="sj-macro-chip"
                  title={(pulse.term.label || '期限结构') + '；>1 近月偏贵，研究观察非交易信号' + SOFT_TREND_OPEN_SEMI_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      const term = pulse?.term;
                      if (term?.value == null) return;
                      try { await navigator.clipboard.writeText(`期限 ${term.value.toFixed(2)}`); } catch { /* ignore */ }
                      return;
                    }
                    onOpenTrends?.();
                  }}
                >
                  期限 {pulse.term.value.toFixed(2)}
                </button>
              )}
              {pulse?.credit?.value != null && (
                <button
                  type="button"
                  className={'sj-macro-chip ' + (tone(pulse.credit.change_pct) || '')}
                  title={(pulse.credit.label || '信用观察') + '；债市风险偏好参考，非个股信号' + SOFT_TREND_OPEN_SEMI_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      const credit = pulse?.credit;
                      if (credit?.value == null) return;
                      const line = `信用 ${credit.value.toFixed(1)}${credit.change_pct != null ? ` ${pct(credit.change_pct)}` : ''}`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onOpenTrends?.();
                  }}
                >
                  信用 {pulse.credit.value.toFixed(1)}
                  {pulse.credit.change_pct != null ? ` ${pct(pulse.credit.change_pct)}` : ''}
                </button>
              )}
              {market.regime && market.regime !== 'unknown' && (
                <button
                  type="button"
                  className="sj-macro-chip"
                  title={((market.regime_reasons || []).join('；') || SOFT_MACRO_REGIME_FALLBACK) + SOFT_TREND_OPEN_COPY_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      const line = `宏观 ${market.regime_label}${market.regime_confidence != null ? ` · ${(market.regime_confidence * 100).toFixed(0)}%` : ''}`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onOpenTrends?.();
                  }}
                >
                  宏观 {market.regime_label}
                  {market.regime_confidence != null ? ` · ${(market.regime_confidence * 100).toFixed(0)}%` : ''}
                </button>
              )}
              {market.breadth_ratio != null && (
                <button
                  type="button"
                  className="sj-macro-chip"
                  title={(market.breadth_scope || SOFT_BREADTH_SCOPE_FALLBACK) + SOFT_TREND_OPEN_COPY_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      const br = market.breadth_ratio;
                      if (br == null) return;
                      const line = `宽度 ${market.breadth_tone_label} · ${(br * 100).toFixed(0)}%`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    onOpenTrends?.();
                  }}
                >
                  宽度 {market.breadth_tone_label}
                  {` · ${(market.breadth_ratio * 100).toFixed(0)}%`}
                </button>
              )}
              {!!indexPulse.items.length && (
                <div className="sj-index-pulse" aria-label="指数脉搏">
                  {indexPulse.items.map((item) => (
                    <button
                      key={item.ticker}
                      type="button"
                      className={(tone(item.change_pct) || '') + (item.ticker === benchSymbol ? ' sj-bench-pulse' : '')}
                      title={(item.ticker === benchSymbol ? `当前 α 基准 · ${item.name || item.ticker}` : `${item.name || item.ticker} · 点击设为 α 基准并进入`) + SOFT_SHIFT_COPY_TAIL}
                      onClick={async (e) => {
                        if (e.shiftKey) {
                          const line = `${item.ticker} ${pct(item.change_pct)}${item.ticker === benchSymbol ? ' · 基' : ''}`;
                          try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                          return;
                        }
                        if (item.ticker === 'SPY' || item.ticker === 'QQQ' || item.ticker === 'DIA' || item.ticker === 'IWM') {
                          setBenchSymbol(item.ticker);
                        }
                        onSelect(item.ticker);
                      }}
                    >
                      <b>{item.ticker}{item.ticker === benchSymbol ? '·基' : ''}</b>
                      <span>{pct(item.change_pct)}</span>
                    </button>
                  ))}
                  <small>{indexPulse.note}</small>
                  <button
                    type="button"
                    className="sj-pulse-copy"
                    title="复制指数脉搏一行"
                    onClick={async () => {
                      const line = indexPulse.items.map((item: { ticker: string; change_pct?: number | null }) =>
                        `${item.ticker}${item.change_pct != null ? ` ${item.change_pct >= 0 ? '+' : ''}${item.change_pct.toFixed(2)}%` : ''}${item.ticker === benchSymbol ? '·基' : ''}`
                      ).join(' · ');
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    }}
                  >
                    复制脉搏
                  </button>
                </div>
              )}
              {!indexPulse.items.length && (
                <p className="source-note" role="status">
                  暂无指数脉搏（不编造）。{' '}<PathCtas extras={['trends']} />
                </p>
              )}
              {!!sectors.items.length && (
                <div className="sj-sector-pulse" aria-label="板块强弱">
                  {sectors.items.map((item) => (
                    <button
                      key={item.name}
                      type="button"
                      className={tone(item.change_pct) || undefined}
                      title={(item.count != null ? `${item.count} 只样本 · 打开市场趋势` : '打开市场趋势') + SOFT_SHIFT_COPY_TAIL}
                      onClick={async (e) => {
                        if (e.shiftKey) {
                          const line = `${item.name}${item.change_pct != null ? ` ${item.change_pct >= 0 ? '+' : ''}${item.change_pct.toFixed(1)}%` : ''}`;
                          try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                          return;
                        }
                        onOpenTrends?.();
                      }}
                    >
                      <b>{item.name}</b>
                      <span>{pct(item.change_pct)}</span>
                    </button>
                  ))}
                  <small>{sectors.note}</small>
                  <button
                    type="button"
                    className="sj-pulse-copy sj-sector-copy"
                    title="复制板块强弱一行"
                    onClick={async () => {
                      const line = sectors.items.slice(0, 6).map((item: { name: string; change_pct?: number | null }) =>
                        `${item.name}${item.change_pct != null ? ` ${item.change_pct >= 0 ? '+' : ''}${item.change_pct.toFixed(1)}%` : ''}`
                      ).join(' · ');
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    }}
                  >
                    复制板块
                  </button>
                </div>
              )}
              {!sectors.items.length && (
                <p className="source-note" role="status">
                 {' '}<button type="button" className="sj-linkish" title={SOFT_NEWS_BTN_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>看舆情</button> 暂无板块强弱样本（不编造）。 <PathCtas extras={['trends']} afterJudgment={<>{' '}<button type="button" className="sj-linkish" title={SOFT_DESK_HEATMAP_TITLE} aria-label={softDeskAriaLabel(SOFT_DESK_HEATMAP_LABEL)} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_HEATMAP_LABEL)}catch{};return}try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'heatmap'}))}catch{/* ignore */}}}>{SOFT_DESK_HEATMAP_LABEL}</button></>} />
                </p>
              )}
            </div>
          </details>
        </header>

        <details className="panel sj-verdict" key={'rules-' + ticker}>
          <summary>本地规则依据</summary>
          <div className="panel-title">
            <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('走势参考')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('走势参考')}catch{}}}}>走势参考</span></h2>
            <button
              type="button"
              className={'sj-tone sj-tone-' + toneLabel + ' sj-tone-copy'}
              title={[
                quotePending ? '报价同步中 · 点击仍可复制当前摘要' : '点击复制今日摘要',
                quote.session_label || '',
                quote.change_pct != null ? `涨跌${quote.change_pct >= 0 ? '+' : ''}${quote.change_pct.toFixed(1)}%` : '',
                quote.gap_pct != null && Math.abs(quote.gap_pct) >= 0.3 ? `跳${quote.gap_pct >= 0 ? '+' : ''}${quote.gap_pct.toFixed(1)}%` : '',
                (String(ticker).toUpperCase() !== benchSymbol && benchChange != null && quote.change_pct != null)
                  ? `α${(quote.change_pct - benchChange) >= 0 ? '+' : ''}${(quote.change_pct - benchChange).toFixed(1)}` : '',
              ].filter(Boolean).join(' · ')}
              onClick={() => (document.querySelector('.sj-copy-brief') as HTMLButtonElement | null)?.click()}
            >
              {toneLabel}
            </button>
            {quotePending ? (
              <button type="button" className="sj-linkish" title={SOFT_CHART_PENDING_ALT_TITLE} aria-keyshortcuts="Alt+2" onClick={async(e)=>{if(e.altKey){e.preventDefault();try{window.dispatchEvent(new CustomEvent(e.shiftKey?'mp.desk.openPrice':'mp.desk.openChart'))}catch{};return}if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)?.()}}>开K线</button>
            ) : null}
            <button
              type="button"
              className="sj-copy-brief"
              title="复制今日摘要与主要依据（不写笔记）"
              onClick={async () => {
                const ch = quoteChangePct(quotes[ticker]);
                const alpha = String(ticker).toUpperCase() === benchSymbol ? null : alphaVsBench(ch, benchChange);
                const sess = quote.session_label || sessionLabel(quote.session);
                const gap = quote.gap_pct != null && Math.abs(quote.gap_pct) >= 0.3 ? quote.gap_pct : null;
                const fromOpen = quote.from_open_pct != null && Math.abs(quote.from_open_pct) >= 1 ? quote.from_open_pct : null;
                const sent = sentiment?.score != null ? sentiment.score : null;
                const sessAlpha = sessionAlpha;
                const a5 = relative?.alpha_5d;
                const br = market?.breadth_ratio;
                const regime = market?.regime_label;
                const vol = path?.volume_ratio;
                const extLbl = quote.extended_session_label;
                const extPct = quote.extended_change_pct;
                const lines = [
                  `${ticker} · ${toneLabel}${sess ? ` · ${sess}` : ''}${ch != null ? ` · ${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%` : ''}${fromOpen != null ? ` · 自开${fromOpen >= 0 ? '+' : ''}${fromOpen.toFixed(1)}%` : ''}${gap != null ? ` · 跳${gap >= 0 ? '+' : ''}${gap.toFixed(1)}%` : ''}${alpha != null ? ` · α${alpha >= 0 ? '+' : ''}${alpha.toFixed(1)} vs ${benchSymbol}` : ''}${sent != null ? ` · 情绪${sent >= 0 ? '+' : ''}${sent.toFixed(2)}` : ''}${sessAlpha != null ? ` · 分时α${sessAlpha >= 0 ? '+' : ''}${sessAlpha.toFixed(1)}` : ''}${a5 != null ? ` · 5日α${a5 >= 0 ? '+' : ''}${a5.toFixed(1)}` : ''}${regime && regime !== 'unknown' ? ` · 宏观${regime}` : ''}${br != null ? ` · 宽度${(br * 100).toFixed(0)}%` : ''}${vol != null ? ` · 量${vol.toFixed(2)}x` : ''}${extLbl && extPct != null ? ` · ${extLbl}${extPct >= 0 ? '+' : ''}${extPct.toFixed(1)}%` : ''}`,
                  judgment.headline || '',
                  ...judgment.bullets.slice(0, 4),
                  ...(judgment.caution.slice(0, 1)),
                  ...(eventsToday[0] ? [`大事 ${eventsToday[0].title}${eventsToday[0].age ? ` · ${eventsToday[0].age}` : ''}`] : []),
                  ...(upcoming.items[0] ? [`临近 ${upcoming.items[0].title}${upcoming.items[0].eta ? ` · ${upcoming.items[0].eta}` : ''}`] : []),
                  ...(sectors.items.length ? [`板块 ${sectors.items.slice(0, 3).map((i: any) => `${i.name}${i.change_pct != null ? ` ${i.change_pct >= 0 ? '+' : ''}${i.change_pct.toFixed(1)}%` : ''}`).join(' · ')}`] : []),
                  ...(identity.available && identity.underlying ? [`标的类型 ${identity.asset_type === 'etf' ? 'ETF' : (identity.asset_type || '标的')} · 底层 ${identity.underlying}`] : []),
                  ...(freshness.line ? [freshness.line] : []),
                  ...(path?.status === 'stale' ? ['日线为过期缓存 · 仅供回看'] : []),
                  ...(ma.label ? [`均线 ${ma.label}${ma.distance_pct != null ? ` · ${ma.distance_pct >= 0 ? '+' : ''}${ma.distance_pct.toFixed(1)}%` : ''}`] : []),
                  ...(path?.range_pos != null && path.range_bars >= 60 ? [`${path.range_label || '样本高低'} ${path.range_pos.toFixed(0)}%（${path.range_bars}日）`] : []),
                  ...(ticker !== benchSymbol && relative.label ? [relative.label] : []),
                  ...(modelRef.available ? [`模型参考 ${modelRef.direction || '已有解析'}${modelRef.age ? ` · ${modelRef.age}` : ''}${modelRef.stale_days != null && modelRef.stale_days >= 7 ? ' · 偏旧' : ''}（只读）`] : []),
                  ...(session?.status === 'stale' ? ['分时为过期缓存 · 仅供回看'] : []),
                  ...((session?.session_high != null || session?.session_low != null) ? [`分时 高${session?.session_high != null ? session.session_high.toFixed(2) : '—'} · 低${session?.session_low != null ? session.session_low.toFixed(2) : '—'}`] : []),
                  ...(pulse?.vix?.value != null ? [`VIX ${pulse.vix.value.toFixed(1)}${pulse.vix.change_pct != null ? ` ${pulse.vix.change_pct >= 0 ? '+' : ''}${pulse.vix.change_pct.toFixed(2)}%` : ''}`] : []),
                  ...(alphaMovers.items.length ? [`α异动 ${alphaMovers.items.map((m) => `${m.symbol} α${m.alpha >= 0 ? '+' : ''}${m.alpha.toFixed(1)}`).join(' · ')} vs ${benchSymbol}`] : []),
                  ...(gapMovers.items.length ? [`跳空 ${gapMovers.items.map((m) => `${m.symbol} 跳${m.gap_pct >= 0 ? '+' : ''}${m.gap_pct.toFixed(1)}%`).join(' · ')}`] : []),
                  '（研究参考，不构成投资建议）',
                ].filter(Boolean);
                try {
                  await navigator.clipboard.writeText(lines.join('\n'));
                  setCopiedBrief(true);
                  window.setTimeout(() => setCopiedBrief(false), 1500);
                } catch { /* ignore */ }
              }}
            >
              {copiedBrief ? '已复制摘要' : '复制摘要'}
            </button>
          </div>
          {judgment.headline && (
            <button
              type="button"
              className="sj-headline sj-headline-hit"
              aria-label="今日摘要，点击复制整份摘要"
              title="点击复制今日摘要"
              onClick={() => (document.querySelector('.sj-copy-brief') as HTMLButtonElement | null)?.click()}
            >
              {judgment.headline}
            </button>
          )}
          <ul className="sj-bullets">
            {judgment.bullets.slice(0, 4).map((line, i) => (
              <li key={i}>
                <button type="button" className="sj-bullet-hit" title="点击复制这条依据 · Shift 亦可" onClick={async () => { try { await navigator.clipboard.writeText(line); } catch { /* ignore */ } }}>
                  {line}
                </button>
              </li>
            ))}
          </ul>
          {judgment.bullets.length > 4 && (
            <details className="sj-more">
              <summary title={"展开更多依据" + SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{if(!e.shiftKey)return;e.preventDefault();try{await navigator.clipboard.writeText(`更多依据（${judgment.bullets.length - 4}）`)}catch{}}}>更多依据（{judgment.bullets.length - 4}）</summary>
              <ul className="sj-bullets">
                {judgment.bullets.slice(4).map((line, i) => (
                  <li key={'m' + i}>
                    <button type="button" className="sj-bullet-hit" title="点击复制这条依据 · Shift 亦可" onClick={async () => { try { await navigator.clipboard.writeText(line); } catch { /* ignore */ } }}>
                      {line}
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <ul className="sj-caution">
            {judgment.caution.slice(0, 2).map((line, i) => (
              <li key={i}>
                <button
                  type="button"
                  className="sj-caution-hit"
                  title={"报价/同步类点开K线；其余跳到大事小事" + SOFT_SHIFT_COPY_TAIL}
                  onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                      return;
                    }
                    if (/报价|同步|陈|价格侧/.test(line)) {
                      onOpenChart?.();
                      return;
                    }
                    document.getElementById('sj-events-panel')?.scrollIntoView({behavior: 'smooth', block: 'start'});
                  }}
                >
                  {line}
                </button>
              </li>
            ))}
          </ul>
          {judgment.caution.length > 2 && (
            <details className="sj-more">
              <summary title={"展开更多注意" + SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{if(!e.shiftKey)return;e.preventDefault();try{await navigator.clipboard.writeText(`更多注意（${judgment.caution.length - 2}）`)}catch{}}}>更多注意（{judgment.caution.length - 2}）</summary>
              <ul className="sj-caution">
                {judgment.caution.slice(2).map((line, i) => (
                  <li key={'c' + i}>
                    <button
                      type="button"
                      className="sj-caution-hit"
                      title={"报价/同步类点开K线；其余跳到大事小事" + SOFT_SHIFT_COPY_TAIL}
                      onClick={async (e) => {
                        if (e.shiftKey) {
                          try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                          return;
                        }
                        if (/报价|同步|陈|价格侧/.test(line)) {
                          onOpenChart?.();
                          return;
                        }
                        document.getElementById('sj-events-panel')?.scrollIntoView({behavior: 'smooth', block: 'start'});
                      }}
                    >
                      {line}
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </details>

        <article className="panel sj-model" id="sj-model-panel" aria-label="模型参考（只读）">
          <details key={ticker}>
            <summary title="展开或收起模型涨跌参考" className="panel-title">
              <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('模型涨跌参考')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('模型涨跌参考')}catch{}}}}>历史解析</span></h2>
              <span>{modelRef.available ? [modelRef.direction || '已有解析', modelRef.age || '时间未核验'].join(' · ') : '暂无记录'}</span>
            </summary>
            <button
              type="button"
              className="source-note sj-readiness-hit"
              role="status"
              title="复制费用/就绪说明 · Shift 亦可"
              onClick={async (e) => {
                if (e.shiftKey) {
                  try { await navigator.clipboard.writeText(readiness.message || ''); } catch { /* ignore */ }
                  return;
                }
                try { await navigator.clipboard.writeText(readiness.message || ''); } catch { /* ignore */ }
              }}
            >
              {readiness.message}
            </button>
            {!readiness.allowed && readiness.reason !== 'loading' && onOpenNews ? (
              <button type="button" className="sj-linkish" title={'到舆情页设置本机日金额（不自动扣费；热键 n）· ' + SOFT_NEWS_TITLE_TAIL} onClick={() => onOpenNews()}>看舆情设日额</button>
            ) : null}
            <button
              type="button"
              className="source-note sj-model-note-hit"
              title="复制模型说明（只读）"
              onClick={async () => { try { await navigator.clipboard.writeText(modelRef.note || ''); } catch { /* ignore */ } }}
            >
              {modelRef.note}
            </button>
            {modelRef.available && (
              <>
                <button
                  type="button"
                  className="sj-model-meta sj-model-meta-hit"
                  title="复制模型元信息（只读）"
                  onClick={async () => {
                    const line = `${modelRef.model || '模型未标注'}${modelRef.finished_at ? ` · ${dateTime(modelRef.finished_at)}` : ''}${modelRef.age ? ` · ${modelRef.age}` : ''}${modelRef.direction ? ` · ${modelRef.direction}` : ''}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  }}
                >
                  {modelRef.model || '模型未标注'}
                  {modelRef.finished_at ? ` · ${dateTime(modelRef.finished_at)}` : ''}
                  {modelRef.age ? ` · ${modelRef.age}` : ''}
                  {modelRef.direction ? ` · ${modelRef.direction}` : ''}
                </button>
                {modelRef.stale_days != null && modelRef.stale_days >= 7 && (
                  <>
                  <button
                    type="button"
                    className="source-note sj-model-stale-hit"
                    role="status"
                    title="复制偏旧提醒"
                    onClick={async () => { try { await navigator.clipboard.writeText('解析偏旧，请到行情图手动核对或重新发起（不会自动扣费）。'); } catch { /* ignore */ } }}
                  >
                    解析偏旧，请到行情图手动核对或重新发起（不会自动扣费）。
                  </button>
                  {' '}
                  <button type="button" className="sj-linkish" title={SOFT_CHART_OPEN_ALT_TITLE} aria-keyshortcuts="Alt+2" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_CHART_LABEL)}catch{};return}(onOpenPrice||onOpenChart)()}}>开K线</button>
                  {onOpenNews ? <>{' '}<button type="button" className="sj-linkish" title={'看舆情原文与费用状态（热键 n）· ' + SOFT_NEWS_TITLE_TAIL} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews}}>看舆情</button></> : null}
                  </>
                )}
                {modelRef.summary && (
                <button
                  type="button"
                  className="sj-model-summary-hit"
                  title="复制模型摘要（只读历史）"
                  onClick={async () => { try { await navigator.clipboard.writeText(modelRef.summary || ''); } catch { /* ignore */ } }}
                >
                  {modelRef.summary}
                </button>
              )}
              </>
            )}
          </details>
          {onOpenNews && (
            <button type="button" title={'看舆情核对原文与模型费用状态（热键 n）· ' + SOFT_NEWS_TITLE_TAIL} className="sj-model-cta" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>
              {modelRef.available ? '看舆情核对原文' : '看舆情查看费用并手动发起（不会自动扣费）'}
            </button>
          )}
        </article>

        <div className="sj-grid">
          <article className="panel" id="sj-events-panel">
            <div className="panel-title">
              <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('大事小事')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('大事小事')}catch{}}}}>大事小事</span></h2>
              <span>
                {sentiment?.score != null
                  ? `${sentiment.label} · ${sentiment.score.toFixed(2)}`
                  : '自动梳理 · 无需笔记'}
                {sentiment?.item_count != null ? ` · 样本 ${sentiment.item_count}` : ''}
              </span>
              {!!eventsToday.length && (
                <button
                  type="button"
                  className="sj-events-copy-today"
                  title="复制今天大事标题"
                  onClick={async () => {
                    const line = eventsToday.map((e: { title?: string }) => e.title).filter(Boolean).join(' · ');
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  }}
                >
                  复制今天
                </button>
              )}
              {onOpenNews && (
                <button type="button" className="sj-events-news" title={SOFT_NEWS_INTEL_SLASH_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews()}}>
                  新闻
                </button>
              )}
            </div>
            {news.error && <p className="source-note" role="alert">标题情绪读取失败：{news.error}{' '}
              <PathCtas hideChart /></p>}
            {!news.error && sentiment?.score == null && !loading && (
              <p className="source-note">
                暂无标题情绪样本（不编造）。
                {onOpenNews ? (
                  <>
                    {' '}
                    <button type="button" className="sj-linkish" title={SOFT_NEWS_CHECK_SRC_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews()}}>看舆情原文</button>
                  </>
                ) : null}
                {' '}
                <button type="button" className="sj-linkish" title={SJ_DESK_CALENDAR_CHECK_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>开日历</button>{' '}
                <button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button>
              </p>
            )}
            {sentiment?.score != null && (
              <>
                <button
                  type="button"
                  className="sj-sent-meter sj-sent-meter-hit"
                  aria-label={`标题情绪 ${sentiment.score.toFixed(2)}`}
                  title="点击复制情绪分 · Shift+点击看舆情 · FinBERT -1～+1 示意≠涨跌"
                  onClick={async (e) => {
                    if (e.shiftKey) { onOpenNews?.(); return; }
                    const line = `${ticker} 标题情绪 ${sentiment.score!.toFixed(2)}${sentiment.label ? ` · ${sentiment.label}` : ''}${sentiment.observed_at && ageLabel(sentiment.observed_at) ? ` · 取得 ${ageLabel(sentiment.observed_at)}` : ''}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  }}
                >
                  <span className="sj-sent-zero" aria-hidden />
                  <span
                    className={'sj-sent-fill ' + tone(sentiment.score)}
                    style={{
                      left: `${Math.max(0, Math.min(100, ((sentiment.score + 1) / 2) * 100))}%`,
                    }}
                  />
                </button>
                <button
                  type="button"
                  className="source-note sj-sent-note-hit"
                  title="复制情绪说明"
                  onClick={async () => {
                    const line = `${sentiment.model ? `${sentiment.model} · ` : ''}${sentiment.note || ''}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  }}
                >
                  {sentiment.model ? `${sentiment.model} · ` : ''}{sentiment.note}
                </button>
                {sentiment.trend_delta_label && (
                  <button
                    type="button"
                    className="source-note sj-sent-delta-hit"
                    title="复制情绪变化"
                    onClick={async () => {
                      const line = `${sentiment.trend_delta_label}${sentiment.trend_delta != null ? ` · Δ ${sentiment.trend_delta >= 0 ? '+' : ''}${sentiment.trend_delta.toFixed(3)}` : ''}`;
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    }}
                  >
                    {sentiment.trend_delta_label}
                    {sentiment.trend_delta != null
                      ? ` · Δ ${sentiment.trend_delta >= 0 ? '+' : ''}${sentiment.trend_delta.toFixed(3)}`
                      : ''}
                  </button>
                )}
              </>
            )}
            {(sentiment?.trend_scores?.length || 0) > 1 && (
              <button
                type="button"
                className="sj-spark-hit sj-sent-spark-hit"
                title={(onOpenNews ? '打开舆情/情报 · ' : '') + SOFT_SHIFT_COPY_SENTIMENT}
                onClick={async (e) => {
                  if (e.shiftKey) {
                    const sc = sentiment?.score;
                    const line = `${ticker} 情绪轨迹${sc != null ? ` ${sc >= 0 ? '+' : ''}${sc.toFixed(2)}` : ''}`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenNews?.();
                }}
                disabled={!onOpenNews}
              >
                <svg className={'sj-spark ' + tone(sentiment?.score)} viewBox="0 0 160 28" width="160" height="28" role="img" aria-label="标题情绪近况轨迹">
                  <path d={sparklinePath(sentiment!.trend_scores, 160, 28)} fill="none" strokeWidth="2" />
                </svg>
              </button>
            )}
            {intelligence.data?.automation?.message && (
              <>
              <button
                type="button"
                className="source-note sj-auto-hit"
                role="status"
                title="复制自动化说明 · Shift 亦可"
                onClick={async () => { try { await navigator.clipboard.writeText(intelligence.data?.automation?.message || ''); } catch { /* ignore */ } }}
              >
                {intelligence.data.automation.message}
              </button>
              {onOpenNews ? (
                <button type="button" className="sj-linkish" title={'到舆情页查看监测与费用控制（热键 n）· ' + SOFT_NEWS_TITLE_TAIL} aria-keyshortcuts="n" onClick={() => onOpenNews()}>看舆情</button>
              ) : null}
              </>
            )}
            {intelligence.error && <p role="alert">事件读取失败：{intelligence.error} <PathCtas hideChart /></p>}
            {loading && <p className="source-note">正在同步近期事件…{onOpenNews ? <> <button type="button" className="sj-linkish" title={SOFT_NEWS_INTEL_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews?.()}}>看舆情</button></> : (' ' + SOFT_NEWS_CHECK_SRC_HINT)}{' '}<button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button></p>}
            {!loading && !events.length && !intelligence.error && (
              <p className="source-note">
                暂无近期事件/当日舆情样本，或监测范围尚未同步。不自动编造内容。
                {onOpenNews ? (
                  <>
                    {' '}
                    <button type="button" className="sj-linkish" title={SOFT_NEWS_CHECK_EVENT_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}onOpenNews()}}>看舆情核对</button>
                  </>
                ) : null}
                {' '}
                <button type="button" className="sj-linkish" title={SJ_DESK_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>开日历</button>{' '}
                <button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button>
              </p>
            )}
            {!!eventsToday.length && (
              <>
                <button type="button" className="sj-event-group sj-event-group-hit" title={onOpenNews ? SOFT_NEWS_CHECK_TODAY_TITLE : SOFT_SHIFT_COPY_TODAY_HDR} onClick={async (e) => {
                  if (e.shiftKey) {
                    const line = eventsToday.map((ev: { title: string }) => ev.title).join(' · ');
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenNews?.();
                }}>
                  今天 · {eventsToday.length}
                </button>
                <ol className="sj-events">{eventsToday.map(renderEvent)}</ol>
              </>
            )}
            {!!eventsEarlier.length && (
              <>
                <button type="button" className="sj-event-group sj-event-group-hit" title={onOpenNews ? SOFT_NEWS_CHECK_EARLIER_TITLE : SOFT_SHIFT_COPY_EARLIER_HDR} onClick={async (e) => {
                  if (e.shiftKey) {
                    const line = eventsEarlier.map((ev: { title: string }) => ev.title).join(' · ');
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenNews?.();
                }}>
                  更早 · {eventsEarlier.length}
                </button>
                <ol className="sj-events">{eventsEarlier.map(renderEvent)}</ol>
              </>
            )}
          </article>

          <article className="panel">
            <div className="panel-title">
              <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('市场背景')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('市场背景')}catch{}}}}>市场背景</span></h2>
              <span>趋势对照</span>
              <button type="button" className="sj-market-trends-btn" title={SJ_DESK_TRENDS_SHORT_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_TRENDS_LABEL)}catch{};return}onOpenTrends()}}>
                市场趋势
              </button>
            </div>
            {(regime.error || breadth.error || marketMood.error) && (
              <p role="alert">市场背景部分失败：{[regime.error, breadth.error, marketMood.error].filter(Boolean).join('；')}<PathCtas hideChart extras={['trends']} /></p>
            )}
            <dl className="sj-market">
              <div><dt>宏观标签</dt><dd><button type="button" className="sj-linkish" title={SJ_TRENDS_CHECK_MID + '宏观标签' + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                if (e.shiftKey) {
                  const line = `宏观 ${market.regime_label}${market.regime !== market.regime_label ? `（${market.regime}）` : ''}${market.regime_confidence != null ? ` · 置信 ${(market.regime_confidence * 100).toFixed(0)}%` : ''}`;
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  return;
                }
                onOpenTrends();
              }}>{market.regime_label}{market.regime !== market.regime_label ? `（${market.regime}）` : ''}{market.regime_confidence != null ? ` · 置信 ${(market.regime_confidence * 100).toFixed(0)}%` : ''}{(market.regime === 'unknown' || !market.regime) ? ' · 开趋势' : ''}</button></dd></div>
              <div><dt>样本宽度</dt><dd><button type="button" className="sj-linkish" title={SJ_TRENDS_CHECK_MID + '样本宽度' + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                if (e.shiftKey) {
                  const line = `宽度 ${market.breadth_tone_label}${market.breadth_ratio != null ? ` · ${(market.breadth_ratio * 100).toFixed(0)}%` : ''}`;
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  return;
                }
                onOpenTrends();
              }}>{market.breadth_tone_label}{market.breadth_ratio != null ? ` · ${(market.breadth_ratio * 100).toFixed(0)}%` : ''}{market.breadth_ratio == null ? ' · 开趋势' : ''}</button></dd></div>
              <div><dt>VIX</dt><dd className={tone(pulse?.vix?.change_pct)}><button type="button" className="sj-linkish" title={SJ_TRENDS_CHECK_MID + ' VIX' + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                if (e.shiftKey) {
                  const v = pulse?.vix;
                  if (v?.value == null) return;
                  const line = `VIX ${v.value.toFixed(2)}${v.change_pct != null ? ` ${pct(v.change_pct)}` : ''}`;
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  return;
                }
                onOpenTrends();
              }}>{pulse?.vix?.value != null ? pulse.vix.value.toFixed(2) : '—'}{pulse?.vix?.change_pct != null ? ` ${pct(pulse.vix.change_pct)}` : ''}{pulse?.vix?.value == null ? ' · 取脉搏' : ''}</button></dd></div>
              <div><dt>VIX/VIX3M</dt><dd><button type="button" className="sj-linkish" title={SJ_TRENDS_CHECK_MID + '期限结构' + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                if (e.shiftKey) {
                  const t = pulse?.term;
                  if (t?.value == null) return;
                  try { await navigator.clipboard.writeText(`期限 ${t.value.toFixed(3)}`); } catch { /* ignore */ }
                  return;
                }
                onOpenTrends();
              }}>{pulse?.term?.value != null ? pulse.term.value.toFixed(3) : '—'}</button></dd></div>
              <div><dt>HYG</dt><dd className={tone(pulse?.credit?.change_pct)}><button type="button" className="sj-linkish" title={SJ_TRENDS_CHECK_MID + '信用' + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                if (e.shiftKey) {
                  const c = pulse?.credit;
                  if (c?.value == null) return;
                  const line = `信用 ${money(c.value)}${c.change_pct != null ? ` ${pct(c.change_pct)}` : ''}`;
                  try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                  return;
                }
                onOpenTrends();
              }}>{pulse?.credit?.value != null ? money(pulse.credit.value) : '—'}{pulse?.credit?.change_pct != null ? ` ${pct(pulse.credit.change_pct)}` : ''}</button></dd></div>
            </dl>
            {market.breadth_ratio != null && (
              <button
                type="button"
                className="sj-breadth-meter"
                aria-label={`样本涨家占比 ${(market.breadth_ratio * 100).toFixed(0)}%`}
                title={"源覆盖样本涨家占比，非全市场" + SOFT_SHIFT_COPY_TREND_CLICK_TAIL}
                onClick={async (e) => {
                  if (e.shiftKey) {
                    const br = market.breadth_ratio;
                    if (br == null) return;
                    const line = `宽度 ${market.breadth_tone_label} · ${(br * 100).toFixed(0)}%`;
                    try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    return;
                  }
                  onOpenTrends();
                }}
              >
                <span className="sj-breadth-fill" style={{width: `${Math.max(0, Math.min(100, market.breadth_ratio * 100))}%`}} />
              </button>
            )}
            <ul className="sj-bullets">
              {market.regime_reasons.map((r: string, i: number) => (
                <li key={i}>
                  <button type="button" className="sj-linkish" title={SOFT_TREND_STAT_COPY_MID + '依据'} onClick={async (e) => {
                    if (e.shiftKey) {
                      try { await navigator.clipboard.writeText(r); } catch { /* ignore */ }
                      return;
                    }
                    onOpenTrends();
                  }}>{r}</button>
                </li>
              ))}
            </ul>
            <p className="source-note">{pulse?.note || '市场脉搏加载中…'}{pulse?.vix?.value == null ? <>{' '}<button type="button" className="sj-linkish" title={SJ_DESK_TRENDS_SHORT_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_TRENDS_LABEL)}catch{};return}onOpenTrends()}}>开趋势核对</button></> : null}</p>
            <p className="source-note">{market.breadth_scope}</p>
            <div className="sj-upcoming" aria-label="临近日历">
              <div className="panel-title">
                <h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('临近大事')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('临近大事')}catch{}}}}>临近大事</span></h3>
                <button type="button" className="sj-alpha-count" title={SJ_DESK_CALENDAR_NEAR_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>{upcoming.items.length}</button>
                {!!upcoming.items.length && (
                  <button
                    type="button"
                    className="sj-upcoming-copy"
                    title="复制临近大事"
                    onClick={async () => {
                      const line = upcoming.items.map((item: { title: string; eta?: string | null }) =>
                        `${item.title}${item.eta ? ` · ${item.eta}` : ''}`
                      ).join(' · ');
                      try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                    }}
                  >
                    复制
                  </button>
                )}
              </div>
              {calendar.error && <p className="source-note" role="alert">日历读取失败：{calendar.error}{' '}
                <PathCtas hideChart afterJudgment={<>{' '}<button type="button" className="ghost" title={SJ_DESK_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={()=>onOpenCalendar?.()}>开日历</button></>} /></p>}
              {!upcoming.items.length && !calendar.error && (
                <p className="source-note">
                  暂无临近日程。
                  {' '}
                  <button type="button" className="sj-linkish" title={SJ_DESK_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>打开大事日历核对</button> <button type="button" className="sj-linkish" title={SOFT_NEWS_INTEL_TITLE} aria-keyshortcuts="n" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_NEWS_CTA_LABEL)}catch{};return}try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'inbox'}))}catch{}}}>看舆情</button>{' '}<button type="button" className="sj-linkish" title={PATH_CHART_CALENDAR_TITLE} aria-keyshortcuts="e" onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_CALENDAR_CTA_LABEL)}catch{};return}goChartCalendar()}}>{SOFT_CALENDAR_CTA_LABEL}</button>
                </p>
              )}
              <ul>
                {upcoming.items.map((item: {
                  id: string | null; title: string; scheduled_at: string | null; scope: string | null;
                  eta?: string | null; importance_label?: string | null;
                }) => (
                  <li key={item.id || item.title}>
                    <strong>
                      <button type="button" className="sj-linkish sj-upcoming-hit" title={"打开日程" + SOFT_SHIFT_COPY_TAIL} onClick={async (e) => {
                        if (e.shiftKey) {
                          const line = `${item.title}${item.eta ? ` · ${item.eta}` : ''}${item.scheduled_at ? ` · ${dateTime(item.scheduled_at)}` : ''}`;
                          try { await navigator.clipboard.writeText(line); } catch { /* ignore */ }
                          return;
                        }
                        onOpenCalendar();
                      }}>
                        {item.title}
                      </button>
                      {item.importance_label ? <span className="sj-imp"> {item.importance_label}</span> : null}
                    </strong>
                    <small>
                      {item.eta ? `${item.eta} · ` : ''}
                      {item.scheduled_at ? dateTime(item.scheduled_at) : '时间未提供'}
                      {item.scope ? ` · ${item.scope}` : ''}
                    </small>
                  </li>
                ))}
              </ul>
              <p className="source-note">{upcoming.note}</p>
            </div>
            <button type="button" title={SJ_DESK_TRENDS_SHORT_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_TRENDS_LABEL)}catch{};return}onOpenTrends}}>打开全球市场趋势</button>
            <button type="button" title={SJ_DESK_CALENDAR_OPEN_SIMPLE_TITLE} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(SOFT_DESK_OPEN_CALENDAR_LABEL)}catch{};return}onOpenCalendar?.()}}>打开大事日历</button>
          </article>
        </div>
      </section>
    </div>
  );
}
