import {dateET} from './api';
export type LogicalViewport={from:number;to:number};
// Map logical coordinates through their actual bar timestamps when history rolls.
function timeAt(times:number[],index:number){
 const left=Math.max(0,Math.min(times.length-2,Math.floor(index)));
 return times[left]+(index-left)*(times[left+1]-times[left]);
}
function indexAt(times:number[],time:number){
 let low=0,high=times.length-1;
 while(high-low>1){const mid=Math.floor((low+high)/2);if(times[mid]<=time)low=mid;else high=mid}
 return low+(time-times[low])/(times[high]-times[low]);
}
export function preserveViewport(previous:number[],next:number[],range:LogicalViewport|null,interval:string):LogicalViewport|null{
 if(!range||previous.length<2||next.length<2)return null;
 if(interval==='1m'&&dateET(previous.at(-1)!*1000)!==dateET(next.at(-1)!*1000))return null;
 const span=Math.max(1,range.to-range.from),oldEnd=previous.length-1,newEnd=next.length-1;
 // At the live edge, follow new bars while retaining zoom and right padding.
 if(range.to>=oldEnd-.5){const to=newEnd+(range.to-oldEnd);return {from:to-span,to}}
 const fromTime=timeAt(previous,range.from),toTime=timeAt(previous,range.to);
 if(toTime<next[0]||fromTime>next.at(-1)!)return null;
 const from=Math.max(-.5,indexAt(next,fromTime)),to=Math.min(newEnd+.5,indexAt(next,toTime));
 return to>from?{from,to}:null;
}
