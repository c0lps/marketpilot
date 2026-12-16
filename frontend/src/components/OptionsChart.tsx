import {useEffect,useRef} from 'react';
import {SOFT_SHIFT_COPY_CHART_TITLE} from './SoftPathExits';
import * as echarts from 'echarts/core';
import {LineChart,BarChart} from 'echarts/charts';
import {GridComponent,TooltipComponent,LegendComponent} from 'echarts/components';
import {CanvasRenderer} from 'echarts/renderers';
import PathCtas from './PathCtas';
echarts.use([LineChart,BarChart,GridComponent,TooltipComponent,LegendComponent,CanvasRenderer]);
export default function OptionsChart({title,option,empty}:{title:string;option:any;empty?:string}){
 const ref=useRef<HTMLDivElement>(null),instance=useRef<echarts.ECharts|null>(null);
 useEffect(()=>{if(!ref.current)return;const chart=echarts.init(ref.current);instance.current=chart;const observer=new ResizeObserver(()=>chart.resize());observer.observe(ref.current);return()=>{observer.disconnect();chart.dispose();instance.current=null}},[]);
 useEffect(()=>{instance.current?.setOption({backgroundColor:'transparent',textStyle:{color:'#a9bccb'},tooltip:{trigger:'axis',confine:true},legend:{bottom:0,textStyle:{color:'#a9bccb'}},grid:{left:54,right:18,top:20,bottom:60},...option},{replaceMerge:['series']})},[option]);
 return <div className="options-chart-wrap" title={SOFT_SHIFT_COPY_CHART_TITLE} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${title}${empty?` · ${empty}`:''}`;try{await navigator.clipboard.writeText(line)}catch{}}}><div className="options-chart" ref={ref} role="img" aria-label={title}/>{empty&&<div className="options-chart-empty" role="status">{empty}{" "}<PathCtas hideChart stopProp chartPrimary="overview" /></div>}</div>;
}
