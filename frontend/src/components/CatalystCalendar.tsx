import InfoHint from './InfoHint';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_EVENT_PLAIN} from './SoftPathExits';
import CalendarTimeline from './CalendarTimeline';
import {FormSelect,FormInput} from './../lib/FormFields';
import {useEffect,useState} from 'react';
import {api,useApi,refreshApiPrefix,dateET} from '../lib/api';
import {download,eventResearch,chartEvent} from '../lib/download';
import {localToUTC} from '../lib/time';
import {zoneLabel} from '../lib/calendarTimeline';
import PathCtas from './PathCtas';
const value=(v:any)=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString():'—';
export default function CatalystCalendar({symbol,compact=false}:{symbol:string;compact?:boolean}){
 const [earningsDate,setEarningsDate]=useState(dateET(Date.now()));
 const {data,error}=useApi('/calendar/'+symbol+'?earnings_date='+earningsDate,300000),[scope,setScope]=useState(()=>{try{return localStorage.getItem('mp.cal.scope')||'all'}catch{return 'all'}}),[zone,setZone]=useState(()=>{try{return localStorage.getItem('mp.cal.zone')||'America/New_York'}catch{return 'America/New_York'}}),[days,setDays]=useState(()=>{try{const v=localStorage.getItem('mp.cal.days');if(v==='7'||v==='14'||v==='30'||v==='60'||v==='90')return v}catch{}return '30'}),[selectedState,setSelected]=useState<any>(null),[notice,setNotice]=useState(''),[entry,setEntry]=useState(false),[release,setRelease]=useState(false),[clock,setClock]=useState(Date.now());
 useEffect(()=>{try{localStorage.setItem('mp.cal.scope',scope);localStorage.setItem('mp.cal.zone',zone);localStorage.setItem('mp.cal.days',days)}catch{}},[scope,zone,days]);
 const identity=useApi('/instruments/'+symbol,60000);
 const relatedSymbols=identity.data?.ticker===symbol&&Array.isArray(identity.data.related_symbols)?identity.data.related_symbols:[];
 const [entryScope,setEntryScope]=useState(symbol);
 const [title,setTitle]=useState(''),[when,setWhen]=useState(''),[precision,setPrecision]=useState('date'),[url,setUrl]=useState(''),[period,setPeriod]=useState(''),[unit,setUnit]=useState(''),[fields,setFields]=useState<Record<string,string>>({}),[published,setPublished]=useState('');
 useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),60000);return()=>clearInterval(timer)},[]);
 useEffect(()=>{
  if(!selected||!data)return;
  const ticker=(data as any).ticker;
  if(ticker&&String(ticker).toUpperCase()!==symbol.toUpperCase()){setSelected(null);return}
  const found=currentEvents.find((e:any)=>e?.id===selected.id);
  if(found)setSelected(found);
 },[data,symbol]);
 const ticker=(data as any)?.ticker;
 const sameTicker=!ticker||String(ticker).toUpperCase()===symbol.toUpperCase();
 const currentEvents=Array.isArray(data?.events)?data.events:[];
 const selected=sameTicker?currentEvents.find((e:any)=>e?.id===selectedState?.id&&(!e.scope||e.scope==='macro'||e.scope===symbol||relatedSymbols.includes(e.scope)))||null:null;
 useEffect(()=>{if(!selected)return;const onKey=(e:KeyboardEvent)=>{if(e.key!=='Escape')return;if((e.target as HTMLElement)?.closest('input,textarea,select,[contenteditable]'))return;e.preventDefault();e.stopPropagation();setSelected(null)};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[selected]);
 const rows=sameTicker?currentEvents.filter((e:any)=>e&&((Date.parse(e.scheduled_at)>=clock-7*86400000&&Date.parse(e.scheduled_at)<=clock+Number(days)*86400000)||e.query_date===earningsDate)&&(scope==='all'||scope==='macro'&&e.scope==='macro'||scope==='stock'&&e.scope!=='macro')):[];
 const fmt=(e:any)=>{
  const ms=Date.parse(e?.scheduled_at);
  if(!Number.isFinite(ms))return '日期待确认';
  try{
   return new Intl.DateTimeFormat('zh-CN',{timeZone:zone,month:'2-digit',day:'2-digit',...(e.time_precision==='timestamp'?{hour:'2-digit',minute:'2-digit'}:{})}).format(new Date(ms));
  }catch{
   return '日期待确认';
  }
 };
 async function save(kind:string){try{let body:any;if(kind==='entry')body={title,scheduled_at:localToUTC(precision==='date'?when+'T00:00':when,zone),scope:entryScope,url,period,date_confirmed:false,time_precision:precision};else body={...Object.fromEntries(['actual','consensus','previous','previous_revised'].map(k=>[k,fields[k]?.trim()?Number(fields[k]):null])),unit,period,url,published_at:localToUTC(published,zone)};await api(kind==='entry'?'/calendar-entry':'/calendar-values/'+selected.id,body);refreshApiPrefix('/calendar/');setNotice('已保存用户材料，保留来源和版本，尚未独立核验');setEntry(false);setRelease(false)}catch(e:any){setNotice(e.message)}}
 function open(e:any){setSelected(e);setRelease(false);setEntry(false);setPeriod(e.period||'');setUrl(e.sources?.[0]?.url||'');setUnit(e.unit||'');setFields({});setPublished('')}
 return <section className="panel catalyst-calendar">
  <div className="panel-title">
   <h2 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${symbol} · 经济与财报日历`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${symbol} · 经济与财报日历`)}catch{}}}}>{symbol} · 经济与财报日历</h2>
   <span>{zoneLabel(zone)}</span>
   <InfoHint label="日历状态说明">{'日程只代表原定时间与来源；仅日期的事件不补具体时刻。“已取得数值”只说明记录了实际值，不等于独立核验。过去且缺少实际值的事件显示“结果待获取”，不表示尚未公布。来源「陈（保留原时间）」只标记缓存回退并保留原时点，不代表没有日程；「抓取成功」只表示抓取成功，不等于实时。'}</InfoHint>
  </div>
  {notice&&<p role="status">{notice}<PathCtas hideChart chartPrimary="overview" /></p>}
  {error&&<p role="alert">日历刷新失败，保留原始日程：{error}<PathCtas hideChart extras={['trends']} chartPrimary="overview" /></p>}
  {!sameTicker&&<p role="status">返回的日历代码为 {String(ticker)}，与当前 {symbol} 不同，已隐藏他股日程。 <PathCtas hideChart chartPrimary="overview" /></p>}
  <details className="calendar-tools">
   <summary title="展开或收起「日历工具」">日历工具</summary>
   <div className="workstation-controls">
    <FormSelect aria-label="日历范围" value={scope} onChange={e=>setScope(e.target.value)}>
     <option value="all">全部关联</option>
     <option value="macro">经济发布</option>
     <option value="stock">个股催化</option>
    </FormSelect>
    <FormSelect aria-label="日历时区" value={zone} onChange={e=>setZone(e.target.value)}>
     <option value="America/New_York">纽约 ET</option>
     <option value="Asia/Shanghai">北京</option>
    </FormSelect>
    <FormSelect aria-label="日历窗口" value={days} onChange={e=>setDays(e.target.value)}>
     <option value="7">回看一周＋未来一周</option>
     <option value="30">回看一周＋未来一月</option>
     <option value="90">回看一周＋未来季度</option>
    </FormSelect>
    <label>财报查询日（ET）<FormInput aria-label="财报查询日期" type="date" value={earningsDate} onChange={e=>setEarningsDate(e.target.value||dateET(Date.now()))}/>
    </label>
    <button type="button" title="下载日历证据 JSON（本机）" onClick={()=>download(symbol+'-calendar.json',JSON.stringify(data,null,2),'application/json')}>导出日历</button>
    <button type="button" className="cal-copy-scan" title="复制当前窗口可见日程" onClick={async()=>{const line=rows.slice(0,12).map((e:any)=>`${e.title||'未命名'}${e.scheduled_at?` · ${fmt(e)}`:''}`).join(' · ');try{await navigator.clipboard.writeText(line||'暂无可见日程')}catch{}}}>复制可见</button><PathCtas hideChart extras={['trends']} chartPrimary="overview" afterJudgment={<>{' '}<button type="button" onClick={()=>{setEntry(!entry);setSelected(null);setRelease(false);setTitle('');setWhen('');setUrl('');setPeriod('')}} title="展开手写官方日程补充表单">补充官方日程</button></>} />
   </div>
  </details>
  {entry&&<form onSubmit={e=>{e.preventDefault();save('entry')}}>
   <label>关联范围<FormSelect aria-label="补充日程关联范围" value={entryScope} onChange={e=>setEntryScope(e.target.value)}>
    <option value={symbol}>{symbol}</option>
    <option value="macro">市场宏观</option>
   </FormSelect>
   </label>
   <label>催化事项<FormInput aria-label="催化事项标题" required minLength={5} value={title} onChange={e=>setTitle(e.target.value)}/>
   </label>
   <div className="workstation-controls">
    <label>时间精度<FormSelect aria-label="催化时间精度" value={precision} onChange={e=>{setPrecision(e.target.value);setWhen('')}}>
     <option value="date">仅日期</option>
     <option value="timestamp">日期和时点</option>
    </FormSelect>
    </label>
    <label>{zone==='America/New_York'?'纽约':'北京'}时间<FormInput aria-label="催化发布时间" type={precision==='date'?'date':'datetime-local'} required value={when} onChange={e=>setWhen(e.target.value)}/>
    </label>
   </div>
   <label>来源链接<FormInput aria-label="催化来源链接" required type="url" value={url} onChange={e=>setUrl(e.target.value)}/>
   </label>
   <label>统计期<FormInput aria-label="催化统计期" value={period} onChange={e=>setPeriod(e.target.value)}/>
   </label>
   <p>用户补充材料保留待核实标识，不自动视为官方已确认日期。</p>
   <button type="button" className="primary" title="保存日程备注">保存日程</button>
  </form>}
  <CalendarTimeline events={rows} symbol={symbol} zone={zone} clock={clock} compact={compact} onOpen={open} relatedSymbols={relatedSymbols}/>
  {!rows.length&&<p role="status">{data?<>当前窗口没有可得日程，可查看来源或补充原始材料。 <button type="button" className="cal-copy-scan" title="放宽到近90天并看全部范围" onClick={()=>{setDays('90');setScope('all')}}>放宽窗口</button><PathCtas hideChart chartPrimary="overview" /></>:<>正在读取官方日程…<PathCtas hideChart chartPrimary="overview" /></>}</p>}
  {selected&&<div className="event-reader">
   <button type="button" title="关闭日历详情（Esc）" aria-keyshortcuts="Escape" aria-label="关闭日历详情" onClick={()=>setSelected(null)}>关闭</button>
   <h3 title={SOFT_SHIFT_COPY_EVENT_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText(`${symbol} · ${selected.title}`)}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText(`${symbol} · ${selected.title}`)}catch{}}}}>{selected.title}</h3>
   <p>{fmt(selected)} · 统计期 {selected.period||'未提供'}</p>
   <div className="desk-metrics">{[['实际',selected.actual],['预期',selected.consensus],['前值',selected.previous],['修订前值',selected.previous_revised],['预期差',selected.surprise]].map(([name,v])=>
    <div key={String(name)}>
     <small>{name}</small>
     <strong>{value(v)}</strong>
    </div>)}</div>
   {selected.split_ratio&&<p>{'\u62c6\u5206\u6bd4\u4f8b'} {selected.split_ratio}</p>}
   {selected.dividend_rate!=null&&<p>{'\u6e90\u63d0\u4f9b\u6bcf\u80a1\u6d3e\u606f'} {selected.dividend_rate} {'\u00b7 \u5e01\u79cd\u4ee5\u539f\u516c\u544a\u4e3a\u51c6'}</p>}
   <p>{selected.unit||'单位未提供'} · {selected.values_basis==='not_provided'?'发布值尚未接入':selected.values_basis?.startsWith('provider_consensus')?'Nasdaq 预定日程与 EPS 共识，非实际发布值':selected.values_basis?.startsWith('public_provider_calendar')?'自动公开来源；发布时间及延迟未验证':selected.values_basis?.startsWith('provider_corporate_calendar')?'Nasdaq \u516c\u53f8\u884c\u52a8\u65e5\u7a0b\uff0c\u9700\u53d1\u884c\u4eba\u786e\u8ba4':selected.values_basis==='official_ir_event'?'公司官方IR结构化日程':'用户提供材料，待独立核验'}；日程不等于发布本体。</p>
   {(selected.sources||[]).map((s:any,i:number)=>
    <a key={i} href={s.url} target="_blank" rel="noreferrer">{s.name} ↗ </a>)}
   <div className="workstation-controls">
    <button type="button" onClick={()=>eventResearch(symbol,{...selected,event_id:selected.id})} title="打开研究台核对此次发布（可能计费）">研究此次发布</button>
    <button type="button" onClick={()=>chartEvent({...selected,published_at:selected.scheduled_at},symbol)} title="在图表工作台定位该日程">定位行情日期</button>
    <button type="button" title="手动补充本机发布值，不自动抓取" onClick={()=>setRelease(!release)}>补充发布值／修订</button>
   </div>
   {release&&<form onSubmit={e=>{e.preventDefault();save('values')}}>
    <div className="workstation-controls">{[['actual','实际'],['consensus','预期'],['previous','前值'],['previous_revised','修订前值']].map(([key,label])=>
     <label key={key}>{label}<FormInput aria-label={'发布值'+label} type="number" step="any" value={fields[key]||''} onChange={e=>setFields({...fields,[key]:e.target.value})}/>
     </label>)}</div>
    <label>共同单位<FormInput aria-label="发布值单位" required value={unit} onChange={e=>setUnit(e.target.value)}/>
    </label>
    <label>统计期<FormInput aria-label="发布值统计期" required value={period} onChange={e=>setPeriod(e.target.value)}/>
    </label>
    <label>原始来源<FormInput aria-label="发布值来源" type="url" required value={url} onChange={e=>setUrl(e.target.value)}/>
    </label>
    <label>原始发布时间（当前所选时区）<FormInput aria-label="发布值原始时间" type="datetime-local" required value={published} onChange={e=>setPublished(e.target.value)}/>
    </label>
    <p>只填写同一单位和统计口径；未取得的字段留空。没有真实预期来源时不填预期。{' '}
<PathCtas hideChart extras={['trends']} chartPrimary="overview" /></p>
    <button type="button" className="primary" title="保存日程新版本">保存新版本</button>
   </form>}
   <details>
    <summary title="展开发布值版本">发布值版本（{selected.vintages?.length||0}）</summary>{selected.vintages?.map((v:any,i:number)=>
    <p key={i}>{v.published_at||('抓取 '+v.recorded_at+' · 源发布时间未提供')} · {v.period} · 实际 {value(v.actual)} · 前值 {value(v.previous)} → 修订 {value(v.previous_revised)} · {v.unit} · {v.values_basis?.startsWith('public_provider')?'公开来源自动采集':'用户提供'}</p>)}
   </details>
  </div>}
  <details>
   <summary title="展开或收起「日历来源与覆盖」">日历来源与覆盖</summary>{data?.sources?.map((s:any)=>
   <p key={s.source}>
    <a href={s.url} target="_blank" rel="noreferrer">{s.source}</a> · {({ok:'抓取成功',stale:'陈（保留原时间）',unavailable:'暂不可用',not_applicable:'不适用'} as Record<string,string>)[s.status]||s.status}{s.reason?' · '+(s.reason==='access_denied'?'访问被拒':s.reason):''}</p>)}{data?.limitations?.map((s:string)=>
   <p key={s}>{s}</p>)}
  </details>
 </section>
}
