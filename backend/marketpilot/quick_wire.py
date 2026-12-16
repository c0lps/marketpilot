"""Quick-wire codec: lossless short-string-reference compression for quick analysis.

Wire format v2 replaces long event identifiers with explicit short string labels
``e1`` .. ``eN`` in both directions (input events and output ``event_id`` /
``evidence_ids`` slots), avoiding any JSON number/string ambiguity.
Nothing else is normalised: every remaining value is deep-copied and kept
byte-identical, so the existing business validator in ``news_intelligence`` stays
the only authority for semantic enums, reason length and business boundaries.

Pure stdlib, no model calls, no provider access. All failures raise the single
fixed exception type ``QuickWireError`` with a value-free message: original
identifiers and payload content are never echoed back.
"""

import copy

WIRE_VERSION = 'quick-wire-v2'

__all__ = [
    'QuickWireError',
    'WIRE_VERSION',
    'pack_quick_input',
    'unpack_quick_output',
    'compact_system_prompt',
]

_MAX_EVENTS = 6
_MAX_ID_LENGTH = 80

_MISSING = object()

# Fixed single-line output contract. Must stay on one line: everything after the
# first newline of the base prompt is preserved byte for byte.
_CONTRACT = (
    '中文快速初筛，只输出一个JSON对象，字段顺序固定为 summary、stock_impacts、facts、scenarios、limitations；'
    '不得输出额外字段、Markdown或解释。'
    'summary 为一句话。'
    'stock_impacts 每项是固定位置的5元素数组 [event_id,direction,magnitude,reason,horizon]，'
    'direction 单选 positive/negative/mixed/uncertain，'
    'magnitude 单选 high/medium/low/unknown，'
    'reason 为 10到50字 的中文说明，horizon 为字符串。'
    'facts 与 scenarios 各最多1项，每项保留原有字段 claim、evidence_ids、pathway、horizon、confirmation。'
    'event_id 与 evidence_ids 必须使用输入中同样的 e1..e6 短字符串编号（带引号），不得输出原长ID。'
    'limitations 为字符串数组。所有枚举均为单选。'
)


class QuickWireError(ValueError):
    """Fixed, value-free wire-format violation."""


def _fail(reason):
    raise QuickWireError('quick wire rejected: ' + reason)


def _valid_id(value):
    if not isinstance(value, str):
        return False
    if not value.strip():
        return False
    return len(value) <= _MAX_ID_LENGTH


def _normalise_refs(refs):
    """Validate 1..6 unique legal original ids and return them as an immutable tuple."""
    if not isinstance(refs, (list, tuple)):
        _fail('reference mapping must be a sequence of identifiers')
    try:
        items = tuple(refs)
    except TypeError:
        _fail('reference mapping must be a sequence of identifiers')
    if not 1 <= len(items) <= _MAX_EVENTS:
        _fail('reference count out of range')
    seen = set()
    for item in items:
        if not _valid_id(item):
            _fail('invalid reference identifier')
        if item in seen:
            _fail('duplicate reference identifier')
        seen.add(item)
    return items


def _label_index(label, size):
    """Accept only an exact lowercase short-string label from the e1..eN whitelist."""
    if type(label) is not str:
        _fail('reference label must be an exact short string')
    allowed = tuple('e' + str(n) for n in range(1, size + 1))
    if label not in allowed:
        _fail('reference label out of range')
    return allowed.index(label)


def _require(payload, key):
    value = payload.get(key, _MISSING)
    if value is _MISSING:
        _fail('missing field ' + key)
    return value


def pack_quick_input(compact):
    """Return ``(wire, refs)``: a deep copy of ``compact`` with e1..eN event ids.

    The input is validated but never mutated, and no nested object is shared with
    the returned wire structure.
    """
    if not isinstance(compact, dict):
        _fail('input must be a mapping')
    events = compact.get('events')
    if not isinstance(events, list):
        _fail('events must be a list')
    if not 1 <= len(events) <= _MAX_EVENTS:
        _fail('event count out of range')

    refs = []
    seen = set()
    for event in events:
        if not isinstance(event, dict):
            _fail('event must be a mapping')
        if 'event_id' not in event:
            _fail('event is missing event_id')
        event_id = event['event_id']
        if not _valid_id(event_id):
            _fail('invalid event identifier')
        if event_id in seen:
            _fail('duplicate event identifier')
        seen.add(event_id)
        refs.append(event_id)

    wire = copy.deepcopy(compact)
    for index, event in enumerate(wire['events']):
        event['event_id'] = 'e' + str(index + 1)
    return wire, tuple(refs)


def _decode_items(value, refs, name):
    if not isinstance(value, list):
        _fail(name + ' must be a list')
    decoded = []
    for item in value:
        if not isinstance(item, dict):
            _fail(name + ' entry must be a mapping')
        evidence = _require(item, 'evidence_ids')
        if not isinstance(evidence, list) or not evidence:
            _fail(name + ' evidence_ids must be a non-empty list')
        resolved = [refs[_label_index(label, len(refs))] for label in evidence]
        entry = copy.deepcopy(item)
        entry['evidence_ids'] = resolved
        decoded.append(entry)
    return decoded


def unpack_quick_output(payload, refs):
    """Expand short-string references back to the original ids, order and text intact."""
    ref_ids = _normalise_refs(refs)
    if not isinstance(payload, dict):
        _fail('payload must be a mapping')

    raw_impacts = _require(payload, 'stock_impacts')
    if not isinstance(raw_impacts, list):
        _fail('stock_impacts must be a list')
    if len(raw_impacts) > _MAX_EVENTS:
        _fail('stock_impacts is too long')

    impacts = []
    seen_labels = set()
    for item in raw_impacts:
        if not isinstance(item, list) or len(item) != 5:
            _fail('stock impact must be a five-slot list')
        label, direction, magnitude, reason, horizon = item
        index = _label_index(label, len(ref_ids))
        if index in seen_labels:
            _fail('duplicate stock impact label')
        seen_labels.add(index)
        for field in (direction, magnitude, reason, horizon):
            if not isinstance(field, str):
                _fail('stock impact text field must be a string')
        impacts.append({
            'event_id': ref_ids[index],
            'direction': direction,
            'magnitude': magnitude,
            'reason': reason,
            'horizon': horizon,
        })

    expanded = copy.deepcopy(payload)
    expanded['stock_impacts'] = impacts
    expanded['facts'] = _decode_items(_require(payload, 'facts'), ref_ids, 'facts')
    expanded['scenarios'] = _decode_items(_require(payload, 'scenarios'), ref_ids, 'scenarios')
    return expanded


def compact_system_prompt(base_prompt):
    """Replace only the first line with the compact contract; keep the rest byte-identical."""
    if not isinstance(base_prompt, str):
        _fail('base prompt must be a string')
    head, separator, tail = base_prompt.partition('\n')
    if not separator:
        _fail('base prompt has no line break to preserve')
    if not head.strip():
        _fail('base prompt has no first-line contract to replace')
    return _CONTRACT + '\n' + tail
