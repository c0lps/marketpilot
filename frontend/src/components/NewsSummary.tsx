import {useApi} from '../lib/api';
import {SOFT_SHIFT_COPY_TITLE_TAIL, SOFT_SHIFT_COPY_STATUS_TAIL, SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_PLAIN} from './SoftPathExits';
import PathCtas from './PathCtas';
const states:Record<string,string>={queued:'排队中',preparing:'准备证据',running:'分析中',completed:'结果已返回',failed:'失败',cancelled:'已取消',interrupted:'已中断',stopping:'停止中'};
function goJudgment(){try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'judgment'}))}catch{}}
export default function NewsSummary({symbol,onMode}:{symbol:string;onMode:(mode:string)=>void}){
 const {data,error}=useApi('/intelligence/'+symbol+'?view=summary',10000),collection=data?.collection,usable=collection?.usable_sources||0;
 return <section className="news-intelligence" aria-label={`${symbol} 新闻与深度解析摘要`}>
 {error?<p className="notice" role="alert">新闻状态刷新失败，当前保留上次摘要；不能据此判断采集正常。 <PathCtas hideChart afterJudgment={<>{' '}<button type="button" className="ghost" title="切换到当日舆情视图" onClick={()=>onMode('news')}>看事件</button></>} /></p>:collection&&['degraded','partial'].includes(collection.status)?<p className="notice" role="status">{usable?'部分新闻来源异常':'新闻来源暂无可用条目'} · {usable} / {collection.enabled_sources} 个源可用。已有事件保留原始日期，不能当作实时消息。 <PathCtas afterJudgment={<>{' '}<button type="button" className="ghost" title="切换到当日舆情视图" onClick={()=>onMode('news')}>看事件</button></>} /></p>:collection?.status==='pending'?<p className="source-note" role="status">新闻来源待首次采集。 <PathCtas hideChart afterJudgment={<>{' '}<button type="button" className="ghost" title="切换到当日舆情视图" onClick={()=>onMode('news')}>看事件</button></>} /></p>:null}
 {data?.instrument?.asset_type==='etf'&&<p className="source-note" title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(String(data?.instrument?.note||''))}}>{data.instrument.note}</p>}
 <div className="news-intel-summary"><button title={"切换到当日舆情视图" + SOFT_SHIFT_COPY_TITLE_TAIL} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(data?.lead?.title||'等待后台采集')}catch{};return}onMode('news')}}><small>当日舆情 · {data?.event_count||0} 条 / {usable} 个源可用</small><strong>{data?.lead?.title||'等待后台采集'}</strong></button><button title={"切换到深度解析视图" + SOFT_SHIFT_COPY_STATUS_TAIL} onClick={async(e)=>{if(e.shiftKey){try{await navigator.clipboard.writeText(`深度解析 · ${states[data?.deep?.status]||'未生成'}`)}catch{};return}onMode('deep')}}><small>深度解析 · {states[data?.deep?.status]||'未生成'}</small><strong>经济数据 · 财报 · 趋势与波动场景</strong></button></div>
 </section>;
}
