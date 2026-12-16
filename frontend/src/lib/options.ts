export const numeric=(v:any)=>typeof v==='number'&&Number.isFinite(v);
export const number=(v:any,digits=2)=>numeric(v)?v.toLocaleString('en-US',{maximumFractionDigits:digits,minimumFractionDigits:digits}):'—';
export const quantity=(v:any)=>numeric(v)?v.toLocaleString('en-US',{maximumFractionDigits:0}):'—';
export const iv=(v:any)=>numeric(v)?`${(v*100).toFixed(2)}%`:'—';
export function aggregate(contracts:any[],key:string){return contracts.length&&contracts.every(c=>numeric(c[key]))?contracts.reduce((s,c)=>s+c[key],0):null}
export function fieldCoverage(contracts:any[],key:string){const count=contracts.filter(c=>numeric(c[key])).length;return {count,total:contracts.length,status:!count?'unavailable':count===contracts.length?'available':'partial'} as const}
export function pairRows(contracts:any[]){const rows=new Map<number,any>();for(const c of contracts){const r=rows.get(c.strike)||{strike:c.strike};r[c.type]=c;rows.set(c.strike,r)}return [...rows.values()].sort((a,b)=>a.strike-b.strike)}
export function tabsKey(event:React.KeyboardEvent,keys:string[],current:string,set:(v:string)=>void,prefix:string){if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();const next=event.key==='Home'?keys[0]:event.key==='End'?keys[keys.length-1]:keys[(keys.indexOf(current)+(event.key==='ArrowRight'?1:keys.length-1))%keys.length];set(next);document.getElementById(prefix+next)?.focus()}}
