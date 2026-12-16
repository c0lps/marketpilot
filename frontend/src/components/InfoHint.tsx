import {useEffect, useRef, useState, type ReactNode} from 'react';
import {SOFT_SHIFT_COPY_HINT_FULL} from './SoftPathExits';
import './infoHint.css';

// 标题旁的阅读说明入口：默认只给结论，把长篇说明收进这里。
// 悬浮自动显示、离开延时可移进气泡阅读；键盘聚焦显示、Escape 关闭；
// 点击可钉住、再点关闭、点外部关闭。只做展示，不发请求、不改业务状态。
let hintSeq = 0;
// 图标到气泡之间有 6px 视觉留白，用短延时桥接鼠标移动。
const CLOSE_DELAY = 120;

type Props = {label: string; children: ReactNode; warning?: boolean};

export function hintShift(right: number, width: number, viewport: number) {
 return Math.max(12 - (right - width), Math.min(0, viewport - 12 - right));
}

export default function InfoHint({label, children, warning = false}: Props) {
 const idRef = useRef('');
 if (!idRef.current) {
  hintSeq += 1;
  idRef.current = 'info-hint-' + hintSeq;
 }
 const [hovered, setHovered] = useState(false);
 const [pinned, setPinned] = useState(false);
 const [focused, setFocused] = useState(false);
 const wrap = useRef<HTMLSpanElement | null>(null);
 const trigger = useRef<HTMLButtonElement | null>(null);
 const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
 const panel = useRef<HTMLSpanElement | null>(null);
 const [shift, setShift] = useState(0);
 const [above, setAbove] = useState(false);
 const open = hovered || pinned || focused;

 function clearTimer() {
  if (timer.current !== null) {
   clearTimeout(timer.current);
   timer.current = null;
  }
 }

 function closeNow() {
  clearTimer();
  setHovered(false);
  setPinned(false);
  setFocused(false);
 }

 function closeLater() {
  clearTimer();
  timer.current = setTimeout(() => {
   timer.current = null;
   setHovered(false);
  }, CLOSE_DELAY);
 }

 function enter() {
  clearTimer();
  setHovered(true);
 }

 function toggle() {
  clearTimer();
  if (pinned) {
   closeNow();
   return;
  }
  setPinned(true);
  setHovered(true);
 }

 // 卸载时清掉待执行的关闭 timer，不留悬挂回调。
 useEffect(() => () => clearTimer(), []);

 useEffect(() => {
  if (!open || typeof window === 'undefined') return;
  const fit = () => {
   if (!wrap.current || !panel.current) return;
   const anchor = wrap.current.getBoundingClientRect();
   const box = panel.current.getBoundingClientRect();
   const mobile = window.innerWidth <= 480;
   setShift(mobile ? 0 : hintShift(anchor.right, box.width, window.innerWidth));
   setAbove(!mobile && anchor.bottom + box.height > window.innerHeight - 12 && anchor.top > box.height + 12);
  };
  fit();
  window.addEventListener('resize', fit);
  return () => window.removeEventListener('resize', fit);
 }, [open, children]);

 // 打开后才挂全局监听，关闭/卸载立即移除，不遗留监听器。
 useEffect(() => {
  if (!open) return;
  function onPointerDown(event: any) {
   const target = event && event.target;
   const inside = !!(wrap.current && target && typeof wrap.current.contains === 'function' && wrap.current.contains(target));
   if (!inside) closeNow();
  }
  function onKeyDown(event: any) {
   const key = event && event.key;
   if (key !== 'Escape' && key !== 'Esc') return;
   event.preventDefault?.();
   event.stopPropagation?.();
   closeNow();
  }
  document.addEventListener('pointerdown', onPointerDown, true);
  document.addEventListener('keydown', onKeyDown, true);
  return () => {
   document.removeEventListener('pointerdown', onPointerDown, true);
   document.removeEventListener('keydown', onKeyDown, true);
  };
 }, [open]);

 return (
  <span
   className="info-hint"
   ref={wrap}
   onMouseEnter={enter}
   onMouseLeave={closeLater}
   onFocus={() => {
    clearTimer();
    setFocused(true);
   }}
   onBlur={(event: any) => {
    const next = event && event.relatedTarget;
    if (wrap.current && next && typeof wrap.current.contains === 'function' && wrap.current.contains(next)) return;
    setFocused(false);
   }}
  >
   <button
    ref={trigger}
    type="button"
    className={'info-hint-trigger' + (warning ? ' is-warning' : '')}
    title={warning ? '查看警告说明（Esc 关闭；Shift+点击可复制正文）' : '查看说明（Esc 关闭；Shift+点击可复制正文）'}
    aria-label={warning ? '查看' + label + '（来源状态异常；Esc 关闭）' : '查看' + label + '（Esc 关闭）'}
    aria-keyshortcuts="Escape"
    aria-expanded={open}
    aria-controls={idRef.current}
    aria-describedby={open ? idRef.current : undefined}
    onClick={toggle}
   >
    <span aria-hidden="true">ⓘ</span>
   </button>
   <span ref={panel} className={'info-hint-panel' + (above ? ' is-above' : '')} style={{transform:`translateX(${shift}px)`}} id={idRef.current} role="tooltip" hidden={!open}>
    <span className="info-hint-body" title={SOFT_SHIFT_COPY_HINT_FULL} onMouseEnter={enter} onClick={async(e)=>{if(!e.shiftKey)return;e.stopPropagation();const text=(e.currentTarget.textContent||"").trim();if(!text)return;try{await navigator.clipboard.writeText(text)}catch{}}}>{children}</span>
   </span>
  </span>
 );
}
