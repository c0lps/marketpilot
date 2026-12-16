import {useEffect,useMemo,useState} from 'react';
import {SOFT_SHIFT_COPY_PLAIN, SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_DATASET} from './SoftPathExits';
import {useApi} from '../lib/api';
import {FormSelect} from '../lib/FormFields';
import './dataCapabilities.css';
import PathCtas from './PathCtas';

// 目录只描述已实现的接口契约与本机配置存在性。以下文案固定，避免把
// "配置存在 / 公开接口可访问 / 来源可用" 误读成交易所实时权限。
const FOUR_DISTINCT_FACTS='配置键存在、公开接口可访问、来源可用、交易所实时权限是四件不同的事。';
const PERMISSION_LABEL:Record<string,string>={unknown:'权限未知',configured:'配置存在（非授权）',not_verified:'条件存在但未验证',not_applicable:'不涉及该维度'};
const EVIDENCE_LABEL:Record<string,string>={implemented:'契约已实现',partial:'部分覆盖',not_verified:'未验证'};

function TextList({items}:{items:any}){
 const list=Array.isArray(items)?items.filter(Boolean):[];
 if(!list.length)return <span className="dc-muted">—</span>;
 return <ul className="dc-list">{list.map((entry,index)=><li key={index} title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(String(entry||''))}}>{String(entry)}</li>)}</ul>;
}

export default function DataCapabilities(){
 const [open,setOpen]=useState(false),[market,setMarket]=useState('all'),[dataset,setDataset]=useState('all');
 useEffect(()=>{if(!open)return;const onKey=(e:KeyboardEvent)=>{if(e.key!=='Escape')return;if((e.target as HTMLElement)?.closest('input,textarea,select,[contenteditable]'))return;e.preventDefault();e.stopPropagation();setOpen(false)};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[open]);
 // 仅在展开后请求；筛选只在目录内部生效，不触发任何外部 I/O。
 const query=useMemo(()=>{
  const parts:string[]=[];
  if(market!=='all')parts.push('market='+encodeURIComponent(market));
  if(dataset!=='all')parts.push('dataset='+encodeURIComponent(dataset));
  return '/data-capabilities'+(parts.length?'?'+parts.join('&'):'');
 },[market,dataset]);
 const {data,error}=useApi(open?query:null,60000);
 const records:any[]=data?.records||[];
 return <div className="data-capabilities">
  <button type="button" title="展开或收起数据能力说明" className="dc-toggle" aria-expanded={open} aria-controls="data-capabilities-panel" onClick={()=>setOpen(!open)}>数据能力与权限</button>
  {open&&<section className="panel dc-panel" id="data-capabilities-panel" aria-label="数据能力与权限目录">
   <div className="panel-title"><h2 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('数据能力与权限')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('数据能力与权限')}catch{}}}}>数据能力与权限</h2><span>{data?`${data.count} / ${data.total} 个数据集`:'加载中'}</span><PathCtas hideChart chartPrimary="overview" onAfterJudgment={()=>setOpen(false)} afterJudgment={<>{' '}<button type="button" title="关闭数据能力面板（Esc）" aria-keyshortcuts="Escape" onClick={()=>setOpen(false)}>关闭</button></>} /></div>
   <p className="dc-limits">{data?.limits||'只读目录：仅描述已实现的接口契约与本机配置存在性；不发起外部请求、不启动任务、不读券商账号。'}</p>
   {error&&<p className="dc-error" role="alert">目录读取失败：{error}<PathCtas hideChart chartPrimary="overview" /></p>}
   <div className="dc-filters">
    <label htmlFor="dc-market">市场范围</label>
    <FormSelect id="dc-market" value={market} onChange={event=>setMarket(event.target.value)}>
     <option value="all">全部市场</option>
     {(data?.markets||[]).map((item:string)=><option key={item} value={item}>{item}</option>)}
    </FormSelect>
    <label htmlFor="dc-dataset">数据集</label>
    <FormSelect id="dc-dataset" value={dataset} onChange={event=>setDataset(event.target.value)}>
     <option value="all">全部数据集</option>
     {(data?.datasets||[]).map((item:any)=><option key={item.id} value={item.id}>{item.label}（{item.category}）</option>)}
    </FormSelect>
   </div>
   <p className="dc-note">目录为只读：{FOUR_DISTINCT_FACTS}本页不宣称任何实时权限，也不显示配置值。</p>
   {!records.length&&!error&&<p className="dc-muted">当前筛选下没有数据集。 <PathCtas hideChart chartPrimary="overview" /></p>}
   <div className="dc-records">
    {records.map((row:any)=>{
     const permission=row.permission||{},time=row.time_semantics||{},boundary=row.read_write_boundary||{};
     return <article className="dc-record" key={row.id}>
      <header className="dc-record-head" title={SOFT_SHIFT_COPY_DATASET} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${row.label||''} ${row.id||''} ${row.category||''}`.trim())}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${row.label||''} ${row.id||''} ${row.category||''}`.trim())}catch{}}}}>
       <div><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(String(row.label||''))}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(String(row.label||''))}catch{}}}}>{row.label}</span></h3><small>{row.id} · {row.category}</small></div>
       <span className={'dc-badge dc-evidence-'+(row.evidence_state||'not_verified')}>{EVIDENCE_LABEL[row.evidence_state]||row.evidence_state}</span>
      </header>
      <dl className="dc-facts">
       <div><dt>市场 / 资产</dt><dd>{(row.market_scope||[]).join('、')} · {(row.asset_scope||[]).join('、')}</dd></div>
       <div><dt>来源</dt><dd>{row.source?.provider||'—'}<small>{row.source?.interface||''}</small></dd></div>
       <div><dt>权限状态</dt><dd>{PERMISSION_LABEL[permission.state]||permission.state||'—'}<small>公开接口：{permission.public_endpoints?'是':'否'} · 交易所实时：{permission.exchange_realtime||'unknown'} · 券商账号：{permission.broker_account||'not_applicable'}</small></dd></div>
       <div><dt>时间口径</dt><dd>{time.as_of||'—'}<small>延迟：{time.delay||'—'} · 时段：{time.session||'—'}</small></dd></div>
       <div><dt>数据契约</dt><dd>{row.data_contract||'—'}</dd></div>
       <div><dt>读写边界</dt><dd>{boundary.read_only?'只读':'写'} · 写入：{boundary.writes||'none'} · 外部请求：{boundary.external_requests?'是':'否'}</dd></div>
      </dl>
      <div className="dc-block"><span className="dc-block-title">权限前提（配置存在不等于已授权或实时）</span>
       {(permission.required_config||[]).map((item:any)=><span className="dc-config" key={item.key}>{item.key} · {item.configured?'已显式配置（≠实时授权）':'未显式配置（默认/上游来源未探测）'} · 值不返回</span>)}
       {!(permission.required_config||[]).length&&<span className="dc-muted">无必需配置键</span>}
       <p className="dc-config-note">“未显式配置”只说明本目录未探到该 setting 键：Futu 等有默认值、LLM 有上游配置回退，因此 False 不能推断为不可用；“已显式配置”也不等于已获授权或数据实时。本页不显示配置值。</p>
       {permission.note&&<p className="dc-permission-note">{permission.note}</p>}
      </div>
      <div className="dc-block"><span className="dc-block-title">已知缺口</span><TextList items={row.gaps}/></div>
      <div className="dc-block"><span className="dc-block-title">入口</span><TextList items={row.entrypoints}/></div>
     </article>;
    })}
   </div>
  </section>}
 </div>;
}
