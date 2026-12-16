// Pure display helpers for the local LLM budget panel.
//
// Deliberately free of React, fetch and Date.now(): every value below comes
// from the ledger payload, so the panel can never present the fetch time as a
// request time or invent a 0 amount for missing data. Checked deterministically
// by scripts/check_llm_budget_review.cjs.
export const UNKNOWN = '—';

const REASON_LABELS: Record<string, string> = {
  request_not_ok: '请求未成功或已取消，无法核实真实用量',
  usage_missing: '平台未返回用量',
  usage_invalid: '用量字段非法',
  usage_inconsistent: '用量字段自相矛盾',
  usage_incomplete_cache: '缓存用量不完整',
  unknown_model: '模型不在本机计价表中',
  exceeded_reservation: '用量估价超过本机预留',
};

const STATUS_LABELS: Record<string, string> = {
  reserved: '预留中',
  settled: '已结算',
  uncertain: '保守未知',
  over_reserved: '超预留',
};

const BJ_TIME = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
});

const MONEY = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/;
// 2001-09-09 .. 2100-01-01 in epoch seconds; anything outside is not a ledger
// timestamp (a millisecond value or garbage) and is shown as unknown.
const MIN_EPOCH_SECONDS = 1000000000;
const MAX_EPOCH_SECONDS = 4102444800;

function money(value: number): string {
  return '¥' + value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 6 });
}

/** Amount text: real 0 stays ¥0.00; empty/blank/bool/NaN/Infinity/missing are UNKNOWN. */
export function amountText(value: any): string {
  if (typeof value === 'number') return Number.isFinite(value) ? money(value) : UNKNOWN;
  if (typeof value !== 'string') return UNKNOWN;
  const text = value.trim();
  if (text === '' || !MONEY.test(text)) return UNKNOWN;
  const parsed = Number(text);
  return Number.isFinite(parsed) ? money(parsed) : UNKNOWN;
}

/** Ledger ``created`` is epoch *seconds*; rendered in Beijing time with the year. */
export function beijingTime(created: any): string {
  if (typeof created !== 'number' || !Number.isFinite(created)) return UNKNOWN;
  if (created < MIN_EPOCH_SECONDS || created > MAX_EPOCH_SECONDS) return UNKNOWN;
  const parts = BJ_TIME.formatToParts(new Date(created * 1000));
  const part = (type: string) => parts.find(item => item.type === type)?.value || '';
  const year = part('year'), month = part('month'), day = part('day');
  const hour = part('hour'), minute = part('minute'), second = part('second');
  if (!year || !month || !day || !hour || !minute || !second) return UNKNOWN;
  return `${year}-${month}-${day} ${hour}:${minute}:${second} 北京`;
}

/** Only the known reason enum is translated; anything else degrades to unknown. */
export function reasonText(code: any): string {
  return typeof code === 'string' && Object.prototype.hasOwnProperty.call(REASON_LABELS, code)
    ? REASON_LABELS[code] : '未知原因';
}

export function statusText(status: any): string {
  return typeof status === 'string' && Object.prototype.hasOwnProperty.call(STATUS_LABELS, status)
    ? STATUS_LABELS[status] : UNKNOWN;
}

/** Displayed rows vs. the server's global count, plus its truncation flag. */
export function pendingMeta(data: any) {
  const items = Array.isArray(data?.pending_unknown_charges) ? data.pending_unknown_charges : [];
  const shown = items.length;
  const raw = data?.pending_unknown_count;
  const totalKnown = typeof raw === 'number' && Number.isInteger(raw) && raw >= shown;
  const total = totalKnown ? raw : shown;
  const truncated = data?.pending_unknown_truncated === true || totalKnown && total > shown;
  return { items, shown, total, totalKnown, truncated, label: totalKnown ? `展示 ${shown} / 共 ${total} 条` : `展示 ${shown} / 总数未提供` };
}
