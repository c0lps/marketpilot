// Pure helpers for the personal home (我的市场): filtering, sorting, quote
// provenance, event/calendar time handling and task statistics. No React, no
// network, no side effects — so scripts/check_personal_home.cjs can test them
// with the bundled TypeScript compiler only.

export type SortMode = 'original' | 'code' | 'up' | 'down';
export type HomeEventFilter = 'related' | 'all';

const BEIJING = 'Asia/Shanghai';
const ACTIVE = ['queued', 'preparing', 'running', 'stopping'];
const STOPPED = ['cancelled', 'interrupted'];

// Watchlist groups use one sentinel value for "未分组" so the select option and
// the filter comparison can never drift apart. Groups that are missing, empty,
// or explicitly '未分组' all fall into the same bucket.
export const UNGROUPED_VALUE = '__none__';
export const UNGROUPED_LABEL = '未分组';
function normalizeGroup(g: string | undefined | null): string {
  return (g === undefined || g === null || g === '') ? UNGROUPED_LABEL : g;
}

// --- time formatting (explicit Beijing) ------------------------------------

export function formatBeijing(value: any): string {
  if (value === undefined || value === null || value === '') return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: BEIJING, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).format(d);
}

// YYYY-MM-DD in Beijing. For date-precision calendar rows the stored UTC
// instant (ET midnight) still lands on the same Beijing date, so this returns
// the intended event date without inventing a time.
export function beijingDate(value: any): string {
  if (value === undefined || value === null || value === '') return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: BEIJING, year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(d);
}

// --- quote provenance ------------------------------------------------------

export function quoteChangePct(q: any): number | undefined {
  const d = q?.data || {};
  const p = d.regular || d;
  const v = p?.change_pct;
  return typeof v === 'number' && Number.isFinite(v) ? v : undefined;
}

// Source time only: provider timestamp, then data.as_of, then the regular
// session timestamp. Never _received_at (frontend receipt) or retrieved_at
// (fetch time). TradingView snapshots have none of these, so this stays empty.
export function sourceTime(q: any): string | undefined {
  const d = q?.data || {};
  const t = q?.timestamp ?? q?.as_of ?? d?.as_of ?? d?.regular?.timestamp;
  if (t === undefined || t === null || t === '') return undefined;
  return String(t);
}

export function retrievalTime(q: any): string | undefined {
  const t = q?.retrieved_at;
  if (t === undefined || t === null || t === '') return undefined;
  return String(t);
}

// Display-ready quote source time. A daily close (observation_basis, or a
// date-only as_of like 'YYYY-MM-DD') is shown as the trading day plus
// "日收盘（非盘中）" — it must never be rendered through formatBeijing as a
// fabricated 00:00/08:00 clock time. Full timestamps render in Beijing.
export function quoteSourceTimeDisplay(q: any): string {
  const raw = sourceTime(q);
  if (raw === undefined || raw === '') return '—';
  const basis = q?.observation_basis || q?.data?.observation_basis;
  if (basis === 'daily_close' || /^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    return `${raw} 日收盘（非盘中）`;
  }
  return formatBeijing(raw) || raw;
}

export function quoteStatus(q: any): string {
  return q?.status || 'missing';
}

// status → short label. `ok` is explicitly not "实时": fetch success does not
// prove a real-time feed. `unknown` stays 未核验. `missing` keeps an em dash.
export function statusLabel(status: string): string {
  if (status === 'ok') return '已获取';
  if (status === 'stale') return '旧数据';
  if (status === 'unavailable') return '暂不可用';
  if (status === 'partial') return '部分';
  if (status === 'unknown') return '未核验';
  return '—';
}

// --- watchlist filtering / sorting (never mutate inputs) -------------------

export function filterWatchlist(
  symbols: readonly string[],
  quotes: Record<string, any>,
  groups: Record<string, string>,
  filter: { query?: string; group?: string },
): string[] {
  const query = (filter.query || '').trim().toLowerCase();
  const group = filter.group || 'all';
  return symbols.filter((s) => {
    if (group !== 'all') {
      const g = normalizeGroup(groups[s]);
      if (group === UNGROUPED_VALUE) {
        if (g !== UNGROUPED_LABEL) return false;
      } else if (g !== group) {
        return false;
      }
    }
    if (query) {
      const d = quotes[s]?.data || {};
      const name = typeof d.name === 'string' ? d.name : '';
      if (!s.toLowerCase().includes(query) && !name.toLowerCase().includes(query)) return false;
    }
    return true;
  });
}

export function sortWatchlist(
  symbols: readonly string[],
  quotes: Record<string, any>,
  mode: SortMode,
): string[] {
  const rows = symbols.slice(); // copy; original order and array untouched
  if (mode === 'original') return rows;
  if (mode === 'code') return rows.sort((a, b) => a.localeCompare(b, 'en'));
  // up = highest gain first (desc); down = lowest (most negative) first (asc).
  // Missing / NaN / non-finite values go last, preserving their relative order.
  const num = (s: string) => quoteChangePct(quotes[s]);
  const cmp = mode === 'up' ? (a: number, b: number) => b - a : (a: number, b: number) => a - b;
  return rows.sort((a, b) => {
    const va = num(a); const vb = num(b);
    if (va === undefined && vb === undefined) return 0;
    if (va === undefined) return 1;
    if (vb === undefined) return -1;
    return cmp(va, vb);
  });
}

// Distinct real group names among the current symbols only; the "未分组" bucket
// is a fixed option handled separately (missing/empty/explicit 未分组 all map to
// it), so it is never duplicated here. Passing `symbols` limits the options to
// groups actually used by the current watchlist.
export function groupOptions(groups: Record<string, string>, symbols?: readonly string[]): string[] {
  const seen = new Set<string>();
  const allowed = symbols && symbols.length ? new Set(symbols) : null;
  for (const s of Object.keys(groups || {})) {
    if (allowed && !allowed.has(s)) continue;
    const g = groups[s];
    if (!g || g === UNGROUPED_LABEL) continue;
    seen.add(g);
  }
  return Array.from(seen).sort((a, b) => a.localeCompare(b, 'zh-CN'));
}

// --- news association ------------------------------------------------------

// A collected event is "self-watchlist related" only when the backend actually
// attached a related symbol or a per-symbol stock impact for a watchlist
// symbol. The `impact_symbols` request parameter alone is not treated as a
// filter guarantee.
export function isRelatedToSymbols(event: any, symbols: readonly string[]): boolean {
  const set = new Set(symbols);
  return (event?.related_symbols || []).some((s: string) => set.has(s))
    || (event?.stock_impacts || []).some((p: any) => set.has(p?.ticker));
}

// --- calendar / upcoming ---------------------------------------------------

// Date-precision rows show the date only; exact rows show Beijing time.
export function formatEventTime(e: any): string {
  const t = Date.parse(e?.scheduled_at);
  if (!Number.isFinite(t)) return '时间未知';
  if (e?.time_precision === 'date') return beijingDate(t);
  return formatBeijing(t);
}

// Upcoming events: exact (timestamp) rows already in the past are dropped;
// date-precision rows keep "today" (their date, judged in Beijing, not a UTC
// midnight) and are sorted by valid time. Returns at most `limit`.
export function upcomingEvents(events: readonly any[], clock: number = Date.now(), limit: number = 5): any[] {
  const today = beijingDate(clock);
  const kept: any[] = [];
  for (const e of events || []) {
    const t = Date.parse(e?.scheduled_at);
    if (!Number.isFinite(t)) continue;
    if (e?.time_precision === 'timestamp' && t < clock) continue;
    if (e?.time_precision !== 'timestamp' && beijingDate(t) < today) continue;
    kept.push(e);
  }
  kept.sort((a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at));
  return kept.slice(0, limit);
}

// --- risk item provenance --------------------------------------------------

export function basisLabel(basis: string | undefined): string {
  if (basis === 'daily_close') return '日收盘（非盘中）';
  if (basis === 'scanner_snapshot') return '行情快照';
  if (!basis) return '口径未提供';
  return basis;
}

// Risk source time: daily close uses the trading day (as_of); otherwise the
// provider timestamp, then as_of; never retrieved_at.
export function riskSourceTime(r: any): string {
  if (r?.observation_basis === 'daily_close' && r?.as_of) return String(r.as_of);
  const t = r?.timestamp || r?.as_of;
  return t ? String(t) : '源时间未提供';
}

export function riskDelay(r: any): string {
  return r?.delay || '未核验';
}

// Short Chinese labels for known delay strings; unknown long delays collapse to
// a neutral '延迟未核验' label so the first screen is not flooded with raw
// English. The original string stays available via `r.delay` for the title.
const DELAY_SHORT: Record<string, string> = {
  'provider delay unverified': '延迟未核验',
  'per input quote; provider delay unverified': '延迟未核验',
  'historical daily close; not intraday': '历史日收盘',
  'streaming mode; latency unmeasured': '流式·延迟未测',
  'mixed/unknown per-contract update mode': '逐合约·延迟未知',
  'provider entitlement and update delay unverified': '权限/延迟未核验',
  'snapshot; per-security delay/time unspecified': '快照·延迟未标注',
  'weights daily; quote delay per tile': '权重日频·行情延迟逐项',
  'historical backtests': '历史回测',
  'historical run; see underlying evidence dates': '历史运行',
  '15 minutes': '15 分钟',
  unknown: '未核验',
  'per item': '逐项',
  'per quote': '逐报价',
};
export function riskDelayLabel(r: any): string {
  const d = r?.delay;
  if (!d) return '未核验';
  if (Object.prototype.hasOwnProperty.call(DELAY_SHORT, d)) return DELAY_SHORT[d];
  return d.length > 24 ? '延迟未核验' : d;
}

// Short display name for a source; the original full string stays on the title.
export function sourceShort(name: string | undefined, fallback = '未提供'): string {
  if (!name) return fallback;
  return name.length > 28 ? name.slice(0, 28) + '…' : name;
}

// Display-ready risk source time: daily close keeps the trading-day date (no
// fabricated intraday time); a full timestamp is rendered in Beijing.
export function riskSourceTimeDisplay(r: any): string {
  const raw = riskSourceTime(r);
  if (raw === '源时间未提供') return raw;
  if (r?.observation_basis === 'daily_close') return raw;
  return formatBeijing(raw) || raw;
}

// --- task statistics (based on the real status fields) ----------------------

// Execution-result statistics only: `pending` is every completed task awaiting
// review (the system has no reviewed/verified state, so completion must not be
// presented as acceptance). Stopped/interrupted tasks are excluded from all
// buckets — they neither succeeded nor failed.
export function taskStats(tasks: readonly any[]): { active: number; failed: number; pending: number; total: number } {
  let active = 0, failed = 0, pending = 0;
  for (const t of tasks || []) {
    const st = t?.status || '';
    if (ACTIVE.includes(st)) { active += 1; continue; }
    if (STOPPED.includes(st)) continue;
    if (st === 'failed') { failed += 1; continue; }
    if (st === 'completed') pending += 1;
  }
  return { active, failed, pending, total: (tasks || []).length };
}

// Human engine name and execution status for the task rows, so the home page
// shows 结果已返回/失败/已停止/中断/运行中 instead of raw dexter completed/failed.
// completed rows keep a short evidence-gap / not-reviewed tag.
export function taskEngineLabel(t: any): string {
  const e = t?.actual_engine || t?.engine || '';
  if (e === 'Dexter') return 'Dexter';
  if (e === 'Vibe-Trading') return 'Vibe';
  if (e === 'MarketPilot evidence reasoning') return 'MarketPilot 证据深研';
  if (!e || e === 'not_recorded') return '未记录引擎';
  return e;
}

// Chinese kind labels for the home task rows. The raw engine metadata stays
// unchanged; this is display-only.
export function taskKindLabel(kind: string | undefined): string {
  if (kind === 'backtest') return '回测';
  if (kind === 'dexter') return '深研';
  if (kind === 'vibe') return '策略研究';
  return kind || '—';
}

// Watchlist quote health: ok = fetch succeeded (not "real-time"), stale = cached
// fallback, missing = unavailable/partial/not-yet-arrived. Used to separate the
// connection status (WebSocket) from quote quality in the header.
export function quoteHealth(symbols: readonly string[], quotes: Record<string, any>): { total: number; ok: number; stale: number; missing: number } {
  let ok = 0, stale = 0;
  for (const s of symbols) {
    const st = quotes[s]?.status;
    if (st === 'ok') ok += 1;
    else if (st === 'stale') stale += 1;
  }
  const total = symbols.length;
  return { total, ok, stale, missing: total - ok - stale };
}

export function taskStatusLabel(t: any): string {
  const st = t?.status || '';
  if (ACTIVE.includes(st)) return '运行中';
  if (st === 'completed') {
    if (t?.evidence_status === 'limited' || (t?.evidence_limitations || []).length) return '结果已返回 · 资料缺口';
    if (t?.evidence_status === 'not_assessed') return '结果已返回 · 证据未审核';
    return '结果已返回';
  }
  if (st === 'failed') return '失败';
  if (st === 'cancelled') return '已停止';
  if (st === 'interrupted') return '中断';
  return st || '—';
}
