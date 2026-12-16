import {useState,useEffect} from 'react';
import {SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_PLAIN} from './SoftPathExits';
import {FormInput,FormSelect} from '../lib/FormFields';
import {useApi} from '../lib/api';
import './watchTools.css';
import type {Preferences} from './PersonalWorkspace';
import PathCtas from './PathCtas';
export default function WatchTools({preferences,onPreferences,group,onGroup,filter,onFilter,onAdd}:{symbols:string[];quotes:Record<string,any>;preferences:Preferences;onPreferences:(p:Preferences)=>void;group:string;onGroup:(g:string)=>void;filter:string;onFilter:(s:string)=>void;onAdd:(s:string)=>boolean}){
 const [name,setName]=useState(''),[query,setQuery]=useState(''),[search,setSearch]=useState('');useEffect(()=>{const timer=setTimeout(()=>setSearch(query.trim()),400);return()=>clearTimeout(timer)},[query]);
 const results=useApi(search.length>=2?'/symbol-search?q='+encodeURIComponent(search):null,60000);
 const directoryData=results.data?.data_basis==='directory_reference'&&Array.isArray(results.data.items)?results.data:null;
 function addGroup(){const n=name.trim();if(n&&!preferences.groupNames.includes(n)&&preferences.groupNames.length<12){onPreferences({...preferences,groupNames:[...preferences.groupNames,n]});setName('')}}
 return <div className="watch-tools"><FormSelect aria-label="筛选自选分组" value={group} onChange={e=>onGroup(e.target.value)}><option value="all">全部自选</option><option>未分组</option>{preferences.groupNames.map(g=><option key={g}>{g}</option>)}</FormSelect><details><summary title={SOFT_SHIFT_COPY_PLAIN} onClick={async(e)=>{if(!e.shiftKey)return;e.preventDefault();try{await navigator.clipboard.writeText('分组与名称查找')}catch{}}}>分组与名称查找</summary><form onSubmit={e=>{e.preventDefault();addGroup()}}><FormInput aria-label="新分组名称" placeholder="新分组名称" maxLength={24} value={name} onChange={e=>setName(e.target.value)}/><button type="button" title="创建本机自选分组" disabled={!name.trim()||preferences.groupNames.length>=12}>创建分组</button></form><div className="watch-groups">{preferences.groupNames.map(g=><span key={g}>{g}<button type="button" title="删除本机自选分组" aria-label={`删除分组 ${g}`} onClick={()=>{const groups={...preferences.groups};Object.keys(groups).forEach(s=>{if(groups[s]===g)delete groups[s]});onPreferences({...preferences,groups,groupNames:preferences.groupNames.filter(x=>x!==g)});if(group===g)onGroup('all')}}>×</button></span>)}</div><FormInput aria-label="按公司名称查找股票" placeholder="公司英文名或代码" value={query} onChange={e=>setQuery(e.target.value)}/><p className="source-note">离线目录参考，交易状态未核验{directoryData?.metadata?.source_commit?` · 仓库提交 ${String(directoryData.metadata.source_commit).slice(0,12)}`:''}</p>{results.error&&<p role="alert">{results.error}{' '}
<PathCtas hideChart extras={['search']} chartPrimary="overview" /></p>}{search.length>=2&&results.data&&!directoryData&&<p role="status">目录版本未就绪，请稍后重试或直接输入代码。 <PathCtas hideChart chartPrimary="overview" /></p>}{search.length>=2&&directoryData?.status==='unavailable'&&<p role="status">离线证券目录不可用（{String(directoryData.reason||'unavailable')}）；仍可直接输入代码。 <PathCtas hideChart chartPrimary="overview" /></p>}{search.length>=2&&directoryData?.status==='ok'&&!directoryData.items.length&&<p>离线目录未匹配到名称；仍可直接输入代码。 <PathCtas hideChart chartPrimary="overview" /></p>}{directoryData?.status==='ok'&&directoryData.items.length>0&&<>
 <div className="watch-directory-results" role="region" aria-label="证券名称查找结果">
 {directoryData.items.map((r:any)=><button key={r.candidate_id||r.symbol} className="symbol-result" title={(r.name||'')+' · 点击加入' + SOFT_SHIFT_COPY_TAIL} disabled={r.selectable===false} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(`${r.symbol||''} ${r.name||''}`.trim())}catch{};return}if(r.selectable===false)return;if(onAdd(r.symbol)){setQuery('');setSearch('')}}}>
  <span className="directory-result-heading"><strong>{r.symbol}</strong><span aria-hidden="true">{r.selectable===false?'—':'＋'}</span></span>
  <span className="directory-result-name">{r.name}</span>
  <small>{r.directory_asset_type==='etf'?'ETF':'股票'} · 目录参考 · {r.directory_exchange}{r.currency?' · '+r.currency:''}</small>
  {r.identity_state==='unconfirmed'&&<small>本地身份未确认</small>}
  {r.selectable===false&&<small>同代码多候选，需人工核对，不能直接加入</small>}
 </button>)}
 </div>
 {directoryData.items.length>=12&&<p className="source-note">最多展示12条，可继续输入名称缩小范围。</p>}
 </>}<p className="source-note">管理自选后可拖拽排序，或用上下箭头调整。</p></details></div>
}
