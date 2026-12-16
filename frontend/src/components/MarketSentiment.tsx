import PathCtas from './PathCtas';
import {SOFT_SHIFT_COPY_NEWLINE} from './SoftPathExits';
type Diagnostic={provider:string;code:string;message:string;retry_after_seconds?:number};
type Input={symbol:string;timestamp?:string|null;as_of?:string;source?:string};
type Indicator={id:string;label:string;unit:string;value?:number|null;change?:number|null;change_pct?:number|null;status?:string;source?:string;timestamp?:string|null;retrieved_at?:string;as_of?:string;delay?:string;contract?:string;note?:string;inputs?:Input[];diagnostics?:Diagnostic[];fallback?:{from:string;reason:string};observation_basis?:string};
type Result={data?:{items?:Indicator[]}};
const defaults=[['vix','VIX 恐慌指数','点'],['term','VIX / VIX3M','倍'],['credit','高收益债 HYG','$']];
function signed(v:number,digits=2){return `${v>0?'+':''}${v.toFixed(digits)}`}
export function Cards({items,error,sentiment=false,onSelect}:{items:(Indicator&{sentiment?:boolean})[];error:string;sentiment?:boolean;onSelect?:(i:any)=>void}){
 return <>{items.map(i=>{
  const useSentiment=i.sentiment??sentiment;
  const valid=typeof i.value==='number'&&Number.isFinite(i.value),isYield=!useSentiment&&i.unit==='%';
  const delta=isYield&&typeof i.change==='number'?i.change*100:i.id==='credit'||!useSentiment?i.change_pct:i.change;
  const changeTone=typeof delta==='number'&&Number.isFinite(delta)?delta>0?'up':delta<0?'down':'':'';
  const diagnostics=i.diagnostics||[],rateLimited=diagnostics.some(d=>['rate_limited','source_backoff'].includes(d.code));
  const issue=rateLimited?'来源限流退避':diagnostics[0]?.message;
  const state=!valid?(issue|| (i.status==='unavailable'?'暂不可用':error?'获取失败':'等待来源')):i.status==='stale'?'陈·保留原时间':i.fallback?'备用来源':null;
  const daily=i.observation_basis==='daily_close',hint=daily?`${state||'日收盘'} · ${i.as_of||'日期未知'} 日收盘`:state;
  const detail=diagnostics.map(d=>`${d.provider}：${d.message}${d.retry_after_seconds?`（本次观察退避 ${d.retry_after_seconds} 秒）`:''}`).join('\n');
  const sourceHint=`${i.note||''}\n${i.contract||''}\n来源 ${i.source||'未知'}\n${daily?`交易日期 ${i.as_of||'未知'}；精确成交时点未提供`: `源时间 ${i.timestamp||'未知'}`} · ${i.delay||'延迟未验证'} \u00b7 \u83b7\u53d6 ${i.retrieved_at||'\u672a\u63d0\u4f9b'}${i.fallback?`\n${i.fallback.from} 降级至当前来源`:''}${detail?'\n'+detail:''}${i.inputs?`\n输入证据：${i.inputs.map(x=>x.symbol+' '+(x.timestamp||x.as_of||'时点未知')+' '+(x.source||'')).join('；')}`:''}`;
  return <div key={i.id} className="sentiment-tile" role={onSelect?"button":undefined} tabIndex={onSelect?0:undefined} onClick={async(e)=>{if(e.shiftKey){const line=`${i.label} ${valid?(i.value as number):'—'} ${i.unit||''} ${hint||''}`.trim();try{await navigator.clipboard.writeText(line)}catch{};return}onSelect?.(i)}} onKeyDown={async e=>{if((e.key==='Enter'||e.key===' ')&&e.shiftKey){e.preventDefault();const line=`${i.label} ${valid?(i.value as number):'—'} ${i.unit||''} ${hint||''}`.trim();try{await navigator.clipboard.writeText(line)}catch{};return}if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect?.(i)}}} title={(onSelect?"点击打开 · ":"")+SOFT_SHIFT_COPY_NEWLINE+sourceHint} aria-label={`${i.label}，${sourceHint}`}>
   <span>{i.label}</span><strong className={changeTone}>{valid? (i.id==='breadth'?signed(i.value as number):(i.value as number).toFixed(i.id==='term'||i.id==='DX-Y.NYB'||isYield?3:['EURUSD=X','GBPUSD=X','CHF=X'].includes(i.id)?4:2)):'—'}<em>{i.unit}</em></strong>
   {typeof delta==='number'&&Number.isFinite(delta)&&<b className={changeTone}>{signed(delta,i.id==='term'?3:isYield?1:2)}{isYield?'bp':i.id==='credit'||!useSentiment?'%':i.unit}</b>}
   {hint&&<small className="indicator-hint">{hint}{i.status==='stale'&&issue?` · ${issue}`:valid&&rateLimited?' · 主源限流':''}</small>}
  </div>
 })}</>;
}
export function SentimentCards({value,error}:{value:Result|null;error:string}){return <Cards sentiment error={error} items={value?.data?.items?.filter(i=>i.id!=='breadth')||defaults.map(([id,label,unit])=>({id,label,unit,status:'loading'}))}/>}
export function MarketIndicatorRow({kind,value,error}:{kind:'futures'|'monetary';value:Result|null;error:string}){
 return <section className="indicator-row" aria-label={kind==='futures'?'期货市场指标':'美国货币指标'}><div className="ticker-strip">{value?.data?.items?<Cards items={value.data.items} error={error}/>:<span className="muted">{error||'正在连接行情…'}{' '}<PathCtas hideChart extras={['trends']} chartPrimary="overview" /></span>}</div></section>;
}
