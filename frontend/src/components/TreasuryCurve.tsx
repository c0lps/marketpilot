import PathCtas from './PathCtas';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_TENOR, SOFT_SHIFT_COPY_SPREAD} from './SoftPathExits';
import {useEffect,useRef,useState} from 'react';
import {useApi,dateTime} from '../lib/api';
import './treasuryCurve.css';

// 官方日度平价收益率曲线（只读）。只有展开时才订阅 /official/treasury-curve；
// 比较、期限与曲线都是在本地渲染，不产生新的订阅路径，也不写默认图表或报价。
const DATASET='treasury_par_yield_curve';
const BASIS='daily_treasury_par_yield_curve';
const SOURCE='U.S. Treasury official daily par yield curve';
const validDay=(v:any)=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
const TENORS=[['1m',1,'1个月'],['1.5m',1.5,'1.5个月'],['2m',2,'2个月'],['3m',3,'3个月'],['4m',4,'4个月'],['6m',6,'6个月'],['1y',12,'1年'],['2y',24,'2年'],['3y',36,'3年'],['5y',60,'5年'],['7y',84,'7年'],['10y',120,'10年'],['20y',240,'20年'],['30y',360,'30年']]
 .map(([id,months,label])=>({id:String(id),months:Number(months),label:String(label)}));
const X_TICKS:Record<number,string>={1:'1m',24:'2y',60:'5y',120:'10y',240:'20y',360:'30y'};
const CHART={width:840,height:300,left:52,right:18,top:18,bottom:38};
const isNum=(value:any)=>typeof value==='number'&&Number.isFinite(value);
const rate=(value:any)=>isNum(value)?value.toFixed(2)+'%':'—';
const bp=(value:any)=>isNum(value)?(value>0?'+':'')+String(Number(value.toFixed(2)))+' bp':'—';
const day=(value:any)=>typeof value==='string'&&value?value:'—';
const issuesOf=(payload:any)=>{
 const list=payload?.quality?.issues;
 if(!Array.isArray(list))return [] as string[];
 return list.map((item:any)=>typeof item==='string'?item:(item?.message||item?.code||'')).filter(Boolean);
};

function CurveChart({tenors,latest,previous,showPrevious}:{tenors:any[];latest:any;previous:any;showPrevious:boolean}){
 const series=[{key:'latest',values:latest?.values||{},color:'#7fd1b9',label:'最新观测日 '+day(latest?.as_of)}];
 if(showPrevious&&previous)series.push({key:'previous',values:previous.values||{},color:'#8fa7bd',label:'上一观测日 '+day(previous.as_of)});
 const all=series.flatMap(entry=>tenors.map(tenor=>entry.values[tenor.id])).filter(isNum) as number[];
 const [width,setWidth]=useState(CHART.width);
 const host=useRef<HTMLDivElement|null>(null);
 useEffect(()=>{
  const node=host.current;if(!node)return;
  const measure=()=>{const next=Math.max(260,Math.round(node.getBoundingClientRect().width));setWidth(old=>old===next?old:next)};
  measure();
  if(typeof ResizeObserver==='undefined'){window.addEventListener('resize',measure);return()=>window.removeEventListener('resize',measure)}
  const observer=new ResizeObserver(measure);observer.observe(node);return()=>observer.disconnect();
 },[Boolean(all.length)]);
 const layout={...CHART,width,height:width<520?250:300};
 if(!all.length)return <p className="muted">官方源没有返回可用收益率，未绘制曲线。 <PathCtas extras={['trends']} chartPrimary="overview" /></p>;
 const plotWidth=layout.width-layout.left-layout.right,plotHeight=layout.height-layout.top-layout.bottom;
 let low=Math.min(...all),high=Math.max(...all);
 if(high-low<0.25){const middle=(high+low)/2;low=middle-0.125;high=middle+0.125}
 low=Math.floor((low-0.05)*10)/10;high=Math.ceil((high+0.05)*10)/10;
 // x 用真实年数间隔（months/12），不把期限当等距类别。
 const x=(months:number)=>layout.left+(months/360)*plotWidth;
 const y=(value:number)=>layout.top+(high-value)/(high-low)*plotHeight;
 const path=(values:any)=>{
  let d='',pen=false;
  for(const tenor of tenors){
   const value=values[tenor.id];
   if(!isNum(value)){pen=false;continue}
   d+=(pen?'L':'M')+x(tenor.months).toFixed(1)+','+y(value).toFixed(1)+' ';
   pen=true;
  }
  return d.trim();
 };
 const yTicks=[0,1,2,3,4].map(step=>low+(high-low)*step/4);
 return <div className="treasury-chart" ref={host}>
  <svg viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label="官方平价收益率曲线（横轴真实期限间隔）">
   {series.map(entry=>{const d=path(entry.values);return d?<path key={entry.key} d={d} fill="none" stroke={entry.color} strokeWidth="2.2" strokeLinejoin="round"/>:null})}
   {series.flatMap(entry=>tenors.filter(tenor=>isNum(entry.values[tenor.id])).map(tenor=><circle key={entry.key+tenor.id} cx={x(tenor.months).toFixed(1)} cy={y(entry.values[tenor.id]).toFixed(1)} r="2.4" fill={entry.color}/>))}
   {yTicks.map(tick=><g key={'y'+tick}><line x1={layout.left} x2={layout.width-layout.right} y1={y(tick).toFixed(1)} y2={y(tick).toFixed(1)} stroke="#223142"/><text x={layout.left-8} y={y(tick).toFixed(1)} textAnchor="end" dominantBaseline="middle" fill="#8ea4bb" fontSize="12">{tick.toFixed(2)}%</text></g>)}
   {Object.entries(X_TICKS).filter(([months])=>width>=520||Number(months)!==24).map(([months,label])=><text key={'x'+months} x={x(Number(months)).toFixed(1)} y={layout.height-14} textAnchor="middle" fill="#8ea4bb" fontSize="12">{label}</text>)}
  </svg>
  <div className="treasury-legend">{series.map(entry=><span key={entry.key}><i style={{background:entry.color}}/>{entry.label}</span>)}</div>
 </div>;
}

export default function TreasuryCurve(){
 const [open,setOpen]=useState(false);
 const [compare,setCompare]=useState(true);
 const receipt=useApi(open?'/official/treasury-curve':null,300000);
 const envelope=receipt.data,payload=envelope?.data||{};
 const status=String(envelope?.status||'');
 const mismatch=!!envelope&&(envelope.source!==SOURCE||payload.dataset!==DATASET||payload.observation_basis!==BASIS||payload.unit!=='percent'||payload.spread_unit!=='basis_points'||!['ok','partial','stale','unavailable'].includes(status)||(payload.latest&&(!validDay(payload.as_of)||payload.latest.as_of!==payload.as_of))||(payload.previous&&(!validDay(payload.previous_as_of)||payload.previous.as_of!==payload.previous_as_of||payload.previous_as_of>=payload.as_of)));
 const latest=payload.latest,previous=payload.previous;
 const hasData=!!envelope&&!mismatch&&['ok','partial','stale'].includes(status)&&!!latest&&typeof latest==='object';
 const tenors:any[]=hasData&&Array.isArray(payload.tenors)&&payload.tenors.length
  ?payload.tenors.filter((tenor:any)=>tenor&&typeof tenor.id==='string'&&isNum(tenor.months))
  :TENORS;
 const values=latest?.values||{},previousValues=previous?.values||{};
 const changes=payload.changes_bp||{},spreads=payload.spreads_bp||{};
 const spreadChanges=payload.spread_changes_bp||{};
 const issues=issuesOf(payload);
 const stale=status==='stale'||envelope?.delay_level==='stale';
 const canCompare=!!previous;
 return <section className="treasury-curve" aria-label="官方日度平价收益率曲线">
  <div className="treasury-head">
   <div>
    <h3 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('官方日度平价收益率曲线（非盘中）')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('官方日度平价收益率曲线（非盘中）')}catch{}}}}>官方日度平价收益率曲线（非盘中）</h3>
    <p className="treasury-sub">美国财政部每日公布的平价收益率；不是 ^TNX / ^IRX 报价，也不是政策利率。</p>
   </div>
   <button type="button" title="展开或收起国债曲线" className="treasury-toggle" aria-expanded={open} onClick={()=>setOpen(value=>!value)}>{open?'收起官方曲线':'展开官方曲线'}</button>
  </div>
  {!open&&<p className="treasury-hint">默认收起；展开时才读取官方日度序列。</p>}
  {open&&<div className="treasury-body">
   {!receipt.error&&!envelope&&<p role="status">正在读取官方日度曲线… <PathCtas chartPrimary="overview" /></p>}
   {mismatch&&<div className="notice" role="alert">回执来源、数据集、单位或观测日期不符，已忽略。 <PathCtas chartPrimary="overview" /></div>}
   {!mismatch&&envelope&&status==='unavailable'&&<div className="notice" role="alert">官方日度曲线当前不可用：{payload.reason||'来源未返回可用观测日。'} <PathCtas chartPrimary="overview" /></div>}
   {receipt.error&&<div className="notice" role="alert">{hasData?'刷新失败，显示上次结果：':'读取失败：'}{receipt.error}<PathCtas chartPrimary="overview" /></div>}
   {hasData&&<>
    <div className="treasury-meta">
     <dl className="treasury-dates">
      <div><dt>观测日</dt><dd>{day(payload.as_of)}</dd></div>
      <div><dt>上一观测日</dt><dd>{day(payload.previous_as_of)}</dd></div>
      <div><dt>抓取于</dt><dd>{dateTime(envelope.retrieved_at)}（北京）</dd></div>
       <div><dt>精确发布时间</dt><dd>未知（源只提供观测日）</dd></div>
     </dl>
     <div className="treasury-status">
      <span>{stale?'陈：保留原观测日与抓取时间':'日度序列：非盘中'}</span>
      {envelope.status==='partial'&&<span>部分可用{issues.length?'：'+issues.join('；'):''}</span>}
      {typeof payload.observation_age_days==='number'&&<span>抓取时距观测日 {payload.observation_age_days} 个自然日</span>}
     </div>
    </div>
    <label className="treasury-compare">
     <input type="checkbox" checked={canCompare&&compare} disabled={!canCompare} onChange={event=>setCompare(event.target.checked)}/>
     比较上一观测日{canCompare?'':'（源未提供上一观测日）'}
    </label>
    <CurveChart tenors={tenors} latest={latest} previous={previous} showPrevious={canCompare&&compare}/>
    <div className="treasury-table-wrap" role="region" aria-label="官方收益率与变化表" tabIndex={0}>
     <table>
      <caption>官方日度平价收益率曲线：最新与上一观测日（单位 %，变化 bp）</caption>
      <thead><tr><th scope="col">期限</th><th scope="col">最新率（%）</th><th scope="col">上一观测日（%）</th><th scope="col">变化（bp）</th></tr></thead>
      <tbody>{tenors.map((tenor:any)=><tr key={tenor.id} title={SOFT_SHIFT_COPY_TENOR} onClick={async(e)=>{if(!e.shiftKey)return;const line=`国债 ${tenor.label||tenor.id} ${rate(values[tenor.id])}${isNum(changes[tenor.id])?` · ${bp(changes[tenor.id])}`:''}`;try{await navigator.clipboard.writeText(line)}catch{}}}><th scope="row">{tenor.label||tenor.id}</th><td>{rate(values[tenor.id])}</td><td>{rate(previousValues[tenor.id])}</td><td>{bp(changes[tenor.id])}</td></tr>)}</tbody>
     </table>
    </div>
    <div className="treasury-spreads">
     <button type="button" title={SOFT_SHIFT_COPY_SPREAD} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`10Y-2Y ${bp(spreads['10y_2y'])}`)}catch{}}}><span>10年 − 2年</span><strong>{bp(spreads['10y_2y'])}</strong><small>较上一观测日 {bp(spreadChanges['10y_2y'])}</small></button>
     <button type="button" title={SOFT_SHIFT_COPY_SPREAD} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`10Y-3M ${bp(spreads['10y_3m'])}`)}catch{}}}><span>10年 − 3月</span><strong>{bp(spreads['10y_3m'])}</strong><small>较上一观测日 {bp(spreadChanges['10y_3m'])}</small></button>
     <button type="button" className="treasury-copy-scan" title="复制曲线扫读一行" onClick={async()=>{const line=tenors.filter((tenor:any)=>isNum(values[tenor.id])).slice(0,8).map((tenor:any)=>`${tenor.label||tenor.id} ${rate(values[tenor.id])}`).join(' · ');try{await navigator.clipboard.writeText(line||'暂无收益率')}catch{}}}>复制曲线</button>
    </div>
    <p className="treasury-note">来源：{envelope.source} · 观测日与抓取时间分开；精确发布时刻未知，不从午夜或抓取时间推导。缺值显示 —，不补 0、不插值；缓存 30 分钟。 <a href="https://home.treasury.gov/treasury-daily-interest-rate-xml-feed" target="_blank" rel="noopener noreferrer">财政部来源说明</a><PathCtas hideChart extras={['trends']} chartPrimary="overview" /></p>
    {Array.isArray(payload.limitations)&&payload.limitations.length>0&&<ul className="treasury-limits">{payload.limitations.map((item:any)=>typeof item==='string'?<li key={item}>{item}</li>:null)}</ul>}
   </>}
   {!hasData&&!mismatch&&envelope&&['ok','partial','stale'].includes(status)&&<div className="notice">回执没有可用观测日，未绘制曲线或表格。 <PathCtas chartPrimary="overview" /></div>}
  </div>}
 </section>;
}
