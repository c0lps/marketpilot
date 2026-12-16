import PathCtas from './PathCtas';
import {SOFT_SHIFT_COPY_TITLE_PLAIN, SOFT_SHIFT_COPY_VERIFY_STATS} from './SoftPathExits';
// Pure evidence-preview panel and receipt/context helpers. This module performs
// no requests, effects or model work: the root screen owns the single GET and
// hands only a validated, current receipt to the panel.
export type PreviewCheckStatus='available'|'unavailable'|'headline_only'|'not_checked_limit';
// Bounded passage provenance. It only describes the saved excerpt / extracted
// text against the 1200-codepoint slice of this one preview; it is never a count
// of the original file and never a completeness or verification claim.
export type PassageSelection={source_text_chars:number;returned_chars:number;limit_chars:number;full_text_returned:boolean;complete_lines:boolean;source_scope:'saved_excerpt'|'extracted_text'};
export type PreviewDocument={event_id?:string;url?:string;title?:string;retrieved_at?:string;origin?:string;input_content_hash?:string;text_sha256?:string;scope?:string;status?:string;reason?:string;code?:string;message?:string;document_code?:string;version_source?:string;passages?:string;passage_selection?:PassageSelection;pdf_page_count?:number;pdf_pages_examined?:number;pdf_text_pages?:number[];pdf_truncated?:boolean};
export type PreviewCheck={event_id:string;title?:string;url?:string;source?:string;source_id?:string;source_primary?:boolean;user_material?:boolean;content_hash?:string;published_at?:string|null;time_precision?:string;first_seen_at?:string|null;verification?:string;matched_scope?:string;excerpt?:string;status:PreviewCheckStatus;document?:PreviewDocument|null};
export type EvidencePreviewReceipt={ticker:string;read_only?:boolean;llm_calls?:boolean;task_started?:boolean;requested_event_ids?:string[];selected_event_ids?:string[];previewed_at?:string;selection_mode?:string;limits?:{max_events?:number;max_documents?:number;cache_may_update?:boolean};checks?:PreviewCheck[];coverage?:Record<string,number>;limitations?:string[]};
export type PreviewContextRow={event_id:string;content_hash:string|null;title:string;url:string|null;source_id:string|null;published_at:string|null;time_precision:string|null;verification:string|null;source_primary:boolean;user_material:boolean;matched_scope:string|null;excerpt:string};
export type PreviewValidation={ok:boolean;message:string};

export const PREVIEW_STATUS:Record<string,string>={available:'正文片段可读',unavailable:'正文未取得',headline_only:'仅标题或摘要',not_checked_limit:'本次未核对（正文数量上限）'};
const STATUS_KEYS=Object.keys(PREVIEW_STATUS);
const AWARE_ISO=/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$/;

export function previewStatusText(status:string){return PREVIEW_STATUS[status]||'读取状态无法识别'}
// Only aware ISO timestamps are converted; a bare date or invalid value shows
// a dash instead of inventing a local timezone or a current timestamp.
export function previewTime(value:any){
 if(typeof value!=='string')return '—';
 const text=value.trim();if(!AWARE_ISO.test(text))return '—';
 const ms=Date.parse(text);if(!Number.isFinite(ms))return '—';
 const shifted=new Date(ms+8*3600000),pad=(n:number)=>String(n).padStart(2,'0');
 return `${shifted.getUTCFullYear()}-${pad(shifted.getUTCMonth()+1)}-${pad(shifted.getUTCDate())} ${pad(shifted.getUTCHours())}:${pad(shifted.getUTCMinutes())}`;
}
export function previewEffectiveIds(selected:string[],visible:any[]){
 if(Array.isArray(selected)&&selected.length)return selected.slice(0,6).filter(id=>typeof id==='string'&&id);
 return (Array.isArray(visible)?visible:[]).slice(0,6).map(e=>e?.event_id).filter((id:any)=>typeof id==='string'&&id);
}
export function previewCounts(checks:any[]){
 const counts:Record<string,number>={available:0,unavailable:0,headline_only:0,not_checked_limit:0,unknown:0};
 for(const check of Array.isArray(checks)?checks:[]){const status=check?.status;if(typeof status==='string'&&STATUS_KEYS.includes(status))counts[status]++;else counts.unknown++}
 return counts;
}
const textPart=(value:any,max:number)=>typeof value==='string'?value.slice(0,max):'';
const nullableText=(value:any)=>typeof value==='string'?value:null;
const flag=(value:any)=>value===true;
// Normalized snapshot of the event fields the backend echoes. Rendering and
// receipt validation compare the same shape, so a changed title/body/url or a
// different ID set invalidates an older preview immediately.
export function previewContextRows(ids:string[],events:any[]):PreviewContextRow[]{
 const byId=new Map<string,any>();
 for(const event of Array.isArray(events)?events:[])if(event&&typeof event.event_id==='string')byId.set(event.event_id,event);
 return ids.map(id=>{const row=byId.get(id)||{};return {event_id:id,content_hash:nullableText(row.content_hash),title:textPart(row.title,300),url:nullableText(row.url),source_id:nullableText(row.source_id),published_at:nullableText(row.published_at),time_precision:nullableText(row.time_precision),verification:nullableText(row.verification),source_primary:flag(row.source_primary),user_material:flag(row.user_material),matched_scope:nullableText(row.matched_scope),excerpt:textPart(row.excerpt,300)}});
}
export function previewContextKey(symbol:string,ids:string[],rows:PreviewContextRow[]){
 const canonical=[...new Set(ids.filter(id=>typeof id==='string'&&id))].sort();
 return JSON.stringify({symbol,ids:canonical,rows:canonical.map(id=>rows.find(row=>row.event_id===id)||previewContextRows([id],[])[0])});
}
const sameSet=(a:string[],b:string[])=>{const left=new Set(a),right=new Set(b);return left.size===right.size&&[...left].every(x=>right.has(x))};
const hasDuplicate=(values:string[])=>new Set(values).size!==values.length;
const validIds=(value:any):value is string[]=>Array.isArray(value)&&value.every(id=>typeof id==='string'&&id.length>0);
const reject=(message:string):PreviewValidation=>({ok:false,message});
const sameRow=(left:PreviewContextRow,check:PreviewCheck)=>{
 const expected={...left};
 const actual={event_id:check.event_id,content_hash:nullableText(check.content_hash),title:textPart(check.title,300),url:nullableText(check.url),source_id:nullableText(check.source_id),published_at:nullableText(check.published_at),time_precision:nullableText(check.time_precision),verification:nullableText(check.verification),source_primary:flag(check.source_primary),user_material:flag(check.user_material),matched_scope:nullableText(check.matched_scope),excerpt:textPart(check.excerpt,300)};
 return JSON.stringify(expected)===JSON.stringify(actual);
};
// PDF text-layer metadata is only trusted when the counters, the page list and
// the physical ``[PDF p.N]`` markers agree. A bounded excerpt may show a subset
// of the declared pages; a full import must show every declared page.
const PDF_MARKER=/\[PDF p\.(\d+)\]/g;
const PDF_SHA=/^[0-9a-f]{64}$/;
const isCount=(value:any)=>typeof value==='number'&&Number.isSafeInteger(value);
export function pdfMetadataValid(document:any,text:string,full=false):boolean{
 const doc=document&&typeof document==='object'?document:null;
 if(!doc||typeof text!=='string'||!text.trim())return false;
 const total=doc.pdf_page_count,examined=doc.pdf_pages_examined,pages=doc.pdf_text_pages,truncated=doc.pdf_truncated;
 if(!isCount(total)||total<1)return false;
 if(!isCount(examined)||examined<1||examined>30||examined>total)return false;
 if(typeof truncated!=='boolean')return false;
 if(examined<total&&!truncated)return false;
 if(!Array.isArray(pages)||!pages.length)return false;
 if(!pages.every(page=>isCount(page)&&page>=1&&page<=examined))return false;
 for(let index=1;index<pages.length;index++)if(pages[index]<=pages[index-1])return false;
 const declared=new Set<number>(pages),markers=new Set<number>();
 PDF_MARKER.lastIndex=0;let match:RegExpExecArray|null;
 while((match=PDF_MARKER.exec(text))!==null)markers.add(Number(match[1]));
 if(!markers.size)return false;
 for(const page of markers)if(!declared.has(page))return false;
 if(full&&pages.some(page=>!markers.has(page)))return false;
 return true;
}
const PDF_READ_MESSAGES:Record<string,string>={
 unsupported_pdf:'此读取入口未取得可读 PDF 文本，可打开原文或粘贴公开摘录。',
 pdf_invalid:'PDF 无法解析或已损坏，未取得正文；可打开原文或粘贴公开摘录。',
 pdf_encrypted:'PDF 已加密，无法读取文本层；可打开原文或粘贴公开摘录。',
 pdf_no_text:'未取得足够文本层，可能是扫描件；可打开原文或粘贴公开摘录。',
 pdf_output_invalid:'PDF 文本层校验未通过，未填入任何内容；可打开原文核对。',
 pdf_timeout:'PDF 读取超时，未填入任何内容；可稍后重试或粘贴公开摘录。',
 pdf_resource_limit:'PDF 解析触发资源限制或进程异常退出，未填入任何内容；可打开原文核对。',
 pdf_worker_unavailable:'PDF 解析进程暂不可用，未填入任何内容；可稍后重试或粘贴公开摘录。',
 oversize:'文件超过体积上限（PDF 8 MiB），未填入任何内容；可打开原文核对。',
 access_denied:'来源拒绝访问，未填入任何内容；可打开原文或粘贴公开摘录。',
 timeout:'读取超时，未填入任何内容；可稍后重试或粘贴公开摘录。',
 redirect:'来源要求跳转，未跟随；可打开原文核对内容。',
 unsupported_mime:'此链接不是可提取的 HTML 或 PDF，未填入任何内容。',
 empty_extraction:'未提取到足够正文，未填入任何内容；可打开原文或粘贴摘录。'
};
export function pdfReadMessage(code:string):string{
 const key=typeof code==='string'?code:'';
 return PDF_READ_MESSAGES[key]||'未取得可读PDF文本，可打开原文或粘贴摘录';
}
// The PDF import receipt is validated against the captured draft context: one
// stock, one exact URL and one effective title. Nothing is auto-saved.
export function validatePdfImportReceipt(receipt:any,expected:{symbol:string;url:string;title:string}):PreviewValidation{
 if(!receipt||typeof receipt!=='object')return reject('PDF 预览回执无法识别，未填入任何内容；未调用模型。');
 if(receipt.ticker!==expected.symbol)return reject('PDF 预览回执的标的与当前股票不一致，已丢弃；未调用模型。');
 if(typeof receipt.url!=='string'||receipt.url.trim()!==expected.url.trim()||typeof receipt.title!=='string'||receipt.title.trim()!==expected.title.trim())return reject('PDF 预览回执的链接或标题与本次请求不一致，已丢弃；未调用模型。');
 if(receipt.read_only!==true||receipt.llm_calls!==false||receipt.task_started!==false||receipt.storage_written!==false)return reject('PDF 预览回执的只读声明不符合预期，已丢弃；未调用模型。');
 if(receipt.status==='unavailable')return reject(pdfReadMessage(receipt.code));
 if(receipt.status!=='available')return reject('PDF 预览未取得可读文本，未填入任何内容。');
 const document=receipt.document;
 if(!document||typeof document!=='object')return reject('PDF 预览回执缺少正文，未填入任何内容。');
 if(document.url!==receipt.url||document.title!==receipt.title)return reject('PDF 正文归属与本次链接或标题不一致，已丢弃。');
 if(document.origin!=='fetched_pdf')return reject('PDF 预览回执的来源不是公开 PDF 文本层，已丢弃。');
 if(typeof document.text!=='string')return reject('PDF 预览回执的正文格式无法识别，已丢弃。');
 const text=document.text;
 if(text.trim().length<100||text.length>16000)return reject('PDF 预览正文长度超出可校验范围，已丢弃。');
 if(!pdfMetadataValid(document,text,true))return reject('PDF 文本层页数或物理页标记不一致，已丢弃本次结果。');
 if(typeof document.text_sha256!=='string'||!PDF_SHA.test(document.text_sha256))return reject('PDF 预览回执缺少有效的文本指纹，已丢弃。');
 if(['rawpdf','raw_pdf','pdf_bytes','bytes','html','full_html','fullhtml','rawtext','raw_text'].some(key=>key in document||key in receipt))return reject('PDF 预览回执包含范围外的原始文件或完整网页，已丢弃。');
 return {ok:true,message:''};
}
// DOCX receipts are validated like PDF ones: one stock, one exact URL, one
// effective title and block-level anchors. There are no physical page numbers,
// so coverage is expressed only as examined/selected body blocks.
const DOCX_MARKER=/\[DOCX b(\d+)(?: r\d+)?\]/g;
const DOCX_SHA=/^[0-9a-f]{64}$/;
const DOCX_SELECTION=['financial_sections','document_start'];
const DOCX_RAW_KEYS=['rawzip','raw_zip','zip','docx_zip','zip_bytes','xml','raw_xml','document_xml','docx_xml','bytes','raw_bytes','rawbytes','pdf_bytes','html','full_html','fullhtml','rawtext','raw_text'];
const DOCX_READ_MESSAGES:Record<string,string>={
 docx_unsupported:'此链接不是可直接读取的公开 DOCX 主文档，未填入任何内容；可粘贴公开摘录。',
 docx_invalid:'DOCX 无法解析或已损坏，未取得正文；可打开原文或粘贴公开摘录。',
 unsupported_docx:'此链接不是可直接读取的公开 DOCX 主文档，未填入任何内容；可粘贴公开摘录。',
 unsupported:'此链接不是可直接读取的公开 DOCX 主文档，未填入任何内容；可粘贴公开摘录。',
 docx_no_text:'DOCX 未取得足够正文文本，可能只有图片或扫描件；可打开原文或粘贴公开摘录。',
 no_text:'DOCX 未取得足够正文文本，可能只有图片或扫描件；可打开原文或粘贴公开摘录。',
 docx_output_invalid:'DOCX 正文块校验未通过，未填入任何内容；可打开原文核对。',
 output_invalid:'DOCX 正文块校验未通过，未填入任何内容；可打开原文核对。',
 docx_timeout:'DOCX 读取超时，未填入任何内容；可稍后重试或粘贴公开摘录。',
 docx_resource_limit:'DOCX 解析触发资源限制或进程异常退出，未填入任何内容；可打开原文核对。',
 resource_limit:'DOCX 解析触发资源限制或进程异常退出，未填入任何内容；可打开原文核对。',
 docx_worker_unavailable:'DOCX 解析进程暂不可用，未填入任何内容；可稍后重试或粘贴公开摘录。',
 worker_unavailable:'DOCX 解析进程暂不可用，未填入任何内容；可稍后重试或粘贴公开摘录。',
 oversize:'文件超过体积上限，未填入任何内容；可打开原文核对。',
 access_denied:'来源拒绝访问，未填入任何内容；可打开原文或粘贴公开摘录。',
 timeout:'读取超时，未填入任何内容；可稍后重试或粘贴公开摘录。'
};
export function docxReadMessage(code:string):string{
 const key=typeof code==='string'?code:'';
 return DOCX_READ_MESSAGES[key]||'未取得可读DOCX正文，可打开原文或粘贴摘录';
}
// Block counters and the ``[DOCX bN]`` / ``[DOCX bN rM]`` anchors must describe
// exactly the same block set as the declared list; a declared subset is shown.
export function docxMetadataValid(document:any,text:string):boolean{
 const doc=document&&typeof document==='object'?document:null;
 if(!doc||typeof text!=='string'||!text.trim())return false;
 const total=doc.docx_block_count,examined=doc.docx_blocks_examined,blocks=doc.docx_text_blocks,truncated=doc.docx_truncated,mode=doc.docx_selection_mode;
 if(typeof mode!=='string'||!DOCX_SELECTION.includes(mode))return false;
 if(!isCount(total)||total<1)return false;
 if(!isCount(examined)||examined<1||examined>2000||examined>total)return false;
 if(typeof truncated!=='boolean')return false;
 if(examined<total&&!truncated)return false;
 if(!Array.isArray(blocks)||!blocks.length)return false;
 if(!blocks.every(block=>isCount(block)&&block>=1&&block<=examined))return false;
 for(let index=1;index<blocks.length;index++)if(blocks[index]<=blocks[index-1])return false;
 const declared=new Set<number>(blocks),markers=new Set<number>();
 DOCX_MARKER.lastIndex=0;let match:RegExpExecArray|null;
 while((match=DOCX_MARKER.exec(text))!==null)markers.add(Number(match[1]));
 if(!markers.size||markers.size!==declared.size)return false;
 for(const block of markers)if(!declared.has(block))return false;
 return true;
}
export function validateDocxImportReceipt(receipt:any,expected:{symbol:string;url:string;title:string}):PreviewValidation{
 if(!receipt||typeof receipt!=='object')return reject('DOCX 预览回执无法识别，未填入任何内容；未调用模型。');
 if(receipt.ticker!==expected.symbol)return reject('DOCX 预览回执的标的与当前股票不一致，已丢弃；未调用模型。');
 if(typeof receipt.url!=='string'||receipt.url.trim()!==expected.url.trim()||typeof receipt.title!=='string'||receipt.title.trim()!==expected.title.trim())return reject('DOCX 预览回执的链接或标题与本次请求不一致，已丢弃；未调用模型。');
 if(receipt.read_only!==true||receipt.llm_calls!==false||receipt.task_started!==false||receipt.storage_written!==false)return reject('DOCX 预览回执的只读声明不符合预期，已丢弃；未调用模型。');
 if(receipt.status==='unavailable')return reject(docxReadMessage(receipt.code));
 if(receipt.status!=='available')return reject('DOCX 预览未取得可读正文，未填入任何内容。');
 const document=receipt.document;
 if(!document||typeof document!=='object')return reject('DOCX 预览回执缺少正文，未填入任何内容。');
 if(document.url!==receipt.url||document.title!==receipt.title)return reject('DOCX 正文归属与本次链接或标题不一致，已丢弃。');
 if(document.origin!=='fetched_docx')return reject('DOCX 预览回执的来源不是公开 DOCX 主文档，已丢弃。');
 if(typeof document.text!=='string')return reject('DOCX 预览回执的正文格式无法识别，已丢弃。');
 const text=document.text;
 if(text.trim().length<100||text.length>16000)return reject('DOCX 预览正文长度超出可校验范围，已丢弃。');
 if(typeof document.text_sha256!=='string'||!DOCX_SHA.test(document.text_sha256))return reject('DOCX 预览回执缺少有效的文本指纹，已丢弃。');
 if(!docxMetadataValid(document,text))return reject('DOCX 正文块计数或块标记不一致，已丢弃本次结果。');
 if(DOCX_RAW_KEYS.some(key=>key in document||key in receipt))return reject('DOCX 预览回执包含范围外的原始文件、XML 或完整网页，已丢弃。');
 return {ok:true,message:''};
}
// Coverage note kept beside the draft: block counts only, never page numbers or
// a claim of a complete annual report.
export function docxCoverageText(document:any):string{
 const text=typeof document?.text==='string'?document.text:'';
 if(!docxMetadataValid(document,text))return '未能确认DOCX正文覆盖范围；尚未保存，仍待核实。';
 const label=document.docx_selection_mode==='document_start'?'DOCX主文档开头片段':'DOCX主文档财报章节片段';
 const blocks=Array.isArray(document.docx_text_blocks)?document.docx_text_blocks.length:0;
 return `${label} · 已检查 ${document.docx_blocks_examined}/${document.docx_block_count} 个正文块 · 选取 ${blocks} 个块${document.docx_truncated?' · 存在截断/部分块未覆盖':''} · 尚未保存，仍待核实；无固定页码，表格行列、单位与附注未核验`;
}
// Passage-range metadata is optional for older receipts and strictly bounded
// when present: six known fields only, no raw text, and codepoint counts that
// match the passage actually returned (Python ``len`` counts codepoints, so a
// social excerpt made of astral emoji must not be measured in UTF-16 units).
export const PASSAGE_LIMIT_CHARS=1200;
const SOURCE_TEXT_LIMIT=60000;
const PASSAGE_FIELDS=['source_text_chars','returned_chars','limit_chars','full_text_returned','complete_lines','source_scope'];
const PASSAGE_SCOPES=['saved_excerpt','extracted_text'];
export const passageChars=(text:any)=>typeof text==='string'?Array.from(text).length:0;
const boundedCount=(value:any,max:number)=>isCount(value)&&value>=0&&value<=max;
export function passageSelectionValid(document:any):boolean{
 const doc=document&&typeof document==='object'&&!Array.isArray(document)?document:null;
 if(!doc)return false;
 const selection=doc.passage_selection;
 if(selection===undefined)return true;
 if(!selection||typeof selection!=='object'||Array.isArray(selection))return false;
 const keys=Object.keys(selection);
 if(keys.length!==PASSAGE_FIELDS.length||keys.some(key=>!PASSAGE_FIELDS.includes(key)))return false;
 if(!boundedCount(selection.source_text_chars,SOURCE_TEXT_LIMIT))return false;
 if(!boundedCount(selection.returned_chars,PASSAGE_LIMIT_CHARS))return false;
 if(selection.limit_chars!==PASSAGE_LIMIT_CHARS)return false;
 if(typeof selection.full_text_returned!=='boolean'||typeof selection.complete_lines!=='boolean')return false;
 if(!PASSAGE_SCOPES.includes(selection.source_scope))return false;
 if(selection.source_text_chars<selection.returned_chars)return false;
 if(typeof doc.passages!=='string'||passageChars(doc.passages)!==selection.returned_chars)return false;
 if(selection.full_text_returned&&selection.source_text_chars!==selection.returned_chars)return false;
 return selection.source_scope===(doc.origin==='user_excerpt'?'saved_excerpt':'extracted_text');
}
// Fixed coverage note: bounded counts and honest limits only, never a full-text
// or complete-source claim. Malformed metadata is summarised generically so a
// hostile value can never reach the screen.
export function passageCoverageText(document:any):string{
 if(!passageSelectionValid(document))return '片段范围未能核验；本次仅展示有界片段，不代表完整材料，仍待核实。';
 const selection=document.passage_selection;
 if(selection===undefined)return '片段范围记录缺失；本次仅展示有界片段，不代表完整材料，仍待核实。';
 const label=selection.source_scope==='saved_excerpt'?'已保存摘录':'已提取文本';
 const counts=`本次片段 ${selection.returned_chars} / ${label} ${selection.source_text_chars} 字符（上限 ${PASSAGE_LIMIT_CHARS}）`;
 const claim=selection.full_text_returned?'本次已返回全部保存/提取的文字，不表示完整原文件':'有选段/省略，不代表完整原文件';
 return `${counts} · ${claim}；仍待核实${selection.complete_lines?'':'；存在截断行，数值需回看原文'}`;
}
// The panel can only render a receipt that belongs to this stock, this exact
// request and the event context captured when the read started.
export function validatePreviewReceipt(receipt:any,expected:{symbol:string;ids:string[];rows:PreviewContextRow[]}):PreviewValidation{
 if(!receipt||typeof receipt!=='object')return reject('核对回执无法识别，已丢弃；未调用模型。');
 if(receipt.ticker!==expected.symbol)return reject('核对回执的标的与当前股票不一致，已丢弃；未调用模型。');
 if(receipt.read_only!==true||receipt.llm_calls!==false||receipt.task_started!==false)return reject('核对回执的只读声明不符合预期，已丢弃；未调用模型。');
 if(receipt.selection_mode!=='explicit')return reject('核对回执没有确认本次显式选择，已丢弃；未调用模型。');
 if(receipt.limits&&typeof receipt.limits==='object'){
  if(receipt.limits.max_events!==undefined&&receipt.limits.max_events!==6)return reject('核对回执的正文档位与预期不一致，已丢弃。');
  if(receipt.limits.max_documents!==undefined&&receipt.limits.max_documents!==2)return reject('核对回执的正文份数与预期不一致，已丢弃。');
 }
 const checks=Array.isArray(receipt.checks)?receipt.checks:[];
 if(checks.length>6)return reject('核对回执超过6条事件，已丢弃；未调用模型。');
 if(!validIds(receipt.requested_event_ids)||!validIds(receipt.selected_event_ids)||checks.some((c:any)=>!c||typeof c.event_id!=='string'))return reject('核对回执的事件编号格式无效，已丢弃。');
 const requested=receipt.requested_event_ids,selectedIds=receipt.selected_event_ids,returned=checks.map((check:any)=>check.event_id);
 const wanted=[...new Set(expected.ids)];
 if(hasDuplicate(requested)||hasDuplicate(selectedIds)||hasDuplicate(returned))return reject('核对回执包含重复事件，已丢弃；未调用模型。');
 if(!sameSet(requested,wanted)||!sameSet(selectedIds,wanted)||!sameSet(returned,wanted))return reject('核对回执的事件范围与本次请求不一致，已丢弃；未调用模型。');
 const rows=new Map((Array.isArray(expected.rows)?expected.rows:[]).map(row=>[row.event_id,row]));
 for(const check of checks){
  const row=rows.get(check.event_id);
  if(!row)return reject('核对回执引用了本次未请求的事件，已丢弃。');
  if(!sameRow(row,check))return reject('事件内容在核对前后已变化，已丢弃本次结果；请重新核对。');
  if(typeof check.status!=='string'||!STATUS_KEYS.includes(check.status))return reject('核对回执包含无法识别的读取状态，已丢弃。');
  const document=check.document;
  if(document!==null&&document!==undefined){
   if(typeof document!=='object'||document.event_id!==check.event_id)return reject('核对回执的正文归属与事件不一致，已丢弃。');
   if(document.input_content_hash!==undefined&&document.input_content_hash!==check.content_hash)return reject('正文片段与当前事件内容版本不一致，已丢弃。');
   if(['rawtext','raw_text','text','html','fulltext','full_text'].some(key=>key in document))return reject('核对回执包含范围外的完整正文，已丢弃。');
   if(document.passages!==undefined&&typeof document.passages!=='string')return reject('核对回执的正文片段格式无法识别，已丢弃。');
   if(document.origin==='fetched_pdf'&&!pdfMetadataValid(document,typeof document.passages==='string'?document.passages:'',false))return reject('核对回执的 PDF 文本层页数或物理页标记不一致，已丢弃。');
   if(typeof document.passages==='string'&&passageChars(document.passages)>PASSAGE_LIMIT_CHARS)return reject('核对回执的正文片段超出展示上限，已丢弃。');
   if(!passageSelectionValid(document))return reject('核对回执的片段范围记录无法核验，已丢弃；未调用模型。');
  }
  if(check.status==='available'&&(typeof document?.passages!=='string'||!document.passages.trim()))return reject('核对回执声称正文可读，但没有可显示的片段，已丢弃。');
 }
 return {ok:true,message:''};
}
function documentMessage(document:any){
 const code=typeof document?.document_code==='string'?document.document_code:typeof document?.code==='string'?document.code:'';
 if(!code)return '正文暂不可读，请通过原文链接核对。';
 // Fixed safe vocabulary: PDF codes never claim the feature is unavailable.
 return PDF_READ_MESSAGES[code]||'正文暂不可读，请通过原文链接核对。';
}
function documentLabel(document:any){return document?.origin==='user_excerpt'?'摘录保存':'原文读取'}
function historyMark(check:any){
 const document=check?.document;
 if(!document||typeof document!=='object')return '';
 if(typeof document.version_source==='string'&&document.version_source)return ' · 历史版本（原文缓存修订）';
 return '';
}
const plain=(value:any,fallback:string)=>{const text=typeof value==='string'?value.trim():'';return text||fallback};
const safeLink=(value:any)=>typeof value==='string'&&/^https?:\/\//i.test(value.trim())?value.trim():'';

export default function EvidencePreview({data}:{data:EvidencePreviewReceipt}){
 const checks=Array.isArray(data?.checks)?data.checks:[];
 const counts=previewCounts(checks),readAt=previewTime(data?.previewed_at);
 return <section className="evidence-preview" aria-label="材料核对快照">
  <header className="evidence-preview-head"><h3 title={SOFT_SHIFT_COPY_TITLE_PLAIN} role="button" tabIndex={0} onClick={async(e)=>{if(!e.shiftKey)return;try{await navigator.clipboard.writeText('材料核对快照（不调用模型）')}catch{}}} onKeyDown={async(e)=>{if(e.key==='Enter'&&e.shiftKey){try{await navigator.clipboard.writeText('材料核对快照（不调用模型）')}catch{}}}}>材料核对快照（不调用模型）</h3>{' '}<PathCtas hideChart chartPrimary="overview" /><p className="evidence-preview-time">核对时间：{readAt==='—'?'—':`${readAt}（北京）`}</p></header>
  <p className="source-note">只确认片段是否可读，不代表事实核验或完整财报覆盖。</p>
  <p className="source-note">最多6条事件、2份正文片段；可能更新原文缓存，不创建分析任务。</p>
  <p className="evidence-preview-counts" role="status" title={SOFT_SHIFT_COPY_VERIFY_STATS} style={{cursor:'copy'}} onClick={(e)=>{if(!e.shiftKey)return;e.preventDefault();const line=checks.length?`共 ${checks.length} 条：正文片段可读 ${counts.available} · 正文未取得 ${counts.unavailable} · 仅标题或摘要 ${counts.headline_only} · 本次未核对 ${counts.not_checked_limit}`:'本次没有可核对的事件；这不代表全部材料可读。';void navigator.clipboard?.writeText(line)}}>{checks.length?`共 ${checks.length} 条：正文片段可读 ${counts.available} · 正文未取得 ${counts.unavailable} · 仅标题或摘要 ${counts.headline_only} · 本次未核对 ${counts.not_checked_limit}`:'本次没有可核对的事件；这不代表全部材料可读。'}{' '}<PathCtas hideChart chartPrimary="overview" /></p>
  {checks.length>0&&<ol className="evidence-preview-list">{checks.map(check=>{
   const direct=check.document&&typeof check.document==='object'?check.document:null;
   const passages=direct&&typeof direct.passages==='string'?direct.passages:'';
   const excerpt=safeLinkRenderedText(check.excerpt);
   const link=safeLink(check.url),published=previewTime(check.published_at),readTime=direct?previewTime(direct.retrieved_at):'—';
   return <li key={check.event_id} className="evidence-preview-row" data-status={check.status}>
    <div className="evidence-preview-row-head"><span className="evidence-preview-status">{previewStatusText(check.status)}</span><strong>{plain(check.title,'未提供标题')}</strong></div>
    <div className="evidence-preview-meta"><span>{plain(check.source,'来源未提供')}</span>{plain(check.verification,'')&&<span>{plain(check.verification,'')}</span>}<span>发布 {published}</span><span className="evidence-preview-unverified">未核实</span>{link&&<a href={link} target="_blank" rel="noreferrer noopener">原文链接</a>}</div>
    {check.status==='available'&&direct?<>
     <p className="evidence-preview-doc-time">{documentLabel(direct)}：{readTime==='—'?'—':`${readTime}（北京）`}{historyMark(check)}</p>
     {direct.origin==='fetched_pdf'&&<p className="source-note evidence-preview-pdf">{pdfMetadataValid(direct,passages,false)?`PDF文本层 · 已检查 ${direct.pdf_pages_examined}/${direct.pdf_page_count} 个物理页${direct.pdf_truncated?' · 存在截断/部分页未覆盖':''} · `:''}非OCR；表格行列与单位未核验；不等于完整财报覆盖</p>}
     <p className="source-note evidence-preview-range">{passageCoverageText(direct)}</p>
     <details className="evidence-preview-passages" open><summary title="展开正文片段">正文片段（{documentLabel(direct)}）</summary><pre>{passages}</pre></details>
    </>:<p className="evidence-preview-doc-time">{check.status==='unavailable'?documentMessage(direct):check.status==='headline_only'?'本次未读取正文，仅显示标题或摘要。':'本次未核对：正文读取数量已达上限。'}</p>}
    {excerpt&&<details className="evidence-preview-excerpt"><summary title="展开标题与摘要核对">标题 / 摘要{check.status==='available'?'匹配':'（未读取正文）'}</summary><pre>{excerpt}</pre></details>}
   </li>;
  })}</ol>}
  {Array.isArray(data?.limitations)&&data.limitations.length>0&&<details className="evidence-preview-limits"><summary title="展开或收起「读取范围与限制」">读取范围与限制</summary><ul>{data.limitations.map((item,index)=><li key={index}>{String(item)}</li>)}</ul></details>}
 </section>;
}
// Keep excerpt rendering textual even if the upstream string contains markup.
function safeLinkRenderedText(value:any){return typeof value==='string'?value:''}
