import { useCallback, useEffect, useRef, useState } from 'react';
import { api, refreshApiPrefix } from '../lib/api';
import './pageOutlook.css';
import LLMBudget from './LLMBudget';

const names: Record<string,string> = {
  quote:'个股报价',daily:'日线',intraday:'分时',benchmark:'对照基准',relative:'相对强弱',
  events:'公司事件',calendar:'日历',sentiment:'标题情绪',macro:'宏观环境',breadth:'市场宽度',
  sector:'板块',index:'指数',pulse:'波动与信用',strategy:'策略复盘',
};

function beijing(value?: string) {
  if (!value || !Number.isFinite(Date.parse(value))) return '—';
  return new Date(value).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai',hour12:false});
}

export type EvidenceKind =
  | 'quote'
  | 'daily'
  | 'intraday'
  | 'benchmark'
  | 'relative'
  | 'events'
  | 'calendar'
  | 'sentiment'
  | 'macro'
  | 'breadth'
  | 'sector'
  | 'index'
  | 'pulse'
  | 'strategy';

export type EvidenceValue = number | string | null;

export type Evidence = {
  id: string;
  kind: EvidenceKind | string;
  symbol?: string | null;
  status: string;
  source?: string | null;
  timestamp?: string | null;
  retrieved_at?: string | null;
  values: Record<string, EvidenceValue>;
};

export type OutlookReadiness = {
  reason: string;
  allowed: boolean;
  message: string;
};

export type PageOutlookProps = {
  ticker: string;
  benchmark: string;
  rows: Evidence[];
  readiness: OutlookReadiness;
  localTone: string;
};

type SessionView = {
  direction: string;
  confidence: string;
  summary: string;
  drivers: string[];
  counterEvidence: string[];
};

type OutlookView = {
  ticker: string;
  evidenceIds: string[];
  nextSession: SessionView;
  next3to5: SessionView;
  triggers: string[];
  invalidation: string[];
  risks: string[];
  gaps: string[];
  sessionNote: string;
};

type RemovedRow = { id: string; kind: string; reason: string };

type FilteredInfo = {
  total: number;
  kept: number;
  removed: RemovedRow[];
  missingKinds: string[];
};

type OutlookResponse = {
  model: string;
  ticker: string;
  benchmark: string;
  generatedAt: string;
  filtered: FilteredInfo;
  outlook: OutlookView;
};

type Snapshot = {
  ticker: string;
  benchmark: string;
  rows: Evidence[];
  capturedAt: string;
};

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function normalizeSession(raw: unknown): SessionView {
  const record = asRecord(raw) ?? {};
  return {
    direction: asString(record.direction, '证据不足'),
    confidence: asString(record.confidence, '低'),
    summary: asString(record.summary),
    drivers: asStringArray(record.drivers),
    counterEvidence: asStringArray(record.counter_evidence),
  };
}

function normalizeResponse(raw: unknown): OutlookResponse | null {
  const record = asRecord(raw);
  if (!record) return null;
  const outlook = asRecord(record.outlook);
  if (!outlook) return null;
  const filtered = asRecord(record.filtered) ?? {};
  const removedRaw = Array.isArray(filtered.removed) ? filtered.removed : [];

  return {
    model: asString(record.model),
    ticker: asString(record.ticker),
    benchmark: asString(record.benchmark),
    generatedAt: asString(record.generated_at),
    filtered: {
      total: asNumber(filtered.total),
      kept: asNumber(filtered.kept),
      removed: removedRaw.map((item) => {
        const row = asRecord(item) ?? {};
        return {
          id: asString(row.id),
          kind: asString(row.kind),
          reason: asString(row.reason),
        };
      }),
      missingKinds: asStringArray(filtered.missing_kinds),
    },
    outlook: {
      ticker: asString(outlook.ticker),
      evidenceIds: asStringArray(outlook.evidence_ids),
      nextSession: normalizeSession(outlook.next_session),
      next3to5: normalizeSession(outlook.next_3_5_sessions),
      triggers: asStringArray(outlook.observation_triggers),
      invalidation: asStringArray(outlook.invalidation_conditions),
      risks: asStringArray(outlook.risks),
      gaps: asStringArray(outlook.gaps),
      sessionNote: asString(outlook.session_note),
    },
  };
}

function cloneRows(rows: Evidence[]): Evidence[] {
  return rows.map((row) => ({ ...row, values: { ...row.values } }));
}

function directionClass(direction: string): string {
  switch (direction) {
    case '偏强':
      return 'strong';
    case '偏弱':
      return 'weak';
    case '震荡':
      return 'range';
    default:
      return 'unknown';
  }
}

function SectionList({ items }: { items: string[] }) {
  if (items.length === 0) return <p className="po-muted">—</p>;
  return (
    <ul className="po-list">
      {items.map((item, index) => (
        <li key={`${index}-${item}`}>{item}</li>
      ))}
    </ul>
  );
}

function Section({ title, items }: { title: string; items: string[] }) {
  return (
    <section className="po-section">
      <h4 className="po-section-title">{title}</h4>
      <SectionList items={items} />
    </section>
  );
}

function SessionBlock({ title, view }: { title: string; view: SessionView }) {
  return (
    <section className="po-section">
      <div className="po-session-head">
        <h4 className="po-section-title">{title}</h4>
        <span className={`po-direction po-direction-${directionClass(view.direction)}`}>{view.direction}</span>
        <span className="po-chip">置信度 {view.confidence}</span>
      </div>
      <p className="po-summary-text">{view.summary || '—'}</p>
      <h5 className="po-subtitle">驱动</h5>
      <SectionList items={view.drivers} />
      <h5 className="po-subtitle">反证</h5>
      <SectionList items={view.counterEvidence} />
    </section>
  );
}

export default function PageOutlook({ ticker, benchmark, rows, readiness, localTone }: PageOutlookProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<OutlookResponse | null>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [openEvidence, setOpenEvidence] = useState<string | null>(null);

  const budgetBox = useRef<HTMLDivElement>(null);
  const showBudget = () => {
    const sheet = budgetBox.current?.querySelector('details');
    if (!sheet) return;
    sheet.open = true;
    sheet.querySelector('summary')?.focus({preventScroll:true});
    sheet.scrollIntoView({block:'nearest'});
  };
  const abortRef = useRef<AbortController | null>(null);
  const seqRef = useRef(0);
  const loadingRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, []);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    seqRef.current += 1;
    loadingRef.current = false;
    setLoading(false);
    setResult(null);
    setSnapshot(null);
    setError(null);
    setNotice(null);
    setOpenEvidence(null);
  }, [ticker, benchmark]);

  const submit = useCallback(async () => {
    if (loadingRef.current || !readiness.allowed || !ticker || rows.length === 0) return;

    const seq = seqRef.current + 1;
    seqRef.current = seq;
    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;
    loadingRef.current = true;
    setLoading(true);
    setError(null);
    setNotice(null);
    setResult(null);
    setOpenEvidence(null);

    const capturedAt = new Date().toISOString();
    const snapshotRows = cloneRows(rows);
    setSnapshot({ ticker, benchmark, rows: snapshotRows, capturedAt });

    try {
      const raw: unknown = await api('/page-outlook', { ticker, benchmark, rows: snapshotRows }, 'POST', {
        signal: controller.signal,
        timeout: 90000,
      });
      if (!mountedRef.current || seq !== seqRef.current || controller.signal.aborted) return;

      const normalized = normalizeResponse(raw);
      if (!normalized || normalized.ticker !== ticker || normalized.benchmark !== benchmark ||
          normalized.outlook.ticker !== ticker || !normalized.outlook.evidenceIds.length ||
          normalized.outlook.evidenceIds.some(id => !snapshotRows.some(row => row.id === id && usable(row)))) {
        setError('Pro 结果校验失败，未采用。');
        return;
      }
      setResult(normalized);

    } catch (err: unknown) {
      if (!mountedRef.current || seq !== seqRef.current) return;
      const name =
        typeof err === 'object' && err !== null && 'name' in err
          ? String((err as { name?: unknown }).name)
          : '';
      if (name === 'AbortError' || controller.signal.aborted) {
        setNotice('已取消，费用以账单为准。');
        return;
      }
      const status = (err as {status?: number})?.status;
      const detail = err instanceof Error ? err.message : '';
      const message = status === 429 ? '已有研判在进行' :
        status === 402 ? '费用限制' : status === 422 ? '证据不足' :
        status === 504 || detail.includes('超时') ? '请求超时' :
        status === 502 ? '模型未返回有效结果' : '服务连接异常';
      setError('Pro 研判失败：' + message);
    } finally {
      if (mountedRef.current && seq === seqRef.current) {
        loadingRef.current = false;
        setLoading(false);
        abortRef.current = null;
        refreshApiPrefix('/llm-budget');
      }
    }
  }, [benchmark, readiness.allowed, rows, ticker]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    seqRef.current += 1;
    loadingRef.current = false;
    setLoading(false);
    setNotice('已取消，费用以账单为准。');
    refreshApiPrefix('/llm-budget');
  }, []);

  const usable = (r: Evidence) => r.status === 'ok' || r.status === 'delayed';
  const valid = rows.filter(usable);
  const review = readiness.reason === 'review';
  const feeAction = review || ['paused','unset','exhausted'].includes(readiness.reason);
  const blocked = !readiness.allowed ? ({
    review: '费用待核对，Pro 已暂停', paused: '日额已暂停', unset: '未设置日额',
    exhausted: '今日额度不足', loading: '核对额度中…',
  } as Record<string,string>)[readiness.reason] || '费用状态暂不可用'
    : !ticker || !valid.some(r => r.kind === 'quote' && typeof r.values.price === 'number' && r.values.price > 0)
      ? '等待有效报价' : !valid.some(r => r.kind !== 'quote') ? '等待更多证据' : null;
  const forecast = result?.outlook;

  return (
    <div className="po-root" id="page-outlook">
      <div className="po-top">
        <div className="po-status" role="status" aria-atomic="true">
          <b>{ticker}</b>
          {loading ? <strong className="po-wait">DeepSeek Pro 正在研判…</strong>
            : forecast ? <>
              <span>下一交易日 <strong className={'po-direction-' + directionClass(forecast.nextSession.direction)}>{forecast.nextSession.direction}</strong></span>
              <span>3–5 日 <strong className={'po-direction-' + directionClass(forecast.next3to5.direction)}>{forecast.next3to5.direction}</strong></span>
              <small>Pro · {beijing(result.generatedAt)} 北京时间</small>
            </> : <span>本地规则 <strong>{localTone}</strong></span>}
        </div>
        <div className="po-controls">
          {!loading && (error || notice || blocked) && (
            <span role={error ? 'alert' : 'status'} className="po-reason">
              {error || notice}{(error || notice) && blocked ? ' · ' : ''}{blocked}
            </span>
          )}
          {loading ? <button type="button" className="po-button po-button-ghost" onClick={cancel}>取消</button>
            : feeAction ? <button type="button" className="po-button" onClick={showBudget}>{review ? '核对费用' : '设置日额'}</button>
            : !blocked ? <button type="button" className="po-button" onClick={submit}
                title="发送有效证据到 DeepSeek Pro，按 API 用量计费">
                {forecast ? '重新研判' : '生成研判'} · Pro（计费）
              </button> : null}
        </div>
      </div>
      <div className="po-options">
        {result ? (
          <details key={result.generatedAt} className="po-result">
            <summary>判断依据</summary>
          <div className="po-meta">
            <span>
              {result.ticker} / {result.benchmark}
            </span>
            <span>模型：{result.model}</span>
            <span>快照 {beijing(snapshot?.capturedAt)} · 生成 {beijing(result.generatedAt)}（北京时间，不随行情刷新）</span>
          </div>

          {result.outlook.sessionNote ? (
            <section className="po-section">
              <h4 className="po-section-title">时段与延迟</h4>
              <p className="po-summary-text">{result.outlook.sessionNote}</p>
            </section>
          ) : null}

          <SessionBlock title="下一交易日" view={result.outlook.nextSession} />
          <SessionBlock title="未来 3–5 个交易日" view={result.outlook.next3to5} />
          <Section title="观察触发" items={result.outlook.triggers} />
          <Section title="失效条件" items={result.outlook.invalidation} />
          <Section title="风险" items={result.outlook.risks} />
          <Section title="缺口" items={result.outlook.gaps} />

          <details className="po-filtered">
            <summary className="po-summary">
              本次证据覆盖（采用 {result.filtered.kept}/{result.filtered.total}）
            </summary>
            <p className="po-muted">缺失种类：{result.filtered.missingKinds.map(k => names[k] || k).join('、') || '无'}</p>
            {result.filtered.removed.length > 0 ? (
              <ul className="po-list">
                {result.filtered.removed.map((row) => (
                  <li key={`${row.id}-${row.reason}`}>
                    <code>{row.id}</code> · {row.kind || '未知'} · {row.reason}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="po-muted">没有剔除记录。</p>
            )}
          </details>

          <div className="po-evidence">
            <h4 className="po-section-title">证据引用</h4>
            {result.outlook.evidenceIds.length === 0 ? (
              <p className="po-muted">无证据引用。</p>
            ) : (
              result.outlook.evidenceIds.map((id) => {
                const evidence = snapshot?.rows.find((row) => row.id === id);
                const open = openEvidence === id;
                return (
                  <div className="po-evidence-item" key={id}>
                    <button
                      type="button"
                      className="po-evidence-toggle"
                      onClick={() => setOpenEvidence(open ? null : id)}
                      aria-expanded={open}
                    >
                      <code>{id}</code> <span>{open ? '收起' : '核对提交快照'}</span>
                    </button>
                    {open ? (
                      evidence ? (
                        <pre className="po-pre">{JSON.stringify(evidence, null, 2)}</pre>
                      ) : (
                        <p className="po-muted">提交快照中未找到该证据。</p>
                      )
                    ) : null}
                  </div>
                );
              })
            )}
          </div>
          </details>
        ) : null}
      <details className="po-snapshot">
        <summary className="po-summary">证据 {valid.length}/{rows.length}</summary>
        <div className="po-rows">
          {rows.length === 0 ? (
            <p className="po-muted">暂无证据。</p>
          ) : (
            rows.map((row) => (
              <div className="po-row" key={row.id}>
                <div className="po-row-head">
                  <code>{row.id}</code>
                  <span className="po-chip">{names[row.kind] || row.kind}</span>
                  {row.symbol ? <span className="po-chip">{row.symbol}</span> : null}
                  <span className="po-chip">{usable(row) ? '可用' : '排除 · ' + row.status}</span>
                  <span>{row.source || '来源未标注'} · 源时间 {row.timestamp || '—'} · 获取 {row.retrieved_at || '—'}</span>
                </div>
                <pre className="po-pre">{JSON.stringify(row.values, null, 2)}</pre>
              </div>
            ))
          )}
        </div>
      </details>

        <div className="po-budget" ref={budgetBox}><LLMBudget /></div>
      </div>
    </div>
  );
}
