import NewsImpactBadges from './NewsImpactBadges';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_TIP} from './SoftPathExits';
import {FormSelect,FormTextarea} from './../lib/FormFields';
import {useEffect,useRef,useState} from 'react';
import {api,useApi,dateTime,refreshApiPrefix} from '../lib/api';
import {useQuickProgress} from '../lib/quickProgress';
import {download,eventResearch,chartEvent} from '../lib/download';
import {modelReadiness} from '../lib/llmReadiness';
import PathCtas from './PathCtas';
const ACTIVE_STATUS=['queued','preparing','running','stopping'];
const REPORT_STATUS=[...ACTIVE_STATUS,'completed','failed','cancelled','interrupted'];
const TERMINAL_STATUS=['completed','failed','cancelled','interrupted'];
const STATUS_LABEL:Record<string,string>={completed:'已完成',failed:'失败',cancelled:'已取消',interrupted:'已中断'};

function EventReaderBody({event,symbol,onClose}:{event:any;symbol:string;onClose:()=>void}){
 const [impactBusy,setImpactBusy]=useState(false),[impactJobId,setImpactJobId]=useState('');
 const [handoff,setHandoff]=useState(false);
 useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if(e.key!=='Escape')return;if((e.target as HTMLElement)?.closest('input,textarea,select,[contenteditable]'))return;e.preventDefault();e.stopPropagation();onClose()};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[onClose]);
 const [handoffStatus,setHandoffStatus]=useState('');
 const [pending,setPending]=useState(false);
 const pendingRef=useRef(false),aliveRef=useRef(true),impactRef=useRef(false),settledRef=useRef('');
 const terminalRefreshedRef=useRef('');
 const [notice,setNotice]=useState('');
 const [bookmark,setBookmark]=useState(!!event.tracking?.saved);
 const [note,setNote]=useState(event.tracking?.note||''),[status,setStatus]=useState(event.tracking?.status||'following');
 const [lastSavedDraft,setLastSavedDraft]=useState({note:event.tracking?.note||'',status:event.tracking?.status||'following'});
 const draftRef=useRef({note,status});draftRef.current={note,status};
 const dirty=note!==lastSavedDraft.note||status!==lastSavedDraft.status;
 const [cacheReport,setCacheReport]=useState<any>(null);
 const budget=useApi('/llm-budget',60000);
 const readiness=modelReadiness(budget.data,budget.error);
 const readinessRef=useRef(readiness);readinessRef.current=readiness;
 // The full news payload is no longer a progress mechanism: it keeps the normal
 // slow refresh and is only the source of the finished report and its tags.
 const refreshed=useApi('/intelligence/'+symbol,30000);
 const versions=useApi('/event-history/'+event.id,60000);
 // The lightweight quick-job projection carries the terminal state. The hook owns
 // receipt id/ticker/revision validation, hidden-tab pause, single-flight polling
 // and cancellation; this component must not duplicate that subscription.
 const progress=useQuickProgress(impactJobId||null,symbol);
 const progressReceipt=progress.data;
 const progressError=!handoff&&!progress.done?progress.error:'';
 const progressTerminal=!!impactJobId&&progressReceipt&&progressReceipt.id===impactJobId&&progressReceipt.ticker===symbol&&TERMINAL_STATUS.includes(progressReceipt.status)?progressReceipt:null;
 const fullReports=refreshed.data?.ticker===symbol&&Array.isArray(refreshed.data.quick_reports)?refreshed.data.quick_reports:[];
 // Only this exact job, on this symbol, already terminal, may end the handoff.
 // Foreign ids, other tickers, malformed rows and unknown statuses never do.
 const fullReport=impactJobId?fullReports.find((r:any)=>r&&typeof r==='object'&&r.id===impactJobId&&r.ticker===symbol&&TERMINAL_STATUS.includes(r.status))||null:null;
 const handoffActive=handoff&&!fullReport;
 const currentEvent=refreshed.data&&refreshed.data.ticker===symbol&&Array.isArray(refreshed.data.events)?(refreshed.data.events.find((e:any)=>e&&typeof e==='object'&&e.event_id===event.event_id)||event):event;
 useEffect(()=>{aliveRef.current=true;return()=>{aliveRef.current=false}},[]);
 function acquire(){if(!aliveRef.current||pendingRef.current)return false;pendingRef.current=true;setPending(true);return true}
 function release(){pendingRef.current=false;if(aliveRef.current)setPending(false)}
 function updateDraft(field:'note'|'status',value:string){
  draftRef.current={...draftRef.current,[field]:value};
  if(field==='note')setNote(value);else setStatus(value);
  setNotice(prev=>prev==='追踪状态已保存到本机'||prev==='已保存提交时的追踪记录；当前修改尚未保存'?'':prev);
 }
 async function analyzeImpact(){
  if(impactRef.current||!acquire())return;
  const latest=readinessRef.current;
  if(!latest?.allowed){if(aliveRef.current){setNotice(latest?.message||'费用状态暂不可核实，新分析暂停；仍可读取已有结果。');release()}return}
  const ticker=symbol,eventId=event.event_id;
  setNotice('');
  try{
   const job=await api('/intelligence/'+ticker+'/quick',{event_ids:[eventId]});
   if(!aliveRef.current)return;
   if(!job||typeof job.id!=='string'||!job.id.trim()||job.ticker!==ticker||!REPORT_STATUS.includes(job.status)){
    setNotice('影响评估回执异常，未跟踪该任务；未改动本机记录');return;
   }
   setImpactJobId(job.id);
   settledRef.current='';terminalRefreshedRef.current='';
   if(ACTIVE_STATUS.includes(job.status)){
    impactRef.current=true;setImpactBusy(true);setHandoff(false);setHandoffStatus('');
    setNotice('已提交影响评估，结果完成后标记自动更新');
    refreshApiPrefix('/intelligence/'+ticker);refreshApiPrefix('/news-inbox');
   }else{
    // A terminal receipt is already the real end of the paid phase: block the
    // retained handler immediately, keep the accurate terminal state and only
    // end the handoff when the matching full report lands.
    impactRef.current=true;setImpactBusy(false);setHandoff(true);setHandoffStatus(job.status);
    terminalRefreshedRef.current=job.id;
    setNotice(job.status==='completed'?'影响评估已完成，正在读取标记':'影响评估未完成：'+(job.error||STATUS_LABEL[job.status]||job.status));
    refreshApiPrefix('/intelligence/'+ticker);refreshApiPrefix('/news-inbox');
   }
  }catch(e:any){if(!aliveRef.current)return;setNotice(e.message);impactRef.current=false;setImpactBusy(false);setHandoff(false);setHandoffStatus('')}
  finally{release()}
 }
 async function loadQuickCache(){
  if(!acquire())return;
  const ticker=symbol;
  setCacheReport(null);setNotice('');
  try{
   const res=await api('/intelligence/'+symbol+'/quick-cache?event_id='+encodeURIComponent(event.event_id),undefined,'GET');
   if(!aliveRef.current)return;
   const scopeOk=!!res&&res.ticker===ticker&&res.read_only===true&&res.llm_calls===false&&res.task_started===false;
   if(!scopeOk){setNotice('只读缓存回执与当前事件不匹配或字段不完整，未展示');return}
   if(res.status==='miss'){setNotice('本机未找到该事件已有影响评估；未创建任务、未调用模型');return}
   if(res.status==='hit'){
    const report=res.report;
    const usable=!!report&&typeof report.id==='string'&&report.id.trim()!==''&&report.ticker===ticker&&report.status==='completed'&&Array.isArray(report.event_ids)&&report.event_ids.includes(event.event_id);
    if(!usable){setNotice('已有评估不属于当前股票或当前事件，未展示');return}
    setCacheReport(report);
    setNotice('已读取本机已有影响评估，只读展示，未调用模型');
   }else{setNotice('只读缓存状态异常，未展示')}
  }catch(e:any){if(!aliveRef.current)return;setNotice(e.message)}
  finally{release()}
 }
 useEffect(()=>{
  // A validated terminal projection ends the misleading "model still running"
  // phase immediately. The known terminal state is kept until the exact full
  // report arrives, so no tag read is claimed before the GET lands.
  if(!aliveRef.current||!impactJobId||!progressTerminal)return;
  // A matching full report already settled this job: its later projection must
  // never reset the settled notice or refresh a second time.
  if(settledRef.current===impactJobId)return;
  if(terminalRefreshedRef.current===impactJobId)return;
  terminalRefreshedRef.current=impactJobId;
  impactRef.current=true;
  setImpactBusy(false);setHandoff(true);setHandoffStatus(progressTerminal.status);
  if(progressTerminal.status==='completed'){
   setNotice('影响评估已完成，正在读取标记');
  }else{
   setNotice('影响评估未完成：'+(progressTerminal.error||STATUS_LABEL[progressTerminal.status]||progressTerminal.status));
  }
  refreshApiPrefix('/intelligence/'+symbol);refreshApiPrefix('/news-inbox');
 },[progressTerminal,impactJobId,symbol]);
 useEffect(()=>{
  // Only the exact full report (same job id, same ticker, terminal) ends the
  // handoff and is allowed to talk about updated tags. Malformed rows, other
  // ids or other symbols leave the current tracking untouched.
  if(!aliveRef.current||!impactJobId)return;
  if(settledRef.current===impactJobId)return;
  if(refreshed.data?.ticker!==symbol)return;
  const reports=refreshed.data?.quick_reports;
  if(!Array.isArray(reports))return;
  const job=reports.find((r:any)=>r&&typeof r==='object'&&r.id===impactJobId&&r.ticker===symbol);
  if(!job||!TERMINAL_STATUS.includes(job.status))return;
  settledRef.current=impactJobId;
  impactRef.current=false;setImpactBusy(false);setHandoff(false);setHandoffStatus('');
  // One automatic refresh per terminal state: a first-arriving full report does
  // it here, otherwise the terminal projection already did.
  if(terminalRefreshedRef.current!==impactJobId){
   terminalRefreshedRef.current=impactJobId;
   refreshApiPrefix('/intelligence/'+symbol);refreshApiPrefix('/news-inbox');
  }
  // Tag updates may only be claimed when the report actually carries a point
  // for this event; other events' entries or a missing list keep the rule screen.
  const impacts=Array.isArray(job.result?.stock_impacts)?job.result.stock_impacts.filter((p:any)=>p&&typeof p==='object'):[];
  const coversCurrent=job.status==='completed'&&impacts.some((p:any)=>p.event_id===event.event_id);
  setNotice(job.status==='completed'?(coversCurrent?'评估已返回，当前事件标记已更新':'报告未提供当前事件的逐条标记，仍保留初筛'):'影响评估未完成：'+(job.error||STATUS_LABEL[job.status]||job.status));
  // The full report is the end of the handoff: stop the progress subscription
  // so no late projection can re-open it or wait for another updates GET.
  setImpactJobId('');
 },[refreshed.data,impactJobId,symbol]);
 async function save(saved=bookmark){
  if(!acquire())return;
  const ticker=symbol,eventId=event.event_id;
  const submitted={note:draftRef.current.note,status:draftRef.current.status};
  try{
   await api('/event-state/'+ticker+'/'+eventId,{saved,status:submitted.status,note:submitted.note});
   if(!aliveRef.current)return;
   refreshApiPrefix('/intelligence/'+ticker);refreshApiPrefix('/news-inbox');
   setBookmark(saved);setLastSavedDraft(submitted);
   const current=draftRef.current;
   setNotice(current.note===submitted.note&&current.status===submitted.status?'追踪状态已保存到本机':'已保存提交时的追踪记录；当前修改尚未保存')
  }catch(e:any){if(!aliveRef.current)return;setNotice(e.message)}
  finally{release()}
 }
 return <section className="event-reader" aria-label="事件详情"><button type="button" title="关闭事件详情（Esc）" aria-keyshortcuts="Escape" onClick={onClose}>关闭详情</button><button type="button" className="ghost" title="复制事件扫读一行" onClick={async()=>{const line=`${symbol||''} · ${event.title||''}${event.published_at?` · ${event.published_at}`:''}`;try{await navigator.clipboard.writeText(line)}catch{}}}>复制事件扫读</button><PathCtas hideChart chartPrimary="overview" onAfterJudgment={onClose} /><h3 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(ev)=>{if(!ev.shiftKey)return;try{await navigator.clipboard.writeText(`${symbol||''} · ${event.title||''}`)}catch{}}} onKeyDown={async(ev)=>{if(ev.key==='Enter'&&ev.shiftKey){try{await navigator.clipboard.writeText(`${symbol||''} · ${event.title||''}`)}catch{}}}}>{event.title}</h3><NewsImpactBadges event={currentEvent}/><p className="source-note">影响程度表示潜在重要性，非预测涨跌幅或概率；初筛与摘要评估均需结合原文及市场预期核验。</p><p>发布 {event.published_at?dateTime(event.published_at):'未提供'} · 首次发现 {dateTime(event.first_seen_at)}（北京）</p><p>{event.excerpt||'当前仅取得标题，正文未验证。'}</p><div className="options-capabilities">{Object.entries(event.risk_dimensions||{}).map(([k,v])=><span key={k}>{String(v)}</span>)}</div><p>条件传导：{event.pathway}</p><p>反证／待确认：{event.source_primary?'核对完整原始材料、统计期和修订，公告发布不证明个股直接暴露。':'媒体线索需取得原始公告或独立来源；标题不能确认财务影响。'}</p>{event.sources?.map((s:any,i:number)=><p key={i}><a href={s.url} target="_blank" rel="noreferrer">{s.source} · {s.status==='ok'?'来源可用':'源状态需核对'} ↗ 原文</a></p>)}<div className="workstation-controls"><button type="button" title="分析该事件影响（可能计费；未设日额则不可用）" disabled={!readiness.allowed||impactBusy||handoffActive||pending} aria-describedby="llm-budget-funding" onClick={analyzeImpact}>{handoffActive?(handoffStatus==='completed'?'影响评估已完成，等待标记':STATUS_LABEL[handoffStatus]?'影响评估'+STATUS_LABEL[handoffStatus]+'，等待结果':'影响评估等待结果'):impactBusy?'影响评估中…':'更新影响评估（模型额度）'}</button>{handoffActive&&<button type="button" onClick={()=>{refreshApiPrefix('/intelligence/'+symbol);refreshApiPrefix('/news-inbox')}} title="重新读取本事件标记（不重新计费采集）">重新读取标记</button>}<button type="button" disabled={pending} aria-describedby="llm-budget-funding" title="读取已有快析，不新扣费" onClick={loadQuickCache}>读取已有影响评估</button><button type="button" title="纳入深度研究（可能计费）" onClick={()=>eventResearch(symbol,event)}>纳入深度研究</button><button type="button" onClick={()=>{sessionStorage.setItem('marketpilot-workflow-context',JSON.stringify({symbol,event:{title:event.title,url:event.url,published_at:event.published_at,event_id:event.event_id}}));window.dispatchEvent(new CustomEvent('marketpilot-workflow-context'))}} title="把事件送入本机金融分类工作流上下文">金融分类工作流</button><button type="button" onClick={()=>{sessionStorage.setItem('marketpilot-alert-context',JSON.stringify({symbol,event_id:event.event_id}));window.dispatchEvent(new CustomEvent('marketpilot-alert-context',{detail:{symbol}}))}} title="用该事件上下文打开价格提醒">设置后续价格提醒</button><button type="button" title="在K线上定位该事件" onClick={()=>chartEvent(event,symbol)}>定位图表</button><button type="button" title="下载事件证据 JSON（本机）" onClick={()=>download(symbol+'-'+event.event_id+'.json',JSON.stringify({ticker:symbol,exported_at:new Date().toISOString(),event},null,2),'application/json')}>导出证据包</button></div><p id="llm-budget-funding" className="source-note">{readiness.message}（本机日金额状态，非平台余额；本页不修改预算）</p>{cacheReport&&<div className="event-reader-quick-cache"><p>只读已有评估 · 原记录时间 {dateTime(cacheReport.created_at)} · 本次仅读取本机结果，未调用模型</p><p>{cacheReport.result?.summary||'该报告未提供摘要原文'}</p></div>}<label>追踪状态<FormSelect aria-label="事件追踪状态" value={status} onChange={e=>updateDraft('status',e.target.value)}><option value="following">关注中</option><option value="pending">待核验</option><option value="reviewed">已阅</option><option value="verified">用户已核验</option></FormSelect></label><label>备注<FormTextarea aria-label="事件备注" value={note} onChange={e=>updateDraft('note',e.target.value)} maxLength={2000}/></label>{dirty&&!notice.includes('当前修改尚未保存')&&<p className="source-note" role="status">当前修改尚未保存 <PathCtas hideChart chartPrimary="overview" /></p>}<button type="button" disabled={pending} title="保存事件追踪状态" onClick={()=>save()}>保存追踪</button><button type="button" title="收藏或取消收藏该事件" aria-pressed={bookmark} disabled={pending} onClick={()=>save(!bookmark)}>{bookmark?'取消收藏':'收藏此事件'}</button>{impactJobId&&progressError&&!progressTerminal&&<p role="status" className="source-note">影响评估进度读取暂时失败，保留上次有效状态；任务仍可能在后台运行，这不代表已停止。{progressError} <PathCtas hideChart chartPrimary="overview" /></p>}{notice&&<p role="status" title={SOFT_SHIFT_COPY_TIP} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(String(notice||''))}}>{notice}</p>}<details><summary title="展开同一来源更新记录">同一来源更新记录（{versions.data?.versions?.length||0}）</summary>{versions.data?.versions?.map((v:any,i:number)=><p key={i}>{dateTime(v.recorded_at)} · {v.evidence.title}</p>)}<p>相同标题的转载保留多源；不同说法不强行合并。</p></details></section>
}
export default function EventReader({event,symbol,onClose}:{event:any;symbol:string;onClose:()=>void}){
 return <EventReaderBody key={JSON.stringify([symbol,event.event_id])} event={event} symbol={symbol} onClose={onClose}/>;
}
