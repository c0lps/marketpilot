"""Pure builder for the Flash quick-analysis model input and its read scope.

The model never receives a stored event body: it receives a bounded preview of
the stored title and excerpt. This module records, with no IO and no mutation
of its inputs, exactly what was sent and how long the locally stored text was,
so a label-coverage report cannot be misread as having read the full post.

A supplied source name is projected verbatim as ``source_label`` when the stored
event has a non-blank string ``source``; it is the name that was provided, never
a platform inferred from a URL, title or ID, and it grants no verification.
"""
TITLE_LIMIT=300
EXCERPT_LIMIT=600
MATERIAL_TEXT_LIMIT=60000
SOURCE_LABEL_LIMIT=160
SCHEMA_VERSION='quick-input:v1'
BASIS='stored_event_title_and_excerpt'
INSTRUMENT_FIELDS=('asset_type','underlying','company_financials_owner','note')
EVENT_FIELDS=('event_id','title','excerpt','published_at','verification','matched_scope')
MATERIAL_PLATFORMS=('x','reddit')
PARTIAL_COVERAGE=('partial_supplied_excerpt','unknown')

def text_of(value):
 """Stored text with an explicit empty-string fallback for slices and lengths."""
 return value if isinstance(value,str) else ''

def material_text_chars(event):
 """Trusted full length of the supplied material, or None.

 Only a user material whose stored full text was measured as an integer (not a
 bool) in 1..60000, and at least as long as the stored excerpt, is trusted.
 Legacy events without the field stay unmeasured and are never backfilled."""
 if event.get('user_material') is not True:return None
 raw=event.get('material_text_chars')
 if isinstance(raw,bool) or not isinstance(raw,int):return None
 if raw<=0 or raw>MATERIAL_TEXT_LIMIT:return None
 if len(text_of(event.get('excerpt')))>raw:return None
 return raw

def material_coverage(event,sent_chars):
 """Coverage of the supplied excerpt, never of the original post.

 complete_supplied_excerpt only says the whole stored user excerpt reached the
 model; a whole excerpt is still a preview of the source. non-user material has
 no supplied-excerpt notion at all."""
 if event.get('user_material') is not True:return 'not_applicable'
 full=material_text_chars(event)
 if full is None:return 'unknown'
 return 'complete_supplied_excerpt' if full==sent_chars else 'partial_supplied_excerpt'

def build_quick_input(symbol,instrument,events):
 """Build (compact,selection) for the quick prompt.

 Neither input is mutated. Text is sliced by Unicode code points at the same
 original limits; nothing is summarized, reordered, joined or date-filled, and
 event IDs keep their original order. Lengths describe only the locally stored
 event text, so they must never be reported as original-post lengths. A non-blank
 stored ``source`` string is copied as-is into ``source_label`` (160 code points);
 no platform is inferred from a URL, title or ID, and a missing label stays absent."""
 source=instrument if isinstance(instrument,dict) else {}
 rows=list(events) if isinstance(events,(list,tuple)) else []
 compact_events=[];selected=[]
 for event in rows:
  if not isinstance(event,dict):continue
  title=text_of(event.get('title'));excerpt=text_of(event.get('excerpt'))
  sent_title=title[:TITLE_LIMIT];sent_excerpt=excerpt[:EXCERPT_LIMIT]
  title_truncated=len(sent_title)<len(title);excerpt_truncated=len(sent_excerpt)<len(excerpt)
  coverage=material_coverage(event,len(sent_excerpt))
  raw_label=event.get('source')
  label=raw_label if isinstance(raw_label,str) and raw_label.strip() else None
  sent_label=label[:SOURCE_LABEL_LIMIT] if label is not None else None
  label_truncated=label is not None and len(sent_label)<len(label)
  projected={
   'event_id':event.get('event_id'),'title':sent_title,'excerpt':sent_excerpt,
   'published_at':event.get('published_at'),'verification':event.get('verification'),
   'matched_scope':event.get('matched_scope'),'source_primary':event.get('source_primary'),
   'user_material':event.get('user_material') is True,
   'time_precision':event.get('time_precision'),
  }
  if sent_label is not None:projected['source_label']=sent_label
  platform=event.get('source_platform')
  if platform in MATERIAL_PLATFORMS:projected['source_platform']=platform
  input_scope={}
  if title_truncated:input_scope['title_truncated']=True
  if excerpt_truncated:input_scope['excerpt_truncated']=True
  if label_truncated:input_scope['source_label_truncated']=True
  if event.get('user_material') is True:input_scope['material_coverage']=coverage
  if input_scope:projected['input_scope']=input_scope
  compact_events.append(projected)
  selected.append({
   'event_id':event.get('event_id'),
   'title_available_chars':len(title),'title_sent_chars':len(sent_title),'title_truncated':title_truncated,
   'excerpt_available_chars':len(excerpt),'excerpt_sent_chars':len(sent_excerpt),'excerpt_truncated':excerpt_truncated,
   'user_material':event.get('user_material') is True,
   'material_text_chars':material_text_chars(event),'material_coverage':coverage,
   **({} if label is None else {
    'source_label_available_chars':len(label),'source_label_sent_chars':len(sent_label),
    'source_label_truncated':label_truncated,
   }),
  })
 compact={'ticker':symbol,'instrument':{k:source.get(k) for k in INSTRUMENT_FIELDS},'events':compact_events}
 selection={'schema_version':SCHEMA_VERSION,'basis':BASIS,'limits':{'title_chars':TITLE_LIMIT,'excerpt_chars':EXCERPT_LIMIT},'events':selected}
 return compact,selection

def scope_note(selection):
 """One fixed Chinese note on what the model actually read.

 A missing or malformed selection returns '', so a historical report is never
 given a scope it did not record. The note carries counts only: no event ID, no
 internal field name and no source body. A selection recorded before source
 labels existed stays valid; label counts appear only when labels were sent."""
 try:
  if not isinstance(selection,dict) or selection.get('schema_version')!=SCHEMA_VERSION:return ''
  if selection.get('basis')!=BASIS or selection.get('limits')!={'title_chars':TITLE_LIMIT,'excerpt_chars':EXCERPT_LIMIT}:return ''
  rows=selection.get('events')
  if not isinstance(rows,list) or not 1<=len(rows)<=6:return ''
  for row in rows:
   if not isinstance(row,dict) or not isinstance(row.get('event_id'),str) or not row['event_id']:return ''
   for field,limit in (('title',TITLE_LIMIT),('excerpt',EXCERPT_LIMIT)):
    available=row.get(field+'_available_chars');sent=row.get(field+'_sent_chars')
    if any(isinstance(v,bool) or not isinstance(v,int) or v<0 for v in (available,sent)):return ''
    if sent!=min(available,limit) or row.get(field+'_truncated') is not (sent<available):return ''
   if not isinstance(row.get('user_material'),bool):return ''
   label_keys=('source_label_available_chars','source_label_sent_chars','source_label_truncated')
   if any(key in row for key in label_keys):
    if not all(key in row for key in label_keys):return ''
    available=row.get('source_label_available_chars');sent=row.get('source_label_sent_chars')
    if any(isinstance(v,bool) or not isinstance(v,int) or v<1 for v in (available,sent)):return ''
    if sent!=min(available,SOURCE_LABEL_LIMIT) or row.get('source_label_truncated') is not (sent<available):return ''
   full=row.get('material_text_chars')
   if full is not None and (isinstance(full,bool) or not isinstance(full,int) or not row['excerpt_available_chars']<=full<=MATERIAL_TEXT_LIMIT or full<=0):return ''
   expected=('unknown' if full is None else 'complete_supplied_excerpt' if full==row['excerpt_sent_chars'] else 'partial_supplied_excerpt') if row['user_material'] else 'not_applicable'
   if row.get('material_coverage')!=expected or (not row['user_material'] and full is not None):return ''
  scoped=rows
  titles=sum(1 for row in scoped if row.get('title_truncated') is True)
  excerpts=sum(1 for row in scoped if row.get('excerpt_truncated') is True)
  labels=sum(1 for row in scoped if 'source_label_sent_chars' in row)
  label_cuts=sum(1 for row in scoped if row.get('source_label_truncated') is True)
  materials=sum(1 for row in scoped if row.get('user_material') is True and row.get('material_coverage') in PARTIAL_COVERAGE)
  parts=['本次模型输入仅含已存事件的标题、摘要%s与用户提供材料的摘录预览，并按长度上限截取。'%('、来源标签' if labels else '')]
  if titles or excerpts:parts.append('本次有 %d 条标题、%d 条摘要因超出长度上限被截断。'%(titles,excerpts))
  if labels:parts.append('另含 %d 条来源标签，仅表示事件所提供的来源名称。'%labels)
  if label_cuts:parts.append('其中 %d 条来源标签因超出长度上限被截断。'%label_cuts)
  if materials:parts.append('另有 %d 条用户材料仅有部分摘录或长度未知。'%materials)
  parts.append('这不代表已读原帖或全文，也不构成独立事实核验。')
  return ''.join(parts)
 except (TypeError,ValueError,AttributeError):return ''
