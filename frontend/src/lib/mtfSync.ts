// Different periods share timestamps, not logical bar indexes.
export function containingBar(bars:any[],stamp:number){
 let lo=0,hi=bars.length-1,index=-1;
 while(lo<=hi){const mid=(lo+hi)>>1;if(bars[mid].time<=stamp){index=mid;lo=mid+1}else hi=mid-1}
 const bar=bars[index];
 return bar&&stamp<bar.available_at?bar:null;
}
export function sharedTimeRange(bars:any[],range:{from:number;to:number}|null){
 if(!range||!bars.length||!Number.isFinite(range.from)||!Number.isFinite(range.to))return null;
 const first=bars[0].time,last=bars[bars.length-1].time;
 if(range.from>=last||range.to<=first||range.from>=range.to)return null;
 // At a history boundary translate the window instead of silently zooming in
 // by clipping only one edge. No prices are synthesized outside source bars.
 const span=Math.min(range.to-range.from,last-first),to=Math.min(last,Math.max(first+span,range.to));
 return span>0?{from:to-span,to}:null;
}
