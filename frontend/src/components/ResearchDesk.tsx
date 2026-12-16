import {FormSelect,FormTextarea} from './../lib/FormFields';
import {SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_TITLE_PLAIN} from './SoftPathExits';
import {api,useApi,dateTime} from '../lib/api';
import {memo} from 'react';
import {useEffect,useRef,useState} from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import UnifiedHistory from './UnifiedHistory';
import TradeReplay from './TradeReplay';
import ReportCatalog from './ReportCatalog';
import TaskTrust,{taskEngine} from './TaskTrust';
import ResearchPreflight from './ResearchPreflight';
import LLMBudget from './LLMBudget';
import LLMUsage from './LLMUsage';
import StorageStatus from './StorageStatus';
import {createChart,LineSeries,ColorType,type UTCTimestamp} from 'lightweight-charts';
import {ArrowUpRight,BrainCircuit,CheckCircle2,Clock3,FileText,FlaskConical,GitBranch,History,LoaderCircle,Play,Square,Workflow} from 'lucide-react';
import PathCtas from './PathCtas';

type Mode='vibe'|'dexter'|'tasks';
type Task={id:string;kind:'vibe'|'dexter'|'backtest';engine:string;ticker:string;question:string;strategy?:string;status:string;stage:string;created_at:string;finished_at?:string;elapsed_seconds:number;result?:any;evidence?:any[];actual_engine?:string;fallback?:boolean;evidence_status?:string;evidence_limitations?:string[]};
type ViewOwner={symbol:string;mode:Mode;alive:boolean;view:number;action:number;busy:boolean;read:AbortController|null};
type Owned={owner:ViewOwner;symbol:string;mode:Mode;view:number;action:number;controller:AbortController|null};
const ACTIVE=['queued','preparing','running','stopping'];
const labels:Record<string,string>={queued:'等待开始',preparing:'准备证据',running:'研究中',stopping:'停止中',completed:'已完成',failed:'失败',cancelled:'已停止',interrupted:'已中断'};
const kinds:Record<string,string>={vibe:'Vibe 策略研究',dexter:'Dexter 公司深研',backtest:'Vibe 回测'};
const strategies=[['trend','趋势跟踪'],['mean_reversion','均值回归'],['momentum','动量因子'],['event','事件驱动'],['options_flow','期权流跟随'],['ml_factor','ML 因子']];
const number=(value:any,digits=2)=>typeof value==='number'&&Number.isFinite(value)?value.toLocaleString('en-US',{maximumFractionDigits:digits}):'—';
const ratio=(value:any)=>typeof value==='number'&&Number.isFinite(value)?`${(value*100).toFixed(2)}%`:'—';

const request=api;
function ReportText({text}:{text:string}){
 return <div className="research-report"><Markdown remarkPlugins={[remarkGfm]} skipHtml components={{a:({children,href})=><a href={href} target="_blank" rel="noreferrer">{children}</a>,img:({alt})=><span>{alt||'报告图片链接'}</span>}}>{text}</Markdown></div>;
}
function Source({value}:{value:any}){
 if(!value)return null;
 return <div className="desk-provenance">{value.source} · {value.delay}<br/>{value.timestamp&&new Date(value.timestamp).toLocaleString()} · {value.status}</div>;
}
function Equity({rows}:{rows:any[]}){
 const container=useRef<HTMLDivElement>(null),state=useRef<any>(null);
 useEffect(()=>()=>{state.current?.chart.remove();state.current=null},[]);
 useEffect(()=>{
  if(!container.current)return;
  const values=rows.map(row=>({time:Math.floor(new Date(row.timestamp??row.date??row.time).getTime()/1000) as UTCTimestamp,value:Number(row.equity??row.total_value??row.value)})).filter(p=>Number.isFinite(p.time)&&Number.isFinite(p.value));
  const unique=[...new Map(values.map(p=>[p.time,p])).values()].sort((a,b)=>a.time-b.time);
  if(!unique.length)return;
  if(!state.current){const chart=createChart(container.current,{autoSize:true,height:190,layout:{background:{type:ColorType.Solid,color:'#101722'},textColor:'#8094aa'},grid:{vertLines:{color:'#1a2636'},horzLines:{color:'#1a2636'}},rightPriceScale:{borderColor:'#253144'},timeScale:{borderColor:'#253144'}});
  state.current={chart,series:chart.addSeries(LineSeries,{color:'#6ed5b2',lineWidth:2})};}
  const {chart,series}=state.current,range=chart.timeScale().getVisibleLogicalRange();series.setData(unique);if(range)chart.timeScale().setVisibleLogicalRange(range);else chart.timeScale().fitContent();
 },[rows]);
 return <div ref={container} className="equity-chart" aria-label="Vibe 真实回测资金曲线"/>;
}
function RunReport({value}:{value:any}){
 const run=value?.data||value;if(!run)return null;
 const metrics=run.metrics||{};
 return <>
  <div className="run-identity"><FileText size={16}/><div><strong>{run.run_id}</strong><small>{run.config?.codes?.join(' / ')} · {run.config?.start_date} → {run.config?.end_date}</small></div><span className="tag">历史回测</span></div>
  {Object.keys(metrics).length>0&&<><div className="desk-metrics">{[['年化收益',ratio(metrics.annual_return)],['Sharpe',number(metrics.sharpe)],['Sortino',number(metrics.sortino)],['最大回撤',ratio(metrics.max_drawdown)],['胜率',ratio(metrics.win_rate)],['盈亏比',number(metrics.profit_loss_ratio)],['交易笔数',number(metrics.trade_count,0)],['平均换手',ratio(metrics.avg_turnover)]].map(([name,v])=><div key={name}><small>{name}</small><strong>{v}</strong></div>)}</div>{run.equity_curve?.length>0&&<Equity rows={run.equity_curve}/>}<p className="source-note">指标来自该 Vibe run；生成或回测完成不代表策略已经通过一致性与样本外审核。</p></>}
  {run.walk_forward&&<details className="desk-details"><summary title="展开 walk-forward 分段结果">查看 walk-forward 分段结果</summary><pre>{JSON.stringify(run.walk_forward,null,2)}</pre></details>}
  {run.answer&&<ReportText text={run.answer}/>}
  {run.tools?.length>0&&<div className="tool-trail">{run.tools.map((tool:any,i:number)=><span key={i}>{tool.name} · {tool.status}</span>)}</div>}
  <TradeReplay run={run}/>{run.trades?.length>0&&<details className="desk-details"><summary title="展开或收起「成交记录（最多展示 200 条）」">成交记录（最多展示 200 条）</summary><pre>{JSON.stringify(run.trades,null,2)}</pre></details>}
  <Source value={value?.data?value:run}/>
 </>;
}
function ResearchDesk({mode,symbol,initialTaskId,onTaskChange,onOpenModule}:{mode:Mode;symbol:string;initialTaskId?:string;onTaskChange:()=>void;onOpenModule:(mode:string,id:string)=>void}){
 const [profile,setProfile]=useState(()=>{try{const v=localStorage.getItem('mp.research.profile');if(v)return v}catch{}return 'general'}),[context,setContext]=useState<any>(null);
 const identity=useApi('/instruments/'+symbol), instrument=identity.data;
 const [system,setSystem]=useState<any>(null),[tasks,setTasks]=useState<Task[]>([]),[runs,setRuns]=useState<any>(null),[current,setCurrent]=useState<Task|null>(null),[detail,setDetail]=useState<any>(null);
 const [question,setQuestion]=useState(''),[taskType,setTaskType]=useState<'vibe'|'backtest'>(()=>{try{const v=localStorage.getItem('mp.research.taskType');if(v==='vibe'||v==='backtest')return v}catch{}return 'vibe'}),[strategy,setStrategy]=useState(()=>{try{const v=localStorage.getItem('mp.research.strategy');if(v)return v}catch{}return 'trend'}),[filter,setFilter]=useState(()=>{try{const v=localStorage.getItem('mp.research.filter');if(v)return v}catch{}return 'all'}),[busy,setBusy]=useState(false),[error,setError]=useState(''),[viewBusy,setViewBusy]=useState(false);
 const [recoveryNotice,setRecoveryNotice]=useState(''),[recoveryVersion,setRecoveryVersion]=useState(0);
 useEffect(()=>{if(!recoveryNotice)return;const onKey=(e:KeyboardEvent)=>{if(e.key!=='Escape')return;if((e.target as HTMLElement)?.closest('input,textarea,select,[contenteditable]'))return;e.preventDefault();e.stopPropagation();setRecoveryNotice('')};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[recoveryNotice]);
 useEffect(()=>{try{localStorage.setItem('mp.research.profile',profile);localStorage.setItem('mp.research.taskType',taskType);localStorage.setItem('mp.research.strategy',strategy);localStorage.setItem('mp.research.filter',filter)}catch{}},[profile,taskType,strategy,filter]);
 const selection=useRef<string|null>(null),formStarted=useRef(false);
 const ownerRef=useRef<ViewOwner|null>(null);
 if(!ownerRef.current||ownerRef.current.symbol!==symbol||ownerRef.current.mode!==mode)ownerRef.current={symbol,mode,alive:false,view:0,action:0,busy:false,read:null};
 function owns(token:Owned,needRead=false){const scope=token.owner;return scope===ownerRef.current&&scope.alive&&token.view===scope.view&&(!needRead||(!!token.controller&&scope.read===token.controller&&!token.controller.signal.aborted))}
 function beginView(marker:string|null){const scope=ownerRef.current;if(!scope||!scope.alive||scope.symbol!==symbol||scope.mode!==mode)return null;scope.view+=1;if(scope.read){scope.read.abort();scope.read=null}selection.current=marker;setViewBusy(false);return {owner:scope,symbol,mode,view:scope.view,action:0,controller:null} as Owned}
 function beginRead(marker:string){const token=beginView(marker);if(!token)return null;const controller=new AbortController();token.controller=controller;token.owner.read=controller;setViewBusy(true);return token}
 function beginAction(){const scope=ownerRef.current;if(!scope||!scope.alive||scope.busy||scope.symbol!==symbol||scope.mode!==mode)return null;const token=beginView(selection.current);if(!token)return null;scope.action+=1;token.action=scope.action;scope.busy=true;setBusy(true);return token}
 function finishAction(token:Owned){const scope=token.owner;if(scope!==ownerRef.current||!scope.alive||token.action!==scope.action)return;scope.busy=false;setBusy(false)}
 function releaseRead(token:Owned){const scope=token.owner;if(scope!==ownerRef.current||!scope.alive||token.view!==scope.view)return;if(token.controller&&scope.read===token.controller)scope.read=null;setViewBusy(false)}
 useEffect(()=>{
  const scope=ownerRef.current;if(!scope||scope.symbol!==symbol||scope.mode!==mode)return;
  scope.alive=true;scope.view+=1;scope.busy=false;if(scope.read){scope.read.abort();scope.read=null}
  setBusy(false);setViewBusy(false);
  return()=>{scope.alive=false;scope.view+=1;scope.busy=false;if(scope.read){scope.read.abort();scope.read=null}};
 },[symbol,mode]);
 useEffect(()=>{const draft=localStorage.getItem(`marketpilot-research-draft:${mode}:${symbol}`);setQuestion(draft||(mode==='dexter'?instrument?.asset_type==='etf'?`研究 ${symbol} 的持仓暴露、发行人、费用与跟踪风险。${instrument.note} 区分事实、推断与缺失资料。`:instrument?.asset_type==='unknown'?`研究 ${symbol}，先核对资产类型，再分析相关事件与主要风险，不自动套用公司财务模板。`:`研究 ${symbol} 最近一个季度的盈利质量、现金流和主要风险，区分事实、推断与缺失资料。`:`分析 ${symbol} 的趋势与动量，给出可验证的策略假设和回测方案。`));setError('');setContext(null);try{const ctx=JSON.parse(sessionStorage.getItem('marketpilot-research-context')||'null');if(ctx?.symbol===symbol){setQuestion(ctx.question);setContext(ctx);setProfile(ctx.option_snapshot?'options':ctx.calendar_id?'event':'event')}}catch{}},[mode,symbol,instrument?.asset_type]);
 const systemRead=useApi('/workspace/status',10000),tasksRead=useApi('/tasks',10000),runsRead=useApi('/runs',10000);
 useEffect(()=>{if(systemRead.data)setSystem(systemRead.data)},[systemRead.data]);
 useEffect(()=>{if(tasksRead.data)setTasks(tasksRead.data.items)},[tasksRead.data]);
 useEffect(()=>{if(runsRead.data)setRuns(runsRead.data)},[runsRead.data]);
 useEffect(()=>{const e=systemRead.error||tasksRead.error||runsRead.error;if(e)setError(e)},[systemRead.error,tasksRead.error,runsRead.error]);
 useEffect(()=>{
  formStarted.current=false;setCurrent(null);setDetail(null);setRecoveryNotice('');
  const stored=initialTaskId||localStorage.getItem('marketpilot-active-research');
  if(!stored){beginView(null);return}
  const token=beginRead(stored);if(!token||!token.controller)return;
  const read=token.controller;
  request('/tasks/'+stored,undefined,'GET',{signal:read.signal}).then(value=>{
   if(!owns(token,true)||formStarted.current)return;
   if(value?.id!==stored)throw new Error('恢复任务编号与请求不匹配');
   if(mode!=='tasks'&&(value.engine!==(mode==='dexter'?'dexter':'vibe')||value.ticker!==symbol))return;
   setCurrent(value);if(value.kind==='backtest'){setTaskType('backtest');setStrategy(value.strategy||'trend')}
  }).catch(()=>{if(owns(token,true)&&!formStarted.current)setRecoveryNotice('未能恢复上次任务，可重试恢复，也可以直接提交新研究。')}).finally(()=>releaseRead(token));
  return()=>{read.abort();if(token.owner.read===read)token.owner.read=null};
 },[initialTaskId,mode,symbol,recoveryVersion]);
 const pollOwner=ownerRef.current,pollView=pollOwner?.view;
 const pollingId=current&&ACTIVE.includes(current.status)&&selection.current===current.id&&!busy&&!viewBusy?current.id:null;
 const activeRead=useApi(pollingId?'/tasks/'+pollingId:null,2000);
 useEffect(()=>{
  if(!pollOwner||pollOwner!==ownerRef.current||!pollOwner.alive||pollOwner.view!==pollView)return;
  if(activeRead.error){setError(activeRead.error);return}
  const value=activeRead.data;
  if(!value||value.id!==pollingId||selection.current!==pollingId)return;
  setCurrent(value);
  if(!ACTIVE.includes(value.status)){onTaskChange();setTasks(old=>old.map(row=>row.id===value.id?value:row))}
 },[activeRead.data,activeRead.error,pollingId,onTaskChange,pollOwner,pollView]);
 const engine=mode==='dexter'?'dexter':'vibe';
 const engineBusy=tasks.some(t=>t.engine===engine&&ACTIVE.includes(t.status));
 function updateQuestion(value:string){setQuestion(value);localStorage.setItem(`marketpilot-research-draft:${mode}:${symbol}`,value)}
 async function start(){
  const token=beginAction();
  if(!token)return;
  formStarted.current=true;setError('');setDetail(null);setRecoveryNotice('');
  const wanted=mode==='dexter'?'dexter':'vibe';
  try{
   const task=await request('/tasks',{kind:mode==='dexter'?'dexter':taskType,ticker:symbol,question,strategy,research_profile:profile,event_ids:context?.event_ids||[],calendar_id:context?.calendar_id,calendar_query_date:context?.calendar_query_date,option_snapshot:!!context?.option_snapshot});
   if(!owns(token))return;
   if(typeof task?.id!=='string'||!task.id.trim()||task.ticker!==token.owner.symbol||task.engine!==wanted){setError('任务回执与当前标的或引擎不匹配，请到任务历史核对。');return}
   selection.current=task.id;localStorage.setItem('marketpilot-active-research',task.id);setCurrent(task);setTasks(old=>[task,...old]);onTaskChange();
  }catch(e){if(owns(token))setError(e instanceof Error?e.message:String(e))}
  finally{finishAction(token)}
 }
 async function selectTask(id:string){
  const token=beginRead(id);
  if(!token||!token.controller)return;
  const read=token.controller;setDetail(null);setError('');
  try{const task=await request('/tasks/'+id,undefined,'GET',{signal:read.signal});if(!owns(token,true))return;if(task?.id!==id)throw new Error('报告编号与请求不匹配，请在任务历史核对。');setCurrent(task);localStorage.setItem('marketpilot-active-research',id)}
  catch(e){if(owns(token,true))setError(e instanceof Error?e.message:String(e))}
  finally{releaseRead(token)}
 }
 async function selectRun(id:string){
  const token=beginRead('run:'+id);
  if(!token||!token.controller)return;
  const read=token.controller;setCurrent(null);setError('');
  try{const result=await request('/runs/'+encodeURIComponent(id),undefined,'GET',{signal:read.signal});if(!owns(token,true))return;setDetail(result)}
  catch(e){if(owns(token,true))setError(e instanceof Error?e.message:String(e))}
  finally{releaseRead(token)}
 }
 async function cancel(){
  const target=current;
  if(!target||!ACTIVE.includes(target.status)||selection.current!==target.id)return;
  const token=beginAction();
  if(!token)return;
  setError('');
  try{
   const task=await request('/tasks/'+target.id+'/cancel',{});
   if(!owns(token))return;
   if(task?.id!==target.id||task.ticker!==target.ticker){setError('停止回执与当前任务不匹配，请到任务历史核对。');return}
   setCurrent(task);setTasks(old=>old.map(row=>row.id===task.id?task:row));onTaskChange();
  }catch(e){if(owns(token))setError(e instanceof Error?e.message:String(e))}
  finally{finishAction(token)}
 }
 const filtered=tasks.filter(t=>(mode==='tasks'||t.engine===engine)&&(filter==='all'||t.kind===filter));
 const result=current?.result;const data=result?.data||{};const resultRun=data.run;
 const text=typeof data.answer==='string'?data.answer:data.reason;
 const active=current&&ACTIVE.includes(current.status);
 return <div className="research-desk">{recoveryNotice&&<div className="notice task-recovery-notice" role="status">{recoveryNotice}<PathCtas hideChart chartPrimary="overview" afterJudgment={<>{' '}<button type="button" title="重试恢复未完成任务" onClick={()=>setRecoveryVersion(v=>v+1)}>重试恢复</button></>} /><button type="button" title="关闭任务恢复提示（Esc）" aria-keyshortcuts="Escape" aria-label="关闭任务恢复提示" onClick={()=>setRecoveryNotice('')}>×</button></div>}
  <label>研究类型<FormSelect aria-label="研究报告类型" value={profile} onChange={e=>setProfile(e.target.value)}>{[['general','通用研究'],['event','突发影响'],['financial','财报基本面'],['trend','趋势量价'],['options','期权波动'],['risk','风险情景']].map(([k,v])=><option key={k} value={k}>{v}</option>)}</FormSelect></label>{context&&<p className="source-note">已带入事件／日历／期权证据。<button type="button" onClick={()=>{setContext(null);sessionStorage.removeItem('marketpilot-research-context')}} title="清除研究关联上下文">清除关联</button></p>}<LLMBudget/><LLMUsage/><StorageStatus/><details className="engine-status-details"><summary title="展开或收起「数据与引擎状态」">数据与引擎状态</summary>  <section className="panel integrations"><div className="panel-title"><h2 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('联合工作台')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('联合工作台')}catch{}}}}>联合工作台</h2><span>一个入口 · 五个模块</span><PathCtas hideChart chartPrimary="overview" /></div><div className="integration-grid">{[['marketpilot',<CheckCircle2 size={17}/>],['vibe',<Workflow size={17}/>],['dexter',<BrainCircuit size={17}/>],['mirofish',<FlaskConical size={17}/>],['jev',<GitBranch size={17}/>]].map(([key,icon])=>{const integration=system?.integrations?.[key as string];return <div key={key as string} className="integration-card">{icon}<div><strong>{integration?.name||key as string}</strong><small>{integration?.role}</small></div><span className={'engine-state '+(integration?.available&&integration?.workflow_ready!==false?'ready':'')}>{integration?integration.workflow_ready===false?'配置待补':integration.mode==='demo'?'模拟模式':integration.available?(integration.rest_status&&integration.rest_status!=='ok'?'CLI 就绪 · REST 离线':'已就绪'):'待配置':'检查中'}</span></div>})}</div><p className="source-note">Vibe / Dexter：{system?.integrations?.model||'模型配置读取中'} · MiroFish 与 Jev 沿用各自既有配置。{mode==='dexter'&&system?.integrations?.dexter?.note}</p></section></details>
  {mode!=='tasks'&&<section className="panel research-composer"><div className="panel-title"><h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;const t=mode==='dexter'?'Dexter · 公司深度研究':'Vibe · 策略研究与回测';try{await navigator.clipboard.writeText(t)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const t=mode==='dexter'?'Dexter · 公司深度研究':'Vibe · 策略研究与回测';try{await navigator.clipboard.writeText(t)}catch{}}}}>{mode==='dexter'?'Dexter · 公司深度研究':'Vibe · 策略研究与回测'}</span></h2><span>{symbol} / US</span></div>{instrument&&<p className="source-note">{instrument.note}</p>}{mode==='vibe'&&<div className="task-mode"><button type="button" title="切换到自然语言研究模式" className={taskType==='vibe'?'active':''} onClick={()=>setTaskType('vibe')}>自然语言研究</button><button type="button" title="切换到策略回测模式（不实盘）" className={taskType==='backtest'?'active':''} onClick={()=>setTaskType('backtest')}>策略回测</button></div>}
   {mode==='vibe'&&taskType==='backtest'?<div className="backtest-config"><label>策略<FormSelect id="researchdesk-field-1" name="researchdesk-field-1" aria-label="Vibe 回测策略" value={strategy} onChange={e=>setStrategy(e.target.value)}>{strategies.map(([key,name])=><option key={key} value={key}>{name}</option>)}</FormSelect></label><p>调用既有 Vibe 引擎：日线、最近两年、初始资金 $100,000、佣金 0.05%。实际生成参数与结果将在 run 报告中展示。</p></div>:<><div className="prompt-suggestions">{(mode==='dexter'?instrument?.asset_type==='etf'?['底层资产与事件','发行人与跟踪风险','杠杆与波动风险']:['最近一个季度财报','盈利与现金流','估值及风险']:['趋势与动量','策略失效场景','研究证据审查']).map(label=><button type="button" title="填入研究问题模板" key={label} onClick={()=>updateQuestion(mode==='dexter'?`研究 ${symbol} 的${label}。${instrument?.note||'先核对资产类型。'} 引用资料日期与来源，标注缺失数据和推断。`:`针对 ${symbol} 做${label}研究，使用来源证据，给出可验证假设，不编造回测表现。`)}>{label}</button>)}</div><label className="research-input-label">研究问题<FormTextarea id="researchdesk-field-2" name="researchdesk-field-2" aria-label={mode==='dexter'?'Dexter 研究问题':'Vibe 研究问题'} value={question} onChange={e=>{setQuestion(e.target.value);localStorage.setItem(`marketpilot-research-draft:${mode}:${symbol}`,e.target.value)}} maxLength={2000}/></label></>}
   <ResearchPreflight symbol={symbol} researchProfile={profile}/>
    <div className="composer-actions"><span>会消耗现有模型额度；提交后可切换页面，任务继续运行。</span><button type="button" className="primary" title="会消耗现有模型额度；提交后可切换页面" disabled={busy||engineBusy||!system?.integrations?.[engine]?.available||(!(mode==='vibe'&&taskType==='backtest')&&!question.trim())} onClick={start}>{busy?<LoaderCircle size={14}/>:<Play size={14}/>}启动{mode==='dexter'?'深度研究':taskType==='backtest'?'回测':'策略研究'}</button></div>{mode==='dexter'&&system?.integrations?.dexter?.note&&<p className="source-note">{system.integrations.dexter.note}，报告会标记资料缺口。</p>}{engineBusy&&<p className="source-note">该引擎已有任务运行，可在任务历史中查看或停止。</p>}</section>}
  {error&&<div role="alert" className="notice research-error">{error}{' '}
<PathCtas hideChart chartPrimary="overview" /></div>}
  {(current||detail||viewBusy)&&<section className="panel research-result"><div className="panel-title"><h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{const t=current?`${current.ticker} · ${current.kind==='backtest'?kinds.backtest:taskEngine(current)}`:'Vibe · 历史 run';await navigator.clipboard.writeText(t)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{const t=current?`${current.ticker} · ${current.kind==='backtest'?kinds.backtest:taskEngine(current)}`:'Vibe · 历史 run';await navigator.clipboard.writeText(t)}catch{}}}}>{current?`${current.ticker} · ${current.kind==='backtest'?kinds.backtest:taskEngine(current)}`:'Vibe · 历史 run'}</span></h2>{current&&<span className={'task-status '+current.status}>{labels[current.status]||current.status}</span>}</div>
   {viewBusy?<div className="desk-empty"><LoaderCircle/>读取结果… <PathCtas hideChart chartPrimary="overview" /></div>:<>{current&&<><div className="task-progress">{active?<LoaderCircle className="spin" size={18}/>:<CheckCircle2 size={18}/>}<div><strong>{current.stage}</strong><small>{new Date(current.created_at).toLocaleString()} · 已用 {Math.round(current.elapsed_seconds)} 秒</small></div>{active&&<button type="button" title="停止当前研究任务" className="stop-research" disabled={busy||current.status==='stopping'} onClick={cancel}><Square size={12}/>停止研究</button>}</div>{current.question&&<details><summary title="展开或收起「本次研究问题」">本次研究问题</summary><p className="task-question">{current.question}</p></details>}</>}
    {detail?<RunReport value={detail}/>:result?<><TaskTrust task={current}/>{data.structured&&<section className="report-summary"><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('核心变化')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('核心变化')}catch{}}}}>核心变化</span></h3><p>{data.structured.summary}</p><div className="stock-strategy-grid">{data.structured.horizons?.map((h:any)=><article key={h.horizon}><h4>{h.horizon}</h4><p>{h.direction}</p><p>{h.volatility}</p><small>确认／失效：{h.confirmation}</small></article>)}</div><p>条件场景尚未完成样本外验证，依据见下方原报告。{' '}
      <PathCtas hideChart chartPrimary="overview" /></p></section>}<div className="workstation-controls"><a href={'/api/reports/'+current?.id+'/export?format=md'}>导出 Markdown</a><a href={'/api/reports/'+current?.id+'/export?format=html'}>下载打印版／另存 PDF</a><a href={'/api/reports/'+current?.id+'/export?format=json'}>导出证据包</a></div><Source value={result}/>{result.status==='partial'&&<p className="source-note">引擎已返回，但尚有未完成项；不要把本次任务计作完全验证通过。</p>}{resultRun?<RunReport value={resultRun}/>:text?<ReportText text={text}/>:<p className="source-note">暂无可展示的最终回答。请查看证据或回测记录。 <PathCtas chartPrimary="overview" /></p>}{data.safety&&<div className="readonly-note"><CheckCircle2 size={13}/>Dexter 只读研究 · {data.iterations??'—'} 次迭代 · {number((data.totalTimeMs||0)/1000)} 秒</div>}{(current?.evidence?.length??0)>0&&<details className="desk-details"><summary title="展开或收起「研究开始时的行情与指标证据」">研究开始时的行情与指标证据</summary><pre>{JSON.stringify(current.evidence,null,2)}</pre></details>}<details className="desk-details"><summary title="展开或收起「完整任务结果 JSON」">完整任务结果 JSON</summary><pre>{JSON.stringify(result,null,2)}</pre></details></>:active?<div className="desk-empty"><Clock3 size={24}/>正在运行，请等待引擎返回。任务阶段是实际状态，不显示估算完成百分比。 <PathCtas hideChart chartPrimary="overview" /></div>:<p className="source-note">任务没有最终输出，已停止或中断。 <PathCtas hideChart chartPrimary="overview" /></p>}</>}
  </section>}
  <ReportCatalog symbol={symbol} current={current} onSelect={selectTask}/>{mode==='tasks'&&<UnifiedHistory onSelect={(origin,id)=>origin==='workspace'?selectTask(id):onOpenModule(origin,id)}/>}
  <section className="panel run-library"><div className="panel-title"><h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('Vibe 回测资料库')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('Vibe 回测资料库')}catch{}}}}>Vibe 回测资料库</span></h2><span>真实 RUN / 可追溯</span></div>{runs?.data?.length?[...runs.data].sort((a,b)=>(Date.parse(b.created_at||b.end_date||'1970-01-01')-Date.parse(a.created_at||a.end_date||'1970-01-01'))||b.run_id.localeCompare(a.run_id)).map((run:any)=><button key={run.run_id} className="run-library-row" title={"打开" + SOFT_SHIFT_COPY_TAIL + " run"} onClick={async(e)=>{if(e.shiftKey){const line=`${run.run_id}${run.codes?.length?` · ${run.codes.join(' / ')}`:''}`;try{await navigator.clipboard.writeText(line)}catch{};return}selectRun(run.run_id)}}><FileText size={16}/><div><strong>{run.run_id}</strong><small>{run.codes?.join(' / ')} · {run.start_date} → {run.end_date}</small><div className="run-library-metrics">{[['Sharpe',number(run.metrics?.sharpe??run.sharpe)],['年化',ratio(run.metrics?.annual_return??run.annual_return)],['最大回撤',ratio(run.metrics?.max_drawdown??run.max_drawdown)],['胜率',ratio(run.metrics?.win_rate??run.win_rate)],['平均换手',ratio(run.metrics?.avg_turnover??run.avg_turnover)]].map(([label,value])=><span key={label}>{label} <b>{value}</b></span>)}</div></div><ArrowUpRight size={14}/></button>):<div className="desk-empty">没有可读取的 Vibe 回测记录。 <PathCtas chartPrimary="overview" /></div>}<Source value={runs}/></section>
 </div>;
}

export default memo(ResearchDesk);
