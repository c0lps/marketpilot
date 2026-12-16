import {useEffect,useState} from 'react';
export function requestBudget(path:string){return path.startsWith('/macro-impact')||path.startsWith('/calendar/')?40000:path.startsWith('/flow/')?55000:path.startsWith('/options')?40000:path.startsWith('/ask')?180000:path.startsWith('/history/')||path.startsWith('/global-history/')||path.startsWith('/industry-heatmap')?30000:20000}
export async function api(path:string,body?:any,method='POST',options:{signal?:AbortSignal;timeout?:number;newsRevision?:string;cache?:RequestCache}={}){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort('timeout'),options.timeout??requestBudget(path)),abort=()=>controller.abort('cancelled');
 options.signal?.addEventListener('abort',abort,{once:true});if(options.signal?.aborted)abort();
 const headers:Record<string,string>={};
 if(body!==undefined)headers['Content-Type']='application/json';
 // 修订头只在精确的完整视图 poll GET 上发送：POST、preview/summary/
 // quick-cache、其它 GET 以及格式不合法的修订都保持原有传输。
 if(body===undefined&&method==='GET'&&NEWS_POLL_GET.test(path)&&typeof options.newsRevision==='string'&&NEWS_REVISION.test(options.newsRevision))headers['X-MarketPilot-News-Revision']=options.newsRevision;
 try{const r=await fetch('/api'+path,{...(body===undefined?{}:{method,body:JSON.stringify(body)}),...(Object.keys(headers).length?{headers}:{}),...(options.cache?{cache:options.cache}:{}),signal:controller.signal});
 if(!r.ok){let detail=r.statusText;try{detail=(await r.json()).detail||detail}catch{}const error:any=new Error(typeof detail==='string'?detail:JSON.stringify(detail));error.status=r.status;throw error}return await r.json();}
 catch(e:any){if(controller.signal.aborted){if(controller.signal.reason==='timeout')throw new Error('请求超时，请稍后重试');throw new DOMException('请求已取消','AbortError')}throw e}
 finally{clearTimeout(timeout);options.signal?.removeEventListener('abort',abort)}
}
type Snapshot={data:any;error:string};
type NewsBase={ticker:string;revision:string;events:any[]};
type Entry={snapshot:Snapshot;listeners:Map<()=>void,number>;timer?:ReturnType<typeof setTimeout>;controller?:AbortController;loading:boolean;reload?:boolean;base?:NewsBase;protocol?:boolean};
const requests=new Map<string,Entry>();
// Only the exact full `/intelligence/<symbol>` GET is polled with the events
// revision. summary/preview/quick-cache/intelligence-job, every other GET and
// every POST keep their existing transport. The logical path stays the shared
// entry/lifecycle key; only the network URL gains `?view=poll`.
const NEWS_POLL_PATH=/^\/intelligence\/[^\/?#]+$/,NEWS_POLL_GET=/^\/intelligence\/[^\/?#]+\?view=poll$/,NEWS_REVISION=/^[0-9a-f]{64}$/,NEWS_POLL_VERSION='news-poll:v1';
// Decode the path segment before comparing with the payload ticker so
// `/intelligence/%5EVIX` matches `^VIX`; malformed or separator-bearing
// encodings are rejected instead of matching a different symbol.
function newsSymbol(path:string){
 const encoded=path.slice('/intelligence/'.length);
 try{const decoded=decodeURIComponent(encoded);return decoded&&!/[\/?#]/.test(decoded)?decoded:null}catch{return null}
}
// Synthesise the original full view for components and keep the internal poll
// envelope out of the product path. A rejected payload returns null so the
// caller can perform its single no-revision recovery.
function applyPoll(entry:Entry,path:string,raw:any){
 if(!raw||typeof raw!=='object'||Array.isArray(raw))return null;
 const symbol=newsSymbol(path);if(!symbol)return null;
 const ticker=raw.ticker;
 if(typeof ticker!=='string'||ticker.toUpperCase()!==symbol.toUpperCase())return null;
 const poll=raw._news_poll;
 if(poll===undefined){
  // A backend without view=poll still answers the default full contract.
  if(!Array.isArray(raw.events))return null;
  entry.protocol=false;entry.base=undefined;return raw;
 }
 if(!poll||typeof poll!=='object'||Array.isArray(poll))return null;
 if(poll.version!==NEWS_POLL_VERSION||typeof poll.events_revision!=='string'||!NEWS_REVISION.test(poll.events_revision)||typeof poll.events_unchanged!=='boolean'||!Number.isInteger(poll.events_count)||poll.events_count<0)return null;
 // Spread copies the payload's own enumerable keys (including a JSON
 // `__proto__` key) as data properties, so no assignment can reach a
 // prototype setter and no ordinary key is dropped.
 const rest:any={...raw};delete rest._news_poll;
 if(poll.events_unchanged){
  if('events' in rest)return null;
  const base=entry.base;
  if(!base||base.ticker.toUpperCase()!==symbol.toUpperCase()||base.revision!==poll.events_revision||base.events.length!==poll.events_count)return null;
  return {...rest,events:base.events};
 }
 if(!Array.isArray(rest.events)||rest.events.length!==poll.events_count)return null;
 entry.base={ticker,revision:poll.events_revision,events:rest.events};
 return rest;
}
async function readNews(path:string,entry:Entry,signal:AbortSignal){
 const poll=(revision?:string)=>api(path+'?view=poll',undefined,'GET',{signal,newsRevision:revision,cache:'no-store'});
 // Legacy full views (a deployed backend without view=poll, including plain
 // polls after the one-time 422 fallback) must still carry the full ticker and
 // an events array; an unvalidated fallback could show MSFT events under AAPL.
 const legacy=async()=>{const raw=await api(path,undefined,'GET',{signal});const applied=applyPoll(entry,path,raw);if(!applied)throw new Error('新闻视图响应无效');return applied};
 if(entry.protocol===false)return await legacy();
 let raw:any;
 try{raw=await poll(entry.base?.revision)}catch(e:any){
  if(e?.status!==422)throw e;
  // Only an explicit 422 means the deployed backend predates view=poll: fall
  // back once to the original full GET and poll plainly for this entry.
  entry.protocol=false;entry.base=undefined;
  return await legacy();
 }
 const applied=applyPoll(entry,path,raw);if(applied)return applied;
 // A bad/foreign revision or payload clears the base and recovers with at most
 // one no-revision full read. If that is unusable as well, the previous correct
 // snapshot stays and the existing error surfaces; there is no recursion.
 entry.base=undefined;
 const recovered=applyPoll(entry,path,await poll());
 if(recovered)return recovered;
 throw new Error('新闻轮询响应无效');
}

// Pause polling while the tab is hidden, then resume once on visibility. A
// hidden tab never schedules a new timer and aborts its in-flight request, so
// each key keeps at most one live request; visibilitychange triggers exactly one
// reload per key with listeners.
let hidden=typeof document!=='undefined'&&document.hidden;
function resumeAll(){hidden=false;for(const [path,entry] of requests){if(!entry.listeners.size)continue;if(entry.loading&&entry.controller?.signal.aborted)entry.reload=true;else if(!entry.timer&&!entry.loading)load(path,entry)}}
if(typeof document!=='undefined'){document.addEventListener('visibilitychange',()=>{if(document.hidden){hidden=true;for(const entry of requests.values()){clearTimeout(entry.timer);entry.timer=undefined;entry.controller?.abort()}}else resumeAll()})}
function load(path:string,entry:Entry){if(entry.loading||!entry.listeners.size||hidden)return;entry.loading=true;entry.controller=new AbortController();const signal=entry.controller.signal;const read=NEWS_POLL_PATH.test(path)?readNews(path,entry,signal):api(path,undefined,'GET',{signal});read.then(data=>{entry.snapshot={data,error:''};entry.listeners.forEach((_,fn)=>fn())}).catch(e=>{if(e.name!=='AbortError'){entry.snapshot={data:entry.snapshot.data,error:e.message};entry.listeners.forEach((_,fn)=>fn())}}).finally(()=>{entry.loading=false;entry.controller=undefined;if(entry.listeners.size&&!hidden){const wait=entry.reload?0:Math.min(...entry.listeners.values());entry.reload=false;entry.timer=setTimeout(()=>load(path,entry),wait)}})}
// Re-read mounted views after a one-shot mutation/forced refresh. Never persist force flags in poll keys.
export function refreshApiPrefix(prefix:string){for(const [path,entry] of requests){if(!path.startsWith(prefix))continue;clearTimeout(entry.timer);entry.timer=undefined;if(entry.loading)entry.reload=true;else load(path,entry)}}
export function useApi(path:string|null,period=60000){
 const [result,setResult]=useState<{path:string;data:any;error:string}>({path:'',data:null,error:''});
 useEffect(()=>{if(!path)return;let entry=requests.get(path);if(!entry){entry={snapshot:{data:null,error:''},listeners:new Map(),loading:false};requests.set(path,entry)}const current=entry;
 const update=()=>setResult({path,...current.snapshot});current.listeners.set(update,period);update();if(!current.timer&&!current.loading)load(path,current);
 return()=>{current.listeners.delete(update);queueMicrotask(()=>{if(!current.listeners.size){clearTimeout(current.timer);current.controller?.abort();if(requests.get(path)===current)requests.delete(path)}})};
 },[path,period]);
 return result.path===path?{data:result.data,error:result.error}:{data:null,error:''};
}
export const money=(n:any)=>typeof n==='number'&&Number.isFinite(n)?n.toLocaleString('en-US',{minimumFractionDigits:Math.abs(n)>0&&Math.abs(n)<1?4:2,maximumFractionDigits:Math.abs(n)>0&&Math.abs(n)<1?4:2}):'—';
export const pct=(n:any)=>typeof n==='number'&&Number.isFinite(n)?`${n>0?'+':''}${n.toFixed(2)}%`:'—';
export const tone=(n:any)=>typeof n==='number'&&Number.isFinite(n)?n>0?'up':n<0?'down':'':'';
export const signed=(n:any)=>typeof n==='number'&&Number.isFinite(n)?`${n>0?'+':''}${n.toFixed(2)}`:'—';
export const dateTime=(v:any)=>v?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'—';
export function dateET(value:string|number){const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(value));const get=(type:string)=>parts.find(p=>p.type===type)?.value;return `${get('year')}-${get('month')}-${get('day')}`}
export const QUOTE_SILENCE_MS=45000;
export function quoteTransport(live:any,connected:boolean,clock=Date.now()){
 const received=live?._received_at;
 return !connected?'disconnected':!live?'waiting':typeof received!=='number'||clock-received>QUOTE_SILENCE_MS?'quiet':'streaming';
}
export function useQuote(symbol:string,quotes:Record<string,any>,connected:boolean){
 const [clock,setClock]=useState(Date.now());
 useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),5000);return()=>clearInterval(timer)},[]);
 const live=quotes[symbol],transport=quoteTransport(live,connected,clock),polled=useApi(transport!=='streaming'?'/quote/'+symbol:null,15000),fetched=polled.data;
 const data=live&&fetched?(Date.parse(live.retrieved_at||'')>=Date.parse(fetched.retrieved_at||'')?live:fetched):live||fetched;
 return {data,error:polled.error,transport,notice:transport==='quiet'?'该股推送超过45秒未更新，已启用HTTP补取。':transport==='disconnected'?'推送连接中断，已启用HTTP补取。':''};
}
