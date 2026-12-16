import {useEffect,useRef,useState} from 'react';
import {createChart,CandlestickSeries,LineSeries,ColorType,createSeriesMarkers,type UTCTimestamp} from 'lightweight-charts';
import {useApi,dateTime,money} from '../lib/api';
import {FormSelect} from '../lib/FormFields';
import MTFReplaySlider from './MTFReplaySlider';
import MTFBacktest from './MTFBacktest';
import {studyPath,matchesStudy} from '../lib/mtfContext';
import {containingBar,sharedTimeRange} from '../lib/mtfSync';
import PathCtas, {goExpandJudgment} from './PathCtas';
import {SOFT_CHART_OPEN_ALT_TITLE, SOFT_SHIFT_COPY_TAIL, SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_OHLC} from './SoftPathExits';
function goChart(){goExpandJudgment()}
const periods:Record<string,string>={'5m':'5分钟','15m':'15分钟','1h':'1小时','1d':'日K'};
const directions:Record<string,string>={up:'向上排列',down:'向下排列',neutral:'排列中性',insufficient:'预热不足'};
const timestamp=(value:any)=>typeof value==='number'?dateTime(value*1000):'—';
const statusName:Record<string,string>={ok:'抓取成功',stale:'陈（保留原时间）',partial:'部分数据',unavailable:'不可用'};

function StudyCharts({frames,signals,onSelect,view,selectedId}:{frames:any[];signals:any[];onSelect:(s:any)=>void;view:{current:any};selectedId?:string}){
 const first=useRef<HTMLDivElement>(null),second=useRef<HTMLDivElement>(null);
 const [hover,setHover]=useState<any[]>([]),[ranges,setRanges]=useState<any[]>([]);
 useEffect(()=>{
  let syncing=false,initializing=true;const handles:any[]=[],cleanup:Array<()=>void>=[];
  setHover([]);
  for(const [index,element] of [first.current,second.current].entries()){
   const frame=frames[index];if(!element||!frame?.bars.length)continue;
   const chart=createChart(element,{autoSize:true,height:340,layout:{background:{type:ColorType.Solid,color:'#111a25'},textColor:'#b2c1cf'},grid:{vertLines:{color:'#22303f'},horzLines:{color:'#22303f'}},localization:{timeFormatter:(value:any)=>new Date(Number(value)*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})},timeScale:{timeVisible:frame.interval!=='1d',secondsVisible:false,tickMarkFormatter:(value:any,kind:any)=>new Date(Number(value)*1000).toLocaleString('zh-CN',kind<=2?{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit'}:{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',hour12:false})},rightPriceScale:{minimumWidth:55}});
   const fine=frame.bars.at(-1).close<1;
   const candles=chart.addSeries(CandlestickSeries,{upColor:'#61cfa7',downColor:'#eb8197',wickUpColor:'#61cfa7',wickDownColor:'#eb8197',borderVisible:false,priceFormat:{type:'price',precision:fine?4:2,minMove:fine?.0001:.01}});
   const points:any[]=frame.bars.map((b:any)=>({time:b.time as UTCTimestamp,open:b.open,high:b.high,low:b.low,close:b.close})),bounds=[...frame.bars];
   const end=frames[0]?.bars?.at(-1)?.time;
   // A blank time anchor aligns the right edge; it contains no OHLC/price and
   // is never used by the signal engine or crosshair data lookup.
   if(end&&end>frame.bars.at(-1).time){points.push({time:end as UTCTimestamp});bounds.push({time:end})}
   candles.setData(points);
   for(const [n,color] of [['21','#dbbc78'],['55','#75bfff'],['144','#cc91e7']]){
    const line=chart.addSeries(LineSeries,{title:'EMA'+n,color,lineWidth:1,priceLineVisible:false,lastValueVisible:false});line.setData(frame.ema[n]||[]);
   }
   for(const key of ['high','low']){
    const level=frame.levels[key];if(!level)continue;
    const times=frame.bars.filter((b:any)=>b.time>=level.confirmed_at);if(!times.length)continue;
    const line=chart.addSeries(LineSeries,{color:key==='high'?'#df9a87':'#79bca5',lineWidth:1,lineStyle:2,priceLineVisible:false,lastValueVisible:false});
    line.setData([times[0],...(times.length>1?[times[times.length-1]]:[])].map((b:any)=>({time:b.time as UTCTimestamp,value:level.price})));
   }
   const markers:any[]=frame.fractals.slice(-4).map((p:any)=>({time:p.pivot_at,position:p.kind==='high'?'aboveBar':'belowBar',color:'#b1a6d9',shape:'circle',text:p.kind==='high'?'顶':'底'}));
   const markedSignals=index===0?(selectedId?signals.filter(s=>s.id===selectedId):signals.slice(-3)):[];
   for(const signal of markedSignals){if(frame.bars.some((b:any)=>b.time===signal.formed_at))markers.push({time:signal.formed_at,position:signal.direction==='up'?'belowBar':'aboveBar',color:'#e4c278',shape:signal.direction==='up'?'arrowUp':'arrowDown',text:signal.direction==='up'?'上破观察':'下破观察'})}
   markers.sort((a,b)=>a.time-b.time);createSeriesMarkers(candles,markers);
   chart.timeScale().fitContent();handles[index]={chart,candles,frame,bounds,element,markedSignals};
  }
  handles.forEach((handle,index)=>{
   handle.chart.timeScale().subscribeVisibleTimeRangeChange((range:any)=>{
    if(initializing||!range)return;
    // The target may apply its scale on the next animation frame. Publish its
    // actual range even when no further synchronization is necessary.
    setRanges(handles.map(h=>h.chart.timeScale().getVisibleRange()));
    if(syncing)return;const target=handles[1-index];if(!target)return;
    view.current={range:{from:Number(range.from),to:Number(range.to)},follow:Number(range.to)>=handle.frame.bars.at(-1).time};
    const aligned=sharedTimeRange(target.bounds,{from:Number(range.from),to:Number(range.to)});if(!aligned)return;
    const current=target.chart.timeScale().getVisibleRange();if(current&&Math.abs(Number(current.from)-aligned.from)<1&&Math.abs(Number(current.to)-aligned.to)<1)return;
    syncing=true;try{target.chart.timeScale().setVisibleRange(aligned)}finally{syncing=false}
    setRanges(handles.map(h=>h.chart.timeScale().getVisibleRange()));
   });
   handle.chart.subscribeCrosshairMove((p:any)=>{
    if(syncing||!p.sourceEvent)return;
    const own=p.time?containingBar(handle.frame.bars,Number(p.time)):null,target=handles[1-index];
    const other=p.time&&target?containingBar(target.frame.bars,Number(p.time)):null;
    setHover(index===0?[own,other]:[other,own]);if(!target)return;
    syncing=true;try{if(other)target.chart.setCrosshairPosition(other.close,other.time,target.candles);else target.chart.clearCrosshairPosition()}finally{syncing=false}
   });
   if(index===0)handle.chart.subscribeClick((p:any)=>{const s=handle.markedSignals.find((s:any)=>s.formed_at===Number(p.time));if(s)onSelect(s)});
   const leave=()=>{setHover([]);const target=handles[1-index];if(target){syncing=true;try{target.chart.clearCrosshairPosition()}finally{syncing=false}}};
   handle.element.addEventListener('mouseleave',leave);cleanup.push(()=>handle.element.removeEventListener('mouseleave',leave));
  });
  const own=frames[0]?.bars||[];
  if(own.length){
   const end=own.at(-1).time,span=view.current?.range?view.current.range.to-view.current.range.from:end-own[Math.max(0,own.length-80)].time;
   const desired=!view.current||view.current.follow?{from:end-span,to:end}:view.current.range;
   for(const handle of handles){if(!handle)continue;const range=sharedTimeRange(handle.bounds,desired);if(range)handle.chart.timeScale().setVisibleRange(range)}
  }
  initializing=false;
  setRanges(handles.map(h=>h.chart.timeScale().getVisibleRange()));
  return()=>{cleanup.forEach(fn=>fn());handles.forEach(h=>h?.chart.remove())};
 },[frames,signals,onSelect,view,selectedId]);
 return <div className="mtf-charts">{[first,second].map((ref,index)=>{const f=frames[index],b=hover[index]||f?.bars?.at(-1);return <section key={index} className="mtf-chart-card" aria-label={`${periods[f?.interval]||'周期'}研究图`}><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${periods[f?.interval]||''} · ${directions[f?.alignment]||'数据不足'}`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${periods[f?.interval]||''} · ${directions[f?.alignment]||'数据不足'}`)}catch{}}}}>{periods[f?.interval]} · {directions[f?.alignment]||'数据不足'}</span></h3><p className="mtf-ohlc" title={SOFT_SHIFT_COPY_OHLC} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey||!b)return;const line=`${periods[f?.interval]||''} ${timestamp(b?.time)} 开 ${money(b?.open)} 高 ${money(b?.high)} 低 ${money(b?.low)} 收 ${money(b?.close)}`;try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey&&b){const line=`${periods[f?.interval]||''} ${timestamp(b?.time)} 开 ${money(b?.open)} 高 ${money(b?.high)} 低 ${money(b?.low)} 收 ${money(b?.close)}`;try{await navigator.clipboard.writeText(line)}catch{}}}}>{hover[index]?'十字线':'最后完成K线'} {timestamp(b?.time)}（北京）<br/>开 {money(b?.open)} · 高 {money(b?.high)} · 低 {money(b?.low)} · 收 {money(b?.close)}</p><div ref={ref} className="mtf-chart-canvas"/>{!f?.bars?.length&&<p className="notice">该周期暂无可用的已完成K线。<button type="button" className="ghost" title={SOFT_CHART_OPEN_ALT_TITLE} aria-keyshortcuts="Alt+2" onClick={goChart}>开K线</button> <PathCtas hideChart /></p>}<p className="source-note mtf-visible-range">可视范围 {timestamp(ranges[index]?.from)} — {timestamp(ranges[index]?.to)}（北京）</p><p className="mtf-legend"><span>EMA21</span><span>EMA55</span><span>EMA144</span> · 顶／底均已延后两根确认；右侧空白表示尚无该周期已完成K线</p><p className="source-note">来源 {f?.source||'—'} · {statusName[f?.status]||f?.status||'—'} · 价格单位 {f?.currency||'—'} · 延迟 {f?.delay==='provider delay unverified'?'未核实':f?.delay||'未提供'}<br/>源快照 {f?.source_timestamp?dateTime(f.source_timestamp):'—'} · 获取 {f?.retrieved_at?dateTime(f.retrieved_at):'—'}<br/>完成至 {timestamp(f?.completed_through)}（北京） · 历史 {f?.bars_count||0} 根{f?.bars_count>f?.displayed_count?`，图示最近${f.displayed_count}根`:''}{f?.interval==='1d'?' · 日K，非盘中报价':''}</p>{f?.warnings?.map((w:string)=><p className="notice" key={w}>{w}</p>)}</section>})}</div>
}

export default function MultiTimeframeStudy({symbol}:{symbol:string}){
 const [pair,setPair]=useState(()=>{try{const v=localStorage.getItem('mp.chart.mtfPair');if(v&&v.includes('/'))return v}catch{}return '5m/15m'}),[cursor,setCursor]=useState<number|null>(null),[playing,setPlaying]=useState(false),[selected,setSelected]=useState<any>(null);
 useEffect(()=>{try{localStorage.setItem('mp.chart.mtfPair',pair)}catch{}},[pair]);
 const view=useRef<any>(null);
 const [snapshotId,setSnapshotId]=useState<string|null>(null);
 const [base,confirm]=pair.split('/');
 const result=useApi(studyPath(symbol,base,confirm,cursor,snapshotId),60000);
 const mismatch=result.data&&!matchesStudy(result.data,symbol,base,confirm,snapshotId,cursor);
 const context=JSON.stringify([symbol,pair,snapshotId]);
 const previous=useRef<{context:string;data:any}|null>(null);
 if(previous.current?.context!==context)previous.current=null;
 if(result.data&&!mismatch&&!result.error)previous.current={context,data:result.data};
 // Retain only a validated packet from this exact source context while a new
 // cutoff is loading. An error/mismatch stops display rather than masking it.
 const data=mismatch||result.error?null:result.data||previous.current?.data;
 const pending=!!data&&!result.data;
 function leaveSnapshot(){setSnapshotId(null);setCursor(null);setSelected(null);setPlaying(false);view.current=null}
 const timeline:number[]=data?.timeline||[],index=cursor===null?timeline.length-1:timeline.reduce((found,t,i)=>t<=(cursor??Infinity)?i:found,-1);
 useEffect(()=>{const pause=()=>{if(document.hidden)setPlaying(false)};document.addEventListener('visibilitychange',pause);return()=>document.removeEventListener('visibilitychange',pause)},[]);
 useEffect(()=>{
  if(!playing||!data||data.requested_as_of!==cursor)return;
  if(index>=timeline.length-1){setPlaying(false);return}
  const timer=setTimeout(()=>{setSelected(null);setCursor(timeline[index+1])},1500);return()=>clearTimeout(timer);
 },[playing,data,cursor,index]);
 const onSelect=useRef<(s:any)=>void>(()=>{});onSelect.current=s=>{setSelected(s);setCursor(s.confirmed_at);setPlaying(false)};
 const selectStable=useRef((s:any)=>onSelect.current(s)).current;
 const current=pending?null:selected||null;
 return <section className="mtf-study" aria-label={`${symbol} 多周期研究台`} aria-busy={pending}>
  <div className="mtf-heading"><div><h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${symbol} · 多周期研究`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${symbol} · 多周期研究`)}catch{}}}}>{symbol} · 多周期研究</span></h2><PathCtas hideChart chartPrimary="overview" /><p>公开公式：EMA21／55／144＋五根确认分型＋ATR14 · 上／下破观察候选</p></div><label>周期组合<FormSelect aria-label="多周期组合" value={pair} onChange={e=>{view.current=null;setSnapshotId(null);setPair(e.target.value);setCursor(null);setSelected(null);setPlaying(false)}}><option value="5m/15m">5分钟／15分钟</option><option value="15m/1h">15分钟／1小时</option><option value="1h/1d">1小时／日K</option></FormSelect></label></div>
  <p className="source-note">只显示已完成K线，保留源返回的盘前／盘后数据；图轴和时点均为北京时间。分型在右侧两根完成后才可使用；均线排列是趋势描述，所有标记均不是成交或订单。</p>
  {snapshotId&&<p className="notice" role="status">冻结快照复核 · {data?.snapshot?.created_at?'报告保存于 '+dateTime(data.snapshot.created_at)+'（北京）':(result.error||mismatch?'复核已停止':'正在校验保存输入')}。只读取该报告的原始输入，不抓取当前行情；上方当前报价不属于此快照。<PathCtas hideChart afterJudgment={<>{' '}<button type="button" title="退出快照复核，回到当前截面" onClick={leaveSnapshot}>退出快照复核</button></>} /></p>}
  {mismatch&&<p className="notice" role="alert">返回数据与当前标的、周期或快照不匹配，已停止显示；不会回退为当前行情。 <PathCtas hideChart chartPrimary="overview" /></p>}
  {result.error&&<p className="notice" role="alert">{snapshotId?'快照复核失败：':'读取失败：'}{result.error}。{snapshotId?'已停止复核，不会回退当前历史行情。':'保留的上次数据不能视为本次更新。'} <PathCtas hideChart chartPrimary="overview" /></p>}
  {!data?<p role="status">{mismatch||result.error?'图表未能加载，已停止当前显示。':snapshotId?'正在读取报告保存的两个周期…':'正在读取两个周期的历史数据…'}<PathCtas hideChart chartPrimary="overview" /></p>:<>
   <div className="mtf-replay"><button disabled={!timeline.length} aria-pressed={cursor!==null} title="打开或关闭时间轴光标核对" onClick={()=>{setCursor(cursor===null?timeline[Math.max(0,timeline.length-60)]:null);setSelected(null);setPlaying(false)}}>{cursor===null?'进入同步回放':snapshotId?'回到快照末尾':'回到最新完成K线'}</button><button disabled={pending||cursor===null||index>=timeline.length-1} title={playing?'暂停多周期回放':'播放多周期回放'} onClick={()=>setPlaying(!playing)}>{playing?'暂停回放':'播放'}</button><button disabled={pending||cursor===null||index>=timeline.length-1} title="推进到下一时间点" onClick={()=>{setCursor(timeline[index+1]);setSelected(null);setPlaying(false)}}>下一根</button><MTFReplaySlider key={context} timeline={timeline} index={Math.max(0,index)} onCommit={stamp=>{setCursor(stamp);setSelected(null);setPlaying(false)}} onScrub={()=>{setSelected(null);setPlaying(false)}}/><span>{data.requested_as_of===null?(snapshotId?'快照末尾':'最新截面'):(snapshotId?'复核截至':'回放截至')} {timestamp(data.as_of)}（北京）</span></div>
   {pending&&<p className="notice" role="status">正在载入{cursor===null?'最新完成截面':timestamp(cursor)+'（北京）'}；图表与条件仍显示 {timestamp(data.as_of)}（北京），载入完成后更新。 <PathCtas hideChart chartPrimary="overview" /></p>}
   {data.status!=='ok'&&<p className="notice" role="status">部分周期缺失、陈（过期）或存在数据质量缺口，观察候选可能暂停；请查看各图来源状态。 <PathCtas hideChart chartPrimary="overview" /></p>}
   <StudyCharts frames={data.frames} signals={data.signals} onSelect={selectStable} view={view} selectedId={selected?.id}/>
   <div className="mtf-conditions">{(['up','down'] as const).map(direction=>{const point=current?.direction===direction?current:data.conditions?.[direction];return <section key={direction}><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${direction==='up'?'上破观察':'下破观察'}`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${direction==='up'?'上破观察':'下破观察'}`)}catch{}}}}>{direction==='up'?'上破观察':'下破观察'} · 条件核对{current?.direction===direction?'（选中候选）':''}</span></h3><ul>{point?.conditions?.length?point.conditions.map((c:any)=><li key={c.key}><span className={'mtf-condition '+c.status}>{c.status==='pass'?'满足':c.status==='unknown'?'数据不足':'未满足'}</span><span>{c.label}<small>{['up','down','neutral','insufficient'].includes(c.detail)?directions[c.detail]:c.detail}</small></span></li>):<li>已完成K线不足，暂无可核对条件。 <PathCtas chartPrimary="overview" /></li>}</ul><p className="source-note">阈值 {money(point?.threshold)} · 上根ATR {money(point?.atr)} · 2×ATR距离 {money(point?.reference_distance)}<br/>关键位确认于 {timestamp(point?.level?.confirmed_at)}（北京），仅作结构与波动参考。</p></section>})}</div>
   <section className="mtf-signals"><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`观察候选 · ${data.signals_count} 条`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`观察候选 · ${data.signals_count} 条`)}catch{}}}}>观察候选 · {data.signals_count} 条</span></h3><p className="source-note">显示最近{data.signals.length}条。点击候选或图中箭头，定位到其确认时点。观察候选不计作成交；下方可按需运行本地成本回测。</p>{data.signals.length?<div>{data.signals.slice().reverse().map((s:any)=><button key={s.id} className={selected?.id===s.id?'active':''} title={"选中" + SOFT_SHIFT_COPY_TAIL} onClick={async(e)=>{if(e.shiftKey){const line=`${s.direction==='up'?'上破观察':'下破观察'} · ${timestamp(s.confirmed_at)} · 阈值 ${money(s.threshold)}`;try{await navigator.clipboard.writeText(line)}catch{};return}selectStable(s)}}>{s.direction==='up'?'上破观察':'下破观察'} · {timestamp(s.confirmed_at)} · 阈值 {money(s.threshold)}</button>)}</div>:<p>当前截面未形成满足全部条件的候选；可回放或查看未满足项。</p>}{selected&&<button type="button" title="取消选中信号，查看当前截面" onClick={()=>setSelected(null)}>取消选中，查看当前截面条件</button>}</section>
   <details><summary title="展开公式证据与边界">公式、证据与边界</summary><p>EMA使用前N根均值初始化，再按2/(N+1)递推；不足144根不判断完整排列。严格五根分型要求中心高／低点超过左右各两根，相等不确认；盘中缺口窗口不连接。突破使用上一根结束前已确认的关键位及0.1×上根ATR作为固定缓冲。</p><p>ATR14以14个真实波幅均值初始化，随后按Wilder方法递推。参数是透明研究起点，未证明最优。</p><p>规则版本 {data.version} · 所有计算在本地完成，不消耗模型额度。</p>{data.limitations.map((s:string)=><p key={s}>{s}</p>)}<p>图中只显示最近500根，指标使用取得的完整前缀计算。源时点、抓取时点与已完成时点分别展示。</p><p><a href="https://www.tradingview.com/support/solutions/43000502589-moving-averages/" target="_blank" rel="noreferrer">均线公式</a> · <a href="https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/fractals" target="_blank" rel="noreferrer">分型定义</a></p><pre>{JSON.stringify({parameters:data.parameters,evidence:data.frames.map((f:any)=>({interval:f.interval,hash:f.evidence_hash,history_start:f.history_start,completed_through:f.completed_through})),selected_signal:selected},null,2)}</pre></details>
  </>}
  <MTFBacktest symbol={symbol} base={base} confirm={confirm} asOf={cursor} snapshotId={snapshotId} onReportLoaded={id=>{if(snapshotId&&snapshotId!==id)leaveSnapshot()}} onLocate={(id,stamp)=>{setSnapshotId(id);setCursor(Math.floor(stamp));setSelected(null);setPlaying(false);view.current=null;document.querySelector('.mtf-heading')?.scrollIntoView({behavior:'smooth',block:'start'})}}/>
 </section>
}
