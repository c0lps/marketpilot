import PathCtas from './PathCtas';
import {SOFT_SHIFT_COPY_PLAIN} from './SoftPathExits';

export function taskEngine(task:any){
 const actual=task?.actual_engine||task?.result?.data?.analysis_engine;
 return actual==='MarketPilot evidence reasoning'?'MarketPilot 证据深研':actual==='Dexter'?'Dexter':actual==='Vibe-Trading'?'Vibe':actual==='not_started'?'尚未执行':actual&&actual!=='not_recorded'?actual:'实际引擎未记录';
}
export default function TaskTrust({task}:{task:any}){
 if(!task)return null;
 const gaps=task.evidence_limitations||[], limited=task.evidence_status==='limited'||task.result?.status==='partial';
 return <div className="task-trust" role="status"><strong title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(`${task.ticker} · ${taskEngine(task)}${task.fallback?' · 已回退':''} · 执行状态：${task.status==='completed'?'结果已返回':task.status==='failed'?'失败':'以任务进度为准'} · 证据：${limited?'存在缺口':'未完成充分性审核'}`)}}>{task.ticker} · {taskEngine(task)}{task.fallback?' · 已回退':''}</strong><span title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(`执行状态：${task.status==='completed'?'结果已返回':task.status==='failed'?'失败':'以任务进度为准'} · 证据：${limited?'存在缺口':'未完成充分性审核'}`)}}>执行状态：{task.status==='completed'?'结果已返回':task.status==='failed'?'失败':'以任务进度为准'} · 证据：{limited?'存在缺口':'未完成充分性审核'}</span>{limited&&<details><summary title="查看资料缺口">查看资料缺口（{gaps.length||'以报告为准'}）</summary>{gaps.map((gap:string,i:number)=><p key={i}>{gap}</p>)}</details>} <PathCtas hideChart chartPrimary="overview" /></div>;
}
