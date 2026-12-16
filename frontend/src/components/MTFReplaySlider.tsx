import {useEffect,useRef,useState} from 'react';
import {SOFT_SHIFT_COPY_REPLAY_T} from './SoftPathExits';
import {FormInput} from '../lib/FormFields';
import {dateTime} from '../lib/api';
import PathCtas from './PathCtas';

// Keep pointer/keyboard feedback local. Only the final settled position needs
// source validation and chart computation on the server.
export default function MTFReplaySlider({timeline,index,onCommit,onScrub}:{timeline:number[];index:number;onCommit:(stamp:number)=>void;onScrub:()=>void}){
 const [draft,setDraft]=useState(index);
 const pending=useRef<number|null>(null),timer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
 const commit=useRef(onCommit);commit.current=onCommit;
 const indexRef=useRef(index);indexRef.current=index;
 function cancel(){clearTimeout(timer.current);timer.current=undefined;pending.current=null}
 function flush(){const stamp=pending.current;cancel();if(stamp!==null)commit.current(stamp)}
 useEffect(()=>{cancel();setDraft(index)},[index]);
 useEffect(()=>{
  const hide=()=>{if(document.hidden){cancel();setDraft(indexRef.current)}};
  document.addEventListener('visibilitychange',hide);
  return()=>{cancel();document.removeEventListener('visibilitychange',hide)};
 },[]);
 const position=Math.min(Math.max(0,draft),Math.max(0,timeline.length-1));
 return <><FormInput aria-label="多周期回放位置" aria-valuetext={timeline[position]===undefined?'无可用时点':dateTime(timeline[position]*1000)+'（北京）'} type="range" min="0" max={Math.max(0,timeline.length-1)} value={position} disabled={!timeline.length}
  onChange={e=>{const value=Number(e.target.value),stamp=timeline[value];if(stamp===undefined)return;setDraft(value);onScrub();cancel();pending.current=stamp;timer.current=setTimeout(flush,180)}}
  onPointerUp={flush} onPointerCancel={flush} onKeyUp={flush} onBlur={flush}/>
  <small role="status" title={SOFT_SHIFT_COPY_REPLAY_T} tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;const line=timeline[position]===undefined?'无可用时点':dateTime(timeline[position]*1000)+'（北京）';try{await navigator.clipboard.writeText(line)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){const line=timeline[position]===undefined?'无可用时点':dateTime(timeline[position]*1000)+'（北京）';try{await navigator.clipboard.writeText(line)}catch{}}}}>{timeline[position]===undefined?'无可用时点':dateTime(timeline[position]*1000)+'（北京）'}{draft!==index&&timeline[position]!==undefined?' · 停止调整后载入':''}</small>
 {' '}<PathCtas hideChart chartPrimary="overview" /></>;
}
