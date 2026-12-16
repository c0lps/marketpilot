import {useEffect,useState} from 'react';
import {useApi} from './api';
// Only these backend statuses are projectable. Terminal means "known and not
// active": an unknown status must never stop progress tracking.
const STATUSES=['queued','preparing','running','stopping','completed','failed','cancelled','interrupted'];
const ACTIVE=['queued','preparing','running','stopping'];
const REVISION=/^[0-9a-f]{64}$/;
const FORMAT_ERROR='进度回执格式异常，请稍后重试';
const STATUS_ERROR='未知任务状态，请稍后重试';
type Progress={jobId:string;symbol:string;revision:string;data:any;done:boolean;error:string};
const empty:Progress={jobId:'',symbol:'',revision:'',data:null,done:false,error:''};
// Read the lightweight quick-job projection through the existing useApi
// machinery: it owns cancellation, hidden-tab pause/resume and single-flight
// polling. The first read is a wait=0 snapshot; later reads long-poll with the
// validated cursor. A changed revision changes the path and useApi reads the
// next snapshot immediately; an unchanged revision keeps the same path and the
// normal 1s retry after the 10s wait. No cancellation is ever posted here.
export function useQuickProgress(id:string|null,symbol:string){
 const [progress,setProgress]=useState<Progress>(empty);
 const current=id&&progress.jobId===id&&progress.symbol===symbol?progress:null;
 const cursor=current?.revision||'';
 const path=!id?null:current?.done?null:`/intelligence-job/${encodeURIComponent(id)}/updates?`+(cursor?`after=${cursor}&wait=10`:'wait=0');
 const polled=useApi(path,1000);
 useEffect(()=>{
  if(!id)return;
  const receipt=polled.data;
  // An empty body while loading is not a malformed receipt.
  if(receipt===null||receipt===undefined)return;
  // A malformed receipt for the current request surfaces a retryable error
  // while keeping the last valid same-id/same-symbol projection and cursor.
  const reject=(message:string)=>setProgress(prev=>{
   const same=prev.jobId===id&&prev.symbol===symbol;
   if(same&&prev.error===message)return prev;
   const base=same?prev:{...empty,jobId:id,symbol};
   return{...base,jobId:id,symbol,error:message};
  });
  if(typeof receipt!=='object'||Array.isArray(receipt)){reject(FORMAT_ERROR);return;}
  // Late or foreign receipts are ignored, never shown under another target and
  // never surfaced as this request's error.
  if(receipt.id!==id||receipt.ticker!==symbol)return;
  if(typeof receipt.status!=='string'||!STATUSES.includes(receipt.status)){reject(STATUS_ERROR);return;}
  if(typeof receipt.revision!=='string'||!REVISION.test(receipt.revision)||typeof receipt.changed!=='boolean'){reject(FORMAT_ERROR);return;}
  const done=!ACTIVE.includes(receipt.status);
  setProgress(prev=>{
   if(prev.jobId===id&&prev.symbol===symbol&&!prev.error&&prev.revision===receipt.revision&&prev.done===done&&prev.data===receipt)return prev;
   return{jobId:id,symbol,revision:receipt.revision,data:receipt,done,error:''};
  });
 },[polled.data,id,symbol]);
 return {data:current?.data||null,error:current?.error||(id?polled.error:''),revision:current?.revision||'',done:current?.done||false};
}
