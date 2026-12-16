import {useEffect, useRef, useState} from 'react';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_METRIC_SCAN, SOFT_SHIFT_COPY_AMOUNT} from './SoftPathExits';
import {api} from '../lib/api';
import './financialReference.css';
import PathCtas from './PathCtas';
import {
  FINANCIAL_RESEARCH_FQ_ROWS,
  FINANCIAL_RESEARCH_FY_ROWS,
  FINANCIAL_RESEARCH_METRICS,
  financialResearchMessage,
  formatFinancialResearchAmount,
  validateFinancialResearchReceipt,
  type FinancialResearchData,
  type FinancialResearchPeriod,
  type FinancialResearchPeriodKind,
  type FinancialResearchReceipt,
} from '../lib/financialResearchPreview';

const STATUS_LABELS: Record<string, string> = {
  ok: 'ok · 参考可读',
  partial: 'partial · 部分参考可读',
  stale: 'stale · 参考可读（陈）',
  unavailable: 'unavailable · 无可用数据',
  not_applicable: 'not_applicable · 不适用公司财务',
};

const BEIJING = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});

function formatTime(value: string | null | undefined): string {
  if (!value) return '—';
  const stamp = Date.parse(value);
  if (!Number.isFinite(stamp)) return '—';
  return BEIJING.format(new Date(stamp)) + '（北京）';
}

function TimeValue({value}: {value: string | null | undefined}) {
  if (!value) return <span>—</span>;
  return <time dateTime={value}>{formatTime(value)}</time>;
}

type Phase =
  | {status: 'idle'}
  | {status: 'loading'}
  | {status: 'error'; message: string; symbol: string}
  | {status: 'ready'; receipt: FinancialResearchReceipt; symbol: string};

function PeriodTable({
  symbol,
  kind,
  period,
  data,
}: {
  symbol: string;
  kind: FinancialResearchPeriodKind;
  period: FinancialResearchPeriod;
  data: FinancialResearchData;
}) {
  const limit = kind === 'FY' ? FINANCIAL_RESEARCH_FY_ROWS : FINANCIAL_RESEARCH_FQ_ROWS;
  return (
    <div className="fin-reference-scroll" role="region" aria-label={`${symbol} ${kind} 财务参考明细`} tabIndex={0}>
      <table className="fin-reference-table">
        <caption>
          {kind} 财务参考：{period.rows.length} 列（最多 {limit} 列）。金额为供应商原值，未缩放、未换汇、未计算比率；
          锚点不是已核验的期间结束日。
        </caption>
        <thead>
          <tr>
            <th scope="col" style={{position:'sticky',left:0,zIndex:3,opacity:1,background:'#0f1722',textAlign:'left',width:140,minWidth:120,maxWidth:140,whiteSpace:'normal'}}>指标</th>
            {period.rows.map(row => (
              <th key={row.source_period_anchor} scope="col" className="fin-reference-anchor">
                {row.provider_period_label}
                <small>{row.source_period_anchor}</small>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.metrics.map(metric => (
            <tr key={metric.id}>
              <th scope="row" style={{position:'sticky',left:0,zIndex:1,background:'#0f1722',width:140,minWidth:120,maxWidth:140,whiteSpace:'normal'}} title={SOFT_SHIFT_COPY_METRIC_SCAN} onClick={async(e)=>{if(!e.shiftKey)return;const bits=period.rows.map((row:any)=>`${row.provider_period_label} ${formatFinancialResearchAmount(row.values[metric.id])}`).join(' · ');try{await navigator.clipboard.writeText(`${metric.label} · ${bits}`)}catch{}}}>{metric.label}</th>
              {period.rows.map(row => (
                <td key={row.source_period_anchor} className="fin-reference-amount" title={SOFT_SHIFT_COPY_AMOUNT} onClick={async(e)=>{if(!e.shiftKey)return;const v=formatFinancialResearchAmount(row.values[metric.id]);const line=`${metric.label} · ${row.provider_period_label} · ${v}`;try{await navigator.clipboard.writeText(line)}catch{}}}>
                  {formatFinancialResearchAmount(row.values[metric.id])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReceiptView({
  receipt,
  symbol,
  tab,
  onTab,
}: {
  receipt: FinancialResearchReceipt;
  symbol: string;
  tab: FinancialResearchPeriodKind;
  onTab: (kind: FinancialResearchPeriodKind) => void;
}) {
  const data = receipt.data;
  const statusLabel = STATUS_LABELS[receipt.status] || receipt.status;
  const kinds = data
    ? (['FY', 'FQ'] as const).filter(kind => data.periods[kind].rows.length > 0)
    : [];
  const active = kinds.includes(tab) ? tab : kinds[0] || 'FY';
  const period = data && kinds.length > 0 ? data.periods[active] : null;
  const selection = receipt.selection;
  return (
    <>
      <p className="fin-reference-meta" role="status">
        <span>状态：{statusLabel}</span>
        <span>{receipt.status==='not_applicable'?'本次未读取公司财务源':<>来源：<span>{receipt.source}</span></>}</span>
        {' '}<PathCtas hideChart chartPrimary="overview" />
      </p>
      <p className="fin-reference-meta">
        <span>
          源数据抓取时间：<TimeValue value={receipt.retrieved_at} />
        </span>
        <span>
          本次准备时间：<TimeValue value={receipt.prepared_at} />
        </span>
      </p>
      {receipt.status === 'stale' ? (
        <p className="fin-reference-error" role="alert">
          该回执为显式陈数据（stale），保留原抓取时间，不能当作最新或实时数据。
         {' '}<PathCtas hideChart chartPrimary="overview" /></p>
      ) : null}
      {receipt.status === 'unavailable' ? (
        <p className="fin-reference-error" role="alert">
          {financialResearchMessage(receipt.code || 'unavailable')}
          {' '}<PathCtas hideChart chartPrimary="overview" />
        </p>
      ) : null}
      {receipt.status === 'not_applicable' ? (
        <div className="fin-reference-etf">
          <p>不适用公司财务：该标的为 ETF/基金，本次未代查底层公司。{' '}<PathCtas hideChart extras={['trends']} /></p>
          <p>基金持仓、费用与跟踪风险需要另外核对。</p>
        </div>
      ) : null}
      {data && receipt.status !== 'not_applicable' ? (
        <>
          <dl className="fin-reference-currencies">
            <div>
              <dt>金额币种</dt>
              <dd>{data.amount_currency ?? '—'}</dd>
            </div>
            <div>
              <dt>报价币种</dt>
              <dd>{data.quote_currency ?? '—'}</dd>
            </div>
            <div>
              <dt>发行人报告币种</dt>
              <dd>—</dd>
            </div>
            <div>
              <dt>汇率（FX）</dt>
              <dd>—</dd>
            </div>
          </dl>
          <p className="fin-reference-note">
            三种币种分别记录；发行人报告币种与汇率未提供时显示 —，不补 USD、不换汇。
          </p>
          {kinds.length > 0 ? (
            <>
              <div className="fin-reference-controls">
                <div className="fin-reference-group" role="group" aria-label="财务期间类型">
                  {kinds.map(kind => (
                    <button
                      key={kind}
                      type="button"
                      aria-pressed={active === kind}
                      className={active === kind ? 'active' : ''}
                      title={kind==='FY'?'切换年度财务参考 FY':'切换季度财务参考 FQ'}
                      onClick={() => onTab(kind)}
                    >
                      {kind==='FY'?'年度参考 FY':'季度参考 FQ'}
                    </button>
                  ))}
                </div>
              </div>
              <p className="fin-reference-note">
                本次行数 / 来源行数：FY {selection?.FY.selected_row_count ?? 0} / {selection?.FY.source_row_count ?? 0}；FQ{' '}
                {selection?.FQ.selected_row_count ?? 0} / {selection?.FQ.source_row_count ?? 0}。只显示已返回的期间列，不补列、不换序。
              </p>
              {period ? <PeriodTable symbol={symbol} kind={active} period={period} data={data} /> : null}
            </>
          ) : (
            <p className="fin-reference-note">本次未返回可显示的期间行。{' '}<PathCtas hideChart chartPrimary="overview" /></p>
          )}
        </>
      ) : null}
      {data?.quality ? (
        <p className="fin-reference-note">
          本次选段质量：可用 {data.quality.available_cells} 格 / 共 {data.quality.total_cells} 格，缺失{' '}
          {data.quality.missing_cells} 格；0 是真实值，不计为缺失。
        </p>
      ) : null}
      {data?.source_period_issues ? (
        <div className="fin-reference-note">
          <p>
            <strong>来源全快照期间提示：</strong>
            该提示范围为来源全快照，可能包含未选入本次表格的历史期间；原值保留，期间归属需核对。
            它不是本次选段的格数或全部行问题。
          </p>
          <ul>
            {data.source_period_issues.issues.map((issue, index) => (
              <li key={issue.period + '-' + issue.code + '-' + index}>{issue.message}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {selection ? (
        <details className="fin-reference-issues">
          <summary title="展开或收起「数据指纹与选段范围」">数据指纹与选段范围</summary>
          <p className="fin-reference-note">
            source_dataset_hash：<code>{receipt.source_dataset_hash || '—'}</code>
          </p>
          <p className="fin-reference-note">
            selection_hash：<code>{receipt.selection_hash || '—'}</code>
          </p>
          <p className="fin-reference-note">
            年度选段最多 {selection.FY.row_limit} 个期间，季度选段最多 {selection.FQ.row_limit} 个期间。
          </p>
          <p className="fin-reference-note">指纹用于追踪本次选段版本，不是原始申报认证。</p>
        </details>
      ) : null}
      {data?.source_url ? (
        <p className="fin-reference-note">
          来源链接：
          <a href={data.source_url} target="_blank" rel="noreferrer noopener">
            {data.source_url}
          </a>
        </p>
      ) : null}
      <ul className="fin-reference-limits">
        <li>供应商标准化参考；FY/FQ 标签与锚点不是已核验的发行人结束或披露日期。</li>
        <li>非完整原始申报，不能用于 DCF、估值或 Point-in-Time 回测。</li>
        <li>本次核对不启动研究。数据刷新后可能变化，报告以研究任务保存的证据为准。</li>
      </ul>
    </>
  );
}

/**
 * 免费财务证据核对入口：只有显式点击才发起一次只读 GET。
 * 不轮询、不重试、不提交研究；回执先绑定当前股票再校验。
 */
export default function FinancialResearchPreview({
  symbol,
  researchProfile = 'financial',
}: {
  symbol: string;
  researchProfile?: string;
}) {
  const enabled = researchProfile === 'financial';
  const [phase, setPhase] = useState<Phase>({status: 'idle'});
  const [tab, setTab] = useState<FinancialResearchPeriodKind>('FY');
  const controllerRef = useRef<AbortController | null>(null);
  const requestRef = useRef(0);
  const symbolRef = useRef(symbol);
  const busyRef = useRef(false);

  useEffect(() => {
    symbolRef.current = symbol;
    requestRef.current += 1;
    controllerRef.current?.abort();
    controllerRef.current = null;
    busyRef.current = false;
    setPhase({status: 'idle'});
    setTab('FY');
    return () => {
      requestRef.current += 1;
      controllerRef.current?.abort();
      controllerRef.current = null;
      busyRef.current = false;
    };
  }, [symbol,researchProfile]);

  const busy = phase.status === 'loading';

  function read() {
    if (!enabled || busyRef.current) return;
    const requestSymbol = symbol;
    const requestId = requestRef.current + 1;
    requestRef.current = requestId;
    const controller = new AbortController();
    controllerRef.current = controller;
    busyRef.current = true;
    setPhase({status: 'loading'});
    api(
      '/research-financial-context/' + encodeURIComponent(requestSymbol),
      undefined,
      'GET',
      {signal: controller.signal, timeout: 10000},
    )
      .then((raw: unknown) => {
        if (requestRef.current !== requestId || symbolRef.current !== requestSymbol || controller.signal.aborted) return;
        const result = validateFinancialResearchReceipt(raw, requestSymbol);
        if (requestRef.current !== requestId || symbolRef.current !== requestSymbol) return;
        if (result.ok && result.receipt) setPhase({status: 'ready', receipt: result.receipt, symbol: requestSymbol});
        else setPhase({status: 'error', message: result.message, symbol: requestSymbol});
      })
      .catch(() => {
        if (requestRef.current !== requestId || symbolRef.current !== requestSymbol || controller.signal.aborted) return;
        setPhase({status: 'error', message: financialResearchMessage('unavailable'), symbol: requestSymbol});
      })
      .finally(() => {
        if (controllerRef.current === controller) {
          controllerRef.current = null;
          busyRef.current = false;
        }
      });
  }

  const receipt = enabled && phase.status === 'ready' && phase.symbol === symbol ? phase.receipt : null;
  if(!enabled)return null;

  return (
    <section className="fin-reference" aria-label="免费财务参考核对">
      <div className="fin-reference-head">
        <h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`免费财务参考核对 ${symbol}`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`免费财务参考核对 ${symbol}`)}catch{}}}}>
          免费财务参考核对
          <span className="fin-reference-symbol">{symbol}</span>
        </span></h3>
        <span className="fin-reference-badge">本地校验 · 不调用模型</span>
      </div>
      <p className="fin-reference-note">核对当前可用的研究选段；可能更新本机缓存，不启动模型或研究任务。</p>
      <div className="fin-reference-controls">
        <button type="button" title="核对财务参考（不调用模型）" className="fin-reference-more" onClick={read} disabled={busy || !enabled}>
          {busy ? '正在核对财务参考…' : '核对财务参考（不调用模型）'}
        </button>
      </div>
      {phase.status === 'loading' ? (
        <p className="fin-reference-note" role="status">
          正在核对财务参考… <PathCtas hideChart chartPrimary="overview" /></p>
      ) : null}
      {phase.status === 'error' && phase.symbol === symbol ? (
        <p className="fin-reference-error" role="alert">
          {phase.message}{' '} <PathCtas hideChart chartPrimary="overview" />
        </p>
      ) : null}
      {receipt ? <ReceiptView receipt={receipt} symbol={symbol} tab={tab} onTab={setTab} /> : null}
    </section>
  );
}
