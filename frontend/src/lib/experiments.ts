/** Read-only experiment views. Unknown values never become zero or evidence approval. */
export type Experiment = {
 id:string; codes:string[]; config:Record<string,unknown>; metrics:Record<string,number|null>;
 hash:string|null; folds:number; source:string; original:Record<string,any>;
};
export const metricLabels:Record<string,string>={annual_return:'年化收益',total_return:'累计收益',sharpe:'Sharpe',sortino:'Sortino',max_drawdown:'最大回撤',win_rate:'胜率',trade_count:'交易笔数',avg_turnover:'平均换手'};
export const metricKeys=Object.keys(metricLabels);
const ratios=new Set(['annual_return','total_return','max_drawdown','win_rate','avg_turnover']);
export function finiteNumber(value:unknown):number|null {
 if(typeof value!=='number'&&(typeof value!=='string'||!value.trim()))return null;
 if(typeof value==='string'&&!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim()))return null;
 const number=Number(value);return Number.isFinite(number)?number:null;
}
export function metricText(key:string,value:unknown):string {
 const n=finiteNumber(value);if(n===null)return '—';
 return ratios.has(key)?Number.isFinite(n*100)?`${(n*100).toFixed(2)}%`:'—':n.toLocaleString('en-US',{maximumFractionDigits:key==='trade_count'?0:2});
}
function record(value:any):Record<string,any>{return value&&typeof value==='object'&&!Array.isArray(value)?value:{}}
export function normalizeExperiments(payload:any):Experiment[] {
 const data=Array.isArray(payload)?payload:payload?.data;
 const rows=Array.isArray(data)?data:Array.isArray(data?.items)?data.items:[];
 const seen=new Set<string>();
 return rows.flatMap((raw:any)=>{
  if(!raw||typeof raw!=='object')return [];
  const id=raw.run_id||raw.id;if(typeof id!=='string'||! /^[A-Za-z0-9_-]{1,128}$/.test(id)||seen.has(id))return [];
  seen.add(id);
  const config={...record(raw.params),...record(raw.config)};
  for(const key of ['codes','start_date','end_date','interval'])if(config[key]==null&&raw[key]!=null)config[key]=raw[key];
  for(const key of ['start_date','end_date']){
   const date=config[key];const time=typeof date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(date)?Date.parse(date):NaN;
   if(!Number.isFinite(time)||new Date(time).toISOString().slice(0,10)!==date)config[key]=null;
  }
  const codes=Array.isArray(config.codes)?[...new Set<string>(config.codes.filter((x:unknown)=>typeof x==='string').map((x:string)=>x.trim().toUpperCase().replace(/\.US$/,'')))].filter(Boolean).sort():[];
  const metrics=Object.fromEntries(Object.entries(record(raw.metrics)).map(([k,v])=>[k,finiteNumber(v)]));
  const hash=typeof raw.code_sha256==='string'&&/^[a-f\d]{64}$/i.test(raw.code_sha256)?raw.code_sha256:null;
  const wf=record(raw.walk_forward),folds=Array.isArray(wf.windows)?wf.windows.length:0;
  return [{id,codes,config,metrics,hash,folds,source:typeof config.source==='string'?config.source:'未记录',original:raw}];
 });
}
export function experimentGaps(run:Experiment):string[] {
 const gaps:string[]=[];
 if(!run.codes.length)gaps.push('标的');
 if(!run.config.start_date||!run.config.end_date)gaps.push('区间');
 if(!run.config.interval)gaps.push('周期');
 if(finiteNumber(run.config.initial_cash)===null)gaps.push('初始资金');
 if(finiteNumber(run.config.commission)===null)gaps.push('佣金');
 if(finiteNumber(run.config.slippage)===null)gaps.push('滑点');
 if(!run.config.currency)gaps.push('资金币种');
 if(!run.config.source)gaps.push('数据源');
 if(!run.config.adjustment)gaps.push('复权口径');
 if(!run.config.data_sha256)gaps.push('数据版本哈希');
 if(!run.config.engine)gaps.push('执行引擎');
 if(!run.config.position_adjustment)gaps.push('调仓方式');
 if(!run.hash)gaps.push('代码哈希');
 if(!run.folds)gaps.push('滚动分段记录');
 if(!Object.values(run.metrics).some(v=>v!==null))gaps.push('指标');
 return gaps;
}
const basisFields=[['codes','标的组合'],['start_date','起始日期'],['end_date','截止日期'],['interval','数据周期'],['initial_cash','初始资金'],['currency','资金币种'],['commission','佣金'],['slippage','滑点'],['source','数据源'],['adjustment','复权口径'],['data_sha256','数据版本哈希'],['engine','执行引擎'],['position_adjustment','调仓方式']] as const;
export function comparisonBasis(runs:Experiment[]):{state:'empty'|'aligned'|'incomplete'|'different';differences:string[];missing:string[]} {
 if(runs.length<2)return {state:'empty',differences:[],missing:[]};
 const differences:string[]=[],missing:string[]=[];
 for(const [key,label] of basisFields){
  const numeric=['initial_cash','commission','slippage'].includes(key);
  const values=runs.map(run=>key==='codes'?(run.codes.length?run.codes.join('|'):null):numeric?finiteNumber(run.config[key]):run.config[key]);
  if(values.some(v=>v===null||v===undefined||v===''))missing.push(label);
  const known=values.filter(v=>v!==null&&v!==undefined&&v!=='').map(v=>JSON.stringify(v));
  if(new Set(known).size>1)differences.push(label);
 }
 return {state:differences.length?'different':missing.length?'incomplete':'aligned',differences,missing};
}
export function selectExperiments(runs:Experiment[],query:string,asset:string,evidence:string,sort:string):Experiment[] {
 const needle=query.trim().toLowerCase();
 const rows=runs.filter(r=>(asset==='all'||r.codes.includes(asset))&&(!needle||`${r.id} ${r.codes.join(' ')}`.toLowerCase().includes(needle))&&(evidence==='all'||evidence==='hash'&&r.hash||evidence==='folds'&&r.folds>0||evidence==='gaps'&&experimentGaps(r).length>0));
 if(sort==='source')return rows;
 return [...rows].sort((a,b)=>{
  const x=finiteNumber(a.metrics[sort]),y=finiteNumber(b.metrics[sort]);
  if(x===null||y===null)return x===y?0:x===null?1:-1;
  return sort==='max_drawdown'?Math.abs(x)-Math.abs(y):y-x;
 });
}
export type EquityPoint={time:number;value:number};
export function normalizedEquity(rows:unknown):EquityPoint[] {
 if(!Array.isArray(rows))return [];
 const points=new Map<number,number>();
 for(const row of rows){
  if(!row||typeof row!=='object')continue;
  const raw=row.timestamp??row.date??row.time;
  const time=typeof raw==='string'&&/^\d{4}-\d{2}-\d{2}/.test(raw)?Date.parse(raw):NaN;
  const value=finiteNumber(row.equity??row.total_value??row.value);
  if(Number.isFinite(time)&&value!==null)points.set(time,value);
 }
 const ordered=[...points].sort(([a],[b])=>a-b);const base=ordered[0]?.[1];
 if(!Number.isFinite(base)||base<=0)return [];
 return ordered.map(([time,value])=>({time,value:value/base*100})).filter(p=>Number.isFinite(p.value));
}
export function comparisonExport(runs:Experiment[],basis:ReturnType<typeof comparisonBasis>){
 return {schema_version:1,exported_at:new Date().toISOString(),scope:'只读回测记录；不包含私密配置或产物路径；不是策略审核或投资建议',basis,runs:runs.map(r=>({run_id:r.id,codes:r.codes,config:Object.fromEntries(basisFields.filter(([key])=>key!=='codes').map(([key])=>[key,r.config[key]??null])),metrics:r.metrics,code_sha256:r.hash,walk_forward_recorded_windows:r.folds,unverified:['数据版本/点时与复权','前视偏差独立检查','样本外协议与样本量']}))};
}
