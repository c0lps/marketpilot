import {useState} from 'react';
import {api,useApi,refreshApiPrefix} from '../lib/api';
import {FormInput} from '../lib/FormFields';
import {LoaderCircle,ShieldAlert,ShieldCheck} from 'lucide-react';
import {UNKNOWN,amountText,beijingTime,pendingMeta,reasonText,statusText} from '../lib/llmBudget';
import './llmBudget.css';
import PathCtas from './PathCtas';
import {SOFT_NEWS_BUDGET_TITLE, SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_FEE_SCAN, SOFT_SHIFT_COPY_REQ_ID} from './SoftPathExits';

// One shared component for the research desk and the news page. It only reads
// local state and only changes the amount when the user explicitly saves; it
// never queries a provider balance, never auto-configures an amount and never
// clears the review flag on its own. Amounts shown here are conservative local
// reservations, not a provider bill.
export default function LLMBudget(){
 const result=useApi('/llm-budget',60000);
 const [draft,setDraft]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[error,setError]=useState('');
 const data=result.data;
 const review=data?.needs_review===true;
 const pending=pendingMeta(data);
 async function save(){
  setBusy(true);setNotice('');setError('');
  try{
   await api('/llm-budget',{daily_limit_cny:Number(draft)},'POST');
   setNotice(review?'已按保守记账保存本机日金额；待核记录保留，未核实平台账单。':'已保存本机日金额；刷新后立即生效。');
   setDraft('');refreshApiPrefix('/llm-budget');refreshApiPrefix('/llm-usage');
  }catch(e){setError(e instanceof Error?e.message:String(e))}finally{setBusy(false)}
 }
 return <details className="desk-details llm-budget"><summary title="展开或收起「本机模型费用控制（保守预留）」">本机模型费用控制（保守预留）</summary>
  {result.error&&<p role="alert">费用台账读取失败：{result.error}{' '}
<PathCtas hideChart chartPrimary="overview" /></p>}
  {!data?<p className="source-note">正在读取本机台账… <PathCtas hideChart chartPrimary="overview" /></p>:<>
   <p className="source-note">{data.disclaimer} 日界 {data.day}（{data.day_boundary}）。金额未设置时拒绝所有收费请求，新闻采集与缓存读取不受影响。</p>
   {!data.configured&&<p className="notice" role="status"><ShieldAlert size={13}/> 尚未设置日金额：当前所有收费模型请求都会被拒绝，直至显式设置。 <PathCtas hideChart extras={['inbox']} chartPrimary="overview" /></p>}
   {data.paused&&<p className="notice" role="status"><ShieldAlert size={13}/> 日金额为 0：收费请求已暂停。 <PathCtas hideChart extras={['inbox']} chartPrimary="overview" /></p>}
   {review&&<p className="notice" role="alert"><ShieldAlert size={13}/> 存在无法核实的保守计费记录；需重新保存日金额后才能继续收费请求。{' '}<button type="button" className="sj-linkish" title={SOFT_NEWS_BUDGET_TITLE} onClick={()=>{try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'inbox'}))}catch{}}}>看舆情设日额</button><PathCtas hideChart chartPrimary="overview" /></p>}
   <div className="desk-metrics">{[
     ['日金额',data.configured?amountText(data.daily_limit):'未设置'],
     ['当日已计',amountText(data.charged_today)],
     ['当日保守未知',amountText(data.uncertain_today)],
     ['未结预留',amountText(data.reserved_open)],
     ['剩余预留',data.remaining===null?UNKNOWN:amountText(data.remaining)],
   ].map(([label,value])=><button type="button" key={label} title={SOFT_SHIFT_COPY_FEE_SCAN} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${label} ${value}`)}catch{}}}><small>{label}</small><strong>{value}</strong></button>)}</div>
   <button type="button" className="ghost" title="复制本机费用一行" onClick={async()=>{const line=`日金额 ${data.configured?amountText(data.daily_limit):'未设置'} · 已计 ${amountText(data.charged_today)} · 剩余 ${data.remaining===null?UNKNOWN:amountText(data.remaining)}`;try{await navigator.clipboard.writeText(line)}catch{}}}>复制费用扫读</button>
   <form onSubmit={e=>{e.preventDefault();save()}}>
    <label>设置本机日金额（人民币，0 暂停，上限 1000）
     <FormInput aria-label="本机日金额" inputMode="decimal" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="例如 20"/>
    </label>
    <button disabled={busy||draft.trim()===''||!Number.isFinite(Number(draft))||Number(draft)<0||Number(draft)>1000} type="submit" title={review?'按保守记账保存本机日金额（非平台余额）':'保存本机日金额（非平台余额）'}>{busy?<LoaderCircle size={13}/>:<ShieldCheck size={13}/>}{review?'按保守记账保存日金额':'保存日金额'}</button>
   </form>
   {review&&<p className="source-note llm-budget-review-note">保存只表示接受保守记账、允许按日额恢复收费请求；不表示已核实平台账单，也不会改写任何历史待核条目。</p>}
   {notice&&<p role="status" className="source-note">{notice}<PathCtas hideChart chartPrimary="overview" /></p>}{error&&<p role="alert">{error}<PathCtas hideChart chartPrimary="overview" /></p>}
   <p className="source-note">已保存金额不是平台账户余额，也不能阻止其他工具直连模型；原生 Dexter 与本台账之外的调用不在覆盖范围内。历史调用余额由平台账单为准，本机无法补录。本面板仅显示 MarketPilot 服务当前台账，不合并 DSH、其他工具或隔离实验账本。</p>
   <section className="llm-budget-pending" aria-label="所有日期待核记录">
    <h3 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`所有日期待核记录（${pending.label}）`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`所有日期待核记录（${pending.label}）`)}catch{}}}}>所有日期待核记录（{pending.label}）</h3><PathCtas hideChart chartPrimary="overview" />
    {pending.truncated&&<p className="notice" role="status">{pending.totalKnown?`待核记录共 ${pending.total} 条，超过单次展示上限 ${data.pending_unknown_limit??50} 条；以下列出最近 ${pending.shown} 条，全部按保守金额计入。`:'待核记录尚未完整返回；下方仅列出当前可读取的记录。'} <PathCtas hideChart chartPrimary="overview" /></p>}
    {pending.shown===0?<p className="source-note">{pending.totalKnown&&pending.total===0?'所有日期均无待核记录。':'待核记录尚未完整返回，不能据此判断为零。'}{' '}<PathCtas hideChart chartPrimary="overview" /></p>:
     <div className="options-table-scroll llm-budget-pending-scroll">
      <table className="llm-budget-pending-table"><thead><tr><th>本机请求ID</th><th>请求时间（北京）</th><th>账本日</th><th>模型</th><th>用途</th><th>状态</th><th>保守预留</th><th>本机记录金额</th><th>原因</th></tr></thead>
       <tbody>{pending.items.map((row:any,index:number)=><tr key={row?.id?String(row.id):index}>
        <td className="llm-budget-id" title={SOFT_SHIFT_COPY_REQ_ID} onClick={async(e)=>{if(!e.shiftKey||!row?.id)return;try{await navigator.clipboard.writeText(String(row.id))}catch{}}}>{row?.id?String(row.id):UNKNOWN}</td>
        <td>{beijingTime(row?.created)}</td>
        <td>{row?.day?String(row.day):UNKNOWN}</td>
        <td>{row?.model?String(row.model):UNKNOWN}</td>
        <td>{row?.purpose?String(row.purpose):UNKNOWN}</td>
        <td>{statusText(row?.status)}</td>
        <td>{amountText(row?.reserved_cny)}</td>
        <td>{amountText(row?.settled_cny)}</td>
        <td className="llm-budget-reason">{reasonText(row?.reason_code)}</td>
       </tr>)}</tbody>
      </table>
     </div>}
    <p className="source-note">待核金额为保守预留或本机记录值，不是平台账单；请人工核对平台实际扣费。</p>
   </section>
   {data.recent?.length>0&&<div className="options-table-scroll"><table><thead><tr><th>模型</th><th>用途</th><th>预留</th><th>结算</th><th>状态</th></tr></thead><tbody>{data.recent.map((row:any)=><tr key={row.id}><td>{row.model}</td><td>{row.purpose||UNKNOWN}</td><td>{amountText(row.reserved_cny)}</td><td>{row.settled_cny===null||row.settled_cny===undefined?UNKNOWN:amountText(row.settled_cny)}</td><td>{statusText(row.status)}</td></tr>)}</tbody></table></div>}
   <p className="source-note">价格表核对于 {data.pricing_checked_at}：{Object.entries(data.pricing||{}).map(([model,price]:any)=>`${model} 命中${price.cache_hit}/未命中${price.cache_miss}/输出${price.output} 元每百万`).join('；')}。</p>
  </>}
 </details>;
}
