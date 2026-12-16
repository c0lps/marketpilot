import {FormSelect} from './../lib/FormFields';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_REPLAY_RESULT, SOFT_SHIFT_COPY_STRAT_SCAN} from './SoftPathExits';
import {useEffect,useState} from 'react';
function goJudgment(){try{window.dispatchEvent(new CustomEvent('mp.desk.tab',{detail:'judgment'}))}catch{}}
import {useApi, money, dateTime} from '../lib/api';
import {replayView} from '../lib/stockUnderstanding';
import InfoHint from './InfoHint';
import PathCtas from './PathCtas';

const names: Record<string, string> = {trend: '趋势跟踪', mean_reversion: '均值回归', momentum: '动量', event: '事件', options_flow: '期权流', ml_factor: 'ML因子'};

// 默认只给一句历史参考结论：不挂六策略卡、筛选、回测设置和 JSON。
// 原回测入口、策略明细与计算依据完整保留在“高级回放工具”折叠里。
// 高级区的策略明细与原始记录也必须受同 ticker 护栏，不能一边说已忽略一边展示别的股票。
export default function StockStrategyPanel({symbol, onBacktest, busy, onResearch}: {symbol: string; onBacktest: () => void; busy: boolean; onResearch: () => void}) {
 const result = useApi('/signals/' + symbol, 120000);
 const data = result.data && result.data.data;
 const view = replayView(result.data, symbol, result.error);
 const ticker = String(symbol || '').toUpperCase();
 const owned = !!data && typeof data === 'object' && String(data.ticker || '').toUpperCase() === ticker;
 const [filter, setFilter] = useState(()=>{try{const v=localStorage.getItem('mp.strategy.filter');if(v)return v}catch{}return 'all'});
 useEffect(()=>{try{localStorage.setItem('mp.strategy.filter',filter)}catch{}},[filter]);
 const [advanced, setAdvanced] = useState(false);
 const [panelOpen, setPanelOpen] = useState(false);
 const rows = owned && Array.isArray(data.strategies) ? data.strategies.filter((s: any) => filter === 'all' || s.validation === 'validated') : [];
 return (
  <section className="stock-strategy-panel" aria-label={`${symbol} 策略回放`}>
   <div className="stock-strategy-heading">
    <div>
     <div className="info-hint-heading">
      <h2><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${symbol} · 策略回放`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${symbol} · 策略回放`)}catch{}}}}>{symbol} · 策略回放</span></h2>
      <InfoHint label="回放说明">
       <p className="stock-strategy-note">{view.note}</p>
       {view.sourceLine ? <p className="stock-strategy-note">{view.sourceLine}</p> : null}
      </InfoHint>
     </div>
     <p title={SOFT_SHIFT_COPY_REPLAY_RESULT} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(String(view.headline||''))}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(String(view.headline||''))}catch{}}}}>{view.headline}</p>
    </div>
    <div className="stock-strategy-actions">
     <button type="button" title="查看策略影响解读" onClick={onResearch}>查看影响解读</button>
    </div>
   </div>
   {result.error && <p role="alert">策略数据刷新失败：{result.error} <PathCtas hideChart chartPrimary="overview" /></p>}
   {view.kind === 'foreign' ? <p role="status">已忽略与当前股票不一致的回放数据。 <PathCtas hideChart chartPrimary="overview" /></p> : null}
   <details
    className="stock-strategy-advanced"
    open={panelOpen}
    onToggle={(event: any) => {
     const open = !!(event && event.currentTarget && event.currentTarget.open);
     setPanelOpen(open);
     if (open) setAdvanced(true);
    }}
   >
    <summary title="展开或收起「高级回放工具」">高级回放工具</summary>
    {advanced ? (
     owned ? (
      <>
       <div className="stock-strategy-meta">
        <label>
         证据范围
         <FormSelect aria-label="策略证据范围" value={filter} onChange={(e: any) => setFilter(e.target.value)}>
          <option value="all">全部策略候选</option>
          <option value="validated">已有审核证据</option>
         </FormSelect>
        </label>
        <span>信号参考价 {money(data?.price)} · 源时间 {dateTime(data?.price_timestamp)}（北京）</span>
       </div>
       <div className="stock-strategy-actions">
        <button title="提交趋势回测任务" type="button" className="primary" disabled={busy} onClick={onBacktest}>
         {busy ? '提交中…' : '进行趋势回测'}
        </button>
       </div>
       <p className="stock-strategy-note">点击回测会使用现有 Vibe 引擎与模型额度，并进入回测任务页；策略候选不等于买卖建议。</p>
       <div className="stock-strategy-grid">
        {rows.map((s: any) => (
         <article key={s.strategy} title={SOFT_SHIFT_COPY_STRAT_SCAN} onClick={async(e)=>{if(!e.shiftKey)return;const line=`${names[s.strategy]||s.strategy} · ${s.action||''} · ${s.validation==='validated'?'有审核证据':'候选'}${s.backtest_run?` · ${s.backtest_run}`:''}`;try{await navigator.clipboard.writeText(line)}catch{}}}>
          <div>
           <h3><span title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(String(names[s.strategy] || s.strategy || ''))}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(String(names[s.strategy] || s.strategy || ''))}catch{}}}}>{names[s.strategy] || s.strategy}</span></h3>
           <span className="tag">{s.action} · {s.validation === 'validated' ? '有审核证据' : '候选'}</span>
          </div>
          <p>{s.rationale}</p>
          {s.backtest_run && <small>回测记录：{s.backtest_run}</small>}
         </article>
        ))}
       </div>
       {!rows.length && (
        <div className="empty">
         {!result.data ? <>正在载入当前股票策略… <PathCtas hideChart chartPrimary="overview" /></> : filter === 'validated' ? <>当前没有匹配审核回测。<PathCtas chartPrimary="overview" /></> : <>暂无可用策略数据。<PathCtas chartPrimary="overview" /></>}
        </div>
       )}
       <p className="stock-strategy-note">计算依据与回放记录（原始 JSON）</p>
       <pre>{JSON.stringify({replay_id: data?.replay_id, validated_backtests: data?.validated_backtests, rejected_backtests: data?.rejected_backtests}, null, 2)}</pre>
      </>
     ) : (
      <p className="stock-strategy-note">回放数据不属于当前股票，已忽略；高级工具不展开其它股票的策略、回测与原始记录。</p>
     )
    ) : (
     <p className="stock-strategy-note">展开后才加载六策略明细、证据筛选、回测入口与原始记录。</p>
    )}
   </details>
  </section>
 );
}
