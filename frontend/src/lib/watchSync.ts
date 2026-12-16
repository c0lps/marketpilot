import {useEffect,useRef,useState} from 'react';
import {api} from './api';

type WatchState={status:'syncing'|'ready'|'failed';error:string;key:string};
export function useWatchSync(symbols:string[],symbol:string){
 const key=JSON.stringify({symbols:[...new Set([...symbols,symbol])],focus:symbol});
 const [state,setState]=useState<WatchState>({status:'syncing',error:'',key:''}),[retry,setRetry]=useState(0),generation=useRef(0);
 const client=useRef(crypto.randomUUID());
 useEffect(()=>{
  const request=++generation.current,controller=new AbortController();let disposed=false;
  setState({status:'syncing',error:'',key});
  api('/intelligence/watch',{...JSON.parse(key),client_id:client.current,revision:request},'POST',{signal:controller.signal}).then(()=>{
   if(!disposed&&generation.current===request)setState({status:'ready',error:'',key});
  }).catch(error=>{
   if(!disposed&&generation.current===request&&error.name!=='AbortError')setState({status:'failed',error:/Failed to fetch|NetworkError|Load failed|fetch failed/i.test(error.message)?'无法连接监测服务，请稍后重试':error.message,key});
  });
  return()=>{disposed=true;controller.abort()};
 },[key,retry]);
 return {...(state.key===key?state:{status:'syncing' as const,error:'',key}),retry:()=>setRetry(v=>v+1)};
}
