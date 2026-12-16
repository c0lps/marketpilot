"""Per-security conditional news screening, not a price-move forecast."""
import re
from datetime import datetime, timezone, timedelta
from .instruments import profile
from .adapters.news import ALIASES
from .news_evidence import evidence_status

DIRECTIONS={'positive':'可能偏利多','negative':'可能偏利空','mixed':'影响分化','uncertain':'方向待判断'}
MAGNITUDES={'high':'高','medium':'中','low':'低','unknown':'待定'}
# 7天是资讯新鲜度观察窗口（超过它就不再当作新消息跟进），不是投资有效性结论。
OBSERVATION_WINDOW_DAYS=7
FUTURE_TOLERANCE=timedelta(minutes=5)
ACTIONS={'verify':'待核实','archive':'历史资料','watch':'条件观察','deep_research_candidate':'深研候选（需手动发起）'}
# 条件语气、传闻与推广口径都不构成已确认事实；这些词命中只触发核实+条件候选，
# 不改写模型候选方向本身。财报合法 guidance 不在其中，避免把公司正式披露一律屏蔽。
RUMOR_RE=re.compile(r'rumou?r|speculat|reportedly|alleged|unconfirmed|\bcould\b|\bmight\b|predict(?:s|ed|ions?)?|预测|推测|传闻|据传|据说',re.I)
OPINION_RE=re.compile(r'\bopinion\b|editorial|commentary|\bpromo(?:tion|tional)?\b|\bsponsored\b|专栏|观点|评论|推广|推荐',re.I)
COMPARISON_RE=re.compile(r'which .*buy|stocks? to (?:buy|watch)|vs\.?|versus|better buy|trillionaire|net worth|wealth|身价|财富',re.I)
PRIMARY_NOTE='来源为发布方原始披露，但原始来源不等于独立事实核验，方向仍为条件候选。'

def local_clause(title,symbol):
 names=[symbol,*ALIASES.get(symbol,[]),*{'INTC':['intel'],'STLA':['stellantis']}.get(symbol,[])];matches=[]
 for name in names:
  for m in re.finditer(r'(?<![\w])'+re.escape(name)+r'(?![\w])',title,re.I):matches.append(m.start())
 if not matches:return ''
 position=min(matches)
 # Restrict polarity to this issuer's clause; AMD's target raise is not Intel's.
 parts=list(re.finditer(r'[^;；,，]+',title))
 part=next((p for p in parts if p.start()<=position<p.end()),None)
 if not part:return title
 clause=part.group();relative=position-part.start();others=[]
 for other,aliases in {**ALIASES,'INTC':['intel'],'STLA':['stellantis']}.items():
  if other==symbol:continue
  for name in [other,*aliases]:
   others.extend(m.start() for m in re.finditer(r'(?<![\w])'+re.escape(name)+r'(?![\w])',clause,re.I))
 before=[p for p in others if p<relative];after=[p for p in others if p>relative]
 return clause[relative if before else 0:min(after) if after else len(clause)]

def screen(event,symbol):
 instrument=profile(symbol);issuer=instrument['underlying'] or symbol
 title=event.get('title','');clause=local_clause(title,issuer)
 indirect=event.get('matched_scope') in ('macro','theme') or not clause
 result={'ticker':symbol,'event_id':event.get('event_id') or event.get('id'),'direction':'uncertain','magnitude':'unknown','reason':'缺少可核实的经营事实，尚不能判断方向和程度。','horizon':'待确定','basis':'rule_screen','confidence':'low','content_hash':event.get('content_hash'),'association':'底层公司关联' if instrument['underlying'] else '间接关联待确认' if indirect else '名称关联','source_verified':False}
 if event.get('scheduled_at'):
  magnitude='high' if event.get('importance')=='high' else 'medium'
  if event.get('actual') is not None:
   result.update(magnitude=magnitude,reason='已取得发布值；需要结合预期差、统计口径和公司敞口判断方向，不能把预期差直接当股价幅度。',horizon='发布当日至数个交易日')
  elif event.get('time_precision')=='date':
   result.update(magnitude=magnitude,reason='日程日期已定但发布时间未明确；不编造发布时点，需等待实际值与共识后再判断。',horizon='当日待定')
  else:
   past=None
   try:
    dt=datetime.fromisoformat(str(event.get('scheduled_at')).replace('Z','+00:00'))
    if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
    past=dt.astimezone(timezone.utc)<datetime.now(timezone.utc)
   except (ValueError,TypeError):pass
   if past is False:
    result.update(magnitude=magnitude,reason='尚未发布；关注实际值与共识的预期差，不能提前确定利多或利空。',horizon='发布当日至数个交易日')
   else:
    result.update(magnitude=magnitude,reason='结果未取得或状态待核实；不能据此判断方向，需回到来源核对实际值与共识。',horizon='已过日程日')
  if re.search(r'crude|oil|mortgage|原油|房贷',title,re.I):result.update(magnitude='low',reason='可能经能源成本、需求或融资环境间接传导；当前没有确认该股直接暴露。')
 elif re.search(r'which .*buy|stocks? to (?:buy|watch)|vs\.?|versus|trillionaire|net worth|wealth|better buy|身价|财富',title,re.I):
  result.update(magnitude='low',reason='比较观点或个人财富报道；未提供公司盈利、订单或现金流的新事实。')
 elif re.search(r'could|might|rumou?r|speculat|future merger|传闻|可能合并',title,re.I):
  result.update(reason='交易或经营事件尚未确认；若取得公司公告，再重新评估影响。')
 elif not indirect and re.search(r'raises? .*target|lifts? .*target|target.*raised|upgrades?|上调.*目标|评级上调',clause,re.I):
  result.update(direction='positive',magnitude='low',reason='该公司的目标价或评级上调可能改善估值情绪；不是盈利增长或价格上涨的保证。',horizon='当日至数个交易日')
 elif not indirect and re.search(r'cuts? .*target|lowers? .*target|target.*lowered|downgrades?|下调.*目标|评级下调',clause,re.I):
  result.update(direction='negative',magnitude='low',reason='该公司的目标价或评级下调可能压低估值情绪；需核对理由及市场是否已计价。',horizon='当日至数个交易日')
 elif re.search(r'earnings|guidance|revenue|delivery|deliveries|财报|指引|交付',title,re.I):
  result.update(magnitude='high' if not indirect else 'medium',reason='盈利、指引或交付可能改变经营预期；缺少实际值、共识和口径核对时方向待判。',horizon='当日至下一财报期')
 elif event.get('kind')=='shock':
  result.update(magnitude='high' if not indirect else 'medium',reason='潜在经营中断或风险溢价变化；需确认事件真实性、公司暴露及持续时间。',horizon='当日至数周')
 elif event.get('kind')=='policy' or event.get('scope')=='macro':
  result.update(magnitude='medium',reason='可能经折现率、融资成本、需求和风险偏好传导；方向取决于预期差与公司敞口。',horizon='发布当日至数周')
 elif event.get('kind')=='supply':
  result.update(magnitude='medium',reason='可能改变订单、供货、成本或竞争格局；需确认公司角色及实际业务暴露。',horizon='数日到下一财报期')
 elif not indirect and re.search(r'spikes?|surges?|rall(?:y|ies)|ticks? up|slips?|falls?|drops?|gains?|涨|跌',clause,re.I):
  result.update(magnitude='low',reason='主要复述已发生的行情，不能据此判断后续涨跌或新增经营影响。',horizon='已发生行情；后续待判断')
 if instrument['underlying']:result['reason']+=' 底层关联 '+issuer+'；ETF杠杆与路径依赖另行评估，不把强度乘以杠杆倍数。'
 return result

# 只接受"含时刻＋明确偏移"的 ISO 时刻：date-only 与无偏移(naive)串都没有可核验的
# 发布时间，一律按未知处理（返回 None 由调用方标 published_invalid/unknown），绝不
# 假设 UTC 或补一个时间，也不改写原字段。已归一化(带偏移)的 timestamp 原样转换。
ISO_MOMENT_RE=re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})$')

def parse_time(value):
 if not isinstance(value,str) or not value.strip():return None
 raw=value.strip()
 if not ISO_MOMENT_RE.match(raw):return None
 try:dt=datetime.fromisoformat(raw.replace('Z','+00:00'))
 except (ValueError,TypeError):return None
 if dt.tzinfo is None:return None
 try:return dt.astimezone(timezone.utc)
 except (ValueError,OverflowError):return None

def event_gate(event,symbol):
 """Pure rule gate over source/time/role metadata.

 Read-only and idempotent: it never rewrites the event, the report, or any
 timestamp, so historical reports can be gated at read time without being
 regenerated. Retrieval or first-seen time is never substituted for the
 publication date. Returns the program action (verify/archive/watch), the
 reason codes and a short operator-facing note."""
 flags=[];notes=[];triggers=False
 raw=event.get('published_at');published=parse_time(raw) if raw else None
 current=datetime.now(timezone.utc)
 if not raw:
  flags.append('published_unknown');notes.append('发布日期未知：首次发现或抓取时刻不能替代发布日期，需回到原始来源核对');triggers=True
 elif published is None:
  flags.append('published_invalid');notes.append('发布日期缺少时刻或时区偏移（或无法解析），按未知处理，不借用抓取时刻补齐');triggers=True
 elif published>current+FUTURE_TOLERANCE:
  flags.append('published_future');notes.append('发布日期晚于当前时间，属异常时间戳，不能当作当前信息');triggers=True
 stale=bool(published) and current-published>=timedelta(days=OBSERVATION_WINDOW_DAYS)
 if stale:flags.append('stale_over_7d')
 if event.get('user_material'):
  # 用户摘录即使被上游误标 source_primary=True，也不是发布方原始披露，必须核实。
  flags.append('user_material_unverified');notes.append('用户提供材料尚未独立核验，需回到原始出处核实');triggers=True
 elif not event.get('source_primary'):
  flags.append('source_not_primary')
  notes.append('非发布方原始来源，媒体/聚合/观点线索需回到原始披露核实')
  triggers=True
 title=event.get('title') or ''
 if RUMOR_RE.search(title) or OPINION_RE.search(title):
  flags.append('rumor_or_opinion');notes.append('传闻、条件语气、预测、推广或观点类内容未经原始事实确认，不能作为确定方向');triggers=True
 if event.get('matched_scope') in ('macro','theme'):
  flags.append('role_unclear');notes.append('宏观或主题关联，尚未确认公司直接暴露，不能套用确定的公司方向');triggers=True
 elif COMPARISON_RE.search(title):
  flags.append('comparison_role');notes.append('比较或多主体报道，方向主体可能不是当前标的，需先核对归属');triggers=True
 if not flags:notes.append(PRIMARY_NOTE)
 # 已知发布日期且超出7天观察窗口：无论是否另有未核实项，都按历史资料归档。
 # 未核实旗标与原因保留，旧媒体不会因为归档而变成已核实的新信息。
 if stale:
  action='archive'
  notes.append('发布日期已超出7天资讯观察窗口，按历史资料归档；7天是资讯新鲜度窗口，不是投资有效性结论')
  if triggers:notes.append('该材料仍带未核实旗标（%s），归档不代表已核实'%'、'.join(flags))
 elif triggers:
  action='verify'
 else:
  action='watch'
 return {'action':action,'flags':flags,'note':'；'.join(notes)}

def _model_review(event,symbol,report):
 """Locate one validated model label for this event in a stored report.
 Returns (False,None,status) when the report does not hold matching evidence, so
 damaged or partial history keeps falling back to the rule screen instead of
 breaking the feed. Returns (True,None,status) when this event's evidence is
 present but carries no legal point: that report is still the newest matching
 evidence, so the search must stop there rather than borrow an older label."""
 if not isinstance(report,dict):return False,None,'not_analyzed'
 if report.get('status')!='completed' or report.get('ticker')!=symbol:return False,None,'not_analyzed'
 saved=report.get('evidence');payload=report.get('result')
 if not isinstance(saved,dict):return False,None,'not_analyzed'
 inputs=saved.get('events',[])
 if not isinstance(inputs,list):return False,None,'not_analyzed'
 matches=[e for e in inputs if isinstance(e,dict) and e.get('event_id')==event['event_id']]
 if not matches:return False,None,'not_analyzed'
 if len(matches)!=1:return True,None,'ambiguous_input'
 evidence=matches[0]
 if not isinstance(evidence.get('content_hash'),str) or not evidence['content_hash']:return True,None,'context_unknown'
 if evidence['content_hash']!=event.get('content_hash'):return False,None,'context_changed'
 identity=evidence_status(event,evidence)
 if identity=='context_changed':return False,None,identity
 if identity=='context_unknown':return True,None,identity
 if not isinstance(payload,dict):return True,None,'invalid_label'
 points=payload.get('stock_impacts',[])
 if not isinstance(points,list):return True,None,'invalid_label'
 candidates=[p for p in points if isinstance(p,dict) and p.get('event_id')==event['event_id']]
 if len(candidates)>1:return True,None,'ambiguous_label'
 point=candidates[0] if candidates else None
 if point and (not isinstance(point.get('direction'),str) or point['direction'] not in DIRECTIONS or not isinstance(point.get('magnitude'),str) or point['magnitude'] not in MAGNITUDES or not all(isinstance(point.get(k),str) and point[k].strip() for k in ('reason','horizon'))):return True,None,'invalid_label'
 return True,point,'matched' if point else 'label_missing'

def model_point(event,symbol,report):
 """Compatibility pair for callers that do not need the attribution status."""
 matched,point,_=_model_review(event,symbol,report)
 return matched,point

def attach(events,symbol,reports):
 """Attach one conditional mark per event: the model's or the rule screen's
 candidate stays visible, while a pure rule gate decides the program action."""
 instrument=profile(symbol);issuer=instrument['underlying'] or symbol
 for event in events:
  result=screen(event,symbol)
  point=None;report_id=None;analyzed_at=None;model_status='not_analyzed'
  for report in reports:
   matched,found,status=_model_review(event,symbol,report)
   if not matched:
    if status=='context_changed':model_status=status
    continue
   model_status=status
   # 首个匹配证据的报告就是这次判断的依据：它有合法 point 就用它，没有（缺失或
   # 坏 point）就按规则初筛补位，绝不继续到更老报告借上一次的模型标签，避免与
   # coverage 声称的“缺失事件仅规则补位”矛盾。不同 hash / 不同 ticker 仍跳过。
   if found:point=found;report_id=report.get('id') if isinstance(report,dict) else None;analyzed_at=report.get('finished_at') if isinstance(report,dict) else None
   break
  candidate={k:result[k] for k in ('direction','magnitude','reason','horizon')}
  if point:
   candidate={k:point[k] for k in ('direction','magnitude','reason','horizon')}
   result.update(candidate)
   result.update(basis='model_excerpt',report_id=report_id,confidence='low',analyzed_at=analyzed_at)
   if instrument['underlying']:result['reason']+=' 底层关联 '+issuer+'；ETF杠杆与路径依赖另行评估，不把强度乘以杠杆倍数。'
  gate=event_gate(event,symbol);action=gate['action'];note=gate['note']
  if model_status=='context_changed':note+='；材料内容、日期、来源或关联对象发生变化，旧模型标签不适用于此版本；当前使用规则初筛，历史报告保留'
  elif model_status=='context_unknown':note+='；历史模型证据的来源或归属记录不完整，无法确认适用于当前材料；当前使用规则初筛，历史报告保留'
  elif model_status in ('ambiguous_input','ambiguous_label','invalid_label'):note+='；该版历史模型证据或标签不完整／存在歧义，当前使用规则初筛，不借用更老标签或自动重试模型'
  if action in ('verify','archive'):
   # Only the rule gate may overturn a model label; an unverified or historical
   # item cannot keep a confirmed direction from the model summary.
   result['direction']='uncertain'
  elif action=='watch' and result['direction'] in ('positive','negative'):
   action='deep_research_candidate';note+='；该条仅有条件观察价值，如需完整研究要手动发起深研，系统不自动触发'
  if instrument['underlying']:note+='；ETF按底层公司关联处理，不把强度乘以杠杆倍数'
  result.update(candidate_direction=candidate['direction'],candidate_magnitude=candidate['magnitude'],candidate_reason=candidate['reason'],candidate_horizon=candidate['horizon'],analysis_action=action,analysis_note=note,analysis_flags=gate['flags'],source_verified=False,model_evidence_status=model_status)
  event['stock_impacts']=[result]
 return events
