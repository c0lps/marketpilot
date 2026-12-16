import {usePersistentEChart} from '../lib/chart';
import {SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_TITLE_PLAIN} from './SoftPathExits';
import {useEffect,useRef} from 'react';
import * as echarts from 'echarts/core';
import {TreemapChart} from 'echarts/charts';
import {TooltipComponent} from 'echarts/components';
import {CanvasRenderer} from 'echarts/renderers';
import PathCtas from './PathCtas';
echarts.use([TreemapChart,TooltipComponent,CanvasRenderer]);
const pct=(v:any)=>typeof v==='number'&&Number.isFinite(v)?`${v>=0?'+':''}${v.toFixed(2)}%`:'—';
const color=(v:any)=>typeof v!=='number'||!Number.isFinite(v)?'#354253':v===0?'#52606d':v>0?(v>=2?'#166b50':v>=1?'#238664':'#355f53'):(v<=-2?'#992f46':v<=-1?'#a84859':'#724b54');
export default function SectorHeatmap({value,error,onSelect}:{value:any;error:string;onSelect:(ticker:string)=>void}){
 const ref=useRef<HTMLDivElement>(null),select=useRef(onSelect);select.current=onSelect;const getChart=usePersistentEChart(ref);
 const rows=value?.data?.sectors||[],weights=value?.data?.weights;
 useEffect(()=>{
  if(!ref.current||!rows.length)return;
  const chart=getChart();if(!chart)return;
  chart.setOption({tooltip:{renderMode:'richText',confine:true,formatter:(p:any)=>{
   const d=p.data,q=d.quote;return `${d.name} · ${d.ticker}\n标普500市值权重：${d.value.toFixed(2)}%\nETF 涨跌：${pct(d.change_pct)}\n行情截至：${q.timestamp||'未知'}\n来源：${q.source||'未知'}\n延迟：${q.delay||'未知'}${q.status==='stale'?'\n陈（保留原时间） · 缓存行情已过期':''}`;
  }},series:[{type:'treemap',roam:false,nodeClick:false,breadcrumb:{show:false},left:0,right:0,top:0,bottom:0,sort:'desc',squareRatio:1.2,
   label:{show:true,color:'#fff',fontSize:12,overflow:'truncate',formatter:(p:any)=>`${p.data.name}\n${pct(p.data.change_pct)}\n${p.value.toFixed(2)}%`},
   itemStyle:{borderColor:'#101722',borderWidth:2,gapWidth:2},emphasis:{itemStyle:{borderColor:'#a1e3cf',borderWidth:2}},
   data:rows.map((row:any)=>({...row,value:row.weight_pct,label:{show:row.weight_pct>=5||ref.current!.clientWidth>=450},itemStyle:{color:color(row.change_pct)}}))}]});
  chart.off('click');chart.on('click',(p:any)=>{if(p.data?.ticker)select.current(p.data.ticker)});
 },[value]);
 return <section className="panel sector-cap-panel"><div className="panel-title"><h2 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('板块行情热力图')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('板块行情热力图')}catch{}}}}>板块行情热力图</h2><PathCtas hideChart chartPrimary="overview" /><span>S&amp;P 500 / 市值占比</span></div>
  <p className="source-note">面积按板块流通市值占比分配；颜色为对应 ETF 相对前收的涨跌幅。点击板块查看行情。</p>
  <div className="sector-color-key"><span>跌幅 ≤ −2%</span><i style={{background:'#992f46'}}/><i style={{background:'#a84859'}}/><i style={{background:'#724b54'}}/><i style={{background:'#52606d'}}/><i style={{background:'#355f53'}}/><i style={{background:'#238664'}}/><i style={{background:'#166b50'}}/><span>涨幅 ≥ +2%</span><small>灰色：涨跌数据缺失</small></div>
  {rows.length?<><div ref={ref} className="sector-cap-chart" role="img" aria-label="标普500十一板块市值占比与ETF涨跌幅热力图"/>
   <div className="sector-cap-list" aria-label="板块市值和行情明细">{rows.map((r:any)=><button key={r.ticker} onClick={async(e)=>{if(e.shiftKey){const line=`${r.name||''} ${r.ticker||''} 权重${typeof r.weight_pct==='number'?r.weight_pct.toFixed(2)+'%':'—'} ETF${pct(r.change_pct)}`;try{await navigator.clipboard.writeText(line)}catch{};return}onSelect(r.ticker)}} title={`${r.quote?.source} · ${r.quote?.timestamp} · ${r.quote?.delay}` + SOFT_SHIFT_COPY_TAIL}><span>{r.name}<small>{r.ticker}{r.quote?.status==='stale'?' · 陈（保留原时间）':''}</small></span><span>{r.weight_pct.toFixed(2)}%<small>市值占比</small></span><b style={{color:r.change_pct==null?'#9aa9bb':r.change_pct>=0?'#7be1b6':'#f49baf'}}>{pct(r.change_pct)}</b></button>)}</div>
   <p className="source-note">权重日期：{weights?.data?.as_of} · <a href={weights?.data?.source_url} target="_blank" rel="noreferrer">State Street 官方指数权重 ↗</a>{weights?.status==='stale'?' · 陈（保留原时间） · 权重缓存已过期':''}<br/>仅覆盖标普 500；权重每日公布，ETF 行情延迟按各数据源标注。悬停方块或明细查看行情时间与来源。</p>
  </>:<div className="empty" role="status">{error?`获取失败：${error}`:(value?.data?.reason||'正在获取板块市值权重与行情…')}{" "}<PathCtas hideChart extras={['trends']} chartPrimary="overview" /></div>}
 </section>;
}
