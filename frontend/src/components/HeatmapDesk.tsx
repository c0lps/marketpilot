import {FormSelect,FormInput} from './../lib/FormFields';
import {SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_PATH} from './SoftPathExits';
import {usePersistentEChart} from '../lib/chart';
import {memo} from 'react';
import {useEffect,useMemo,useRef,useState} from 'react';
import * as echarts from 'echarts/core';
import {TreemapChart} from 'echarts/charts';
import {TooltipComponent} from 'echarts/components';
import {CanvasRenderer} from 'echarts/renderers';
import SectorHeatmap from './SectorHeatmap';
import InfoHint from './InfoHint';
import {api,useApi,refreshApiPrefix} from '../lib/api';
import './heatmapControls.css';
import PathCtas from './PathCtas';
echarts.use([TreemapChart,TooltipComponent,CanvasRenderer]);
const pct=(n:any)=>typeof n==='number'&&Number.isFinite(n)?`${n>=0?'+':''}${n.toFixed(2)}%`:'—';
const cap=(n:any)=>typeof n!=='number'||!Number.isFinite(n)?'—':n>=1e12?`$${(n/1e12).toFixed(2)} 万亿`:n>=1e8?`$${(n/1e8).toFixed(1)} 亿`:`$${(n/1e4).toFixed(0)} 万`;
const color=(n:any)=>typeof n!=='number'?'#354253':n>=3?'#197453':n>=1?'#277c61':n>0?'#416553':n===0?'#52606d':n<=-3?'#a43449':n<=-1?'#a24d59':'#74565e';
// 缺失数据一律显示 —，不把未取到的值写成 0 或 NaN。
const num=(n:any)=>typeof n==='number'&&Number.isFinite(n)?n.toLocaleString():'—';
const ratio=(n:any)=>typeof n==='number'&&Number.isFinite(n)?`${n.toFixed(1)}%`:'—';
const timeCN=(v:any)=>v?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):'—';
function HeatmapDesk({sectorValue,sectorError,onSelect}:{sectorValue:any;sectorError:string;onSelect:(symbol:string)=>void}){
 // 批量历史更新整块已移除：不读 /market-history、不写、不取消、不发 POST。
 const [pool,setPool]=useState(()=>{try{const v=localStorage.getItem('mp.heatmap.pool');if(v)return v}catch{}return 'all'}),[period,setPeriod]=useState(()=>{try{const v=localStorage.getItem('mp.heatmap.period');if(v==='1d'||v==='5d'||v==='1m'||v==='3m'||v==='ytd'||v==='1y')return v}catch{}return '1d'}),[membershipNotice,setMembershipNotice]=useState('');
 useEffect(()=>{try{localStorage.setItem('mp.heatmap.pool',pool);localStorage.setItem('mp.heatmap.period',period)}catch{}},[pool,period]);
 const watch=(()=>{try{return JSON.parse(localStorage.getItem('marketpilot-watchlist')||'[]')}catch{return []}})();
 async function membership(file?:File){if(!file)return;try{await api('/universe-memberships/'+pool,JSON.parse(await file.text()));refreshApiPrefix('/industry-heatmap');setMembershipNotice('成分表已导入，标记为用户提供、待核实')}catch(e:any){setMembershipNotice(e.message)}}
 async function updateMembership(){try{const r=await api('/universe-memberships/'+pool+'/refresh',{});refreshApiPrefix('/industry-heatmap');setMembershipNotice(r.status==='ok'?`自动成分来源可用：${r.symbols.length} 项；版本 ${r.as_of}`:`来源 ${r.status}：${r.reason||'缺失'}`)}catch(e:any){setMembershipNotice(e.message)}}
 const coverage=useApi('/market-history-coverage?pool='+pool+'&symbols='+encodeURIComponent(watch.join(',')),10000);
 // 默认先给板块块；板块/行业/个股的层级由图形点击推进，不再用下拉框。
 const [universe,setUniverse]=useState(()=>{try{const v=localStorage.getItem('mp.heatmap.universe');if(v==='industries'||v==='sectors')return v}catch{}return 'industries'}),[view,setView]=useState(()=>{try{const v=localStorage.getItem('mp.heatmap.view');if(v==='sector'||v==='industry'||v==='stock')return v}catch{}return 'sector'}),[sector,setSector]=useState('all'),[industry,setIndustry]=useState('all'),[query,setQuery]=useState(''),[minimum,setMinimum]=useState('0'),[sort,setSort]=useState(()=>{try{const v=localStorage.getItem('mp.heatmap.sort');if(v==='cap'||v==='change'||v==='name')return v}catch{}return 'cap'}),[page,setPage]=useState(0);
 useEffect(()=>{try{localStorage.setItem('mp.heatmap.universe',universe);localStorage.setItem('mp.heatmap.view',view);localStorage.setItem('mp.heatmap.sort',sort)}catch{}},[universe,view,sort]);
 const [sectorName,setSectorName]=useState(''),[industryName,setIndustryName]=useState('');
 const [settingsOpen,setSettingsOpen]=useState(false),[detailOpen,setDetailOpen]=useState(false);
 const ref=useRef<HTMLDivElement>(null),select=useRef(onSelect);select.current=onSelect;const getChart=usePersistentEChart(ref);
 const [search,setSearch]=useState('');useEffect(()=>{const timer=setTimeout(()=>setSearch(query),300);return()=>clearTimeout(timer)},[query]);
 const fetched=useApi(universe==='industries'?`/industry-heatmap?view=${view}&sector=${encodeURIComponent(sector)}&industry=${encodeURIComponent(industry)}&query=${encodeURIComponent(search)}&minimum=${minimum}&sort=${sort}&page=${page}&universe=${pool}&period=${period}&symbols=${encodeURIComponent(watch.join(','))}`:null,300000),value=fetched.data,error=fetched.error,data=value?.data;
 // 未取到 totals 时保持 undefined，展示层统一回退到 —，不把缺失写成 0。
 const totals:any=data?.totals;
 const unavailable=!!value&&(['unavailable','error'].includes(value.status)||!data||typeof totals?.count!=='number'||!Number.isFinite(totals.count));
 const options=[...new Map((data?.industries||[]).map((o:any)=>[o.id||o.industry,{id:o.id||o.industry,name:o.name||o.industry_name}])).values()] as Array<{id:string;name:string}>;
 // 面包屑优先用接口给的名字，回退到点击时记住的名字，最后才落到 id。
 const sectorTitle=sector==='all'?'全部板块':(data?.sectors||[]).find((s:any)=>s.id===sector)?.name||sectorName||sector;
 const industryTitle=industry==='all'?'全部行业':options.find(o=>o.id===industry)?.name||industryName||industry;
 const chartData=useMemo(()=>{const decorate=(items:any[]):any[]=>items.map(d=>({...d,itemStyle:{color:color(d.change_pct)},...(d.children?{children:decorate(d.children)}:{})}));return decorate(data?.chart_data||[])},[data]);
 useEffect(()=>{setPage(0)},[sector,industry,query,minimum,view,sort,pool,period]);
 useEffect(()=>{
  if(universe!=='industries'||!ref.current||!chartData.length)return;
  const chart=getChart();if(!chart)return;
  chart.setOption({tooltip:{renderMode:'richText',confine:true,formatter:(p:any)=>{const d=p.data;return `${d.name}\n${d.industry&&d.industry!==d.name?d.industry+'\n':''}样本市值：${cap(d.value)}\n${d.kind==='stock'?'涨跌幅':'市值加权涨跌幅'}：${pct(d.change_pct)}\n证券：${num(d.count)} 只 · 涨跌市值覆盖 ${ratio(d.coverage_pct)}${d.kind==='others'?'\n筛选该行业查看全部证券':''}`}},series:[{type:'treemap',roam:false,nodeClick:false,breadcrumb:{show:false},left:0,right:0,top:0,bottom:0,sort:'desc',squareRatio:1.3,
    upperLabel:{show:true,height:26,color:'#d2e0ef',fontSize:12,formatter:(p:any)=>p.data.name},
    label:{show:true,color:'#fff',fontSize:12,overflow:'truncate',formatter:(p:any)=>`${p.data.name}\n${pct(p.data.change_pct)}`},
    itemStyle:{borderColor:'#101722',borderWidth:2,gapWidth:2},levels:[{itemStyle:{borderWidth:0}},{itemStyle:{borderColor:'#273b4b',borderWidth:2,gapWidth:3},upperLabel:{show:view!=='sector'}},{itemStyle:{borderColor:'#101722',gapWidth:2},upperLabel:{show:view==='stock'}}],data:chartData}]});
  chart.off('click');chart.on('click',(p:any)=>{const d=p.data;if(d.kind==='stock'){select.current(d.symbol);return}if(d.kind==='sector'){setSector(d.sector);setSectorName(d.name||'');setIndustry('all');setIndustryName('');setView('industry')}else if(d.industry){setSector(d.sector);setIndustry(d.industry);setIndustryName(d.name||'');setView('stock')}});

 },[chartData,universe]);
 const sorted=data?.list||[],pages=Math.max(1,Math.ceil((data?.total_items||0)/30));
 function reset(){setSector('all');setIndustry('all');setSectorName('');setIndustryName('');setQuery('');setMinimum('0');setView('sector');setPage(0)}
 function openSector(id:string,name:string){setSector(id);setSectorName(name||'');setIndustry('all');setIndustryName('');setView('industry')}
 function openIndustry(id:string,name:string){setIndustry(id);setIndustryName(name||'');setView('stock')}
 function openRow(r:any){if(r.symbol){select.current(r.symbol);return}if(r.industry){setSector(r.sector);setIndustry(r.industry);setIndustryName(r.name||'');setView('stock');return}openSector(r.sector,r.sector_name||r.name)}
 const statusLine=error?`数据错误：${error}`:!value?'正在读取图表数据…':unavailable?'来源数据暂不可用':value.status==='stale'?'陈：显示上次成功快照（保留原时间），不是实时':!totals?.count?'当前筛选没有匹配的证券':'来源快照：ok=抓取成功≠实时';
 return <div className="heatmap-desk">
  <div className="heatmap-universe"><button type="button" title="按行业市值看证券热力" className={universe==='industries'?'active':''} onClick={()=>setUniverse('industries')}>行业证券图</button><button type="button" title="按标普板块 ETF 看热力" className={universe==='sp500'?'active':''} onClick={()=>setUniverse('sp500')}>标普板块 ETF</button><PathCtas hideChart chartPrimary="overview" /></div>
  {universe==='sp500'?<SectorHeatmap value={sectorValue} error={sectorError} onSelect={onSelect}/>:<section className="panel industry-map-panel heatmap-stage">
   <div className="heatmap-stage-bar">
    <nav className="heatmap-controls-crumbs" aria-label="热力图钻取路径">
     <button type="button" title={SOFT_SHIFT_COPY_PATH} onClick={async(e)=>{if(e.shiftKey){const line=['全部',sector!=='all'?sectorTitle:null,industry!=='all'?industryTitle:null].filter(Boolean).join(' / ');try{await navigator.clipboard.writeText(`热力图 · ${line}`)}catch{};return}reset()}} aria-current={sector==='all'&&industry==='all'?'page':undefined}>全部</button>
     {sector!=='all'&&<><span aria-hidden="true">/</span><button type="button" onClick={()=>{setIndustry('all');setIndustryName('');setView('industry')}} aria-current={industry==='all'?'page':undefined} title="回到行业热力总览">{sectorTitle}</button></>}
     {industry!=='all'&&<><span aria-hidden="true">/</span><span aria-current="page">{industryTitle}</span></>}
    </nav>
    <button type="button" className="heatmap-controls-toggle" title="打开或关闭图表设置" aria-expanded={settingsOpen} aria-controls="heatmap-chart-settings" onClick={()=>setSettingsOpen(open=>!open)}>图表设置</button>
   </div>
   {settingsOpen&&<div className="heatmap-controls-panel" id="heatmap-chart-settings">
    <label>股票池<FormSelect aria-label="热力图股票池" value={pool} onChange={e=>setPool(e.target.value)}><option value="all">源覆盖全部证券</option><option value="watchlist">我的自选</option><option value="sp500">标普500成分表</option><option value="nasdaq100">纳指100成分表</option></FormSelect></label>
    <label>收益周期<FormSelect aria-label="热力图收益周期" value={period} onChange={e=>setPeriod(e.target.value)}><option value="1d">源日涨跌</option><option value="1wk" disabled={!coverage.data?.counts?.['1wk']}>一周</option><option value="1mo" disabled={!coverage.data?.counts?.['1mo']}>一月</option><option value="ytd" disabled={!coverage.data?.counts?.ytd}>年初至今</option></FormSelect></label>
    <label>市值<FormSelect aria-label="热力图市值筛选" value={minimum} onChange={e=>setMinimum(e.target.value)}><option value="0">全部市值</option><option value="1000000000">≥ 10亿美元</option><option value="10000000000">≥ 100亿美元</option><option value="100000000000">≥ 1000亿美元</option></FormSelect></label>
    <label>搜索<FormInput aria-label="热力图搜索" placeholder="代码、公司或行业" value={query} onChange={e=>setQuery(e.target.value)}/></label>
    {['sp500','nasdaq100'].includes(pool)&&<div className="heatmap-controls-membership"><button type="button" title="手动刷新公开成分表，不自动轮询" onClick={updateMembership}>刷新自动成分表</button><label>导入公开成分表（JSON：symbols、source_url、as_of）<FormInput aria-label="导入指数成分表" type="file" accept=".json" onChange={e=>membership(e.target.files?.[0])}/></label></div>}
    {membershipNotice&&<p className="heatmap-controls-note" role="status">{membershipNotice}<PathCtas hideChart chartPrimary="overview" /></p>}
    <p className="heatmap-controls-note">成分表只在手动刷新或导入后更新；来源认证与覆盖口径见右侧说明。</p>
   </div>}
   <div className="heatmap-stage-legend">
    <span>面积：证券市值 · 颜色：所选周期涨跌幅</span>
    <span className="sector-color-key"><span>≤ −3%</span>{['#a43449','#a24d59','#74565e','#52606d','#416553','#277c61','#197453'].map(c=><i key={c} style={{background:c}}/>)}<span>≥ +3%</span><small>灰：缺失 · 点击方块下钻</small></span>
    <InfoHint label="图表口径与覆盖" warning={value?.status==='stale'||!!error||unavailable}>
     <p>{sectorTitle} → {industryTitle} · 股票池覆盖 {num(data?.universe?.covered_count)} / {num(data?.universe?.requested_count)} · 缺价格 {num(data?.missing_price_count)} · 缺本周期涨跌 {num(data?.missing_return_count)}{data?.period_note?' · '+data.period_note:''}{data?.history_dates?.length?' · 收盘日期 '+data.history_dates[0]+' ～ '+data.history_dates.at(-1):''}</p>
     <div className="heatmap-stage-metrics">
      <div><small>分类板块 / 行业</small><strong>{num(totals?.sectors)} / {num(totals?.industries)}</strong></div>
      <div><small>证券覆盖</small><strong>{num(totals?.count)}</strong></div>
      <div><small>上涨 / 下跌</small><strong>{num(totals?.up)} / {num(totals?.down)}</strong></div>
      <div><small>涨跌数据市值覆盖</small><strong>{ratio(totals?.coverage_pct)}</strong></div>
     </div>
     <p>来源时点与抓取时间不是同一件事：抓取 {timeCN(value?.data?.retrieved_at||value?.timestamp)}；{data?.source_time_note||'来源时点未标注'}。ok=抓取成功≠实时；陈/快照均保留原源时点与取得时间，不改写成“现在”。</p>
     <p><a href={value?.data?.source_url} target="_blank" rel="noreferrer">Nasdaq 股票筛选器 ↗</a> · {value?.status==='stale'?'陈（保留原时间）':'来源快照'}。分类使用来源全部可用板块/行业，保留未分类；缺少有效市值或非普通股等未绘制 {num(data?.excluded_count)} 项。面积按证券市值，颜色为本周期涨跌幅；涨跌幅按市值加权，且只覆盖当期有涨跌数据的证券。证券样本是来源覆盖的证券，不等于全部美股公司，也不等于全市场总市值。</p>
     <p>个股图每行业显示前 12 只，其余合并；完整证券见下方成分明细。{data?.universe?.membership?' · 成分版本 '+data.universe.membership.as_of+'（'+(data.universe.membership.source_type==='automatic_public_dataset'?'公开版本化数据，非指数运营方认证':'用户提供，待核实')+'）':''}{['sp500','nasdaq100'].includes(pool)&&!data?.universe?.membership?' · 尚无可信成分表，不使用名称猜测成分':''}</p>
    </InfoHint>
   </div>
   <p className="heatmap-stage-status" role="status">{statusLine}<PathCtas hideChart chartPrimary="overview" /></p>
   {unavailable?<div className="empty">{data?.reason||'来源数据暂不可用，请稍后重新读取。'}<PathCtas hideChart extras={['trends']} chartPrimary="overview" /></div>:!data?<div className="empty">{error||value?.data?.reason||'正在加载全部可用行业…'}<PathCtas hideChart chartPrimary="overview" /></div>:!totals?.count?<div className="empty" role="status">没有匹配的证券，请调整筛选。 <button type="button" className="heatmap-reset-hit" title="重置筛选" onClick={reset}>重置筛选</button> <PathCtas hideChart extras={['search']} chartPrimary="overview" /></div>:<>
    <div ref={ref} className="industry-treemap" role="img" aria-label="按证券市值分配面积的板块行业个股热力图"/>
    <div className="heatmap-controls-detail">
     <button type="button" title="展开或收起成分说明" className="heatmap-controls-detail-toggle" aria-expanded={detailOpen} aria-controls="heatmap-components-detail" onClick={()=>setDetailOpen(open=>!open)}>成分明细 · {num(data.total_items)} 项</button>
     {detailOpen&&<div className="heatmap-controls-detail-body" id="heatmap-components-detail">
      <div className="heatmap-table-title"><strong>{view==='stock'?'个股':view==='sector'?'板块':'行业'}明细</strong><FormSelect aria-label="热力图排序" value={sort} onChange={e=>setSort(e.target.value)}><option value="cap">市值从大到小</option><option value="up">涨幅优先</option><option value="down">跌幅优先</option></FormSelect></div>
      <div className="heatmap-detail-list">{sorted.map((r:any,i:number)=><button key={r.symbol||[r.sector,r.industry].filter(Boolean).join('|')||i} title={"打开" + SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{if(e.shiftKey){const name=r.symbol||r.name||'';const ch=typeof r.change_pct==='number'?` ${r.change_pct>=0?'+':''}${r.change_pct.toFixed(2)}%`:'';try{await navigator.clipboard.writeText(`${name}${ch}`)}catch{};return}openRow(r)}}><span><strong>{r.symbol||r.name}</strong><small>{r.symbol?r.name:(r.sector_name||r.sector)+' · '+(r.industry||'')}{r.count?` · ${r.count}只`:''}</small></span><span>{cap(r.market_cap??r.value)}</span><b className={typeof r.change_pct==='number'?(r.change_pct>0?'up':r.change_pct<0?'down':''):''}>{pct(r.change_pct)}</b></button>)}</div>
      <div className="heatmap-pagination"><button title="上一页" disabled={page===0} onClick={()=>setPage(p=>p-1)}>上一页</button><span>{page+1} / {pages}</span><button type="button" title="下一页" disabled={page>=pages-1} onClick={()=>setPage(p=>p+1)}>下一页</button></div>
     </div>}
    </div>
   </>}
  </section>}
 </div>;
}

export default memo(HeatmapDesk);
