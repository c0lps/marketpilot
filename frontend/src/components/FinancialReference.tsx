import {useEffect,useState} from 'react';
import {SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_PERIOD_SCAN} from './SoftPathExits';
import {useApi,dateTime} from '../lib/api';
import './financialReference.css';
import PathCtas from './PathCtas';

// 只读参考视图：一次读取 /api/fundamentals/{symbol}，之后 FY/FQ 与三组报表
// 切换都是本地渲染，不产生新的订阅路径，也不写默认图表/研究/配置。
const PAGE=6;
const GROUPS=[['income','利润表'],['cash_flow','现金流'],['balance','资产负债']] as const;
const STATUS_LABELS:Record<string,string>={ok:'完整快照',partial:'部分可用',stale:'陈（保留原时间）',unavailable:'不可用',not_applicable:'不适用公司财务'};
const LIMITS=[
 '来源期间标签与日期锚点可能不同于发行人真实财年或报告期结束日。',
 '真实报告期结束日、发布与申报时间尚未核验。',
 '金额币种来自供应商；发行人报告币种与实际汇率未核验，不换汇、不补 USD。',
 '不能当作原始财报、Point-in-Time 数据或 DCF / 估值就绪的输入。',
];
const text=(value:any)=>value===null||value===undefined||value===''?'—':String(value);
function amount(value:any){
 if(typeof value!=='number'||!Number.isFinite(value))return {label:'—',exact:'—'};
 const abs=Math.abs(value),exact=value.toLocaleString('en-US',{maximumFractionDigits:20});
 if(abs>=1e8)return {label:(value/1e8).toLocaleString('en-US',{maximumFractionDigits:2})+' 亿',exact};
 if(abs>=1e4)return {label:(value/1e4).toLocaleString('en-US',{maximumFractionDigits:2})+' 万',exact};
 return {label:value.toLocaleString('en-US',{maximumFractionDigits:2}),exact};
}
const issueText=(item:any)=>typeof item==='string'?item:(item?.message||item?.code||'');

function FinancialReference({symbol,onSelect}:{symbol:string;onSelect?:(s:string)=>void}){
 const [period,setPeriod]=useState<'FY'|'FQ'>(()=>{try{const v=localStorage.getItem('mp.chart.finPeriod');if(v==='FY'||v==='FQ')return v}catch{}return 'FY'});
 const [group,setGroup]=useState<string>(()=>{try{return localStorage.getItem('mp.chart.finGroup')||'income'}catch{return 'income'}});
 useEffect(()=>{try{localStorage.setItem('mp.chart.finPeriod',period);localStorage.setItem('mp.chart.finGroup',group)}catch{}},[period,group]);
 const [visible,setVisible]=useState(PAGE);
 const reference=useApi('/fundamentals/'+symbol,300000);
 const envelope=reference.data,payload=envelope?.data||{};
 const expected=String(symbol||'').toUpperCase(),ticker=String(payload.ticker||'').toUpperCase();
 // 只接纳当前 ticker 的回执；迟到的其它股票/坏回执不重绘旧元数据或表格。
 const status=String(envelope?.status||'');
 const mismatch=!!envelope&&(!ticker||ticker!==expected||!Object.hasOwn(STATUS_LABELS,status));
 const metrics:any[]=Array.isArray(payload.metrics)?payload.metrics:[];
 const groupMetrics=metrics.filter(metric=>metric?.statement===group);
 const sourcePeriods=payload.periods?.[period]||{};
 const rows:any[]=Array.isArray(sourcePeriods.rows)?sourcePeriods.rows:[];
 // 复制后反转，从不修改 useApi 缓存里的数组。
 const ordered=[...rows].reverse();
 const shownRows=ordered.slice(0,visible);
 const quality=payload.quality||{};
 const issues=Array.from(new Set([...(sourcePeriods.issues||[]),...(quality.issues||[])].map(issueText).filter(Boolean)));
 const usable=!!envelope&&!mismatch&&['ok','partial','stale'].includes(status)&&metrics.length>0&&Array.isArray(payload.periods?.[period]?.rows);
 const sourceUrl=typeof payload.source_url==='string'&&/^https?:\/\//i.test(payload.source_url)?payload.source_url:'';
 const underlying=String(payload.underlying_company||'');
 const changePeriod=(next:'FY'|'FQ')=>{setPeriod(next);setVisible(PAGE)};
 const hasPrior=envelope&&!mismatch&&status==='not_applicable'?false:true;
 return <section className="fin-reference" aria-label="标准化财务参考">
  <div className="fin-reference-head">
   <div>
    <h3 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${symbol} · 标准化财务参考`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${symbol} · 标准化财务参考`)}catch{}}}}>标准化财务参考{!mismatch&&payload.company_symbol?<span className="fin-reference-symbol">{text(payload.company_symbol)}</span>:null}</h3><PathCtas hideChart chartPrimary="overview" />
    <p>查看年度与季度财务指标。切换周期或报表即时显示，金额沿用供应商口径。</p>
   </div>
   <span className="fin-reference-badge">标准化财务参考</span>
  </div>

  {reference.error?<p className="fin-reference-error" role="alert">{envelope&&hasPrior?'刷新失败，显示上次结果：':'读取失败：'}{reference.error} <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {envelope&&!mismatch?<p className="fin-reference-meta" role="status">
   <span>状态：{STATUS_LABELS[status]||text(status)}</span>
   <span>来源：{text(envelope.source)}</span>
   <span>获取于 {dateTime(envelope.retrieved_at)}（北京）{status==='stale'?' · 陈，保留原始获取时间':''}</span>
   <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {mismatch?<p className="fin-reference-error" role="alert">回执缺少有效标识、状态，或回执的股票代码与当前选择不一致，已丢弃该回执。{' '}
<PathCtas hideChart chartPrimary="overview" /></p>:null}
  {!envelope&&!reference.error?<p className="fin-reference-note" role="status">正在读取标准化财务参考… <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {envelope&&!mismatch&&status==='unavailable'?<p className="fin-reference-error" role="alert">{payload.reason?text(payload.reason):'该来源当前不可用，未返回可用财务期间。'}{' '} <PathCtas hideChart chartPrimary="overview" /></p>:null}

  {envelope&&!mismatch&&status==='not_applicable'?<div className="fin-reference-etf">
   <p>该标的为 ETF / 基金：没有这套公司三表报表，供应商不提供营业收入、现金流或资产负债等公司财务金额，因此不作为公司财务分析。</p>
   <p className="fin-reference-note">ETF 的净值、持仓与费用是另一套口径，不能与公司财务互相替代{underlying?'；底层公司未自动查询（underlying_lookup='+text(payload.underlying_lookup)+'）':''}。</p>
   {underlying?<button type="button" title="查看底层公司财务参考" className="fin-reference-more" onClick={()=>onSelect?.(underlying)}>查看底层 {underlying} 财务参考</button>:<p className="fin-reference-note">这只 ETF 没有已关联的底层公司，不虚构公司财务。 <PathCtas hideChart chartPrimary="overview" /></p>}
   {underlying?<p className="fin-reference-note">点击后切换到该底层公司的财务参考；不会自动读取或加入自选。</p>:null}
  </div>:null}

  {usable?<>
   <div className="fin-reference-controls">
    <div className="fin-reference-group" role="group" aria-label="财务期间类型">
     {(['FY','FQ'] as const).map(key=><button key={key} type="button" title={`切换报告期 ${key}`} className={period===key?'active':''} aria-pressed={period===key} onClick={()=>changePeriod(key)}>{key==='FY'?'年度参考 FY':'季度参考 FQ'}</button>)}
    </div>
    <div className="fin-reference-group" role="group" aria-label="财务报表分组">
     {GROUPS.map(([key,label])=><button key={key} type="button" className={group===key?'active':''} aria-pressed={group===key} title={`切换财务分组：${label}`} onClick={()=>setGroup(key)}>{label}</button>)}
    </div>
   </div>

   <div className="fin-reference-facts">
    <dl className="fin-reference-currencies">
     <div><dt>供应商金额币种</dt><dd>{text(payload.amount_currency)}</dd></div>
     <div><dt>报价币种</dt><dd>{text(payload.quote_currency)}</dd></div>
     <div><dt>发行人报告币种</dt><dd>{text(payload.issuer_reporting_currency)}</dd></div>
     <div><dt>汇率换算</dt><dd>{payload.fx_conversion_verified===true?'已核验':'未核验'}</dd></div>
    </dl>
    <p className="fin-reference-note">三种币种分别记录，不能互相推定；发行人报告币种未知时显示 —，金额不换汇。</p>
    <p className="fin-reference-note">全快照缺失 {text(quality.missing_cells)} / {text(quality.total_cells)} 个可对齐单元格（分母为可对齐期间 × 9，不是原始财报完整度），问题 {text(quality.issue_count)} 项。{period} 期间 {ordered.length} 个，已显示 {shownRows.length} 个。</p>
    <p className="fin-reference-note">Point-in-Time 就绪：{payload.eligibility?.point_in_time===true?'是':'否'} · 估值 / DCF 就绪：{payload.eligibility?.valuation===true?'是':'否'}。</p>
   </div>

   {ordered.length?<div className="fin-reference-scroll" role="region" aria-label="财务期间与金额表" tabIndex={0}>
    <table className="fin-reference-table">
     <caption>{period==='FY'?'年度参考 FY':'季度参考 FQ'} · {GROUPS.find(([key])=>key===group)?.[1]||''}指标，按来源日期锚点从新到旧</caption>
     <thead><tr>
      <th scope="col">来源期间</th>
      <th scope="col">日期锚点</th>
      {groupMetrics.map(metric=><th key={metric.id} scope="col" title={text(metric.stem)}>{text(metric.label)}</th>)}
     </tr></thead>
     <tbody>{shownRows.map((row:any,index:number)=><tr key={`${text(row.source_period_anchor)}:${text(row.provider_period_label)}:${index}`}>
      <th scope="row" title={SOFT_SHIFT_COPY_PERIOD_SCAN} onClick={async(e)=>{if(!e.shiftKey)return;const bits=groupMetrics.map(metric=>{const value=amount(row.values?.[metric.id]);return `${text(metric.label)} ${value.label}`}).join(' · ');const line=`${text(row.provider_period_label)} · ${bits}`;try{await navigator.clipboard.writeText(line)}catch{}}}>{text(row.provider_period_label)}</th>
      <td className="fin-reference-anchor">{text(row.source_period_anchor)}<small>供应商锚点，非发行人报告期</small></td>
      {groupMetrics.map(metric=>{const value=amount(row.values?.[metric.id]);return <td key={metric.id} className="fin-reference-amount" title={(value.exact==='—'?'无可用金额':`原值 ${value.exact}`)+SOFT_SHIFT_COPY_TAIL} aria-label={`${text(metric.label)} ${text(row.provider_period_label)} 原值 ${value.exact}`} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${text(row.provider_period_label)} · ${text(metric.label)} · ${value.exact}`;try{await navigator.clipboard.writeText(line)}catch{}}}>{value.label}</td>})}
     </tr>)}</tbody>
    </table>
   </div>:<p className="fin-reference-note" role="status">该周期没有可用的标准化期间{sourcePeriods.available===false?'（available=false）':''}，可切换 FY / FQ 或稍后重试。 <PathCtas hideChart chartPrimary="overview" /></p>}

   {ordered.length>shownRows.length?<button type="button" className="fin-reference-more" title="再加载 6 个报告期" onClick={()=>setVisible(v=>v+PAGE)}>更多期间（再加 6 个）</button>:ordered.length>PAGE?<p className="fin-reference-note">已显示全部 {ordered.length} 个来源期间。</p>:null}

   <p className="fin-reference-note">每行是一个供应商来源期间；金额为后端契约原值，较大的数按 亿 / 万 显示量级，悬停可看精确原值。缺失、None 或非法值显示 —，0 与负数按原值保留。</p>
   {Array.isArray(payload.limitations)&&payload.limitations.length?<details className="fin-reference-issues"><summary title="展开来源自述限制">来源自述限制（{payload.limitations.length} 项）</summary><ul>{payload.limitations.map((message:any,index:number)=><li key={index}>{issueText(message)||text(message)}</li>)}</ul></details>:null}
   {sourceUrl?<p className="fin-reference-note"><a href={sourceUrl} target="_blank" rel="noopener noreferrer">打开来源财务页（新窗口）</a> · 受控 TradingView 财务页，不是申报原文。</p>:null}
  </>:null}

   {envelope&&!mismatch&&['ok','partial','stale','unavailable'].includes(status)&&issues.length?<details className="fin-reference-issues"><summary title="展开来源与质量提示">来源与质量提示（{issues.length} 项）</summary><ul>{issues.slice(0,8).map((message,index)=><li key={index}>{message}</li>)}</ul>{issues.length>8?<p>另有 {issues.length-8} 项提示未展开。</p>:null}</details>:null}
  <ul className="fin-reference-limits">{LIMITS.map(line=><li key={line}>{line}</li>)}</ul>
 </section>;
}

export default FinancialReference;
