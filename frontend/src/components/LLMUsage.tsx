import {useState} from 'react';
import {SOFT_SHIFT_COPY_USAGE_SCAN} from './SoftPathExits';
import {useApi,dateTime} from '../lib/api';
import PathCtas from './PathCtas';

const number=(value:any,digits=2)=>typeof value==='number'&&Number.isFinite(value)?value.toLocaleString('en-US',{maximumFractionDigits:digits}):'—';
const purposes:Record<string,string>={news_summary:'新闻摘要',news_impact:'事件快析',news_deep:'证据深研',vibe_bridge:'Vibe 桥'};
export const modelPurposeLabel=(purpose:any)=>typeof purpose==='string'&&Object.hasOwn(purposes,purpose)?purposes[purpose]:purpose==='research'?'问答':'其他用途';
export const formatTokenCount=(value:any)=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0?value.toLocaleString('en-US'):'—';

// Only these timing keys are ever rendered. Anything else in a stored record,
// including raw request details, is ignored.
const TIMING_ITEMS=[['queue_ms','排队等待'],['reservation_ms','本地预留'],['client_ms','客户端准备'],['response_headers_ms','响应头等待'],['response_body_ms','响应体等待'],['model_http_ms','模型 HTTP 总时'],['response_parse_ms','响应解析'],['total_ms','记录总时']] as const;
export const MODEL_TIMING_FIELDS=TIMING_ITEMS.map(([key])=>key);

// Pure formatter for acceptance checks: a finite, non-negative number of
// milliseconds keeps at most 3 decimals; anything else is unknown, not zero.
export function formatModelTiming(value:any):string{
 if(typeof value!=='number'||!Number.isFinite(value)||value<0)return '—';
 return `${number(Number(value.toFixed(3)),3)} ms`;
}

export function ModelTimingDetails({record}:{record:any}){
 const timings=record&&typeof record.timings==='object'&&record.timings!==null&&!Array.isArray(record.timings)?record.timings:null;
 // Only one boundary is known today; any other scope stays unknown instead of
 // guessing what its total includes.
 const knownScope=record?.timing_scope==='queue_to_response_before_accounting';
 return <details className="desk-details" style={{marginTop:0,borderTop:0,paddingTop:0,whiteSpace:'normal',minWidth:'230px'}}>
  <summary title="展开耗时明细">耗时：{timings?'总计 '+formatModelTiming(timings.total_ms):'未记录计时'}</summary>
  <p className="source-note">请求：{dateTime(record?.timestamp)}（北京） · {modelPurposeLabel(record?.purpose)} · {typeof record?.model==='string'?record.model:'—'}</p>
  <div className="desk-metrics" style={{gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:'8px 14px',padding:'10px',marginTop:'8px'}}>
   {TIMING_ITEMS.map(([key,label])=><div key={key}><small>{label}</small><strong>{timings?formatModelTiming(timings[key]):'—'}</strong></div>)}
  </div>
  <p className="source-note">响应头等待含连接及服务端等待；响应体等待含保活、排队、生成与传输，不是首token时间。两者是模型 HTTP 总等待的子段，不能相加重复计算总时。</p>
  <p className="source-note">{knownScope?'记录总时覆盖从排队开始到响应或错误返回前，不含本行持久化与结算。':'该记录未提供已知的计时边界，不推断总时的覆盖范围。'}</p>
  {record?.status!=='ok'&&<p className="source-note">该请求失败或取消，分段只计时到异常或中止，不代表已完成响应。</p>}
  {!timings&&<p className="source-note">该记录未提供分段计时，保持未知，不回填 0。</p>}
  <p className="source-note">缓存读取原始计数：命中 {formatTokenCount(record?.usage?.prompt_cache_hit_tokens)}；未命中 {formatTokenCount(record?.usage?.prompt_cache_miss_tokens)}。缺失显示 —，不据此换算金额或比例。</p>
 </details>;
}

export default function LLMUsage(){
 const [open,setOpen]=useState(false),result=useApi(open?'/llm-usage':null,60000);
 return <details className="desk-details" onToggle={e=>setOpen(e.currentTarget.open)}><summary title="展开或收起「本机模型请求 token 记录」">本机模型请求 token 记录</summary><p className="source-note">覆盖 MarketPilot 问答、新闻摘要、事件快析、证据深研与 Vibe 桥（vibe_bridge）请求；不含原生 Dexter 及其他外部工具，历史调用无法补录，不能作为账号总账。金额只以本机保守台账为准（不是账单）；缺失用量显示 —，不在此换算或设费用上限。</p>{result.error&&<p role="alert">用量记录读取失败：{result.error} <PathCtas hideChart chartPrimary="overview" /></p>}{result.data?.record_errors>0&&<p role="alert">有 {result.data.record_errors} 次记录未能写入，台账可能不完整。{' '}
<PathCtas hideChart chartPrimary="overview" /></p>}{result.data?.items?.length?<div className="options-table-scroll"><table><thead><tr><th>请求时间（北京）</th><th>用途</th><th>模型</th><th>输入 token</th><th>输出 token</th><th>合计 token</th><th>结果</th><th>耗时</th></tr></thead><tbody>{result.data.items.map((r:any)=><tr key={r.id} title={SOFT_SHIFT_COPY_USAGE_SCAN} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${dateTime(r.timestamp)} · ${modelPurposeLabel(r.purpose)} · ${r.model||'—'} · in ${formatTokenCount(r.usage?.prompt_tokens)} out ${formatTokenCount(r.usage?.completion_tokens)}`;try{await navigator.clipboard.writeText(line)}catch{}}}><td>{dateTime(r.timestamp)}</td><td>{modelPurposeLabel(r.purpose)}</td><td>{r.model}</td><td>{formatTokenCount(r.usage?.prompt_tokens)}</td><td>{formatTokenCount(r.usage?.completion_tokens)}</td><td>{formatTokenCount(r.usage?.total_tokens)}</td><td>{r.status==='ok'?'成功':r.status==='cancelled'?'取消':'失败'}</td><td style={{textAlign:'left',minWidth:'230px'}}><ModelTimingDetails record={r}/></td></tr>)}</tbody></table></div>:<p className="source-note" role="status">{result.data?<>暂无记录；本次升级前的调用不追溯。 <PathCtas chartPrimary="overview" /></>:<>正在读取本机记录… <PathCtas hideChart chartPrimary="overview" /></>}</p>}</details>;
}
