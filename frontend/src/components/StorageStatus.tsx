import {useState} from 'react';
import {SOFT_SHIFT_COPY_PLAIN} from './SoftPathExits';
import {useApi,dateTime} from '../lib/api';
import {AlertTriangle,HardDrive} from 'lucide-react';
import './storageStatus.css';
import PathCtas from './PathCtas';

export const STORAGE_STATUS_PERIOD=60000;
const FILES:[string,string][]=[['sqlite','SQLite'],['sqlite_wal','SQLite WAL'],['sqlite_shm','SQLite SHM'],['duckdb','DuckDB'],['duckdb_wal','DuckDB WAL'],['parquet','Parquet 导出']];
const WARNINGS:Record<string,string>={
 disk_low:'磁盘可用空间低于诊断阈值（1 GiB 或 5%）；仅作提示，不自动清理或停机。',
 volume_unavailable:'无法读取磁盘容量。',
 files_unavailable:'部分固定文件无法统计。',
 database_unavailable:'SQLite 只读检查失败；待同步数量未知，不能当作 0。',
 archive_tracking_unavailable:'该库没有归档操作表，待同步数量无法确认。',
 archive_pending:'存在未完成的归档操作。',
 archive_operations_unknown_state:'有归档操作状态为 NULL/未知，已计入待同步，不能视为已完成。',
 archive_pending_timestamp_unknown:'存在待同步操作，但最早时点不可读。',
 archive_directory_unavailable:'归档目录不可用。',
 archive_entries_skipped:'归档扫描跳过部分条目，结果不完整。',
 archive_scan_limit:'归档扫描达到数量或时间上限，结果只是下限。',
 orphan_manifests:'存在没有对应归档的 manifest 文件。',
};

// Collapsed state names no path, so useApi cannot subscribe or poll; expanding
// subscribes, collapsing removes the listener and aborts the in-flight request.
export function storageStatusRequest(open:boolean):{path:string|null;period:number}{
 return open?{path:'/storage-status',period:STORAGE_STATUS_PERIOD}:{path:null,period:STORAGE_STATUS_PERIOD};
}

export function formatBytes(value:any):string{
 if(typeof value!=='number'||!Number.isFinite(value)||value<0)return '—';
 const units=['B','KiB','MiB','GiB','TiB'];let size=value,unit=0;
 while(size>=1024&&unit<units.length-1){size/=1024;unit+=1}
 const text=unit===0?String(Math.round(size)):size>=100?size.toFixed(0):size>=10?size.toFixed(1):size.toFixed(2);
 return text+' '+units[unit];
}

export function storageStatusLabel(status:any):string{
 return typeof status==='string'&&status in {ok:1,warning:1,partial:1,unavailable:1}?({ok:'正常',warning:'有提示',partial:'部分可用',unavailable:'不可用'} as Record<string,string>)[status]:'未知';
}

export function fileSize(files:any,key:string):string{
 const row=files?.[key];
 if(!row)return '—';
 if(row.status==='missing')return '0 B';
 return row.status==='ok'?formatBytes(row.bytes):'—';
}

function logicalSize(files:any):string{
 if(!files)return '—';
 let total=0,known=false,partial=false;
 for(const [key] of FILES){
  const row=files[key];
  if(!row){partial=true;continue}
  if(row.status==='ok'){known=true;total+=typeof row.bytes==='number'?row.bytes:0}
  else if(row.status==='missing')known=true;
  else partial=true;
 }
 if(!known)return '—';
 return formatBytes(total)+(partial?'（部分未知）':'');
}

function pendingValue(value:any):string{return typeof value==='number'&&Number.isFinite(value)?String(value):'—'}

function archiveCount(archives:any):string{
 const groups=archives?.groups;
 if(!groups||typeof groups!=='object')return '—';
 let total=0;
 for(const key of Object.keys(groups)){const count=groups[key]?.count;if(typeof count!=='number'||!Number.isFinite(count))return '—';total+=count}
 return String(total);
}

export type StorageMetric={label:string;value:string};

// Unknown values stay '—'; a real zero stays '0' and is never turned into unknown.
export function storageMetrics(data:any):StorageMetric[]{
 const volume=data?.volume,files=data?.files,database=data?.database,archives=data?.archives;
 const free=typeof volume?.free_bytes==='number'?`${formatBytes(volume.free_bytes)}${typeof volume?.free_ratio==='number'?`（${(volume.free_ratio*100).toFixed(1)}%）`:''}`:'—';
 const oldest=database?.pending_operations&&database?.oldest_pending_at?dateTime(database.oldest_pending_at):'—';
 return [
  {label:'磁盘可用',value:free},
  {label:'固定 DB / 导出逻辑大小',value:logicalSize(files)},
  {label:'归档文件数',value:archiveCount(archives)},
  {label:'待同步归档操作',value:pendingValue(database?.pending_operations)},
  {label:'其中状态未知',value:pendingValue(database?.unknown_state_operations)},
  {label:'最早待同步',value:oldest},
 ];
}

export function storageWarningText(codes:any):string[]{
 if(!Array.isArray(codes))return [];
 return codes.map(code=>WARNINGS[code]||String(code));
}

function GroupTable({groups,complete}:{groups:any;complete:any}){
 if(!groups||typeof groups!=='object')return null;
 const labels:Record<string,string>={observations:'观察归档',news_revisions:'新闻版本',manifests:'manifest',other:'其他文件'};
 return <table className="storage-groups">
  <thead><tr><th>归档分类</th><th>条目</th><th>逻辑大小</th></tr></thead>
  <tbody>{Object.keys(labels).filter(key=>groups[key]).map(key=><tr key={key}><td>{labels[key]}</td><td>{pendingValue(groups[key]?.count)}</td><td>{formatBytes(groups[key]?.bytes)}</td></tr>)}</tbody>
  {complete===false&&<caption>扫描未完成，以上为已统计下限，不是完整归档清单。</caption>}
 </table>;
}

export default function StorageStatus(){
 const [open,setOpen]=useState(false),request=storageStatusRequest(open);
 const result=useApi(request.path,request.period),data=result.data;
 const warnings=storageWarningText(data?.warnings);
 const archives=data?.archives,complete=archives?.complete;
 return <details className="desk-details storage-status" onToggle={event=>setOpen(event.currentTarget.open)}>
  <summary title="展开存储与归档状态"><HardDrive size={14}/> 存储与归档状态</summary>
  {result.error&&<p role="alert" className="storage-alert">读取失败：{result.error}{data?.observed_at?`；以下保留上次结果（${dateTime(data.observed_at)}），不代表当前健康。`:'；尚无可用结果。'} <PathCtas hideChart chartPrimary="overview" /></p>}
  {!data&&!result.error&&<p className="source-note">展开后才请求本机只读扫描；折叠时不会订阅或轮询，也不打开 DuckDB 或读取归档正文。 <PathCtas hideChart chartPrimary="overview" /></p>}
  {data&&<>
   <p className="source-note" title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(`${dateTime(data.observed_at)} 采集 · 缓存 ${pendingValue(data.cache_age_seconds)} 秒 · 状态 ${storageStatusLabel(data.status)}`)}}>{dateTime(data.observed_at)} 采集 · 缓存 {pendingValue(data.cache_age_seconds)} 秒 · 状态 {storageStatusLabel(data.status)}。扫描仅用文件元数据与只读 SQLite。</p>
   {warnings.length>0&&<ul className="storage-warnings">{warnings.map((text,index)=><li key={index}><AlertTriangle size={12}/>{text}</li>)}</ul>}
   <div className="storage-metrics">{storageMetrics(data).map(metric=><div key={metric.label} title={SOFT_SHIFT_COPY_PLAIN} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();void navigator.clipboard?.writeText(`${metric.label} · ${metric.value}`)}}><small>{metric.label}</small><strong>{metric.value}</strong></div>)}</div>
   <GroupTable groups={archives?.groups} complete={complete}/>
   {complete===false&&<p className="storage-alert">归档扫描未完成：上限 {pendingValue(data.limits?.archive_entries)} 条 / {pendingValue(data.limits?.scan_seconds)} 秒；表中数量与大小只是已统计下限，不是完整清单。</p>}
   {typeof archives?.observations_without_manifest==='number'&&<p className="source-note">缺少 manifest 的观察归档 {pendingValue(archives.observations_without_manifest)} 个；无对应归档的 manifest {pendingValue(archives.orphan_manifests)} 个。</p>}
   <p className="source-note">无 manifest 的旧归档只表示缺少内容校验记录，不代表损坏；有 manifest 也不表示正文已校验，本检查从不读取或校验归档正文。</p>
   <p className="source-note">固定文件为逻辑字节数，不是磁盘实际占用；扫描不含目录递归、缓存与运行环境，因此不是 data 目录总容量。磁盘阈值仅作诊断提示，本检查不会自动清理、压缩、删除或停机。</p>
  </>}
 </details>;
}
