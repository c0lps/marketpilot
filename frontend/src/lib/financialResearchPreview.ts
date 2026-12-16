/**
 * 免费财务参考回执的本地契约校验与格式化。
 *
 * 只做回执自洽检查：顶层标志、目标股票、九指标清单、期间行、选择记录、
 * 质量计数与哈希格式。校验通过只说明字段自洽，不代表原始申报可认证，
 * 也不代表任何缓存、研究任务或模型被启动。
 */

export const FINANCIAL_RESEARCH_SOURCE = 'TradingView standardized financial reference (anonymous)';
export const FINANCIAL_RESEARCH_SCHEMA_VERSION = 'financial-reference-selection-v1';
export const FINANCIAL_RESEARCH_FY_ROWS = 2;
export const FINANCIAL_RESEARCH_FQ_ROWS = 4;

/** 与后端 workers/tradingview-history/financial_fields.json 保持一致的九指标顺序。 */
export const FINANCIAL_RESEARCH_METRICS = [
  {id: 'total_revenue', label: '营业收入', statement: 'income', kind: 'duration'},
  {id: 'net_income', label: '净利润', statement: 'income', kind: 'duration'},
  {id: 'cash_f_operating_activities', label: '经营现金流', statement: 'cash_flow', kind: 'duration'},
  {id: 'capital_expenditures', label: '资本开支', statement: 'cash_flow', kind: 'duration'},
  {id: 'free_cash_flow', label: '自由现金流（供应商口径）', statement: 'cash_flow', kind: 'duration'},
  {id: 'total_assets', label: '总资产', statement: 'balance', kind: 'instant'},
  {id: 'total_liabilities', label: '总负债', statement: 'balance', kind: 'instant'},
  {id: 'total_debt', label: '总债务', statement: 'balance', kind: 'instant'},
  {id: 'cash_n_short_term_invest', label: '现金及短期投资', statement: 'balance', kind: 'instant'},
] as const;

export type FinancialResearchStatus = 'ok' | 'partial' | 'stale' | 'unavailable' | 'not_applicable';
export type FinancialMetricId = (typeof FINANCIAL_RESEARCH_METRICS)[number]['id'];
export type FinancialResearchPeriodKind = 'FY' | 'FQ';

export type FinancialResearchRow = {
  provider_period_label: string;
  source_period_anchor: string;
  values: Record<FinancialMetricId, number | null>;
  reported_period_end: null;
  published_at: null;
  filed_at: null;
};

export type FinancialResearchPeriod = {
  period_kind: FinancialResearchPeriodKind;
  rows: FinancialResearchRow[];
  available: boolean;
};

export type FinancialResearchSelectionPeriod = {
  source_row_count: number;
  selected_row_count: number;
  row_limit: number;
};

export type FinancialResearchSelection = {
  schema_version: string;
  FY: FinancialResearchSelectionPeriod;
  FQ: FinancialResearchSelectionPeriod;
  metric_ids: FinancialMetricId[];
};

export type FinancialResearchQuality = {
  scope: 'selected_rows_only';
  available_cells: number;
  total_cells: number;
  missing_cells: number;
};

export type FinancialResearchMetric = {
  id: FinancialMetricId;
  label: string;
  statement: string;
  kind: string;
};

/** 来源全快照的期间标签提示：只描述供应商原始期间标签，不改选段、金额或期间数。 */
export type FinancialResearchSourcePeriodIssueCode = 'period_label_repeated' | 'period_label_order';

export type FinancialResearchSourcePeriodIssue = {
  period: FinancialResearchPeriodKind;
  code: FinancialResearchSourcePeriodIssueCode;
  message: string;
};

export type FinancialResearchSourcePeriodIssues = {
  scope: 'full_source_snapshot';
  issues: FinancialResearchSourcePeriodIssue[];
};

export type FinancialResearchData = {
  ticker: string;
  company_symbol: string | null;
  instrument_type: string;
  applicability: string;
  amount_currency: string | null;
  quote_currency: string | null;
  issuer_reporting_currency: null;
  fx_rate: null;
  fx_conversion_verified: false;
  source_url: string | null;
  metrics: FinancialResearchMetric[];
  periods: Record<FinancialResearchPeriodKind, FinancialResearchPeriod>;
  limitations: string[];
  eligibility: {point_in_time: false; valuation: false};
  quality?: FinancialResearchQuality;
  /** 仅 partial/stale 财务公司回执可携带；缺省表示旧回执，无期间提示。 */
  source_period_issues?: FinancialResearchSourcePeriodIssues;
  underlying_lookup?: string;
  underlying_company?: string | null;
};

export type FinancialResearchReceipt = {
  status: FinancialResearchStatus;
  ticker: string;
  read_only: true;
  llm_calls: false;
  task_started: false;
  cache_may_update: true;
  source: string;
  retrieved_at: string | null;
  prepared_at: string;
  source_dataset_hash?: string | null;
  selection_hash?: string;
  selection?: FinancialResearchSelection;
  data?: FinancialResearchData;
  code?: string;
};

export type FinancialResearchValidation = {
  ok: boolean;
  message: string;
  receipt?: FinancialResearchReceipt;
};

const HEX64 = /^[0-9a-f]{64}$/;
const ISO_WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/;
const PERIOD_ANCHOR = /^\d{4}-\d{2}-\d{2}$/;
const CURRENCY = /^[A-Z]{3}$/;
const EXCHANGES = ['NASDAQ', 'NYSE', 'AMEX', 'CBOE'];
const FAILURE_CODES = ['timeout', 'unavailable', 'invalid_contract', 'unsupported'];
const SOURCE_PERIOD_ISSUE_KINDS = ['FY', 'FQ'];
// 显式数组白名单，避免对象原型成员（constructor 等）被当作有效 code。
const SOURCE_PERIOD_ISSUE_CODES = ['period_label_repeated', 'period_label_order'];
const SOURCE_PERIOD_ISSUE_LIMIT = 4;
const SOURCE_PERIOD_ISSUE_MESSAGE_MAX = 1024;
// ASCII C0 控制字符 + DEL；反斜杠写在字符类内，避免与转义序列混淆。
const CONTROL_CHARS = /[\u0000-\u001f\u007f]/;

const METRIC_IDS: string[] = FINANCIAL_RESEARCH_METRICS.map(metric => metric.id);
const METRIC_ID_SET = new Set<string>(METRIC_IDS);

const MESSAGES: Record<string, string> = {
  timeout: '财务参考读取超时，本次未获得可用数据。',
  unavailable: '标准化财务参考暂不可用，本次未获得可用数据。',
  invalid_contract: '财务参考数据结构不符合本机契约，已拒绝该结果。',
  unsupported: '当前服务未提供标准化财务参考读取入口，本次未获取数据。',
  not_applicable: '不适用公司财务：该标的为 ETF/基金，未代查底层公司。',
};

/** 固定中文安全文案；未知代码回落到通用不可用说明，不回显上游错误文本。 */
export function financialResearchMessage(code: string): string {
  return Object.hasOwn(MESSAGES, code) ? MESSAGES[code] : MESSAGES.unavailable;
}

/** 原值展示：en-US 分组、最多 20 位小数；null 与非有限数一律显示 —。 */
export function formatFinancialResearchAmount(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  const displayed=value.toLocaleString('en-US', {maximumFractionDigits: 20});
  // Preserve the received numeric value even when a decimal precision cap
  // would round a tiny value (possibly to zero).
  return Number(displayed.replaceAll(',',''))!==value?String(value):displayed;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function isIsoWithZone(value: unknown): value is string {
  if (typeof value!=='string'||value.length>64||!ISO_WITH_ZONE.test(value)||!Number.isFinite(Date.parse(value)))return false;
  const day=value.slice(0,10),stamp=Date.parse(day+'T00:00:00Z');
  return Number(day.slice(0,4))>0&&Number(value.slice(11,13))<24&&Number.isFinite(stamp)&&new Date(stamp).toISOString().slice(0,10)===day;
}

function isHex64(value: unknown): value is string {
  return typeof value === 'string' && HEX64.test(value);
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 256;
}

function normalizeSelection(value: unknown, rows: Record<FinancialResearchPeriodKind, number>): FinancialResearchSelection | null {
  if (!isRecord(value) || value.schema_version !== FINANCIAL_RESEARCH_SCHEMA_VERSION) return null;
  const metricIds = value.metric_ids;
  if (!Array.isArray(metricIds) || metricIds.length !== 9) return null;
  const ids = metricIds.filter((id): id is string => typeof id === 'string');
  if (ids.length !== 9 || new Set(ids).size !== 9) return null;
  if (!METRIC_IDS.every(id => ids.includes(id))) return null;
  const limits: Record<FinancialResearchPeriodKind, number> = {FY: FINANCIAL_RESEARCH_FY_ROWS, FQ: FINANCIAL_RESEARCH_FQ_ROWS};
  const normalized: Partial<FinancialResearchSelection> = {schema_version: FINANCIAL_RESEARCH_SCHEMA_VERSION, metric_ids: METRIC_IDS as FinancialMetricId[]};
  for (const kind of ['FY', 'FQ'] as const) {
    const part = value[kind];
    if (!isRecord(part)) return null;
    const source = part.source_row_count;
    const selected = part.selected_row_count;
    if (!isCount(source) || !isCount(selected) || selected > source) return null;
    if (part.row_limit !== limits[kind]) return null;
    if (selected !== rows[kind]) return null;
    normalized[kind] = {source_row_count: source, selected_row_count: selected, row_limit: limits[kind]};
  }
  return normalized as FinancialResearchSelection;
}

/**
 * 归一化可选的来源全快照期间提示：只复制 period/code/message 到全新对象，
 * 不引用输入、不修改输入；任何超界或未知值都整体拒绝（返回 null）。
 */
function normalizeSourcePeriodIssues(value: unknown): FinancialResearchSourcePeriodIssues | null {
  if (!isRecord(value) || value.scope !== 'full_source_snapshot') return null;
  const raw = value.issues;
  if (!Array.isArray(raw) || raw.length === 0 || raw.length > SOURCE_PERIOD_ISSUE_LIMIT) return null;
  const issues: FinancialResearchSourcePeriodIssue[] = [];
  const seen = new Set<string>();
  for (const item of raw) {
    if (!isRecord(item)) return null;
    const period = item.period;
    if (typeof period !== 'string' || !SOURCE_PERIOD_ISSUE_KINDS.includes(period)) return null;
    const code = item.code;
    if (typeof code !== 'string' || !SOURCE_PERIOD_ISSUE_CODES.includes(code)) return null;
    const message = item.message;
    if (typeof message !== 'string' || !message.trim()) return null;
    if (message.length > SOURCE_PERIOD_ISSUE_MESSAGE_MAX || CONTROL_CHARS.test(message)) return null;
    const key = period + '\u0000' + code;
    if (seen.has(key)) return null;
    seen.add(key);
    issues.push({
      period: period as FinancialResearchPeriodKind,
      code: code as FinancialResearchSourcePeriodIssueCode,
      message,
    });
  }
  return {scope: 'full_source_snapshot', issues};
}

function normalizeMetrics(value: unknown): FinancialResearchMetric[] | null {
  if (!Array.isArray(value) || value.length !== 9) return null;
  const seen = new Set<string>();
  const metrics: FinancialResearchMetric[] = [];
  for (const item of value) {
    if (!isRecord(item) || typeof item.id !== 'string' || !METRIC_ID_SET.has(item.id) || seen.has(item.id)) return null;
    const canonical = FINANCIAL_RESEARCH_METRICS.find(metric => metric.id === item.id);
    if (!canonical) return null;
    // 只用本机 manifest 的 canonical 标签/报表/类型，不采信回执里的任意文本。
    if (item.label !== canonical.label || item.statement !== canonical.statement || item.kind !== canonical.kind) return null;
    seen.add(item.id);
    metrics.push({id: canonical.id, label: canonical.label, statement: canonical.statement, kind: canonical.kind});
  }
  return seen.size === 9 ? metrics : null;
}

function normalizePeriod(
  value: unknown,
  kind: FinancialResearchPeriodKind,
  limit: number,
  amountCurrency: string | null,
): FinancialResearchPeriod | null {
  if (!isRecord(value) || value.period_kind !== kind) return null;
  if (!Array.isArray(value.rows) || value.rows.length > limit) return null;
  if (typeof value.available !== 'boolean') return null;
  const labelPattern = kind === 'FY' ? /^\d{4}$/ : /^\d{4}-Q[1-4]$/;
  const rows: FinancialResearchRow[] = [];
  const anchors: string[] = [];
  for (const raw of value.rows) {
    if (!isRecord(raw)) return null;
    const label = raw.provider_period_label;
    if (typeof label !== 'string' || !labelPattern.test(label)) return null;
    const anchor = raw.source_period_anchor;
    if (typeof anchor !== 'string' || !PERIOD_ANCHOR.test(anchor)) return null;
    const stamp = Date.parse(anchor + 'T00:00:00Z');
    if (Number(anchor.slice(0,4))<1 || !Number.isFinite(stamp) || new Date(stamp).toISOString().slice(0, 10) !== anchor) return null;
    const values = raw.values;
    if (!isRecord(values)) return null;
    const keys = Object.keys(values);
    if (keys.length !== 9 || keys.some(key => !METRIC_ID_SET.has(key))) return null;
    const clean: Record<string, number | null> = {};
    for (const id of METRIC_IDS) {
      const item = values[id];
      if (item !== null && !isFiniteNumber(item)) return null;
      clean[id] = item === null ? null : item;
    }
    if (raw.reported_period_end !== null || raw.published_at !== null || raw.filed_at !== null) return null;
    if (amountCurrency === null && Object.values(clean).some(item => item !== null)) return null;
    anchors.push(anchor);
    rows.push({
      provider_period_label: label,
      source_period_anchor: anchor,
      values: clean as Record<FinancialMetricId, number | null>,
      reported_period_end: null,
      published_at: null,
      filed_at: null,
    });
  }
  for (let index = 1; index < anchors.length; index += 1) {
    if (!(anchors[index - 1] < anchors[index])) return null;
  }
  if(value.available!==rows.some(row=>Object.values(row.values).some(amount=>amount!==null)))return null;
  return {period_kind: kind, rows, available: value.available};
}

/**
 * 校验一次 /api/research-financial-context/{symbol} 回执。
 * 失败只返回固定中文提示，不携带回执里的 reason、HTTP 原文或任何金额。
 */
export function validateFinancialResearchReceipt(value: unknown, symbol: string): FinancialResearchValidation {
  const fail = (): FinancialResearchValidation => ({ok: false, message: financialResearchMessage('invalid_contract')});
  if (typeof symbol !== 'string' || !symbol) return fail();
  if (!isRecord(value)) return fail();
  if (value.ticker !== symbol) return fail();
  if (value.read_only !== true || value.llm_calls !== false || value.task_started !== false || value.cache_may_update !== true) return fail();
  if (value.timestamp !== null) return fail();
  if (value.source !== FINANCIAL_RESEARCH_SOURCE) return fail();
  if (!isIsoWithZone(value.prepared_at)) return fail();
  if (value.retrieved_at !== null && !isIsoWithZone(value.retrieved_at)) return fail();
  const status = value.status;
  if (status !== 'ok' && status !== 'partial' && status !== 'stale' && status !== 'unavailable' && status !== 'not_applicable') return fail();
  const retrievedAt = value.retrieved_at as string | null;

  if (status === 'unavailable') {
    const code = typeof value.code === 'string' && FAILURE_CODES.includes(value.code) ? value.code : 'unavailable';
    return {
      ok: true,
      message: financialResearchMessage(code),
      receipt: {
        status,
        ticker: symbol,
        read_only: true,
        llm_calls: false,
        task_started: false,
        cache_may_update: true,
        source: FINANCIAL_RESEARCH_SOURCE,
        retrieved_at: retrievedAt,
        prepared_at: value.prepared_at as string,
        code,
      },
    };
  }

  if (status === 'not_applicable') {
    const data = value.data;
    if (!isRecord(data)) return fail();
    if (data.ticker !== symbol || data.instrument_type !== 'etf' || data.applicability !== 'not_applicable') return fail();
    // ETF 没有公司期间，出现该字段即为矛盾回执。
    if (data.source_period_issues !== undefined) return fail();
    if (!isRecord(data.periods)) return fail();
    for (const kind of ['FY', 'FQ'] as const) {
      const period = data.periods[kind];
      if (!isRecord(period) || period.period_kind !== kind || !Array.isArray(period.rows) || period.rows.length !== 0) return fail();
      if (period.available !== false) return fail();
    }
    if (data.underlying_lookup !== 'not_performed') return fail();
    if (data.amount_currency !== null || data.quote_currency !== null) return fail();
    if (data.issuer_reporting_currency !== null || data.fx_rate !== null || data.fx_conversion_verified !== false) return fail();
    if (!isRecord(data.eligibility) || data.eligibility.point_in_time !== false || data.eligibility.valuation !== false) return fail();
    const sourceHash = value.source_dataset_hash;
    if (sourceHash !== null && !isHex64(sourceHash)) return fail();
    if (!isHex64(value.selection_hash)) return fail();
    const selection = normalizeSelection(value.selection, {FY: 0, FQ: 0});
    if (!selection) return fail();
    return {
      ok: true,
      message: financialResearchMessage('not_applicable'),
      receipt: {
        status,
        ticker: symbol,
        read_only: true,
        llm_calls: false,
        task_started: false,
        cache_may_update: true,
        source: FINANCIAL_RESEARCH_SOURCE,
        retrieved_at: retrievedAt,
        prepared_at: value.prepared_at as string,
        source_dataset_hash: sourceHash,
        selection_hash: value.selection_hash as string,
        selection,
        data: {
          ticker: symbol,
          company_symbol: null,
          instrument_type: 'etf',
          applicability: 'not_applicable',
          amount_currency: null,
          quote_currency: null,
          issuer_reporting_currency: null,
          fx_rate: null,
          fx_conversion_verified: false,
          source_url: null,
          metrics: FINANCIAL_RESEARCH_METRICS.map(metric => ({...metric})),
          periods: {
            FY: {period_kind: 'FY', rows: [], available: false},
            FQ: {period_kind: 'FQ', rows: [], available: false},
          },
          limitations: [],
          eligibility: {point_in_time: false, valuation: false},
          underlying_lookup: 'not_performed',
        },
      },
    };
  }

  // ok / partial / stale
  if (!isHex64(value.source_dataset_hash) || !isHex64(value.selection_hash)) return fail();
  const data = value.data;
  if (!isRecord(data)) return fail();
  if (data.ticker !== symbol) return fail();
  const companySymbol = data.company_symbol;
  if (typeof companySymbol !== 'string' || !companySymbol.endsWith(':' + symbol)) return fail();
  const exchange = companySymbol.slice(0, companySymbol.length - symbol.length - 1);
  if (!EXCHANGES.includes(exchange)) return fail();
  const expectedUrl = 'https://www.tradingview.com/symbols/' + exchange + '-' + symbol + '/financials-overview/';
  if (data.source_url !== expectedUrl) return fail();
  if (typeof data.instrument_type !== 'string' || !data.instrument_type || data.instrument_type.length > 32) return fail();
  if (data.applicability !== 'financial_reference' && data.applicability !== 'unknown') return fail();
  const amountCurrency = data.amount_currency;
  if (amountCurrency !== null && !(typeof amountCurrency === 'string' && CURRENCY.test(amountCurrency))) return fail();
  const quoteCurrency = data.quote_currency;
  if (quoteCurrency !== null && !(typeof quoteCurrency === 'string' && CURRENCY.test(quoteCurrency))) return fail();
  if (data.issuer_reporting_currency !== null || data.fx_rate !== null || data.fx_conversion_verified !== false) return fail();
  if (!isRecord(data.eligibility) || data.eligibility.point_in_time !== false || data.eligibility.valuation !== false) return fail();

  const metrics = normalizeMetrics(data.metrics);
  if (!metrics) return fail();
  const periods = data.periods;
  if (!isRecord(periods)) return fail();
  const fy = normalizePeriod(periods.FY, 'FY', FINANCIAL_RESEARCH_FY_ROWS, amountCurrency);
  if (!fy) return fail();
  const fq = normalizePeriod(periods.FQ, 'FQ', FINANCIAL_RESEARCH_FQ_ROWS, amountCurrency);
  if (!fq) return fail();

  const selection = normalizeSelection(value.selection, {FY: fy.rows.length, FQ: fq.rows.length});
  if (!selection) return fail();

  const quality = data.quality;
  if (!isRecord(quality) || quality.scope !== 'selected_rows_only') return fail();
  const totalCells = 9 * (fy.rows.length + fq.rows.length);
  const missingCells = [...fy.rows, ...fq.rows].reduce(
    (count, row) => count + METRIC_IDS.filter(id => row.values[id as FinancialMetricId] === null).length,
    0,
  );
  const qualityTotal = quality.total_cells;
  const qualityMissing = quality.missing_cells;
  const qualityAvailable = quality.available_cells;
  if (typeof qualityTotal !== 'number' || !Number.isInteger(qualityTotal) || qualityTotal !== totalCells) return fail();
  if (typeof qualityMissing !== 'number' || !Number.isInteger(qualityMissing) || qualityMissing !== missingCells) return fail();
  if (typeof qualityAvailable !== 'number' || !Number.isInteger(qualityAvailable) || qualityAvailable !== totalCells - missingCells) return fail();

  const limitations = data.limitations;
  if (!Array.isArray(limitations) || !limitations.every(item => typeof item === 'string')) return fail();

  // 可选来源全快照期间提示：仅 partial/stale 可携带；ok 同时带警告属矛盾回执。
  let sourcePeriodIssues: FinancialResearchSourcePeriodIssues | undefined;
  if (data.source_period_issues !== undefined) {
    if (status !== 'partial' && status !== 'stale') return fail();
    const normalizedIssues = normalizeSourcePeriodIssues(data.source_period_issues);
    if (!normalizedIssues) return fail();
    sourcePeriodIssues = normalizedIssues;
  }

  return {
    ok: true,
    message: '',
    receipt: {
      status,
      ticker: symbol,
      read_only: true,
      llm_calls: false,
      task_started: false,
      cache_may_update: true,
      source: FINANCIAL_RESEARCH_SOURCE,
      retrieved_at: retrievedAt,
      prepared_at: value.prepared_at as string,
      source_dataset_hash: value.source_dataset_hash,
      selection_hash: value.selection_hash,
      selection,
      data: {
        ticker: symbol,
        company_symbol: companySymbol,
        instrument_type: data.instrument_type,
        applicability: data.applicability,
        amount_currency: amountCurrency,
        quote_currency: quoteCurrency,
        issuer_reporting_currency: null,
        fx_rate: null,
        fx_conversion_verified: false,
        source_url: expectedUrl,
        metrics,
        periods: {FY: fy, FQ: fq},
        limitations: limitations.filter((item): item is string => typeof item === 'string'),
        eligibility: {point_in_time: false, valuation: false},
        ...(sourcePeriodIssues ? {source_period_issues: sourcePeriodIssues} : {}),
        quality: {
          scope: 'selected_rows_only',
          available_cells: qualityAvailable,
          total_cells: qualityTotal,
          missing_cells: qualityMissing,
        },
      },
    },
  };
}
