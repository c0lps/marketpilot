import {useApi} from '../lib/api';
import {SOFT_SHIFT_COPY_QUALITY, SOFT_SHIFT_COPY_STAGE} from './SoftPathExits';
import FinancialResearchPreview from './FinancialResearchPreview';
import PathCtas from './PathCtas';

const ASSET_LABELS:Record<string,string>={etf:'ETF',company:'公司',unknown:'身份未确认'};
const STATE_LABELS:Record<string,string>={available:'已有只读契约',partial:'覆盖不完整',gap:'未接入'};
const STAGE_LABELS:Record<string,string>={ready:'可进行',needs_confirmation:'需先确认身份',blocked_pending_evidence:'待补证据'};
const TEMPLATE_LABELS:Record<string,string>={company_financials:'公司财务',underlying_company_financials:'底层公司财务',fund_holdings_issuer:'基金持仓/发行人',sector_exposure:'板块暴露'};
const READINESS_LABELS:Record<string,string>={
  ready:'契约就绪',
  needs_identity:'待确认身份',
  blocked_pending_evidence:'待补证据',
  partial_coverage:'覆盖不完整',
};


/** 挂载仅读本地预检；财务选段由独立按钮显式读取，不启动任务或模型。 */
export default function ResearchPreflight({symbol,researchProfile='general'}:{symbol:string;researchProfile?:string}){
 const {data,error}=useApi(`/research-preflight/${symbol}?research_profile=${researchProfile}`,600000);
 // 免费财务核对入口独立于纯本地预检：预检加载失败也保留手动读取。
 const financial=researchProfile==='financial'?<FinancialResearchPreview key={symbol} symbol={symbol} researchProfile={researchProfile}/>:null;
 if(error)return <div><p className="source-note" role="alert">研究准备信息读取失败：{error}（不影响手动启动研究）<PathCtas hideChart chartPrimary="overview" /></p>{financial}</div>;
 if(!data)return <div><p className="source-note">正在读取研究准备信息…<PathCtas hideChart chartPrimary="overview" /></p>{financial}</div>;
 const id=data.identity||{},applicable=Object.entries(id.research_applicability||{}).filter(([,value])=>value==='applicable');
 const qs=data.quality_summary;
 const qsCounts=qs?.evidence_counts||{};
 const qsLine=qs
  ? `质量汇总 ${READINESS_LABELS[qs.readiness]||qs.readiness||'—'} · 可用 ${qsCounts.available??'—'} / 部分 ${qsCounts.partial??'—'} / 缺口 ${qsCounts.gap??'—'} · 身份缺口 ${qs.identity_gap_count??qsCounts.identity_gap_count??'—'}`
  : '';
 const qsShort=qs?`质量汇总 ${READINESS_LABELS[qs.readiness]||qs.readiness||'—'}`:'';
 return <div className="research-preflight">
  <p className="source-note">研究准备（只读，不启动任务）：{ASSET_LABELS[id.asset_type]||id.asset_type}
   {id.sector?` · 板块 ${id.sector}`:''}{id.underlying?` · 底层 ${id.underlying}`:''}
   {` · 身份${id.identity_state==='confirmed'?'已由本地清单确认':'待确认'}`}
   {id.company_financials_owner?` · 公司财务归属 ${id.company_financials_owner}`:' · 无单一公司财务归属'}
   {` · 币种/交易所未确认 · 费用${data.cost?.status==='unknown'?'未知（未配置金额限额）':data.cost?.status}`}</p>
  {qs&&<p className="source-note" title={SOFT_SHIFT_COPY_QUALITY} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(qsLine)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(qsShort)}catch{}}}}>
   质量汇总（advisory）：{READINESS_LABELS[qs.readiness]||qs.readiness||'—'}
   {` · 证据 可用 ${qsCounts.available??'—'} / 部分 ${qsCounts.partial??'—'} / 缺口 ${qsCounts.gap??'—'}`}
   {` · 身份缺口 ${qs.identity_gap_count??qsCounts.identity_gap_count??'—'}`}
   {(qs.blocking_gaps||[]).length>0?` · 阻塞：${qs.blocking_gaps.slice(0,3).join('、')}`:''}
   <br /><small>{qs.note||'quality_summary 只汇总本契约证据/身份缺口；报文量纲质检见研究辅助 /api/research-quality。'}</small>
  </p>}
  <button type="button" className="ghost" title="复制研究准备扫读" onClick={async()=>{
    const line=`研究准备 ${ASSET_LABELS[id.asset_type]||id.asset_type}${id.sector?` · 板块 ${id.sector}`:''}${id.underlying?` · 底层 ${id.underlying}`:''} · 费用${data.cost?.status==='unknown'?'未知':data.cost?.status||'—'}${qs?` · 质量 ${READINESS_LABELS[qs.readiness]||qs.readiness||'—'}`:''}`;
    try{await navigator.clipboard.writeText(line)}catch{}
  }}>复制准备扫读</button>
  {applicable.length>0&&<p className="source-note">适用模板：{applicable.map(([key])=>TEMPLATE_LABELS[key]||key).join(' / ')}。仅声明适用性，未执行分析。</p>}
  <details className="desk-details"><summary title="展开研究准备与缺口">研究准备：需要的证据、已知缺口与阶段</summary>
   <div>{data.plan.map((stage:any)=><div key={stage.stage}>
    <p className="source-note" title={SOFT_SHIFT_COPY_STAGE} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`阶段 ${stage.stage} · ${stage.title} · ${STAGE_LABELS[stage.status]||stage.status}`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`阶段 ${stage.stage} · ${stage.title} · ${STAGE_LABELS[stage.status]||stage.status}`)}catch{}}}}><strong>阶段 {stage.stage} · {stage.title}</strong> · {STAGE_LABELS[stage.status]||stage.status}</p>
    <p className="source-note">{stage.tasks.join('；')}</p>
   </div>)}</div>
   <p className="source-note">需要的证据：{data.evidence_required.map((row:any)=>`${row.label}（${STATE_LABELS[row.state]||row.state}）`).join('；')}</p>
   {data.gaps?.length>0&&<p className="source-note">已知缺口：{data.gaps.join('；')}</p>}
   {data.portfolio_checklist?.requirements?.length>0&&<p className="source-note">组合方向准备项：{data.portfolio_checklist.requirements.map((row:any)=>`${row.requirement}（缺此项则无法给出 ${row.blocks}）`).join('；')}。未计算任何曝露、收益或相关系数。</p>}
   <p className="source-note">原始事实、模型解释与交易结论分开标注；不输出 DCF、估值或组合收益数值。{data.limits?.join(' ')}</p>
  </details>
  {financial}
 </div>;
}
