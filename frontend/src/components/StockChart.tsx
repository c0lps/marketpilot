import {FormInput} from './../lib/FormFields';
import {SOFT_SHIFT_COPY_OHLC, SOFT_SHIFT_COPY_SUBPLOT, SOFT_SHIFT_COPY_MEASURE, SOFT_SHIFT_COPY_CALIBER_NOTE} from './SoftPathExits';
import {memo,useEffect,useRef,useState,useId} from 'react';
import {createChart,CandlestickSeries,LineSeries,HistogramSeries,ColorType,LineStyle,PriceScaleMode,createSeriesMarkers,type UTCTimestamp} from 'lightweight-charts';
import {money} from '../lib/api';
import {preserveViewport} from '../lib/chartViewport';
const presets:Record<string,string[]>={momentum:['CRSI','VOL','KDJ'],trend:['RSI','MACD','VOL'],volume:['VOL']};
function StockChart({bars,indicators,interval,averages,extra={}}:{bars:any[];indicators:any;interval:string;averages:boolean;extra?:any}){
 const formId=useId();
 const ref=useRef<HTMLDivElement>(null),[hover,setHover]=useState<any>(null),[visible,setVisible]=useState(presets[extra.preset||'momentum']);
 const names=presets[extra.preset||'momentum'];
 useEffect(()=>setVisible(names),[extra.preset]);
 const height=340+visible.length*125,latest=useRef({bars,indicators,extra}),update=useRef<(()=>void)|null>(null);latest.current={bars,indicators,extra};
 useEffect(()=>{
  setHover(null);if(!ref.current||!bars.length)return;
  const chart=createChart(ref.current,{autoSize:true,height,layout:{background:{type:ColorType.Solid,color:'#111a25'},textColor:'#8fa4ba',panes:{separatorColor:'#314254',separatorHoverColor:'#5c7b94'}},grid:{vertLines:{color:'#22303f'},horzLines:{color:'#22303f'}},timeScale:{borderColor:'#2c3b4a',timeVisible:!['1d','1wk'].includes(interval)},rightPriceScale:{mode:PriceScaleMode.Normal,borderColor:'#2c3b4a',scaleMargins:{top:.1,bottom:.1}}});
  const fine=bars[bars.length-1].close<1,format={type:'price' as const,precision:fine?4:2,minMove:fine?0.0001:0.01};
  const tasks:Array<()=>void>=[],register=(series:any,get:(data:{bars:any[];indicators:any})=>any[])=>{tasks.push(()=>series.setData(get(latest.current)));return series};
  let main:any;
  if(interval==='1m')main=register(chart.addSeries(LineSeries,{color:'#76d5b4',lineWidth:2,priceFormat:format}),d=>d.bars.map(b=>({time:b.time as UTCTimestamp,value:b.close})));
  else main=register(chart.addSeries(CandlestickSeries,{upColor:'#61cfa7',downColor:'#eb8197',borderVisible:false,wickUpColor:'#61cfa7',wickDownColor:'#eb8197',priceFormat:format}),d=>d.bars.map(b=>({...b,time:b.time as UTCTimestamp})));
  main.priceScale().applyOptions({mode:extra.log?PriceScaleMode.Logarithmic:PriceScaleMode.Normal});
  if(averages&&interval!=='1m')for(const [key,color]of [['ma20','#dbbc78'],['ma50','#81a1c8']])register(chart.addSeries(LineSeries,{color,lineWidth:1,priceLineVisible:false,lastValueVisible:false}),d=>{const times=new Set(d.bars.map(b=>b.time));return (d.indicators?.series?.[key]||[]).filter((p:any)=>times.has(p.time))});
  let pane=0;
  for(const name of visible){
   pane++;
   if(name==='VOL'){
    register(chart.addSeries(HistogramSeries,{title:'VOL',priceFormat:{type:'volume'},priceLineVisible:false},pane),d=>d.bars.map(b=>typeof b.volume==='number'&&b.volume>=0?{time:b.time as UTCTimestamp,value:b.volume,color:b.close>=b.open?'#61cfa7':'#eb8197'}:{time:b.time as UTCTimestamp}));
   }else{
    const lines=name==='CRSI'?[['crsi','#389bff','CRSI']]:name==='RSI'?[['rsi14','#389bff','RSI']]:name==='MACD'?[['macd','#ff9c36','MACD'],['macd_signal','#36c2ed','Signal']]:[['kdj_k','#ff9c36','K'],['kdj_d','#36c2ed','D'],['kdj_j','#d877d7','J']];
    for(const [key,color,title]of lines){
     const series=chart.addSeries(LineSeries,{color,title,lineWidth:1,priceLineVisible:false,priceFormat:{type:'price',precision:3,minMove:.001}},pane);
     register(series,d=>{const points=new Map((d.indicators?.series?.[key]||[]).map((p:any)=>[p.time,p.value]));return d.bars.map(b=>points.has(b.time)?{time:b.time as UTCTimestamp,value:points.get(b.time) as number}:{time:b.time as UTCTimestamp})});
     if(title==='CRSI'||title==='K')for(const price of name==='CRSI'?[10,90]:[20,80])series.createPriceLine({price,color:'#4a6075',lineWidth:1,lineStyle:LineStyle.Dashed,axisLabelVisible:false,title:''});
    }
   }
  }
  if(extra.compare&&extra.comparison?.length){
   pane++;const own=new Map<number,number>(bars.map(b=>[b.time,b.close])),common=extra.comparison.filter((b:any)=>own.has(b.time)),first=common[0];
   if(first&&first.close>0&&own.get(first.time)!>0){
    const base=own.get(first.time)!;
    chart.addSeries(LineSeries,{title:extra.symbol+' %',color:'#76d5b4',priceFormat:{type:'percent'},priceLineVisible:false},pane).setData(common.map((b:any)=>({time:b.time,value:(own.get(b.time)!/base-1)*100})));
    chart.addSeries(LineSeries,{title:extra.compare+' %',color:'#dba662',priceFormat:{type:'percent'},priceLineVisible:false},pane).setData(common.map((b:any)=>({time:b.time,value:(b.close/first.close-1)*100})));
   }
  }
  const marks=(extra.eventRows||[]).map((e:any)=>{const time=Date.parse(e.published_at)/1000,b=bars.find(b=>b.time<=time&&time<=(b.available_at||b.time))||bars.find(b=>b.time>=time);return b?{time:b.time,position:'aboveBar' as const,color:'#dba662',shape:'circle' as const,text:e.label||'事件'}:null}).filter(Boolean).sort((a:any,b:any)=>a.time-b.time);
  createSeriesMarkers(main,marks);
  for(const annotation of extra.annotations||[]){
   if(annotation.type==='horizontal')main.createPriceLine({price:annotation.price,color:'#dba662',lineWidth:1,lineStyle:LineStyle.Dashed,axisLabelVisible:true,title:'标注'});
   else if(annotation.points?.length===2){const points=annotation.points.filter((p:any)=>p.time>=bars[0].time&&p.time<=bars[bars.length-1].time).sort((a:any,b:any)=>a.time-b.time);if(points.length===2&&points[0].time!==points[1].time)chart.addSeries(LineSeries,{color:'#dba662',lineWidth:2,priceLineVisible:false,lastValueVisible:false}).setData(points)}
  }
  let anchor:any=null;
  chart.subscribeClick(p=>{const state=latest.current.extra;if(!p.point||!p.time||(p as any).paneIndex>0||state.tool==='cursor')return;const price=main.coordinateToPrice(p.point.y),point={time:Number(p.time),value:Number(price)};if(price===null)return;
   if(state.tool==='horizontal')state.setAnnotations((v:any[])=>[...v,{type:'horizontal',price,time:point.time}]);else if(!anchor)anchor=point;else{const start=anchor;state.setAnnotations((v:any[])=>[...v,{type:state.tool,points:[start,point]}]);anchor=null}
  });
  if(extra.date){const instant=Date.parse(extra.date+'T12:00:00Z')/1000,idx=bars.findIndex(b=>b.time>=instant);if(idx>=0)chart.timeScale().setVisibleLogicalRange({from:Math.max(0,idx-10),to:Math.min(bars.length,idx+10)})}
  const oldLayoutKey='chart-viewport:'+extra.symbol+':'+interval,layoutKey=oldLayoutKey+':'+(extra.replay?'replay':extra.runId||'live');let ready=false,savedViewport:any=null;try{savedViewport=JSON.parse(localStorage.getItem(layoutKey)||(!extra.replay?localStorage.getItem(oldLayoutKey):null)||'null')}catch{}
  chart.timeScale().subscribeVisibleLogicalRangeChange(range=>{if(ready&&range&&extra.symbol)localStorage.setItem(layoutKey,JSON.stringify(range))});
  const exportImage=()=>{const raw=chart.takeScreenshot(true),image=document.createElement('canvas');image.width=raw.width;image.height=raw.height+42;const ctx=image.getContext('2d');if(!ctx)return;ctx.fillStyle='#111a25';ctx.fillRect(0,0,image.width,image.height);ctx.drawImage(raw,0,42);ctx.fillStyle='#d2e0ef';ctx.font='12px sans-serif';ctx.fillText(`${extra.symbol||'股票'} · ${interval} · ${extra.source||'来源见证据包'} · ${extra.replay?'回放截至':'最后K线起点'} ${new Date((extra.asof||bars[bars.length-1].time)*1000).toISOString()} · OHLC原始口径`,10,25);const a=document.createElement('a');a.download=(extra.symbol||'stock')+'-'+interval+'-chart.png';a.href=image.toDataURL();a.click()};
  ref.current.addEventListener('chart-export',exportImage);
  chart.panes().forEach((p,i)=>p.setStretchFactor(i===0?2.48:1));
  chart.subscribeCrosshairMove(p=>setHover(p.time?latest.current.bars.find(b=>b.time===Number(p.time)):null));
  let previous=latest.current.bars.map(b=>b.time);
  update.current=()=>{const next=latest.current.bars.map(b=>b.time),range=preserveViewport(previous,next,chart.timeScale().getVisibleLogicalRange(),interval);tasks.forEach(fn=>fn());if(range)chart.timeScale().setVisibleLogicalRange(range);else chart.timeScale().fitContent();previous=next};tasks.forEach(fn=>fn());
  if(!extra.date){if(savedViewport&&Number.isFinite(savedViewport.from)&&Number.isFinite(savedViewport.to)&&savedViewport.from<bars.length&&savedViewport.to<=bars.length+5)chart.timeScale().setVisibleLogicalRange(savedViewport);else chart.timeScale().fitContent()}ready=true;return()=>{ref.current?.removeEventListener('chart-export',exportImage);update.current=null;chart.remove()};
 },[interval,averages,visible,height,extra.log,extra.compare,extra.comparison,extra.annotations,extra.tool,extra.date]);
 useEffect(()=>{update.current?.()},[bars,indicators]);
 const bar=hover||bars[bars.length-1],value=(key:string)=>{const points=indicators?.series?.[key]||[];return points.find((p:any)=>p.time===bar?.time)?.value},number=(n:any)=>typeof n==='number'?n.toFixed(3):'—';
 return <><div className="stock-ohlc" aria-label="K线行情" title={SOFT_SHIFT_COPY_OHLC} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${hover?"十字线":extra.replay?"回放K线":"最新K线"} 开${money(bar?.open)} 高${money(bar?.high)} 低${money(bar?.low)} 收${money(bar?.close)} 量${typeof bar?.volume==="number"?bar.volume.toLocaleString():"—"}`;try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==="Enter"&&e.shiftKey){const line=`${hover?"十字线":extra.replay?"回放K线":"最新K线"} 开${money(bar?.open)} 高${money(bar?.high)} 低${money(bar?.low)} 收${money(bar?.close)} 量${typeof bar?.volume==="number"?bar.volume.toLocaleString():"—"}`;try{await navigator.clipboard.writeText(line)}catch{}}}}><span>{hover?'十字线':extra.replay?'回放K线':'最新K线'}</span>{[['开',bar?.open],['高',bar?.high],['低',bar?.low],['收',bar?.close]].map(([label,v])=><span key={String(label)}>{label} <b>{money(v)}</b></span>)}<span>量 <b>{typeof bar?.volume==='number'?bar.volume.toLocaleString():'—'}</b></span></div><div className="stock-subindicator-controls" aria-label="副图指标">{names.map(n=><label key={n} title={`显示或隐藏 ${n} 副图 · Shift+点击可复制数值`}><FormInput id={formId+'-'+n} name={'stockchart-'+n} type="checkbox" checked={visible.includes(n)} onChange={()=>setVisible(v=>v.includes(n)?v.filter(k=>k!==n):[...v,n])}/>{n}</label>)}<span className="stock-subindicator-values" title={SOFT_SHIFT_COPY_SUBPLOT} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;const line='CRSI '+number(value('crsi'))+' · K '+number(value('kdj_k'))+' · D '+number(value('kdj_d'))+' · J '+number(value('kdj_j'));try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const line='CRSI '+number(value('crsi'))+' · K '+number(value('kdj_k'))+' · D '+number(value('kdj_d'))+' · J '+number(value('kdj_j'));try{await navigator.clipboard.writeText(line)}catch{}}}}><span className="crsi-color">CRSI {number(value('crsi'))}</span><span className="kdj-k">K {number(value('kdj_k'))}</span><span className="kdj-d">D {number(value('kdj_d'))}</span><span className="kdj-j">J {number(value('kdj_j'))}</span></span></div><div className="workstation-controls"><button title="导出当前图表为图片（本机）" onClick={()=>ref.current?.dispatchEvent(new Event('chart-export'))}>保存图表图片</button><button title="循环调整副图显示顺序" onClick={()=>setVisible(v=>v.length>1?[...v.slice(1),v[0]]:v)}>调整副图顺序</button>{(extra.annotations||[]).filter((a:any)=>a.type==='measure').map((a:any,i:number)=>{const pct=((a.points[1].value/a.points[0].value-1)*100).toFixed(2);const days=Math.abs(a.points[1].time-a.points[0].time)/86400;const line=`测量：${pct}% · ${days} 日`;return <span key={i} role="button" tabIndex={0} title={SOFT_SHIFT_COPY_MEASURE} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(line)}catch{}}}}>测量：{pct}% · {days} 日</span>})}</div><div ref={ref} className="stock-main-chart" style={{height}} aria-label="个股主图及 CRSI、VOL、KDJ 联动副图"/><details className="stock-indicator-method"><summary title={SOFT_SHIFT_COPY_CALIBER_NOTE} onClick={async(e)=>{if(!e.shiftKey)return;e.preventDefault();try{await navigator.clipboard.writeText(`CRSI(3,2,${extra.crsiRank||100}) · KDJ(${extra.kdjLength||9},3,3) · VOL按开收着色`)}catch{}}}>指标参数与计算口径</summary><p>CRSI(3,2,{extra.crsiRank||100})：收盘价RSI、连续涨跌长度RSI与前{extra.crsiRank||100}根收益率百分位的均值，至少{(extra.crsiRank||100)+2}根K线才有数值。KDJ({extra.kdjLength||9},3,3)：K、D初值50，J=3K−2D，J不限制在0–100；平价窗口RSV=50。VOL为源K线成交股数，颜色按该根收盘价相对开盘价。周期切换后重新计算，副图共用缩放与十字线。</p></details></>;
}

export default memo(StockChart);
