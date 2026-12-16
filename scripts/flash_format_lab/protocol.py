"""Flash 四格式协议：baseline / ids_only / arrays_only / ids_and_arrays。

只做格式层变换：输入事件的短ID替换、首段中 stock_impacts 的数组描述与短ID
一句的最小替换、输出恢复为原 QuickReport 结构与原长ID。语义枚举、reason
长度与业务边界仍由既有 ``validate_quick_result`` 唯一裁定；本模块不补标签、
不改写模型判断、不自动识别另一种格式。

纯标准库，无网络、无模型、无凭据。所有失败都抛 ``quick_wire.QuickWireError``
固定安全错误，不回显任何ID或正文。
"""

import copy
import json

from marketpilot.quick_wire import QuickWireError, pack_quick_input

VARIANTS = ('baseline', 'ids_only', 'arrays_only', 'ids_and_arrays')
PROTOCOL_VERSION = 'flash-format-lab:v3-explicit-types-and-aliases'

MAX_EVENTS = 6
MAX_ID_LENGTH = 80

# 首段中唯一允许被替换的片段（与 news_intelligence.QUICK_PROMPT 首段逐字一致）。
IMPACT_OBJECT_SEGMENT = (
    'stock_impacts数组，每项含event_id、direction(positive/negative/mixed/uncertain)、'
    'magnitude(high/medium/low/unknown)、reason(10到50字)、horizon；'
)
IMPACT_ARRAY_SEGMENT = (
    'stock_impacts数组，每项为[event_id,direction,magnitude,reason,horizon]五槽；'
    'direction(positive/negative/mixed/uncertain)、'
    'magnitude(high/medium/low/unknown)、reason(10到50字)、'
    'horizon必须为字符串，未知填unknown，不得为null；'
)
SHORT_ID_REFERENCE_SENTENCE = 'event_id和evidence_ids只复制输入中的e1..e6短字符串编号。'
SHORT_ID_BODY_SENTENCE = (
    '短编号仅用于结构化引用字段；'
    'summary/reason/claim/pathway/confirmation/limitations等正文不得出现e1等编号，'
    '改用可读事件名称/来源。'
)
SHORT_ID_SENTENCE = SHORT_ID_REFERENCE_SENTENCE + SHORT_ID_BODY_SENTENCE

_IMPACT_KEYS = ('event_id', 'direction', 'magnitude', 'reason', 'horizon')


def _fail(reason):
    raise QuickWireError('flash format rejected: ' + reason)


def variant_flags(variant):
    """(short_ids, arrays)；未知 variant 一律拒绝，不做猜测。"""
    if variant not in VARIANTS:
        _fail('unknown variant')
    short_ids = variant in ('ids_only', 'ids_and_arrays')
    arrays = variant in ('arrays_only', 'ids_and_arrays')
    return short_ids, arrays


def validate_refs(refs):
    """独立验证并冻结引用映射：1..6 个唯一、非空、<=80 的字符串原ID。

    返回新的不可变 tuple；输入不会被共享，调用方之后修改传入序列也不影响
    解码结果。
    """
    if not isinstance(refs, (list, tuple)):
        _fail('reference mapping must be a sequence')
    try:
        items = tuple(refs)
    except TypeError:
        _fail('reference mapping must be a sequence')
    if not 1 <= len(items) <= MAX_EVENTS:
        _fail('reference count out of range')
    seen = set()
    for item in items:
        if type(item) is not str:
            _fail('reference identifier must be an exact string')
        if not item.strip() or len(item) > MAX_ID_LENGTH:
            _fail('invalid reference identifier')
        if item in seen:
            _fail('duplicate reference identifier')
        seen.add(item)
    return items


def _label_of(index):
    return 'e' + str(index + 1)


def _label_index(label, size):
    """只接受精确的小写 e1..eN；不做大小写、空白或类型转换。"""
    if type(label) is not str:
        _fail('reference label must be an exact short string')
    allowed = tuple(_label_of(n) for n in range(size))
    if label not in allowed:
        _fail('reference label out of range')
    return allowed.index(label)


def _full_id_index(value, refs):
    if type(value) is not str or value not in refs:
        _fail('event id is not one of the frozen input ids')
    return refs.index(value)


def build_messages(base_prompt, compact, variant):
    """返回 ``(messages, refs)``。

    ids 变体把输入事件ID替换为 e1..eN；其余变体保持完整原ID。返回的 messages
    与调用方输入不共享任何嵌套对象，``refs`` 为不可变 tuple。
    """
    short_ids, arrays = variant_flags(variant)
    if not isinstance(base_prompt, str):
        _fail('base prompt must be a string')
    # 复用既有 quick_wire 的输入校验与深拷贝；同时取得原ID顺序。
    wire, refs = pack_quick_input(compact)
    refs = validate_refs(refs)
    system = variant_prompt(base_prompt, short_ids=short_ids, arrays=arrays)
    wire_events = wire['events']
    if [e['event_id'] for e in wire_events] != [_label_of(i) for i in range(len(refs))]:
        _fail('wire labels are not the frozen order')
    user_events = wire if short_ids else copy.deepcopy(compact)
    messages = [
        {'role': 'system', 'content': system},
        {'role': 'user', 'content': json.dumps(user_events, ensure_ascii=False, separators=(',', ':'))},
    ]
    return messages, refs


def variant_prompt(base_prompt, *, short_ids, arrays):
    """只改首段：数组描述替换 + 短ID一句；换行之后逐字不变。"""
    head, separator, tail = base_prompt.partition('\n')
    if not separator:
        _fail('base prompt has no line break to preserve')
    if not head.strip():
        _fail('base prompt has no first-line contract to replace')
    if arrays:
        if head.count(IMPACT_OBJECT_SEGMENT) != 1:
            _fail('base first line does not carry the expected impact segment')
        head = head.replace(IMPACT_OBJECT_SEGMENT, IMPACT_ARRAY_SEGMENT)
    else:
        if IMPACT_OBJECT_SEGMENT not in head:
            _fail('base first line does not carry the expected impact segment')
    if short_ids and SHORT_ID_SENTENCE not in head:
        head = head + SHORT_ID_SENTENCE
    return head + separator + tail


def _decode_impacts(raw, refs, *, short_ids, arrays):
    if not isinstance(raw, list):
        _fail('stock_impacts must be a list')
    if len(raw) > MAX_EVENTS:
        _fail('stock_impacts is too long')
    impacts = []
    seen = set()
    for item in raw:
        if arrays:
            if type(item) is not list or len(item) != 5:
                _fail('stock impact must be a five-slot list')
            label, direction, magnitude, reason, horizon = item
            for field in (direction, magnitude, reason, horizon):
                if type(field) is not str:
                    _fail('stock impact text field must be a string')
        else:
            if type(item) is not dict:
                _fail('stock impact must be a mapping')
            if 'event_id' not in item:
                _fail('stock impact mapping is missing its reference')
            label = item['event_id']
        index = _label_index(label, len(refs)) if short_ids else _full_id_index(label, refs)
        if index in seen:
            _fail('duplicate stock impact label')
        seen.add(index)
        impact = {
            'event_id': refs[index],
            'direction': item[1], 'magnitude': item[2],
            'reason': item[3], 'horizon': item[4],
        } if arrays else copy.deepcopy(item)
        # 对象格式只恢复引用；额外字段、默认值与业务类型交原校验器裁定。
        impact['event_id'] = refs[index]
        impacts.append(impact)
    return impacts


def _decode_items(value, refs, name, short_ids):
    if not isinstance(value, list):
        _fail(name + ' must be a list')
    decoded = []
    for item in value:
        if type(item) is not dict:
            _fail(name + ' entry must be a mapping')
        evidence = item.get('evidence_ids')
        if type(evidence) is not list or not evidence:
            _fail(name + ' evidence_ids must be a non-empty list')
        resolved = []
        for label in evidence:
            index = _label_index(label, len(refs)) if short_ids else _full_id_index(label, refs)
            resolved.append(refs[index])
        entry = copy.deepcopy(item)
        entry['evidence_ids'] = resolved
        decoded.append(entry)
    return decoded


def decode_output(payload, refs, variant):
    """把模型输出恢复成原 QuickReport 结构/原长ID；形状或引用错误一律拒绝。"""
    short_ids, arrays = variant_flags(variant)
    refs = validate_refs(refs)
    if not isinstance(payload, dict):
        _fail('payload must be a mapping')
    if 'stock_impacts' not in payload:
        _fail('missing stock_impacts')
    impacts = _decode_impacts(payload['stock_impacts'], refs, short_ids=short_ids, arrays=arrays)
    expanded = copy.deepcopy(payload)
    expanded['stock_impacts'] = impacts
    for name in ('facts', 'scenarios'):
        if name not in payload:
            _fail('missing ' + name)
        expanded[name] = _decode_items(payload[name], refs, name, short_ids)
    return expanded
