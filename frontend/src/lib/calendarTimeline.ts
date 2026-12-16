// 日历时间线纯投影：日期分组、时间精度、状态与发布值格式。
// 只做展示层整理，不发请求、不写数据、不推断方向或概率。
export type TimelineEvent = {
  id?: string;
  title?: string;
  scope?: string;
  scheduled_at?: string;
  time_precision?: string;
  date_confirmed?: boolean;
  source_status?: string;
  actual?: unknown;
  consensus?: unknown;
  previous?: unknown;
  previous_revised?: unknown;
  surprise?: unknown;
  unit?: unknown;
  period?: string;
  query_date?: string;
  values_basis?: string;
  sources?: unknown[];
  importance?: string;
  [key: string]: unknown;
};

export type TimelineOptions = {zone: string; clock: number; symbol?: string; relatedSymbols?: string[]};

export type TimelineRow = {
  key: string;
  event: TimelineEvent;
  title: string;
  scopeLabel: string;
  dayKey: string;
  timeText: string;
  precisionNote: string;
  stateKind: 'actual' | 'due' | 'scheduled' | 'unknown';
  stateLabel: string;
  confirmLabel: string;
  sourceLabel: string;
  actualText: string;
  consensusText: string;
  previousText: string;
  hasUnit: boolean;
  unitText: string;
};

export type TimelineGroup = {key: string; label: string; isPast: boolean; rows: TimelineRow[]};

export type Timeline = {
  upcoming: TimelineGroup[];
  history: TimelineGroup[];
  upcomingCount: number;
  historyCount: number;
};

export const UNKNOWN_DAY = 'unknown';

// 时区非法时退回 UTC，避免 Intl 直接抛 RangeError。
export function safeZone(zone?: string | null): string {
  const candidate = typeof zone === 'string' && zone.trim() ? zone.trim() : 'America/New_York';
  try {
    new Intl.DateTimeFormat('en-CA', {timeZone: candidate}).format(new Date(0));
    return candidate;
  } catch {
    return 'UTC';
  }
}

export function zoneLabel(zone?: string | null): string {
  const z = safeZone(zone);
  if (z === 'America/New_York') return '纽约 ET';
  if (z === 'Asia/Shanghai') return '北京';
  return z;
}

export function zoneShort(zone?: string | null): string {
  const z = safeZone(zone);
  if (z === 'America/New_York') return 'ET';
  if (z === 'Asia/Shanghai') return 'CST';
  return 'UTC';
}

// 无效/缺失时间返回 null，调用方据此显示“待确认”，绝不当作今天。
export function instantOf(event?: TimelineEvent | null): number | null {
  const raw = event && event.scheduled_at;
  if (typeof raw !== 'string' || !raw.trim()) return null;
  const ms = Date.parse(raw);
  return Number.isFinite(ms) ? ms : null;
}

export function dayKeyOf(ms: number | null, zone?: string | null): string {
  if (ms === null || !Number.isFinite(ms)) return UNKNOWN_DAY;
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: safeZone(zone),
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date(ms));
    const pick = (type: string) => {
      const hit = parts.find((part) => part.type === type);
      return hit ? hit.value : '';
    };
    const y = pick('year');
    const m = pick('month');
    const d = pick('day');
    if (!y || !m || !d) return UNKNOWN_DAY;
    return y + '-' + m + '-' + d;
  } catch {
    return UNKNOWN_DAY;
  }
}

export function dayLabel(ms: number | null, zone?: string | null): string {
  if (ms === null || !Number.isFinite(ms)) return '日期待确认';
  const day = dayKeyOf(ms, zone);
  if (day === UNKNOWN_DAY) return '日期待确认';
  try {
    const weekday = new Intl.DateTimeFormat('zh-CN', {timeZone: safeZone(zone), weekday: 'short'}).format(new Date(ms));
    return day + ' ' + weekday;
  } catch {
    return day;
  }
}

// 仅日期事件按所选时区的日历日判断：今天仍留在未来区，即使存储时刻已过。
export function isPast(event: TimelineEvent, opts: {zone: string; clock: number}): boolean {
  const ms = instantOf(event);
  if (ms === null) return false;
  const zone = safeZone(opts.zone);
  const clock = Number.isFinite(opts.clock) ? Number(opts.clock) : Date.now();
  if (event.time_precision !== 'timestamp') {
    const day = dayKeyOf(ms, zone);
    if (day === UNKNOWN_DAY) return false;
    return day < dayKeyOf(clock, zone);
  }
  return ms < clock;
}

export function precisionNote(event: TimelineEvent): string {
  if (instantOf(event) === null) return '日期待确认';
  return event.time_precision === 'timestamp' ? '' : '具体时刻待确认';
}

export function timeText(event: TimelineEvent, zone?: string | null): string {
  const ms = instantOf(event);
  if (ms === null) return '待确认';
  if (event.time_precision !== 'timestamp') return '仅日期';
  try {
    return new Intl.DateTimeFormat('en-GB', {
      timeZone: safeZone(zone),
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).format(new Date(ms));
  } catch {
    return '待确认';
  }
}

// 有限数字（含 0 与负数）原样显示；null/NaN/Infinity/字符串一律“—”。
export function formatNumber(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  return String(value);
}

export function hasUnit(unit: unknown): boolean {
  return typeof unit === 'string' && unit.trim() !== '';
}

export function scopeLabel(scope: unknown, symbol?: string): string {
  const raw = typeof scope === 'string' ? scope.trim() : '';
  if (raw === 'macro') return '经济数据';
  const name = raw;
  if (!name) return '关联范围待核对';
  return name.toUpperCase() + ' 公司日程';
}

export function sourceLabel(status: unknown): string {
  if (status === 'stale') return '来源待更新';
  if (status === 'unavailable') return '来源暂不可用';
  return '';
}

// 状态只看真实字段：有实际值才算“已取得”，过去缺值说“结果待获取”，不说“尚未公布”。
export function eventState(
  event: TimelineEvent,
  opts: {zone: string; clock: number},
): {kind: TimelineRow['stateKind']; label: string} {
  if (typeof event.actual === 'number' && Number.isFinite(event.actual)) {
    return {kind: 'actual', label: '已取得数值'};
  }
  if (instantOf(event) === null) return {kind: 'unknown', label: '日期待确认'};
  if (isPast(event, opts)) return {kind: 'due', label: '结果待获取'};
  if (event.time_precision === 'date') return {kind: 'scheduled', label: '时间待核实'};
  return {kind: 'scheduled', label: '待发布'};
}

function belongsToSymbol(event: TimelineEvent, symbol: string, related: string[]): boolean {
  if (!symbol) return true;
  const scope = typeof event.scope === 'string' ? event.scope.trim() : '';
  if (!scope || scope === 'macro') return true;
  return scope.toUpperCase() === symbol || related.includes(scope.toUpperCase());
}

function toRow(event: TimelineEvent, ctx: {zone: string; clock: number; symbol: string; key: string}): TimelineRow {
  const state = eventState(event, {zone: ctx.zone, clock: ctx.clock});
  return {
    key: ctx.key,
    event,
    title: typeof event.title === 'string' && event.title.trim() ? event.title : '未命名日程',
    scopeLabel: scopeLabel(event.scope, ctx.symbol),
    dayKey: dayKeyOf(instantOf(event), ctx.zone),
    timeText: timeText(event, ctx.zone),
    precisionNote: precisionNote(event),
    stateKind: state.kind,
    stateLabel: state.label,
    confirmLabel: event.date_confirmed === true ? '原定安排' : '日期待核实',
    sourceLabel: sourceLabel(event.source_status),
    actualText: formatNumber(event.actual),
    consensusText: formatNumber(event.consensus),
    previousText: formatNumber(event.previous),
    hasUnit: hasUnit(event.unit),
    unitText: hasUnit(event.unit) ? String(event.unit).trim() : '',
  };
}

// 按时间升序、同一时刻保持原数组顺序；不修改传入数组与事件对象。
export function buildTimeline(events: TimelineEvent[] | null | undefined, opts: TimelineOptions): Timeline {
  const zone = safeZone(opts.zone);
  const clock = Number.isFinite(opts.clock) ? Number(opts.clock) : Date.now();
  const symbol = typeof opts.symbol === 'string' ? opts.symbol.trim().toUpperCase() : '';
  const related = (Array.isArray(opts.relatedSymbols) ? opts.relatedSymbols : []).filter(s=>typeof s==='string').map(s=>s.toUpperCase());
  const list = Array.isArray(events) ? events : [];
  const items: {event: TimelineEvent; ms: number | null; past: boolean; order: number}[] = [];
  list.forEach((event, index) => {
    if (!event || typeof event !== 'object') return;
    if (!belongsToSymbol(event, symbol, related)) return;
    items.push({
      event,
      ms: instantOf(event),
      past: isPast(event, {zone, clock}),
      order: index,
    });
  });
  items.sort((a, b) => {
    const av = a.ms === null ? Number.POSITIVE_INFINITY : a.ms;
    const bv = b.ms === null ? Number.POSITIVE_INFINITY : b.ms;
    if (av !== bv) return av < bv ? -1 : 1;
    return a.order - b.order;
  });
  const upcoming: TimelineGroup[] = [];
  const history: TimelineGroup[] = [];
  const upcomingIndex = new Map<string, TimelineGroup>();
  const historyIndex = new Map<string, TimelineGroup>();
  for (const item of items) {
    const key = dayKeyOf(item.ms, zone);
    const index = item.past ? historyIndex : upcomingIndex;
    const bucket = item.past ? history : upcoming;
    let group = index.get(key);
    if (!group) {
      group = {key, label: dayLabel(item.ms, zone), isPast: item.past, rows: []};
      index.set(key, group);
      bucket.push(group);
    }
    group.rows.push(toRow(item.event, {zone, clock, symbol, key: 'row-' + item.order}));
  }
  return {
    upcoming,
    history,
    upcomingCount: upcoming.reduce((total, group) => total + group.rows.length, 0),
    historyCount: history.reduce((total, group) => total + group.rows.length, 0),
  };
}
