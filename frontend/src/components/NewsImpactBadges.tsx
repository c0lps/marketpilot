import PathCtas from './PathCtas';
import {SOFT_SHIFT_COPY_TAIL} from './SoftPathExits';
const directions:Record<string,string>={positive:'可能偏利多',negative:'可能偏利空',mixed:'影响分化',uncertain:'方向待判断'};
const levels:Record<string,string>={high:'高',medium:'中',low:'低',unknown:'待定'};
const actions:Record<string,string>={verify:'待核实',archive:'历史资料·7天观察窗',watch:'条件观察',deep_research_candidate:'深研候选·需手动发起'};
const basisLabel=(p:any)=>p.basis==='model_excerpt'?'模型摘要评估':'规则初筛';
const actionLabel=(p:any)=>actions[p.analysis_action]||'';
// A gated item keeps the model's number as a candidate only: it must not read as a confirmed direction.
const candidateText=(p:any)=>p.direction==='uncertain'&&p.candidate_direction&&p.candidate_direction!=='uncertain'?((p.basis==='model_excerpt'?'模型候选 · ':'规则候选 · ')+(directions[p.candidate_direction]||'方向待判断')):'';
const noteText=(p:any)=>[p.association,basisLabel(p),actionLabel(p)].filter(Boolean).join(' · ');
const impactTitle=(p:any)=>`${candidateText(p)||directions[p.direction]||'方向待判断'}\n${p.candidate_reason||p.reason}\n时间尺度：${p.horizon}\n${noteText(p)} · 未经价格幅度校准${p.analysis_note?'\n'+p.analysis_note:''}`;
const impactClass=(p:any)=>p.direction==='positive'?'up':p.direction==='negative'?'down':p.magnitude==='high'?'amber':'';
export default function NewsImpactBadges({event,symbols,compact=false}:{event:any;symbols?:string[];compact?:boolean}){
 const impacts=(event.stock_impacts||[]).filter((p:any)=>!symbols||symbols.includes(p.ticker));
 const gated=impacts.some((p:any)=>['verify','archive'].includes(p.analysis_action));
 if(compact){
  if(!impacts.length)return <span className="news-impact-labels news-impact-compact" aria-label="对关注股票的可能影响"><span className="news-impact-badge muted">本组自选暂无影响标记</span> <PathCtas extras={['inbox']} chartPrimary="overview" /></span>;
  const shown=impacts.slice(0,2);
  return <span className="news-impact-labels news-impact-compact" aria-label="对关注股票的可能影响">{shown.map((p:any)=><span key={p.ticker} role="button" tabIndex={0} className={'news-impact-badge '+impactClass(p)} title={(impactTitle(p)||'')+SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${p.ticker} ${candidateText(p)||directions[p.direction]||''} ${levels[p.magnitude]||''} ${actionLabel(p)||basisLabel(p)||''}`.trim();try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const line=`${p.ticker} ${candidateText(p)||directions[p.direction]||''} ${levels[p.magnitude]||''} ${actionLabel(p)||basisLabel(p)||''}`.trim();try{await navigator.clipboard.writeText(line)}catch{}}}}><b>{p.ticker}</b> {candidateText(p)||directions[p.direction]||'方向待判断'}<em>{levels[p.magnitude]||'待定'}</em><i>{actionLabel(p)||basisLabel(p)}</i></span>)}{impacts.length>shown.length&&<span className="news-impact-badge muted">+{impacts.length-shown.length} 只</span>}<span className="news-impact-note">{gated?'含待核实/历史资料项，不是确认方向':'初筛/摘要评估，待核实'}</span></span>;
 }
 return <span className="news-impact-labels" aria-label="对关注股票的可能影响">{impacts.length?<>{impacts.map((p:any)=><span key={p.ticker} role="button" tabIndex={0} className={'news-impact-badge '+impactClass(p)} title={(impactTitle(p)||'')+(p.analyzed_at?'\n分析于 '+new Date(p.analyzed_at).toLocaleString('zh-CN'):'')+SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${p.ticker} ${candidateText(p)||directions[p.direction]||''} ${levels[p.magnitude]||''} ${actionLabel(p)||basisLabel(p)||''}`.trim();try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const line=`${p.ticker} ${candidateText(p)||directions[p.direction]||''} ${levels[p.magnitude]||''} ${actionLabel(p)||basisLabel(p)||''}`.trim();try{await navigator.clipboard.writeText(line)}catch{}}}}><b>{p.ticker}</b> {candidateText(p)||directions[p.direction]||'方向待判断'}<em>潜在影响 {levels[p.magnitude]||'待定'}</em><i>{[basisLabel(p),actionLabel(p)].filter(Boolean).join(' · ')}</i></span>)}<span className="news-impact-reason">{[...new Set(impacts.map((p:any)=>p.analysis_note||p.reason))].slice(0,2).join(' ')}</span>{gated&&<span className="news-impact-note">待核实/历史资料项只作条件观察，不是确认方向</span>}</>:<span className="news-impact-badge">尚未确认对本组自选的影响 <PathCtas extras={['inbox']} chartPrimary="overview" /></span>}</span>;
}
