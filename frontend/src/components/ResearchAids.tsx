import {useMemo, useState, type MouseEvent, type ReactNode} from 'react';
import {SOFT_SHIFT_COPY_PLAIN, SOFT_SHIFT_COPY_TITLE_PLAIN} from './SoftPathExits';
import {dateTime, useApi} from '../lib/api';
import InfoHint from './InfoHint';
import PathCtas from './PathCtas';

type Props = {symbol: string; symbols?: string[]};

/** 本地镜像：与 /api/* research-aids 信封内 data 字段对齐；缺字段保持 unavailable。 */
type PulseSummary = {
  up?: number | null;
  down?: number | null;
  flat?: number | null;
  missing_quotes?: number | null;
  count?: number | null;
};
type PulseData = {summary?: PulseSummary; gainers?: Array<{ticker?: string; change_pct?: number | null}>; advisory?: boolean};
type RegimeData = {regime?: string; confidence?: number | null; status?: string; reasons?: string[]; advisory?: boolean};
type BreadthCounts = {
  total?: number | null;
  up?: number | null;
  down?: number | null;
  flat?: number | null;
  missing?: number | null;
  quoted?: number | null;
};
type BreadthData = {
  tone?: string;
  breadth_ratio?: number | null;
  advance_decline?: number | null;
  counts?: BreadthCounts;
  scope?: string;
  status?: string;
  reason?: string;
  note?: string;
  advisory?: boolean;
};
type RiskData = {
  recommendation?: string;
  data_quality?: string;
  rules_triggered?: Array<{rule?: string; detail?: string}>;
  advisory?: boolean;
  enforces_orders?: boolean;
};
type PostmortemData = {
  action?: string;
  status?: string;
  hold_reasons?: string[];
  evidence_gaps?: string[];
  reason?: string;
  advisory?: boolean;
};
type VolData = {
  status?: string;
  recommendation?: string;
  data_quality?: string;
  rules_triggered?: Array<{rule?: string; detail?: string}>;
  size_fraction?: number | null;
  size_pct?: number | null;
  realized_vol?: number | null;
  vol_source?: string;
  reason?: string;
  note?: string;
  advisory?: boolean;
  enforces_orders?: boolean;
};
type QualityReport = {ok?: boolean; finding_count?: number; findings?: Array<{code?: string; severity?: string; message?: string}>; note?: string; advisory?: boolean};
type QualityData = {symbol?: string | null; report?: QualityReport; subject_status?: string | null};
type HealthSource = {
  id?: string;
  status?: string;
  last_success?: string | null;
  last_attempt?: string | null;
  message?: string | null;
  retry_remaining_seconds?: number | null;
};
type HealthData = {
  sources?: HealthSource[];
  cooling_count?: number | null;
  unavailable_count?: number | null;
  note?: string;
  configured?: Record<string, boolean>;
  read_only?: boolean;
};

function copyLine(e: MouseEvent, line: string) {
  if (!e.shiftKey) return;
  e.preventDefault();
  void navigator.clipboard?.writeText(line);
}

function numOrDash(value: number | null | undefined) {
  return typeof value === 'number' && Number.isFinite(value) ? value : '—';
}

function Block({title, hint, children}: {title: string; hint: string; children: ReactNode}) {
  return (
    <article className="panel" style={{marginBottom: 12}}>
      <div className="panel-title">
        <h3 style={{display: 'flex', alignItems: 'center', gap: 6, margin: 0, fontSize: 14}}>
          <span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(String(title||''))}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(String(title||''))}catch{}}}}>{title}</span>
          <InfoHint label={title + '说明'}>{hint}</InfoHint>
        </h3>
      </div>
      {children}
    </article>
  );
}

function FailNote({label, error}: {label: string; error: string}) {
  // 字面量「回判断」须紧跟各失败文案，供静态检查匹配
  return (
    <p role="alert">
      {label}：{error}<PathCtas hideChart chartPrimary="overview" />
    </p>
  );
}

function LoadingNote() {
  return (
    <p className="source-note">
      加载中…<PathCtas hideChart chartPrimary="overview" />
    </p>
  );
}

function UnavailableNote({text}: {text: string}) {
  return (
    <p className="source-note">
      {text}<PathCtas hideChart chartPrimary="overview" />
    </p>
  );
}

const RISK_LABEL: Record<string, string> = {
  TRADING_ALLOWED: '可继续研究（非下单许可）',
  COOLDOWN: '建议冷却（仅研究建议）',
  HALTED: '建议暂停扩仓研究（HALTED，不下单）',
};

const VOL_LABEL: Record<string, string> = {
  SIZE_OK: '仓位比例可接受（仅研究）',
  REDUCE: '建议降低名义仓位（仅研究）',
  UNAVAILABLE: '暂不可用',
};

function configuredLine(configured?: Record<string, boolean>) {
  if (!configured || !Object.keys(configured).length) return '配置键 —';
  const present = Object.entries(configured)
    .filter(([, ok]) => ok)
    .map(([k]) => k);
  const missing = Object.entries(configured)
    .filter(([, ok]) => !ok)
    .map(([k]) => k);
  return `已配置 ${present.length ? present.join(',') : '无'} · 未配置 ${missing.length ? missing.join(',') : '无'}（存在≠授权）`;
}

export default function ResearchAids({symbol, symbols = []}: Props) {
  const [open, setOpen] = useState(false);
  const pulseQuery = useMemo(() => {
    const list = [...new Set([...(symbols || []), symbol].filter(Boolean))].slice(0, 20);
    return open ? '/watchlist-pulse?symbols=' + encodeURIComponent(list.join(',')) + '&include_news=false' : null;
  }, [open, symbol, symbols]);
  const qualityQuery = useMemo(
    () => (open && symbol ? '/research-quality?symbol=' + encodeURIComponent(symbol) : open ? '/research-quality' : null),
    [open, symbol],
  );

  const pulse = useApi(pulseQuery, 60000);
  const regime = useApi(open ? '/macro-regime' : null, 60000);
  const breadth = useApi(open ? '/market-breadth' : null, 60000);
  const risk = useApi(open && symbol ? '/risk-circuit?symbol=' + encodeURIComponent(symbol) : null, 60000);
  const postmortem = useApi(open && symbol ? '/signals/' + encodeURIComponent(symbol) + '/postmortem' : null, 60000);
  const vol = useApi(open && symbol ? '/vol-target/' + encodeURIComponent(symbol) : null, 60000);
  const health = useApi(open ? '/source-health' : null, 120000);
  const quality = useApi(qualityQuery, 60000);

  const pulseData = pulse.data?.data as PulseData | undefined;
  const regimeData = regime.data?.data as RegimeData | undefined;
  const breadthData = breadth.data?.data as BreadthData | undefined;
  const riskData = risk.data?.data as RiskData | undefined;
  const postData = postmortem.data?.data as PostmortemData | undefined;
  const volData = vol.data?.data as VolData | undefined;
  const healthData = health.data?.data as HealthData | undefined;
  const qualityData = quality.data?.data as QualityData | undefined;

  return (
    <div className="research-aids">
      <button
        type="button"
        className="dc-toggle"
        aria-expanded={open}
        title={SOFT_SHIFT_COPY_TITLE_PLAIN}
        onClick={async (e) => {
          if (e.shiftKey) {
            try {
              await navigator.clipboard.writeText('研究辅助（Pulse / Regime / 风险门禁）');
            } catch {}
            return;
          }
          setOpen(!open);
        }}
      >
        研究辅助（Pulse / Regime / 风险门禁）
      </button>
      {open && (
        <section aria-label="研究辅助面板">
          <p className="source-note">
            只读研究建议：不自动调用模型、不下单；宽度为来源样本而非全市场；HALTED / 仓位比例均为 advisory，不是下单指令。缺失保持「暂不可用」，不补造 0。
            <PathCtas hideChart chartPrimary="overview" />
          </p>

          <Block title="自选 Pulse" hint="聚合自选报价涨跌摘要，无 LLM。缺报价保持缺失，不补造 0。只读建议。">
            {pulse.error && <p role="alert">Pulse 读取失败：{pulse.error}<PathCtas hideChart chartPrimary="overview" /></p>}
            {pulseData ? (
              <>
                <p
                  title={SOFT_SHIFT_COPY_PLAIN}
                  onClick={(e) =>
                    copyLine(
                      e,
                      `Pulse 上涨 ${numOrDash(pulseData.summary?.up)} / 下跌 ${numOrDash(pulseData.summary?.down)} / 平盘 ${numOrDash(pulseData.summary?.flat)} / 缺失 ${numOrDash(pulseData.summary?.missing_quotes)}（共 ${numOrDash(pulseData.summary?.count)}）· advisory`,
                    )
                  }
                  style={{cursor: 'copy'}}
                >
                  上涨 {numOrDash(pulseData.summary?.up)} / 下跌 {numOrDash(pulseData.summary?.down)} / 平盘{' '}
                  {numOrDash(pulseData.summary?.flat)} / 缺失 {numOrDash(pulseData.summary?.missing_quotes)}（共{' '}
                  {numOrDash(pulseData.summary?.count)}）· 只读建议
                </p>
                <ul>
                  {(pulseData.gainers || []).slice(0, 3).map((row) => (
                    <li
                      key={'g' + row.ticker}
                      title={SOFT_SHIFT_COPY_PLAIN}
                      onClick={(e) =>
                        copyLine(e, `${row.ticker} ${row.change_pct == null ? '—' : row.change_pct.toFixed(2) + '%'}`)
                      }
                      style={{cursor: 'copy'}}
                    >
                      {row.ticker} {row.change_pct == null ? '—' : row.change_pct.toFixed(2) + '%'}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              !pulse.error && <p className="source-note">加载中…<PathCtas hideChart chartPrimary="overview" /></p>
            )}
          </Block>

          <Block title="宏观 Regime" hint="由 VIX 期限与收益率曲线合成的研究标签，不是交易信号。缺输入则为 unknown。">
            {regime.error && <FailNote label="Regime 读取失败" error={regime.error} />}
            {regimeData ? (
              <p
                title={SOFT_SHIFT_COPY_PLAIN}
                onClick={(e) =>
                  copyLine(
                    e,
                    `${regimeData.regime ?? '—'}（置信 ${numOrDash(regimeData.confidence)}）· ${regimeData.status ?? '—'} · ${(regimeData.reasons || []).join('；') || '—'} · advisory`,
                  )
                }
                style={{cursor: 'copy'}}
              >
                {regimeData.regime ?? '—'}（置信 {numOrDash(regimeData.confidence)}）· {regimeData.status ?? '—'} · 只读建议
                <br />
                {(regimeData.reasons || []).join('；') || '—'}
              </p>
            ) : (
              !regime.error && <LoadingNote />
            )}
          </Block>

          <Block title="样本宽度" hint="来自 market-dashboard 样本涨跌家数，受市值门槛过滤，不是全市场。样本 ≠ 全市场。">
            {breadth.error && <FailNote label="宽度读取失败" error={breadth.error} />}
            {breadthData ? (
              breadthData.status === 'unavailable' ? (
                <UnavailableNote text={breadthData.reason || '样本宽度暂不可用（不补造 0）'} />
              ) : (
                <p
                  title={SOFT_SHIFT_COPY_PLAIN}
                  onClick={(e) =>
                    copyLine(
                      e,
                      `${breadthData.tone ?? '—'} · 涨跌比 ${numOrDash(breadthData.breadth_ratio)} · AD ${numOrDash(breadthData.advance_decline)} · 样本涨 ${numOrDash(breadthData.counts?.up)} / 跌 ${numOrDash(breadthData.counts?.down)} / 平 ${numOrDash(breadthData.counts?.flat)}（quoted ${numOrDash(breadthData.counts?.quoted)} / total ${numOrDash(breadthData.counts?.total)}）· ${breadthData.scope || '样本非全市场'} · advisory`,
                    )
                  }
                  style={{cursor: 'copy'}}
                >
                  {breadthData.tone ?? '—'} · 涨跌比 {numOrDash(breadthData.breadth_ratio)} · AD{' '}
                  {numOrDash(breadthData.advance_decline)} · 只读建议
                  <br />
                  样本涨 {numOrDash(breadthData.counts?.up)} / 跌 {numOrDash(breadthData.counts?.down)} / 平{' '}
                  {numOrDash(breadthData.counts?.flat)}（quoted {numOrDash(breadthData.counts?.quoted)} / total{' '}
                  {numOrDash(breadthData.counts?.total)}）
                  <br />
                  <small>{breadthData.scope || '样本 ≠ 全市场'}</small>
                </p>
              )
            ) : (
              !breadth.error && <LoadingNote />
            )}
          </Block>

          <Block title={`风险门禁 · ${symbol || '—'}`} hint="基于已审核回测回撤的 advisory 建议。HALTED / COOLDOWN 不拦截任务、不下单。">
            {risk.error && <FailNote label="风险门禁失败" error={risk.error} />}
            {riskData ? (
              <p
                title={SOFT_SHIFT_COPY_PLAIN}
                onClick={(e) =>
                  copyLine(
                    e,
                    `${symbol} 风险门禁 ${riskData.recommendation ?? '—'} · 数据质量 ${riskData.data_quality ?? '—'} · ${(riskData.rules_triggered || []).map((r) => r.detail || r.rule).join('；') || '无触发规则'} · advisory 不下单`,
                  )
                }
                style={{cursor: 'copy'}}
              >
                {RISK_LABEL[riskData.recommendation || ''] || riskData.recommendation || '—'} · 数据质量{' '}
                {riskData.data_quality ?? '—'}
                <br />
                {(riskData.rules_triggered || []).map((r) => r.detail || r.rule).join('；') || '无触发规则'}
                <br />
                <small>advisory · 不执行下单 · enforces_orders={String(riskData.enforces_orders ?? false)}</small>
              </p>
            ) : (
              !risk.error && (symbol ? <LoadingNote /> : <UnavailableNote text="未选股票，风险门禁暂不可用" />)
            )}
          </Block>

          <Block title={`信号复盘 · ${symbol || '—'}`} hint="整理 HOLD 原因与证据缺口，不新增买卖判断。只读建议。">
            {postmortem.error && <FailNote label="复盘失败" error={postmortem.error} />}
            {postData ? (
              <p
                title={SOFT_SHIFT_COPY_PLAIN}
                onClick={(e) =>
                  copyLine(
                    e,
                    `${symbol} 复盘 动作 ${postData.action ?? '—'} · ${postData.status ?? '—'} · ${(postData.hold_reasons || []).slice(0, 4).join('；') || postData.reason || '—'} · 证据缺口 ${(postData.evidence_gaps || []).join('、') || '无'} · advisory`,
                  )
                }
                style={{cursor: 'copy'}}
              >
                动作 {postData.action ?? '—'} · {postData.status ?? '—'} · 只读建议
                <br />
                {(postData.hold_reasons || []).slice(0, 4).join('；') || postData.reason || '—'}
                <br />
                证据缺口：{(postData.evidence_gaps || []).length ? (postData.evidence_gaps || []).join('、') : '无独立缺口字段'}
              </p>
            ) : (
              !postmortem.error && (symbol ? <LoadingNote /> : <UnavailableNote text="未选股票，复盘暂不可用" />)
            )}
          </Block>

          <Block title={`Vol-target · ${symbol || '—'}`} hint="按目标波动换算建议仓位比例，仅研究用途；不是下单指令。缺数保持暂不可用。">
            {vol.error && <FailNote label="Vol-target 失败" error={vol.error} />}
            {volData ? (
              <p
                title={SOFT_SHIFT_COPY_PLAIN}
                onClick={(e) =>
                  copyLine(
                    e,
                    volData.status === 'ok'
                      ? `${symbol} Vol-target ${VOL_LABEL[volData.recommendation || ''] || volData.recommendation || '—'} · 仓位 ${numOrDash(volData.size_pct)}%（fraction ${numOrDash(volData.size_fraction)}）· 波动 ${numOrDash(volData.realized_vol)} · ${volData.vol_source || '—'} · 质量 ${volData.data_quality || '—'} · ${(volData.rules_triggered || []).map((r) => r.detail || r.rule).join('；') || '无触发规则'} · advisory 不下单`
                      : `${symbol} Vol-target ${volData.reason || '暂不可用'} · 质量 ${volData.data_quality || '—'} · advisory`,
                  )
                }
                style={{cursor: 'copy'}}
              >
                {volData.status === 'ok' ? (
                  <>
                    {VOL_LABEL[volData.recommendation || ''] || volData.recommendation || '—'} · 建议仓位{' '}
                    {numOrDash(volData.size_pct)}%（fraction {numOrDash(volData.size_fraction)}）
                    <br />
                    已实现波动 {numOrDash(volData.realized_vol)} · 来源 {volData.vol_source || '—'} · 数据质量{' '}
                    {volData.data_quality || '—'}
                    <br />
                    {(volData.rules_triggered || []).map((r) => r.detail || r.rule).join('；') || '无触发规则'}
                    <br />
                    <small>advisory · 不下单 · enforces_orders={String(volData.enforces_orders ?? false)}</small>
                  </>
                ) : (
                  <>
                    {volData.reason || '暂不可用'}
                    {volData.data_quality ? ` · 数据质量 ${volData.data_quality}` : ''}
                    <br />
                    {(volData.rules_triggered || []).map((r) => r.detail || r.rule).join('；') || null}
                  </>
                )}
              </p>
            ) : (
              !vol.error && (symbol ? <LoadingNote /> : <UnavailableNote text="未选股票，Vol-target 暂不可用" />)
            )}
          </Block>

          <Block title={`研究质量 · ${symbol || '报文壳'}`} hint="对信号载荷做量纲/时点 advisory 质检，不阻断任务。与 preflight quality_summary 分工不同。">
            {quality.error && <FailNote label="研究质量失败" error={quality.error} />}
            {qualityData?.report ? (
              <p
                title={SOFT_SHIFT_COPY_PLAIN}
                onClick={(e) =>
                  copyLine(
                    e,
                    `研究质量 findings ${numOrDash(qualityData.report?.finding_count)} · ok=${String(qualityData.report?.ok)} · subject ${qualityData.subject_status ?? '—'} · ${(qualityData.report?.findings || []).slice(0, 3).map((f) => f.message || f.code).join('；') || '无发现'} · advisory`,
                  )
                }
                style={{cursor: 'copy'}}
              >
                发现 {numOrDash(qualityData.report.finding_count)} 条 · {qualityData.report.ok ? '无 error 级' : '含 error 级'} ·
                标的状态 {qualityData.subject_status ?? '—'} · 只读建议
                <br />
                {(qualityData.report.findings || [])
                  .slice(0, 3)
                  .map((f) => `${f.severity || 'info'}: ${f.message || f.code || '—'}`)
                  .join('；') || '无发现'}
                <br />
                <small>{qualityData.report.note || '仅提示人工复核，不修改原数据。'}</small>
              </p>
            ) : (
              !quality.error && <LoadingNote />
            )}
          </Block>

          <Block title="源健康" hint="配置键存在性与来源冷却状态；区分最近成功（源时点）与最近尝试（检索）。不显示密钥。配置存在 ≠ 实时权限。">
            {health.error && <FailNote label="源健康失败" error={health.error} />}
            {healthData ? (
              <>
                <p
                  title={SOFT_SHIFT_COPY_PLAIN}
                  onClick={(e) =>
                    copyLine(
                      e,
                      `源健康 冷却中 ${numOrDash(healthData.cooling_count)} · 不可用 ${numOrDash(healthData.unavailable_count)} · 源条目 ${(healthData.sources || []).length} · read_only=${String(healthData.read_only ?? true)} · ${configuredLine(healthData.configured)} · advisory`,
                    )
                  }
                  style={{cursor: 'copy'}}
                >
                  冷却中 {numOrDash(healthData.cooling_count)} · 不可用 {numOrDash(healthData.unavailable_count)} · 源条目{' '}
                  {(healthData.sources || []).length}
                  {healthData.read_only === false ? '' : ' · 只读聚合'}
                  <br />
                  <small>{configuredLine(healthData.configured)}</small>
                </p>
                <ul>
                  {(healthData.sources || []).slice(0, 6).map((s, i) => (
                    <li
                      key={(s.id || 'src') + '-' + i}
                      title={SOFT_SHIFT_COPY_PLAIN}
                      onClick={(e) =>
                        copyLine(
                          e,
                          `${s.id || '—'} · ${s.status || '—'} · 最近成功(源) ${dateTime(s.last_success)} · 最近尝试(检索) ${dateTime(s.last_attempt)}${s.message ? ` · ${s.message}` : ''}`,
                        )
                      }
                      style={{cursor: 'copy'}}
                    >
                      <strong>{s.id || '—'}</strong> · {s.status || '—'} · 最近成功(源) {dateTime(s.last_success)} · 最近尝试(检索){' '}
                      {dateTime(s.last_attempt)}
                      {s.message ? ` · ${s.message}` : ''}
                    </li>
                  ))}
                </ul>
                {healthData.note && <small className="source-note">{healthData.note}</small>}
              </>
            ) : (
              !health.error && <LoadingNote />
            )}
          </Block>
        </section>
      )}
    </div>
  );
}
