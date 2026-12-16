import PathCtas from './PathCtas';
import {SOFT_SHIFT_COPY_TITLE_TAIL, SOFT_SHIFT_COPY_PLAIN, SOFT_SHIFT_COPY_TITLE_PLAIN} from './SoftPathExits';
import {FormTextarea,FormInput,FormSelect} from './../lib/FormFields';
import {useEffect,useRef,useState} from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {api,useApi,refreshApiPrefix,dateTime} from '../lib/api';
import {useQuickProgress} from '../lib/quickProgress';
import TaskTrust from './TaskTrust';
import NewsImpactBadges from './NewsImpactBadges';
import EventReader from './EventReader';
import SubscriptionTools from './SubscriptionTools';
import LLMBudget from './LLMBudget';
import {modelReadiness} from '../lib/llmReadiness';
import EvidencePreview,{previewContextKey,previewContextRows,previewEffectiveIds,validatePreviewReceipt,validatePdfImportReceipt,validateDocxImportReceipt,docxCoverageText} from './EvidencePreview';
// Older VM harnesses stub unknown component modules; keep preview support inert
// rather than crashing when the helper exports are not resolvable.
const ACTIVE=['queued','preparing','running','stopping'];
// Only these light receipts may stand in for a full report that has not arrived.
const TERMINAL=['completed','failed','cancelled','interrupted'];
type ActionOwner={symbol:string;alive:boolean;version:number;busy:string};
type ActionToken={owner:ActionOwner;version:number;mode:string};
const states:Record<string,string>={queued:'排队中',preparing:'准备证据',running:'分析中',completed:'已完成',failed:'失败',cancelled:'已取消',interrupted:'已中断',stopping:'停止中'};
// The backend job really has ended; only the full report receipt is still late.
// Each label repeats the true terminal state so a failure never reads as success.
const terminalText=(s:string)=>s==='completed'?'快析已完成，正在读取报告；后台任务已结束，完整报告仍在刷新。':s==='failed'?'快析失败，正在读取；后台任务已结束，完整记录仍待刷新。':s==='cancelled'?'快析已取消，正在读取；后台任务已结束，完整记录仍待刷新。':s==='interrupted'?'快析已中断，正在读取；后台任务已结束，完整记录仍待刷新。':'';
const split=(s:string)=>s.split(/[,，\n]/).map(t=>t.trim()).filter(Boolean);
// Source health stores a short machine code; show the actual condition and any
// hub-provided retry window instead of a generic exception class.
const SOURCE_ERRORS:Record<string,string>={collection_queue_timeout:'采集排队超时，尚未请求来源，等待下一轮采集',access_denied:'访问被拒绝，按退避等待',rate_limited:'来源限流',source_backoff:'来源要求退避',timeout:'请求超时',upstream_failure:'上游请求失败'};
const sourceError=(s:any)=>{if(!s.error)return '';const label=SOURCE_ERRORS[s.error]||s.error;const retry=Number(s.retry_after_seconds)>0?` · ${Math.round(Number(s.retry_after_seconds))} 秒后重试`:'';return ` · ${label}${retry}`};
// Coverage is a count, not a proof of correctness. Unknown must not read as
// complete, and the internal event UUIDs stay out of the product's main flow
// (they remain available in the detail tooltip for troubleshooting).
const coverageText=(c:any)=>{
 if(!c)return '';
 const base=`模型影响标签覆盖 ${c.model_events} / ${c.expected_events} 个输入事件`;
 if(c.status==='unknown')return '原报告未保存输入范围，覆盖无法核实；预期事件数与模型覆盖都无法确认，候选方向仍待核实';
 if(c.status==='full')return `${base}（完整） · 覆盖完整只说明都有标签，不等于结论成立；候选方向仍待核实`;
 if(c.status==='none')return `${base}（未返回逐事件影响标签，列表使用规则初筛） · 摘要与情景不计入标签覆盖，候选方向仍待核实`;
 return `${base}（缺失 ${(c.missing_event_ids||[]).length} 条，仅规则初筛补位） · 候选方向仍待核实`;
};
const coverageTitle=(c:any)=>{
 if(!c)return '';
 if(c.status==='unknown')return '原报告未保存输入范围，覆盖无法核实';
 const ids=c.missing_event_ids||[];
 return ids.length?`缺失事件（内部ID，仅供排查）：${ids.join('、')}`:'全部输入事件都有模型标签';
};
export default function NewsIntelligence({symbol,mode,onMode,onBacktest}:{symbol:string;mode:string;onMode:(mode:string)=>void;onBacktest:()=>void}){
 // The reader is owned by the symbol that opened it; it can never be handed to
 // another symbol's render, not even before effects run.
 const [reader,setReader]=useState<{symbol:string;event:any}|null>(null),[search,setSearch]=useState(''),[savedOnly,setSavedOnly]=useState(()=>{try{return localStorage.getItem('mp.news.savedOnly')==='1'}catch{return false}});
 const [pendingQuick,setPendingQuick]=useState('');
 const finishedQuick=useRef('');
 const owner=useRef<ActionOwner>({symbol,alive:true,version:0,busy:''}),currentMode=useRef(mode),deepChoice=useRef(0);
 currentMode.current=mode;
 if(owner.current.symbol!==symbol)owner.current={symbol,alive:true,version:0,busy:''};
 const path='/intelligence/'+symbol,result=useApi(path,10000),data=result.data;
 const budgetState=useApi('/llm-budget',60000),funding=modelReadiness(budgetState.data,budgetState.error);
 const [lookupReport,setLookupReport]=useState<any>(null);
 const quickProgress=useQuickProgress(pendingQuick,symbol);
 const [selected,setSelected]=useState<string[]>([]),[busy,setBusy]=useState(''),[notice,setNotice]=useState(''),[settings,setSettings]=useState(false),[terms,setTerms]=useState(''),[excluded,setExcluded]=useState(''),[period,setPeriod]=useState(180),[auto,setAuto]=useState(false),[sources,setSources]=useState<any[]>([]),[windowDays,setWindowDays]=useState(()=>{try{const v=localStorage.getItem('mp.news.windowDays');if(v==='1'||v==='3'||v==='7'||v==='14'||v==='30')return v}catch{}return '7'}),[scope,setScope]=useState(()=>{try{return localStorage.getItem('mp.news.scope')||'all'}catch{return 'all'}}),[question,setQuestion]=useState(''),[deepId,setDeepId]=useState(''),[materialTitle,setMaterialTitle]=useState(''),[materialUrl,setMaterialUrl]=useState(''),[materialText,setMaterialText]=useState(''),[webName,setWebName]=useState(''),[webUrl,setWebUrl]=useState(''),[webSelector,setWebSelector]=useState('a[href*="press-release"]'),[webScope,setWebScope]=useState('company');
 useEffect(()=>{try{localStorage.setItem('mp.news.savedOnly',savedOnly?'1':'0');localStorage.setItem('mp.news.windowDays',windowDays);localStorage.setItem('mp.news.scope',scope)}catch{}},[savedOnly,windowDays,scope]);

 useEffect(()=>{const scope=owner.current;scope.alive=true;scope.busy='';setBusy('');return()=>{scope.alive=false;scope.version++;scope.busy=''}},[symbol]);
 useEffect(()=>{setReader(null);setSelected([]);setNotice('');setBusy('');setSettings(false);setMaterialTitle('');setMaterialUrl('');setMaterialText('');setMaterialSymbol(symbol);setDeepId('');setPendingQuick('');setLookupReport(null);finishedQuick.current='';deepChoice.current++;setQuestion(localStorage.getItem('marketpilot-news-draft:'+symbol)||'')},[symbol]);
 const [materialSymbol,setMaterialSymbol]=useState(symbol);
 // Browsing state is bound to one symbol. A payload whose ticker is not the
 // current symbol, a snapshot taken under a previous symbol, and a late reply
 // for the old symbol are all masked in this render rather than hidden later by
 // an effect, so no stale stock content is ever painted under the new symbol.
 const [snapshot,setSnapshot]=useState<{symbol:string;events:any[]}|null>(null),[paused,setPaused]=useState({symbol,value:false}),[displayLimit,setDisplayLimit]=useState(40);
 useEffect(()=>setDisplayLimit(40),[symbol,search,savedOnly,windowDays,scope]);
 const pausedNow=paused.symbol===symbol?paused.value:false;
 const payloadEvents=data&&data.ticker===symbol&&Array.isArray(data.events)?data.events:null;
 const keptEvents=snapshot&&snapshot.symbol===symbol?snapshot.events:null;
 // Arrival counting is a Set lookup keyed strictly on event_id; titles, sources
 // and timestamps are never treated as identity.
 const knownIds=new Set((keptEvents||[]).map((e:any)=>e?.event_id));
 const incoming=keptEvents&&payloadEvents?payloadEvents.filter((e:any)=>typeof e?.event_id==='string'&&!knownIds.has(e.event_id)).length:0;
 // The first payload for the current symbol is accepted immediately; a kept
 // same-symbol snapshot only yields to an explicit click (see the filter bar).
 useEffect(()=>{if(payloadEvents&&(!keptEvents||(!pausedNow&&incoming===0)))setSnapshot({symbol,events:payloadEvents})},[payloadEvents,symbol,pausedNow,incoming]);
 const events:any[]=keptEvents||payloadEvents||[],cutoff=Date.now()-Number(windowDays)*86400000,searchTerm=search.trim().toLowerCase();
 const visible=events.filter(e=>Date.parse(e.published_at||e.first_seen_at)>=cutoff&&(scope==='all'||e.matched_scope===scope)&&(!searchTerm||[e.title,e.source,...(Array.isArray(e.sources)?e.sources.map((s:any)=>s?.source):[])].join(' ').toLowerCase().includes(searchTerm))&&(!savedOnly||e.tracking?.saved));
 const shownCount=Math.min(displayLimit,visible.length);
 // Free material preview: an explicit snapshot bound to this stock and to the
 // exact events currently selected or filtered. It never shares state with the
 // paid quick/deep actions and never schedules an automatic reread.
 const [preview,setPreview]=useState<any>(null);
 const previewCtl=useRef<AbortController|null>(null),previewShownKey=useRef('');
 const previewCtx=useRef<{key:string;ids:string[];rows:any[]}>({key:'',ids:[],rows:[]});
 const effectiveIds=previewEffectiveIds(selected,visible);
 // The browsing list may be frozen; a newer same-symbol payload still resolves
 // the current body snapshot for previews before effects run.
 const latestEvents=new Map<string,any>((payloadEvents||[]).map((event:any)=>[event.event_id,event]));
 const previewRows=previewContextRows(effectiveIds,events.map(event=>latestEvents.get(event.event_id)||event));
 const previewKey=previewContextKey(symbol,effectiveIds,previewRows);
 previewCtx.current={key:previewKey,ids:effectiveIds,rows:previewRows};
 useEffect(()=>()=>{const controller=previewCtl.current;previewCtl.current=null;controller?.abort()},[symbol,previewKey]);
 useEffect(()=>{if(previewShownKey.current&&previewShownKey.current!==previewKey){previewShownKey.current='';setPreview(null)}},[previewKey]);
 // A newer accepted action replaces this read's owner; abort only the preview.
 useEffect(()=>{if(busy&&busy!=='evidence'){const controller=previewCtl.current;previewCtl.current=null;controller?.abort()}},[busy]);
 // Public-PDF import keeps its own controller and the exact draft it started
 // from. Nothing is read on render; only an explicit click starts one GET and
 // a result is appended to the draft without ever saving it automatically.
 const pdfCtl=useRef<AbortController|null>(null),[pdfNote,setPdfNote]=useState<{key:string;text:string}|null>(null);
 const draftContext={symbol,materialSymbol,title:(materialTitle.replace(/\s+/g,' ').trim()||'公开PDF材料'),url:materialUrl.trim(),text:materialText,rawTitle:materialTitle,rawUrl:materialUrl};
 const draftKey=JSON.stringify([symbol,materialSymbol,materialTitle,materialUrl,materialText]);
 type DraftCtx=typeof draftContext&{key:string};
 const draftCtx=useRef<DraftCtx>({...draftContext,key:draftKey});draftCtx.current={...draftContext,key:draftKey};
 useEffect(()=>()=>{const controller=pdfCtl.current;pdfCtl.current=null;controller?.abort()},[draftKey]);
 useEffect(()=>{if(pdfNote&&pdfNote.key!==draftKey)setPdfNote(null)},[draftKey]);
 useEffect(()=>{if(busy&&busy!=='pdf-import'){const controller=pdfCtl.current;pdfCtl.current=null;controller?.abort()}},[busy]);
 // Public-DOCX import mirrors the PDF read: its own controller, the same captured
 // draft and one explicit GET. The busy effect below must keep its own action so
 // a busy re-render never aborts the DOCX read it just started.
 const docxCtl=useRef<AbortController|null>(null),[docxNote,setDocxNote]=useState<{key:string;text:string}|null>(null);
 useEffect(()=>()=>{const controller=docxCtl.current;docxCtl.current=null;controller?.abort()},[draftKey]);
 useEffect(()=>{if(docxNote&&docxNote.key!==draftKey)setDocxNote(null)},[draftKey]);
 useEffect(()=>{if(busy&&busy!=='pdf-import'&&busy!=='docx-import'){const controller=docxCtl.current;docxCtl.current=null;controller?.abort()}},[busy]);
 async function readPublicPdf(){
  const captured={...draftCtx.current},capturedKey=captured.key;
  if(!captured.url)return;
  const token=beginAction('pdf-import');if(!token)return;
  const previous=pdfCtl.current;pdfCtl.current=null;previous?.abort();
  const controller=new AbortController();pdfCtl.current=controller;setPdfNote(null);
  try{
   const query='?url='+encodeURIComponent(captured.url)+'&title='+encodeURIComponent(captured.title);
   const r=await api(path+'/pdf-preview'+query,undefined,'GET',{signal:controller.signal,timeout:10000});
   if(!owns(token)||pdfCtl.current!==controller)return;
   if(draftCtx.current.key!==capturedKey)return;
   const verdict=validatePdfImportReceipt(r,{symbol:token.owner.symbol,url:captured.url,title:captured.title});
   if(!verdict.ok){announce(token,verdict.message);return}
   if(draftCtx.current.key!==capturedKey)throw new Error('changed');
   const combined=captured.text.length?captured.text+'\n\n--- PDF文本层摘录 ---\n'+r.document.text:r.document.text;
   if(combined.length>60000){announce(token,'PDF文本层摘录与现有草稿合计超过 60000 字，已保留原草稿、未填入；可先精简草稿后重试。');return}
   const nextTitle=captured.rawTitle.trim()?captured.rawTitle:captured.title;
   if(!captured.rawTitle.trim())setMaterialTitle(nextTitle);
   setMaterialText(combined);
   const doc=r.document;
   setPdfNote({key:JSON.stringify([captured.symbol,captured.materialSymbol,nextTitle,captured.rawUrl,combined]),
    text:`本次PDF文本层：${doc.pdf_pages_examined}/${doc.pdf_page_count}物理页${doc.pdf_truncated?'（存在截断/部分页未覆盖）':''} · 已填入/追加到摘录框；尚未保存，仍待核实；非OCR，表格与单位需对照原页`});
  }catch(e:any){
   if(controller.signal.aborted)return;
   if(!owns(token)||pdfCtl.current!==controller)return;
   announce(token,draftCtx.current.key!==capturedKey?'PDF读取期间草稿已变化，已丢弃本次结果；请重新提取。':'PDF提取失败，未填入任何内容；未调用模型，可打开原文或粘贴摘录。');
  }finally{if(pdfCtl.current===controller)pdfCtl.current=null;finishAction(token)}
 }
 // Financial-section DOCX read: same draft ownership, one GET, no model, no save.
 async function readPublicDocx(){
  const captured={...draftCtx.current},capturedKey=captured.key;
  if(!captured.url)return;
  const docxTitle=captured.rawTitle.replace(/\s+/g,' ').trim()||'公开DOCX材料';
  const token=beginAction('docx-import');if(!token)return;
  const previous=docxCtl.current;docxCtl.current=null;previous?.abort();
  const controller=new AbortController();docxCtl.current=controller;setDocxNote(null);
  try{
   const query='?url='+encodeURIComponent(captured.url)+'&title='+encodeURIComponent(docxTitle)+'&focus=financial';
   const r=await api(path+'/docx-preview'+query,undefined,'GET',{signal:controller.signal,timeout:10000});
   if(!owns(token)||docxCtl.current!==controller)return;
   if(draftCtx.current.key!==capturedKey)return;
   const verdict=validateDocxImportReceipt(r,{symbol:token.owner.symbol,url:captured.url,title:docxTitle});
   if(!verdict.ok){announce(token,verdict.message);return}
   if(draftCtx.current.key!==capturedKey)throw new Error('changed');
   const combined=captured.text.length?captured.text+'\n\n--- DOCX主文档财报片段 ---\n'+r.document.text:r.document.text;
   if(combined.length>60000){announce(token,'DOCX主文档片段与现有草稿合计超过 60000 字，已保留原草稿、未填入；可先精简草稿后重试。');return}
   const nextTitle=captured.rawTitle.trim()?captured.rawTitle:docxTitle;
   if(!captured.rawTitle.trim())setMaterialTitle(nextTitle);
   setMaterialText(combined);
   setDocxNote({key:JSON.stringify([captured.symbol,captured.materialSymbol,nextTitle,captured.rawUrl,combined]),
    text:'本次'+docxCoverageText(r.document)+'；已填入/追加到摘录框'});
  }catch(e:any){
   if(controller.signal.aborted)return;
   if(!owns(token)||docxCtl.current!==controller)return;
   announce(token,draftCtx.current.key!==capturedKey?'DOCX读取期间草稿已变化，已丢弃本次结果；请重新提取。':'DOCX提取失败，未填入任何内容；未调用模型，可打开原文或粘贴摘录。');
  }finally{if(docxCtl.current===controller)docxCtl.current=null;finishAction(token)}
 }
 const reports=data?.quick_reports||[],quick=lookupReport||reports[0],deep=data?.deep_reports?.[0],task=useApi(deepId||deep?.id?'/tasks/'+(deepId||deep.id):null,ACTIVE.includes(deep?.status)?2500:10000),deepReport=task.data;
 const activeQuick=reports.find((r:any)=>ACTIVE.includes(r.status)),activeDeep=ACTIVE.includes(deepReport?.status||deep?.status),ready=events.length>0;
 const progressReceipt=quickProgress.data;
 const terminalQuick=pendingQuick&&progressReceipt?.id===pendingQuick&&progressReceipt?.ticker===symbol&&TERMINAL.includes(progressReceipt.status)?progressReceipt:null;
 const reportArrived=reports.some((r:any)=>r.id===pendingQuick&&r.ticker===symbol&&TERMINAL.includes(r.status));
 const quickHandoff=terminalQuick&&!reportArrived?terminalQuick:null;
 // Keep the already-terminal lightweight projection until this exact full
 // report arrives. useQuickProgress has stopped its own network subscription.
 useEffect(()=>{if(reportArrived){finishedQuick.current=pendingQuick;setPendingQuick('')}else if(!pendingQuick&&activeQuick&&activeQuick.id!==finishedQuick.current)setPendingQuick(activeQuick.id)},[data,pendingQuick,reportArrived]);
 useEffect(()=>{if(quickHandoff&&finishedQuick.current!==pendingQuick){finishedQuick.current=pendingQuick;refreshApiPrefix(path)}},[pendingQuick,quickHandoff,path]);
 function beginAction(kind:string,replace=false):ActionToken|null{
  const scope=owner.current;if(!scope.alive||scope.busy&&(!replace||scope.busy==='cancel'))return null;
  scope.busy=kind;const token={owner:scope,version:++scope.version,mode:currentMode.current};setBusy(kind);setNotice('');return token;
 }
 function owns(token:ActionToken){return owner.current===token.owner&&token.owner.alive&&token.owner.version===token.version}
 function announce(token:ActionToken,text:string){if(owns(token)&&currentMode.current===token.mode)setNotice(text)}
 function finishAction(token:ActionToken){if(owns(token)){token.owner.busy='';setBusy('')}}
 function requireJob(r:any,token:ActionToken,id?:string){if(!r||typeof r.id!=='string'||!r.id||r.ticker!==token.owner.symbol||id&&r.id!==id)throw new Error('返回任务的标的或编号不匹配，已停止页面跟踪；请在任务历史核对。')}
 async function readQuickCache(){
  const token=beginAction('cache');if(!token)return;
  try{const query=selected.map(id=>'event_id='+encodeURIComponent(id)).join('&'),r=await api(path+'/quick-cache'+(query?'?'+query:''),undefined,'GET');if(!owns(token))return;
   if(r.ticker!==token.owner.symbol||r.read_only!==true||r.llm_calls!==false||r.task_started!==false)throw new Error('只读快析回执无法核实，已停止显示。');
   if(r.status==='hit'){requireJob(r.report,token);setLookupReport(r.report);announce(token,'已读取已有快析，保留原分析时间，未调用模型。')}
   else if(r.status==='miss'){setLookupReport(null);announce(token,'当前材料没有可复用的快析，未创建任务、未调用模型；已有历史报告仍可查看。')}
   else throw new Error('只读快析状态无法识别，已停止显示。');
  }catch(e:any){announce(token,e.message)}finally{finishAction(token)}
 }
 async function checkEvidence(){
  const chosen=previewCtx.current.ids.slice(),context=previewCtx.current;
  if(!chosen.length){setNotice('当前没有可核对的事件，请调整筛选或先采集新闻。');return}
  if(chosen.some(id=>!events.some(e=>e.event_id===id))){setNotice('当前列表中的事件已变化，请刷新或重新选择后再核对。');return}
  const token=beginAction('evidence');if(!token)return;
  const previous=previewCtl.current;previewCtl.current=null;previous?.abort();
  const controller=new AbortController();previewCtl.current=controller;
  const captured={key:context.key,ids:chosen,rows:context.rows};
  setPreview(null);previewShownKey.current='';
  try{
   const query=chosen.map(id=>'event_id='+encodeURIComponent(id)).join('&');
   const r=await api(path+'/evidence-preview?'+query,undefined,'GET',{signal:controller.signal,timeout:10000});
   if(!owns(token)||previewCtl.current!==controller)return;
   const verdict=validatePreviewReceipt(r,{symbol:token.owner.symbol,ids:captured.ids,rows:captured.rows});
   if(!verdict.ok){announce(token,verdict.message);return}
   if(previewCtx.current.key!==captured.key){announce(token,'材料或选择在核对期间已变化，已丢弃本次结果；请重新核对。');return}
   previewShownKey.current=captured.key;setPreview(r);
  }catch(e:any){
   if(controller.signal.aborted)return;
   if(!owns(token)||previewCtl.current!==controller)return;
   announce(token,'材料核对失败，未获得可读结果；未调用模型、未创建任务。');
  }finally{if(previewCtl.current===controller)previewCtl.current=null;finishAction(token)}
 }
 async function saveQuick(id:string){
  const token=beginAction('save');if(!token)return;
  try{const r=await api('/intelligence-job/'+id+'/save',{});if(!owns(token))return;requireJob(r,token,id);refreshApiPrefix(path);announce(token,r.persistence_status==='pending'?'存储仍不可用，结果继续保留；未调用模型。':'结果已保存，未调用模型。')}
  catch(e:any){announce(token,e.message)}finally{finishAction(token)}
 }
 async function action(kind:string,body:any={}){
  const token=beginAction(kind),selection=deepChoice.current;if(!token)return;
  if((kind==='deep'||kind==='quick')&&!funding.allowed){announce(token,funding.message);finishAction(token);return}
  // Accepted backend work remains durable when this view is left. Invalidate
  // UI callbacks, never send a cancellation merely because of navigation.
  try{const r=await api(path+'/'+kind,body);if(!owns(token))return;
   if(kind==='deep'||kind==='quick')requireJob(r,token);
   if(kind==='deep'&&deepChoice.current===selection)setDeepId(r.id);
   if(kind==='quick'){setPendingQuick(!r.cache_hit&&ACTIVE.includes(r.status)?r.id:'');setLookupReport(r.cache_hit?r:null)}
   refreshApiPrefix(path);announce(token,kind==='refresh'?'已安排采集；来源完成后自动更新。':kind==='material'?'摘录已保存到当前股票的本地证据库；尚未独立核验，未调用模型。':kind==='settings'?'设置已保存，后台采集会继续运行。':r.cache_hit?'复用已有解析。':'任务已接收，可切换页面，结果会保留。')
  }catch(e:any){announce(token,e.message)}finally{finishAction(token)}
 }
 async function cancelJob(kind:'quick'|'deep',id:string){
  const token=beginAction('cancel',true);if(!token)return;
  try{const r=await api((kind==='quick'?'/intelligence-job/':'/tasks/')+id+'/cancel',{});if(!owns(token))return;requireJob(r,token,id);if(kind==='deep')refreshApiPrefix('/tasks/');refreshApiPrefix(path);announce(token,'停止请求已处理，请查看任务状态。')}
  catch(e:any){announce(token,e.message)}finally{finishAction(token)}
 }
 function openSettings(){if(!data)return;setTerms(data.config.terms.join(', '));setExcluded(data.config.excluded.join(', '));setPeriod(data.config.company_interval);setAuto(data.config.auto_quick);setSources(data.config.sources.map((s:any)=>({...s})));setSettings(v=>!v)}
 const usable=(data?.sources||[]).filter((s:any)=>['ok','partial'].includes(s.status)).length;
 const collection=data?.collection, degraded=collection&&['degraded','partial'].includes(collection.status);
 const materialForm=<details className="news-material"><summary title="展开添加公开材料（不自动调用模型）">添加公开材料 / X、Reddit 摘录</summary><p className="source-note">粘贴公开公告、财报或 X／Reddit 原帖摘录，绑定当前股票。保存只入本地库，不调用模型或抓取社交网站。内容待核实，发布时间、作者身份和互动量未核验；需要分析时再单独发起，摘录会交给当前模型。支持官方来源、X status、Reddit comments／redd.it 原帖；评论、资料页和 /s/ 分享短链暂不支持。</p><details className="source-note"><summary title="展开公开文档来源说明">公开文档来源说明（PDF／DOCX）</summary><p>支持已核对的官方来源，包括 Apple 财务报表目录及 Tesla 官方资料域名。可参考 <a href="https://www.apple.com/newsroom/pdfs/fy2025-q4/FY25_Q4_Consolidated_Financial_Statements.pdf" target="_blank" rel="noreferrer noopener">Apple 2025财年Q4 财务报表（历史示例）</a>，或从 <a href="https://ir.tesla.com/" target="_blank" rel="noreferrer noopener">Tesla 官网</a> 选取 PDF 链接。公开 DOCX 主文档可参考 <a href="https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/2025_AnnualReport.docx" target="_blank" rel="noreferrer noopener">Microsoft 2025 年度报告（DOCX 历史示例）</a>，仅覆盖正文与选取章节，无固定页码，脚注与图片不提供。能否取得正文以当次读取为准；扫描件与受限来源可先粘贴公开摘录。</p></details><label>材料标题<FormInput aria-label="公开材料标题" value={materialSymbol===symbol?materialTitle:''} onChange={e=>setMaterialTitle(e.target.value)} placeholder={'例如 '+symbol+' 季度财报摘录'}/></label><label>原始链接<FormInput aria-label="公开材料原始链接" value={materialSymbol===symbol?materialUrl:''} onChange={e=>setMaterialUrl(e.target.value)} placeholder="https://ir.tesla.com/..."/></label><label>公开材料正文 / 表格 / 帖文摘录<FormTextarea aria-label="公开材料摘录" rows={7} placeholder="粘贴原帖或公告片段，保留数字、日期及上下文。" maxLength={60000} value={materialSymbol===symbol?materialText:''} onChange={e=>setMaterialText(e.target.value)}/></label><div className="public-pdf-actions"><button type="button" title="从公开PDF提取摘录，不调用模型" className="pdf-import" disabled={!!busy||materialSymbol!==symbol||!materialUrl.trim()} onClick={readPublicPdf}>{busy==='pdf-import'?'正在提取PDF文本…':'从公开PDF提取摘录（不调用模型）'}</button><button type="button" title="从公开DOCX提取片段，不调用模型" className="pdf-import" disabled={!!busy||materialSymbol!==symbol||!materialUrl.trim()} onClick={readPublicDocx}>{busy==='docx-import'?'正在提取DOCX片段…':'从公开DOCX提取财报片段（不调用模型）'}</button><button type="button" className="primary" title="保存摘录到本机草稿，不调用模型" disabled={!!busy||materialSymbol!==symbol||materialTitle.trim().length<5||materialText.trim().length<20||!materialUrl.trim()} onClick={()=>action('material',{title:materialTitle,url:materialUrl,text:materialText})}>保存摘录（不调用模型）</button></div>{pdfNote&&pdfNote.key===draftKey&&<p className="source-note" role="status">{pdfNote.text}</p>}{docxNote&&docxNote.key===draftKey&&<p className="source-note" role="status">{docxNote.text}</p>}</details>;
 return <section className="news-intelligence" aria-label={`${symbol} 新闻与深度解析`}>
  {result.error?<p className="notice" role="alert">新闻状态刷新失败，当前保留上次记录；不能据此判断采集正常。 <PathCtas hideChart chartPrimary="overview" /></p>:degraded?<p className="notice" role="status">{usable?'部分新闻来源异常':'新闻来源暂无可用条目'} · {usable} / {collection.enabled_sources} 个源可用。{collection.filtered_sources?'部分来源只返回报价／转换页，已过滤。':'失败或旧状态请查看来源健康。'} 已有事件保留原始日期，不能当作实时消息。 <PathCtas hideChart chartPrimary="overview" /></p>:collection?.status==='pending'?<p className="source-note" role="status">新闻来源待首次采集；服务连接不代表新闻已更新。 <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {data?.instrument?.asset_type==='etf'&&<p className="source-note">{data.instrument.note}</p>}
  <div className="news-intel-summary"><button type="button" title="切换到当日舆情雷达视图" onClick={()=>onMode('news')}><small>当日舆情 · {visible.length} 条 / {usable} 个源可用</small><strong>{visible[0]?.title||'等待首次后台采集'}</strong></button><button type="button" title="切换到深度解析视图（可能计费）" onClick={()=>onMode('deep')}><small>深度解析 · {deepReport?states[deepReport.status]:deep?states[deep.status]:'未生成'}</small><strong>{deepReport?.status==='completed'?'查看经济、财报与波动研究结果':'经济数据 · 财报 · 趋势与波动场景'}</strong></button></div>
  {mode==='summary'?result.error&&<p role="alert" className="source-note">新闻状态读取失败：{result.error} <PathCtas hideChart chartPrimary="overview" /></p>:<>
  <div className="news-intel-heading"><h2 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${symbol} · ${mode==='deep'?'深度解析':'当日舆情雷达'}`;try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const line=`${symbol} · ${mode==='deep'?'深度解析':'当日舆情雷达'}`;try{await navigator.clipboard.writeText(line)}catch{}}}}>{symbol} · {mode==='deep'?'深度解析':'当日舆情雷达'}</h2><PathCtas extras={['inbox']} hideChart chartPrimary="overview" /><div><button type="button" title="触发本机采集；不自动计费" disabled={!!busy||!data} onClick={()=>action('refresh')}>采集最新消息</button><button type="button" title="编辑本机来源与关键词" disabled={!data} aria-expanded={settings} onClick={openSettings}>来源与关键词设置</button></div></div>
  {mode==='news'&&quickHandoff&&<p role="status" className="notice">{terminalText(quickHandoff.status)} <button type="button" title="重新读取已有报告，不新建任务" onClick={()=>refreshApiPrefix(path)}>重新读取报告</button> <PathCtas hideChart chartPrimary="overview" /></p>}
  {notice&&<p role="status" className="notice">{notice}</p>}{pendingQuick&&quickProgress.error&&<p role="status" className="notice">快析进度读取暂时失败，保留上次状态；任务仍可能在后台运行，这不代表已停止。{quickProgress.error} <PathCtas hideChart chartPrimary="overview" /></p>}{result.error&&<p role="alert">{result.error}{' '}
<PathCtas hideChart chartPrimary="overview" /></p>}
  {materialForm}
  <div className="evidence-preview-actions"><button type="button" title="仅核对材料覆盖，不调用模型" disabled={!!busy||!effectiveIds.length} onClick={checkEvidence}>{busy==='evidence'?'正在核对材料…':'核对材料（不调用模型）'}</button><span className="source-note" role="status">{selected.length?`已选 ${Math.min(selected.length,6)} 条事件`:`当前筛选最近 ${effectiveIds.length} 条事件`}</span></div>
  {preview&&preview.ticker===symbol&&previewShownKey.current===previewKey&&<EvidencePreview data={preview}/>}
  <LLMBudget/>
  <p id={'news-budget-state-'+symbol} className="source-note" role="status">{funding.message} 采集、历史查看、缓存读取与重试保存不受影响；金额不代表平台余额。</p>
  {settings&&<form className="news-settings" onSubmit={e=>{e.preventDefault();action('settings',{terms:split(terms),excluded:split(excluded),company_interval:period,auto_quick:auto,sources})}}><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('持续监测设置')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('持续监测设置')}catch{}}}}>持续监测设置</span></h3><SubscriptionTools symbol={symbol} onDraft={rows=>{const additions=rows.filter(r=>!sources.some(x=>x.url===r.url)).slice(0,Math.max(0,10-sources.length));setSources([...sources,...additions]);return additions.length}}/><label htmlFor={'news-terms-'+symbol}>附加关键词（逗号分隔；股票及公司别名自动匹配）</label><FormTextarea id={'news-terms-'+symbol} value={terms} onChange={e=>setTerms(e.target.value)} placeholder="例如 robotaxi, deliveries, tariff"/><label htmlFor={'news-exclude-'+symbol}>排除词</label><FormInput id={'news-exclude-'+symbol} value={excluded} onChange={e=>setExcluded(e.target.value)}/><label>公司新闻周期（秒）<FormInput aria-label="公司新闻采集周期" type="number" min="60" max="3600" value={period} onChange={e=>setPeriod(Number(e.target.value))}/></label><label><FormInput type="checkbox" checked={auto} onChange={e=>setAuto(e.target.checked)}/>新增重要官方 / BBC事件自动快析（使用现有模型额度；每小时最多3次，宏观事件优先当前查看股票；首次回填不触发）</label><div className="news-source-settings">{sources.map((s,i)=><div key={s.id}><label><FormInput type="checkbox" checked={s.enabled} onChange={e=>setSources(v=>v.map((x,j)=>j===i?{...x,enabled:e.target.checked}:x))}/>{s.name}<small>{s.kind==='web'?'Scrapling网页':'RSS'} · {s.scope==='macro'?'市场宏观':s.scope}</small></label><label>间隔秒<FormInput type="number" min="60" max="3600" aria-label={s.name+'采集周期'} value={s.interval} onChange={e=>setSources(v=>v.map((x,j)=>j===i?{...x,interval:Number(e.target.value)}:x))}/></label></div>)}</div><fieldset className="news-web-source"><legend>添加固定公开网页（Scrapling）</legend><label>名称<FormInput aria-label="网页来源名称" value={webName} onChange={e=>setWebName(e.target.value)} maxLength={100}/></label><label>网址<FormInput aria-label="网页来源网址" value={webUrl} onChange={e=>setWebUrl(e.target.value)} placeholder="https://ir.tesla.com/press"/></label><label>新闻链接CSS选择器<FormInput aria-label="新闻链接CSS选择器" value={webSelector} onChange={e=>setWebSelector(e.target.value)} maxLength={200}/></label><label>关联范围<FormSelect aria-label="网页关联范围" value={webScope} onChange={e=>setWebScope(e.target.value)}><option value="company">当前股票 {symbol}</option><option value="macro">市场宏观</option></FormSelect></label><button type="button" title="加入本机来源列表，保存后生效" disabled={!webName||!webUrl||sources.length>=10} onClick={()=>{setSources(v=>[...v,{id:'web-'+crypto.randomUUID().slice(0,8),name:webName,url:webUrl,kind:'web',scope:webScope==='macro'?'macro':symbol,selector:webSelector,interval:300,enabled:true}]);setWebName('');setWebUrl('')}}>加入来源列表</button><p className="source-note">当前允许 Tesla IR、NVIDIA新闻/IR、Fed、BLS、BEA和BBC公开域名。保存时验证网址；不抓取内网、登录内容或受限平台。</p></fieldset><p className="source-note">监测自选和当前查看股票；长期监测某股请加入自选。本机服务运行时持续采集，不依赖资讯页。Bloomberg、X、Reddit尚未接入；SEC需要真实访问身份。来源失败会保留旧条目并显示状态。</p><button type="button" className="primary" title="保存新闻监测设置" disabled={!!busy}>保存监测设置</button></form>}
  {mode==='news'?<><div className="news-filter-bar"><button type="button" title="暂停或恢复本页事件列表自动刷新" aria-pressed={pausedNow} onClick={()=>setPaused({symbol,value:!pausedNow})}>{pausedNow?'恢复更新':'暂停更新'}</button>{incoming>0&&keptEvents&&<button type="button" onClick={()=>{setSnapshot({symbol,events:payloadEvents});setDisplayLimit(40)}} title="展开新到消息列表（本机已采集）">查看 {incoming} 条新消息</button>}<FormInput aria-label="搜索个股事件" placeholder="关键词或来源" value={search} onChange={e=>setSearch(e.target.value)}/><label><FormInput type="checkbox" checked={savedOnly} onChange={e=>setSavedOnly(e.target.checked)}/>只看收藏</label><label>观察窗口<FormSelect aria-label="新闻观察窗口" value={windowDays} onChange={e=>setWindowDays(e.target.value)}><option value="1">近24小时</option><option value="7">近7天</option><option value="30">近30天</option></FormSelect></label><label>影响范围<FormSelect aria-label="新闻影响范围" value={scope} onChange={e=>setScope(e.target.value)}><option value="all">公司与宏观</option><option value="company">当前标的</option><option value="underlying">底层公司</option><option value="macro">宏观关联</option><option value="theme">主题关键词关联</option></FormSelect></label><button type="button" className="primary" title="快析可能计费；未设日额时仅读取已有结果" disabled={!ready||!!busy||funding.allowed&&!!(activeQuick||quickHandoff)} aria-describedby={'news-budget-state-'+symbol} onClick={()=>funding.allowed?action('quick',{event_ids:selected}):readQuickCache()}>{funding.allowed?(quickHandoff?'快析结果读取中…':activeQuick?'快速解析运行中…':selected.length?`解析选中 ${selected.length} 条`:'解析最近事件'):'读取已有快析'}</button>{activeQuick&&activeQuick.id!==quickHandoff?.id&&<button type="button" title="停止当前快析任务" disabled={busy==='cancel'} onClick={()=>cancelJob('quick',activeQuick.id)}>停止快析</button>}</div>
  <p className="source-note">筛选仅限当前已加载的 {events.length} 条事件，并非全部历史消息。标题 / RSS摘要先显示；关联路径是待核查条件。模型快析按需生成，首次回填与没有发布时间的条目不标为新突发。</p>
  {reader&&reader.symbol===symbol&&<EventReader event={reader.event} symbol={symbol} onClose={()=>setReader(null)}/>}<div className="news-event-list">{visible.slice(0,displayLimit).map(e=><article key={e.event_id} className="news-event"><div className="news-event-meta"><label><FormInput type="checkbox" aria-label={'选择事件 '+e.title} checked={selected.includes(e.event_id)} disabled={!selected.includes(e.event_id)&&selected.length>=6} onChange={()=>setSelected(v=>v.includes(e.event_id)?v.filter(x=>x!==e.event_id):[...v,e.event_id])}/>{e.label}</label><span className={e.priority==='high'?'event-high':''}>{e.verification}</span>{e.backfill&&<span>首次回填</span>}{e.source_status!=='ok'&&<span>{e.source_status==='partial'?'来源部分可用':'来源待恢复'}</span>}</div><button className="event-open" title={"打开原文" + SOFT_SHIFT_COPY_TITLE_TAIL} onClick={async(ev)=>{if(ev.shiftKey){try{await navigator.clipboard.writeText(`${e.title}${e.published_at?` · ${dateTime(e.published_at)}`:''}`)}catch{};return}setReader({symbol,event:e})}}><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(ev)=>{if(!ev.shiftKey)return;try{await navigator.clipboard.writeText(String(e.title||''))}catch{}}} onKeyDown={async(ev)=>{if(ev.key==='Enter'&&ev.shiftKey){try{await navigator.clipboard.writeText(String(e.title||''))}catch{}}}}>{e.title}</span></h3></button><NewsImpactBadges event={e} symbols={[symbol]}/><p>{e.pathway}</p><small>{e.association_note} · 发布 {e.published_at?dateTime(e.published_at):'未提供'} · 首次发现 {dateTime(e.first_seen_at)}（北京）</small><details><summary title="展开该事件来源与证据">{e.sources.length} 个来源与证据</summary>{e.sources.map((s:any,i:number)=><a key={i} href={s.url} target="_blank" rel="noreferrer">{s.source}</a>)}{e.excerpt&&<p>{e.excerpt}</p>}</details></article>)}</div>{visible.length>0&&<div className="news-list-progress"><p role="status" aria-live="polite">已显示 {shownCount} / {visible.length} 条匹配事件</p>{shownCount<visible.length&&<button type="button" title="加载下一批匹配事件" onClick={()=>setDisplayLimit(limit=>Math.min(limit+40,visible.length))}>显示接下来 {Math.min(40,visible.length-shownCount)} 条事件</button>}</div>}{!visible.length&&<div className="empty" role="status">{payloadEvents?<>当前窗口暂无匹配条目；可查看来源状态或扩大观察窗口。 <button type="button" className="news-widen-hit" title="放宽到近30天并清空筛选" onClick={()=>{setWindowDays('30');setSearch('');setSavedOnly(false);setScope('all')}}>放宽窗口</button> <PathCtas chartPrimary="overview" /></>:result.error?<>新闻状态读取失败，当前标的没有可用事件；不沿用其它股票的内容。 <PathCtas chartPrimary="overview" /></>:<>正在读取后台新闻… <PathCtas hideChart chartPrimary="overview" /></>}</div>}
  {quick&&<section className="news-impact-report"><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{const t=`${lookupReport?'已读取的快析':'最近快速解析'} · ${states[quickHandoff&&quick.id===quickHandoff.id?quickHandoff.status:quick.status]}`;await navigator.clipboard.writeText(t)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{const t=`${lookupReport?'已读取的快析':'最近快速解析'} · ${states[quickHandoff&&quick.id===quickHandoff.id?quickHandoff.status:quick.status]}`;await navigator.clipboard.writeText(t)}catch{}}}}>{lookupReport?'已读取的快析':'最近快速解析'} · {states[quickHandoff&&quick.id===quickHandoff.id?quickHandoff.status:quick.status]}</span></h3>{quick.persistence_note&&<p className="notice" role="status">{quick.persistence_note}{quick.persistence_status==='pending'&&<button type="button" title="重试保存快析结果到本机" disabled={!!busy} onClick={()=>saveQuick(quick.id)}>重试保存结果</button>}</p>}{quick.admission_warning&&<p className="notice" role="status">此历史解析引用了现已过滤的报价／图表／转换页面，需重新核验；旧报告保留原样。<PathCtas hideChart chartPrimary="overview" /></p>}{quick.coverage&&<p className="source-note" role="status" title={coverageTitle(quick.coverage)}>{coverageText(quick.coverage)}{quick.coverage_derived?' · 历史报告覆盖为只读补算，未写库、未产生费用':''}。</p>}<small>{dateTime(quick.finished_at||quick.created_at)}（北京） · {quick.model||'现有模型'}</small>{quick.error&&<p role="alert">解析未完成：{quick.error}，可以重试。<PathCtas hideChart chartPrimary="overview" /></p>}{quick.result&&<><p>{quick.result.summary}</p>{[['facts','报道事实与核实'],['scenarios','影响路径与条件场景']].map(([key,label])=><div key={key}><h4>{label}</h4>{quick.result[key]?.map((p:any,i:number)=><article key={i}><strong>{p.claim}</strong><p>{p.pathway}</p><small>时间尺度：{p.horizon} · 下一次确认：{p.confirmation}</small><div>{p.evidence_ids.map((id:string)=>{const e=quick.evidence?.events?.find((x:any)=>x.event_id===id);return e?<a key={id} href={e.url} target="_blank" rel="noreferrer">{e.title}</a>:<span key={id}>证据 {id}</span>})}</div></article>)}</div>)}<h4>证据缺口</h4><ul>{quick.result.limitations.map((x:string,i:number)=><li key={i}>{x}</li>)}</ul></>}</section>}</>:
  <section className="news-deep">{data?.deep_reports?.length>0&&<label>已保存报告<FormSelect aria-label="选择已保存深度报告" value={deepId||deep.id} onChange={e=>{deepChoice.current++;setDeepId(e.target.value)}}>{data.deep_reports.map((r:any)=><option key={r.id} value={r.id}>{dateTime(r.created_at)} · {states[r.status]}</option>)}</FormSelect></label>}<p>使用已采集公司消息、宏观公告、取得的官方正文片段与行情证据进行深研；Dexter外部源未配置时使用已采集证据包解析。分析当日 / 一周 / 一月的条件方向、趋势与波动形态，缺失共识和财报数字会明确标记。</p><label htmlFor={'news-question-'+symbol}>研究重点（可选）</label><FormTextarea id={'news-question-'+symbol} value={question} maxLength={1200} onChange={e=>{setQuestion(e.target.value);localStorage.setItem('marketpilot-news-draft:'+symbol,e.target.value)}} placeholder={'例如：财报、经营数据与利率如何影响'+symbol+'，分别分析短期波动和季度盈利假设。'}/><div className="news-deep-actions"><button type="button" className="primary" title="深度解析可能计费" disabled={!ready||!!busy||activeDeep||!funding.allowed} aria-describedby={'news-budget-state-'+symbol} onClick={()=>action('deep',{event_ids:selected,question})}>{activeDeep?'深度研究运行中…':'生成深度解析'}</button>{activeDeep&&<button type="button" title="停止当前深度解析任务" disabled={busy==='cancel'} onClick={()=>cancelJob('deep',deepId||deep.id)}>停止深研</button>}<button type="button" title="打开研究台做回测验证（不自动下单）" onClick={onBacktest}>验证策略假设 / 回测</button></div><p className="source-note">生成报告使用现有模型额度；原始证据先入库，结果绑定当前股票并保留。走势场景和概率需要历史样本验证。</p>{deepReport?<><TaskTrust task={deepReport}/><div className="news-task-status" role="status">{states[deepReport.status]} · {deepReport.stage} · {dateTime(deepReport.created_at)}（北京）</div>{deepReport.result?.data?.structured&&!deepReport.evidence?.find((e:any)=>e.tool==='get_price_history')?.result?.data?.historical_risk&&<p className="notice" role="status">此报告生成于历史波动率输入补充之前，关于实现波动趋势的表述未验证，可重新生成。<PathCtas hideChart chartPrimary="overview" /></p>}{deepReport.result?.data?.analysis_engine&&<p className="source-note">解析引擎：{deepReport.result.data.analysis_engine} · {deepReport.result.data.scope}</p>}{deepReport.result?.data?.validation_note&&<p className="source-note">{deepReport.result.data.validation_note}</p>}{deepReport.result?.data?.validation_issues?.map((issue:string,i:number)=><p key={i} className="notice" role="status">{issue}{' '}
<PathCtas hideChart chartPrimary="overview" /></p>)}{deepReport.result?.data?.answer?<div className="news-deep-report"><Markdown remarkPlugins={[remarkGfm]} skipHtml components={{a:({children,href})=><a href={href} target="_blank" rel="noreferrer">{children}</a>,img:({alt})=><span>{alt||'报告图片'}</span>}}>{deepReport.result.data.answer}</Markdown></div>:deepReport.result&&<p role="alert">{deepReport.result.data?.reason||'未返回可显示的报告，请查看证据缺口并重试。'}<PathCtas hideChart chartPrimary="overview" /></p>}<details><summary title="查看本次深研证据与缺口">本次研究的证据与缺口</summary>{deepReport.evidence?.map((e:any,i:number)=><div key={i}><strong>{e.tool}</strong>{e.tool==='news_intelligence_evidence'?<><ul>{e.result.events.map((v:any)=><li key={v.event_id}><a href={v.url} target="_blank" rel="noreferrer">{v.title}</a> · {v.verification}</li>)}</ul>{e.result.documents.map((d:any,i:number)=><p key={i}><a href={d.url} target="_blank" rel="noreferrer">原始材料</a>：{d.status==='unavailable'?'正文未取得 · '+d.reason:'已提取相关片段'}</p>)}<ul>{e.result.missing.map((m:string,i:number)=><li key={i}>{m}</li>)}</ul></>:<p>{e.result.source} · {e.result.status} · 源时间 {dateTime(e.result.timestamp)}</p>}</div>)}</details></>:<div className="empty">尚无该股新闻深研报告。选择事件后生成；已有消息仍可在当日舆情页查看。 <PathCtas chartPrimary="overview" /></div>}{task.error&&<p role="alert">报告刷新失败：{task.error}<PathCtas hideChart chartPrimary="overview" /></p>}</section>}
  <details className="news-source-health"><summary title="查看来源健康与访问缺口">来源健康与访问缺口</summary><div>{data?.sources.map((s:any)=><p key={s.id} title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();const st=s.status==='ok'?'抓取成功':s.status==='partial'?'部分条目可用':s.status==='unavailable'?'暂不可用':s.status==='disabled'?'已暂停':s.status==='stale'?'陈（保留原成功时点）':s.status==='filtered'?'仅返回非新闻页面，已过滤':'待首次采集';void navigator.clipboard?.writeText(`${s.name} · ${st} · 最近成功 ${dateTime(s.last_success)}`)}}><strong>{s.name}</strong> · {s.status==='ok'?'抓取成功':s.status==='partial'?'部分条目可用':s.status==='unavailable'?'暂不可用':s.status==='disabled'?'已暂停':s.status==='stale'?'陈（保留原成功时点）':s.status==='filtered'?'仅返回非新闻页面，已过滤':'待首次采集'} · 最近成功 {dateTime(s.last_success)}（北京）{s.invalid_entries>0&&` · ${s.invalid_entries} 条格式异常已跳过`}{sourceError(s)}</p>)}</div><ul>{data?.limitations.map((x:string,i:number)=><li key={i} title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(String(x||''))}}>{x}{String(x||'').includes('额度')||String(x||'').includes('日金额')?<> <button type="button" className="ghost" title="打开本机日金额控制（设置后才允许收费模型）" onClick={(ev)=>{ev.stopPropagation();const el=document.querySelector('.llm-budget');if(el instanceof HTMLDetailsElement)el.open=true;el?.scrollIntoView({behavior:'smooth',block:'nearest'})}}>打开费用控制</button></>:null}</li>)}</ul></details>
  </>}
 </section>;
}
