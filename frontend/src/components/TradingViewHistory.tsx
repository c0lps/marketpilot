import {useEffect,useState} from 'react';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_PERIOD_CMP} from './SoftPathExits';
import {useApi,dateTime} from '../lib/api';
import StockChart from './StockChart';
import './tradingViewHistory.css';
import PathCtas from './PathCtas';
function goJudgment(){try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'judgment'}))}catch{}}
const INTERVALS=[['1m','1分钟'],['5m','5分钟'],['15m','15分钟'],['1h','1小时'],['1d','日K'],['1wk','周K']] as const;
const shown=(value:any)=>value===0?0:value===null||value===undefined||value===''?'—':value;
// Opt-in reference view. It never reads or writes the default Yahoo history,
// the default chart layout, quotes or backtest inputs; anonymous TradingView
// metadata stays labelled as request scope, not as an audit of the source.
function TradingViewHistory({symbol}:{symbol:string}){
 const [interval,setInterval]=useState(()=>{try{const v=localStorage.getItem('mp.chart.tvInterval');if(v&&['1m','5m','15m','1h','1d','1wk'].includes(v))return v}catch{}return '1d'});
 useEffect(()=>{try{localStorage.setItem('mp.chart.tvInterval',interval)}catch{}},[interval]);
 const path=`/history/${symbol}?interval=${interval}&provider=tradingview`;
 const history=useApi(path,60000);
 const envelope=history.data,payload=envelope?.data||{},expected=String(symbol||'').toUpperCase();
 // Only render the receipt that belongs to this symbol and interval. A late
 // response for another path never masks or repaints older data.
 const mismatch=!!envelope&&(String(payload.ticker||'').toUpperCase()!==expected||payload.interval!==interval);
 const chartable=!!envelope&&!mismatch&&['ok','stale'].includes(String(envelope.status))&&Array.isArray(payload.bars)&&payload.bars.length>0;
 const bars=chartable?payload.bars:[];
 const meta=mismatch?{}:payload.meta||{},delay=String(envelope?.delay_level||'unknown'),last=bars[bars.length-1];
 const unfinished=bars.filter((bar:any)=>bar?.closed_when_fetched===false).length;
 const unflagged=bars.filter((bar:any)=>typeof bar?.closed_when_fetched!=='boolean').length;
 const rows:[string,any][]=[
  ['请求代码',meta.requested_symbol],['实际代码',meta.actual_symbol],['行情数据交易所',meta.market_data_exchange],
  ['上市交易所',meta.listing_exchange],['计价币种',meta.currency],
  ['认证方式',meta.authentication==='anonymous'?'anonymous（匿名）':meta.authentication],
  ['请求复权',meta.requested_adjustment],['请求时段',meta.requested_session],
  ['返回时段',meta.returned_session],['子时段',meta.subsession_id],
  ['延迟',delay==='unknown'?'未核验':delay],['获取时间',envelope?dateTime(envelope.retrieved_at)+'（北京）':undefined]
 ];
 return <section className="tv-history" aria-label="TradingView 对照K线">
  <div className="tv-history-head">
   <div><h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('TradingView 对照')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('TradingView 对照')}catch{}}}}>TradingView 对照</span></h3><PathCtas hideChart chartPrimary="overview" /><p>TradingView 匿名参考历史行情。独立对照视图：不改变默认 Yahoo 图表、默认报价与回测输入，也不写入图表布局或历史报告。</p></div>
   <div className="tv-history-intervals" role="group" aria-label="TradingView 对照周期">{INTERVALS.map(([key,name])=><button key={key} type="button" className={interval===key?'active':''} aria-pressed={interval===key} title={SOFT_SHIFT_COPY_PERIOD_CMP} onClick={async(e)=>{if(e.shiftKey){const line=`${symbol||''} · TV对照 ${key}${envelope?.status?` · ${envelope.status}`:''}`;try{await navigator.clipboard.writeText(line)}catch{};return}setInterval(key)}}>{name}</button>)}<button type="button" className="ghost" title="复制当前对照扫读" onClick={async()=>{const line=`${symbol||''} · TV对照 ${interval}${envelope?.status?` · ${envelope.status}`:''}${payload?.bars?.length?` · ${payload.bars.length}根`:''}`;try{await navigator.clipboard.writeText(line)}catch{}}}>复制对照</button></div>
  </div>
  {envelope&&!mismatch?<dl className="tv-history-meta">{rows.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{shown(value)}</dd></div>)}</dl>
   :<p className="tv-history-note" role="status">等待 TradingView 回执：尚未拿到对照数据。 <PathCtas hideChart chartPrimary="overview" /></p>}
  <p className="tv-history-note">实际行情数据交易所为 {shown(meta.market_data_exchange)}，上市交易所为 {shown(meta.listing_exchange)}；实际数据交易所不等于上市交易所或 NASDAQ 主市场，不同市场/时段的日内 OHLC 可能不同。请求口径与元数据仅描述本次请求，不构成授权或审计证明。</p>
  {mismatch?<p className="tv-history-error" role="alert">回执的股票或周期与当前选择不一致，已丢弃旧回执，不绘制K线。<PathCtas hideChart chartPrimary="overview" /></p>:null}
  {!mismatch&&history.error?<p className="tv-history-error" role="alert">{chartable?'刷新失败，显示上次结果：':'读取失败：'}{history.error} <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {!mismatch&&envelope?.status==='stale'?<p className="tv-history-warn" role="status">陈（保留原时间）：这是旧缓存结果，保留原取得时点，不代表当前可得的 TradingView 行情。</p>:null}
  {!mismatch&&!history.error&&envelope?.status==='unavailable'?<p className="tv-history-error" role="alert">{payload.reason||'TradingView 匿名参考源不可用。'} <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {!mismatch&&!history.error&&!envelope?<p className="tv-history-note" role="status">正在读取 TradingView 对照K线… <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {!mismatch&&!history.error&&envelope&&['ok','stale'].includes(String(envelope.status))&&!chartable?<p className="tv-history-note" role="status">{payload.reason||'源返回空K线，未绘制图表。'} <PathCtas hideChart chartPrimary="overview" /></p>:null}
  {chartable?<>
   <StockChart key={`${expected}:${interval}:tradingview-reference`} bars={bars} indicators={payload.indicators} interval={interval} averages={interval!=='1m'} extra={{source:envelope.source||'TradingView reference (anonymous)',asof:last.time}}/>
   <p className="tv-history-caption">最后K线起始时间：{dateTime(last.time*1000)}（北京，K线起点，非最后成交时间） · 获取于 {dateTime(envelope.retrieved_at)}（北京） · 延迟{delay==='unknown'?'未核验':delay}</p>
   <p className="tv-history-note" role="status">{unflagged?`未完成K线：未核验（${unflagged} 根缺少收盘标记）。`:`未完成K线：${unfinished} 根（获取时尚未收盘，不能视为已完成K线）。`} 实际返回时段 {shown(meta.returned_session)}，子时段 {shown(meta.subsession_id)}。 <PathCtas hideChart chartPrimary="overview" /></p>
  </>:null}
 </section>;
}
export default TradingViewHistory;
