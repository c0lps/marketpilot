import {useCallback,useEffect,useRef,RefObject} from 'react';
import * as echarts from 'echarts/core';
export function usePersistentEChart(ref:RefObject<HTMLDivElement|null>){
 const instance=useRef<echarts.ECharts|null>(null),observer=useRef<ResizeObserver|null>(null);
 const dispose=useCallback(()=>{observer.current?.disconnect();instance.current?.dispose();instance.current=null;observer.current=null},[]);
 useEffect(()=>()=>dispose(),[dispose]);
 useEffect(()=>{if(!ref.current)dispose()});
 return useCallback(()=>{if(!ref.current)return null;if(instance.current?.getDom()!==ref.current){dispose();instance.current=echarts.init(ref.current);observer.current=new ResizeObserver(()=>instance.current?.resize());observer.current.observe(ref.current)}return instance.current},[ref,dispose]);
}
