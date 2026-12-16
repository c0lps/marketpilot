import {lazy, Suspense, useEffect, useRef, useState} from 'react';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_EVENT_SCAN} from './SoftPathExits';
import {api, refreshApiPrefix, useApi} from '../lib/api';
import {useQuickProgress} from '../lib/quickProgress';
import InfoHint from './InfoHint';
import {modelReadiness} from '../lib/llmReadiness';
import {
 ISSUER_URL,
 activeReportJob,
 actionEventIds,
 confirmationAction,
 deepReportId,
 deepSummary,
 eventTimeLabel,
 evidenceLinks,
 fixedQuestion,
 impactProjection,
 isTerminal,
 knownStatus,
 resolveSubject,
 selectKeyEvents,
 sourceLabel,
} from '../lib/stockUnderstanding';
import './stockUnderstanding.css';
import PathCtas from './PathCtas';

function goJudgment(){try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'judgment'}))}catch{}}
function goNews(){try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'inbox'}))}catch{}}

// 旧版完整事件/报告工作台只在用户明确展开时才挂载，默认路径不加载它。
const NewsIntelligence = lazy(() => import('./NewsIntelligence'));

const QUICK_LABEL: Record<string, string> = {
 queued: '已提交，等待开始',
 preparing: '准备中',
 running: '模型正在生成',
 stopping: '正在停止',
 completed: '已完成',
 failed: '生成失败',
 cancelled: '已取消',
 interrupted: '已中断',
};
// 终态提示：成功也要说清已刷新，失败/取消/中断不冒充没有结果。
const QUICK_DONE: Record<string, string> = {
 completed: '快析已完成，正在读取解读。',
 failed: '快析生成失败，没有新结论；可以重新发起一次。',
 cancelled: '快析任务已取消，没有新结论；可以重新发起一次。',
 interrupted: '快析任务被中断，没有新结论；可以重新发起一次。',
};

type Props = {symbol: string; mode: string; onMode: (mode: string) => void; onBacktest: () => void};

export default function StockUnderstanding({symbol, mode, onMode, onBacktest}: Props) {
 const news = useApi('/intelligence/' + symbol, 30000);
 const budget = useApi('/llm-budget', 60000);
 const readiness = modelReadiness(budget.data, budget.error);
 const ticker = String(symbol || '').toUpperCase();
 const view = news.data && typeof news.data === 'object' && String(news.data.ticker || '').toUpperCase() === ticker ? news.data : null;
 const subject = resolveSubject(view, ticker);
 const picked = selectKeyEvents(view, ticker);
 const [job, setJob] = useState<{id: string; symbol: string; mode: string} | null>(null);
 const [advanced, setAdvanced] = useState(false);
 const [panelOpen, setPanelOpen] = useState(false);
 const [submitting, setSubmitting] = useState(false);
 const [receiptError, setReceiptError] = useState('');
 const busy = useRef(false);
 const alive = useRef(true);
 // 每个请求一个 owner 序号：只有当前 owner 能改 busy/submitting/job，晚到的旧
 // finally 不能清掉新请求的状态。
 const owner = useRef(0);
 const refreshedJob = useRef('');
 useEffect(() => {
  alive.current = true;
  return () => {
   alive.current = false;
  };
 }, []);
 // 换股后不继承上一只股票的提交状态、回执和高级面板归属。
 useEffect(() => {
  setJob(null);
  setSubmitting(false);
  setReceiptError('');
  setAdvanced(false);
  setPanelOpen(false);
  busy.current = false;
  refreshedJob.current = '';
 }, [ticker]);

 const reportedJob = activeReportJob(view, ticker, mode);
 const localJob = job && job.symbol === ticker && job.mode === mode ? job : null;
 const currentJob = reportedJob ? {id:reportedJob.id,symbol:ticker,mode:reportedJob.mode} : localJob;
 const fullQuick = currentJob?.mode === 'news' && Array.isArray(view?.quick_reports)
  ? view.quick_reports.find((r:any)=>r?.id===currentJob.id&&r.ticker===ticker&&isTerminal(r.status)) : null;
 const quick = useQuickProgress(currentJob && currentJob.mode === 'news' && !fullQuick ? currentJob.id : null, ticker);
 const taskPath = currentJob && currentJob.mode === 'deep' ? '/tasks/' + encodeURIComponent(currentJob.id) : null;
 const liveTask = useApi(taskPath, 5000);
 const liveView = deepSummary(liveTask.data, ticker, liveTask.error, currentJob ? currentJob.id : '');
 const savedId = deepReportId(view, ticker);
 const savedTask = useApi(savedId ? '/tasks/' + encodeURIComponent(savedId) : null, 60000);
 const savedView = deepSummary(savedTask.data, ticker, savedTask.error, savedId || '');
 // 没有保存过报告时直接说没有，而不是一直显示“正在读取”。
 const report = currentJob && currentJob.mode === 'deep' ? liveView : savedId ? savedView : {...savedView, kind: 'empty' as const, note: ''};
 // 只有同 id + 同 ticker + 已知状态才承认任务回执；未知/错 id 既不释放任务也
 // 不显示成“正在生成”。
 const liveData = liveTask.data;
 const liveAccepted = !!currentJob && currentJob.mode === 'deep' && !!liveData && typeof liveData === 'object'
  && String(liveData.id || '') === currentJob.id
  && String(liveData.ticker || '').toUpperCase() === ticker
  && knownStatus(liveData.status);
 const activeJob = currentJob ? (currentJob.mode === 'news' ? !fullQuick : !(liveAccepted && isTerminal(liveData && liveData.status))) : false;
 const ids = actionEventIds(picked.picked);
 const actionReady = readiness.allowed && ids.length > 0 && !submitting && !activeJob && !busy.current;
 const isDeep = mode === 'deep';
 // 旧渲染留下的 handler 也读当前费用、当前股票和当前展示事件，避免过期闭包收费；
 // ref 在 render 同步更新，不依赖 effect 才守卫。
 const renderSymbol = ticker;
 const renderMode = mode;
 const live = useRef({symbol: ticker, mode, allowed: readiness.allowed, ids, active: activeJob});
 live.current = {symbol: ticker, mode, allowed: readiness.allowed, ids, active: activeJob};

 // 快析终态（成功/失败/取消/中断）与深度终态各做一次只读刷新，绝不重复 POST。
 const quickStatus = fullQuick?.status || (currentJob && currentJob.mode === 'news' && quick.data ? String(quick.data.status || '') : '');
 const quickReceiptMatches = !!currentJob && currentJob.mode === 'news' && knownStatus(quickStatus)
  && String(quick.data && quick.data.id || '') === currentJob.id
  && String(quick.data && quick.data.ticker || '').toUpperCase() === currentJob.symbol;
 const quickTerminal = !!fullQuick || quickReceiptMatches && quick.done && isTerminal(quickStatus);
 const deepTerminal = liveAccepted && isTerminal(liveData.status);
 useEffect(() => {
  if (!currentJob || refreshedJob.current === currentJob.id) return;
  if (!(currentJob.mode === 'news' ? quickTerminal : deepTerminal)) return;
  refreshedJob.current = currentJob.id;
  if (currentJob.mode === 'news' && fullQuick) return;
  refreshApiPrefix('/intelligence/' + encodeURIComponent(currentJob.symbol));
 }, [currentJob, quickTerminal, deepTerminal, quick.data, report.kind]);

 function submit() {
  const now = live.current;
  // 换股/换页后旧渲染留下的 handler 直接拒绝，不改写新股票的状态。
  if (renderSymbol !== now.symbol || renderMode !== now.mode) return;
  if (busy.current || submitting) return;
  if (!now.allowed || !now.ids.length || now.active) return;
  const capturedSymbol = now.symbol;
  const capturedMode = now.mode;
  const eventIds = now.ids.slice(0, 3);
  const ticket = ++owner.current;
  setReceiptError('');
  busy.current = true;
  setSubmitting(true);
  const path = '/intelligence/' + encodeURIComponent(capturedSymbol) + (capturedMode === 'deep' ? '/deep' : '/quick');
  const body = capturedMode === 'deep' ? {event_ids: eventIds, question: fixedQuestion(capturedSymbol)} : {event_ids: eventIds};
  const pending = api(path, body);
  pending
   .then((receipt: any) => {
    if (owner.current !== ticket) return;
    if (!alive.current || live.current.symbol !== capturedSymbol || live.current.mode !== capturedMode) return;
    const id = receipt && typeof receipt === 'object' && typeof receipt.id === 'string' ? receipt.id.trim() : '';
    const status = receipt && typeof receipt === 'object' ? String(receipt.status || '') : '';
    const sameTicker = !!receipt && typeof receipt === 'object' && String(receipt.ticker || '').toUpperCase() === capturedSymbol;
    if (!id || !sameTicker || !knownStatus(status)) {
     setReceiptError('任务回执无效或不属于当前股票，没有当作已提交。');
     return;
    }
    setJob({id, symbol: capturedSymbol, mode: capturedMode});
   })
   .catch((error: any) => {
    if (owner.current !== ticket) return;
    if (!alive.current || live.current.symbol !== capturedSymbol || live.current.mode !== capturedMode) return;
    setReceiptError((error && error.message) || '提交失败，请稍后重试。');
   })
   .finally(() => {
    if (owner.current !== ticket) return;
    busy.current = false;
    if (alive.current) setSubmitting(false);
   });
 }

 const actionLabel = isDeep ? '生成影响解读（模型额度）' : '更新事件解读（模型额度）';
 const advancedLabel = isDeep ? '完整报告与工具' : '更多事件与设置';

 return (
  <section className="stock-understanding" aria-label={`${ticker} 事件与影响`}>
   <header className="stock-understanding-head">
    <div className="info-hint-heading">
     <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(String(subject.heading||''))}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(String(subject.heading||''))}catch{}}}}>{subject.heading}</span></h2>
     <InfoHint label="阅读说明与来源状态" warning={['degraded','partial'].includes(view?.collection?.status)}>
      <p className="stock-understanding-question">{subject.question}</p>
      <p className="stock-understanding-small">{subject.small}</p>
      <ol className="stock-understanding-asks" aria-label="默认只回答三个问题">
       <li>发生了什么</li>
       <li>对{ticker}可能有什么影响</li>
       <li>接下来确认什么</li>
      </ol>
      {/* 归属说明只说一次：具体到卡片的范围标签保持各自的准确写法。 */}
      {subject.underlying ? (
       <p className="stock-understanding-small">
        先看{subject.subjectName}事件；对{ticker}的影响另行标注，基金产品事件与市场背景会分别注明。
       </p>
      ) : null}
      {['degraded','partial'].includes(view?.collection?.status)?<p className="stock-understanding-small">{view.collection.usable_sources===0?'当前新闻来源暂不可用，以下为已保存消息；以原发布时间为准。':'部分来源暂不可用，按原发布时间阅读。'}这些消息尚未独立核实。{' '}<PathCtas hideChart extras={['inbox']} chartPrimary="overview" /></p>:null}
     </InfoHint>
    </div>
   </header>

   {subject.foreign ? <p role="alert" className="stock-understanding-alert">事件材料与当前股票不一致，已忽略。<PathCtas hideChart chartPrimary="overview" /></p> : null}
   {news.error ? <p role="alert" className="stock-understanding-alert">事件材料刷新失败：{news.error}。下面是上一次可用内容。<PathCtas hideChart chartPrimary="overview" /></p> : null}

   {isDeep ? (
    <section className="stock-understanding-report" aria-label="已保存的影响解读">
     <div className="info-hint-heading">
      <h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('影响解读')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('影响解读')}catch{}}}}>影响解读</span></h3>
      <InfoHint label="影响解读口径">
       {report.kind === 'ready' || report.kind === 'excerpt' ? report.note : '已保存的历史解读可能未覆盖后续事件，不是当前价格预测。'}
      </InfoHint>
     </div>
     {report.kind === 'ready' || report.kind === 'excerpt' ? (
      <>
       <p className="stock-understanding-time">
        生成于 {report.generatedAt ? eventTimeLabel({published_at: report.generatedAt}) : '时间未提供'}
       </p>
       <p className="stock-understanding-summary">{report.summary}</p>
       {report.kind === 'ready' && report.horizons.length > 0 ? (
        <dl className="stock-understanding-horizons">
         {report.horizons.map((row, index) => (
          <div key={String(row.horizon) + index}>
           <dt>{row.horizon} · {row.direction}</dt>
           <dd>确认条件：{row.confirmation}</dd>
          </div>
         ))}
        </dl>
       ) : null}
      </>
     ) : report.kind === 'running' ? (
      <p role="status">报告正在生成（{QUICK_LABEL[report.status] || '进行中'}），完成后自动显示，不会重复提交。 <PathCtas hideChart chartPrimary="overview" /></p>
     ) : report.kind === 'loading' ? (
      <p role="status">{currentJob && currentJob.mode === 'deep' ? '报告已提交，正在读取任务回执…' : '正在读取这只股票已保存的解读…'}<PathCtas hideChart chartPrimary="overview" /></p>
     ) : report.kind === 'foreign' ? (
      <p role="alert">已保存报告不属于当前股票，已忽略。 <PathCtas hideChart chartPrimary="overview" /></p>
     ) : report.kind === 'invalid' ? (
      <p role="alert">{report.note} <PathCtas hideChart chartPrimary="overview" /></p>
     ) : report.kind === 'error' || report.kind === 'unknown' ? (
      <p role="alert">{report.note} <PathCtas hideChart chartPrimary="overview" /></p>
     ) : report.kind === 'failed' ? (
      <p role="alert">{report.note} <PathCtas hideChart chartPrimary="overview" /></p>
     ) : report.kind === 'empty' ? (
      <p role="status">{report.note || `还没有为${ticker}保存过影响解读；需要时点下面的按钮生成一次。`}{' '} <PathCtas chartPrimary="overview" /></p>
     ) : (
      <p role="status">还没有为{ticker}保存过影响解读；需要时点下面的按钮生成一次。 <PathCtas chartPrimary="overview" /></p>
     )}
    </section>
   ) : (
    <section className="stock-understanding-events" aria-label="最近关键事件">
     <h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('最近 7 天关键事件')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('最近 7 天关键事件')}catch{}}}}>最近 7 天关键事件</span></h3>
     {!view ? (
      <p role="status">{news.error?'暂时读不到当前股票的事件材料。':news.data?'未收到当前股票的有效材料，未沿用其它股票的内容。':'正在载入事件材料…'} <PathCtas extras={['inbox']} chartPrimary="overview" /></p>
     ) : picked.hasRecent ? (
      picked.picked.map((item) => {
       const impact = impactProjection(item.event, ticker);
       const links = evidenceLinks(item.event);
       return (
        <article key={item.event.event_id || item.event.title} className="stock-understanding-event">
         <h4 title={SOFT_SHIFT_COPY_EVENT_SCAN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${item.event.title||'标题未提供'} · ${eventTimeLabel(item.event)} · 对${ticker}：${impact.headline}`;try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const line=`${item.event.title||'标题未提供'} · ${eventTimeLabel(item.event)} · 对${ticker}：${impact.headline}`;try{await navigator.clipboard.writeText(line)}catch{}}}}>{item.event.title || '标题未提供'}</h4>
         <p className="stock-understanding-meta">
          <span>{eventTimeLabel(item.event)}</span>
          <span>{item.scopeText}</span>
          <span>{sourceLabel(item.event)}</span>
         </p>
         <p className={'stock-understanding-impact ' + impact.tone}>
          对{ticker}的可能影响：{impact.headline}
          {impact.has && impact.basis ? ' · ' + impact.basis : ''}
         </p>
         {impact.has ? (
          <p className="stock-understanding-reason">{impact.reason}</p>
         ) : (
          <p className="stock-understanding-small">{impact.caveat}</p>
         )}
         <p className="stock-understanding-small">接下来确认：{confirmationAction(item.event,ticker)}</p>
         <details className="stock-understanding-basis">
          <summary title="展开判断依据">判断依据</summary>
          <p className="stock-understanding-small">时间尺度：{impact.horizon}</p>
          {impact.has ? <p className="stock-understanding-small">{impact.caveat}</p> : null}
          {impact.basis ? <p className="stock-understanding-small">标签来源：{impact.basis}</p> : null}
          {item.background ? <p className="stock-understanding-small">这是市场背景，不是这家公司的独立事件。</p> : null}
         </details>
         {links.length > 0 ? (
          <p className="stock-understanding-links">
           原文入口：
           {links.map((link, index) =>
            link.url ? (
             <a key={link.url + index} href={link.url} target="_blank" rel="noreferrer">
              {link.source}
             </a>
            ) : (
             <span key={link.source + index}>{link.source}（未提供链接）</span>
            )
           )}
          </p>
         ) : null}
        </article>
       );
      })
     ) : (
      <p role="status" className="stock-understanding-empty">
       最近 7 天没有可用的近期材料；旧事件和历史报告仍在下面的高级工具里。
       {picked.undated > 0 ? `另有 ${picked.undated} 条材料未提供发布时间，不能当作今天发生。` : ''}
       {picked.future > 0 ? `另有 ${picked.future} 条材料时间在未来，不能当作已经发生。` : ''}
       {picked.older > 0 ? `另有 ${picked.older} 条更早材料。` : ''}
       {' '}<PathCtas hideChart chartPrimary="overview" /></p>
     )}
     {subject.leveragedNote ? (
      <p className="stock-understanding-small">
       {subject.leveragedNote}
       <a href={ISSUER_URL} target="_blank" rel="noreferrer">发行人说明</a>
      </p>
     ) : subject.fundNote ? (
      <p className="stock-understanding-small">{subject.fundNote}</p>
     ) : null}
    </section>
   )}

   <div className="stock-understanding-action">
    <div className="info-hint-heading">
     <button type="button" className="primary" title="可能消耗模型额度" disabled={!actionReady} onClick={submit}>
      {submitting ? '提交中…' : actionLabel}
     </button>
     <InfoHint label="模型额度说明">
      <p className="stock-understanding-small">
       {readiness.allowed ? '只在点击后提交一次；会使用本机模型额度。' : readiness.message}
      </p>
     </InfoHint>
    </div>
    {activeJob ? <p role="status">已有任务进行中，完成后才能再次提交，不会重复收费。 <PathCtas hideChart chartPrimary="overview" /></p> : null}
    {quickTerminal ? (
     <p role="status">{fullQuick&&quickStatus==='completed'?'快析已完成，解读已读取。':QUICK_DONE[quickStatus] || QUICK_LABEL[quickStatus] || '快析已结束'}<PathCtas hideChart chartPrimary="overview" /></p>
    ) : quickReceiptMatches ? (
     <p role="status">快析状态：{QUICK_LABEL[quickStatus] || '未知状态'}<PathCtas hideChart chartPrimary="overview" /></p>
    ) : null}
    {quick.error ? <p role="alert">进度回执异常：{quick.error}，任务仍按原记录跟踪，不会重复提交。<PathCtas hideChart chartPrimary="overview" /></p> : null}
    {receiptError ? <p role="alert">{receiptError}<PathCtas hideChart chartPrimary="overview" /></p> : null}
    {quickTerminal&&!fullQuick?<button type="button" title="重新读取情报缓存" onClick={()=>refreshApiPrefix('/intelligence/'+ticker)}>重新读取解读</button>:null}
   </div>

   <details
    className="stock-understanding-advanced"
    open={panelOpen}
    onToggle={(event: any) => {
     const open = !!(event && event.currentTarget && event.currentTarget.open);
     setPanelOpen(open);
     if (open) setAdvanced(true);
    }}
   >
    <summary title="展开或收起高级理解面板">{advancedLabel}</summary>
    <p className="stock-understanding-small">原有完整事件、证据核对、材料导入、预算设置与回测入口都在这里，默认不加载。</p>
    {advanced ? (
     <Suspense fallback={<p role="status">载入高级工具… <PathCtas hideChart chartPrimary="overview" /></p>}>
      <NewsIntelligence key={symbol} symbol={symbol} mode={mode} onMode={onMode} onBacktest={onBacktest} />
     </Suspense>
    ) : null}
   </details>
  </section>
 );
}
